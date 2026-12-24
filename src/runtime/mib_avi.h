/*
 * Hand-written AVI cutscene playback helper for mib-recomp.
 * Decodes Men in Black's 320x240 MS Video 1 (CRAM/pal8) + PCM AVI movies
 * via FFmpeg when compiled with -DMIB_WITH_FFMPEG, scaling to 640x480 BGRA
 * for presentation through win32hle's SDL2 screen and mixing PCM audio via
 * hle_audio_stream_*. Falls back cleanly to a skip stub without FFmpeg.
 */
#ifndef MIB_AVI_H
#define MIB_AVI_H

#include <stdint.h>

/* Open an AVI file on the host filesystem. Returns 1 on success, 0 if skipped/failed. */
int  mib_avi_open(const char *host_path, int skip_movies, double max_sec);

/* Set MCI volume in [0, 1000]. */
void mib_avi_set_volume(int vol_0_1000);

/* Start playback (sets wall-clock anchor). */
void mib_avi_play(void);

/* Request skip/stop immediately (e.g. Space/ESC pressed or MCI_STOP received). */
void mib_avi_stop(void);

/* Release all FFmpeg and audio stream resources. */
void mib_avi_close(void);

/* Advance playback one step (called from MCIWNDM_GETMODE polling loop).
 * Returns 1 while playing (MCI_MODE_PLAY), 0 once finished or stopped (MCI_MODE_STOP). */
int  mib_avi_step(void);

/* Nonzero while an AVI frame buffer is active for presentation/capture. */
int  mib_avi_active(void);

/* Query the current 640x480 32bpp BGRA AVI framebuffer for hle_dd_frame(). */
int  mib_avi_frame(const uint8_t **px, int *w, int *h, int *pitch, int *bpp, unsigned *seq);

/* Statistics from the current/last playback session. */
int  mib_avi_frames_decoded(void);

#endif /* MIB_AVI_H */
