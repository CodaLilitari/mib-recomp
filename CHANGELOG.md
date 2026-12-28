# Changelog

## Unreleased

- Added a [desktop launcher](docs/launcher.md) for UK English and Italian 1.00 on Windows and Linux x64. It can use installed game files or import supported disc images. Each edition has its own settings and saves. Setup checks the menu before replacing a profile.
- Fixed the MinGW build's outdated save overlay check and added a UTF-8 manifest. The pinned toolkit now handles drive letters directly.

- Pinned the [PCRecomp integration commit](data/toolkit.json) and refreshed the [two edition baselines](docs/bringup.md#integration-checkpoint). Both Linux builds passed all seven smoke checks.
- Separate completed, differing and skipped comparisons. Check fixed sample counts, differing addresses and entries with no completed inputs. Added `--strict` and removed five obsolete exceptions.

- Added a [normal-player ending test](docs/campaign.md#check-the-ordinary-player) that carries a verified victory save into the FFmpeg player. Added Linux tests of the C input and picture bridge with synthetic data.

- Fixed Italian HUD and saved text when a full installation lacks the disc language marker and the process locale gives no preference. The campaign verifies every section against the selected language.
- Tested the missing-movie case in a separate install view even when the full game directory contains AVIs. Require an explicit missing-movies indication and no decoder opens.
- Bound catalogs, generated output and host startup to the selected binaries. Rebuilding after an edition change now invalidates stale inputs.
- Checked differential reports for duplicate, missing and malformed results and child failures. Scoped recorded exceptions to the verified editions.
- Added observed Agent X and J switches, stricter demo and credits checks, and explicit failure for unfinished scripts. Staggered save-dialog inputs after a missed click under load.
- Fixed case-sensitive Windows file discovery, interactive native DirectDraw cursor forwarding and relative Linux capture paths. Capture I/O failures now stop the run.
- Verified both editions with Linux scripted routes, Windows headless menu captures and deliberate cross-edition startup failures. Physical input still needs a hands-on check.
- Completed a 33-section automated campaign on UK and Italian retail 1.00. The optional x64 tester and stdio MCP support controlled input, observations, optional frames and verifiable progress. See the [replay and movie checks](docs/campaign.md).
- Added the MinGW-w64 media SDK path and isolated the Windows drive-path adaptation in the build directory. Both CMake builds can use external translations.
- Restored the last held picture intervals in the FFmpeg player. Tested all 88 movies on both discs combined, including skip and timeout handling.
- Added a UK baseline and checked the three secondary EXE entries that previously disappeared from the extended comparison. Faulting or timed-out CPU cases are counted separately for those entries.

## [0.3.0] - 2026-12-24

### Added

- **Windows 32-bit `native32` host & MinGW `win32hle` CMake target** (`src/runtime/mib_win32_native.c`, `build.cmd`, `CMakeLists.txt`):
  - Built `31/31` targets cleanly (`17s`, `0` warnings at `/W3`) on Windows 11 with MSVC 19.51 (`Hostx64\x86\cl.exe`, static CRT, `/BASE:0x60000000 /DYNAMICBASE:NO /NXCOMPAT /LARGEADDRESSAWARE /STACK:0x40000`, 16 MB worker thread) via `build.cmd`.
  - Live-booted on Windows 11 (`--headless --skip-movies --max-sec 8 --lang en`): `BOOT_RC=0`, `0` unresolved across `373` IAT slots (`RWL21.DLL` `4,770` + `RWDL8D21.DLL` `26,157` in-memory `.reloc` fixups), `82` flips (`85` presents), `25,253,500` indirect calls, and **`307,200 / 307,200` pixel parity (`0` diffs)** against Linux `win32hle` `docs/screenshots/01-main-menu.png`.
  - Supports automatic 3-module lifted RenderWare or `--native-rw` / `--exe-only`, built-in windowed/headless 8-bit `softdd` (`CreateDIBSection` + `StretchDIBits`) or `--native-ddraw`, private temporary `reg32` (`SETUP=4`/`3`), `--lang <auto|en|it|de|fr|ru>`, `--demo`, `--publisher`, `Program DLLs/` + `Shared DLLs/`, and case-insensitive path fallback.
  - Added `WIN32 AND MINGW` 64-bit `win32hle` target to `CMakeLists.txt` (`25/25` lifted C compilation verified with `x86_64-w64-mingw32-gcc`).
- **Stage 3 full 8-level verification, Save/Load round-trip & automated smoke suite** (`src/runtime/mib_host.c`, `tools/smoke_levels.py`):
  - Verified all 8 retail levels (`NewYork`, `HQ`, `Arctic`, `Amazon`, `Gallery`, `Frales`, `UnderGnd`, `Temple`), all playable agents (`AgentJ`/`AgentJNY`, `AgentK`, `AgentL` + secret dev `AgentX`), combat/weapon cycling (`2..8`, `HOME`, `ALT`), `CAPS LOCK` inventory, Options/Help, `CREDITS.AVI` FFmpeg playback, and isolated `--save-dir` `SAVES/Save0000.MiB` (`482,345` B) save/load round-trip across process restart.
  - Added stdlib-only `tools/smoke_levels.py` automated regression suite (**`7/7` PASS** in `87.93s`) and `--script` timed input/snapshot automation in `mib_host.c`.
- **Multi-edition & UK/EU English support** (`data/known-builds.json`, `tools/fingerprint_build.py`, `tools/catalog.py`, `run_lift.py`, `docs/editions.md`):
  - Fingerprinted and registered **`retail-en-1.00`** (UK/EU English Gremlin `1997-10-28`, SKU `MIW1P2A0AAA2`, `MIB.exe`, SHA-256 `165b799b...117aa7`, `4,868` EXE / `8,941` combined dispatch entries, `393/419` exhaustive Unicorn leaf matches with `0` unexpected diffs) and verified live English Main Menu + `HQ.MiB` (`SHOOTING GALLERY`) boot on Linux.
  - Added `tools/fingerprint_build.py` (`--show-strings`, `--json`, `--emit-known-build`), `MIBDEMO.EXE` + `Shared DLLs/` auto-discovery across pipeline and hosts, `--lang <auto|en|it|de|fr|ru>` `RT_STRING` LCID lookup (`--dump-strings`), `--publisher`, and `--demo` mode.
  - Authored [docs/editions.md](docs/editions.md) documenting both verified builds, the Oct 28/29/30 executable lineage & VA shift map, all 5 embedded `RT_STRING` LCIDs, `--lang` vs disc asset localization, and build contribution workflow.
- **Stage 5 Linux display comfort & SDL2 GameController** (`src/runtime/mib_host.c`):
  - Added `--scale <1..4>`, `--integer-scale`, `--scale-mode <sharp|smooth|crt|nearest|integer>`, `--aspect <4:3|stretch>`, `--bars <black|blur>`, and live `Alt+Enter`/`F11` fullscreen toggle preserved during AVI cutscenes.
  - Added live `WINMM` `joyGetNumDevs`/`joyGetDevCapsA`/`joyGetPos`/`joyGetPosEx` + edge-tracked SDL2 GameController keyboard action bridge (`--gamepad`/`--no-gamepad`, verified via `--test-gamepad` PASS).
- **Clean-room disc forensics & `671`-symbol recovery** (`docs/dev-leftovers.md`, `symbols/mib-it-1.00.csv`, `symbols/mib-en-1.00.csv`):
  - Authored [docs/dev-leftovers.md](docs/dev-leftovers.md) auditing `AgentX`, `733` plain-text scripts vs `32` compiled `v1.00.37` binaries, leftover retail `Data/MiBd.exe` & `Data/MiB.exe` (proving the single 5-instruction `RwSetTextureFrame` patch), `.RWX`/`.RWV`/`.RWH` 3D sources, `Audio/BBBBBB.wav` (`+3.44 dB` peak-normalized `28310100.wav` duplicate), `RWDL6DHW.DLL`'s CodeView NB09 overlay, and UK/EU English vs Italian cross-edition comparison.
  - Expanded [symbols/mib-it-1.00.csv](symbols/mib-it-1.00.csv) from `230` → **`671`** verified symbols (`+441`; `454` `func`, `98` `vtable`, `90` `thunk`, `29` `data`) via `Data/MiBd.exe` cross-matching and created matching `671`-symbol [symbols/mib-en-1.00.csv](symbols/mib-en-1.00.csv) (including all `28` MSVC linker-reordered `.rdata` vtables).
- **Curated 10-screenshot gallery** (`docs/screenshots/`): added 6 lossless 640×480 own-build captures (`05-mib-hq-agentk.png` through `10-mib-hq-en.png`, including UK/EU English Main Menu and MIB HQ Shooting Gallery).

### Changed

- Promoted `README.md` with a curated 6-image gameplay gallery (linking all 10 PNGs), dual-edition status, and Linux + Windows Quickstarts; marked Stages 1–5 complete in `ROADMAP.md`; documented every verified CLI flag, Stage 3/4/5 bring-up receipt, and 16-bit/hi-res RenderWare architectural evaluation in `docs/building.md` and `docs/bringup.md`.
- Expanded `tests/test_repo.py` and `.github/workflows/ci.yml` to validate both `retail-it-1.00` & `retail-en-1.00`, both `671`-symbol CSV maps, `src/runtime/mib_win32_native.c`, `build.cmd`, `tools/fingerprint_build.py`, `tools/smoke_levels.py`, all 10 `640×480` PNGs in `docs/screenshots/`, all `docs/*.md` links/anchors, and `py_compile` across every Python script.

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
