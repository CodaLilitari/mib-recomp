/*
 * Hand-written native Linux 64-bit HLE_BASED host for Men in Black: The Game (1997).
 * NOT auto-generated.
 *
 * Maps the user's retail PE32 binaries directly from --game-dir (relocating
 * RWL21.DLL to 0x10400000 and RWDL8D21.DLL to 0x11000000 in memory via their
 * PE .reloc tables), binds all Win32 + RenderWare imports, and runs MiB.exe
 * against sp00nznet/pcrecomp's win32hle runtime.
 */
#define _GNU_SOURCE
#include <dirent.h>
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>

#include "win32hle.h"
#include "pe_format.h"
#include "pe_loader.h"
#include "mib_avi.h"

#define BASE_MIB        0x00400000u
#define BASE_RWL21      0x10400000u
#define BASE_RWDL8D     0x11000000u
#define DUMMY_MCI_HWND  0x0000BEEFu
#define DUMMY_FIND_HND  0x0000F1D0u
#define PAGE_SIZE_PE    0x1000u

static pe_image g_mib, g_rwl, g_rwdl;

/* CLI configuration */
static char   g_game_dir[1024];
static char   g_cd_dir[1024];
static char   g_capture_dir[1024];
static int    g_has_movies  = 0;
static int    g_headless    = 0;
static int    g_fullscreen  = 0;
static int    g_skip_movies = 0;
static double g_max_movie_sec = 0.0;
static int    g_max_sec     = 0;
static int    g_auto_play   = 0;

/* Saved underlying win32hle shims (overridden cleanly via first-registered wins) */
static recomp_func_t g_orig_LoadLibraryA;
static recomp_func_t g_orig_GetProcAddress;
static recomp_func_t g_orig_SendMessageA;
static recomp_func_t g_orig_MessageBoxA;
static recomp_func_t g_orig_LoadImageA;
static recomp_func_t g_orig_FindFirstFileA;
static recomp_func_t g_orig_FindClose;
static recomp_func_t g_orig_CreatePalette;
static recomp_func_t g_orig_SetPaletteEntries;
static recomp_func_t g_orig_SelectPalette;
static recomp_func_t g_orig_RealizePalette;
static recomp_func_t g_orig_SelectObject;
static recomp_func_t g_orig_DeleteObject;
static recomp_func_t g_orig_DeleteDC;
static recomp_func_t g_orig_SetDIBColorTable;
static recomp_func_t g_orig_BitBlt;
static recomp_func_t g_orig_StretchBlt;

static void (*g_screen_primary_hook)(void);

/* Audio telemetry collected via hle_audio_tap */
static volatile uint64_t g_audio_total_frames   = 0;
static volatile uint64_t g_audio_nonzero_frames = 0;
static volatile int      g_audio_peak_abs       = 0;
static volatile int      g_audio_rate           = 0;

static void on_audio_tap(const int16_t *stereo, int frames, int rate) {
    if (!stereo || frames <= 0) return;
    g_audio_rate = rate;
    uint64_t nz = 0;
    int peak = g_audio_peak_abs;
    for (int i = 0; i < frames; i++) {
        int l = stereo[2 * i], r = stereo[2 * i + 1];
        int al = l < 0 ? -l : l;
        int ar = r < 0 ? -r : r;
        if (al || ar) nz++;
        if (al > peak) peak = al;
        if (ar > peak) peak = ar;
    }
    g_audio_total_frames   += (uint64_t)frames;
    g_audio_nonzero_frames += nz;
    g_audio_peak_abs        = peak;
}

static recomp_func_t find_shim_in(const win32hle_shim *tbl, const char *name) {
    for (; tbl && tbl->name; tbl++)
        if (!strcmp(tbl->name, name)) return tbl->fn;
    return NULL;
}

static recomp_func_t find_orig_shim(const char *name) {
    const win32hle_shim *const tables[] = {
        win32hle_kernel32, win32hle_kernel32_ext, win32hle_kernel32_crt,
        win32hle_module, win32hle_gdidc, win32hle_gdi32, win32hle_user32,
        NULL
    };
    for (int i = 0; tables[i]; i++) {
        recomp_func_t fn = find_shim_in(tables[i], name);
        if (fn) return fn;
    }
    fprintf(stderr, "[mib-host] FATAL: underlying win32hle shim '%s' not found\n", name);
    exit(1);
}

/* ---- Case-insensitive retail binary locator ---- */
static int find_entry_ci(const char *dir, const char *want, char *out, size_t outsz) {
    DIR *d = opendir(dir);
    if (!d) return 0;
    struct dirent *e;
    while ((e = readdir(d)) != NULL) {
        if (!strcasecmp(e->d_name, want)) {
            snprintf(out, outsz, "%s/%s", dir, e->d_name);
            closedir(d);
            return 1;
        }
    }
    closedir(d);
    return 0;
}

static int locate_game_binary(const char *game_dir, const char *filename, char *out, size_t outsz) {
    if (find_entry_ci(game_dir, filename, out, outsz)) return 1;
    char sub[1024];
    if (find_entry_ci(game_dir, "Program DLLs", sub, sizeof sub)) {
        if (find_entry_ci(sub, filename, out, outsz)) return 1;
    }
    return 0;
}

/* ---- In-memory PE32 mapper with fixed base + .reloc application ---- */
static uint32_t round_up_pe(uint32_t v, uint32_t a) { return (v + a - 1u) & ~(a - 1u); }

static uint8_t *slurp_file(const char *path, size_t *len) {
    int fd = open(path, O_RDONLY);
    if (fd < 0) return NULL;
    struct stat st;
    if (fstat(fd, &st) < 0 || st.st_size <= 0) { close(fd); return NULL; }
    uint8_t *buf = (uint8_t *)malloc((size_t)st.st_size);
    ssize_t n = buf ? read(fd, buf, (size_t)st.st_size) : -1;
    close(fd);
    if (n != (ssize_t)st.st_size) { free(buf); return NULL; }
    *len = (size_t)st.st_size;
    return buf;
}

static int mib_pe_map_fixed(const char *path, uint32_t target_base, pe_image *img) {
    size_t flen = 0;
    uint8_t *file = slurp_file(path, &flen);
    if (!file) { fprintf(stderr, "[pe] cannot read %s\n", path); return 1; }

    pe_dos_header *dos = (pe_dos_header *)file;
    if (flen < sizeof *dos || dos->e_magic != 0x5A4Du) {
        free(file); fprintf(stderr, "[pe] not MZ: %s\n", path); return 1;
    }
    if ((size_t)dos->e_lfanew + sizeof(pe_nt_headers32) > flen) {
        free(file); fprintf(stderr, "[pe] bad e_lfanew: %s\n", path); return 1;
    }
    pe_nt_headers32 *nt = (pe_nt_headers32 *)(file + dos->e_lfanew);
    if (nt->Signature != 0x00004550u || nt->OptionalHeader.Magic != 0x010Bu) {
        free(file); fprintf(stderr, "[pe] not PE32: %s\n", path); return 1;
    }

    pe_opt_header32 *opt = &nt->OptionalHeader;
    uint32_t orig_base = opt->ImageBase;
    uint32_t span = round_up_pe(opt->SizeOfImage, PAGE_SIZE_PE);

    uint32_t base = hle_vm_reserve(target_base, span);
    if (!base || base != target_base) {
        if (base) hle_vm_release(base, span);
        free(file);
        fprintf(stderr, "[pe] failed to reserve 0x%08X (span 0x%X) for %s\n", target_base, span, path);
        return 1;
    }

    memcpy(hle_ptr(base), file, opt->SizeOfHeaders);
    pe_section_header *sec = (pe_section_header *)((uint8_t *)&nt->OptionalHeader + nt->FileHeader.SizeOfOptionalHeader);
    for (int i = 0; i < nt->FileHeader.NumberOfSections; i++) {
        uint32_t copy = sec[i].SizeOfRawData < sec[i].VirtualSize ? sec[i].SizeOfRawData : sec[i].VirtualSize;
        if (copy && (size_t)sec[i].PointerToRawData + copy <= flen) {
            memcpy(hle_ptr(base + sec[i].VirtualAddress), file + sec[i].PointerToRawData, copy);
        }
    }

    if (base != orig_base) {
        pe_data_dir r = opt->DataDirectory[PE_DIR_BASERELOC];
        if (!r.VirtualAddress || !r.Size) {
            fprintf(stderr, "[pe] ERROR: %s has no .reloc directory to relocate 0x%08X -> 0x%08X\n",
                    path, orig_base, base);
            free(file);
            return 1;
        }
        recomp_pe_relocate(base, r.VirtualAddress, r.Size, (int32_t)(base - orig_base));
        /* Keep in-memory OptionalHeader.ImageBase consistent with the relocated VA */
        MEM32(base + (uint32_t)dos->e_lfanew + 24u + 28u) = base;
    }

    img->base          = base;
    img->image_base    = orig_base;
    img->span          = span;
    img->entry         = base + opt->AddressOfEntryPoint;
    img->import_rva    = opt->DataDirectory[PE_DIR_IMPORT].VirtualAddress;
    img->resource_rva  = opt->DataDirectory[PE_DIR_RESOURCE].VirtualAddress;
    img->resource_size = opt->DataDirectory[PE_DIR_RESOURCE].Size;
    img->stamp         = nt->FileHeader.TimeDateStamp;
    free(file);

    fprintf(stderr, "[pe] %s mapped at 0x%08X (orig 0x%08X%s), span 0x%X\n",
            path, base, orig_base, base != orig_base ? ", relocated in-memory" : "", span);
    return 0;
}

/* ---- PE export table lookup for mapped lifted DLLs ---- */
static uint32_t pe_export_by_ordinal(uint32_t base, uint16_t ord) {
    if (!base || MEM16(base) != 0x5A4Du) return 0;
    uint32_t nt = base + MEM32(base + 0x3Cu);
    uint32_t exp_rva = MEM32(nt + 24u + 0x60u);
    if (!exp_rva) return 0;
    uint32_t exp      = base + exp_rva;
    uint32_t ord_base = MEM32(exp + 16u);
    uint32_t nfuncs   = MEM32(exp + 20u);
    uint32_t fn_rva   = MEM32(exp + 28u);
    if (ord < ord_base) return 0;
    uint32_t idx = (uint32_t)(ord - ord_base);
    if (idx >= nfuncs) return 0;
    uint32_t rva = MEM32(base + fn_rva + idx * 4u);
    return rva ? base + rva : 0;
}

static uint32_t pe_export_by_name(uint32_t base, const char *want) {
    if (!base || !want || MEM16(base) != 0x5A4Du) return 0;
    uint32_t nt = base + MEM32(base + 0x3Cu);
    uint32_t exp_rva = MEM32(nt + 24u + 0x60u);
    if (!exp_rva) return 0;
    uint32_t exp     = base + exp_rva;
    uint32_t nnames  = MEM32(exp + 24u);
    uint32_t fn_rva  = MEM32(exp + 28u);
    uint32_t nm_rva  = MEM32(exp + 32u);
    uint32_t ord_rva = MEM32(exp + 36u);
    for (uint32_t i = 0; i < nnames; i++) {
        const char *nm = (const char *)hle_ptr(base + MEM32(base + nm_rva + i * 4u));
        if (nm && !strcmp(nm, want)) {
            uint16_t idx = MEM16(base + ord_rva + i * 2u);
            uint32_t rva = MEM32(base + fn_rva + (uint32_t)idx * 4u);
            return rva ? base + rva : 0;
        }
    }
    return 0;
}

/* ---- Crash / signal diagnostics ---- */
static void crash_handler(int sig) {
    fprintf(stderr, "\n[mib-host] FATAL SIGNAL %d!\n", sig);
    fprintf(stderr, "  g_cur_func   = 0x%08X\n", g_cur_func);
    fprintf(stderr, "  g_cur_import = %s\n", g_cur_import ? g_cur_import : "(none)");
    fprintf(stderr, "  EAX=%08X ECX=%08X EDX=%08X EBX=%08X\n", g_eax, g_ecx, g_edx, g_ebx);
    fprintf(stderr, "  ESP=%08X EBP=%08X ESI=%08X EDI=%08X\n", g_esp, g_ebp, g_esi, g_edi);
    fprintf(stderr, "  Last 24 indirect calls (total=%u):\n", g_icall_count);
    uint32_t n = g_icall_count < 24 ? g_icall_count : 24;
    for (uint32_t k = 0; k < n; k++) {
        uint32_t idx = (g_icall_trace_idx - n + k) & (ICALL_TRACE_SIZE - 1);
        fprintf(stderr, "    [%2u] from 0x%08X -> 0x%08X (%s)\n",
                k, g_icall_from[idx], g_icall_trace[idx],
                hle_name(g_icall_trace[idx]) ? hle_name(g_icall_trace[idx]) : "guest");
    }
    fflush(stderr);
    _exit(128 + sig);
}

/* ---- 8bpp GDI palette, DIB, and surface-DC tracker ---- */
typedef struct { uint32_t hdc; uint8_t *px; int w, h, pitch, bpp; } surf_dc_t;
typedef struct { uint32_t hbm; uint8_t *px; int w, h, pitch, bpp; uint32_t ctab[256]; } dib_rec_t;
typedef struct { uint32_t hdc; uint32_t hbm; uint32_t hpal; } dc_sel_t;
typedef struct { uint32_t hpal; uint32_t rgb[256]; int n; } pal_rec_t;

#define MAX_TRACK 1024
static surf_dc_t g_surf_dcs[MAX_TRACK];
static dib_rec_t g_dibs[MAX_TRACK];
static dc_sel_t  g_dc_sels[MAX_TRACK];
static pal_rec_t g_pals[256];
static uint32_t  g_sys_pal[256];    /* 0x00RRGGBB realized 8-bit system palette */
static uint32_t  g_sys_pal_dd[256]; /* PALETTEENTRY (R | G<<8 | B<<16) for hle_dd_frame / SDL2 */

static void sync_sys_pal_dd(void) {
    for (int i = 0; i < 256; i++) {
        uint32_t c = g_sys_pal[i];
        g_sys_pal_dd[i] = ((c >> 16) & 0xFFu) | (c & 0x0000FF00u) | ((c & 0xFFu) << 16);
    }
}

static void init_win95_sys_palette(void) {
    memset(g_sys_pal, 0, sizeof g_sys_pal);
    static const uint32_t lo[10] = {
        0x000000, 0x800000, 0x008000, 0x808000, 0x000080,
        0x800080, 0x008080, 0xC0C0C0, 0xC0DCC0, 0xA6CAF0
    };
    static const uint32_t hi[10] = {
        0xFFFBF0, 0xA0A0A4, 0x808080, 0xFF0000, 0x00FF00,
        0xFFFF00, 0x0000FF, 0xFF00FF, 0x00FFFF, 0xFFFFFF
    };
    for (int i = 0; i < 10; i++) {
        g_sys_pal[i] = lo[i];
        g_sys_pal[246 + i] = hi[i];
    }
    sync_sys_pal_dd();
}

/* Linker --wrap hooks around win32hle functions (zero edits to pcrecomp) */
extern uint32_t __real_hle_gdi_surface_dc(uint8_t *px, int w, int h, int pitch, int bpp);
extern void     __real_hle_gdi_release_dc(uint32_t h);
extern uint32_t __real_hle_gdi_make_dib(int w, int h, int bpp, uint8_t *bits, int topdown,
                                        const uint32_t *ctab, int ncolors, int is555);
extern int      __real_hle_dd_frame(const uint8_t **px, int *w, int *h, int *pitch, int *bpp,
                                    const uint32_t **palette, unsigned *seq);

uint32_t __wrap_hle_gdi_surface_dc(uint8_t *px, int w, int h, int pitch, int bpp) {
    uint32_t hdc = __real_hle_gdi_surface_dc(px, w, h, pitch, bpp);
    if (hdc) {
        for (int i = 0; i < MAX_TRACK; i++) {
            if (!g_surf_dcs[i].hdc || g_surf_dcs[i].hdc == hdc) {
                g_surf_dcs[i] = (surf_dc_t){ hdc, px, w, h, pitch, bpp };
                break;
            }
        }
    }
    return hdc;
}

void __wrap_hle_gdi_release_dc(uint32_t h) {
    for (int i = 0; i < MAX_TRACK; i++) {
        if (g_surf_dcs[i].hdc == h) g_surf_dcs[i].hdc = 0;
        if (g_dc_sels[i].hdc == h)  g_dc_sels[i].hdc = 0;
    }
    __real_hle_gdi_release_dc(h);
}

uint32_t __wrap_hle_gdi_make_dib(int w, int h, int bpp, uint8_t *bits, int topdown,
                                 const uint32_t *ctab, int ncolors, int is555) {
    uint32_t hbm = __real_hle_gdi_make_dib(w, h, bpp, bits, topdown, ctab, ncolors, is555);
    if (hbm && bpp <= 8) {
        int pitch = (w * bpp + 31) / 32 * 4;
        for (int i = 0; i < MAX_TRACK; i++) {
            if (!g_dibs[i].hbm || g_dibs[i].hbm == hbm) {
                g_dibs[i].hbm   = hbm;
                g_dibs[i].w     = w;
                g_dibs[i].h     = h;
                g_dibs[i].bpp   = bpp;
                g_dibs[i].px    = topdown ? bits : bits + (size_t)(h - 1) * (size_t)pitch;
                g_dibs[i].pitch = topdown ? pitch : -pitch;
                memset(g_dibs[i].ctab, 0, sizeof g_dibs[i].ctab);
                if (ctab && ncolors > 0) {
                    int n = ncolors > 256 ? 256 : ncolors;
                    for (int k = 0; k < n; k++) g_dibs[i].ctab[k] = ctab[k] & 0x00FFFFFFu;
                }
                break;
            }
        }
    }
    return hbm;
}

/* Supply active AVI 32bpp frame during cutscenes, or the realized GDI 8-bit
 * palette when MiB drives the display DAC via RealizePalette (no IDirectDrawPalette). */
int __wrap_hle_dd_frame(const uint8_t **px, int *w, int *h, int *pitch, int *bpp,
                        const uint32_t **palette, unsigned *seq) {
    if (mib_avi_active()) {
        if (palette) *palette = NULL;
        return mib_avi_frame(px, w, h, pitch, bpp, seq);
    }
    int ok = __real_hle_dd_frame(px, w, h, pitch, bpp, palette, seq);
    if (ok && bpp && *bpp == 8 && palette && !*palette) {
        *palette = g_sys_pal_dd;
    }
    return ok;
}

static surf_dc_t *find_surf_dc(uint32_t hdc) {
    for (int i = 0; i < MAX_TRACK; i++) if (g_surf_dcs[i].hdc == hdc) return &g_surf_dcs[i];
    return NULL;
}
static dib_rec_t *find_dib(uint32_t hbm) {
    for (int i = 0; i < MAX_TRACK; i++) if (g_dibs[i].hbm == hbm) return &g_dibs[i];
    return NULL;
}
static dc_sel_t *get_dc_sel(uint32_t hdc, int create) {
    int free_i = -1;
    for (int i = 0; i < MAX_TRACK; i++) {
        if (g_dc_sels[i].hdc == hdc) return &g_dc_sels[i];
        if (free_i < 0 && !g_dc_sels[i].hdc) free_i = i;
    }
    if (create && free_i >= 0) {
        g_dc_sels[free_i] = (dc_sel_t){ hdc, 0, 0 };
        return &g_dc_sels[free_i];
    }
    return NULL;
}
static pal_rec_t *find_pal(uint32_t hpal, int create) {
    int free_i = -1;
    for (int i = 0; i < 256; i++) {
        if (g_pals[i].hpal == hpal) return &g_pals[i];
        if (free_i < 0 && !g_pals[i].hpal) free_i = i;
    }
    if (create && free_i >= 0) {
        memset(&g_pals[free_i], 0, sizeof g_pals[free_i]);
        g_pals[free_i].hpal = hpal;
        return &g_pals[free_i];
    }
    return NULL;
}

static void on_dd_primary(void);

/* ---- Custom Win32 / RenderWare shims ---- */
static void mib_LoadLibraryA(void) {
    const char *name = ASTR(0);
    if (name) {
        const char *bn = strrchr(name, '\\');
        if (!bn) bn = strrchr(name, '/');
        bn = bn ? bn + 1 : name;
        if (strcasestr(bn, "rwdl8d21")) {
            fprintf(stderr, "[mib-host] LoadLibraryA(\"%s\") -> lifted RWDL8D21.DLL (0x%08X)\n", name, BASE_RWDL8D);
            RET(BASE_RWDL8D, 1);
        }
        if (strncasecmp(bn, "rwdl", 4) == 0) {
            hle_set_last_error(126u);
            RET(0, 1);
        }
        if (strcasestr(bn, "rwl21")) {
            fprintf(stderr, "[mib-host] LoadLibraryA(\"%s\") -> lifted RWL21.DLL (0x%08X)\n", name, BASE_RWL21);
            RET(BASE_RWL21, 1);
        }
    }
    g_orig_LoadLibraryA();
}

static void mib_GetProcAddress(void) {
    uint32_t hmod = A32(0), arg = A32(1);
    if (hmod == BASE_RWDL8D || hmod == BASE_RWL21) {
        uint32_t va = (arg < 0x10000u)
            ? pe_export_by_ordinal(hmod, (uint16_t)arg)
            : pe_export_by_name(hmod, (const char *)hle_ptr(arg));
        if (!va) hle_set_last_error(127u);
        RET(va, 2);
    }
    g_orig_GetProcAddress();
}

static void mib_MCIWndCreateA(void) { /* variadic cdecl: (hwndParent, hInst, dwStyle, szFile) */
    const char *file = ASTR(3);
    char host[1024];
    int opened = 0;
    if (!g_skip_movies && file && *file) {
        if (hle_host_path(file, host, sizeof host) && access(host, R_OK) == 0) {
            opened = mib_avi_open(host, 0, g_max_movie_sec);
        } else {
            /* Also try <game_dir>/Movies/<basename> and <cd_dir>/Movies/<basename> */
            const char *bn = strrchr(file, '\\');
            if (!bn) bn = strrchr(file, '/');
            bn = bn ? bn + 1 : file;
            char mdir[1024];
            if (find_entry_ci(g_cd_dir, "Movies", mdir, sizeof mdir) &&
                find_entry_ci(mdir, bn, host, sizeof host)) {
                opened = mib_avi_open(host, 0, g_max_movie_sec);
            } else if (find_entry_ci(g_game_dir, "Movies", mdir, sizeof mdir) &&
                       find_entry_ci(mdir, bn, host, sizeof host)) {
                opened = mib_avi_open(host, 0, g_max_movie_sec);
            }
        }
    }
    fprintf(stderr, "[mib-host] MCIWndCreateA(\"%s\") -> %s\n",
            file ? file : "(null)", opened ? "playing via FFmpeg" : "skipped");
    RET(DUMMY_MCI_HWND, 0); /* cdecl: guest adjusts esp (+0x10) */
}

static void mib_SendMessageA(void) { /* (hwnd, msg, wParam, lParam) */
    uint32_t hwnd = A32(0), msg = A32(1), lparam = A32(3);
    if (hwnd == DUMMY_MCI_HWND) {
        switch (msg) {
            case 0x046Eu: /* MCIWNDM_SETVOLUME */
                mib_avi_set_volume((int)lparam);
                RET(0, 4);
            case 0x0806u: /* MCI_PLAY */
                mib_avi_play();
                RET(0, 4);
            case 0x046Au: /* MCIWNDM_GETMODE */
                RET(mib_avi_step() ? 0x020Eu /* MCI_MODE_PLAY */ : 0x020Du /* MCI_MODE_STOP */, 4);
            case 0x0808u: /* MCI_STOP */
                mib_avi_stop();
                RET(0, 4);
            case 0x0010u: /* WM_CLOSE */
            case 0x0804u: /* MCI_CLOSE */
                mib_avi_close();
                RET(0, 4);
            default:
                RET(0, 4);
        }
    }
    g_orig_SendMessageA();
}

static void mib_MessageBoxA(void) {
    const char *txt = ASTR(1), *cap = ASTR(2);
    uint32_t type = A32(3);
    fprintf(stderr, "[mib-host] MessageBoxA(type=0x%X) [%s]: %s\n",
            type, cap ? cap : "", txt ? txt : "");
    uint32_t ret = ((type & 0xFu) == 4u) ? 6u : (((type & 0xFu) == 5u) ? 2u : 1u);
    RET(ret, 4);
}

static void mib_LoadImageA(void) { /* return true NULL (0) when LR_LOADFROMFILE target is absent */
    uint32_t type = A32(2), flags = A32(5);
    if (type == 0u && (flags & 0x0010u)) {
        const char *guest = ASTR(1);
        char host[1024];
        if (!guest || !hle_host_path(guest, host, sizeof host) || access(host, R_OK) != 0) {
            RET(0u, 6);
        }
    }
    g_orig_LoadImageA();
}

/* When running from a Maximum Install without --cd-dir (Movies/ absent), answer
 * MiB's CD-presence probe (FindFirstFileA("D:\\Movies\\Gigawatt.avi")) cleanly. */
static void mib_FindFirstFileA(void) {
    const char *pat = ASTR(0);
    uint32_t out = A32(1);
    if (!g_has_movies && pat && strcasestr(pat, "gigawatt.avi")) {
        if (out) {
            memset(hle_ptr(out), 0, 320);
            MEM32(out) = 0x80u; /* FILE_ATTRIBUTE_NORMAL */
            snprintf((char *)hle_ptr(out + 44u), 260, "Gigawatt.avi");
        }
        RET(DUMMY_FIND_HND, 2);
    }
    g_orig_FindFirstFileA();
}

static void mib_FindClose(void) {
    if (A32(0) == DUMMY_FIND_HND) RET(1, 1);
    g_orig_FindClose();
}

static void mib_GetVolumeInformationA(void) {
    char *name = ASTR(1), *fs = ASTR(6);
    if (name && A32(2)) snprintf(name, A32(2), "MIB");
    if (A32(3)) MEM32(A32(3)) = 0x19971031u;
    if (A32(4)) MEM32(A32(4)) = 255u;
    if (A32(5)) MEM32(A32(5)) = 0x3u;
    if (fs && A32(7)) snprintf(fs, A32(7), "CDFS");
    RET(1, 8);
}

static void mib_GetDriveTypeA(void) {
    const char *r = ASTR(0);
    if (!r || !*r) RET(3u, 1);
    char c = (char)(r[0] >= 'a' && r[0] <= 'z' ? r[0] - 32 : r[0]);
    if (c == 'C') RET(3u, 1); /* DRIVE_FIXED */
    if (c == 'D') RET(5u, 1); /* DRIVE_CDROM */
    RET(1u, 1);               /* DRIVE_NO_ROOT_DIR */
}

static void mib_GetDeviceCaps(void) {
    int w = 640, h = 480, bpp = 8;
    hle_dd_mode(&w, &h, &bpp);
    if (w <= 0) w = 640;
    if (h <= 0) h = 480;
    if (bpp <= 0) bpp = 8;
    uint32_t idx = A32(1), v = 0;
    switch (idx) {
        case 8:   v = (uint32_t)w; break;               /* HORZRES */
        case 10:  v = (uint32_t)h; break;               /* VERTRES */
        case 12:  v = (uint32_t)bpp; break;             /* BITSPIXEL */
        case 14:  v = 1u; break;                        /* PLANES */
        case 38:  v = (bpp == 8) ? 0x0100u : 0u; break; /* RASTERCAPS (RC_PALETTE) */
        case 104: v = (bpp == 8) ? 256u : 0u; break;    /* SIZEPALETTE */
        case 106: v = (bpp == 8) ? 20u : 0u; break;     /* NUMRESERVED */
        case 108: v = 24u; break;                       /* COLORRES */
        default:  v = 0u; break;
    }
    RET(v, 2);
}

static void mib_CreatePalette(void) {
    uint32_t lp = A32(0);
    g_orig_CreatePalette();
    uint32_t hpal = g_eax;
    if (hpal && lp) {
        pal_rec_t *p = find_pal(hpal, 1);
        if (p) {
            int n = (int)MEM16(lp + 2u);
            if (n > 256) n = 256;
            p->n = n;
            for (int i = 0; i < n; i++) {
                uint32_t e = lp + 4u + 4u * (uint32_t)i;
                p->rgb[i] = ((uint32_t)MEM8(e) << 16) | ((uint32_t)MEM8(e + 1u) << 8) | (uint32_t)MEM8(e + 2u);
            }
        }
    }
}

static void mib_SetPaletteEntries(void) {
    uint32_t hpal = A32(0), start = A32(1), count = A32(2), lp = A32(3);
    g_orig_SetPaletteEntries();
    pal_rec_t *p = find_pal(hpal, 0);
    if (p && lp) {
        for (uint32_t i = 0; i < count && start + i < 256; i++) {
            uint32_t e = lp + 4u * i;
            p->rgb[start + i] = ((uint32_t)MEM8(e) << 16) | ((uint32_t)MEM8(e + 1u) << 8) | (uint32_t)MEM8(e + 2u);
        }
        if ((int)(start + count) > p->n) p->n = (start + count > 256) ? 256 : (int)(start + count);
    }
}

static void mib_SelectPalette(void) {
    uint32_t hdc = A32(0), hpal = A32(1);
    dc_sel_t *s = get_dc_sel(hdc, 1);
    if (s) s->hpal = hpal;
    g_orig_SelectPalette();
}

static void mib_RealizePalette(void) {
    uint32_t hdc = A32(0);
    dc_sel_t *s = get_dc_sel(hdc, 0);
    int updated = 0;
    if (s && s->hpal) {
        pal_rec_t *p = find_pal(s->hpal, 0);
        if (p && p->n > 0) {
            int n = p->n > 256 ? 256 : p->n;
            for (int i = 0; i < n; i++) g_sys_pal[i] = p->rgb[i];
            sync_sys_pal_dd();
            updated = 1;
        }
    }
    g_orig_RealizePalette();
    if (updated) on_dd_primary();
}

static void mib_GetSystemPaletteEntries(void) {
    uint32_t start = A32(1), count = A32(2), lp = A32(3), got = 0;
    for (uint32_t i = 0; i < count && start + i < 256; i++, got++) {
        uint32_t c = g_sys_pal[start + i];
        if (lp) {
            MEM8(lp + 4u * i + 0u) = (uint8_t)((c >> 16) & 0xFFu);
            MEM8(lp + 4u * i + 1u) = (uint8_t)((c >> 8)  & 0xFFu);
            MEM8(lp + 4u * i + 2u) = (uint8_t)( c        & 0xFFu);
            MEM8(lp + 4u * i + 3u) = 0u;
        }
    }
    RET(got, 4);
}

static void mib_SelectObject(void) {
    uint32_t hdc = A32(0), obj = A32(1);
    if (find_dib(obj)) {
        dc_sel_t *s = get_dc_sel(hdc, 1);
        if (s) s->hbm = obj;
    }
    g_orig_SelectObject();
}

static void mib_DeleteObject(void) {
    uint32_t obj = A32(0);
    for (int i = 0; i < MAX_TRACK; i++) if (g_dibs[i].hbm == obj) g_dibs[i].hbm = 0;
    for (int i = 0; i < 256; i++) if (g_pals[i].hpal == obj) g_pals[i].hpal = 0;
    g_orig_DeleteObject();
}

static void mib_DeleteDC(void) {
    uint32_t hdc = A32(0);
    for (int i = 0; i < MAX_TRACK; i++) if (g_dc_sels[i].hdc == hdc) g_dc_sels[i].hdc = 0;
    g_orig_DeleteDC();
}

static void mib_SetDIBColorTable(void) {
    uint32_t hdc = A32(0), start = A32(1), n = A32(2), q = A32(3);
    dc_sel_t *s = get_dc_sel(hdc, 0);
    dib_rec_t *d = s ? find_dib(s->hbm) : NULL;
    if (d && q && start < 256) {
        uint32_t cnt = (start + n > 256) ? (256 - start) : n;
        for (uint32_t i = 0; i < cnt; i++) d->ctab[start + i] = MEM32(q + 4u * i) & 0x00FFFFFFu;
    }
    g_orig_SetDIBColorTable();
}

static int try_blt_8bpp(uint32_t hdcdst, int dx, int dy, int dw, int dh,
                        uint32_t hdcsrc, int sx, int sy, int sw, int sh) {
    surf_dc_t *dst = find_surf_dc(hdcdst);
    if (!dst || dst->bpp != 8 || !dst->px) return 0;
    dc_sel_t *sel = get_dc_sel(hdcsrc, 0);
    dib_rec_t *src = sel ? find_dib(sel->hbm) : NULL;
    if (!src || src->bpp != 8 || !src->px) return 0;
    if (dw <= 0 || dh <= 0 || sw <= 0 || sh <= 0) return 1;

    uint8_t lut[256];
    for (int i = 0; i < 256; i++) {
        uint32_t c = src->ctab[i];
        if (c == g_sys_pal[i]) {
            lut[i] = (uint8_t)i;
            continue;
        }
        int r = (int)((c >> 16) & 0xFFu), g = (int)((c >> 8) & 0xFFu), b = (int)(c & 0xFFu);
        int best = i;
        long best_d = 0x7FFFFFFFL;
        for (int j = 0; j < 256; j++) {
            uint32_t p = g_sys_pal[j];
            int dr = r - (int)((p >> 16) & 0xFFu);
            int dg = g - (int)((p >> 8)  & 0xFFu);
            int db = b - (int)( p        & 0xFFu);
            long dist = (long)dr * dr + (long)dg * dg + (long)db * db;
            if (dist < best_d) {
                best_d = dist;
                best = j;
                if (dist == 0) break;
            }
        }
        lut[i] = (uint8_t)best;
    }

    for (int j = 0; j < dh; j++) {
        int py = dy + j;
        if (py < 0 || py >= dst->h) continue;
        int sj = sy + (sh == dh ? j : j * sh / dh);
        if (sj < 0 || sj >= src->h) continue;
        const uint8_t *srow = src->px + (ptrdiff_t)sj * src->pitch;
        uint8_t *drow = dst->px + (ptrdiff_t)py * dst->pitch;
        for (int i = 0; i < dw; i++) {
            int px = dx + i;
            if (px < 0 || px >= dst->w) continue;
            int si = sx + (sw == dw ? i : i * sw / dw);
            if (si < 0 || si >= src->w) continue;
            drow[px] = lut[srow[si]];
        }
    }
    return 1;
}

static void mib_BitBlt(void) {
    if (try_blt_8bpp(A32(0), (int)A32(1), (int)A32(2), (int)A32(3), (int)A32(4),
                     A32(5), (int)A32(6), (int)A32(7), (int)A32(3), (int)A32(4))) {
        RET(1, 9);
    }
    g_orig_BitBlt();
}

static void mib_StretchBlt(void) {
    if (try_blt_8bpp(A32(0), (int)A32(1), (int)A32(2), (int)A32(3), (int)A32(4),
                     A32(5), (int)A32(6), (int)A32(7), (int)A32(8), (int)A32(9))) {
        RET(1, 11);
    }
    g_orig_StretchBlt();
}

static void mib_GetKeyboardType(void) {
    uint32_t t = A32(0);
    RET(t == 0 ? 4u : (t == 2 ? 12u : 0u), 1);
}
static void mib_SetKeyboardState(void)   { RET(1, 1); }
static void mib_UnregisterClassA(void)   { RET(1, 2); }
static void mib_UnrealizeObject(void)    { RET(1, 1); }
static void mib_GdiFlush(void)           { RET(1, 0); }
static void mib_GetBitmapBits(void)      { fprintf(stderr, "[mib-host] stub GetBitmapBits called\n"); RET(0, 3); }
static void mib_GetDIBits(void)          { fprintf(stderr, "[mib-host] stub GetDIBits called\n"); RET(0, 7); }
static void mib_SetDIBitsToDevice(void)  { fprintf(stderr, "[mib-host] stub SetDIBitsToDevice called\n"); RET(0, 12); }

static const win32hle_shim g_mib_shims[] = {
    { "LoadLibraryA",            mib_LoadLibraryA },
    { "GetProcAddress",          mib_GetProcAddress },
    { "MCIWndCreateA",           mib_MCIWndCreateA },
    { "SendMessageA",            mib_SendMessageA },
    { "MessageBoxA",             mib_MessageBoxA },
    { "LoadImageA",              mib_LoadImageA },
    { "FindFirstFileA",          mib_FindFirstFileA },
    { "FindClose",               mib_FindClose },
    { "GetVolumeInformationA",   mib_GetVolumeInformationA },
    { "GetDriveTypeA",           mib_GetDriveTypeA },
    { "GetDeviceCaps",           mib_GetDeviceCaps },
    { "CreatePalette",           mib_CreatePalette },
    { "SetPaletteEntries",       mib_SetPaletteEntries },
    { "SelectPalette",           mib_SelectPalette },
    { "RealizePalette",          mib_RealizePalette },
    { "GetSystemPaletteEntries", mib_GetSystemPaletteEntries },
    { "SelectObject",            mib_SelectObject },
    { "DeleteObject",            mib_DeleteObject },
    { "DeleteDC",                mib_DeleteDC },
    { "SetDIBColorTable",        mib_SetDIBColorTable },
    { "BitBlt",                  mib_BitBlt },
    { "StretchBlt",              mib_StretchBlt },
    { "GetKeyboardType",         mib_GetKeyboardType },
    { "SetKeyboardState",        mib_SetKeyboardState },
    { "UnregisterClassA",        mib_UnregisterClassA },
    { "UnrealizeObject",         mib_UnrealizeObject },
    { "GdiFlush",                mib_GdiFlush },
    { "GetBitmapBits",           mib_GetBitmapBits },
    { "GetDIBits",               mib_GetDIBits },
    { "SetDIBitsToDevice",       mib_SetDIBitsToDevice },
    { NULL, NULL },
};

/* ---- Frame presentation, optional capture, and scripted smoke-test input ---- */
static uint64_t g_last_hash      = 0;
static uint64_t g_last_save_ns   = 0;
static int      g_saved_frames   = 0;
static int      g_hook_calls     = 0;
static int      g_flip_calls     = 0;
static uint64_t g_start_ns       = 0;
static uint64_t g_first_game_ns  = 0;
static int      g_script_stage   = 0;

static void on_dd_primary(void) {
    g_hook_calls++;
    if (hle_dd_flipping()) g_flip_calls++;

    if (g_screen_primary_hook) g_screen_primary_hook();

    const uint8_t *px = NULL;
    const uint32_t *pal = NULL;
    int w = 0, h = 0, pitch = 0, bpp = 0;
    unsigned seq = 0;
    if (!hle_dd_frame(&px, &w, &h, &pitch, &bpp, &pal, &seq) || !px || w <= 0 || h <= 0) return;

    int is_avi = mib_avi_active();
    uint64_t now_ns = hle_mono_ns();

    /* Track first non-AVI rendered menu frame for --auto-play timing */
    if (!is_avi && !g_first_game_ns && bpp == 8) {
        int nb = 0;
        for (int y = 0; y < h; y += 8) {
            const uint8_t *row = px + (size_t)y * (size_t)pitch;
            for (int x = 0; x < w; x += 8) {
                uint32_t e = pal ? pal[row[x]] : g_sys_pal_dd[row[x]];
                if (e & 0x00FFFFFFu) nb++;
            }
        }
        if (nb > 20) g_first_game_ns = now_ns;
    }

    if (!g_capture_dir[0] || g_saved_frames >= 64) return;

    uint64_t hval = 14695981039346656037ull;
    int nonblack = 0;
    if (bpp == 8) {
        for (int y = 0; y < h; y++) {
            const uint8_t *row = px + (size_t)y * (size_t)pitch;
            for (int x = 0; x < w; x++) {
                uint32_t e = pal ? pal[row[x]] : g_sys_pal_dd[row[x]];
                uint32_t rgb = e & 0x00FFFFFFu;
                if (rgb) nonblack++;
                hval ^= rgb;
                hval *= 1099511628211ull;
            }
        }
    } else if (bpp == 32) {
        for (int y = 0; y < h; y++) {
            const uint8_t *row = px + (size_t)y * (size_t)pitch;
            for (int x = 0; x < w; x++) {
                uint32_t rgb = ((uint32_t)row[x * 4 + 2] << 16) | ((uint32_t)row[x * 4 + 1] << 8) | row[x * 4 + 0];
                if (rgb) nonblack++;
                hval ^= rgb;
                hval *= 1099511628211ull;
            }
        }
    } else {
        return;
    }

    int min_gap_ok = (g_saved_frames < 16) || ((now_ns - g_last_save_ns) >= 300000000ull);
    if (nonblack > 200 && hval != g_last_hash && min_gap_ok) {
        g_last_hash = hval;
        g_last_save_ns = now_ns;
        char path[1200];
        snprintf(path, sizeof path, "%s/%s_%03d_seq%04u.ppm",
                 g_capture_dir, is_avi ? "avi" : "frame", g_saved_frames, seq);
        FILE *f = fopen(path, "wb");
        if (f) {
            fprintf(f, "P6\n%d %d\n255\n", w, h);
            uint8_t *rgbrow = (uint8_t *)malloc((size_t)w * 3u);
            for (int y = 0; y < h; y++) {
                const uint8_t *row = px + (size_t)y * (size_t)pitch;
                for (int x = 0; x < w; x++) {
                    if (bpp == 8) {
                        uint32_t e = pal ? pal[row[x]] : g_sys_pal_dd[row[x]];
                        rgbrow[x * 3 + 0] = (uint8_t)(e & 0xFFu);
                        rgbrow[x * 3 + 1] = (uint8_t)((e >> 8) & 0xFFu);
                        rgbrow[x * 3 + 2] = (uint8_t)((e >> 16) & 0xFFu);
                    } else {
                        rgbrow[x * 3 + 0] = row[x * 4 + 2];
                        rgbrow[x * 3 + 1] = row[x * 4 + 1];
                        rgbrow[x * 3 + 2] = row[x * 4 + 0];
                    }
                }
                fwrite(rgbrow, 1, (size_t)w * 3u, f);
            }
            free(rgbrow);
            fclose(f);
            double sec = (double)(now_ns - g_start_ns) / 1e9;
            fprintf(stderr, "[capture] %s (%dx%d %dbpp, nonblack=%d, t=%.2fs)\n",
                    path, w, h, bpp, nonblack, sec);
            g_saved_frames++;
        }
    }
}

/* Skip active AVI cutscene immediately on Space (SDL_SCANCODE_SPACE=44) or Escape (41) */
static int on_screen_key(int sdl_scancode, int down) {
    if (down && mib_avi_active() && (sdl_scancode == 41 || sdl_scancode == 44 || sdl_scancode == 40)) {
        mib_avi_stop();
        return 1;
    }
    return 0;
}

static void on_pump_poll(void) {
    if (!g_auto_play || !g_first_game_ns) return;
    double since = (double)(hle_mono_ns() - g_first_game_ns) / 1e9;
    if (g_script_stage == 0 && since >= 0.6) {
        g_script_stage = 1;
        fprintf(stderr, "[auto-play] +%.2fs hovering NUOVA PARTITA (200, 82)\n", since);
        hle_input_mouse(0x0200u, 200, 82);
    } else if (g_script_stage == 1 && since >= 1.2) {
        g_script_stage = 2;
        fprintf(stderr, "[auto-play] +%.2fs clicking NUOVA PARTITA (200, 82)\n", since);
        hle_input_mouse(0x0201u, 200, 82);
    } else if (g_script_stage == 2 && since >= 1.45) {
        g_script_stage = 3;
        hle_input_mouse(0x0202u, 200, 82);
    } else if (g_script_stage == 3 && since >= 5.0) {
        g_script_stage = 4;
        fprintf(stderr, "[auto-play] +%.2fs holding VK_UP (Level 1 3D walk)\n", since);
        hle_input_key(1, 0x26u, 0x48u);
    } else if (g_script_stage == 4 && since >= 8.5) {
        g_script_stage = 5;
        fprintf(stderr, "[auto-play] +%.2fs releasing VK_UP\n", since);
        hle_input_key(0, 0x26u, 0x48u);
    }
}

static void print_summary(const char *reason) {
    double elapsed = (double)(hle_mono_ns() - g_start_ns) / 1e9;
    double fps = (elapsed > 0.0) ? ((double)g_flip_calls / elapsed) : 0.0;
    fprintf(stderr,
            "\n[mib-host] %s after %.2fs: flips=%d (%.1f avg FPS), dd_hooks=%d, captures=%d, "
            "audio=%llu/%llu nonzero frames (peak=%d @ %dHz), last_func=0x%08X, last_import=%s\n",
            reason, elapsed, g_flip_calls, fps, g_hook_calls, g_saved_frames,
            (unsigned long long)g_audio_nonzero_frames, (unsigned long long)g_audio_total_frames,
            g_audio_peak_abs, g_audio_rate,
            g_cur_func, g_cur_import ? g_cur_import : "(none)");
    fflush(stderr);
}

static void *watchdog_thread(void *arg) {
    (void)arg;
    sleep((unsigned)g_max_sec);
    print_summary("Watchdog timeout");
    _exit(0);
}

static uint32_t mib_resolve(const char *name) {
    if (strncasecmp(name, "rwl21.dll#", 10) == 0) {
        uint16_t ord = (uint16_t)atoi(name + 10);
        uint32_t va = pe_export_by_ordinal(BASE_RWL21, ord);
        if (!va) fprintf(stderr, "[mib-host] ERROR: RWL21.DLL ordinal #%u not found\n", ord);
        return va;
    }
    return hle_resolve_or_stub(name);
}

static void on_guest_exit(int code) {
    mib_avi_close();
    char buf[64];
    snprintf(buf, sizeof buf, "Guest ExitProcess(%d)", code);
    print_summary(buf);
}

void recomp_syscall(int vector) {
    hle_fatal("unexpected guest int 0x%X in func 0x%08X", vector, g_cur_func);
}

static void usage(const char *prog) {
    fprintf(stderr,
        "Usage: %s [options]\n"
        "  --game-dir <dir>       Installed Men in Black directory (default: $MIB_GAME_DIR or ./game)\n"
        "  --cd-dir <dir>         Optional disc/Movies directory for D:\\ (default: same as --game-dir)\n"
        "  --skip-movies          Skip AVI cutscenes immediately\n"
        "  --max-movie-sec <N>    Cap each AVI cutscene to N seconds (for automated tests)\n"
        "  --fullscreen           Start in fullscreen mode (F11 toggles)\n"
        "  --headless             Run without opening an SDL2 window\n"
        "  --auto-play            Run scripted Main Menu -> New Game -> Level 1 walk sequence\n"
        "  --max-sec <N>          Exit cleanly after N seconds (watchdog for smoke tests)\n"
        "  --capture-dir <dir>    Save distinct rendered 640x480 frames as PPMs\n"
        "  --trace                Enable verbose win32hle API trace\n"
        "  -h, --help             Show this message\n",
        prog);
}

int main(int argc, char **argv) {
    const char *env_game = getenv("MIB_GAME_DIR");
    snprintf(g_game_dir, sizeof g_game_dir, "%s", (env_game && *env_game) ? env_game : "./game");
    const char *env_cd = getenv("MIB_CD_DIR");
    if (env_cd && *env_cd) snprintf(g_cd_dir, sizeof g_cd_dir, "%s", env_cd);

    const char *vid_drv = getenv("SDL_VIDEODRIVER");
    if (vid_drv && !strcmp(vid_drv, "dummy")) g_headless = 1;

    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--game-dir") && i + 1 < argc) {
            snprintf(g_game_dir, sizeof g_game_dir, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--cd-dir") && i + 1 < argc) {
            snprintf(g_cd_dir, sizeof g_cd_dir, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--capture-dir") && i + 1 < argc) {
            snprintf(g_capture_dir, sizeof g_capture_dir, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--max-sec") && i + 1 < argc) {
            g_max_sec = atoi(argv[++i]);
        } else if (!strcmp(argv[i], "--max-movie-sec") && i + 1 < argc) {
            g_max_movie_sec = atof(argv[++i]);
        } else if (!strcmp(argv[i], "--skip-movies")) {
            g_skip_movies = 1;
        } else if (!strcmp(argv[i], "--fullscreen")) {
            g_fullscreen = 1;
        } else if (!strcmp(argv[i], "--headless")) {
            g_headless = 1;
        } else if (!strcmp(argv[i], "--auto-play")) {
            g_auto_play = 1;
        } else if (!strcmp(argv[i], "--trace")) {
            win32hle_trace = 1;
        } else if (!strcmp(argv[i], "-h") || !strcmp(argv[i], "--help")) {
            usage(argv[0]);
            return 0;
        } else {
            fprintf(stderr, "Unknown option: %s\n", argv[i]);
            usage(argv[0]);
            return 2;
        }
    }

    char *abs_game = realpath(g_game_dir, NULL);
    if (!abs_game) {
        fprintf(stderr, "[mib-host] ERROR: --game-dir \"%s\" does not exist\n", g_game_dir);
        return 1;
    }
    snprintf(g_game_dir, sizeof g_game_dir, "%s", abs_game);
    free(abs_game);
    if (!g_cd_dir[0]) {
        snprintf(g_cd_dir, sizeof g_cd_dir, "%s", g_game_dir);
    } else {
        char *abs_cd = realpath(g_cd_dir, NULL);
        if (abs_cd) {
            snprintf(g_cd_dir, sizeof g_cd_dir, "%s", abs_cd);
            free(abs_cd);
        }
    }

    if (g_capture_dir[0]) mkdir(g_capture_dir, 0755);

    {
        char mdir[1024], mfile[1024];
        if ((find_entry_ci(g_cd_dir, "Movies", mdir, sizeof mdir) &&
             find_entry_ci(mdir, "Gigawatt.avi", mfile, sizeof mfile)) ||
            (find_entry_ci(g_game_dir, "Movies", mdir, sizeof mdir) &&
             find_entry_ci(mdir, "Gigawatt.avi", mfile, sizeof mfile))) {
            g_has_movies = 1;
        } else {
            fprintf(stderr, "[mib-host] Note: Movies/Gigawatt.avi not found; pass --cd-dir <disc-dir> for AVI cutscenes\n");
        }
    }

    char p_mib[1024], p_rwl[1024], p_rwdl[1024];
    if (!locate_game_binary(g_game_dir, "MiB.exe", p_mib, sizeof p_mib) ||
        !locate_game_binary(g_game_dir, "RWL21.DLL", p_rwl, sizeof p_rwl) ||
        !locate_game_binary(g_game_dir, "RWDL8D21.DLL", p_rwdl, sizeof p_rwdl)) {
        fprintf(stderr,
                "[mib-host] ERROR: Could not locate MiB.exe, RWL21.DLL, and RWDL8D21.DLL in \"%s\" "
                "(or \"%s/Program DLLs\").\n", g_game_dir, g_game_dir);
        return 1;
    }

    signal(SIGSEGV, crash_handler);
    signal(SIGFPE,  crash_handler);
    signal(SIGABRT, crash_handler);
    signal(SIGBUS,  crash_handler);

    g_start_ns = hle_mono_ns();
    hle_mem_init();
    hle_mark_main_thread();
    hle_on_exit   = on_guest_exit;
    hle_audio_tap = on_audio_tap;
    init_win95_sys_palette();

    /* Save underlying shims before registering our overrides first (first-registered wins) */
    g_orig_LoadLibraryA      = find_orig_shim("LoadLibraryA");
    g_orig_GetProcAddress    = find_orig_shim("GetProcAddress");
    g_orig_SendMessageA      = find_orig_shim("SendMessageA");
    g_orig_MessageBoxA       = find_orig_shim("MessageBoxA");
    g_orig_LoadImageA        = find_orig_shim("LoadImageA");
    g_orig_FindFirstFileA    = find_orig_shim("FindFirstFileA");
    g_orig_FindClose         = find_orig_shim("FindClose");
    g_orig_CreatePalette     = find_orig_shim("CreatePalette");
    g_orig_SetPaletteEntries = find_orig_shim("SetPaletteEntries");
    g_orig_SelectPalette     = find_orig_shim("SelectPalette");
    g_orig_RealizePalette    = find_orig_shim("RealizePalette");
    g_orig_SelectObject      = find_orig_shim("SelectObject");
    g_orig_DeleteObject      = find_orig_shim("DeleteObject");
    g_orig_DeleteDC          = find_orig_shim("DeleteDC");
    g_orig_SetDIBColorTable  = find_orig_shim("SetDIBColorTable");
    g_orig_BitBlt            = find_orig_shim("BitBlt");
    g_orig_StretchBlt        = find_orig_shim("StretchBlt");

    win32hle_register(g_mib_shims);
    win32hle_register(win32hle_kernel32);
    win32hle_register(win32hle_kernel32_ext);
    win32hle_register(win32hle_kernel32_crt);
    win32hle_register(win32hle_module);
    win32hle_register(win32hle_eh32);
    win32hle_register(win32hle_gdidc);
    win32hle_register(win32hle_gdi32);
    win32hle_register(win32hle_user32);
    win32hle_register(win32hle_winmm);
    win32hle_register(win32hle_lz32);
    win32hle_register(win32hle_wsock32);
    win32hle_register(win32hle_ole32);
    win32hle_register(win32hle_storage);
    win32hle_register(win32hle_advapi32);
    win32hle_register(win32hle_dsound);
    win32hle_register(win32hle_ddraw);
    win32hle_register(win32hle_dinput);
    win32hle_register(win32hle_bink);
    win32hle_register(win32hle_mss);
    hle_dsound_register_com();

    /* Map drives: C:\ = installed game, D:\ = disc/Movies root */
    hle_set_drive('C', g_game_dir);
    hle_set_drive('D', g_cd_dir);
    if (chdir(g_game_dir) != 0) perror("[mib-host] chdir game_dir");
    hle_set_command_line("\"C:\\MiB.exe\"");

    /* Seed HKLM registry keys read by InitPathsAndRegistry (0x00412170) */
    hle_reg_set_string(0x80000002u, "Software\\Gigawatt Studios\\Men in Black", "PUBLISHER", "Gremlin Interactive");
    hle_reg_set_string(0x80000002u, "Software\\Gremlin Interactive\\Men in Black\\1.0", "PATH", "C:\\");
    hle_reg_set_string(0x80000002u, "Software\\Gremlin Interactive\\Men in Black\\1.0", "CDROM", "D:\\");
    hle_reg_set_dword (0x80000002u, "Software\\Gremlin Interactive\\Men in Black\\1.0", "SETUP", 3u);

    /* Map & relocate retail PEs in memory at their lifted fixed VAs */
    if (mib_pe_map_fixed(p_mib,  BASE_MIB,    &g_mib)  != 0) return 1;
    if (mib_pe_map_fixed(p_rwl,  BASE_RWL21,  &g_rwl)  != 0) return 1;
    if (mib_pe_map_fixed(p_rwdl, BASE_RWDL8D, &g_rwdl) != 0) return 1;

    hle_module_add("C:\\MiB.exe",      g_mib.base,  g_mib.resource_rva,  g_mib.resource_size,  1);
    hle_module_add("C:\\RWL21.DLL",    g_rwl.base,  g_rwl.resource_rva,  g_rwl.resource_size,  0);
    hle_module_add("C:\\RWDL8D21.DLL", g_rwdl.base, g_rwdl.resource_rva, g_rwdl.resource_size, 0);

    /* Bind IATs (DLLs first, then MiB.exe so ordinal imports resolve into RWL21.DLL) */
    int u_rwdl = recomp_pe_bind(&g_rwdl, hle_resolve_or_stub);
    int u_rwl  = recomp_pe_bind(&g_rwl,  hle_resolve_or_stub);
    int u_mib  = recomp_pe_bind(&g_mib,  mib_resolve);
    fprintf(stderr, "[mib-host] Bound IATs: RWDL8D21(unres=%d) RWL21(unres=%d) MiB(unres=%d) dispatch=%u\n",
            u_rwdl, u_rwl, u_mib, recomp_dispatch_count);

    /* Open SDL2 window (or headless pump) FIRST, then chain our primary hook */
    hle_screen_key_hook  = on_screen_key;
    hle_screen_poll_hook = on_pump_poll;
    if (hle_screen_open("Men in Black (mib-recomp)", g_fullscreen, g_headless) != 0) {
        fprintf(stderr, "[mib-host] WARNING: hle_screen_open failed; continuing headless\n");
    }
    g_screen_primary_hook = hle_dd_primary_hook;
    hle_dd_primary_hook   = on_dd_primary;

    if (g_max_sec > 0) {
        pthread_t wt;
        pthread_create(&wt, NULL, watchdog_thread, NULL);
        pthread_detach(wt);
    }

    /* Run DllMain(DLL_PROCESS_ATTACH) on both lifted RenderWare DLLs */
    uint32_t dll_args[3] = { g_rwdl.base, 1u, 0u };
    uint32_t r1 = hle_call_guest(g_rwdl.entry, 3, dll_args);
    dll_args[0] = g_rwl.base;
    uint32_t r2 = hle_call_guest(g_rwl.entry, 3, dll_args);
    fprintf(stderr, "[mib-host] DllMain: RWDL8D21 -> %u, RWL21 -> %u\n", r1, r2);

    /* Boot MiB.exe */
    fprintf(stderr, "[mib-host] Booting MiB.exe (0x%08X) from \"%s\"\n", g_mib.entry, g_game_dir);
    uint32_t noargs[1] = { 0 };
    uint32_t rc = hle_call_guest(g_mib.entry, 0, noargs);
    mib_avi_close();
    print_summary("Returned from WinMainCRTStartup");
    return (int)rc;
}
