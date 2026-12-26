/*
 * Hand-written Windows 32-bit native32 host for Men in Black: The Game (1997).
 * NOT auto-generated.
 *
 * Runs the statically recompiled x86 game on Windows via sp00nznet/pcrecomp's
 * runtime/native32 (inline-asm native bridge, DEP callback trampoline, machine
 * lock, C++ EH / guest SEH, 8-bit palette device, and private reg32 registry).
 *
 * Supports both build modes automatically by inspecting recomp_dispatch_table:
 *   1. Full 3-module static lift (default `python run_lift.py`):
 *        MiB.exe      @ 0x00400000
 *        RWL21.DLL    @ 0x10400000 (relocated in-memory from retail PE .reloc)
 *        RWDL8D21.DLL @ 0x11000000 (relocated in-memory from retail PE .reloc)
 *   2. Single-EXE lift (`python run_lift.py --exe-only`) or `--native-rw`:
 *        MiB.exe      @ 0x00400000 (lifted)
 *        RWL21.DLL + RWDL*.DLL loaded natively from --game-dir / Program DLLs.
 *
 * DirectDraw presentation:
 *   - By default uses a built-in 8-bit software IDirectDraw implementation
 *     backed by Win32 top-down 8bpp DIB sections + StretchDIBits, so the game
 *     runs windowed at 640x480 on modern 32-bit Windows 10/11 desktops and on
 *     headless offscreen desktops without display mode switching.
 *   - Pass `--native-ddraw` to forward DirectDrawCreate to system ddraw.dll
 *     (relaunching under __COMPAT_LAYER=256COLOR unless `--no-compat-color`).
 *
 * Linked at /BASE:0x60000000 /DYNAMICBASE:NO /NXCOMPAT /STACK:0x40000 so the
 * initial loader stack stays clear of 0x00400000; native32_hold_image reserves
 * all guest image ranges before process init, and main() runs lifted execution
 * on a dedicated 16 MB worker thread.
 */
#define WIN32_LEAN_AND_MEAN
#define CINTERFACE
#ifndef _CRT_SECURE_NO_WARNINGS
#define _CRT_SECURE_NO_WARNINGS
#endif
#include <windows.h>
#include <mmsystem.h>
#include <ddraw.h>
#include <ctype.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "native32.h"
#include "recomp_trace.h"
#include "mib_build.h"
#include "mib_identity.h"

#define BASE_MIB        0x00400000u
#define BASE_RWL21      0x10400000u
#define BASE_RWDL8D     0x11000000u
#define DUMMY_MCI_HWND  0x0000BEEFu
#define DUMMY_FIND_HND  0x0000F1D0u
#define DUMMY_RWDL_HND  0x0000F1D1u

#define ARG(n) MEM32(g_esp + 4u + 4u * (uint32_t)(n))

/* Run a potentially blocking Win32 API with the guest machine lock released. */
#define UNLOCKED(call) do {                                   \
    uint32_t esp_ = g_esp;                                    \
    int depth_ = mach_release();                              \
    call;                                                     \
    DWORD err_ = GetLastError();                              \
    mach_reacquire(depth_);                                   \
    g_esp = esp_;                                             \
    SetLastError(err_);                                       \
} while (0)

/* Host configuration */
static char g_game_dir[MAX_PATH];
static char g_cd_dir[MAX_PATH];
static char g_exe_path[MAX_PATH];
static char g_rwl_path[MAX_PATH];
static char g_rwdl_path[MAX_PATH];
static char g_report_exe[MAX_PATH];
static char g_reg_temp[MAX_PATH];
static char g_capture_dir[MAX_PATH];
static char g_publisher[128] = "Gremlin Interactive";

static int      g_has_movies      = 0;
static int      g_skip_movies     = 0;
static int      g_headless        = 0;
static int      g_dry_run         = 0;
static int      g_demo_mode       = 0;
static int      g_force_native_rw = 0;
static int      g_use_softdd      = 1;
static int      g_no_compat_color = 0;
static int      g_rwl_lifted      = 0;
static int      g_rwdl_lifted     = 0;
static int      g_rwdl_attached   = 0;
static DWORD    g_max_sec         = 0;
static uint16_t g_lang_lcid       = 0; /* 0 = auto */

static uint32_t g_mib_span  = 0;
static uint32_t g_rwl_span  = 0;
static uint32_t g_rwdl_span = 0;

static HWND     g_game_hwnd     = NULL;
static WNDPROC  g_orig_wndproc  = NULL;
static LONG     g_cursor_x      = 320;
static LONG     g_cursor_y      = 240;
static volatile LONG g_flips    = 0;
static volatile LONG g_presents = 0;
static volatile LONG g_captures = 0;
static uint64_t g_last_cap_hash = 0;
static DWORD    g_start_tick    = 0;

/* ---- Case-insensitive substring & path helpers ---- */
static const char* stristr_local(const char* hay, const char* needle) {
    if (!hay || !needle || !*needle) return hay;
    size_t nlen = strlen(needle);
    for (; *hay; hay++) {
        if (_strnicmp(hay, needle, nlen) == 0) return hay;
    }
    return NULL;
}

static const char* path_basename(const char* p) {
    if (!p) return "";
    const char* s = p;
    for (const char* q = p; *q; q++) {
        if (*q == '\\' || *q == '/' || *q == ':') s = q + 1;
    }
    return s;
}

static int file_exists(const char* path) {
    DWORD a = GetFileAttributesA(path);
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}

static int dir_exists(const char* path) {
    DWORD a = GetFileAttributesA(path);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

/* Fallback for case-sensitive filesystems (e.g., WSL2 \\wsl.localhost\ or
 * NTFS case-sensitive directories): resolves each path component under
 * g_game_dir / g_cd_dir case-insensitively via FindFirstFileA. */
static int resolve_ci_under(const char* root, const char* path, char* out, size_t outsz) {
    size_t rlen = strlen(root);
    if (!rlen || _strnicmp(path, root, rlen) != 0) return 0;
    const char* rest = path + rlen;
    if (*rest != '\\' && *rest != '/') return 0;
    while (*rest == '\\' || *rest == '/') rest++;
    if (!*rest) return 0;

    char cur[MAX_PATH];
    lstrcpynA(cur, root, sizeof cur);
    while (*rest) {
        const char* sep = rest;
        while (*sep && *sep != '\\' && *sep != '/') sep++;
        size_t clen = (size_t)(sep - rest);
        if (clen == 0 || clen >= MAX_PATH) return 0;
        char want[MAX_PATH];
        memcpy(want, rest, clen);
        want[clen] = 0;

        char pat[MAX_PATH];
        _snprintf(pat, sizeof pat - 1, "%s\\*", cur);
        pat[sizeof pat - 1] = 0;
        WIN32_FIND_DATAA fd;
        HANDLE fh = FindFirstFileA(pat, &fd);
        if (fh == INVALID_HANDLE_VALUE) return 0;
        int found = 0;
        do {
            if (_stricmp(fd.cFileName, want) == 0) {
                char next[MAX_PATH];
                _snprintf(next, sizeof next - 1, "%s\\%s", cur, fd.cFileName);
                next[sizeof next - 1] = 0;
                lstrcpynA(cur, next, sizeof cur);
                found = 1;
                break;
            }
        } while (FindNextFileA(fh, &fd));
        FindClose(fh);
        if (!found) return 0;

        rest = sep;
        while (*rest == '\\' || *rest == '/') rest++;
    }
    lstrcpynA(out, cur, (int)outsz);
    return 1;
}

static int resolve_ci_path(const char* path, char* out, size_t outsz) {
    if (!path || !*path) return 0;
    if (resolve_ci_under(g_game_dir, path, out, outsz)) return 1;
    if (g_cd_dir[0] && _stricmp(g_cd_dir, g_game_dir) != 0 &&
        resolve_ci_under(g_cd_dir, path, out, outsz)) return 1;
    /* Relative path against g_game_dir */
    if (!(path[0] == '\\' || path[0] == '/' || (path[0] && path[1] == ':'))) {
        char joined[MAX_PATH];
        _snprintf(joined, sizeof joined - 1, "%s\\%s", g_game_dir, path);
        joined[sizeof joined - 1] = 0;
        return resolve_ci_under(g_game_dir, joined, out, outsz);
    }
    return 0;
}

static int locate_binary(const char* game_dir, const char* filename, char* out, size_t outsz) {
    static const char* const subdirs[] = { "", "\\Program DLLs", "\\Shared DLLs" };
    for (int i = 0; i < 3; i++) {
        char candidate[MAX_PATH];
        int n = _snprintf(candidate, sizeof candidate, "%s%s\\%s", game_dir, subdirs[i], filename);
        if (n < 0 || (size_t)n >= sizeof candidate || (size_t)n >= outsz) continue;
        if (file_exists(candidate)) {
            memcpy(out, candidate, (size_t)n + 1);
            return 1;
        }
        if (resolve_ci_under(game_dir, candidate, out, outsz) && file_exists(out)) return 1;
    }
    out[0] = 0;
    return 0;
}

static uint32_t pe_size_of_image(const char* path) {
    IMAGE_DOS_HEADER dos;
    IMAGE_NT_HEADERS32 nt;
    FILE* f = fopen(path, "rb");
    if (!f) return 0;
    int ok = fread(&dos, sizeof dos, 1, f) == 1 &&
             dos.e_magic == IMAGE_DOS_SIGNATURE &&
             fseek(f, dos.e_lfanew, SEEK_SET) == 0 &&
             fread(&nt, sizeof nt, 1, f) == 1 &&
             nt.Signature == IMAGE_NT_SIGNATURE;
    fclose(f);
    return ok ? nt.OptionalHeader.SizeOfImage : 0;
}

static int dispatch_has_range(uint32_t lo, uint32_t hi) {
    for (uint32_t i = 0; i < recomp_dispatch_count; i++) {
        uint32_t va = recomp_dispatch_table[i].address;
        if (va >= lo && va < hi) return 1;
    }
    return 0;
}

/* ---- Built-in 8-bit software IDirectDraw (windowed + headless safe) ---- */
typedef struct MibPal  MibPal;
typedef struct MibSurf MibSurf;
typedef struct MibDD   MibDD;

struct MibPal {
    IDirectDrawPaletteVtbl* lpVtbl;
    LONG refs;
    DWORD caps;
    PALETTEENTRY entries[256];
    MibDD* dd;
};

struct MibSurf {
    IDirectDrawSurfaceVtbl* lpVtbl;
    LONG refs;
    MibDD* dd;
    DWORD caps;
    int w, h, pitch;
    HDC hdc;
    HBITMAP hbmp;
    uint8_t* bits;
    MibSurf* attached;
    MibPal* pal;
    int has_srckey;
    uint8_t srckey_lo, srckey_hi;
    int is_primary;
};

struct MibDD {
    IDirectDrawVtbl* lpVtbl;
    LONG refs;
    HWND hwnd;
    int mode_w, mode_h, mode_bpp;
    MibSurf* primary;
};

static IDirectDrawVtbl        g_dd_vt;
static IDirectDrawSurfaceVtbl g_surf_vt;
static IDirectDrawPaletteVtbl g_pal_vt;
static MibDD* g_softdd = NULL;

static void active_palette_rgbquads(MibSurf* s, RGBQUAD out[256]) {
    MibPal* p = (s && s->pal) ? s->pal : ((g_softdd && g_softdd->primary) ? g_softdd->primary->pal : NULL);
    if (p) {
        for (int i = 0; i < 256; i++) {
            out[i].rgbRed      = p->entries[i].peRed;
            out[i].rgbGreen    = p->entries[i].peGreen;
            out[i].rgbBlue     = p->entries[i].peBlue;
            out[i].rgbReserved = 0;
        }
        return;
    }
    uint32_t sys[256];
    native32_system_palette(sys);
    for (int i = 0; i < 256; i++) {
        out[i].rgbRed      = (BYTE)((sys[i] >> 16) & 0xFFu);
        out[i].rgbGreen    = (BYTE)((sys[i] >> 8)  & 0xFFu);
        out[i].rgbBlue     = (BYTE)( sys[i]        & 0xFFu);
        out[i].rgbReserved = 0;
    }
}

static void softdd_present(MibSurf* prim) {
    if (!prim || !prim->bits || prim->w <= 0 || prim->h <= 0) return;
    InterlockedIncrement(&g_presents);

    RGBQUAD pal[256];
    active_palette_rgbquads(prim, pal);
    SetDIBColorTable(prim->hdc, 0, 256, pal);

    /* Present to game window when not headless */
    HWND hw = (prim->dd && prim->dd->hwnd) ? prim->dd->hwnd : g_game_hwnd;
    if (!g_headless && hw && IsWindow(hw)) {
        RECT rc;
        if (GetClientRect(hw, &rc) && rc.right > 0 && rc.bottom > 0) {
            struct { BITMAPINFOHEADER h; RGBQUAD c[256]; } bi;
            memset(&bi, 0, sizeof bi);
            bi.h.biSize        = sizeof(BITMAPINFOHEADER);
            bi.h.biWidth       = prim->w;
            bi.h.biHeight      = -prim->h;
            bi.h.biPlanes      = 1;
            bi.h.biBitCount    = 8;
            bi.h.biCompression = BI_RGB;
            bi.h.biClrUsed     = 256;
            memcpy(bi.c, pal, sizeof pal);
            HDC dc = GetDC(hw);
            if (dc) {
                SetStretchBltMode(dc, COLORONCOLOR);
                StretchDIBits(dc, 0, 0, rc.right, rc.bottom,
                              0, 0, prim->w, prim->h,
                              prim->bits, (const BITMAPINFO*)&bi, DIB_RGB_COLORS, SRCCOPY);
                ReleaseDC(hw, dc);
            }
        }
    }

    /* Optional PPM frame capture for smoke testing */
    if (!g_capture_dir[0] || g_captures >= 32) return;
    uint64_t hval = 14695981039346656037ull;
    int nonblack = 0;
    for (int y = 0; y < prim->h; y++) {
        const uint8_t* row = prim->bits + (size_t)y * (size_t)prim->pitch;
        for (int x = 0; x < prim->w; x++) {
            RGBQUAD q = pal[row[x]];
            uint32_t rgb = ((uint32_t)q.rgbRed << 16) | ((uint32_t)q.rgbGreen << 8) | q.rgbBlue;
            if (rgb) nonblack++;
            hval ^= rgb;
            hval *= 1099511628211ull;
        }
    }
    if (nonblack > 200 && hval != g_last_cap_hash) {
        g_last_cap_hash = hval;
        LONG idx = InterlockedIncrement(&g_captures) - 1;
        char path[MAX_PATH];
        _snprintf(path, sizeof path - 1, "%s\\win32_frame_%03ld.ppm", g_capture_dir, idx);
        path[sizeof path - 1] = 0;
        FILE* f = fopen(path, "wb");
        if (f) {
            fprintf(f, "P6\n%d %d\n255\n", prim->w, prim->h);
            uint8_t* rgbrow = (uint8_t*)malloc((size_t)prim->w * 3u);
            if (rgbrow) {
                for (int y = 0; y < prim->h; y++) {
                    const uint8_t* row = prim->bits + (size_t)y * (size_t)prim->pitch;
                    for (int x = 0; x < prim->w; x++) {
                        RGBQUAD q = pal[row[x]];
                        rgbrow[x * 3 + 0] = q.rgbRed;
                        rgbrow[x * 3 + 1] = q.rgbGreen;
                        rgbrow[x * 3 + 2] = q.rgbBlue;
                    }
                    fwrite(rgbrow, 1, (size_t)prim->w * 3u, f);
                }
                free(rgbrow);
            }
            fclose(f);
            fprintf(stderr, "[mib-win32] captured %s (%dx%d 8bpp, nonblack=%d, t=%.2fs)\n",
                    path, prim->w, prim->h, nonblack, (double)(GetTickCount() - g_start_tick) / 1000.0);
        }
    }
}

static MibSurf* surf_alloc(MibDD* dd, int w, int h, DWORD caps, int is_primary) {
    MibSurf* s = (MibSurf*)calloc(1, sizeof *s);
    if (!s) return NULL;
    s->lpVtbl     = &g_surf_vt;
    s->refs       = 1;
    s->dd         = dd;
    s->caps       = caps;
    s->w          = w > 0 ? w : 640;
    s->h          = h > 0 ? h : 480;
    s->pitch      = (s->w + 3) & ~3;
    s->is_primary = is_primary;

    struct { BITMAPINFOHEADER hdr; RGBQUAD c[256]; } bi;
    memset(&bi, 0, sizeof bi);
    bi.hdr.biSize        = sizeof(BITMAPINFOHEADER);
    bi.hdr.biWidth       = s->w;
    bi.hdr.biHeight      = -s->h;
    bi.hdr.biPlanes      = 1;
    bi.hdr.biBitCount    = 8;
    bi.hdr.biCompression = BI_RGB;
    bi.hdr.biClrUsed     = 256;
    active_palette_rgbquads(NULL, bi.c);

    s->hdc  = CreateCompatibleDC(NULL);
    s->hbmp = CreateDIBSection(s->hdc, (const BITMAPINFO*)&bi, DIB_RGB_COLORS, (void**)&s->bits, NULL, 0);
    if (!s->hdc || !s->hbmp || !s->bits) {
        if (s->hbmp) DeleteObject(s->hbmp);
        if (s->hdc) DeleteDC(s->hdc);
        free(s);
        return NULL;
    }
    SelectObject(s->hdc, s->hbmp);
    memset(s->bits, 0, (size_t)s->pitch * (size_t)s->h);
    return s;
}

static void surf_fill_desc(const MibSurf* s, LPDDSURFACEDESC d) {
    if (!d) return;
    DWORD sz = d->dwSize ? d->dwSize : (DWORD)sizeof(DDSURFACEDESC);
    memset(d, 0, sz);
    d->dwSize  = sz;
    d->dwFlags = DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PITCH | DDSD_PIXELFORMAT;
    d->dwWidth  = (DWORD)s->w;
    d->dwHeight = (DWORD)s->h;
    d->lPitch   = (LONG)s->pitch;
    d->ddsCaps.dwCaps = s->caps;
    d->ddpfPixelFormat.dwSize        = sizeof(DDPIXELFORMAT);
    d->ddpfPixelFormat.dwFlags       = DDPF_RGB | DDPF_PALETTEINDEXED8;
    d->ddpfPixelFormat.dwRGBBitCount = 8;
}

/* -- IDirectDrawPalette -- */
static HRESULT WINAPI pal_QI(LPDIRECTDRAWPALETTE self, REFIID riid, LPVOID* out) {
    (void)riid;
    if (!out) return E_POINTER;
    *out = self;
    self->lpVtbl->AddRef(self);
    return DD_OK;
}
static ULONG WINAPI pal_AddRef(LPDIRECTDRAWPALETTE self) {
    return (ULONG)InterlockedIncrement(&((MibPal*)self)->refs);
}
static ULONG WINAPI pal_Release(LPDIRECTDRAWPALETTE self) {
    MibPal* p = (MibPal*)self;
    LONG r = InterlockedDecrement(&p->refs);
    if (r <= 0) free(p);
    return (ULONG)(r > 0 ? r : 0);
}
static HRESULT WINAPI pal_GetCaps(LPDIRECTDRAWPALETTE self, LPDWORD caps) {
    if (caps) *caps = ((MibPal*)self)->caps;
    return DD_OK;
}
static HRESULT WINAPI pal_GetEntries(LPDIRECTDRAWPALETTE self, DWORD flags, DWORD start, DWORD count, LPPALETTEENTRY out) {
    (void)flags;
    MibPal* p = (MibPal*)self;
    if (!out || start >= 256) return DDERR_INVALIDPARAMS;
    if (start + count > 256) count = 256 - start;
    memcpy(out, p->entries + start, count * sizeof(PALETTEENTRY));
    return DD_OK;
}
static HRESULT WINAPI pal_Init(LPDIRECTDRAWPALETTE self, LPDIRECTDRAW dd, DWORD flags, LPPALETTEENTRY pe) {
    (void)self; (void)dd; (void)flags; (void)pe;
    return DD_OK;
}
static HRESULT WINAPI pal_SetEntries(LPDIRECTDRAWPALETTE self, DWORD flags, DWORD start, DWORD count, LPPALETTEENTRY in) {
    (void)flags;
    MibPal* p = (MibPal*)self;
    if (!in || start >= 256) return DDERR_INVALIDPARAMS;
    if (start + count > 256) count = 256 - start;
    memcpy(p->entries + start, in, count * sizeof(PALETTEENTRY));
    if (p->dd && p->dd->primary && p->dd->primary->pal == p) {
        softdd_present(p->dd->primary);
    }
    return DD_OK;
}

/* -- IDirectDrawSurface -- */
static HRESULT WINAPI surf_QI(LPDIRECTDRAWSURFACE self, REFIID riid, LPVOID* out) {
    (void)riid;
    if (!out) return E_POINTER;
    *out = self;
    self->lpVtbl->AddRef(self);
    return DD_OK;
}
static ULONG WINAPI surf_AddRef(LPDIRECTDRAWSURFACE self) {
    return (ULONG)InterlockedIncrement(&((MibSurf*)self)->refs);
}
static ULONG WINAPI surf_Release(LPDIRECTDRAWSURFACE self) {
    MibSurf* s = (MibSurf*)self;
    LONG r = InterlockedDecrement(&s->refs);
    if (r <= 0) {
        if (s->attached) surf_Release((LPDIRECTDRAWSURFACE)s->attached);
        if (s->pal) pal_Release((LPDIRECTDRAWPALETTE)s->pal);
        if (s->dd && s->dd->primary == s) s->dd->primary = NULL;
        if (s->hbmp) DeleteObject(s->hbmp);
        if (s->hdc) DeleteDC(s->hdc);
        free(s);
    }
    return (ULONG)(r > 0 ? r : 0);
}
static HRESULT WINAPI surf_AddAttached(LPDIRECTDRAWSURFACE s, LPDIRECTDRAWSURFACE a) { (void)s; (void)a; return DD_OK; }
static HRESULT WINAPI surf_AddOverlayDirty(LPDIRECTDRAWSURFACE s, LPRECT r) { (void)s; (void)r; return DD_OK; }
static HRESULT WINAPI surf_Blt(LPDIRECTDRAWSURFACE self, LPRECT dst_rc, LPDIRECTDRAWSURFACE src_i,
                               LPRECT src_rc, DWORD flags, LPDDBLTFX fx) {
    MibSurf* dst = (MibSurf*)self;
    int dx0 = dst_rc ? dst_rc->left   : 0;
    int dy0 = dst_rc ? dst_rc->top    : 0;
    int dx1 = dst_rc ? dst_rc->right  : dst->w;
    int dy1 = dst_rc ? dst_rc->bottom : dst->h;
    if (dx0 < 0) dx0 = 0;
    if (dy0 < 0) dy0 = 0;
    if (dx1 > dst->w) dx1 = dst->w;
    if (dy1 > dst->h) dy1 = dst->h;
    int dw = dx1 - dx0, dh = dy1 - dy0;
    if (dw <= 0 || dh <= 0) return DD_OK;

    if ((flags & DDBLT_COLORFILL) && fx) {
        uint8_t fill = (uint8_t)(fx->dwFillColor & 0xFFu);
        for (int y = dy0; y < dy1; y++) {
            memset(dst->bits + (size_t)y * (size_t)dst->pitch + dx0, fill, (size_t)dw);
        }
        if (dst->is_primary) softdd_present(dst);
        return DD_OK;
    }

    MibSurf* src = (MibSurf*)src_i;
    if (!src || !src->bits) return DD_OK;
    int sx0 = src_rc ? src_rc->left   : 0;
    int sy0 = src_rc ? src_rc->top    : 0;
    int sx1 = src_rc ? src_rc->right  : src->w;
    int sy1 = src_rc ? src_rc->bottom : src->h;
    int sw = sx1 - sx0, sh = sy1 - sy0;
    if (sw <= 0 || sh <= 0) return DD_OK;

    int use_ck = ((flags & DDBLT_KEYSRC) && src->has_srckey) || ((flags & DDBLT_KEYSRCOVERRIDE) && fx);
    uint8_t ck_lo = (flags & DDBLT_KEYSRCOVERRIDE) && fx ? (uint8_t)fx->ddckSrcColorkey.dwColorSpaceLowValue : src->srckey_lo;
    uint8_t ck_hi = (flags & DDBLT_KEYSRCOVERRIDE) && fx ? (uint8_t)fx->ddckSrcColorkey.dwColorSpaceHighValue : src->srckey_hi;

    for (int j = 0; j < dh; j++) {
        int sy = sy0 + (sh == dh ? j : j * sh / dh);
        if (sy < 0 || sy >= src->h) continue;
        const uint8_t* srow = src->bits + (size_t)sy * (size_t)src->pitch;
        uint8_t* drow = dst->bits + (size_t)(dy0 + j) * (size_t)dst->pitch;
        if (!use_ck && sw == dw && sx0 >= 0 && sx0 + dw <= src->w) {
            memcpy(drow + dx0, srow + sx0, (size_t)dw);
        } else {
            for (int i = 0; i < dw; i++) {
                int sx = sx0 + (sw == dw ? i : i * sw / dw);
                if (sx < 0 || sx >= src->w) continue;
                uint8_t px = srow[sx];
                if (use_ck && px >= ck_lo && px <= ck_hi) continue;
                drow[dx0 + i] = px;
            }
        }
    }
    if (dst->is_primary) softdd_present(dst);
    return DD_OK;
}
static HRESULT WINAPI surf_BltBatch(LPDIRECTDRAWSURFACE s, LPDDBLTBATCH b, DWORD n, DWORD f) { (void)s; (void)b; (void)n; (void)f; return DD_OK; }
static HRESULT WINAPI surf_BltFast(LPDIRECTDRAWSURFACE self, DWORD x, DWORD y, LPDIRECTDRAWSURFACE src_i,
                                   LPRECT src_rc, DWORD trans) {
    MibSurf* src = (MibSurf*)src_i;
    if (!src) return DDERR_INVALIDPARAMS;
    int sw = src_rc ? (src_rc->right - src_rc->left) : src->w;
    int sh = src_rc ? (src_rc->bottom - src_rc->top) : src->h;
    RECT dst_rc = { (LONG)x, (LONG)y, (LONG)x + sw, (LONG)y + sh };
    DWORD flags = (trans & DDBLTFAST_SRCCOLORKEY) ? DDBLT_KEYSRC : 0u;
    return surf_Blt(self, &dst_rc, src_i, src_rc, flags, NULL);
}
static HRESULT WINAPI surf_DelAttached(LPDIRECTDRAWSURFACE s, DWORD f, LPDIRECTDRAWSURFACE a) { (void)s; (void)f; (void)a; return DD_OK; }
static HRESULT WINAPI surf_EnumAttached(LPDIRECTDRAWSURFACE s, LPVOID c, LPDDENUMSURFACESCALLBACK cb) { (void)s; (void)c; (void)cb; return DD_OK; }
static HRESULT WINAPI surf_EnumOverlay(LPDIRECTDRAWSURFACE s, DWORD f, LPVOID c, LPDDENUMSURFACESCALLBACK cb) { (void)s; (void)f; (void)c; (void)cb; return DD_OK; }
static HRESULT WINAPI surf_Flip(LPDIRECTDRAWSURFACE self, LPDIRECTDRAWSURFACE target, DWORD flags) {
    (void)target; (void)flags;
    MibSurf* prim = (MibSurf*)self;
    if (prim->attached) {
        MibSurf* back = prim->attached;
        HDC     thdc  = prim->hdc;  prim->hdc  = back->hdc;  back->hdc  = thdc;
        HBITMAP thbmp = prim->hbmp; prim->hbmp = back->hbmp; back->hbmp = thbmp;
        uint8_t* tbit = prim->bits; prim->bits = back->bits; back->bits = tbit;
    }
    InterlockedIncrement(&g_flips);
    softdd_present(prim);
    return DD_OK;
}
static HRESULT WINAPI surf_GetAttached(LPDIRECTDRAWSURFACE self, LPDDSCAPS caps, LPDIRECTDRAWSURFACE* out) {
    (void)caps;
    MibSurf* s = (MibSurf*)self;
    if (!out) return E_POINTER;
    if (!s->attached) return DDERR_NOTFOUND;
    *out = (LPDIRECTDRAWSURFACE)s->attached;
    surf_AddRef(*out);
    return DD_OK;
}
static HRESULT WINAPI surf_GetBltStatus(LPDIRECTDRAWSURFACE s, DWORD f) { (void)s; (void)f; return DD_OK; }
static HRESULT WINAPI surf_GetCaps(LPDIRECTDRAWSURFACE self, LPDDSCAPS caps) {
    if (caps) caps->dwCaps = ((MibSurf*)self)->caps;
    return DD_OK;
}
static HRESULT WINAPI surf_GetClipper(LPDIRECTDRAWSURFACE s, LPDIRECTDRAWCLIPPER* c) { (void)s; if (c) *c = NULL; return DDERR_NOCLIPPERATTACHED; }
static HRESULT WINAPI surf_GetColorKey(LPDIRECTDRAWSURFACE self, DWORD f, LPDDCOLORKEY ck) {
    (void)f;
    MibSurf* s = (MibSurf*)self;
    if (!ck) return E_POINTER;
    ck->dwColorSpaceLowValue  = s->srckey_lo;
    ck->dwColorSpaceHighValue = s->srckey_hi;
    return DD_OK;
}
static HRESULT WINAPI surf_GetDC(LPDIRECTDRAWSURFACE self, HDC* out) {
    MibSurf* s = (MibSurf*)self;
    if (!out) return E_POINTER;
    RGBQUAD pal[256];
    active_palette_rgbquads(s, pal);
    SetDIBColorTable(s->hdc, 0, 256, pal);
    *out = s->hdc;
    return DD_OK;
}
static HRESULT WINAPI surf_GetFlipStatus(LPDIRECTDRAWSURFACE s, DWORD f) { (void)s; (void)f; return DD_OK; }
static HRESULT WINAPI surf_GetOverlayPos(LPDIRECTDRAWSURFACE s, LPLONG x, LPLONG y) { (void)s; if (x) *x = 0; if (y) *y = 0; return DD_OK; }
static HRESULT WINAPI surf_GetPalette(LPDIRECTDRAWSURFACE self, LPDIRECTDRAWPALETTE* out) {
    MibSurf* s = (MibSurf*)self;
    if (!out) return E_POINTER;
    *out = (LPDIRECTDRAWPALETTE)s->pal;
    if (*out) pal_AddRef(*out);
    return *out ? DD_OK : DDERR_NOPALETTEATTACHED;
}
static HRESULT WINAPI surf_GetPixelFormat(LPDIRECTDRAWSURFACE self, LPDDPIXELFORMAT pf) {
    (void)self;
    if (!pf) return E_POINTER;
    memset(pf, 0, sizeof *pf);
    pf->dwSize = sizeof *pf;
    pf->dwFlags = DDPF_RGB | DDPF_PALETTEINDEXED8;
    pf->dwRGBBitCount = 8;
    return DD_OK;
}
static HRESULT WINAPI surf_GetSurfaceDesc(LPDIRECTDRAWSURFACE self, LPDDSURFACEDESC d) {
    surf_fill_desc((const MibSurf*)self, d);
    return DD_OK;
}
static HRESULT WINAPI surf_Init(LPDIRECTDRAWSURFACE s, LPDIRECTDRAW d, LPDDSURFACEDESC desc) { (void)s; (void)d; (void)desc; return DD_OK; }
static HRESULT WINAPI surf_IsLost(LPDIRECTDRAWSURFACE s) { (void)s; return DD_OK; }
static HRESULT WINAPI surf_Lock(LPDIRECTDRAWSURFACE self, LPRECT rc, LPDDSURFACEDESC d, DWORD flags, HANDLE ev) {
    (void)flags; (void)ev;
    MibSurf* s = (MibSurf*)self;
    if (!d) return E_POINTER;
    surf_fill_desc(s, d);
    int x = rc ? rc->left : 0;
    int y = rc ? rc->top  : 0;
    if (x < 0) x = 0;
    if (y < 0) y = 0;
    d->dwFlags |= DDSD_LPSURFACE;
    d->lpSurface = s->bits + (size_t)y * (size_t)s->pitch + x;
    return DD_OK;
}
static HRESULT WINAPI surf_ReleaseDC(LPDIRECTDRAWSURFACE self, HDC dc) {
    (void)dc;
    MibSurf* s = (MibSurf*)self;
    GdiFlush();
    if (s->is_primary) softdd_present(s);
    return DD_OK;
}
static HRESULT WINAPI surf_Restore(LPDIRECTDRAWSURFACE s) { (void)s; return DD_OK; }
static HRESULT WINAPI surf_SetClipper(LPDIRECTDRAWSURFACE s, LPDIRECTDRAWCLIPPER c) { (void)s; (void)c; return DD_OK; }
static HRESULT WINAPI surf_SetColorKey(LPDIRECTDRAWSURFACE self, DWORD flags, LPDDCOLORKEY ck) {
    MibSurf* s = (MibSurf*)self;
    if (flags & DDCKEY_SRCBLT) {
        if (ck) {
            s->has_srckey = 1;
            s->srckey_lo  = (uint8_t)(ck->dwColorSpaceLowValue  & 0xFFu);
            s->srckey_hi  = (uint8_t)(ck->dwColorSpaceHighValue & 0xFFu);
        } else {
            s->has_srckey = 0;
        }
    }
    return DD_OK;
}
static HRESULT WINAPI surf_SetOverlayPos(LPDIRECTDRAWSURFACE s, LONG x, LONG y) { (void)s; (void)x; (void)y; return DD_OK; }
static HRESULT WINAPI surf_SetPalette(LPDIRECTDRAWSURFACE self, LPDIRECTDRAWPALETTE pal) {
    MibSurf* s = (MibSurf*)self;
    if (s->pal) pal_Release((LPDIRECTDRAWPALETTE)s->pal);
    s->pal = (MibPal*)pal;
    if (s->pal) pal_AddRef(pal);
    if (s->is_primary) softdd_present(s);
    return DD_OK;
}
static HRESULT WINAPI surf_Unlock(LPDIRECTDRAWSURFACE self, LPVOID ptr) {
    (void)ptr;
    MibSurf* s = (MibSurf*)self;
    if (s->is_primary) softdd_present(s);
    return DD_OK;
}
static HRESULT WINAPI surf_UpdateOverlay(LPDIRECTDRAWSURFACE s, LPRECT a, LPDIRECTDRAWSURFACE b, LPRECT c, DWORD d, LPDDOVERLAYFX e) {
    (void)s; (void)a; (void)b; (void)c; (void)d; (void)e; return DD_OK;
}
static HRESULT WINAPI surf_UpdateOverlayDisp(LPDIRECTDRAWSURFACE s, DWORD f) { (void)s; (void)f; return DD_OK; }
static HRESULT WINAPI surf_UpdateOverlayZ(LPDIRECTDRAWSURFACE s, DWORD f, LPDIRECTDRAWSURFACE r) { (void)s; (void)f; (void)r; return DD_OK; }

/* -- IDirectDraw -- */
static HRESULT WINAPI dd_QI(LPDIRECTDRAW self, REFIID riid, LPVOID* out) {
    (void)riid;
    if (!out) return E_POINTER;
    *out = self;
    self->lpVtbl->AddRef(self);
    return DD_OK;
}
static ULONG WINAPI dd_AddRef(LPDIRECTDRAW self) {
    return (ULONG)InterlockedIncrement(&((MibDD*)self)->refs);
}
static ULONG WINAPI dd_Release(LPDIRECTDRAW self) {
    MibDD* d = (MibDD*)self;
    LONG r = InterlockedDecrement(&d->refs);
    if (r <= 0) {
        if (g_softdd == d) g_softdd = NULL;
        free(d);
    }
    return (ULONG)(r > 0 ? r : 0);
}
static HRESULT WINAPI dd_Compact(LPDIRECTDRAW s) { (void)s; return DD_OK; }
static HRESULT WINAPI dd_CreateClipper(LPDIRECTDRAW s, DWORD f, LPDIRECTDRAWCLIPPER* o, IUnknown* u) { (void)s; (void)f; (void)o; (void)u; return E_NOTIMPL; }
static HRESULT WINAPI dd_CreatePalette(LPDIRECTDRAW self, DWORD flags, LPPALETTEENTRY entries,
                                       LPDIRECTDRAWPALETTE* out, IUnknown* outer) {
    (void)outer;
    if (!out) return E_POINTER;
    MibPal* p = (MibPal*)calloc(1, sizeof *p);
    if (!p) return E_OUTOFMEMORY;
    p->lpVtbl = &g_pal_vt;
    p->refs   = 1;
    p->caps   = flags;
    p->dd     = (MibDD*)self;
    if (entries) memcpy(p->entries, entries, 256 * sizeof(PALETTEENTRY));
    *out = (LPDIRECTDRAWPALETTE)p;
    return DD_OK;
}
static HRESULT WINAPI dd_CreateSurface(LPDIRECTDRAW self, LPDDSURFACEDESC desc,
                                       LPDIRECTDRAWSURFACE* out, IUnknown* outer) {
    (void)outer;
    MibDD* d = (MibDD*)self;
    if (!desc || !out) return E_POINTER;
    DWORD caps = (desc->dwFlags & DDSD_CAPS) ? desc->ddsCaps.dwCaps : DDSCAPS_OFFSCREENPLAIN;
    int is_prim = (caps & DDSCAPS_PRIMARYSURFACE) != 0;
    int w = (desc->dwFlags & DDSD_WIDTH)  ? (int)desc->dwWidth  : (d->mode_w ? d->mode_w : 640);
    int h = (desc->dwFlags & DDSD_HEIGHT) ? (int)desc->dwHeight : (d->mode_h ? d->mode_h : 480);

    MibSurf* s = surf_alloc(d, w, h, caps, is_prim);
    if (!s) return E_OUTOFMEMORY;
    if (is_prim) {
        d->primary = s;
        if ((caps & DDSCAPS_FLIP) || ((desc->dwFlags & DDSD_BACKBUFFERCOUNT) && desc->dwBackBufferCount > 0)) {
            s->attached = surf_alloc(d, w, h, DDSCAPS_BACKBUFFER | DDSCAPS_FLIP | DDSCAPS_SYSTEMMEMORY, 0);
        }
    }
    *out = (LPDIRECTDRAWSURFACE)s;
    return DD_OK;
}
static HRESULT WINAPI dd_DupSurface(LPDIRECTDRAW s, LPDIRECTDRAWSURFACE a, LPDIRECTDRAWSURFACE* b) { (void)s; (void)a; (void)b; return E_NOTIMPL; }
static HRESULT WINAPI dd_EnumModes(LPDIRECTDRAW s, DWORD f, LPDDSURFACEDESC d, LPVOID c, LPDDENUMMODESCALLBACK cb) {
    (void)s; (void)f; (void)d;
    if (cb) {
        DDSURFACEDESC m;
        memset(&m, 0, sizeof m);
        m.dwSize = sizeof m;
        m.dwFlags = DDSD_WIDTH | DDSD_HEIGHT | DDSD_PIXELFORMAT;
        m.dwWidth = 640; m.dwHeight = 480;
        m.ddpfPixelFormat.dwSize = sizeof(DDPIXELFORMAT);
        m.ddpfPixelFormat.dwFlags = DDPF_RGB | DDPF_PALETTEINDEXED8;
        m.ddpfPixelFormat.dwRGBBitCount = 8;
        cb(&m, c);
    }
    return DD_OK;
}
static HRESULT WINAPI dd_EnumSurfaces(LPDIRECTDRAW s, DWORD f, LPDDSURFACEDESC d, LPVOID c, LPDDENUMSURFACESCALLBACK cb) { (void)s; (void)f; (void)d; (void)c; (void)cb; return DD_OK; }
static HRESULT WINAPI dd_FlipToGDI(LPDIRECTDRAW s) { (void)s; return DD_OK; }
static HRESULT WINAPI dd_GetCaps(LPDIRECTDRAW s, LPDDCAPS hal, LPDDCAPS hel) {
    (void)s;
    if (hal) { DWORD sz = hal->dwSize; memset(hal, 0, sz); hal->dwSize = sz; hal->dwVidMemTotal = 16u << 20; hal->dwVidMemFree = 16u << 20; }
    if (hel) { DWORD sz = hel->dwSize; memset(hel, 0, sz); hel->dwSize = sz; hel->dwVidMemTotal = 16u << 20; hel->dwVidMemFree = 16u << 20; }
    return DD_OK;
}
static HRESULT WINAPI dd_GetDisplayMode(LPDIRECTDRAW self, LPDDSURFACEDESC d) {
    MibDD* dd = (MibDD*)self;
    if (!d) return E_POINTER;
    DWORD sz = d->dwSize ? d->dwSize : (DWORD)sizeof(DDSURFACEDESC);
    memset(d, 0, sz);
    d->dwSize = sz;
    d->dwFlags = DDSD_WIDTH | DDSD_HEIGHT | DDSD_PITCH | DDSD_PIXELFORMAT;
    d->dwWidth  = (DWORD)(dd->mode_w ? dd->mode_w : 640);
    d->dwHeight = (DWORD)(dd->mode_h ? dd->mode_h : 480);
    d->lPitch   = (LONG)d->dwWidth;
    d->ddpfPixelFormat.dwSize = sizeof(DDPIXELFORMAT);
    d->ddpfPixelFormat.dwFlags = DDPF_RGB | DDPF_PALETTEINDEXED8;
    d->ddpfPixelFormat.dwRGBBitCount = 8;
    return DD_OK;
}
static HRESULT WINAPI dd_GetFourCC(LPDIRECTDRAW s, LPDWORD n, LPDWORD c) { (void)s; (void)c; if (n) *n = 0; return DD_OK; }
static HRESULT WINAPI dd_GetGDISurf(LPDIRECTDRAW self, LPDIRECTDRAWSURFACE* out) {
    MibDD* d = (MibDD*)self;
    if (!out || !d->primary) return DDERR_NOTFOUND;
    *out = (LPDIRECTDRAWSURFACE)d->primary;
    surf_AddRef(*out);
    return DD_OK;
}
static HRESULT WINAPI dd_GetMonFreq(LPDIRECTDRAW s, LPDWORD hz) { (void)s; if (hz) *hz = 60; return DD_OK; }
static HRESULT WINAPI dd_GetScanLine(LPDIRECTDRAW s, LPDWORD sl) { (void)s; if (sl) *sl = 0; return DD_OK; }
static HRESULT WINAPI dd_GetVBlank(LPDIRECTDRAW s, LPBOOL vb) { (void)s; if (vb) *vb = TRUE; return DD_OK; }
static HRESULT WINAPI dd_Init(LPDIRECTDRAW s, GUID* g) { (void)s; (void)g; return DD_OK; }
static HRESULT WINAPI dd_RestoreMode(LPDIRECTDRAW s) { (void)s; return DD_OK; }
static HRESULT WINAPI dd_SetCoopLevel(LPDIRECTDRAW self, HWND hwnd, DWORD flags) {
    (void)flags;
    ((MibDD*)self)->hwnd = hwnd;
    if (hwnd) g_game_hwnd = hwnd;
    return DD_OK;
}
static HRESULT WINAPI dd_SetDisplayMode(LPDIRECTDRAW self, DWORD w, DWORD h, DWORD bpp) {
    MibDD* d = (MibDD*)self;
    d->mode_w   = (int)w;
    d->mode_h   = (int)h;
    d->mode_bpp = (int)bpp;
    fprintf(stderr, "[mib-win32] softdd SetDisplayMode(%lux%lu@%lubpp)\n",
            (unsigned long)w, (unsigned long)h, (unsigned long)bpp);
    return DD_OK;
}
static HRESULT WINAPI dd_WaitVBlank(LPDIRECTDRAW s, DWORD f, HANDLE e) { (void)s; (void)f; (void)e; return DD_OK; }

static void init_softdd_vtables(void) {
    g_pal_vt.QueryInterface = pal_QI;
    g_pal_vt.AddRef         = pal_AddRef;
    g_pal_vt.Release        = pal_Release;
    g_pal_vt.GetCaps        = pal_GetCaps;
    g_pal_vt.GetEntries     = pal_GetEntries;
    g_pal_vt.Initialize     = pal_Init;
    g_pal_vt.SetEntries     = pal_SetEntries;

    g_surf_vt.QueryInterface         = surf_QI;
    g_surf_vt.AddRef                 = surf_AddRef;
    g_surf_vt.Release                = surf_Release;
    g_surf_vt.AddAttachedSurface     = surf_AddAttached;
    g_surf_vt.AddOverlayDirtyRect    = surf_AddOverlayDirty;
    g_surf_vt.Blt                    = surf_Blt;
    g_surf_vt.BltBatch               = surf_BltBatch;
    g_surf_vt.BltFast                = surf_BltFast;
    g_surf_vt.DeleteAttachedSurface  = surf_DelAttached;
    g_surf_vt.EnumAttachedSurfaces   = surf_EnumAttached;
    g_surf_vt.EnumOverlayZOrders     = surf_EnumOverlay;
    g_surf_vt.Flip                   = surf_Flip;
    g_surf_vt.GetAttachedSurface     = surf_GetAttached;
    g_surf_vt.GetBltStatus           = surf_GetBltStatus;
    g_surf_vt.GetCaps                = surf_GetCaps;
    g_surf_vt.GetClipper             = surf_GetClipper;
    g_surf_vt.GetColorKey            = surf_GetColorKey;
    g_surf_vt.GetDC                  = surf_GetDC;
    g_surf_vt.GetFlipStatus          = surf_GetFlipStatus;
    g_surf_vt.GetOverlayPosition     = surf_GetOverlayPos;
    g_surf_vt.GetPalette             = surf_GetPalette;
    g_surf_vt.GetPixelFormat         = surf_GetPixelFormat;
    g_surf_vt.GetSurfaceDesc         = surf_GetSurfaceDesc;
    g_surf_vt.Initialize             = surf_Init;
    g_surf_vt.IsLost                 = surf_IsLost;
    g_surf_vt.Lock                   = surf_Lock;
    g_surf_vt.ReleaseDC              = surf_ReleaseDC;
    g_surf_vt.Restore                = surf_Restore;
    g_surf_vt.SetClipper             = surf_SetClipper;
    g_surf_vt.SetColorKey            = surf_SetColorKey;
    g_surf_vt.SetOverlayPosition     = surf_SetOverlayPos;
    g_surf_vt.SetPalette             = surf_SetPalette;
    g_surf_vt.Unlock                 = surf_Unlock;
    g_surf_vt.UpdateOverlay          = surf_UpdateOverlay;
    g_surf_vt.UpdateOverlayDisplay   = surf_UpdateOverlayDisp;
    g_surf_vt.UpdateOverlayZOrder    = surf_UpdateOverlayZ;

    g_dd_vt.QueryInterface         = dd_QI;
    g_dd_vt.AddRef                 = dd_AddRef;
    g_dd_vt.Release                = dd_Release;
    g_dd_vt.Compact                = dd_Compact;
    g_dd_vt.CreateClipper          = dd_CreateClipper;
    g_dd_vt.CreatePalette          = dd_CreatePalette;
    g_dd_vt.CreateSurface          = dd_CreateSurface;
    g_dd_vt.DuplicateSurface       = dd_DupSurface;
    g_dd_vt.EnumDisplayModes       = dd_EnumModes;
    g_dd_vt.EnumSurfaces           = dd_EnumSurfaces;
    g_dd_vt.FlipToGDISurface       = dd_FlipToGDI;
    g_dd_vt.GetCaps                = dd_GetCaps;
    g_dd_vt.GetDisplayMode         = dd_GetDisplayMode;
    g_dd_vt.GetFourCCCodes         = dd_GetFourCC;
    g_dd_vt.GetGDISurface          = dd_GetGDISurf;
    g_dd_vt.GetMonitorFrequency    = dd_GetMonFreq;
    g_dd_vt.GetScanLine            = dd_GetScanLine;
    g_dd_vt.GetVerticalBlankStatus = dd_GetVBlank;
    g_dd_vt.Initialize             = dd_Init;
    g_dd_vt.RestoreDisplayMode     = dd_RestoreMode;
    g_dd_vt.SetCooperativeLevel    = dd_SetCoopLevel;
    g_dd_vt.SetDisplayMode         = dd_SetDisplayMode;
    g_dd_vt.WaitForVerticalBlank   = dd_WaitVBlank;
}

static LRESULT CALLBACK host_wndproc(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == WM_ACTIVATEAPP) w = TRUE;
    else if (m == WM_ACTIVATE) w = MAKEWPARAM(WA_ACTIVE, HIWORD(w));
    else if (m == WM_KILLFOCUS) return 0;
    else if (m == WM_ERASEBKGND) return 1;
    else if (m == WM_PAINT) {
        PAINTSTRUCT ps;
        BeginPaint(h, &ps);
        EndPaint(h, &ps);
        if (g_softdd && g_softdd->primary) softdd_present(g_softdd->primary);
        return 0;
    }
    return g_orig_wndproc ? CallWindowProcA(g_orig_wndproc, h, m, w, l) : DefWindowProcA(h, m, w, l);
}

/* ---- In-memory PE32 .reloc application (no runtime dependency on work/rebased/) ---- */
static int relocate_mapped_pe(uint32_t base, uint32_t span, const char* label) {
    uint8_t* img = (uint8_t*)(uintptr_t)base;
    IMAGE_DOS_HEADER* dos = (IMAGE_DOS_HEADER*)img;
    IMAGE_NT_HEADERS32* nt = (IMAGE_NT_HEADERS32*)(img + dos->e_lfanew);
    uint32_t orig_base = nt->OptionalHeader.ImageBase;
    if (orig_base == base) return 1;

    IMAGE_DATA_DIRECTORY rel = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_BASERELOC];
    if (!rel.VirtualAddress || !rel.Size || rel.VirtualAddress + rel.Size > span) {
        fprintf(stderr, "[mib-win32] ERROR: %s has no usable .reloc to rebase 0x%08X -> 0x%08X\n",
                label, orig_base, base);
        return 0;
    }

    int32_t delta = (int32_t)(base - orig_base);
    uint32_t off = 0;
    uint32_t fixed = 0;
    while (off + sizeof(IMAGE_BASE_RELOCATION) <= rel.Size) {
        IMAGE_BASE_RELOCATION* blk = (IMAGE_BASE_RELOCATION*)(img + rel.VirtualAddress + off);
        if (blk->SizeOfBlock < sizeof(IMAGE_BASE_RELOCATION)) break;
        if (off + blk->SizeOfBlock > rel.Size) break;
        uint32_t n = (blk->SizeOfBlock - (uint32_t)sizeof(IMAGE_BASE_RELOCATION)) / 2u;
        uint16_t* entries = (uint16_t*)(blk + 1);
        for (uint32_t i = 0; i < n; i++) {
            uint16_t type = entries[i] >> 12;
            uint16_t rva_off = entries[i] & 0x0FFFu;
            if (type == IMAGE_REL_BASED_HIGHLOW) {
                uint32_t rva = blk->VirtualAddress + rva_off;
                if (rva + 4u <= span) {
                    *(uint32_t*)(img + rva) += (uint32_t)delta;
                    fixed++;
                }
            }
        }
        off += blk->SizeOfBlock;
    }
    nt->OptionalHeader.ImageBase = base;
    fprintf(stderr, "[mib-win32] Relocated %s in-memory: 0x%08X -> 0x%08X (%u fixups)\n",
            label, orig_base, base, fixed);
    return 1;
}

static uint32_t pe_entry_va(uint32_t base) {
    uint8_t* img = (uint8_t*)(uintptr_t)base;
    IMAGE_NT_HEADERS32* nt = (IMAGE_NT_HEADERS32*)(img + ((IMAGE_DOS_HEADER*)img)->e_lfanew);
    return base + nt->OptionalHeader.AddressOfEntryPoint;
}

static int attach_lifted_dll(uint32_t base, const char* name) {
    uint32_t ep = pe_entry_va(base);
    uint32_t args[3] = { base, DLL_PROCESS_ATTACH, 0u };
    native32_call_guest(ep, 3, args);
    fprintf(stderr, "[mib-win32] DllMain(%s @ 0x%08X) -> %u\n", name, ep, g_eax);
    return g_eax != 0;
}

/* ---- Private REGEDIT4 file for native32_registry() (leaves game dir read-only) ---- */
static void reg_write_escaped(FILE* f, const char* s, int trailing_slash) {
    fputc('"', f);
    for (const char* p = s; *p; p++) {
        char c = (*p == '/') ? '\\' : *p;
        if (c == '\\' || c == '"') fputc('\\', f);
        fputc(c, f);
    }
    if (trailing_slash && s[0]) {
        char last = s[strlen(s) - 1];
        if (last != '\\' && last != '/') {
            fputc('\\', f);
            fputc('\\', f);
        }
    }
    fputc('"', f);
}

static int setup_private_registry(const char* custom_reg) {
    if (custom_reg && *custom_reg) {
        return native32_registry(custom_reg);
    }
    char tdir[MAX_PATH];
    if (!GetTempPathA(sizeof tdir, tdir)) strcpy(tdir, ".");
    _snprintf(g_reg_temp, sizeof g_reg_temp - 1, "%smib-recomp-%lu.reg", tdir, GetCurrentProcessId());
    g_reg_temp[sizeof g_reg_temp - 1] = 0;

    /* SETUP=4 routes all 5 folders including MOVIES\ to PATH; SETUP=3 routes MOVIES\ to CDROM. */
    DWORD setup_mode = (_stricmp(g_game_dir, g_cd_dir) == 0) ? 4u : 3u;

    FILE* f = fopen(g_reg_temp, "w");
    if (!f) {
        fprintf(stderr, "[mib-win32] WARNING: cannot create temp registry file %s\n", g_reg_temp);
        g_reg_temp[0] = 0;
        return 0;
    }
    fprintf(f, "REGEDIT4\n\n");

    fprintf(f, "[HKEY_LOCAL_MACHINE\\Software\\Gigawatt Studios\\Men in Black]\n");
    fprintf(f, "\"PUBLISHER\"="); reg_write_escaped(f, g_publisher, 0); fputc('\n', f);
    fprintf(f, "\n");

    fprintf(f, "[HKEY_LOCAL_MACHINE\\Software\\Gigawatt Studios\\Men in Black Demo]\n");
    fprintf(f, "\"PUBLISHER\"="); reg_write_escaped(f, g_publisher, 0); fputc('\n', f);
    fprintf(f, "\n");

    fprintf(f, "[HKEY_LOCAL_MACHINE\\Software\\%s\\Men in Black\\1.0]\n", g_publisher);
    fprintf(f, "\"PATH\"=");  reg_write_escaped(f, g_game_dir, 1); fputc('\n', f);
    fprintf(f, "\"CDROM\"="); reg_write_escaped(f, g_cd_dir,   1); fputc('\n', f);
    fprintf(f, "\"SETUP\"=dword:%08lx\n\n", (unsigned long)setup_mode);

    fprintf(f, "[HKEY_LOCAL_MACHINE\\Software\\%s\\Men in Black Demo\\1.0]\n", g_publisher);
    fprintf(f, "\"PATH\"=");  reg_write_escaped(f, g_game_dir, 1); fputc('\n', f);
    fprintf(f, "\"CDROM\"="); reg_write_escaped(f, g_cd_dir,   1); fputc('\n', f);
    fprintf(f, "\"SETUP\"=dword:%08lx\n", (unsigned long)setup_mode);

    fclose(f);
    return native32_registry(g_reg_temp);
}

static void cleanup_temp_registry(void) {
    if (g_reg_temp[0]) {
        DeleteFileA(g_reg_temp);
        g_reg_temp[0] = 0;
    }
}

/* ---- Multi-language RT_STRING reader from mapped MiB.exe .rsrc ---- */
static const IMAGE_RESOURCE_DIRECTORY_ENTRY* rsrc_find_id(const uint8_t* rsrc, uint32_t dir_off, uint16_t id) {
    const IMAGE_RESOURCE_DIRECTORY* dir = (const IMAGE_RESOURCE_DIRECTORY*)(rsrc + dir_off);
    const IMAGE_RESOURCE_DIRECTORY_ENTRY* ent = (const IMAGE_RESOURCE_DIRECTORY_ENTRY*)(dir + 1);
    uint32_t total = (uint32_t)dir->NumberOfNamedEntries + (uint32_t)dir->NumberOfIdEntries;
    for (uint32_t i = dir->NumberOfNamedEntries; i < total; i++) {
        if (!ent[i].NameIsString && ent[i].Id == id) return &ent[i];
    }
    return NULL;
}

static int load_guest_string(uint32_t base, uint32_t span, UINT uid, char* dst, int max_cch) {
    if (!base || !span || !dst || max_cch <= 0) return 0;
    const uint8_t* img = (const uint8_t*)(uintptr_t)base;
    const IMAGE_NT_HEADERS32* nt = (const IMAGE_NT_HEADERS32*)(img + ((const IMAGE_DOS_HEADER*)img)->e_lfanew);
    IMAGE_DATA_DIRECTORY rd = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_RESOURCE];
    if (!rd.VirtualAddress || !rd.Size || rd.VirtualAddress + rd.Size > span) return 0;
    const uint8_t* rsrc = img + rd.VirtualAddress;

    /* Type 6 = RT_STRING */
    const IMAGE_RESOURCE_DIRECTORY_ENTRY* e_type = rsrc_find_id(rsrc, 0, 6);
    if (!e_type || !e_type->DataIsDirectory) return 0;

    /* Block ID = (uID >> 4) + 1 */
    uint16_t block_id = (uint16_t)((uid >> 4) + 1u);
    const IMAGE_RESOURCE_DIRECTORY_ENTRY* e_blk = rsrc_find_id(rsrc, e_type->OffsetToDirectory, block_id);
    if (!e_blk || !e_blk->DataIsDirectory) return 0;

    /* Language selection: explicit --lang -> user default -> English 0x0409 -> first entry */
    uint32_t ldir_off = e_blk->OffsetToDirectory;
    uint16_t want = g_lang_lcid ? g_lang_lcid : (uint16_t)GetUserDefaultLangID();
    const IMAGE_RESOURCE_DIRECTORY_ENTRY* e_lang = rsrc_find_id(rsrc, ldir_off, want);
    if (!e_lang && want != 0x0409u) e_lang = rsrc_find_id(rsrc, ldir_off, 0x0409u);
    if (!e_lang) {
        const IMAGE_RESOURCE_DIRECTORY* ldir = (const IMAGE_RESOURCE_DIRECTORY*)(rsrc + ldir_off);
        uint32_t total = (uint32_t)ldir->NumberOfNamedEntries + (uint32_t)ldir->NumberOfIdEntries;
        if (total == 0) return 0;
        e_lang = (const IMAGE_RESOURCE_DIRECTORY_ENTRY*)(ldir + 1);
    }
    if (e_lang->DataIsDirectory) return 0;

    const IMAGE_RESOURCE_DATA_ENTRY* de = (const IMAGE_RESOURCE_DATA_ENTRY*)(rsrc + e_lang->OffsetToData);
    if (!de->OffsetToData || de->OffsetToData + de->Size > span) return 0;

    const uint8_t* p = img + de->OffsetToData;
    const uint8_t* end = p + de->Size;
    uint32_t want_idx = uid & 15u;
    for (uint32_t idx = 0; idx <= want_idx; idx++) {
        if (p + 2 > end) return 0;
        uint16_t slen = *(const uint16_t*)p;
        p += 2;
        if (p + (size_t)slen * 2u > end) return 0;
        if (idx == want_idx) {
            if (slen == 0) {
                dst[0] = 0;
                return 0;
            }
            int written = WideCharToMultiByte(1252u, 0, (const WCHAR*)p, (int)slen,
                                              dst, max_cch - 1, NULL, NULL);
            if (written < 0) written = 0;
            if (written >= max_cch) written = max_cch - 1;
            dst[written] = 0;
            return written;
        }
        p += (size_t)slen * 2u;
    }
    return 0;
}

static uint16_t parse_lang_arg(const char* s) {
    if (!s || !_stricmp(s, "auto")) return 0;
    if (!_stricmp(s, "en") || !_stricmp(s, "english")) return 0x0409u;
    if (!_stricmp(s, "it") || !_stricmp(s, "italian")) return 0x0410u;
    if (!_stricmp(s, "de") || !_stricmp(s, "german"))  return 0x0407u;
    if (!_stricmp(s, "fr") || !_stricmp(s, "french"))  return 0x040Cu;
    if (!_stricmp(s, "ru") || !_stricmp(s, "russian")) return 0x0419u;
    return (uint16_t)strtoul(s, NULL, 0);
}

/* ---- Resource handle fallback for mapped MiB.exe (LoadIconA / LoadCursorA) ---- */
static HMODULE game_resource_module(void) {
    static HMODULE h = NULL;
    if (!h && g_exe_path[0]) {
        h = LoadLibraryExA(g_exe_path, NULL, LOAD_LIBRARY_AS_DATAFILE | LOAD_LIBRARY_AS_IMAGE_RESOURCE);
    }
    return h;
}

/* ---- Hand-written Win32 shims (stdcall unless noted) ---- */
static void shim_DirectDrawCreate(void) {
    if (!g_use_softdd) {
        recomp_func_t built_in = native32_shim("DirectDrawCreate");
        if (built_in) { built_in(); return; }
    }
    LPDIRECTDRAW* out = (LPDIRECTDRAW*)(uintptr_t)ARG(1);
    if (!out) {
        g_eax = (uint32_t)E_POINTER;
        g_esp += 4u + 3u * 4u;
        return;
    }
    MibDD* dd = (MibDD*)calloc(1, sizeof *dd);
    if (!dd) {
        g_eax = (uint32_t)E_OUTOFMEMORY;
        g_esp += 4u + 3u * 4u;
        return;
    }
    dd->lpVtbl   = &g_dd_vt;
    dd->refs     = 1;
    dd->mode_w   = 640;
    dd->mode_h   = 480;
    dd->mode_bpp = 8;
    g_softdd = dd;
    *out = (LPDIRECTDRAW)dd;
    g_eax = (uint32_t)DD_OK;
    g_esp += 4u + 3u * 4u;
}

static void shim_CreateWindowExA(void) {
    uint32_t a[12];
    for (int i = 0; i < 12; i++) a[i] = ARG(i);
    if (g_use_softdd && a[8] == 0u && !g_game_hwnd) {
        a[0] &= ~(DWORD)WS_EX_TOPMOST;
        a[3] = WS_OVERLAPPEDWINDOW & ~(DWORD)(WS_THICKFRAME | WS_MAXIMIZEBOX);
        if (!g_headless) a[3] |= WS_VISIBLE;
        RECT r = { 0, 0, 640, 480 };
        AdjustWindowRectEx(&r, a[3], FALSE, a[0]);
        a[4] = (uint32_t)CW_USEDEFAULT;
        a[5] = (uint32_t)CW_USEDEFAULT;
        a[6] = (uint32_t)(r.right - r.left);
        a[7] = (uint32_t)(r.bottom - r.top);
    }
    HWND h;
    UNLOCKED(h = CreateWindowExA(a[0], (LPCSTR)(uintptr_t)a[1], (LPCSTR)(uintptr_t)a[2], a[3],
                                 (int)a[4], (int)a[5], (int)a[6], (int)a[7],
                                 (HWND)(uintptr_t)a[8], (HMENU)(uintptr_t)a[9],
                                 (HINSTANCE)(uintptr_t)a[10], (LPVOID)(uintptr_t)a[11]));
    if (h && a[8] == 0u && !g_game_hwnd) {
        g_game_hwnd = h;
        if (g_use_softdd) {
            g_orig_wndproc = (WNDPROC)SetWindowLongPtrA(h, GWLP_WNDPROC, (LONG_PTR)host_wndproc);
            PostMessageA(h, WM_ACTIVATEAPP, TRUE, 0);
            PostMessageA(h, WM_ACTIVATE, WA_ACTIVE, 0);
        }
    }
    g_eax = (uint32_t)(uintptr_t)h;
    g_esp += 4u + 12u * 4u;
}

static void shim_GetModuleHandleA(void) {
    const char* name = (const char*)(uintptr_t)ARG(0);
    if (!name) {
        g_eax = BASE_MIB;
    } else {
        const char* bn = path_basename(name);
        if (!_stricmp(bn, "MiB.exe") || !_stricmp(bn, "MIBDEMO.EXE") ||
            !_stricmp(bn, path_basename(g_report_exe))) {
            g_eax = BASE_MIB;
        } else if (g_rwl_lifted && (!_stricmp(bn, "RWL21.DLL") || !_stricmp(bn, "RWL21"))) {
            g_eax = BASE_RWL21;
        } else if (g_rwdl_lifted && (!_stricmp(bn, "RWDL8D21.DLL") || !_stricmp(bn, "RWDL8D21"))) {
            g_eax = BASE_RWDL8D;
        } else {
            g_eax = (uint32_t)(uintptr_t)GetModuleHandleA(name);
        }
    }
    g_esp += 4u + 1u * 4u;
}

static void shim_GetModuleFileNameA(void) {
    uint32_t h = ARG(0);
    char* out = (char*)(uintptr_t)ARG(1);
    uint32_t size = ARG(2);
    const char* src = NULL;
    if (h == 0u || h == BASE_MIB) src = g_report_exe;
    else if (g_rwl_lifted && h == BASE_RWL21) src = g_rwl_path;
    else if (g_rwdl_lifted && h == BASE_RWDL8D) src = g_rwdl_path;

    if (src) {
        uint32_t len = (uint32_t)strlen(src);
        if (size && out) {
            uint32_t k = (len < size) ? len : (size - 1u);
            memcpy(out, src, k);
            out[k] = 0;
            g_eax = (len < size) ? len : size;
        } else {
            g_eax = 0;
        }
    } else {
        g_eax = GetModuleFileNameA((HMODULE)(uintptr_t)h, out, size);
    }
    g_esp += 4u + 3u * 4u;
}

static void shim_LoadLibraryA(void) {
    const char* name = (const char*)(uintptr_t)ARG(0);
    if (name) {
        const char* bn = path_basename(name);
        if (g_rwdl_lifted && stristr_local(bn, "rwdl8d21")) {
            if (!g_rwdl_attached) {
                g_rwdl_attached = attach_lifted_dll(BASE_RWDL8D, "RWDL8D21.DLL");
            }
            fprintf(stderr, "[mib-win32] LoadLibraryA(\"%s\") -> lifted RWDL8D21.DLL (0x%08X)\n",
                    name, BASE_RWDL8D);
            g_eax = g_rwdl_attached ? BASE_RWDL8D : 0u;
            g_esp += 4u + 1u * 4u;
            return;
        }
        if (g_rwdl_lifted && _strnicmp(bn, "rwdl", 4) == 0) {
            SetLastError(ERROR_MOD_NOT_FOUND);
            g_eax = 0u;
            g_esp += 4u + 1u * 4u;
            return;
        }
        if (g_rwl_lifted && stristr_local(bn, "rwl21")) {
            g_eax = BASE_RWL21;
            g_esp += 4u + 1u * 4u;
            return;
        }
    }
    HMODULE h;
    UNLOCKED(h = LoadLibraryA(name));
    g_eax = (uint32_t)(uintptr_t)h;
    g_esp += 4u + 1u * 4u;
}

static void shim_FreeLibrary(void) {
    uint32_t h = ARG(0);
    if (h == BASE_MIB || (g_rwl_lifted && h == BASE_RWL21) || (g_rwdl_lifted && h == BASE_RWDL8D)) {
        g_eax = TRUE;
    } else {
        BOOL ok;
        UNLOCKED(ok = FreeLibrary((HMODULE)(uintptr_t)h));
        g_eax = (uint32_t)ok;
    }
    g_esp += 4u + 1u * 4u;
}

static void shim_GetProcAddress(void) {
    uint32_t h = ARG(0);
    const char* name = (const char*)(uintptr_t)ARG(1);
    if ((g_rwl_lifted && h == BASE_RWL21) || (g_rwdl_lifted && h == BASE_RWDL8D)) {
        g_eax = native32_export(h, name);
        if (!g_eax) SetLastError(ERROR_PROC_NOT_FOUND);
    } else {
        uint32_t sv = native32_shim_va(name);
        g_eax = sv ? sv : (uint32_t)(uintptr_t)GetProcAddress((HMODULE)(uintptr_t)h, name);
    }
    g_esp += 4u + 2u * 4u;
}

static void shim_LoadStringA(void) {
    uint32_t h = ARG(0);
    UINT uid = ARG(1);
    char* buf = (char*)(uintptr_t)ARG(2);
    int cap = (int)ARG(3);
    if (h == 0u || h == BASE_MIB) {
        g_eax = (uint32_t)load_guest_string(BASE_MIB, g_mib_span, uid, buf, cap);
    } else {
        g_eax = (uint32_t)LoadStringA((HINSTANCE)(uintptr_t)h, uid, buf, cap);
    }
    g_esp += 4u + 4u * 4u;
}

static void shim_LoadIconA(void) {
    uint32_t h = ARG(0);
    const char* name = (const char*)(uintptr_t)ARG(1);
    HICON icon = NULL;
    if (h == BASE_MIB) {
        if (game_resource_module()) icon = LoadIconA(game_resource_module(), name);
        if (!icon) icon = LoadIconA(NULL, IDI_APPLICATION);
    } else {
        icon = LoadIconA((HINSTANCE)(uintptr_t)h, name);
    }
    g_eax = (uint32_t)(uintptr_t)icon;
    g_esp += 4u + 2u * 4u;
}

static void shim_LoadCursorA(void) {
    uint32_t h = ARG(0);
    const char* name = (const char*)(uintptr_t)ARG(1);
    HCURSOR cur = NULL;
    if (h == BASE_MIB) {
        if (game_resource_module()) cur = LoadCursorA(game_resource_module(), name);
        if (!cur) cur = LoadCursorA(NULL, IDC_ARROW);
    } else {
        cur = LoadCursorA((HINSTANCE)(uintptr_t)h, name);
    }
    g_eax = (uint32_t)(uintptr_t)cur;
    g_esp += 4u + 2u * 4u;
}

static void shim_CreateFileA(void) {
    const char* name = (const char*)(uintptr_t)ARG(0);
    DWORD acc = ARG(1), share = ARG(2);
    LPSECURITY_ATTRIBUTES sa = (LPSECURITY_ATTRIBUTES)(uintptr_t)ARG(3);
    DWORD disp = ARG(4), flags = ARG(5);
    HANDLE tmpl = (HANDLE)(uintptr_t)ARG(6);
    HANDLE h = CreateFileA(name, acc, share, sa, disp, flags, tmpl);
    if (h == INVALID_HANDLE_VALUE && name && (disp == OPEN_EXISTING || disp == OPEN_ALWAYS)) {
        char ci[MAX_PATH];
        if (resolve_ci_path(name, ci, sizeof ci)) {
            h = CreateFileA(ci, acc, share, sa, disp, flags, tmpl);
        }
    }
    g_eax = (uint32_t)(uintptr_t)h;
    g_esp += 4u + 7u * 4u;
}

static void shim_LoadImageA(void) {
    uint32_t h = ARG(0);
    const char* name = (const char*)(uintptr_t)ARG(1);
    UINT type = ARG(2);
    int cx = (int)ARG(3), cy = (int)ARG(4);
    UINT flags = ARG(5);
    HINSTANCE inst = (h == BASE_MIB && !(flags & LR_LOADFROMFILE))
        ? game_resource_module()
        : (HINSTANCE)(uintptr_t)h;
    HANDLE res;
    UNLOCKED(res = LoadImageA(inst, name, type, cx, cy, flags));
    if (!res && (flags & LR_LOADFROMFILE) && name) {
        char ci[MAX_PATH];
        if (resolve_ci_path(name, ci, sizeof ci)) {
            UNLOCKED(res = LoadImageA(inst, ci, type, cx, cy, flags));
        }
    }
    g_eax = (uint32_t)(uintptr_t)res;
    g_esp += 4u + 6u * 4u;
}

/* CD-ROM presence bypass (when Movies/ is absent) and lifted RWDL8D21.DLL discovery
 * (works even when RWDL8D21.DLL lives in Program DLLs\ or on case-sensitive shares). */
static void shim_FindFirstFileA(void) {
    const char* pat = (const char*)(uintptr_t)ARG(0);
    WIN32_FIND_DATAA* fd = (WIN32_FIND_DATAA*)(uintptr_t)ARG(1);
    if (!g_has_movies && pat && stristr_local(pat, "gigawatt.avi")) {
        if (fd) {
            memset(fd, 0, sizeof *fd);
            fd->dwFileAttributes = FILE_ATTRIBUTE_NORMAL;
            lstrcpynA(fd->cFileName, "Gigawatt.avi", MAX_PATH);
        }
        g_eax = DUMMY_FIND_HND;
    } else if (g_rwdl_lifted && pat && stristr_local(pat, "rwdl*.dll")) {
        if (fd) {
            memset(fd, 0, sizeof *fd);
            fd->dwFileAttributes = FILE_ATTRIBUTE_NORMAL;
            lstrcpynA(fd->cFileName, "RWDL8D21.DLL", MAX_PATH);
        }
        g_eax = DUMMY_RWDL_HND;
    } else {
        g_eax = (uint32_t)(uintptr_t)FindFirstFileA(pat, fd);
    }
    g_esp += 4u + 2u * 4u;
}

static void shim_FindNextFileA(void) {
    uint32_t h = ARG(0);
    WIN32_FIND_DATAA* fd = (WIN32_FIND_DATAA*)(uintptr_t)ARG(1);
    if (h == DUMMY_FIND_HND || h == DUMMY_RWDL_HND) {
        SetLastError(ERROR_NO_MORE_FILES);
        g_eax = FALSE;
    } else {
        g_eax = (uint32_t)FindNextFileA((HANDLE)(uintptr_t)h, fd);
    }
    g_esp += 4u + 2u * 4u;
}

static void shim_FindClose(void) {
    uint32_t h = ARG(0);
    g_eax = (h == DUMMY_FIND_HND || h == DUMMY_RWDL_HND) ? TRUE : (uint32_t)FindClose((HANDLE)(uintptr_t)h);
    g_esp += 4u + 1u * 4u;
}

/* MCIWndCreateA is variadic cdecl: caller pops its 4 arguments (only pop retaddr here). */
static void shim_MCIWndCreateA(void) {
    HWND parent = (HWND)(uintptr_t)ARG(0);
    DWORD style = ARG(2);
    const char* file = (const char*)(uintptr_t)ARG(3);
    if (g_skip_movies || g_headless || !g_has_movies || !file || !*file || !file_exists(file)) {
        fprintf(stderr, "[mib-win32] MCIWndCreateA(\"%s\") -> skipped\n", file ? file : "(null)");
        g_eax = DUMMY_MCI_HWND;
        g_esp += 4u;
        return;
    }
    typedef HWND (__cdecl *mciwnd_t)(HWND, HINSTANCE, DWORD, LPCSTR);
    static mciwnd_t real_mci = NULL;
    if (!real_mci) {
        HMODULE m = LoadLibraryA("msvfw32.dll");
        if (m) real_mci = (mciwnd_t)(void*)GetProcAddress(m, "MCIWndCreateA");
    }
    HWND h = NULL;
    if (real_mci) {
        fprintf(stderr, "[mib-win32] MCIWndCreateA(\"%s\") -> native VfW\n", file);
        UNLOCKED(h = real_mci(parent, GetModuleHandleA(NULL), style, file));
    }
    g_eax = h ? (uint32_t)(uintptr_t)h : DUMMY_MCI_HWND;
    g_esp += 4u;
}

static void shim_SendMessageA(void) {
    uint32_t hwnd = ARG(0), msg = ARG(1), wp = ARG(2), lp = ARG(3);
    if (hwnd == DUMMY_MCI_HWND) {
        g_eax = (msg == 0x046Au /* MCIWNDM_GETMODE */) ? 0x020Du /* MCI_MODE_STOP */ : 0u;
    } else {
        LRESULT r;
        UNLOCKED(r = SendMessageA((HWND)(uintptr_t)hwnd, msg, (WPARAM)wp, (LPARAM)lp));
        g_eax = (uint32_t)r;
    }
    g_esp += 4u + 4u * 4u;
}

static void shim_GetCursorPos(void) {
    POINT* pt = (POINT*)(uintptr_t)ARG(0);
    if (!g_headless && !g_use_softdd) {
        /* Native DirectDraw uses actual screen coordinates. */
        g_eax = (uint32_t)GetCursorPos(pt);
        g_esp += 4u + 1u * 4u;
        return;
    }
    if (pt) {
        if (g_headless) {
            pt->x = g_cursor_x;
            pt->y = g_cursor_y;
        } else if (GetCursorPos(pt) && g_game_hwnd && IsWindow(g_game_hwnd)) {
            ScreenToClient(g_game_hwnd, pt);
            if (pt->x < 0) pt->x = 0; else if (pt->x > 639) pt->x = 639;
            if (pt->y < 0) pt->y = 0; else if (pt->y > 479) pt->y = 479;
            g_cursor_x = pt->x;
            g_cursor_y = pt->y;
        } else {
            pt->x = g_cursor_x;
            pt->y = g_cursor_y;
        }
    }
    g_eax = TRUE;
    g_esp += 4u + 1u * 4u;
}

static void shim_SetCursorPos(void) {
    LONG x = (LONG)ARG(0), y = (LONG)ARG(1);
    if (!g_headless && !g_use_softdd) {
        g_eax = (uint32_t)SetCursorPos(x, y);
        g_esp += 4u + 2u * 4u;
        return;
    }
    if (x < 0) x = 0; else if (x > 639) x = 639;
    if (y < 0) y = 0; else if (y > 479) y = 479;
    g_cursor_x = x;
    g_cursor_y = y;
    if (!g_headless && g_use_softdd && g_game_hwnd && IsWindow(g_game_hwnd)) {
        POINT pt = { x, y };
        ClientToScreen(g_game_hwnd, &pt);
        SetCursorPos(pt.x, pt.y);
    }
    g_eax = TRUE;
    g_esp += 4u + 2u * 4u;
}

static void shim_MessageBoxA(void) {
    HWND w = (HWND)(uintptr_t)ARG(0);
    const char* text = ARG(1) ? (const char*)(uintptr_t)ARG(1) : "";
    const char* cap  = ARG(2) ? (const char*)(uintptr_t)ARG(2) : "";
    UINT type = ARG(3);
    fprintf(stderr, "[mib-win32] MessageBoxA(type=0x%X) [%s]: %s\n", type, cap, text);
    if (g_headless || g_max_sec) {
        UINT b = type & MB_TYPEMASK;
        g_eax = (b == MB_YESNO || b == MB_YESNOCANCEL) ? IDYES
              : (b == MB_RETRYCANCEL || b == MB_OKCANCEL) ? IDCANCEL
              : (b == MB_ABORTRETRYIGNORE) ? IDABORT : IDOK;
    } else {
        int r;
        UNLOCKED(r = MessageBoxA(w, text, cap, type));
        g_eax = (uint32_t)r;
    }
    g_esp += 4u + 4u * 4u;
}

static void print_summary(const char* reason) {
    double elapsed = (double)(GetTickCount() - g_start_tick) / 1000.0;
    fprintf(stderr,
            "\n[mib-win32] %s after %.2fs: flips=%ld, presents=%ld, captures=%ld, "
            "sub_%08X, last=%s, icalls=%u\n",
            reason, elapsed, g_flips, g_presents, g_captures,
            g_cur_func, g_cur_import ? g_cur_import : "(none)", g_icall_count);
    fflush(stderr);
}

static void shim_ExitProcess(void) {
    UINT code = ARG(0);
    char buf[64];
    _snprintf(buf, sizeof buf - 1, "ExitProcess(%u)", code);
    buf[sizeof buf - 1] = 0;
    print_summary(buf);
    recomp_trace_flush();
    cleanup_temp_registry();
    ExitProcess(code);
}

static native32_shim_t g_shims[] = {
    { "DirectDrawCreate",   shim_DirectDrawCreate,   0 },
    { "CreateWindowExA",    shim_CreateWindowExA,    0 },
    { "GetModuleHandleA",   shim_GetModuleHandleA,   0 },
    { "GetModuleFileNameA", shim_GetModuleFileNameA, 0 },
    { "LoadLibraryA",       shim_LoadLibraryA,       0 },
    { "FreeLibrary",        shim_FreeLibrary,        0 },
    { "GetProcAddress",     shim_GetProcAddress,     0 },
    { "LoadStringA",        shim_LoadStringA,        0 },
    { "LoadIconA",          shim_LoadIconA,          0 },
    { "LoadCursorA",        shim_LoadCursorA,        0 },
    { "CreateFileA",        shim_CreateFileA,        0 },
    { "LoadImageA",         shim_LoadImageA,         0 },
    { "FindFirstFileA",     shim_FindFirstFileA,     0 },
    { "FindNextFileA",      shim_FindNextFileA,      0 },
    { "FindClose",          shim_FindClose,          0 },
    { "MCIWndCreateA",      shim_MCIWndCreateA,      0 },
    { "SendMessageA",       shim_SendMessageA,       0 },
    { "GetCursorPos",       shim_GetCursorPos,       0 },
    { "SetCursorPos",       shim_SetCursorPos,       0 },
    { "MessageBoxA",        shim_MessageBoxA,        0 },
    { "ExitProcess",        shim_ExitProcess,        0 },
};

/* ---- Required recomp32 runtime callbacks ---- */
recomp_func_t recomp_lookup_manual(uint32_t va) {
    (void)va;
    return NULL;
}

void recomp_not_lifted(uint32_t va) {
    fprintf(stderr, "\n[mib-win32] FATAL: unlifted guest target 0x%08X (called from 0x%08X)\n",
            va, g_cur_func);
    recomp_dump_trace("not-lifted");
    native32_dump_icalls(16);
    cleanup_temp_registry();
    fflush(stderr);
    TerminateProcess(GetCurrentProcess(), 2);
}

void recomp_syscall(int vector) {
    fprintf(stderr, "\n[mib-win32] FATAL: unexpected guest int 0x%X in sub_%08X\n",
            vector, g_cur_func);
    recomp_dump_trace("syscall");
    native32_dump_icalls(16);
    cleanup_temp_registry();
    fflush(stderr);
    TerminateProcess(GetCurrentProcess(), 2);
}

/* ---- Crash diagnostics (registered AFTER native32's VEH) ---- */
static LONG CALLBACK crash_handler(EXCEPTION_POINTERS* ep) {
    static volatile LONG once = 0;
    EXCEPTION_RECORD* r = ep->ExceptionRecord;
    if ((r->ExceptionCode & 0xF0000000u) != 0xC0000000u) return EXCEPTION_CONTINUE_SEARCH;
    if (InterlockedExchange(&once, 1)) TerminateProcess(GetCurrentProcess(), 3);

    fprintf(stderr, "\n[mib-win32] === FAULT 0x%08lX at 0x%p (thread %lu) ===\n",
            r->ExceptionCode, r->ExceptionAddress, GetCurrentThreadId());
    if (r->ExceptionCode == EXCEPTION_ACCESS_VIOLATION && r->NumberParameters >= 2) {
        ULONG_PTR op = r->ExceptionInformation[0];
        uint32_t at = (uint32_t)r->ExceptionInformation[1];
        fprintf(stderr, "  %s of 0x%08X%s\n",
                op == 0 ? "read" : op == 1 ? "write" : "execute",
                at,
                native32_in_guest(at) ? " (inside guest image)" : at < 0x10000u ? " (null/low)" : "");
    }
    fprintf(stderr, "  sub_%08X, last native call: %s\n", g_cur_func, g_cur_import ? g_cur_import : "(none)");
    fprintf(stderr, "  EAX=%08X ECX=%08X EDX=%08X EBX=%08X ESP=%08X EBP=%08X ESI=%08X EDI=%08X\n",
            g_eax, g_ecx, g_edx, g_ebx, g_esp, g_ebp, g_esi, g_edi);
    native32_dump_icalls(16);
    recomp_trace_flush();
    cleanup_temp_registry();
    fflush(stderr);
    TerminateProcess(GetCurrentProcess(), 3);
    return EXCEPTION_CONTINUE_SEARCH;
}

static DWORD WINAPI watchdog_thread(LPVOID unused) {
    (void)unused;
    Sleep(g_max_sec * 1000u);
    print_summary("Watchdog timeout");
    recomp_trace_flush();
    cleanup_temp_registry();
    TerminateProcess(GetCurrentProcess(), 0);
    return 0;
}

static void usage(const char* prog) {
    fprintf(stderr,
        "Usage: %s [options]\n"
        "  --game-dir <dir>       Installed Men in Black directory (default: %%MIB_GAME_DIR%% or .\\game)\n"
        "  --cd-dir <dir>         Optional disc/Movies directory for CDROM (default: same as --game-dir)\n"
        "  --exe <path>           Override path to MiB.exe / MIBDEMO.EXE\n"
        "  --lang <auto|en|it|de|fr|ru>\n"
        "                         Select RT_STRING language table (default: auto)\n"
        "  --publisher <name>     Registry publisher key (default: Gremlin Interactive)\n"
        "  --reg <file.reg>       Use an explicit REGEDIT4 file instead of auto-generated temp registry\n"
        "  --demo                 Report MIBDEMO.EXE basename (activates built-in demo / no-CD mode)\n"
        "  --skip-movies          Skip AVI cutscenes immediately\n"
        "  --native-rw            Load native RWL21.DLL/RWDL*.DLL even when 3-module lift is linked\n"
        "  --native-ddraw         Use real Windows ddraw.dll instead of built-in 8-bit software DirectDraw\n"
        "  --no-compat-color      With --native-ddraw, skip __COMPAT_LAYER=256COLOR relaunch\n"
        "  --headless             Run on an offscreen Win32 desktop (native32_headless)\n"
        "  --capture-dir <dir>    Save distinct rendered 640x480 frames as PPMs (softdd mode)\n"
        "  --dry-run              Map PEs, bind IATs, verify dispatch/LoadStringA, then exit 0\n"
        "  --max-sec <N>          Exit cleanly after N seconds (watchdog for smoke tests)\n"
        "  --native-trace         Log every native Win32 API call\n"
        "  --callbacks            Log every Windows -> guest callback\n"
        "  -h, --help             Show this message\n",
        prog);
    recomp_trace_help();
}

static int host_main(int argc, char** argv) {
    const char* game_arg = getenv("MIB_GAME_DIR");
    const char* cd_arg   = getenv("MIB_CD_DIR");
    const char* exe_arg  = NULL;
    const char* reg_arg  = NULL;

    if (!game_arg || !*game_arg) game_arg = "game";
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    init_softdd_vtables();

    for (int i = 1; i < argc; i++) {
        int n = recomp_trace_arg(argc, argv, i);
        if (n) { i += n - 1; continue; }
        if (!strcmp(argv[i], "--game-dir") && i + 1 < argc) game_arg = argv[++i];
        else if (!strcmp(argv[i], "--cd-dir") && i + 1 < argc) cd_arg = argv[++i];
        else if (!strcmp(argv[i], "--exe") && i + 1 < argc) exe_arg = argv[++i];
        else if (!strcmp(argv[i], "--reg") && i + 1 < argc) reg_arg = argv[++i];
        else if (!strcmp(argv[i], "--capture-dir") && i + 1 < argc) {
            GetFullPathNameA(argv[++i], MAX_PATH, g_capture_dir, NULL);
        }
        else if (!strcmp(argv[i], "--lang") && i + 1 < argc) g_lang_lcid = parse_lang_arg(argv[++i]);
        else if (!strcmp(argv[i], "--publisher") && i + 1 < argc) {
            lstrcpynA(g_publisher, argv[++i], (int)sizeof g_publisher);
        }
        else if (!strcmp(argv[i], "--demo")) g_demo_mode = 1;
        else if (!strcmp(argv[i], "--skip-movies")) g_skip_movies = 1;
        else if (!strcmp(argv[i], "--native-rw")) g_force_native_rw = 1;
        else if (!strcmp(argv[i], "--native-ddraw")) g_use_softdd = 0;
        else if (!strcmp(argv[i], "--no-compat-color")) g_no_compat_color = 1;
        else if (!strcmp(argv[i], "--headless")) g_headless = 1;
        else if (!strcmp(argv[i], "--dry-run")) g_dry_run = 1;
        else if (!strcmp(argv[i], "--max-sec") && i + 1 < argc) g_max_sec = strtoul(argv[++i], NULL, 0);
        else if (!strcmp(argv[i], "--native-trace")) native32_trace_native = 1;
        else if (!strcmp(argv[i], "--callbacks")) native32_trace_callbacks = 1;
        else if (!strcmp(argv[i], "-h") || !strcmp(argv[i], "--help")) {
            usage(argv[0]);
            return 0;
        } else {
            fprintf(stderr, "Unknown option: %s\n", argv[i]);
            usage(argv[0]);
            return 2;
        }
    }

    if (!GetFullPathNameA(game_arg, MAX_PATH, g_game_dir, NULL) || !dir_exists(g_game_dir)) {
        fprintf(stderr, "[mib-win32] ERROR: --game-dir \"%s\" does not exist\n", game_arg);
        return 1;
    }
    if (cd_arg && *cd_arg) {
        if (!GetFullPathNameA(cd_arg, MAX_PATH, g_cd_dir, NULL) || !dir_exists(g_cd_dir)) {
            lstrcpynA(g_cd_dir, g_game_dir, MAX_PATH);
        }
    } else {
        lstrcpynA(g_cd_dir, g_game_dir, MAX_PATH);
    }
    /* Locate retail MiB.exe or MIBDEMO.EXE */
    if (exe_arg) {
        if (!GetFullPathNameA(exe_arg, MAX_PATH, g_exe_path, NULL) || !file_exists(g_exe_path)) {
            fprintf(stderr, "[mib-win32] ERROR: --exe \"%s\" not found\n", exe_arg);
            return 1;
        }
    } else if (!locate_binary(g_game_dir, "MiB.exe", g_exe_path, sizeof g_exe_path) &&
               !locate_binary(g_game_dir, "MIBDEMO.EXE", g_exe_path, sizeof g_exe_path)) {
        fprintf(stderr, "[mib-win32] ERROR: MiB.exe (or MIBDEMO.EXE) not found in \"%s\"\n", g_game_dir);
        return 1;
    }

    if (g_demo_mode) {
        _snprintf(g_report_exe, sizeof g_report_exe - 1, "%s\\MIBDEMO.EXE", g_game_dir);
        g_report_exe[sizeof g_report_exe - 1] = 0;
    } else {
        lstrcpynA(g_report_exe, g_exe_path, MAX_PATH);
    }

    /* Detect whether RWL21.DLL / RWDL8D21.DLL were lifted into recomp_dispatch_table */
    int has_rwl_lift  = !g_force_native_rw && dispatch_has_range(BASE_RWL21, BASE_RWDL8D);
    int has_rwdl_lift = !g_force_native_rw && dispatch_has_range(BASE_RWDL8D, 0x12000000u);
    if (!mib_verify_input(MIB_BUILD_ID, g_exe_path, MIB_EXE_SHA256)) return 1;
    if (has_rwl_lift && !locate_binary(g_game_dir, "RWL21.DLL", g_rwl_path, sizeof g_rwl_path)) {
        fprintf(stderr, "[mib-win32] ERROR: cannot find lifted RWL21.DLL in \"%s\"\n", g_game_dir);
        return 1;
    }
    if (has_rwdl_lift && !locate_binary(g_game_dir, "RWDL8D21.DLL", g_rwdl_path, sizeof g_rwdl_path)) {
        fprintf(stderr, "[mib-win32] ERROR: cannot find lifted RWDL8D21.DLL in \"%s\"\n", g_game_dir);
        return 1;
    }
    if (has_rwl_lift && !mib_verify_input(MIB_BUILD_ID, g_rwl_path, MIB_RWL21_SHA256)) return 1;
    if (has_rwdl_lift && !mib_verify_input(MIB_BUILD_ID, g_rwdl_path, MIB_RWDL8D21_SHA256)) return 1;
    g_rwl_lifted = has_rwl_lift;
    g_rwdl_lifted = has_rwdl_lift;

    /* Reject a stale lift before launching a compatibility child process. */
    if (g_headless) {
        if (!GetEnvironmentVariableA("PCRECOMP_MUTE", NULL, 0)) SetEnvironmentVariableA("PCRECOMP_MUTE", "1");
        int rc = native32_headless();
        if (rc != -1) return rc;
    }
    if (!g_dry_run && !g_use_softdd && !g_no_compat_color) {
        int rc = native32_require_color_depth(8);
        if (rc != -1) return rc;
    }
    if (g_capture_dir[0]) CreateDirectoryA(g_capture_dir, NULL);

    /* Check Movies/Gigawatt.avi presence */
    {
        char probe[MAX_PATH];
        _snprintf(probe, sizeof probe - 1, "%s\\Movies\\Gigawatt.avi", g_cd_dir);
        probe[sizeof probe - 1] = 0;
        if (file_exists(probe)) g_has_movies = 1;
        else {
            _snprintf(probe, sizeof probe - 1, "%s\\Movies\\Gigawatt.avi", g_game_dir);
            probe[sizeof probe - 1] = 0;
            if (file_exists(probe)) g_has_movies = 1;
        }
    }

    /* Hold all guest VA ranges before loader / heap allocations can claim them */
    if (g_rwl_lifted) {
        uint32_t sz = pe_size_of_image(g_rwl_path);
        if (sz) native32_hold_range(BASE_RWL21, (sz + 0xFFFu) & ~0xFFFu);
    }
    if (g_rwdl_lifted) {
        uint32_t sz = pe_size_of_image(g_rwdl_path);
        if (sz) native32_hold_range(BASE_RWDL8D, (sz + 0xFFFu) & ~0xFFFu);
    }
    native32_hold_image(g_exe_path, BASE_MIB);

    g_start_tick = GetTickCount();
    native32_init();
    native32_guest_seh = 1;
    native32_palette_device();
    setup_private_registry(reg_arg);
    {
        char cmdline[MAX_PATH + 16];
        _snprintf(cmdline, sizeof cmdline - 1, "\"%s\"", g_report_exe);
        cmdline[sizeof cmdline - 1] = 0;
        native32_set_command_line(cmdline);
    }
    AddVectoredExceptionHandler(0, crash_handler);

    /* Ensure native DLL search includes game_dir and Program DLLs when needed.
     * Also set RWDEVICE (Criterion RenderWare 2.1's built-in driver env var)
     * BEFORE RWL21.DLL's DllMain snapshots GetEnvironmentStringsA, avoiding
     * RWL21's fixed-buffer PATH enumeration failing on long Windows 10/11 PATHs. */
    SetDllDirectoryA(g_game_dir);
    if (g_rwdl_lifted && g_rwdl_path[0]) {
        SetEnvironmentVariableA("RWDEVICE", g_rwdl_path);
    } else if (!g_rwdl_lifted) {
        static const char* const dll_subs[] = { "Program DLLs", "Shared DLLs" };
        for (int i = 0; i < 2; i++) {
            char pdlls[MAX_PATH];
            _snprintf(pdlls, sizeof pdlls - 1, "%s\\%s", g_game_dir, dll_subs[i]);
            pdlls[sizeof pdlls - 1] = 0;
            if (dir_exists(pdlls)) {
                const char* old_path = getenv("PATH");
                size_t plen = strlen(pdlls) + (old_path ? strlen(old_path) : 0) + 16u;
                char* new_path = (char*)malloc(plen);
                if (new_path) {
                    _snprintf(new_path, plen - 1, "%s;%s", pdlls, old_path ? old_path : "");
                    new_path[plen - 1] = 0;
                    SetEnvironmentVariableA("PATH", new_path);
                    free(new_path);
                }
            }
        }
    }

    fprintf(stderr, "[mib-win32] Men in Black native32 host (dispatch=%u, rw=%s, dd=%s, lang=0x%04X, movies=%s)\n",
            recomp_dispatch_count,
            (g_rwl_lifted && g_rwdl_lifted) ? "lifted(RWL21+RWDL8D21)" :
            g_rwl_lifted ? "lifted(RWL21)+native(RWDL)" : "native(RWL21+RWDL)",
            g_use_softdd ? "softdd" : "native",
            g_lang_lcid,
            g_has_movies ? (g_skip_movies ? "present/skipped" : "present") : "absent/bypassed");

    /* Map guest PE images and apply in-memory PE32 relocations where needed */
    g_mib_span = native32_map(g_exe_path, BASE_MIB);
    if (!g_mib_span || !relocate_mapped_pe(BASE_MIB, g_mib_span, "MiB.exe")) {
        fprintf(stderr, "[mib-win32] ERROR: cannot map %s at 0x%08X\n", g_exe_path, BASE_MIB);
        cleanup_temp_registry();
        return 1;
    }
    if (g_rwl_lifted) {
        g_rwl_span = native32_map(g_rwl_path, BASE_RWL21);
        if (!g_rwl_span || !relocate_mapped_pe(BASE_RWL21, g_rwl_span, "RWL21.DLL")) {
            fprintf(stderr, "[mib-win32] ERROR: cannot map %s at 0x%08X\n", g_rwl_path, BASE_RWL21);
            cleanup_temp_registry();
            return 1;
        }
    }
    if (g_rwdl_lifted) {
        g_rwdl_span = native32_map(g_rwdl_path, BASE_RWDL8D);
        if (!g_rwdl_span || !relocate_mapped_pe(BASE_RWDL8D, g_rwdl_span, "RWDL8D21.DLL")) {
            fprintf(stderr, "[mib-win32] ERROR: cannot map %s at 0x%08X\n", g_rwdl_path, BASE_RWDL8D);
            cleanup_temp_registry();
            return 1;
        }
    }

    /* Bind IATs (DLLs first, then MiB.exe; identical shim array passed to every bind call) */
    int nshims = (int)(sizeof g_shims / sizeof g_shims[0]);
    int unresolved = 0;
    if (g_rwdl_lifted) unresolved += native32_bind(BASE_RWDL8D, g_shims, nshims);
    if (g_rwl_lifted)  unresolved += native32_bind(BASE_RWL21,  g_shims, nshims);
    unresolved += native32_bind(BASE_MIB, g_shims, nshims);

    uint32_t entry = pe_entry_va(BASE_MIB);
    fprintf(stderr, "[mib-win32] Bound IATs (unresolved=%d), MiB entry=0x%08X\n", unresolved, entry);

    if (g_dry_run) {
        char sample[256] = "";
        int n = load_guest_string(BASE_MIB, g_mib_span, 31u, sample, sizeof sample);
        fprintf(stderr, "[mib-win32] Dry-run OK: RT_STRING[31] (%d chars) = \"%s\"\n", n, sample);
        cleanup_temp_registry();
        return unresolved ? 1 : 0;
    }

    if (!SetCurrentDirectoryA(g_game_dir)) {
        fprintf(stderr, "[mib-win32] ERROR: SetCurrentDirectoryA(\"%s\") failed (%lu)\n",
                g_game_dir, GetLastError());
        cleanup_temp_registry();
        return 1;
    }

    if (g_max_sec > 0) {
        HANDLE wt = CreateThread(NULL, 0, watchdog_thread, NULL, 0, NULL);
        if (wt) CloseHandle(wt);
    }

    /* Run DllMain(DLL_PROCESS_ATTACH) on lifted RenderWare DLLs before WinMainCRTStartup */
    if (g_rwdl_lifted) {
        g_rwdl_attached = attach_lifted_dll(BASE_RWDL8D, "RWDL8D21.DLL");
        if (!g_rwdl_attached) {
            cleanup_temp_registry();
            return 1;
        }
    }
    if (g_rwl_lifted) {
        if (!attach_lifted_dll(BASE_RWL21, "RWL21.DLL")) {
            cleanup_temp_registry();
            return 1;
        }
    }

    fprintf(stderr, "[mib-win32] Entering WinMainCRTStartup @ 0x%08X\n", entry);
    native32_call_guest(entry, 0, NULL);
    print_summary("Returned from WinMainCRTStartup");
    recomp_trace_flush();
    cleanup_temp_registry();
    return (int)g_eax;
}

/* Lifted functions need a large native C stack (16 MB), while the initial
 * process thread stays at /STACK:0x40000 (256 KB) so it fits below 0x00400000. */
static int    g_main_argc;
static char** g_main_argv;

static DWORD WINAPI host_thread_proc(LPVOID unused) {
    (void)unused;
    return (DWORD)host_main(g_main_argc, g_main_argv);
}

int main(int argc, char** argv) {
    DWORD code = 1;
    g_main_argc = argc;
    g_main_argv = argv;
    HANDLE t = CreateThread(NULL, 16u << 20, host_thread_proc, NULL,
                            STACK_SIZE_PARAM_IS_A_RESERVATION, NULL);
    if (!t) return host_main(argc, argv);
    WaitForSingleObject(t, INFINITE);
    GetExitCodeThread(t, &code);
    CloseHandle(t);
    return (int)code;
}
