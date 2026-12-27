/* Hand-written numerical test of the actual decoder. Synthetic clock, no
 * device output. Adapted from the OpenMIB local movie probe. */
#include "mib_avi.c"
#include <inttypes.h>
#include <math.h>

static uint64_t now, samples;
static int frames, audio, rate, channels, queued, bad;
static int64_t last;

uint64_t hle_mono_ns(void) { return now; }
void hle_screen_pump(void) {}
int hle_audio_stream_open(int hz, int count) {
    if (audio || hz <= 0 || count < 1 || count > 2) bad = 1;
    rate = hz;
    channels = count;
    audio = 1;
    return 0;
}
void hle_audio_stream_push(int id, const int16_t *pcm, int count) {
    if (id || !pcm || count <= 0 || !audio) bad = 1;
    samples += (uint64_t)count;
}
void hle_audio_stream_gain(int id, float gain) {
    if (id || !audio || gain < 0 || gain > 1) bad = 1;
}
int hle_audio_stream_queued(int id) {
    if (id || !audio) bad = 1;
    return queued;
}
void hle_audio_stream_close(int id) {
    if (id || !audio) bad = 1;
    audio = 0;
}

static void frame(void) {
    const uint8_t *pixels;
    unsigned serial;
    int w, h, pitch, bits;
    int64_t pts = llround(g_avi.next_pts_sec / g_avi.v_tb);
    if (!mib_avi_frame(&pixels, &w, &h, &pitch, &bits, &serial) || !pixels ||
        w != 640 || h != 480 || pitch != 2560 || bits != 32 ||
        serial != (unsigned)frames + 2 || pts <= last) bad = 1;
    if (frames) putchar(',');
    printf("%" PRId64, pts);
    last = pts;
    ++frames;
}
void (*hle_dd_primary_hook)(void) = frame;

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "movie check failed at line %d\n", __LINE__); return 1; } } while (0)
int main(int argc, char **argv) {
    CHECK(argc == 2 && !mib_avi_open(argv[1], 1, 0));
    CHECK(mib_avi_open(argv[1], 0, 0));
    AVStream *track = g_avi.fmt->streams[g_avi.vid_idx];
    int64_t intervals = track->duration;
    CHECK(intervals > 0 && intervals <= 100000 && g_avi.v_tb > 0);
    uint64_t end = (uint64_t)llround(intervals * g_avi.v_tb * 1e9);
    int64_t expected = 0;
    if (g_avi.aud_idx >= 0) {
        AVStream *sound = g_avi.fmt->streams[g_avi.aud_idx];
        CHECK(audio && rate == sound->codecpar->sample_rate && channels == sound->codecpar->ch_layout.nb_channels);
        expected = sound->nb_frames;
    }
    printf("{\"intervals\":%" PRId64 ",\"pts\":[", intervals);
    last = -1;
    mib_avi_play();
    while (g_avi.pending_vframe && frames <= intervals) {
        now = (uint64_t)(g_avi.next_pts_sec * 1e9) + 10;
        CHECK(mib_avi_step());
    }
    CHECK(!bad && mib_avi_active() && frames == mib_avi_frames_decoded());
    CHECK(frames > 0 && frames <= intervals && last < intervals && now < end);
    /* In particular, an AVI can end in a run of zero-length packets. */
    now = end - 1000;
    CHECK(mib_avi_step() && mib_avi_active());
    now = end + 1000;
    if (audio) {
        queued = 1;
        CHECK(mib_avi_step() && mib_avi_active());
        now += 101000000;
    }
    CHECK(!mib_avi_step() && !audio && !mib_avi_active() && !bad);
    CHECK(samples == (uint64_t)expected);
    printf("],\"samples\":%" PRIu64 ",\"rate\":%d}\n", samples, rate);
    for (int stop = 0; stop <= 1; ++stop) {
        frames = 0;
        last = -1;
        hle_dd_primary_hook = NULL;
        CHECK(mib_avi_open(argv[1], 0, 0.01));
        mib_avi_play();
        if (stop) mib_avi_stop();
        else now += 11000000;
        CHECK(!mib_avi_step() && !mib_avi_active() && !audio && !bad);
    }
    return 0;
}
