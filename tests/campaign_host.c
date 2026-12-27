/* Hand-written test stand for the real campaign input loop. NOT auto-generated.
 * No retail memory or guest code. The only surface is a striped test pattern. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static int hle_vm_readable(uint32_t p, uint32_t n) {
    (void)p;
    (void)n;
    return 0;
}

static void *hle_ptr(uint32_t p) {
    (void)p;
    abort();  /* No guest address is readable in this fixture. */
}

static void hle_input_key(int press, int vk, int sc) {
    fprintf(stderr, "key %d %d %d\n", press, vk, sc);
}

static void hle_input_mouse(int msg, int x, int y) {
    fprintf(stderr, "mouse %d %d %d\n", msg, x, y);
}

static int hle_dd_frame(const uint8_t **data, int *w, int *h, int *pitch,
                        int *bpp, const uint32_t **palette, unsigned *serial) {
    static uint8_t surface[480][648];
    static const uint32_t colors[256] = {0, 0x00ab1234};
    for (int i = 0; i < 480; ++i)
        surface[i][639] = 1;
    *data = &surface[0][0];
    *w = 640;
    *h = 480;
    *pitch = 648;
    *bpp = 8;
    *palette = colors;
    *serial = 3;
    return 1;
}

void mib_qa_clock(FILE *stream) {
    fputs("\"clock_us\":0,\"timers\":0,\"blocks\":0,\"seeds\":0,"
          "\"movies\":0,\"finale\":0,\"credits\":0", stream);
}

/* Include the implementation in this translation unit to supply local mocks. */
#include "mib_campaign.c"

int main(void) {
    for (unsigned i = 0; i < 2000; ++i) {
        recomp_trace_enter(0);  /* Other functions do not step or reply. */
        recomp_trace_enter(UPDATE);
    }
    return 9; /* The client normally closes or sends QUIT. */
}
