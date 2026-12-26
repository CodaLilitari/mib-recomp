/* Hand-written input identity checks for both hosts. NOT auto-generated.
 * SHA-256 per FIPS 180-4, so the 32-bit and Linux builds need no new library.
 * This checks the user's input against the lift, not the authenticity of a CD. */
#ifndef MIB_IDENTITY_H
#define MIB_IDENTITY_H

#include <stdint.h>
#include <stdio.h>
#include <string.h>

static uint32_t mib_ror32(uint32_t x, unsigned n) {
    return (x >> n) | (x << (32u - n));
}

static void mib_sha256_block(uint32_t state[8], const uint8_t block[64]) {
    static const uint32_t k[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
        0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
        0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
        0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
        0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
        0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
        0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
        0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2
    };
    uint32_t w[64];
    for (int i = 0; i < 16; ++i) {
        const uint8_t *p = block + 4 * i;
        w[i] = ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3];
    }
    for (int i = 16; i < 64; ++i) {
        uint32_t x = w[i-15], y = w[i-2];
        uint32_t s0 = mib_ror32(x, 7) ^ mib_ror32(x, 18) ^ (x >> 3);
        uint32_t s1 = mib_ror32(y, 17) ^ mib_ror32(y, 19) ^ (y >> 10);
        w[i] = w[i-16] + s0 + w[i-7] + s1;
    }
    uint32_t a = state[0], b = state[1], c = state[2], d = state[3];
    uint32_t e = state[4], f = state[5], g = state[6], h = state[7];
    for (int i = 0; i < 64; ++i) {
        uint32_t s1 = mib_ror32(e, 6) ^ mib_ror32(e, 11) ^ mib_ror32(e, 25);
        uint32_t t1 = h + s1 + ((e & f) ^ (~e & g)) + k[i] + w[i];
        uint32_t s0 = mib_ror32(a, 2) ^ mib_ror32(a, 13) ^ mib_ror32(a, 22);
        uint32_t t2 = s0 + ((a & b) ^ (a & c) ^ (b & c));
        h = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    state[0] += a; state[1] += b; state[2] += c; state[3] += d;
    state[4] += e; state[5] += f; state[6] += g; state[7] += h;
}

static int mib_sha256_file(const char *path, char hex[65]) {
    uint32_t state[8] = {
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19
    };
    uint8_t block[64];
    uint64_t bits = 0;
    size_t n;
    FILE *input = fopen(path, "rb");
    if (!input) return 0;
    while ((n = fread(block, 1, sizeof block, input)) == sizeof block) {
        mib_sha256_block(state, block);
        bits += 512;
    }
    int ok = feof(input) && !ferror(input);
    if (fclose(input) != 0 || !ok) return 0;
    bits += n * 8;
    block[n++] = 0x80;
    if (n > 56) {
        memset(block + n, 0, 64 - n);
        mib_sha256_block(state, block);
        n = 0;
    }
    memset(block + n, 0, 56 - n);
    for (int i = 0; i < 8; ++i) block[63-i] = (uint8_t)(bits >> (8 * i));
    mib_sha256_block(state, block);
    for (int i = 0; i < 64; ++i) {
        hex[i] = "0123456789abcdef"[(state[i/8] >> (28 - 4 * (i%8))) & 15];
    }
    hex[64] = 0;
    return 1;
}

static int mib_verify_input(const char *build, const char *path, const char *expected) {
    char actual[65];
    if (!mib_sha256_file(path, actual)) {
        fprintf(stderr, "[mib] ERROR: cannot read %s for build %s\n", path, build);
        return 0;
    }
    if (strcmp(actual, expected) != 0) {
        fprintf(stderr, "[mib] ERROR: SHA-256 mismatch for %s (build %s)\n"
                        "  expected %s\n  found    %s\n"
                        "Select the matching installation or rebuild from these inputs.\n",
                path, build, expected, actual);
        return 0;
    }
    return 1;
}

#endif
