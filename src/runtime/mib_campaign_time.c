/*
 * Hand-written deterministic test clock. NOT auto-generated.
 *
 * Linked solely into mib-campaign. Uses the OpenMIB replay
 * experiment's 500 us timeGetTime cadence, single owner WinMM callback
 * and paused SDL mixer. Never advances the real host watchdog.
 */
#include "win32hle.h"
#include <SDL_audio.h>
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>

#if defined(MIB_QA_EN)
#define CRT_SEED __real_sub_00444770
#define FIXED_SEED __wrap_sub_00444770
#define TIMER_FN 0x0041e990u
#elif defined(MIB_QA_IT)
#define CRT_SEED __real_sub_00444850
#define FIXED_SEED __wrap_sub_00444850
#define TIMER_FN 0x0041e9a0u
#else
#error Select a supported retail edition
#endif

enum { PERIOD_MS = 250, HZ = 44100, SAMPLES = 1024 };
#define EPOCH_NS UINT64_C(3600000000000)
static pthread_t owner;
static int ready, pumping;
static uint32_t timer, param, next;
static int active;
static recomp_func_t real_time;
static SDL_AudioSpec spec;
static SDL_AudioDeviceID device;
static int unpaused;
static uint64_t mix_ticks, blocks, callbacks;
static unsigned seeds;
static _Atomic uint64_t elapsed;
static void *time_site;

static void reject(const char *what) {
    fprintf(stderr, "[mib-campaign] unexpected %s\n", what);
    _Exit(92);
}

__attribute__((constructor)) static void boot_clock(void) {
    const char *v = getenv("SDL_VIDEODRIVER");
    const char *a = getenv("SDL_AUDIODRIVER");
    if (!v || strcmp(v, "dummy") || !a || strcmp(a, "dummy"))
        reject("driver (dummy video and audio required)");
    owner = pthread_self();
    ready = 1;
}

static int on_main(void) {
    return ready && pthread_equal(owner, pthread_self());
}

/* Reproducible initial CRT input, with the original RNG and all subsequent
 * draws. The temporary cdecl argument is restored before returning. */
extern void CRT_SEED(void);
void FIXED_SEED(void) {
    uint32_t original = A32(0), fixed = 1;
    void *arg = hle_ptr(g_esp + 4);
    memcpy(arg, &fixed, sizeof fixed);
    ++seeds;
    CRT_SEED();
    memcpy(arg, &original, sizeof original);
}

/* Restrict synchronous delivery to the measured periodic multimedia timer.
 * Callee state, including the WinMM time return value, belongs to the HLE. */
static void create_timer(void) {
    if (!on_main() || active || pumping || A32(0) != PERIOD_MS ||
        A32(1) != PERIOD_MS || A32(2) != TIMER_FN || !A32(3) ||
        A32(4) != 1 || timer == UINT32_MAX) reject("timeSetEvent");
    param = A32(3);
    next = 0;
    active = 1;
    ++timer;
    RET(timer, 5);
}

static void cancel_timer(void) {
    if (!on_main() || !active || pumping || A32(0) != timer)
        reject("timeKillEvent");
    active = 0;
    RET(0, 1);
}

static void poll_timer(void) {
    real_time();
    if (!on_main() || !active || pumping) return;
    uint32_t now = g_eax;
    if (!now || now > UINT32_MAX - PERIOD_MS) reject("time rollover");
    if (!next) next = now + PERIOD_MS;
    if (now < next) return;
    if (now - next >= PERIOD_MS || next > UINT32_MAX - PERIOD_MS)
        reject("timer delivery");
    uint32_t args[] = {timer, 0, param, 0, 0};
    next += PERIOD_MS;
    pumping = 1;
    hle_call_guest(TIMER_FN, 5, args);
    pumping = 0;
    if (g_eax != now) reject("timer return");
    ++callbacks;
}

/* Observe the same movie requests as the player, including when the
 * headless profile skips decoding. Only expose counts, never guest paths. */
static recomp_func_t real_movie;
static unsigned movie_count, finale_count, credits_count;

static void observe_movie(void) {
    const char *file = ASTR(3);
    if (file) {
        const char *name = file;
        for (const char *p = file; *p; ++p)
            if (*p == '/' || *p == '\\') name = p + 1;
        ++movie_count;
        if (!strcasecmp(name, "SF_EJ.avi")) ++finale_count;
        if (!strcasecmp(name, "credits.avi")) ++credits_count;
    }
    real_movie();
}

extern int __real_win32hle_register(const win32hle_shim *);
int __wrap_win32hle_register(const win32hle_shim *table) {
    /* mib_host registers its overrides before the generic HLE imports. */
    if (!real_movie) {
        static win32hle_shim overrides[128];
        for (size_t i = 0; table[i].name; ++i) {
            if (i >= 127) reject("host table size");
            overrides[i] = table[i];
            if (!strcmp(table[i].name, "MCIWndCreateA")) {
                real_movie = table[i].fn;
                overrides[i].fn = observe_movie;
            }
        }
        if (!real_movie) reject("movie import");
        return __real_win32hle_register(overrides);
    }
    if (table != win32hle_winmm) return __real_win32hle_register(table);
    static win32hle_shim test[128];
    if (real_time) reject("WinMM re-registration");
    int changed = 0;
    for (size_t i = 0; table[i].name; ++i) {
        if (i >= 127) reject("WinMM table size");
        test[i] = table[i];
        if (!strcmp(table[i].name, "timeGetTime")) {
            real_time = table[i].fn;
            test[i].fn = poll_timer;
            changed |= 1;
        } else if (!strcmp(table[i].name, "timeSetEvent")) {
            test[i].fn = create_timer;
            changed |= 2;
        } else if (!strcmp(table[i].name, "timeKillEvent")) {
            test[i].fn = cancel_timer;
            changed |= 4;
        }
    }
    if (changed != 7 || !real_time) reject("WinMM imports");
    return __real_win32hle_register(test);
}

/* Mix and discard audio at the same logical rate as gameplay. Only our
 * private copy of the HLE DirectSound object uses these cursor readers. */
uint64_t mib_qa_counter(void) { return EPOCH_NS + elapsed; }
uint64_t mib_qa_frequency(void) { return UINT64_C(1000000000); }

extern SDL_AudioDeviceID __real_SDL_OpenAudioDevice(
    const char *, int, const SDL_AudioSpec *, SDL_AudioSpec *, int);

SDL_AudioDeviceID __wrap_SDL_OpenAudioDevice(const char *name, int capture,
                                            const SDL_AudioSpec *want,
                                            SDL_AudioSpec *got, int flags) {
    if (!on_main() || device || name || capture || flags || !want || !got ||
        !want->callback || want->freq != HZ || want->channels != 2 ||
        want->samples != SAMPLES || want->format != AUDIO_S16SYS)
        reject("mixer request");
    device = __real_SDL_OpenAudioDevice(name, capture, want, got, flags);
    if (!device || got->freq != HZ || got->channels != 2 ||
        got->format != AUDIO_S16SYS || got->samples != SAMPLES ||
        got->size != SAMPLES * 4 || SDL_GetAudioDeviceStatus(device) != SDL_AUDIO_PAUSED)
        reject("mixer device");
    spec = *want;
    return device;
}

void __wrap_SDL_PauseAudioDevice(SDL_AudioDeviceID id, int pause) {
    if (!on_main() || !device || id != device || unpaused || pause)
        reject("mixer schedule");
    unpaused = 1;
}

static void mix(void) {
    if (!unpaused) return;
    uint64_t target = mix_ticks++ * HZ / (2000 * SAMPLES);
    if (target == blocks) return;
    if (target != blocks + 1) reject("mixer clock");
    int saved = errno;
    int16_t discard[SAMPLES * 2] = {0};
    spec.callback(spec.userdata, (Uint8 *)discard, sizeof discard);
    ++blocks;
    errno = saved;
}

extern uint64_t __real_hle_mono_ns(void);
uint64_t __wrap_hle_mono_ns(void) {
    return (!ready || on_main()) ? __real_hle_mono_ns() : mib_qa_counter();
}

extern uint32_t g_cur_func;
#ifdef MIB_CLOCK64
_Static_assert(sizeof(struct timespec) == sizeof(struct _timespec64), "expected 64-bit winpthreads");
#define __real_clock_gettime __real_clock_gettime64
#define __wrap_clock_gettime __wrap_clock_gettime64
#endif
extern int __real_clock_gettime(clockid_t, struct timespec *);
int __wrap_clock_gettime(clockid_t id, struct timespec *out) {
    if (id != CLOCK_MONOTONIC || !on_main()) return __real_clock_gettime(id, out);
    void *site = __builtin_return_address(0);
    uint64_t now = mib_qa_counter();
    /* Identify the actual HLE multimedia clock reader during its self-test.
     * Keep repeated reads from other host sites at the same instant. */
    if (!pumping) {
        if (g_cur_func == 0x004085c0u) {
            if (!site || (time_site && time_site != site)) reject("timeGetTime call site");
            time_site = site;
            elapsed += 1000000;
        } else if (!time_site || time_site == site) {
            if (time_site) mix();
            elapsed += 500000;
        }
    }
    out->tv_sec = (time_t)(now / 1000000000);
    out->tv_nsec = (long)(now % 1000000000);
    return 0;
}

void mib_qa_clock(FILE *stream) {
    if (!on_main() || pumping || !time_site) reject("simulation boundary");
    fprintf(stream, "\"clock_us\":%llu,\"timers\":%llu,\"blocks\":%llu,\"seeds\":%u",
            (unsigned long long)(elapsed / 1000), (unsigned long long)callbacks,
            (unsigned long long)blocks, seeds);
    fprintf(stream, ",\"movies\":%u,\"finale\":%u,\"credits\":%u",
            movie_count, finale_count, credits_count);
}
