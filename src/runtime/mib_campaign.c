/*
 * Hand-written campaign test bridge for win32hle. NOT auto-generated.
 *
 * One stop immediately before a measured game update. No guest memory
 * writes, guest call interface, console, input text, file or network API.
 * This file is never linked into mib-recomp. See docs/campaign.md.
 */
#include "win32hle.h"
#include "mib_build.h"
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#if defined(MIB_QA_EN)
enum { UPDATE = 0x419a60, DELTA = 0, PLAYER_VT = 0x4533b8 };
#elif defined(MIB_QA_IT)
enum { UPDATE = 0x419a70, DELTA = 0x1000, PLAYER_VT = 0x4544f0 };
#else
#error Select a supported retail edition
#endif

extern void mib_qa_clock(FILE *);
static FILE *reply;
static uint32_t tick, target;
static int mx, my, down;
static uint64_t held;

#ifdef _WIN32
/* Windows cannot pass arbitrary POSIX descriptor numbers via Popen.
 * Reserve the private stdout pipe before startup and redirect all game
 * diagnostics to stderr. No console, named pipe or network listener. */
#include <fcntl.h>
#include <io.h>
__attribute__((constructor)) static void campaign_pipe(void) {
    if (!getenv("MIB_CAMPAIGN_PIPE")) _Exit(4);
    int fd = _dup(_fileno(stdout));
    if (fd < 0 || _setmode(fd, _O_BINARY) < 0 ||
        _setmode(_fileno(stdin), _O_BINARY) < 0 ||
        _dup2(_fileno(stderr), _fileno(stdout)) ||
        !(reply = _fdopen(fd, "wb"))) _Exit(4);
}
#endif

/* The allowlist and order are shared with tools/campaign.py. Each command
 * replaces the entire held state. A click uses move, down and release. */
static const uint8_t buttons[][2] = {
    {38,72}, {40,80}, {37,75}, {39,77},         /* up down left right */
    {16,42}, {17,29}, {18,56}, {32,57},         /* shift ctrl alt space */
    {36,71}, {35,79}, {33,73}, {34,81},         /* home end pgup pgdn */
    {20,58}, {27,1}, {121,68}, {120,67},        /* caps esc F10 F9 */
    {13,28}, {46,83}, {45,82},                  /* enter delete insert */
    {49,2}, {50,3}, {51,4}, {52,5}, {53,6},     /* 1 .. 5 */
    {54,7}, {55,8}, {56,9}, {57,10}, {48,11},   /* 6 .. 0 */
    {68,32}, {65,30}, {73,23}, {83,31}, {89,21} /* Arctic terminal only */
};
enum { KEYS = sizeof buttons / sizeof buttons[0] };

static int readable(uint32_t base, uint32_t size) {
    return base >= 0x10000u && base <= UINT32_MAX - size && hle_vm_readable(base, size);
}

static uint32_t field(uint32_t obj, unsigned offset) {
    uint32_t v = 0;
    if (obj && obj <= UINT32_MAX - offset && readable(obj + offset, 4))
        memcpy(&v, hle_ptr(obj + offset), 4);
    return v;
}

static double coord(uint32_t obj, unsigned offset) {
    uint32_t v = field(obj, offset);
    float f;
    memcpy(&f, &v, 4);
    return isfinite(f) && fabsf(f) < 100000 ? (double)f : 0;
}

static void label(uint32_t obj, unsigned offset) {
    fputc('"', reply);
    if (obj && obj <= UINT32_MAX - offset && readable(obj + offset, 24)) {
        const unsigned char *s = hle_ptr(obj + offset);
        for (unsigned i = 0; i < 24 && s[i]; ++i) {
            unsigned c = s[i];
            if (!(c == '_' || c == '-' || c == '.' || (c >= '0' && c <= '9') ||
                  (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z'))) break;
            fputc(c, reply);
        }
    }
    fputc('"', reply);
}

static void actor(uint32_t obj) {
    fputs("{\"name\":", reply);
    label(obj, 16);
    fprintf(reply, ",\"x\":%.3f,\"y\":%.3f,\"z\":%.3f,\"heading\":%d,\"health\":%d",
            coord(obj, 52), coord(obj, 56), coord(obj, 60),
            (int32_t)field(obj, 48), (int32_t)field(obj, 80));
}

static void state(void) {
    uint32_t gm = field(0x462858 + DELTA, 0);
    uint32_t p = field(0x462868 + DELTA, 0);
    uint32_t level = field(0x45e4d4 + DELTA, 0);
    uint32_t scene = field(level, 52);
    uint32_t shot = field(scene, 64);
    fprintf(reply, "{\"protocol\":1,\"build\":\"%s\",\"tick\":%u,", MIB_BUILD_ID, tick);
    mib_qa_clock(reply);
    fprintf(reply, ",\"mode\":%u,\"level\":", field(gm, 188));
    label(level, 16);
    fprintf(reply, ",\"scene\":%u,\"shot\":%u,\"player\":", field(scene, 16), field(shot, 16));
    if (field(p, 0) == PLAYER_VT) {
        uint32_t weapon = field(p, 5256);
        actor(p);
        fputs(",\"animation\":", reply);
        label(field(p, 4752), 24);
        fputs(",\"weapon\":", reply);
        label(weapon, 16);
        fprintf(reply, ",\"ammo\":%d,\"item\":", (int32_t)field(weapon, 5000));
        label(field(p, 5216), 16);
        fputc('}', reply);
    } else {
        fputs("null", reply);
    }
    fputs(",\"actors\":[", reply);
    uint32_t node = field(scene, 80), seen[32];
    int count = 0;
    for (int i = 0; node && i < 32; ++i, node = field(node, 0)) {
        /* Several scene lists are circular, including the landing pad. */
        int j = 0;
        while (j < i && seen[j] != node) ++j;
        if (j < i) break;
        seen[i] = node;
        uint32_t obj = field(node, 4);
        if (!obj || obj == p || !readable(obj, 96)) continue;
        if (count++) fputc(',', reply);
        actor(obj);
        fprintf(reply, ",\"flags\":%u}", field(obj, 92));
    }
    fputs("]}\n", reply);
    if (fflush(reply)) _Exit(2);
}

/* An explicit frame request returns a bounded RGB frame on the private
 * reply pipe. No filenames come from the agent. No frames are persisted. */
static void frame(void) {
    const uint8_t *image;
    const uint32_t *palette;
    int w, h, pitch, bpp;
    unsigned serial;
    if (hle_dd_frame(&image, &w, &h, &pitch, &bpp, &palette, &serial) &&
        image && palette && bpp == 8 && w == 640 && h == 480 && pitch >= w && pitch <= 4096) {
        fputs("RGB 640 480\n", reply);
        for (int y = 0; y < h; ++y) {
            uint8_t row[640 * 3];
            for (int x = 0; x < w; ++x)
                memcpy(row + x * 3, &palette[image[y * pitch + x]], 3);
            if (fwrite(row, 1, sizeof row, reply) != sizeof row) _Exit(2);
        }
    } else {
        fputs("EMPTY\n", reply);
    }
    if (fflush(reply)) _Exit(2);
}

static void apply(const char *line) {
    int steps, x, y, click;
    unsigned long long mask;
    char canonical[80];
    if (sscanf(line, "STEP %6d %11llu %4d %4d %1d", &steps, &mask, &x, &y, &click) != 5 ||
        steps < 1 || steps > 600 || mask >> KEYS || x < -1 || x >= 640 || y < -1 || y >= 480 ||
        (x < 0) != (y < 0) || (click != 0 && click != 1) || (click && x < 0) ||
        target > 1000000u - (unsigned)steps) _Exit(3);
    snprintf(canonical, sizeof canonical, "STEP %d %llu %d %d %d\n", steps, mask, x, y, click);
    if (strcmp(line, canonical)) _Exit(3);
    if (mask >> (KEYS - 5)) {
        uint32_t scene = field(field(0x45e4d4 + DELTA, 0), 52);
        if (field(field(0x462858 + DELTA, 0), 188) != 1 ||
            field(field(scene, 64), 16) != 1233 || (mask & (mask - 1))) _Exit(3);
    }
    for (unsigned i = 0; i < KEYS; ++i) {
        uint64_t bit = UINT64_C(1) << i;
        if ((held ^ mask) & bit)
            hle_input_key(!!(mask & bit), buttons[i][0], buttons[i][1]);
    }
    held = mask;
    if (x >= 0) {
        mx = x;
        my = y;
        hle_input_mouse(0x200, mx, my);
    }
    if (down != click) {
        hle_input_mouse(click ? 0x201 : 0x202, mx, my);
        down = click;
    }
    target += (unsigned)steps;
}

void recomp_trace_enter(uint32_t va) {
    if (va != UPDATE) return;
    if (tick == target) {
        if (!reply) {
            const char *s = getenv("MIB_CAMPAIGN_FD");
            char *end;
            long fd = s ? strtol(s, &end, 10) : -1;
            if (fd < 3 || fd > 1048575 || *end || !(reply = fdopen((int)fd, "wb"))) _Exit(4);
        }
        state();
        char line[80];
        for (;;) {
            if (!fgets(line, sizeof line, stdin) || !strcmp(line, "QUIT\n")) _Exit(0);
            if (!strchr(line, '\n')) _Exit(3);
            if (strcmp(line, "FRAME\n")) {
                apply(line);
                break;
            }
            frame();
        }
    }
    ++tick;
}
