# Changelog

## [0.2.0] - 2026-12-24

### Added

- **Native 64-bit Linux `win32hle` playable host** (`src/runtime/mib_host.c`, `src/runtime/mib_avi.h`, `src/runtime/mib_avi.c`, `build-linux.sh`, `CMakeLists.txt`) running with zero modifications to `sp00nznet/pcrecomp`:
  - In-memory PE32 `.reloc` relocation at load time (`MiB.exe` at `0x00400000`, `RWL21.DLL` at `0x10400000`, `RWDL8D21.DLL` at `0x11000000`), binding all `373` imports (`0` unresolved) with zero runtime dependency on `work/rebased/`.
  - Optional FFmpeg AVI cutscene player (`-DMIB_WITH_FFMPEG`, auto-detected in `build-linux.sh` and `CMakeLists.txt`) decoding `320×240` MS Video 1 (`msvideo1` / `CRAM`) + `22050Hz` PCM audio scaled to `640×480` BGRA with Space/ESC skip (`PUB.AVI`, `TDL.AVI`, `GIGAWATT.AVI`, `NY_IJ.AVI`), plus a clean `--skip-movies` / no-FFmpeg fallback.
  - Full-color 8-bit GDI/DirectDraw palette tracking, 8bpp DIB LUT `BitBlt`, `LoadImageA` fallback fix, DirectSound + WinMM PCM streaming audio (`520,710 / 663,552` nonzero stereo frames, `peak=32768 @ 44100Hz`), interactive SDL2 playback, and deterministic headless verification (`--auto-play`, `--max-sec`, `--capture-dir`).
  - Curated 640×480 own-build screenshots in `docs/screenshots/` covering the Main Menu, animated loading screen, Level 1 New York 3D elevator spawn, and live keyboard walking.
- **3-module static lift pipeline** (`tools/catalog.py`, `run_lift.py`, `tools/check_lift.py`, `data/baseline.json`):
  - Rebase, catalog, lift, dual-arch compile (`25/25` `flat32` + `25/25` `based64`), and Unicorn differential testing across `MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL` (`8,948` unique dispatch entries, `0` errors, `0` unimplemented instructions, `921,019` generated lines; `59/60` `mib`, `36/40` `rwl21`, `38/40` `rwdl8d21` exact leaf matches with `0` unexpected diffs).

### Changed

- Updated `tests/test_repo.py` and `.github/workflows/ci.yml` to validate the 3-module `data/baseline.json` schema, hand-written `src/runtime/` + `build-linux.sh` (`bash -n`) + `CMakeLists.txt`, and `docs/screenshots/*.png` while preserving strict zero-game-files / zero-lifted-C enforcement.
- Updated `README.md`, `ROADMAP.md`, `docs/building.md`, `docs/bringup.md`, `AGENTS.md`, and `NOTICE` with Milestone B build instructions and measured boot, FPS, AVI, and audio receipts.

## [0.1.0] - 2026-12-24

### Added

- Initial repository scaffolding, Apache-2.0 licensing (`LICENSE`), AI attribution addendum (`LICENSE-ADDENDUM.md`), sp00nz MIT notice (`LICENSE-MIT`), `NOTICE`, contributor rules (`AGENTS.md`, `CLAUDE.md`), CI workflow (`.github/workflows/ci.yml`), and zero-game-files repository hygiene suite (`tests/test_repo.py`).
- Pinned `pcrecomp` manifest (`data/toolkit.json` at `sp00nznet/pcrecomp` `0498c7f`), Italian 1.00 PC CD-ROM (`MIW1P2F0AAA2`) retail fingerprints for `MiB.exe` and its 8 RenderWare 2.1 companion DLLs (`data/known-builds.json`), and initial `MiB.exe` lift baseline (`4,875` functions / `95.5%` `.text`, `0` errors, `14/14` clean compiles, `393/419` exhaustive Unicorn leaf matches with `0` unexpected diffs).
- `230` verified symbols (`symbols/mib-it-1.00.csv`, including all `84` resolved `RWL21.DLL` ordinal thunks), full `WinMain`-to-first-frame boot trace, bring-up hazard notes, and RenderWare 2.1 multi-module lift feasibility receipts in `docs/bringup.md`.
