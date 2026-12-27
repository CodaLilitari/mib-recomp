/*
 * Hand-written AVI cutscene playback module for mib-recomp (NOT auto-generated).
 * Plays 320x240 MS Video 1 (CRAM, pal8) + PCM_U8 AVI cutscenes from Movies/ at
 * 640x480 BGRA through win32hle's screen/audio hooks when MIB_WITH_FFMPEG is
 * enabled; cleanly acts as a no-op skip stub when built without FFmpeg.
 */
#define _GNU_SOURCE
#include "mib_avi.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "win32hle.h"

#define AVI_OUT_W 640
#define AVI_OUT_H 480

#ifdef MIB_WITH_FFMPEG

#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/channel_layout.h>
#include <libavutil/imgutils.h>
#include <libavutil/samplefmt.h>
#include <libswresample/swresample.h>
#include <libswscale/swscale.h>

typedef struct {
    int opened;
    int playing;
    int eof;
    int stop_req;

    AVFormatContext *fmt;
    int vid_idx;
    int aud_idx;
    AVCodecContext *vctx;
    AVCodecContext *actx;
    struct SwsContext *sws;
    SwrContext *swr;
    AVPacket *pkt;
    AVFrame *vframe;
    AVFrame *aframe;

    uint8_t *bgra;        /* 640x480x4 BGRA framebuffer for screen.c / capture */
    unsigned seq;
    int has_frame;
    int decoded_frames;

    int audio_id;
    int audio_channels;
    int audio_rate;
    float volume;

    double v_tb;
    double next_pts_sec;
    double last_frame_end;
    double max_sec;
    uint64_t start_ns;
    int pending_vframe;
} avi_state_t;

static avi_state_t g_avi = { .audio_id = -1, .volume = 1.0f };

static void push_audio_frame(void) {
    if (!g_avi.swr || g_avi.audio_id < 0 || !g_avi.aframe) return;
    int out_samples = swr_get_out_samples(g_avi.swr, g_avi.aframe->nb_samples);
    if (out_samples <= 0) return;
    int16_t *pcm = (int16_t *)malloc((size_t)out_samples * (size_t)g_avi.audio_channels * sizeof(int16_t));
    if (!pcm) return;
    uint8_t *out_planes[1] = { (uint8_t *)pcm };
    int got = swr_convert(g_avi.swr, out_planes, out_samples,
                          (const uint8_t **)g_avi.aframe->extended_data, g_avi.aframe->nb_samples);
    if (got > 0) {
        hle_audio_stream_push(g_avi.audio_id, pcm, got);
    }
    free(pcm);
}

static void convert_video_frame(void) {
    if (!g_avi.vframe || !g_avi.bgra) return;
    if (!g_avi.sws) {
        g_avi.sws = sws_getContext(
            g_avi.vframe->width, g_avi.vframe->height, (enum AVPixelFormat)g_avi.vframe->format,
            AVI_OUT_W, AVI_OUT_H, AV_PIX_FMT_BGRA,
            SWS_BILINEAR, NULL, NULL, NULL);
        if (!g_avi.sws) return;
    }
    uint8_t *dst_data[4] = { g_avi.bgra, NULL, NULL, NULL };
    int dst_linesize[4]  = { AVI_OUT_W * 4, 0, 0, 0 };
    sws_scale(g_avi.sws,
              (const uint8_t *const *)g_avi.vframe->data, g_avi.vframe->linesize,
              0, g_avi.vframe->height,
              dst_data, dst_linesize);
    /* A zero-size packet repeats the last image without yielding a decoded
     * frame. Preserve trailing intervals as well as gaps inside the movie,
     * using the same clock as OpenMIB's media player. */
    g_avi.last_frame_end = g_avi.next_pts_sec + g_avi.v_tb;
    AVStream *track = g_avi.fmt->streams[g_avi.vid_idx];
    if (track->duration > 0 && track->duration * g_avi.v_tb > g_avi.last_frame_end)
        g_avi.last_frame_end = track->duration * g_avi.v_tb;
    g_avi.has_frame = 1;
    g_avi.seq++;
    g_avi.decoded_frames++;
}

/* Pull packets until one video frame is decoded (draining audio packets along the way). */
static int decode_next_video_frame(void) {
    if (!g_avi.vctx) return 0;
    for (;;) {
        int r = avcodec_receive_frame(g_avi.vctx, g_avi.vframe);
        if (r == 0) {
            int64_t ts = g_avi.vframe->best_effort_timestamp;
            if (ts == AV_NOPTS_VALUE) ts = g_avi.decoded_frames;
            g_avi.next_pts_sec = (double)ts * g_avi.v_tb;
            return 1;
        }
        if (r == AVERROR_EOF) {
            g_avi.eof = 1;
            return 0;
        }
        if (r != AVERROR(EAGAIN)) {
            g_avi.eof = 1;
            return 0;
        }
        if (g_avi.eof) return 0;

        int rr = av_read_frame(g_avi.fmt, g_avi.pkt);
        if (rr < 0) {
            g_avi.eof = 1;
            avcodec_send_packet(g_avi.vctx, NULL);
            continue;
        }
        if (g_avi.pkt->stream_index == g_avi.vid_idx) {
            avcodec_send_packet(g_avi.vctx, g_avi.pkt);
        } else if (g_avi.pkt->stream_index == g_avi.aud_idx && g_avi.actx) {
            if (avcodec_send_packet(g_avi.actx, g_avi.pkt) == 0) {
                while (avcodec_receive_frame(g_avi.actx, g_avi.aframe) == 0) {
                    push_audio_frame();
                }
            }
        }
        av_packet_unref(g_avi.pkt);
    }
}

int mib_avi_open(const char *host_path, int skip_movies, double max_sec) {
    mib_avi_close();
    if (skip_movies || !host_path || !*host_path) return 0;
    if (access(host_path, R_OK) != 0) {
        fprintf(stderr, "[avi] file not found: %s (skipping)\n", host_path);
        return 0;
    }

    av_log_set_level(AV_LOG_ERROR);
    if (avformat_open_input(&g_avi.fmt, host_path, NULL, NULL) < 0) {
        fprintf(stderr, "[avi] avformat_open_input failed: %s\n", host_path);
        return 0;
    }
    if (avformat_find_stream_info(g_avi.fmt, NULL) < 0) {
        mib_avi_close();
        return 0;
    }

    g_avi.vid_idx = av_find_best_stream(g_avi.fmt, AVMEDIA_TYPE_VIDEO, -1, -1, NULL, 0);
    g_avi.aud_idx = av_find_best_stream(g_avi.fmt, AVMEDIA_TYPE_AUDIO, -1, -1, NULL, 0);
    if (g_avi.vid_idx < 0) {
        mib_avi_close();
        return 0;
    }

    AVStream *vs = g_avi.fmt->streams[g_avi.vid_idx];
    const AVCodec *vdec = avcodec_find_decoder(vs->codecpar->codec_id);
    if (!vdec) {
        fprintf(stderr, "[avi] unsupported video codec id %d in %s\n", vs->codecpar->codec_id, host_path);
        mib_avi_close();
        return 0;
    }
    g_avi.vctx = avcodec_alloc_context3(vdec);
    if (!g_avi.vctx || avcodec_parameters_to_context(g_avi.vctx, vs->codecpar) < 0 ||
        avcodec_open2(g_avi.vctx, vdec, NULL) < 0) {
        mib_avi_close();
        return 0;
    }
    g_avi.v_tb = (vs->time_base.den > 0) ? av_q2d(vs->time_base) : (1.0 / 15.0);

    if (g_avi.aud_idx >= 0) {
        AVStream *as = g_avi.fmt->streams[g_avi.aud_idx];
        const AVCodec *adec = avcodec_find_decoder(as->codecpar->codec_id);
        if (adec) {
            g_avi.actx = avcodec_alloc_context3(adec);
            if (g_avi.actx && avcodec_parameters_to_context(g_avi.actx, as->codecpar) == 0 &&
                avcodec_open2(g_avi.actx, adec, NULL) == 0) {
                int ch = g_avi.actx->ch_layout.nb_channels;
                if (ch < 1) ch = 1;
                if (ch > 2) ch = 2;
                AVChannelLayout out_layout;
                av_channel_layout_default(&out_layout, ch);
                if (swr_alloc_set_opts2(&g_avi.swr,
                        &out_layout, AV_SAMPLE_FMT_S16, g_avi.actx->sample_rate,
                        &g_avi.actx->ch_layout, g_avi.actx->sample_fmt, g_avi.actx->sample_rate,
                        0, NULL) == 0 && swr_init(g_avi.swr) == 0) {
                    g_avi.audio_channels = ch;
                    g_avi.audio_rate = g_avi.actx->sample_rate;
                    g_avi.audio_id = hle_audio_stream_open(g_avi.audio_rate, g_avi.audio_channels);
                    if (g_avi.audio_id >= 0) hle_audio_stream_gain(g_avi.audio_id, g_avi.volume);
                }
                av_channel_layout_uninit(&out_layout);
            }
        }
    }

    g_avi.pkt    = av_packet_alloc();
    g_avi.vframe = av_frame_alloc();
    g_avi.aframe = av_frame_alloc();
    g_avi.bgra   = (uint8_t *)calloc((size_t)AVI_OUT_W * (size_t)AVI_OUT_H, 4u);
    if (!g_avi.pkt || !g_avi.vframe || !g_avi.aframe || !g_avi.bgra) {
        mib_avi_close();
        return 0;
    }

    g_avi.opened = 1;
    g_avi.playing = 0;
    g_avi.eof = 0;
    g_avi.stop_req = 0;
    g_avi.has_frame = 0;
    g_avi.decoded_frames = 0;
    g_avi.pending_vframe = 0;
    g_avi.max_sec = max_sec;
    g_avi.seq = 1u;

    fprintf(stderr, "[avi] opened \"%s\" (%dx%d %s, audio=%s %dHz/%dch)\n",
            host_path, g_avi.vctx->width, g_avi.vctx->height, vdec->name,
            g_avi.audio_id >= 0 ? "on" : "none", g_avi.audio_rate, g_avi.audio_channels);
    return 1;
}

void mib_avi_set_volume(int vol_0_1000) {
    if (vol_0_1000 < 0) vol_0_1000 = 0;
    if (vol_0_1000 > 1000) vol_0_1000 = 1000;
    g_avi.volume = (float)vol_0_1000 / 1000.0f;
    if (g_avi.audio_id >= 0) hle_audio_stream_gain(g_avi.audio_id, g_avi.volume);
}

void mib_avi_play(void) {
    if (!g_avi.opened) return;
    g_avi.playing = 1;
    g_avi.stop_req = 0;
    g_avi.last_frame_end = 0;
    g_avi.start_ns = hle_mono_ns();
    /* Decode and present frame 0 immediately so screen & captures see it right away */
    if (decode_next_video_frame()) {
        convert_video_frame();
        if (hle_dd_primary_hook) hle_dd_primary_hook();
        g_avi.pending_vframe = decode_next_video_frame();
    } else {
        g_avi.playing = 0;
    }
}

void mib_avi_stop(void) {
    g_avi.stop_req = 1;
    g_avi.playing = 0;
}

void mib_avi_close(void) {
    if (g_avi.opened) {
        fprintf(stderr, "[avi] closed (decoded %d video frames)\n", g_avi.decoded_frames);
    }
    if (g_avi.audio_id >= 0) {
        hle_audio_stream_close(g_avi.audio_id);
        g_avi.audio_id = -1;
    }
    if (g_avi.sws)    { sws_freeContext(g_avi.sws); g_avi.sws = NULL; }
    if (g_avi.swr)    { swr_free(&g_avi.swr); }
    if (g_avi.vframe) { av_frame_free(&g_avi.vframe); }
    if (g_avi.aframe) { av_frame_free(&g_avi.aframe); }
    if (g_avi.pkt)    { av_packet_free(&g_avi.pkt); }
    if (g_avi.vctx)   { avcodec_free_context(&g_avi.vctx); }
    if (g_avi.actx)   { avcodec_free_context(&g_avi.actx); }
    if (g_avi.fmt)    { avformat_close_input(&g_avi.fmt); }
    free(g_avi.bgra);
    g_avi.bgra = NULL;
    g_avi.opened = 0;
    g_avi.audio_rate = g_avi.audio_channels = 0;
    g_avi.playing = 0;
    g_avi.has_frame = 0;
    g_avi.pending_vframe = 0;
}

int mib_avi_step(void) {
    if (!g_avi.opened || !g_avi.playing || g_avi.stop_req) {
        if (g_avi.opened) mib_avi_close();
        return 0;
    }

    hle_screen_pump();
    if (g_avi.stop_req) {
        mib_avi_close();
        return 0;
    }

    double elapsed = (double)(hle_mono_ns() - g_avi.start_ns) / 1e9;
    if (g_avi.max_sec > 0.0 && elapsed >= g_avi.max_sec) {
        mib_avi_close();
        return 0;
    }

    if (!g_avi.pending_vframe) {
        /* Allow a short audio drain at natural EOF only. A stopped or
         * timed-out movie must not wait for a device to become available. */
        if (g_avi.has_frame && (elapsed < g_avi.last_frame_end ||
            (elapsed < g_avi.last_frame_end + 0.1 && g_avi.audio_id >= 0 &&
             hle_audio_stream_queued(g_avi.audio_id) > 0))) {
            usleep(1000);
            return 1;
        }
        mib_avi_close();
        return 0;
    }

    if (elapsed >= g_avi.next_pts_sec) {
        convert_video_frame();
        if (hle_dd_primary_hook) hle_dd_primary_hook();
        g_avi.pending_vframe = decode_next_video_frame();
    } else {
        /* Sleep briefly between 15fps frames while keeping input responsive */
        double wait_s = g_avi.next_pts_sec - elapsed;
        if (wait_s > 0.010) wait_s = 0.010;
        if (wait_s > 0.001) usleep((useconds_t)(wait_s * 1e6));
    }
    return 1;
}

int mib_avi_active(void) {
    return g_avi.opened && g_avi.has_frame && g_avi.bgra != NULL;
}

int mib_avi_frame(const uint8_t **px, int *w, int *h, int *pitch, int *bpp, unsigned *seq) {
    if (!mib_avi_active()) return 0;
    if (px)    *px = g_avi.bgra;
    if (w)     *w = AVI_OUT_W;
    if (h)     *h = AVI_OUT_H;
    if (pitch) *pitch = AVI_OUT_W * 4;
    if (bpp)   *bpp = 32;
    if (seq)   *seq = g_avi.seq;
    return 1;
}

int mib_avi_frames_decoded(void) {
    return g_avi.decoded_frames;
}

#else /* !MIB_WITH_FFMPEG */

int  mib_avi_open(const char *host_path, int skip_movies, double max_sec) {
    (void)host_path; (void)skip_movies; (void)max_sec;
    return 0;
}
void mib_avi_set_volume(int vol_0_1000) { (void)vol_0_1000; }
void mib_avi_play(void) {}
void mib_avi_stop(void) {}
void mib_avi_close(void) {}
int  mib_avi_step(void) { return 0; }
int  mib_avi_active(void) { return 0; }
int  mib_avi_frame(const uint8_t **px, int *w, int *h, int *pitch, int *bpp, unsigned *seq) {
    (void)px; (void)w; (void)h; (void)pitch; (void)bpp; (void)seq;
    return 0;
}
int  mib_avi_frames_decoded(void) { return 0; }

#endif /* MIB_WITH_FFMPEG */
