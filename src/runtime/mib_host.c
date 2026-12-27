/*
 * Hand-written Linux and MinGW-w64 HLE_BASED host for Men in Black: The Game (1997).
 * NOT auto-generated.
 *
 * Maps the user's retail (or MIBDEMO) PE32 binaries directly from --game-dir
 * (relocating RWL21.DLL to 0x10400000 and RWDL8D21.DLL to 0x11000000 in memory
 * via their PE .reloc tables), binds all Win32 + RenderWare imports, and runs
 * MiB.exe against sp00nznet/pcrecomp's win32hle runtime.
 *
 * Supports:
 *   - Multi-language RT_STRING LCID selection (--lang auto|en|it|de|fr|ru)
 *   - Multi-edition & demo auto-detection (MiB.exe / MIBDEMO.EXE, Gremlin / SouthPeak)
 *   - Isolated save/config overlay (--save-dir)
 *   - FFmpeg MS Video 1 AVI cutscene playback (with clean no-FFmpeg fallback)
 *   - Modern display comfort (--scale, --integer-scale, --scale-mode, --aspect, --bars,
 *     live Alt+Enter / F11 fullscreen toggle)
 *   - SDL2 GameController -> WINMM joyGetPos/joyGetDevCapsA + keyboard action bridge
 *   - Deterministic headless automation (--script, --capture-dir, --test-gamepad)
 */
#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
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

#include <SDL2/SDL.h>

#include "win32hle.h"
#include "pe_format.h"
#include "pe_loader.h"
#include "mib_avi.h"
#include "mib_build.h"
#include "mib_identity.h"

#ifdef _WIN32
/* MinGW's CRT has no strcasestr. These tests only look for ASCII markers. */
static const char *mib_find_ci(const char *text, const char *key) {
    size_t n = strlen(key);
    if (!n) return text;
    for (; *text; ++text) if (!strncasecmp(text, key, n)) return text;
    return NULL;
}
#define strcasestr mib_find_ci
#endif

#define BASE_MIB        0x00400000u
#define BASE_RWL21      0x10400000u
#define BASE_RWDL8D     0x11000000u
#define DUMMY_MCI_HWND  0x0000BEEFu
#define DUMMY_FIND_HND  0x0000F1D0u
#define PAGE_SIZE_PE    0x1000u

#define LCID_DE         0x0407u
#define LCID_EN         0x0409u
#define LCID_FR         0x040Cu
#define LCID_IT         0x0410u
#define LCID_RU         0x0419u

static pe_image g_mib, g_rwl, g_rwdl;

/* CLI configuration */
static char     g_game_dir[1024];
static char     g_cd_dir[1024];
static char     g_save_dir[1024];
static char     g_capture_dir[1024];
static char     g_script_path[1024];
static char     g_lang_arg[32]      = "auto";
static char     g_publisher_arg[64] = "";
static char     g_scale_mode[32]    = "sharp";
static uint16_t g_target_lcid       = LCID_EN;
static int      g_has_movies        = 0;
static int      g_movies_in_game    = 0;
static int      g_demo_mode         = 0;
static int      g_headless          = 0;
static int      g_fullscreen        = 0;
static int      g_scale_factor      = 2;
static int      g_integer_scale     = 0;
static int      g_aspect_stretch    = 0;
static int      g_bars_blur         = 0;
static int      g_gamepad_enabled   = 1;
static int      g_test_gamepad      = 0;
static int      g_dump_strings      = 0;
static int      g_skip_movies       = 0;
static double   g_max_movie_sec     = 0.0;
static int      g_max_sec           = 0;
static int      g_auto_play         = 0;

/* Saved underlying win32hle shims (overridden cleanly via first-registered wins) */
static recomp_func_t g_orig_LoadLibraryA;
static recomp_func_t g_orig_GetProcAddress;
static recomp_func_t g_orig_LoadStringA;
static recomp_func_t g_orig_CreateFileA;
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
        win32hle_winmm, NULL
    };
    for (int i = 0; tables[i]; i++) {
        recomp_func_t fn = find_shim_in(tables[i], name);
        if (fn) return fn;
    }
    fprintf(stderr, "[mib-host] FATAL: underlying win32hle shim '%s' not found\n", name);
    exit(1);
}

/* ---- Directory & case-insensitive file helpers ---- */
static int mkdir_p(const char *path) {
    char tmp[1024];
    snprintf(tmp, sizeof tmp, "%s", path);
    size_t len = strlen(tmp);
    while (len > 1 && tmp[len - 1] == '/') tmp[--len] = 0;
    for (char *p = tmp + 1; *p; p++) {
        if (*p == '/') {
            *p = 0;
            if (mkdir(tmp, 0755) != 0 && errno != EEXIST) return -1;
            *p = '/';
        }
    }
    if (mkdir(tmp, 0755) != 0 && errno != EEXIST) return -1;
    return 0;
}

static int find_entry_ci(const char *dir, const char *want, char *out, size_t outsz) {
    if (!dir || !*dir) return 0;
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
    if (find_entry_ci(game_dir, "Shared DLLs", sub, sizeof sub)) {
        if (find_entry_ci(sub, filename, out, outsz)) return 1;
    }
    return 0;
}

/* ---- Language / LCID detection & PE .rsrc RT_STRING lookup ---- */
static const char *lcid_tag(uint16_t lcid) {
    switch (lcid) {
        case LCID_DE: return "de";
        case LCID_EN: return "en";
        case LCID_FR: return "fr";
        case LCID_IT: return "it";
        case LCID_RU: return "ru";
        default:      return "unknown";
    }
}

static int parse_lang_name(const char *s, uint16_t *out) {
    if (!s || !*s) return 0;
    if (!strcasecmp(s, "en") || !strcasecmp(s, "english")) { *out = LCID_EN; return 1; }
    if (!strcasecmp(s, "it") || !strcasecmp(s, "italian")) { *out = LCID_IT; return 1; }
    if (!strcasecmp(s, "de") || !strcasecmp(s, "german"))  { *out = LCID_DE; return 1; }
    if (!strcasecmp(s, "fr") || !strcasecmp(s, "french"))  { *out = LCID_FR; return 1; }
    if (!strcasecmp(s, "ru") || !strcasecmp(s, "russian")) { *out = LCID_RU; return 1; }
    return 0;
}

static int lcid_from_setup_lid(const char *dir, uint16_t *out) {
    char p[1024];
    if (!find_entry_ci(dir, "setup.lid", p, sizeof p)) return 0;
    FILE *f = fopen(p, "rb");
    if (!f) return 0;
    char buf[256];
    size_t n = fread(buf, 1, sizeof buf - 1, f);
    fclose(f);
    buf[n] = 0;
    if (strstr(buf, "0010")) { *out = LCID_IT; return 1; }
    if (strstr(buf, "0007")) { *out = LCID_DE; return 1; }
    if (strstr(buf, "000c") || strstr(buf, "000C")) { *out = LCID_FR; return 1; }
    if (strstr(buf, "0019")) { *out = LCID_RU; return 1; }
    if (strstr(buf, "0009")) { *out = LCID_EN; return 1; }
    return 0;
}

static uint16_t resolve_target_lcid(const char *lang_arg, const char *game_dir, const char *cd_dir) {
    uint16_t lcid = LCID_EN;
    if (lang_arg && strcasecmp(lang_arg, "auto") != 0) {
        if (parse_lang_name(lang_arg, &lcid)) return lcid;
    }
    const char *env = getenv("LC_ALL");
    if (!env || !*env) env = getenv("LC_MESSAGES");
    if (!env || !*env) env = getenv("LANG");
    if (env && *env && strcasecmp(env, "C") != 0 && strncasecmp(env, "C.", 2) != 0 &&
        strcasecmp(env, "POSIX") != 0) {
        if (!strncasecmp(env, "it", 2)) return LCID_IT;
        if (!strncasecmp(env, "de", 2)) return LCID_DE;
        if (!strncasecmp(env, "fr", 2)) return LCID_FR;
        if (!strncasecmp(env, "ru", 2)) return LCID_RU;
        if (!strncasecmp(env, "en", 2)) return LCID_EN;
    }
    if (lcid_from_setup_lid(cd_dir, &lcid))   return lcid;
    if (lcid_from_setup_lid(game_dir, &lcid)) return lcid;
    /* A full data install may omit the original disc's Setup.lid. Use
     * the verified translation's language before the general fallback. */
    if (!strcmp(MIB_BUILD_ID, "retail-it-1.00")) return LCID_IT;
    return LCID_EN;
}

static void detect_publisher(const char *game_dir, const char *cd_dir, char *out, size_t outsz) {
    if (g_publisher_arg[0]) {
        snprintf(out, outsz, "%s", g_publisher_arg);
        return;
    }
    const char *dirs[2] = { game_dir, cd_dir };
    const char *files[2] = { "DATA.TAG", "README.TXT" };
    for (int d = 0; d < 2; d++) {
        for (int k = 0; k < 2; k++) {
            char p[1024];
            if (!find_entry_ci(dirs[d], files[k], p, sizeof p)) continue;
            FILE *f = fopen(p, "rb");
            if (!f) continue;
            char buf[4096];
            size_t n = fread(buf, 1, sizeof buf - 1, f);
            fclose(f);
            buf[n] = 0;
            if (strcasestr(buf, "SouthPeak")) {
                snprintf(out, outsz, "SouthPeak Interactive");
                return;
            }
            if (strcasestr(buf, "Gremlin")) {
                snprintf(out, outsz, "Gremlin Interactive");
                return;
            }
        }
    }
    snprintf(out, outsz, "Gremlin Interactive");
}

static uint8_t utf16_to_cp1252(uint16_t u) {
    if (u < 0x80u) return (uint8_t)u;
    if (u >= 0xA0u && u <= 0xFFu) return (uint8_t)u;
    switch (u) {
        case 0x20ACu: return 0x80u;
        case 0x2018u: return 0x91u;
        case 0x2019u: return 0x92u;
        case 0x201Cu: return 0x93u;
        case 0x201Du: return 0x94u;
        case 0x2013u: return 0x96u;
        case 0x2014u: return 0x97u;
        case 0x2122u: return 0x99u;
        case 0x2026u: return 0x85u;
        default:      return (uint8_t)'?';
    }
}

static uint32_t rsrc_dir_find_id(uint32_t dir_va, uint32_t want_id) {
    uint32_t n_named = MEM16(dir_va + 12u);
    uint32_t n_id    = MEM16(dir_va + 14u);
    for (uint32_t i = n_named; i < n_named + n_id; i++) {
        uint32_t e = dir_va + 16u + i * 8u;
        uint32_t id = MEM32(e);
        if (!(id & 0x80000000u) && id == want_id) return MEM32(e + 4u);
    }
    return 0xFFFFFFFFu;
}

static uint32_t rsrc_find_string_block(const pe_image *img, uint32_t block_id,
                                       uint16_t want_lcid, uint16_t *got_lcid,
                                       uint32_t *out_size) {
    if (!img || !img->base || !img->resource_rva) return 0;
    uint32_t root = img->base + img->resource_rva;
    uint32_t t = rsrc_dir_find_id(root, 6u /* RT_STRING */);
    if (t == 0xFFFFFFFFu || !(t & 0x80000000u)) return 0;
    uint32_t b = rsrc_dir_find_id(root + (t & 0x7FFFFFFFu), block_id);
    if (b == 0xFFFFFFFFu || !(b & 0x80000000u)) return 0;

    uint32_t ldir = root + (b & 0x7FFFFFFFu);
    uint32_t n_named = MEM16(ldir + 12u);
    uint32_t n_id    = MEM16(ldir + 14u);

    uint32_t best_off = 0xFFFFFFFFu;
    uint16_t best_lcid = 0;
    int best_rank = 0;

    for (uint32_t i = n_named; i < n_named + n_id; i++) {
        uint32_t e = ldir + 16u + i * 8u;
        uint32_t lcid = MEM32(e);
        uint32_t off  = MEM32(e + 4u);
        if ((lcid & 0x80000000u) || (off & 0x80000000u)) continue;
        int rank = 1;
        if (lcid == want_lcid) rank = 4;
        else if ((lcid & 0x3FFu) == (want_lcid & 0x3FFu)) rank = 3;
        else if (lcid == LCID_EN) rank = 2;
        if (rank > best_rank) {
            best_rank = rank;
            best_off  = off;
            best_lcid = (uint16_t)lcid;
            if (rank == 4) break;
        }
    }
    if (best_off == 0xFFFFFFFFu) return 0;
    uint32_t data_entry = root + best_off;
    uint32_t rva = MEM32(data_entry);
    uint32_t sz  = MEM32(data_entry + 4u);
    if (!rva || !sz) return 0;
    if (got_lcid) *got_lcid = best_lcid;
    if (out_size) *out_size = sz;
    return img->base + rva;
}

static int load_string_lcid(const pe_image *img, uint32_t id, uint16_t want_lcid,
                            char *buf, int bufsz, uint16_t *got_lcid) {
    if (!buf || bufsz <= 0) return 0;
    buf[0] = 0;
    uint32_t sz = 0;
    uint32_t p = rsrc_find_string_block(img, id / 16u + 1u, want_lcid, got_lcid, &sz);
    if (!p || sz < 2u) return 0;
    uint32_t end = p + sz;
    for (uint32_t k = 0; k < (id % 16u); k++) {
        if (p + 2u > end) return 0;
        uint32_t slen = MEM16(p);
        p += 2u + slen * 2u;
    }
    if (p + 2u > end) return 0;
    uint32_t slen = MEM16(p);
    p += 2u;
    int out = 0;
    for (uint32_t i = 0; i < slen && out < bufsz - 1 && p + 2u * i + 2u <= end; i++) {
        buf[out++] = (char)utf16_to_cp1252(MEM16(p + 2u * i));
    }
    buf[out] = 0;
    return out;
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

/* ---- Stage 5: SDL2 GameController -> WINMM joyGetPos/joyGetDevCapsA + keyboard bridge ---- */
#define MMSYSERR_NOERROR  0u
#define MMSYSERR_BADDEVID 2u
#define MMSYSERR_INVALPRM 11u
#define JOYERR_UNPLUGGED  167u
#define PAD_DEADZONE      8000
#define PAD_TRIG_THRESH   10000

typedef struct {
    int      connected;
    char     name[64];
    int16_t  lx, ly, rx, ry;
    int16_t  lt, rt;
    uint32_t buttons; /* bit 0=A, 1=B, 2=X, 3=Y, 4=LB, 5=RB, 6=Back, 7=Start, 8=LS, 9=RS */
    int      dpad_up, dpad_down, dpad_left, dpad_right;
} mib_pad_state_t;

static SDL_GameController *g_sdl_pad = NULL;
static SDL_JoystickID      g_sdl_pad_id = -1;
static mib_pad_state_t     g_pad_state;
static int                 g_pad_synthetic = 0;
static uint32_t            g_pad_key_mask  = 0;

/* Keyboard bridge bits (edge-tracked so idle controller never overrides keyboard) */
enum {
    PK_UP     = 1u << 0,
    PK_DOWN   = 1u << 1,
    PK_LEFT   = 1u << 2,
    PK_RIGHT  = 1u << 3,
    PK_FIRE   = 1u << 4, /* VK_MENU (Alt) */
    PK_AIM    = 1u << 5, /* VK_CONTROL */
    PK_RUN    = 1u << 6, /* VK_SHIFT */
    PK_ACTION = 1u << 7, /* VK_SPACE */
    PK_INV    = 1u << 8, /* VK_CAPITAL */
    PK_NEXTW  = 1u << 9, /* VK_PRIOR (PgUp) */
    PK_ROLL   = 1u << 10,/* VK_DELETE */
    PK_MENU   = 1u << 11,/* VK_ESCAPE */
};

static void pad_set_key_bit(uint32_t bit, int want, uint32_t vk, uint32_t scan) {
    int was = (g_pad_key_mask & bit) != 0;
    if (want && !was) {
        g_pad_key_mask |= bit;
        if (bit == PK_MENU && mib_avi_active()) {
            mib_avi_stop();
        } else {
            hle_input_key(1, vk, scan);
        }
    } else if (!want && was) {
        g_pad_key_mask &= ~bit;
        hle_input_key(0, vk, scan);
    }
}

static void gamepad_apply_bridge(const mib_pad_state_t *st) {
    if (!st || !st->connected) {
        if (g_pad_key_mask) {
            pad_set_key_bit(PK_UP,     0, 0x26u, 0x48u);
            pad_set_key_bit(PK_DOWN,   0, 0x28u, 0x50u);
            pad_set_key_bit(PK_LEFT,   0, 0x25u, 0x4Bu);
            pad_set_key_bit(PK_RIGHT,  0, 0x27u, 0x4Du);
            pad_set_key_bit(PK_FIRE,   0, 0x12u, 0x38u);
            pad_set_key_bit(PK_AIM,    0, 0x11u, 0x1Du);
            pad_set_key_bit(PK_RUN,    0, 0x10u, 0x2Au);
            pad_set_key_bit(PK_ACTION, 0, 0x20u, 0x39u);
            pad_set_key_bit(PK_INV,    0, 0x14u, 0x3Au);
            pad_set_key_bit(PK_NEXTW,  0, 0x24u, 0x47u);
            pad_set_key_bit(PK_ROLL,   0, 0x21u, 0x49u);
            pad_set_key_bit(PK_MENU,   0, 0x1Bu, 0x01u);
        }
        return;
    }

    int up    = st->dpad_up    || st->ly < -PAD_DEADZONE;
    int down  = st->dpad_down  || st->ly >  PAD_DEADZONE;
    int left  = st->dpad_left  || st->lx < -PAD_DEADZONE;
    int right = st->dpad_right || st->lx >  PAD_DEADZONE;
    int fire  = ((st->buttons & (1u << 2)) != 0) || (st->rt > PAD_TRIG_THRESH);
    int aim   = ((st->buttons & (1u << 4)) != 0) || (st->lt > PAD_TRIG_THRESH);
    int run   = ((st->buttons & ((1u << 1) | (1u << 8))) != 0);
    int act   = ((st->buttons & (1u << 0)) != 0);
    int inv   = ((st->buttons & (1u << 3)) != 0);
    int nextw = ((st->buttons & (1u << 5)) != 0);
    int roll  = ((st->buttons & (1u << 6)) != 0);
    int menu  = ((st->buttons & (1u << 7)) != 0);

    pad_set_key_bit(PK_UP,     up,    0x26u, 0x48u);
    pad_set_key_bit(PK_DOWN,   down,  0x28u, 0x50u);
    pad_set_key_bit(PK_LEFT,   left,  0x25u, 0x4Bu);
    pad_set_key_bit(PK_RIGHT,  right, 0x27u, 0x4Du);
    pad_set_key_bit(PK_FIRE,   fire,  0x12u, 0x38u);
    pad_set_key_bit(PK_AIM,    aim,   0x11u, 0x1Du);
    pad_set_key_bit(PK_RUN,    run,   0x10u, 0x2Au);
    pad_set_key_bit(PK_ACTION, act,   0x20u, 0x39u);
    pad_set_key_bit(PK_INV,    inv,   0x14u, 0x3Au);
    pad_set_key_bit(PK_NEXTW,  nextw, 0x24u, 0x47u); /* VK_HOME: Cycle Weapons */
    pad_set_key_bit(PK_ROLL,   roll,  0x21u, 0x49u); /* VK_PRIOR: Cycle Items */
    pad_set_key_bit(PK_MENU,   menu,  0x1Bu, 0x01u);

    /* Right stick drives cursor on menus when tilted past deadzone */
    if (st->rx < -PAD_DEADZONE || st->rx > PAD_DEADZONE ||
        st->ry < -PAD_DEADZONE || st->ry > PAD_DEADZONE) {
        int cx = 320, cy = 240;
        hle_input_position(&cx, &cy);
        cx += st->rx / 4096;
        cy += st->ry / 4096;
        if (cx < 0) cx = 0; else if (cx > 639) cx = 639;
        if (cy < 0) cy = 0; else if (cy > 479) cy = 479;
        hle_input_mouse(0x0200u, cx, cy);
    }
}

static void gamepad_init(void) {
    if (!g_gamepad_enabled || g_headless) return;
    if (SDL_InitSubSystem(SDL_INIT_GAMECONTROLLER) != 0) {
        fprintf(stderr, "[gamepad] SDL_INIT_GAMECONTROLLER unavailable: %s\n", SDL_GetError());
        return;
    }
    int n = SDL_NumJoysticks();
    for (int i = 0; i < n; i++) {
        if (SDL_IsGameController(i)) {
            g_sdl_pad = SDL_GameControllerOpen(i);
            if (g_sdl_pad) {
                g_sdl_pad_id = SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(g_sdl_pad));
                const char *nm = SDL_GameControllerName(g_sdl_pad);
                snprintf(g_pad_state.name, sizeof g_pad_state.name, "%s", nm ? nm : "SDL2 GameController");
                g_pad_state.connected = 1;
                fprintf(stderr, "[gamepad] Connected: %s\n", g_pad_state.name);
                break;
            }
        }
    }
}

static void gamepad_poll(void) {
    if (!g_gamepad_enabled) return;
    if (g_pad_synthetic) {
        gamepad_apply_bridge(&g_pad_state);
        return;
    }
    if (g_headless) return;
    SDL_GameControllerUpdate();

    if (g_sdl_pad && !SDL_GameControllerGetAttached(g_sdl_pad)) {
        fprintf(stderr, "[gamepad] Disconnected: %s\n", g_pad_state.name);
        SDL_GameControllerClose(g_sdl_pad);
        g_sdl_pad = NULL;
        g_sdl_pad_id = -1;
        memset(&g_pad_state, 0, sizeof g_pad_state);
        gamepad_apply_bridge(&g_pad_state);
    }
    if (!g_sdl_pad) {
        int n = SDL_NumJoysticks();
        for (int i = 0; i < n; i++) {
            if (SDL_IsGameController(i)) {
                g_sdl_pad = SDL_GameControllerOpen(i);
                if (g_sdl_pad) {
                    g_sdl_pad_id = SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(g_sdl_pad));
                    const char *nm = SDL_GameControllerName(g_sdl_pad);
                    snprintf(g_pad_state.name, sizeof g_pad_state.name, "%s", nm ? nm : "SDL2 GameController");
                    g_pad_state.connected = 1;
                    fprintf(stderr, "[gamepad] Connected: %s\n", g_pad_state.name);
                    break;
                }
            }
        }
    }
    if (!g_sdl_pad) return;

    g_pad_state.connected  = 1;
    g_pad_state.lx         = SDL_GameControllerGetAxis(g_sdl_pad, SDL_CONTROLLER_AXIS_LEFTX);
    g_pad_state.ly         = SDL_GameControllerGetAxis(g_sdl_pad, SDL_CONTROLLER_AXIS_LEFTY);
    g_pad_state.rx         = SDL_GameControllerGetAxis(g_sdl_pad, SDL_CONTROLLER_AXIS_RIGHTX);
    g_pad_state.ry         = SDL_GameControllerGetAxis(g_sdl_pad, SDL_CONTROLLER_AXIS_RIGHTY);
    g_pad_state.lt         = SDL_GameControllerGetAxis(g_sdl_pad, SDL_CONTROLLER_AXIS_TRIGGERLEFT);
    g_pad_state.rt         = SDL_GameControllerGetAxis(g_sdl_pad, SDL_CONTROLLER_AXIS_TRIGGERRIGHT);
    g_pad_state.dpad_up    = SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_DPAD_UP);
    g_pad_state.dpad_down  = SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_DPAD_DOWN);
    g_pad_state.dpad_left  = SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_DPAD_LEFT);
    g_pad_state.dpad_right = SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_DPAD_RIGHT);

    uint32_t b = 0;
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_A))             b |= (1u << 0);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_B))             b |= (1u << 1);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_X))             b |= (1u << 2);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_Y))             b |= (1u << 3);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_LEFTSHOULDER))  b |= (1u << 4);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_RIGHTSHOULDER)) b |= (1u << 5);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_BACK))          b |= (1u << 6);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_START))         b |= (1u << 7);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_LEFTSTICK))     b |= (1u << 8);
    if (SDL_GameControllerGetButton(g_sdl_pad, SDL_CONTROLLER_BUTTON_RIGHTSTICK))    b |= (1u << 9);
    g_pad_state.buttons = b;

    gamepad_apply_bridge(&g_pad_state);
}

static uint32_t axis_to_u16(int16_t v) {
    int32_t u = (int32_t)v + 32768;
    if (u < 0) u = 0;
    if (u > 65535) u = 65535;
    return (uint32_t)u;
}

static uint32_t dpad_to_pov(const mib_pad_state_t *st) {
    if (st->dpad_up && st->dpad_right)   return 4500u;
    if (st->dpad_right && st->dpad_down) return 13500u;
    if (st->dpad_down && st->dpad_left)  return 22500u;
    if (st->dpad_left && st->dpad_up)    return 31500u;
    if (st->dpad_up)                     return 0u;
    if (st->dpad_right)                  return 9000u;
    if (st->dpad_down)                   return 18000u;
    if (st->dpad_left)                   return 27000u;
    return 0xFFFFu; /* JOY_POVCENTERED */
}

static void mib_joyGetNumDevs(void) {
    RET((g_gamepad_enabled && g_pad_state.connected) ? 1u : 0u, 0);
}

static void mib_joyGetDevCapsA(void) { /* (uJoyID, pjc, cbjc) */
    uint32_t id = A32(0), pjc = A32(1), cbjc = A32(2);
    if (!g_gamepad_enabled || !g_pad_state.connected || id != 0u) RET(JOYERR_UNPLUGGED, 3);
    if (!pjc || cbjc < 4u) RET(MMSYSERR_INVALPRM, 3);
    /* JOYCAPSA is 404 bytes (0x194) */
    uint8_t caps[404];
    memset(caps, 0, sizeof caps);
    caps[0] = 0x01; /* wMid */
    caps[2] = 0x01; /* wPid */
    snprintf((char *)(caps + 4), 32, "%.31s", g_pad_state.name[0] ? g_pad_state.name : "SDL2 GameController");
    /* wXmin=0, wXmax=65535, wYmin=0, wYmax=65535, wZmin=0, wZmax=65535 */
    uint32_t xmax = 65535u, ymax = 65535u, zmax = 65535u, nbtns = 12u, pmin = 10u, pmax = 1000u;
    uint32_t rmax = 65535u, umax = 65535u, vmax = 65535u, jcaps = 0x001Fu /* Z|R|U|V|POV */, maxaxes = 6u, numaxes = 4u, maxbtns = 32u;
    memcpy(caps + 40, &xmax, 4);
    memcpy(caps + 48, &ymax, 4);
    memcpy(caps + 56, &zmax, 4);
    memcpy(caps + 60, &nbtns, 4);
    memcpy(caps + 64, &pmin, 4);
    memcpy(caps + 68, &pmax, 4);
    memcpy(caps + 76, &rmax, 4);
    memcpy(caps + 84, &umax, 4);
    memcpy(caps + 92, &vmax, 4);
    memcpy(caps + 96, &jcaps, 4);
    memcpy(caps + 100, &maxaxes, 4);
    memcpy(caps + 104, &numaxes, 4);
    memcpy(caps + 108, &maxbtns, 4);
    uint32_t copy = cbjc < sizeof caps ? cbjc : (uint32_t)sizeof caps;
    memcpy(APTR(1), caps, copy);
    RET(MMSYSERR_NOERROR, 3);
}

static void mib_joyGetPos(void) { /* (uJoyID, pji) -> JOYINFO (16 bytes) */
    uint32_t id = A32(0), pji = A32(1);
    if (!g_gamepad_enabled || !g_pad_state.connected || id != 0u) RET(JOYERR_UNPLUGGED, 2);
    if (!pji) RET(MMSYSERR_INVALPRM, 2);
    uint32_t x = axis_to_u16(g_pad_state.lx);
    uint32_t y = axis_to_u16(g_pad_state.ly);
    if (g_pad_state.dpad_left)  x = 0u;
    if (g_pad_state.dpad_right) x = 65535u;
    if (g_pad_state.dpad_up)    y = 0u;
    if (g_pad_state.dpad_down)  y = 65535u;
    MEM32(pji + 0u)  = x;
    MEM32(pji + 4u)  = y;
    MEM32(pji + 8u)  = axis_to_u16(g_pad_state.rt);
    MEM32(pji + 12u) = g_pad_state.buttons & 0xFFFFu;
    RET(MMSYSERR_NOERROR, 2);
}

static void mib_joyGetPosEx(void) { /* (uJoyID, pji) -> JOYINFOEX (52 bytes) */
    uint32_t id = A32(0), pji = A32(1);
    if (!g_gamepad_enabled || !g_pad_state.connected || id != 0u) RET(JOYERR_UNPLUGGED, 2);
    if (!pji || MEM32(pji) < 52u) RET(MMSYSERR_INVALPRM, 2);
    MEM32(pji + 8u)  = axis_to_u16(g_pad_state.lx);
    MEM32(pji + 12u) = axis_to_u16(g_pad_state.ly);
    MEM32(pji + 16u) = axis_to_u16(g_pad_state.rt);
    MEM32(pji + 20u) = axis_to_u16(g_pad_state.rx);
    MEM32(pji + 24u) = axis_to_u16(g_pad_state.ry);
    MEM32(pji + 28u) = axis_to_u16(g_pad_state.lt);
    MEM32(pji + 32u) = g_pad_state.buttons;
    MEM32(pji + 36u) = (uint32_t)__builtin_popcount(g_pad_state.buttons);
    MEM32(pji + 40u) = dpad_to_pov(&g_pad_state);
    RET(MMSYSERR_NOERROR, 2);
}

static int run_gamepad_selftest(void) {
    fprintf(stderr, "[gamepad-test] Running WINMM joyGet* + keyboard bridge self-test...\n");
    hle_mem_init();
    hle_mark_main_thread();
    win32hle_register(win32hle_user32);

    /* Ensure unplugged state returns JOYERR_UNPLUGGED */
    memset(&g_pad_state, 0, sizeof g_pad_state);
    g_pad_synthetic = 1;
    uint32_t buf_va = hle_va(hle_alloc(512));
    uint32_t sp_va  = hle_va(hle_alloc(4096)) + 3072u;

    /* Helper macro to invoke a stdcall shim directly */
    #define CALL_SHIM0(fn) do { g_esp = sp_va; MEM32(g_esp) = 0; (fn)(); } while (0)
    #define CALL_SHIM2(fn, a0, a1) do { g_esp = sp_va; MEM32(g_esp) = 0; MEM32(g_esp+4) = (a0); MEM32(g_esp+8) = (a1); (fn)(); } while (0)
    #define CALL_SHIM3(fn, a0, a1, a2) do { g_esp = sp_va; MEM32(g_esp) = 0; MEM32(g_esp+4) = (a0); MEM32(g_esp+8) = (a1); MEM32(g_esp+12) = (a2); (fn)(); } while (0)

    CALL_SHIM0(mib_joyGetNumDevs);
    if (g_eax != 0u) { fprintf(stderr, "[gamepad-test] FAIL: unplugged joyGetNumDevs=%u\n", g_eax); return 1; }
    CALL_SHIM2(mib_joyGetPos, 0u, buf_va);
    if (g_eax != JOYERR_UNPLUGGED) { fprintf(stderr, "[gamepad-test] FAIL: unplugged joyGetPos=%u\n", g_eax); return 1; }

    /* Connect synthetic pad: forward stick + fire (X) + aim (LT) + action (A) + inventory (Y) */
    g_pad_state.connected = 1;
    snprintf(g_pad_state.name, sizeof g_pad_state.name, "Synthetic MIB TestPad");
    g_pad_state.lx = 0;
    g_pad_state.ly = -28000;
    g_pad_state.lt = 24000;
    g_pad_state.rt = 28000;
    g_pad_state.buttons = (1u << 0) | (1u << 2) | (1u << 3); /* A | X | Y */
    gamepad_poll();

    CALL_SHIM0(mib_joyGetNumDevs);
    if (g_eax != 1u) { fprintf(stderr, "[gamepad-test] FAIL: connected joyGetNumDevs=%u\n", g_eax); return 1; }

    CALL_SHIM3(mib_joyGetDevCapsA, 0u, buf_va, 404u);
    if (g_eax != MMSYSERR_NOERROR) { fprintf(stderr, "[gamepad-test] FAIL: joyGetDevCapsA=%u\n", g_eax); return 1; }
    const char *pname = (const char *)hle_ptr(buf_va + 4u);
    if (strcmp(pname, "Synthetic MIB TestPad") != 0) {
        fprintf(stderr, "[gamepad-test] FAIL: caps szPname='%s'\n", pname);
        return 1;
    }

    uint32_t ji_va = buf_va + 420u;
    CALL_SHIM2(mib_joyGetPos, 0u, ji_va);
    if (g_eax != MMSYSERR_NOERROR) { fprintf(stderr, "[gamepad-test] FAIL: joyGetPos=%u\n", g_eax); return 1; }
    uint32_t jx = MEM32(ji_va), jy = MEM32(ji_va + 4u), jb = MEM32(ji_va + 12u);
    if (jx != 32768u || jy >= 10000u || jb != g_pad_state.buttons) {
        fprintf(stderr, "[gamepad-test] FAIL: joyGetPos x=%u y=%u btns=0x%X\n", jx, jy, jb);
        return 1;
    }

    /* Check keyboard bridge asserted VK_UP, VK_MENU (Fire), VK_CONTROL (Aim), VK_SPACE (Action), VK_CAPITAL (Inv) */
    int ok_down = (hle_input_vk(0x26u) & 0x80) && (hle_input_vk(0x12u) & 0x80) &&
                  (hle_input_vk(0x11u) & 0x80) && (hle_input_vk(0x20u) & 0x80) &&
                  (hle_input_vk(0x14u) & 0x80);
    if (!ok_down) {
        fprintf(stderr, "[gamepad-test] FAIL: bridge did not press expected VK keys\n");
        return 1;
    }

    /* Release stick and buttons and confirm clean release */
    g_pad_state.ly = 0; g_pad_state.lt = 0; g_pad_state.rt = 0; g_pad_state.buttons = 0;
    gamepad_poll();
    int ok_up = !(hle_input_vk(0x26u) & 0x80) && !(hle_input_vk(0x12u) & 0x80) &&
                !(hle_input_vk(0x11u) & 0x80) && !(hle_input_vk(0x20u) & 0x80) &&
                !(hle_input_vk(0x14u) & 0x80);
    if (!ok_up) {
        fprintf(stderr, "[gamepad-test] FAIL: bridge did not release VK keys\n");
        return 1;
    }

    #undef CALL_SHIM0
    #undef CALL_SHIM2
    #undef CALL_SHIM3
    fprintf(stderr, "[gamepad-test] PASS: joyGetNumDevs=1, joyGetDevCapsA='%s', joyGetPos=(%u,%u,btns=0x%X), "
                    "VK bridge press/release verified\n", pname, jx, jy, jb);
    return 0;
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

static void mib_LoadStringA(void) { /* (hInstance, uID, lpBuffer, nBufferMax) */
    uint32_t hmod = A32(0), id = A32(1);
    char *buf = ASTR(2);
    int n = (int)A32(3);
    if (hmod == 0u || hmod == g_mib.base) {
        uint16_t got_lcid = 0;
        int len = load_string_lcid(&g_mib, id, g_target_lcid, buf, n, &got_lcid);
        if (len > 0) {
            char preview[96];
            int k = 0;
            for (; k < len && k < (int)sizeof(preview) - 1; k++) {
                unsigned char c = (unsigned char)buf[k];
                preview[k] = (c == '\r' || c == '\n') ? ' ' : (char)c;
            }
            preview[k] = 0;
            fprintf(stderr, "[lang] LoadStringA(id=%u, lcid=0x%04X/%s) -> \"%s\"\n",
                    id, got_lcid, lcid_tag(got_lcid), preview);
            RET((uint32_t)len, 4);
        }
    }
    g_orig_LoadStringA();
}

static void mib_CreateFileA(void) { /* Observe milestone level/agent/save/config I/O */
    const char *name = ASTR(0);
    uint32_t access_flags = A32(1);
    int interesting = 0;
    if (name && *name) {
        if (strcasestr(name, ".mib") || strcasestr(name, "agent") ||
            strcasestr(name, "mib.ini") || strcasestr(name, "saves\\") ||
            strcasestr(name, "saves/")) {
            interesting = 1;
        }
    }
    char saved_name[260] = "";
    if (interesting) snprintf(saved_name, sizeof saved_name, "%s", name);
    g_orig_CreateFileA();
    if (interesting && g_eax != 0xFFFFFFFFu) {
        fprintf(stderr, "[io] %s \"%s\"\n", (access_flags & 0x40000000u) ? "WRITE" : "READ ", saved_name);
    }
}

static void mib_MCIWndCreateA(void) { /* variadic cdecl: (hwndParent, hInst, dwStyle, szFile) */
    const char *file = ASTR(3);
    char host[1024];
    int opened = 0;
    if (!g_skip_movies && file && *file) {
        if (hle_host_path(file, host, sizeof host) && access(host, R_OK) == 0) {
            opened = mib_avi_open(host, 0, g_max_movie_sec);
        } else {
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

/* When running without --cd-dir (Movies/ absent), answer MiB's CD-presence probe cleanly. */
static void mib_FindFirstFileA(void) {
    const char *pat = ASTR(0);
    uint32_t out = A32(1);
    if (!g_has_movies && pat && strcasestr(pat, "gigawatt.avi")) {
        if (out) {
            memset(hle_ptr(out), 0, 320);
            MEM32(out) = 0x80u;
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
        case 8:   v = (uint32_t)w; break;
        case 10:  v = (uint32_t)h; break;
        case 12:  v = (uint32_t)bpp; break;
        case 14:  v = 1u; break;
        case 38:  v = (bpp == 8) ? 0x0100u : 0u; break;
        case 104: v = (bpp == 8) ? 256u : 0u; break;
        case 106: v = (bpp == 8) ? 20u : 0u; break;
        case 108: v = 24u; break;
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
    { "LoadStringA",             mib_LoadStringA },
    { "CreateFileA",             mib_CreateFileA },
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
    { "joyGetNumDevs",           mib_joyGetNumDevs },
    { "joyGetDevCapsA",          mib_joyGetDevCapsA },
    { "joyGetPos",               mib_joyGetPos },
    { "joyGetPosEx",             mib_joyGetPosEx },
    { NULL, NULL },
};

/* ---- Stretch-aspect SDL2 presenter (when --aspect stretch is requested) ---- */
static SDL_Texture *g_stretch_tex = NULL;
static int          g_stretch_tw = 0, g_stretch_th = 0;
static uint32_t    *g_stretch_argb = NULL;
static size_t       g_stretch_n = 0;

static void present_stretch_frame(const uint8_t *px, int w, int h, int pitch, int bpp,
                                  const uint32_t *pal) {
    if (!g_aspect_stretch || g_headless || hle_screen_menu_open()) return;
    SDL_Window *win = hle_screen_sdl_window();
    SDL_Renderer *ren = win ? SDL_GetRenderer(win) : NULL;
    if (!ren || !px || w <= 0 || h <= 0) return;

    hle_screen_hold(500);
    if (!g_stretch_tex || g_stretch_tw != w || g_stretch_th != h) {
        if (g_stretch_tex) SDL_DestroyTexture(g_stretch_tex);
        g_stretch_tex = SDL_CreateTexture(ren, SDL_PIXELFORMAT_RGB888, SDL_TEXTUREACCESS_STREAMING, w, h);
        g_stretch_tw = w;
        g_stretch_th = h;
    }
    if (!g_stretch_tex) return;

    if (bpp == 8) {
        if (g_stretch_n < (size_t)w * (size_t)h) {
            free(g_stretch_argb);
            g_stretch_n = (size_t)w * (size_t)h;
            g_stretch_argb = (uint32_t *)malloc(g_stretch_n * 4u);
        }
        if (!g_stretch_argb) return;
        for (int y = 0; y < h; y++) {
            const uint8_t *row = px + (size_t)y * (size_t)pitch;
            for (int x = 0; x < w; x++) {
                uint32_t e = pal ? pal[row[x]] : g_sys_pal_dd[row[x]];
                g_stretch_argb[(size_t)y * (size_t)w + (size_t)x] =
                    0xFF000000u | ((e & 0xFFu) << 16) | (e & 0xFF00u) | ((e >> 16) & 0xFFu);
            }
        }
        SDL_UpdateTexture(g_stretch_tex, NULL, g_stretch_argb, w * 4);
    } else if (bpp == 32) {
        SDL_UpdateTexture(g_stretch_tex, NULL, px, pitch);
    } else {
        return;
    }

    int linear = (!strcmp(g_scale_mode, "smooth") || !strcmp(g_scale_mode, "sharp"));
    SDL_SetTextureScaleMode(g_stretch_tex, linear ? SDL_ScaleModeLinear : SDL_ScaleModeNearest);
    SDL_SetRenderDrawColor(ren, 0, 0, 0, 255);
    SDL_RenderClear(ren);
    SDL_RenderCopy(ren, g_stretch_tex, NULL, NULL);
    SDL_RenderPresent(ren);
}

/* ---- Frame presentation, capture, and scripted smoke-test automation ---- */
static uint64_t g_last_hash      = 0;
static uint64_t g_last_save_ns   = 0;
static int      g_saved_frames   = 0;
static int      g_hook_calls     = 0;
static int      g_flip_calls     = 0;
static uint64_t g_start_ns       = 0;
static uint64_t g_first_game_ns  = 0;
static int      g_script_stage   = 0;
static char     g_pending_snap[128] = "";

static void capture_failed(const char *path, int error) {
    fprintf(stderr, "[mib-host] ERROR: cannot save capture \"%s\": %s\n",
            path, strerror(error ? error : EIO));
    fflush(stderr);
    _exit(1);
}

static void save_ppm_frame(const char *path, const uint8_t *px, int w, int h, int pitch, int bpp,
                           const uint32_t *pal, int *out_nonblack, int *out_colors) {
    if (bpp != 8 && bpp != 32) capture_failed(path, EINVAL);
    size_t row_size = (size_t)w * 3u;
    uint8_t *rgbrow = (uint8_t *)malloc(row_size);
    if (!rgbrow) capture_failed(path, ENOMEM);
    FILE *f = fopen(path, "wb");
    if (!f) capture_failed(path, errno);
    if (fprintf(f, "P6\n%d %d\n255\n", w, h) < 0) capture_failed(path, errno);
    uint32_t seen[256];
    int nseen = 0;
    int nb = 0;
    for (int y = 0; y < h; y++) {
        const uint8_t *row = px + (size_t)y * (size_t)pitch;
        for (int x = 0; x < w; x++) {
            uint8_t r, g, b;
            if (bpp == 8) {
                uint32_t e = pal ? pal[row[x]] : g_sys_pal_dd[row[x]];
                r = (uint8_t)(e & 0xFFu);
                g = (uint8_t)((e >> 8) & 0xFFu);
                b = (uint8_t)((e >> 16) & 0xFFu);
            } else {
                r = row[x * 4 + 2];
                g = row[x * 4 + 1];
                b = row[x * 4 + 0];
            }
            rgbrow[x * 3 + 0] = r;
            rgbrow[x * 3 + 1] = g;
            rgbrow[x * 3 + 2] = b;
            uint32_t rgb = ((uint32_t)r << 16) | ((uint32_t)g << 8) | b;
            if (rgb) nb++;
            if (nseen < 256) {
                int dup = 0;
                for (int k = 0; k < nseen; k++) if (seen[k] == rgb) { dup = 1; break; }
                if (!dup) seen[nseen++] = rgb;
            }
        }
        if (fwrite(rgbrow, 1, row_size, f) != row_size || ferror(f)) capture_failed(path, errno);
    }
    free(rgbrow);
    if (fclose(f) != 0) capture_failed(path, errno);  /* includes final buffered writes */
    if (out_nonblack) *out_nonblack = nb;
    if (out_colors)   *out_colors   = nseen;
    g_saved_frames++;
}

static void on_dd_primary(void) {
    g_hook_calls++;
    if (hle_dd_flipping()) g_flip_calls++;

    const uint8_t *px = NULL;
    const uint32_t *pal = NULL;
    int w = 0, h = 0, pitch = 0, bpp = 0;
    unsigned seq = 0;
    int have = hle_dd_frame(&px, &w, &h, &pitch, &bpp, &pal, &seq) && px && w > 0 && h > 0;

    if (g_aspect_stretch && have) {
        present_stretch_frame(px, w, h, pitch, bpp, pal);
    } else if (g_screen_primary_hook) {
        g_screen_primary_hook();
    }

    if (!have) return;

    int is_avi = mib_avi_active();
    uint64_t now_ns = hle_mono_ns();

    /* Track first non-AVI rendered menu frame for --auto-play / --script timing */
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

    /* Handle explicit labeled snapshot requested by --script */
    if (g_pending_snap[0] && g_capture_dir[0]) {
        char path[1200];
        snprintf(path, sizeof path, "%s/%s.ppm", g_capture_dir, g_pending_snap);
        int nb = 0, ncolors = 0;
        save_ppm_frame(path, px, w, h, pitch, bpp, pal, &nb, &ncolors);
        double sec = (double)(now_ns - g_start_ns) / 1e9;
        fprintf(stderr, "[snap] %s -> %s (%dx%d %dbpp, nonblack=%d, colors=%d, t=%.2fs)\n",
                g_pending_snap, path, w, h, bpp, nb, ncolors, sec);
        fflush(stderr);
        g_pending_snap[0] = 0;
    }

    if (!g_capture_dir[0] || g_script_path[0] || g_saved_frames >= 64) return;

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
        int nb2 = 0, nc2 = 0;
        save_ppm_frame(path, px, w, h, pitch, bpp, pal, &nb2, &nc2);
        double sec = (double)(now_ns - g_start_ns) / 1e9;
        fprintf(stderr, "[capture] %s (%dx%d %dbpp, nonblack=%d, colors=%d, t=%.2fs)\n",
                path, w, h, bpp, nb2, nc2, sec);
    }
}

/* ---- Deterministic input script engine (--script <file>) ---- */
typedef enum {
    ACT_MOVE = 1,
    ACT_LDOWN,
    ACT_LUP,
    ACT_KEYDOWN,
    ACT_KEYUP,
    ACT_SNAP,
    ACT_QUIT
} script_op_t;

typedef struct {
    double      at_sec;
    script_op_t op;
    int         a;
    int         b;
    char        label[96];
    int         done;
} script_evt_t;

#define MAX_SCRIPT_EVTS 4096
static script_evt_t g_script_evts[MAX_SCRIPT_EVTS];
static int          g_script_nevts = 0;

static void add_script_evt(double at_sec, script_op_t op, int a, int b, const char *label) {
    if (g_script_nevts >= MAX_SCRIPT_EVTS) return;
    script_evt_t *e = &g_script_evts[g_script_nevts++];
    e->at_sec = at_sec;
    e->op     = op;
    e->a      = a;
    e->b      = b;
    e->done   = 0;
    snprintf(e->label, sizeof e->label, "%s", label ? label : "");
}

static uint32_t parse_vk_token(const char *tok) {
    if (!tok || !*tok) return 0;
    if (!strcasecmp(tok, "ESC")   || !strcasecmp(tok, "ESCAPE")) return 0x1Bu;
    if (!strcasecmp(tok, "ENTER") || !strcasecmp(tok, "RETURN")) return 0x0Du;
    if (!strcasecmp(tok, "SPACE"))  return 0x20u;
    if (!strcasecmp(tok, "UP"))     return 0x26u;
    if (!strcasecmp(tok, "DOWN"))   return 0x28u;
    if (!strcasecmp(tok, "LEFT"))   return 0x25u;
    if (!strcasecmp(tok, "RIGHT"))  return 0x27u;
    if (!strcasecmp(tok, "SHIFT"))  return 0x10u;
    if (!strcasecmp(tok, "CTRL")  || !strcasecmp(tok, "CONTROL")) return 0x11u;
    if (!strcasecmp(tok, "ALT")   || !strcasecmp(tok, "MENU"))    return 0x12u;
    if (!strcasecmp(tok, "CAPS")  || !strcasecmp(tok, "CAPSLOCK"))return 0x14u;
    if (!strcasecmp(tok, "PGUP")  || !strcasecmp(tok, "PRIOR"))   return 0x21u;
    if (!strcasecmp(tok, "PGDN")  || !strcasecmp(tok, "NEXT"))    return 0x22u;
    if (!strcasecmp(tok, "END"))    return 0x23u;
    if (!strcasecmp(tok, "HOME"))   return 0x24u;
    if (!strcasecmp(tok, "INS")   || !strcasecmp(tok, "INSERT"))  return 0x2Du;
    if (!strcasecmp(tok, "DEL")   || !strcasecmp(tok, "DELETE"))  return 0x2Eu;
    if (!strcasecmp(tok, "BS")    || !strcasecmp(tok, "BACK"))    return 0x08u;
    if ((tok[0] == 'F' || tok[0] == 'f') && isdigit((unsigned char)tok[1])) {
        int fn = atoi(tok + 1);
        if (fn >= 1 && fn <= 12) return (uint32_t)(0x70 + fn - 1);
    }
    if (strlen(tok) == 1 && isalnum((unsigned char)tok[0])) {
        return (uint32_t)toupper((unsigned char)tok[0]);
    }
    return (uint32_t)strtoul(tok, NULL, 0);
}

static uint32_t scan_for_vk(uint32_t vk) {
    if (vk >= 0x70u && vk <= 0x79u) return 0x3Bu + (vk - 0x70u); /* F1..F10 */
    if (vk == 0x7Au) return 0x57u;
    if (vk == 0x7Bu) return 0x58u;
    switch (vk) {
        case 0x1Bu: return 0x01u;
        case 0x0Du: return 0x1Cu;
        case 0x20u: return 0x39u;
        case 0x26u: return 0x48u;
        case 0x28u: return 0x50u;
        case 0x25u: return 0x4Bu;
        case 0x27u: return 0x4Du;
        case 0x10u: return 0x2Au;
        case 0x11u: return 0x1Du;
        case 0x12u: return 0x38u;
        case 0x14u: return 0x3Au;
        case 0x21u: return 0x49u;
        case 0x22u: return 0x51u;
        case 0x23u: return 0x4Fu;
        case 0x24u: return 0x47u;
        case 0x2Du: return 0x52u;
        case 0x2Eu: return 0x53u;
        default:    return 0u;
    }
}

static int load_script_file(const char *path) {
    FILE *f = fopen(path, "r");
    if (!f) {
        fprintf(stderr, "[script] ERROR: cannot open '%s'\n", path);
        return -1;
    }
    char line[512];
    while (fgets(line, sizeof line, f)) {
        char *p = line;
        while (*p && isspace((unsigned char)*p)) p++;
        if (!*p || *p == '#') continue;
        double t = 0.0;
        char cmd[32] = "", a1[128] = "", a2[128] = "";
        int n = sscanf(p, "%lf %31s %127s %127s", &t, cmd, a1, a2);
        if (n < 2) continue;
        if (!strcasecmp(cmd, "move") && n >= 4) {
            add_script_evt(t, ACT_MOVE, atoi(a1), atoi(a2), NULL);
        } else if (!strcasecmp(cmd, "click") && n >= 4) {
            int x = atoi(a1), y = atoi(a2);
            add_script_evt(t,        ACT_MOVE,  x, y, NULL);
            add_script_evt(t + 0.08, ACT_LDOWN, x, y, NULL);
            add_script_evt(t + 0.20, ACT_LUP,   x, y, NULL);
        } else if (!strcasecmp(cmd, "keydown") && n >= 3) {
            uint32_t vk = parse_vk_token(a1);
            add_script_evt(t, ACT_KEYDOWN, (int)vk, (int)scan_for_vk(vk), a1);
        } else if (!strcasecmp(cmd, "keyup") && n >= 3) {
            uint32_t vk = parse_vk_token(a1);
            add_script_evt(t, ACT_KEYUP, (int)vk, (int)scan_for_vk(vk), a1);
        } else if (!strcasecmp(cmd, "tap") && n >= 3) {
            uint32_t vk = parse_vk_token(a1);
            add_script_evt(t,        ACT_KEYDOWN, (int)vk, (int)scan_for_vk(vk), a1);
            add_script_evt(t + 0.06, ACT_KEYUP,   (int)vk, (int)scan_for_vk(vk), a1);
        } else if (!strcasecmp(cmd, "type") && n >= 3) {
            for (size_t i = 0; a1[i]; i++) {
                uint32_t vk = (uint32_t)toupper((unsigned char)a1[i]);
                double ct = t + (double)i * 0.08;
                add_script_evt(ct,        ACT_KEYDOWN, (int)vk, 0, NULL);
                add_script_evt(ct + 0.03, ACT_KEYUP,   (int)vk, 0, NULL);
            }
        } else if (!strcasecmp(cmd, "snap") && n >= 3) {
            add_script_evt(t, ACT_SNAP, 0, 0, a1);
        } else if (!strcasecmp(cmd, "quit")) {
            add_script_evt(t, ACT_QUIT, 0, 0, NULL);
        }
    }
    fclose(f);
    fprintf(stderr, "[script] Loaded %d events from %s\n", g_script_nevts, path);
    return 0;
}

static void print_summary(const char *reason);

/* Skip active AVI cutscene on Space / Esc / plain Enter (NEVER swallow Alt+Enter or F11!) */
static int on_screen_key(int sdl_scancode, int down) {
    if (!down) return 0;
    if (sdl_scancode == SDL_SCANCODE_F11) return 0;
    if (sdl_scancode == SDL_SCANCODE_RETURN && (SDL_GetModState() & KMOD_ALT)) return 0;
    if (mib_avi_active() &&
        (sdl_scancode == SDL_SCANCODE_ESCAPE || sdl_scancode == SDL_SCANCODE_SPACE ||
         sdl_scancode == SDL_SCANCODE_RETURN)) {
        mib_avi_stop();
        return 1;
    }
    return 0;
}

static void on_pump_poll(void) {
    gamepad_poll();

    if (g_script_nevts > 0 && g_first_game_ns) {
        double since = (double)(hle_mono_ns() - g_first_game_ns) / 1e9;
        for (int i = 0; i < g_script_nevts; i++) {
            script_evt_t *e = &g_script_evts[i];
            if (e->done || since < e->at_sec) continue;
            e->done = 1;
            switch (e->op) {
                case ACT_MOVE:
                    hle_input_mouse(0x0200u, e->a, e->b);
                    break;
                case ACT_LDOWN:
                    fprintf(stderr, "[script] +%.2fs click (%d, %d)\n", since, e->a, e->b);
                    hle_input_mouse(0x0201u, e->a, e->b);
                    break;
                case ACT_LUP:
                    hle_input_mouse(0x0202u, e->a, e->b);
                    break;
                case ACT_KEYDOWN:
                    if (e->label[0]) fprintf(stderr, "[script] +%.2fs keydown %s (0x%02X)\n", since, e->label, e->a);
                    hle_input_key(1, (uint32_t)e->a, (uint32_t)e->b);
                    break;
                case ACT_KEYUP:
                    hle_input_key(0, (uint32_t)e->a, (uint32_t)e->b);
                    break;
                case ACT_SNAP:
                    if (g_capture_dir[0] && g_pending_snap[0]) capture_failed(g_pending_snap, ENODATA);
                    snprintf(g_pending_snap, sizeof g_pending_snap, "%s", e->label);
                    on_dd_primary();
                    break;
                case ACT_QUIT:
                    if (g_capture_dir[0] && g_pending_snap[0]) capture_failed(g_pending_snap, ENODATA);
                    mib_avi_close();
                    print_summary("Script completed");
                    _exit(0);
            }
        }
        return;
    }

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
            "audio=%llu/%llu nonzero frames (peak=%d @ %dHz), lang=%s(0x%04X), last_func=0x%08X, last_import=%s\n",
            reason, elapsed, g_flip_calls, fps, g_hook_calls, g_saved_frames,
            (unsigned long long)g_audio_nonzero_frames, (unsigned long long)g_audio_total_frames,
            g_audio_peak_abs, g_audio_rate,
            lcid_tag(g_target_lcid), g_target_lcid,
            g_cur_func, g_cur_import ? g_cur_import : "(none)");
    fflush(stderr);
}

static void *watchdog_thread(void *arg) {
    (void)arg;
    sleep((unsigned)g_max_sec);
    print_summary("Watchdog timeout");
    _exit(g_script_path[0] ? 124 : 0);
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
    if (g_sdl_pad) { SDL_GameControllerClose(g_sdl_pad); g_sdl_pad = NULL; }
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
        "Game & Edition:\n"
        "  --game-dir <dir>         Installed Men in Black directory (default: $MIB_GAME_DIR or ./game)\n"
        "  --cd-dir <dir>           Optional disc/Movies directory for D:\\ (default: same as --game-dir)\n"
        "  --save-dir <dir>         Writable overlay directory for SAVES/ and MIB.ini (keeps --game-dir clean)\n"
        "  --lang <auto|en|it|de|fr|ru>  Runtime RT_STRING language LCID (default: auto)\n"
        "  --publisher <name>       Override HKLM PUBLISHER registry key (auto-detected by default)\n"
        "  --demo                   Force MIBDEMO mode (Men in Black Demo registry + CD bypass)\n"
        "  --skip-movies            Skip AVI cutscenes immediately\n"
        "  --max-movie-sec <N>      Cap each AVI cutscene to N seconds (for automated tests)\n"
        "Display & Controls:\n"
        "  --fullscreen             Start in fullscreen mode (Alt+Enter or F11 toggles live)\n"
        "  --scale <1..4>           Initial windowed integer scale factor (default: 2 -> 1280x960)\n"
        "  --integer-scale          Restrict scaling to crisp integer multiples\n"
        "  --scale-mode <mode>      Scaling filter: sharp|smooth|crt|nearest|integer (default: sharp, F12 cycles)\n"
        "  --aspect <4:3|stretch>   Display aspect ratio (default: 4:3)\n"
        "  --bars <black|blur>      Pillarbox style in 4:3 mode (default: black)\n"
        "  --gamepad / --no-gamepad Enable/disable SDL2 GameController + WINMM joystick support (default: on)\n"
        "Testing & Diagnostics:\n"
        "  --headless               Run without opening an SDL2 window\n"
        "  --auto-play              Run built-in Main Menu -> New Game -> Level 1 walk sequence\n"
        "  --script <file>          Run timed input/snapshot script for automated regression testing\n"
        "  --capture-dir <dir>      Save rendered 640x480 frames as PPMs\n"
        "  --max-sec <N>            Stop after N seconds (exit 124 if --script timed out)\n"
        "  --dump-strings           Print localized RT_STRING entries for --lang and exit\n"
        "  --test-gamepad           Run headless WINMM joystick & keyboard bridge self-test and exit\n"
        "  --trace                  Enable verbose win32hle API trace\n"
        "  -h, --help               Show this message\n",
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
        } else if (!strcmp(argv[i], "--save-dir") && i + 1 < argc) {
            snprintf(g_save_dir, sizeof g_save_dir, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--capture-dir") && i + 1 < argc) {
            const char *dir = argv[++i];
            if (!*dir || strlen(dir) >= sizeof g_capture_dir) {
                fprintf(stderr, "[mib-host] ERROR: empty or overlong --capture-dir\n");
                return 2;
            }
            snprintf(g_capture_dir, sizeof g_capture_dir, "%s", dir);
        } else if (!strcmp(argv[i], "--script") && i + 1 < argc) {
            snprintf(g_script_path, sizeof g_script_path, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--lang") && i + 1 < argc) {
            snprintf(g_lang_arg, sizeof g_lang_arg, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--publisher") && i + 1 < argc) {
            snprintf(g_publisher_arg, sizeof g_publisher_arg, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--scale") && i + 1 < argc) {
            g_scale_factor = atoi(argv[++i]);
            if (g_scale_factor < 1) g_scale_factor = 1;
            if (g_scale_factor > 4) g_scale_factor = 4;
        } else if (!strcmp(argv[i], "--integer-scale")) {
            g_integer_scale = 1;
        } else if (!strcmp(argv[i], "--scale-mode") && i + 1 < argc) {
            snprintf(g_scale_mode, sizeof g_scale_mode, "%s", argv[++i]);
        } else if (!strcmp(argv[i], "--aspect") && i + 1 < argc) {
            const char *a = argv[++i];
            if (!strcasecmp(a, "stretch")) g_aspect_stretch = 1;
            else if (!strcasecmp(a, "4:3")) g_aspect_stretch = 0;
            else { fprintf(stderr, "Invalid --aspect '%s' (expected 4:3 or stretch)\n", a); return 2; }
        } else if (!strcmp(argv[i], "--bars") && i + 1 < argc) {
            const char *b = argv[++i];
            if (!strcasecmp(b, "blur")) g_bars_blur = 1;
            else if (!strcasecmp(b, "black")) g_bars_blur = 0;
            else { fprintf(stderr, "Invalid --bars '%s' (expected black or blur)\n", b); return 2; }
        } else if (!strcmp(argv[i], "--gamepad")) {
            g_gamepad_enabled = 1;
        } else if (!strcmp(argv[i], "--no-gamepad")) {
            g_gamepad_enabled = 0;
        } else if (!strcmp(argv[i], "--test-gamepad")) {
            g_test_gamepad = 1;
        } else if (!strcmp(argv[i], "--dump-strings")) {
            g_dump_strings = 1;
        } else if (!strcmp(argv[i], "--demo")) {
            g_demo_mode = 1;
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

    if (g_test_gamepad) {
        return run_gamepad_selftest();
    }

    if (g_lang_arg[0] && strcasecmp(g_lang_arg, "auto") != 0) {
        uint16_t tmp = 0;
        if (!parse_lang_name(g_lang_arg, &tmp)) {
            fprintf(stderr, "[mib-host] ERROR: unknown --lang '%s' (use auto|en|it|de|fr|ru)\n", g_lang_arg);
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

    if (g_save_dir[0]) {
        if (mkdir_p(g_save_dir) != 0) {
            fprintf(stderr, "[mib-host] ERROR: cannot create --save-dir \"%s\"\n", g_save_dir);
            return 1;
        }
        char *abs_save = realpath(g_save_dir, NULL);
        if (abs_save) {
            snprintf(g_save_dir, sizeof g_save_dir, "%s", abs_save);
            free(abs_save);
        }
        char saves_sub[1100];
        snprintf(saves_sub, sizeof saves_sub, "%s/SAVES", g_save_dir);
        mkdir_p(saves_sub);
    }

    /* Capture paths are relative to the caller, even after chdir(g_game_dir). */
    if (g_capture_dir[0]) {
        struct stat st;
        char *dir = mkdir_p(g_capture_dir) == 0 ? realpath(g_capture_dir, NULL) : NULL;
        if (!dir || strlen(dir) >= sizeof g_capture_dir || stat(dir, &st) || !S_ISDIR(st.st_mode)) {
            fprintf(stderr, "[mib-host] ERROR: cannot use --capture-dir \"%s\"\n", g_capture_dir);
            free(dir);
            return 1;
        }
        snprintf(g_capture_dir, sizeof g_capture_dir, "%s", dir);
        free(dir);
    }
    if (g_script_path[0] && load_script_file(g_script_path) != 0) return 1;

    g_target_lcid = resolve_target_lcid(g_lang_arg, g_game_dir, g_cd_dir);
    char publisher[64];
    detect_publisher(g_game_dir, g_cd_dir, publisher, sizeof publisher);

    {
        char mdir[1024], mfile[1024];
        if (find_entry_ci(g_game_dir, "Movies", mdir, sizeof mdir) &&
            find_entry_ci(mdir, "Gigawatt.avi", mfile, sizeof mfile)) {
            g_has_movies = 1;
            g_movies_in_game = 1;
        } else if (find_entry_ci(g_cd_dir, "Movies", mdir, sizeof mdir) &&
                   find_entry_ci(mdir, "Gigawatt.avi", mfile, sizeof mfile)) {
            g_has_movies = 1;
        } else {
            fprintf(stderr, "[mib-host] Note: Movies/Gigawatt.avi not found; pass --cd-dir <disc-dir> for AVI cutscenes\n");
        }
    }

    /* Auto-detect MiB.exe or MIBDEMO.EXE */
    char p_mib[1024], p_rwl[1024], p_rwdl[1024];
    int found_exe = 0;
    if (g_demo_mode && locate_game_binary(g_game_dir, "MIBDEMO.EXE", p_mib, sizeof p_mib)) {
        found_exe = 1;
    } else if (locate_game_binary(g_game_dir, "MiB.exe", p_mib, sizeof p_mib)) {
        found_exe = 1;
    } else if (locate_game_binary(g_game_dir, "MIBDEMO.EXE", p_mib, sizeof p_mib)) {
        found_exe = 1;
        g_demo_mode = 1;
    }

    if (!found_exe ||
        !locate_game_binary(g_game_dir, "RWL21.DLL", p_rwl, sizeof p_rwl) ||
        !locate_game_binary(g_game_dir, "RWDL8D21.DLL", p_rwdl, sizeof p_rwdl)) {
        fprintf(stderr,
                "[mib-host] ERROR: Could not locate MiB.exe (or MIBDEMO.EXE), RWL21.DLL, and RWDL8D21.DLL in \"%s\" "
                "(or \"%s/Program DLLs\").\n", g_game_dir, g_game_dir);
        return 1;
    }

    if (!mib_verify_input(MIB_BUILD_ID, p_mib, MIB_EXE_SHA256) ||
        !mib_verify_input(MIB_BUILD_ID, p_rwl, MIB_RWL21_SHA256) ||
        !mib_verify_input(MIB_BUILD_ID, p_rwdl, MIB_RWDL8D21_SHA256)) return 1;

    signal(SIGSEGV, crash_handler);
    signal(SIGFPE,  crash_handler);
    signal(SIGABRT, crash_handler);
#ifdef SIGBUS
    signal(SIGBUS,  crash_handler);
#endif

    g_start_ns = hle_mono_ns();
    hle_mem_init();
    hle_mark_main_thread();

    if (g_dump_strings) {
        if (mib_pe_map_fixed(p_mib, BASE_MIB, &g_mib) != 0) return 1;
        static const uint32_t ids[] = { 1, 31, 32, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 46 };
        printf("lang=%s lcid=0x%04X\n", lcid_tag(g_target_lcid), g_target_lcid);
        for (size_t k = 0; k < sizeof(ids) / sizeof(ids[0]); k++) {
            char buf[512];
            uint16_t got = 0;
            load_string_lcid(&g_mib, ids[k], g_target_lcid, buf, sizeof buf, &got);
            printf("ID %2u [0x%04X]: %s\n", ids[k], got, buf);
        }
        return 0;
    }

    hle_on_exit   = on_guest_exit;
    hle_audio_tap = on_audio_tap;
    init_win95_sys_palette();

    /* Save underlying shims before registering our overrides first (first-registered wins) */
    g_orig_LoadLibraryA      = find_orig_shim("LoadLibraryA");
    g_orig_GetProcAddress    = find_orig_shim("GetProcAddress");
    g_orig_LoadStringA       = find_orig_shim("LoadStringA");
    g_orig_CreateFileA       = find_orig_shim("CreateFileA");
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

    /* Map drives: C:\ = installed game, D:\ = disc/Movies root, optional writable overlay */
    hle_set_drive('C', g_game_dir);
    hle_set_drive('D', g_cd_dir);
    if (g_save_dir[0]) {
        hle_set_overlay(g_game_dir, g_save_dir);
        fprintf(stderr, "[mib-host] Writable save/config overlay: %s\n", g_save_dir);
    }
    if (chdir(g_game_dir) != 0) perror("[mib-host] chdir game_dir");

    const char *guest_exe = g_demo_mode ? "C:\\MIBDEMO.EXE" : "C:\\MiB.exe";
    char cmdline[128];
    snprintf(cmdline, sizeof cmdline, "\"%s\"", guest_exe);
    hle_set_command_line(cmdline);

    /* Seed HKLM registry keys for both retail ("Men in Black") and demo ("Men in Black Demo") */
    uint32_t setup_tier = g_movies_in_game ? 4u : 3u;
    const char *apps[2] = { "Men in Black", "Men in Black Demo" };
    for (int a = 0; a < 2; a++) {
        char k1[160], k2[160];
        snprintf(k1, sizeof k1, "Software\\Gigawatt Studios\\%s", apps[a]);
        snprintf(k2, sizeof k2, "Software\\%s\\%s\\1.0", publisher, apps[a]);
        hle_reg_set_string(0x80000002u, k1, "PUBLISHER", publisher);
        hle_reg_set_string(0x80000002u, k2, "PATH", "C:\\");
        hle_reg_set_string(0x80000002u, k2, "CDROM", "D:\\");
        hle_reg_set_dword (0x80000002u, k2, "SETUP", setup_tier);
    }

    fprintf(stderr, "[mib-host] Config: lang=%s(0x%04X) edition=%s publisher=\"%s\" setup=%u movies=%s "
                    "scale=%dx mode=%s aspect=%s gamepad=%s\n",
            lcid_tag(g_target_lcid), g_target_lcid,
            g_demo_mode ? "MIBDEMO" : "retail", publisher, setup_tier,
            g_has_movies ? (g_movies_in_game ? "game-dir" : "cd-dir") : "absent",
            g_scale_factor, g_integer_scale ? "integer" : g_scale_mode,
            g_aspect_stretch ? "stretch" : "4:3",
            g_gamepad_enabled ? "on" : "off");

    /* Map & relocate retail PEs in memory at their lifted fixed VAs */
    if (mib_pe_map_fixed(p_mib,  BASE_MIB,    &g_mib)  != 0) return 1;
    if (mib_pe_map_fixed(p_rwl,  BASE_RWL21,  &g_rwl)  != 0) return 1;
    if (mib_pe_map_fixed(p_rwdl, BASE_RWDL8D, &g_rwdl) != 0) return 1;

    hle_module_add(guest_exe,          g_mib.base,  g_mib.resource_rva,  g_mib.resource_size,  1);
    hle_module_add("C:\\RWL21.DLL",    g_rwl.base,  g_rwl.resource_rva,  g_rwl.resource_size,  0);
    hle_module_add("C:\\RWDL8D21.DLL", g_rwdl.base, g_rwdl.resource_rva, g_rwdl.resource_size, 0);

    /* Bind IATs (DLLs first, then MiB.exe so ordinal imports resolve into RWL21.DLL) */
    int u_rwdl = recomp_pe_bind(&g_rwdl, hle_resolve_or_stub);
    int u_rwl  = recomp_pe_bind(&g_rwl,  hle_resolve_or_stub);
    int u_mib  = recomp_pe_bind(&g_mib,  mib_resolve);
    fprintf(stderr, "[mib-host] Bound IATs: RWDL8D21(unres=%d) RWL21(unres=%d) MiB(unres=%d) dispatch=%u\n",
            u_rwdl, u_rwl, u_mib, recomp_dispatch_count);

    /* Configure display scaling & bars before opening the SDL2 screen */
    if (g_integer_scale) snprintf(g_scale_mode, sizeof g_scale_mode, "integer");
    if (!hle_screen_scale(g_scale_mode)) {
        fprintf(stderr, "[mib-host] WARNING: unknown --scale-mode '%s', using 'sharp'\n", g_scale_mode);
        snprintf(g_scale_mode, sizeof g_scale_mode, "sharp");
        hle_screen_scale("sharp");
    }
    hle_screen_bars(g_bars_blur);

    /* Open SDL2 window (or headless pump) FIRST, then chain our primary hook */
    hle_screen_key_hook  = on_screen_key;
    hle_screen_poll_hook = on_pump_poll;
    if (hle_screen_open("Men in Black (mib-recomp)", g_fullscreen, g_headless) != 0) {
        fprintf(stderr, "[mib-host] WARNING: hle_screen_open failed; continuing headless\n");
    } else if (!g_headless && !g_fullscreen) {
        SDL_Window *win = hle_screen_sdl_window();
        if (win) {
            int want_w = 640 * g_scale_factor;
            int want_h = 480 * g_scale_factor;
            int dw = 0, dh = 0;
            if (hle_screen_desktop(&dw, &dh) && dw > 0 && dh > 0) {
                while (g_scale_factor > 1 && (want_w > dw || want_h > dh)) {
                    g_scale_factor--;
                    want_w = 640 * g_scale_factor;
                    want_h = 480 * g_scale_factor;
                }
            }
            SDL_SetWindowSize(win, want_w, want_h);
            SDL_SetWindowPosition(win, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED);
        }
    }
    gamepad_init();

    g_screen_primary_hook = hle_dd_primary_hook;
    hle_dd_primary_hook   = on_dd_primary;

    if (g_max_sec > 0) {
        pthread_t wt;
        int err = pthread_create(&wt, NULL, watchdog_thread, NULL);
        if (err) {
            fprintf(stderr, "[mib-host] ERROR: cannot start watchdog: %s\n", strerror(err));
            return 1;
        }
        pthread_detach(wt);
    }

    /* Run DllMain(DLL_PROCESS_ATTACH) on both lifted RenderWare DLLs */
    uint32_t dll_args[3] = { g_rwdl.base, 1u, 0u };
    uint32_t r1 = hle_call_guest(g_rwdl.entry, 3, dll_args);
    dll_args[0] = g_rwl.base;
    uint32_t r2 = hle_call_guest(g_rwl.entry, 3, dll_args);
    fprintf(stderr, "[mib-host] DllMain: RWDL8D21 -> %u, RWL21 -> %u\n", r1, r2);

    /* Boot MiB.exe */
    fprintf(stderr, "[mib-host] Booting %s (0x%08X) from \"%s\"\n", guest_exe, g_mib.entry, g_game_dir);
    uint32_t noargs[1] = { 0 };
    uint32_t rc = hle_call_guest(g_mib.entry, 0, noargs);
    mib_avi_close();
    if (g_sdl_pad) { SDL_GameControllerClose(g_sdl_pad); g_sdl_pad = NULL; }
    print_summary("Returned from WinMainCRTStartup");
    return (int)rc;
}
