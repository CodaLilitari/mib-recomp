# Building

For guided x64 setup, follow the [launcher guide](launcher.md). The launcher can also register the x64 players built below.

This repository lifts `MiB.exe` (or `MIB.exe` / `MIBDEMO.EXE`), `RWL21.DLL`, and `RWDL8D21.DLL` to C and builds native playable executables on:

- **64-bit Linux** (`win32hle`, `HLE_BASED`) via `./build-linux.sh` or `CMake + Ninja`
- **32-bit Windows** (`native32`, MSVC x86) via `build.cmd` (`vswhere.exe` + `vcvarsall.bat amd64_x86` + `CMake + Ninja`)
- **64-bit Windows MinGW-w64** (`win32hle`, `HLE_BASED`) via `CMake + Ninja` (requires MinGW `SDL2` + `SDL2_ttf` dev packages)

The hosts use sp00nz's [PCRecomp](https://github.com/sp00nznet/pcrecomp) through our [integration fork](https://github.com/CodaLilitari/pcrecomp/tree/integration). Keep the toolchain external and use the exact [pinned revision](../data/toolkit.json).

## Prerequisites

- **Your own copy of *Men in Black: The Game* (1997, Windows PC CD-ROM).** Two Gremlin Interactive European retail discs are verified in [data/known-builds.json](../data/known-builds.json):
  - **`retail-en-1.00`**: UK/EU English (`MIW1P2A0AAA2`, `setup.lid = 0009`, `MIB.exe` `1997-10-28 17:49:39 UTC`, `498,688` B, SHA-256 `165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7`)
  - **`retail-it-1.00`**: Italian (`MIW1P2F0AAA2`, `setup.lid = 0010`, `MiB.exe` `1997-10-30 16:23:59 UTC`, `499,200` B, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`)
  - Other regional PC releases (US SouthPeak Interactive, DE, FR, RU) and `MIBDEMO.EXE` can be inspected with `tools/fingerprint_build.py` and lifted with `run_lift.py --any-build` — see [docs/editions.md](editions.md).
- **Python 3.10 or newer** with `capstone` and `pefile`:
  ```sh
  python3 -m pip install -r requirements.txt
  ```
- **For `tools/check_lift.py` (dual-arch compile check + Unicorn differential tests)**:
  - `unicorn` (`python3 -m pip install unicorn`)
  - 32-bit-capable GCC (`gcc -m32`) and 64-bit GCC:
    ```sh
    sudo apt install gcc gcc-multilib libc6-dev-i386
    ```
    *(Only the C compiler is required; lifted code and `pcrecomp`'s `win32hle` runtime are pure C.)*
- **For building the native Linux host (`./build-linux.sh` or `CMake`)**:
  - Required: `pkg-config`, `libsdl2-dev`, `libsdl2-ttf-dev` (plus `cmake` and `ninja-build` for the CMake build).
  - Optional (recommended, auto-detected for real MS Video 1 AVI cutscene playback): `libavcodec-dev`, `libavformat-dev`, `libavutil-dev`, `libswscale-dev`, `libswresample-dev`:
    ```sh
    sudo apt install pkg-config libsdl2-dev libsdl2-ttf-dev \
      libavcodec-dev libavformat-dev libavutil-dev libswscale-dev libswresample-dev \
      cmake ninja-build
    ```
- **For building the Windows 32-bit `native32` host (`build.cmd`)**:
  - Visual Studio 2022/2026 (or Visual Studio Build Tools) with **C++ x86/x64 build tools** (`Microsoft.VisualStudio.Component.VC.Tools.x86.x64`), `cmake`, and `ninja`. `build.cmd` automatically selects the 64-bit-hosted x86 cross compiler (`vcvarsall.bat amd64_x86`) so 400-function lifted C chunks never hit 32-bit `cl.exe` heap exhaustion (`C1002`).
- **`pcrecomp`** cloned beside this repository (`../pcrecomp`), or anywhere else with `PCRECOMP` pointing to it. Check out the exact commit pinned in [data/toolkit.json](../data/toolkit.json):
  ```sh
  git clone --branch integration https://github.com/CodaLilitari/pcrecomp ../pcrecomp
  git -C ../pcrecomp checkout 1e52b912c765e875af082d49f9aef6f91f95cbce
  ```

## Preparing the `game/` folder

Copy your legally obtained retail installation (Maximum Install plus the RenderWare 2.1 DLLs) into `game/` inside this repository (or keep it anywhere on disk and pass `--game-dir <path>` / `MIB_GAME_DIR=<path>`). On both verified retail CD-ROMs, InstallShield 5's `data1.cab` is pure external-file metadata — every game file exists uncompressed on the disc:

```text
game/MiB.exe          (or MIB.exe / MIBDEMO.EXE; case-insensitive)
game/MIB.bin
game/MIB.ini
game/MiB.pal
game/RWL21.DLL        (or inside Program DLLs/ [IT] or Shared DLLs/ [EN])
game/RWDL8D21.DLL     (2.1.06 FCS 8-bit DirectDraw software rasterizer)
game/Art/
game/Audio/
game/Data/
game/Movies/          (optional here; otherwise pass --cd-dir /path/to/disc at runtime)
game/SAVES/
```

The lift pipeline (`tools/catalog.py`, `run_lift.py`, `tools/fingerprint_build.py`) and both hosts (`src/runtime/mib_host.c`, `src/runtime/mib_win32_native.c`) locate `MiB.exe` / `MIBDEMO.EXE`, `RWL21.DLL`, and `RWDL8D21.DLL` case-insensitively in `<game-dir>/`, `<game-dir>/Program DLLs/`, or `<game-dir>/Shared DLLs/`. Both hosts relocate `RWL21.DLL` (`0x10400000`) and `RWDL8D21.DLL` (`0x11000000`) in memory using their intact PE `.reloc` sections, so neither host depends on `work/rebased/` at runtime. Never commit anything inside `game/`.

## Step 0 (Optional): Fingerprinting your build

Inspect your installation or extracted disc with `tools/fingerprint_build.py` (also honors `$MIB_GAME_DIR`):

```sh
python3 tools/fingerprint_build.py --game-dir ./game
```

| Flag | Effect |
| --- | --- |
| `--game-dir <dir>` | Installed game or disc directory (default: `$MIB_GAME_DIR`, `dirname(--exe)`, or `./game`) |
| `--exe <path>` | Inspect a specific `MiB.exe` or `MIBDEMO.EXE` directly |
| `--known-builds <path>` | Path to `known-builds.json` (default: `data/known-builds.json`) |
| `--show-strings` | Dump all embedded `RT_STRING` IDs that vary across the 5 LCIDs |
| `--emit-known-build` | Print only a clean JSON snippet ready for `data/known-builds.json` |
| `--json` | Emit the complete structured fingerprint report as JSON |

## Step 1: 3-module catalog, lift, and verification

Set `PCRECOMP` if your `pcrecomp` clone is not at `../pcrecomp`:

```sh
export PCRECOMP=/path/to/pcrecomp
```

Run the 3-module pipeline from the repository root (on Windows use `py -3`):

```sh
python3 tools/catalog.py --game-dir ./game                     # -> work/{mib,rwl21,rwdl8d21}.functions.json
python3 run_lift.py --game-dir ./game                          # -> src/recomp/gen/{mib,rwl21,rwdl8d21}/ + dispatch (~17s)
python3 tools/check_lift.py --game-dir ./game --check-baseline # 25/25 flat32 + 25/25 based64 + Unicorn difftest
```

Run the catalog, lift and checker in order after upgrading or switching editions. The first scan rebuilds legacy caches. Each module receipt binds the source digest, load address, toolkit revision, scanner files and seed mode to both cached products. The lift verifies those receipts, records generated file hashes and writes `mib_build.h`. Both hosts check the installed executable and active lifted DLLs before running. Rebuild the host after changing the lift. Use separate external build trees when retaining multiple editions.

The checker requires one result per requested address, consistent vector counts and the expected child exit status. Reference faults and hangs are counted as skipped inputs. A partial match has at least one completed comparison and no differences. Functions without completed inputs are listed separately. A wholly skipped batch fails. Use `--strict` to fail on any skipped input. The [edition map](../data/baseline.json) scopes exceptions to the verified executable and module. Known differences still count as differences.

Use `--check-baseline` with either verified retail edition. With seed 7 and 50 cases the checker also compares the default sample and the full EXE sweep, including the addresses with differences or no completed inputs. Add `--count 418` for all eligible EXE entries plus the usual 40 per DLL. Custom samples still check the lift counters and report unexpected differences. [Secondary entries](bringup.md#secondary-entries) with skipped CPU vectors have limited coverage.

### Pipeline CLI flags

All three pipeline scripts honor `$PCRECOMP` and `$MIB_GAME_DIR`.

| Script | Flags |
| --- | --- |
| `tools/catalog.py` | `--game-dir <dir>`, `--exe <path>`, `--modules <mib,rwl21,rwdl8d21\|all>` (default `all`), `--exe-only` (shorthand for `--modules mib`), `--force` (rebuild rebased PEs & catalogs), `--padded-seeds` (force padded-pointer seeds on `MiB.exe`) |
| `run_lift.py` | `--game-dir <dir>`, `--exe <path>`, `--modules <list\|all>` (default `all`), `--exe-only`, `--any-build` (bypass `data/known-builds.json` SHA-256 check), `--split <N>` (functions per `.c` chunk, default `400`) |
| `tools/check_lift.py` | `--game-dir <dir>`, `--exe <path>`, `--modules <list\|all>`, `--exe-only`, `--arch {flat32,based64,both}` (default `both`), `--cc <compiler>` (default `gcc`), `--count <N>` (default `60` for `MiB.exe`), `--dll-count <N>` (default `40` per DLL), `--cases <N>` (default `50`), `--seed <N>` (default `7`), `--skip-difftest`, `--strict`, `--check-baseline` |

Both verified editions compiled 25 of 25 units in each memory model. The default sample per edition had 3,309 matching inputs, 57 differing inputs and 3,634 skipped inputs. See [measurements and limitations](bringup.md#3-module-lift-compile-and-differential-verification). A baseline match means the measured counts and address lists agree with the recorded sample.

## Step 2A: Building on Linux (`win32hle`, 64-bit)

### Option 1: `./build-linux.sh`

```sh
./build-linux.sh
```

Environment overrides supported by `build-linux.sh`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PCRECOMP` | `../pcrecomp` | Path to pinned `pcrecomp` checkout |
| `GEN_DIR` | `./src/recomp/gen` | Directory containing lifted C output from `run_lift.py` |
| `BUILD_DIR` | `./build-linux` | Output build directory (`$BUILD_DIR/mib-recomp`) |
| `CC` | `gcc` | C compiler |
| `LIFT_OPT` | `-O1` | Optimization flag for lifted chunks (`-fwrapv` always enabled; use `-O0` for ~8s fast rebuilds) |
| `HOST_OPT` | `-O2` | Optimization flag for `win32hle` and `src/runtime/` |
| `WITH_FFMPEG` | `auto` | `auto`, `1`/`on` (require FFmpeg AVI playback), or `0`/`off` (skip-only fallback) |
| `JOBS` | `$(nproc)` | Parallel compile jobs |

### Option 2: CMake + Ninja

```sh
cmake -S . -B build-cmake -G Ninja -DPCRECOMP=../pcrecomp
cmake --build build-cmake -j
```

CMake options on Linux:

| Option | Default | Purpose |
| --- | --- | --- |
| `-DPCRECOMP=<path>` | `../pcrecomp` | Path to the pinned PCRecomp checkout |
| `-DCMAKE_BUILD_TYPE=<type>` | `RelWithDebInfo` | CMake build configuration |
| `-DMIB_WITH_FFMPEG=ON\|OFF` | `ON` | Auto-detect FFmpeg dev packages for MS Video 1 AVI cutscene playback |
| `-DPCRECOMP_GEN_OPT=ON\|OFF` | `OFF` | Enable optimization of generated lifted C inside `pcrecomp_gen.cmake` |

## Step 2B: Building on Windows

### Option 1: Windows 32-bit `native32` (MSVC x86 via `build.cmd`)

Run from a standard Windows `cmd.exe` prompt inside the repository root (after generating `src/recomp/gen/` via `tools\catalog.py` and `run_lift.py`):

```bat
build.cmd
```

`build.cmd` locates Visual Studio via `vswhere.exe`, initializes `vcvarsall.bat amd64_x86` (64-bit host, 32-bit x86 target), configures `CMakeLists.txt` with Ninja, and links `build-win32\mib-recomp.exe` with the static CRT (`/MT`) and `/BASE:0x60000000 /FIXED:NO /DYNAMICBASE:NO /NXCOMPAT /LARGEADDRESSAWARE /STACK:0x40000 /MANIFESTUAC:NO`.

Environment overrides & CMake options for `build.cmd`:

| Variable / Option | Default | Purpose |
| --- | --- | --- |
| `PCRECOMP` | `../pcrecomp` | Path to pinned `pcrecomp` checkout (forwarded as `-DPCRECOMP=%PCRECOMP%`) |
| `BUILD_DIR` | `build-win32` | Output build directory (`%BUILD_DIR%\mib-recomp.exe`) |
| `BUILD_TYPE` | `RelWithDebInfo` | Passed as `-DCMAKE_BUILD_TYPE=%BUILD_TYPE%` |
| `CMAKE_ARGS` | *(empty)* | Extra CMake configure flags (e.g. `-DMIB_TRACE=ON` to enable `RECOMP_TRACE=1` ring buffer, or `-DPCRECOMP_GEN_OPT=ON`) |
| `build.cmd <args>` | *(empty)* | Any trailing CLI arguments are passed to `cmake --build "%BUILD_DIR%"` |

### Option 2: Windows 64-bit `win32hle` (MinGW-w64 + SDL2)

The x64 MinGW-w64 target uses the same `win32hle` runtime as Linux. Use SDL2 and SDL2_ttf development libraries with `pkg-config`, or pass `-DMIB_MEDIA_SDK=...` pointing to a directory with `sdl`, `fonts` and `ffmpeg` subfolders. Each contains `include`, `lib` and `bin` for its package. Disable FFmpeg explicitly with `-DMIB_WITH_FFMPEG=OFF` when omitting it. Make the matching runtime DLLs available on `PATH`. The pinned toolkit handles Windows drive prefixes directly. CMake checks the save overlay source and builds a UTF-8 manifest with windres. Keep MinGW gcc on PATH.

```sh
cmake -S . -B build-win64 -G Ninja -DPCRECOMP=../pcrecomp
cmake --build build-win64 -j
```

### Local automation on Linux and Windows x64

Use `-DMIB_GEN_DIR=...` to point CMake at a specific edition's external `src/recomp/gen` directory. The [campaign guide](campaign.md) explains the optional `MIB_CAMPAIGN` build, how to control it over stdio, and how to verify all 33 sections. Regular builds exclude the test clock and protocol.

## Step 3A: Running on Linux (`build-linux/mib-recomp`)

Interactive windowed play (keeping `--game-dir` read-only with `--save-dir`):

```sh
./build-linux/mib-recomp --game-dir ./game --save-dir ./saves
```

If `Movies/` remains on your extracted disc rather than inside `./game`:

```sh
./build-linux/mib-recomp --game-dir ./game --cd-dir /path/to/mib-disc --save-dir ./saves --lang en
```

### Linux environment variables

| Variable | Effect |
| --- | --- |
| `MIB_GAME_DIR` | Default for `--game-dir` when omitted (otherwise `./game`) |
| `MIB_CD_DIR` | Default for `--cd-dir` when omitted (otherwise same as `--game-dir`) |
| `LC_ALL`, `LC_MESSAGES`, `LANG` | Consulted first when `--lang auto` (falls back to `setup.lid`, then `en` / `0x0409`) |
| `SDL_VIDEODRIVER` | Setting `SDL_VIDEODRIVER=dummy` automatically enables `--headless` |
| `SDL_AUDIODRIVER` | Set `SDL_AUDIODRIVER=dummy` alongside `SDL_VIDEODRIVER=dummy` for headless CI/smoke runs |

### Linux CLI options (`src/runtime/mib_host.c`)

#### Game & edition

| Flag | Effect |
| --- | --- |
| `--game-dir <dir>` | Installed game directory (default: `$MIB_GAME_DIR` or `./game`) |
| `--cd-dir <dir>` | Optional disc / `Movies/` directory mapped to `D:\` (default: same as `--game-dir`) |
| `--save-dir <dir>` | Writable overlay directory for `SAVES/` and `MIB.ini` (keeps `--game-dir` read-only) |
| `--lang <auto\|en\|it\|de\|fr\|ru>` | Runtime `RT_STRING` language LCID (`auto` default; full names `english`/`italian`/`german`/`french`/`russian` also accepted) |
| `--publisher <name>` | Override `HKLM` `PUBLISHER` registry key (auto-detected from `DATA.TAG` / `README.TXT` by default) |
| `--demo` | Force `MIBDEMO.EXE` mode (`"Men in Black Demo"` registry + engine `g_Flags \|= 0x1000` CD bypass) |
| `--skip-movies` | Skip AVI cutscenes immediately |
| `--max-movie-sec <N>` | Cap each AVI cutscene to `N` seconds (useful for automated tests) |

#### Display & controls

| Flag | Effect |
| --- | --- |
| `--fullscreen` | Start in fullscreen mode (`Alt+Enter` or `F11` toggles live, including during AVI cutscenes) |
| `--scale <1..4>` | Initial windowed integer scale factor (default: `2` → `1280×960`, clamped to desktop) |
| `--integer-scale` | Restrict scaling to crisp integer multiples |
| `--scale-mode <mode>` | Scaling filter: `sharp`, `smooth`, `crt`, `nearest`, or `integer` (default: `sharp`; `F12` cycles live) |
| `--aspect <4:3\|stretch>` | Display aspect ratio (default: `4:3`) |
| `--bars <black\|blur>` | Pillarbox style in `4:3` mode (default: `black`) |
| `--gamepad` / `--no-gamepad` | Enable/disable SDL2 GameController + `WINMM` `joyGet*` bridge (default: enabled) |

#### Testing & diagnostics

| Flag | Effect |
| --- | --- |
| `--headless` | Run without opening an SDL2 window |
| `--auto-play` | Run built-in Main Menu → New Game → Level 1 walk sequence |
| `--script <file>` | Run timed input/snapshot script (`move`, `click`, `keydown`, `keyup`, `tap`, `type`, `snap`, `quit`) |
| `--capture-dir <dir>` | Save rendered 640×480 frames as P6 PPMs |
| `--max-sec <N>` | Stop after the given seconds. A script timeout exits with status 124. Timed observations without a script exit normally. |
| `--dump-strings` | Print localized `RT_STRING` entries for `--lang` and exit |
| `--test-gamepad` | Run headless `WINMM` joystick & keyboard bridge self-test and exit |
| `--trace` | Enable verbose `win32hle` Win32 API trace |
| `-h`, `--help` | Show CLI usage |

## Step 3B: Running on Windows (`build-win32\mib-recomp.exe`)

```bat
build-win32\mib-recomp.exe --game-dir game --cd-dir D:\ --lang en
```

### Windows environment variables

| Variable | Effect |
| --- | --- |
| `MIB_GAME_DIR` | Default for `--game-dir` when omitted (otherwise `game`) |
| `MIB_CD_DIR` | Default for `--cd-dir` when omitted (otherwise same as `--game-dir`) |
| `PCRECOMP_MUTE` | Set automatically to `1` under `--headless` unless already set |
| `__COMPAT_LAYER` | With `--native-ddraw`, `native32_require_color_depth(8)` relaunches with `256COLOR` unless `--no-compat-color` is passed |

### Windows CLI options (`src/runtime/mib_win32_native.c`)

| Flag | Effect |
| --- | --- |
| `--game-dir <dir>` | Installed Men in Black directory (default: `%MIB_GAME_DIR%` or `.\game`) |
| `--cd-dir <dir>` | Optional disc / `Movies\` directory for `CDROM` (default: same as `--game-dir`) |
| `--exe <path>` | Override path to `MiB.exe` / `MIBDEMO.EXE` |
| `--lang <auto\|en\|it\|de\|fr\|ru>` | Select `RT_STRING` language table (also accepts numeric LCID, e.g. `0x0409`; default: `auto`) |
| `--publisher <name>` | Registry `PUBLISHER` key (default: `Gremlin Interactive`) |
| `--reg <file.reg>` | Use an explicit `REGEDIT4` file instead of the auto-generated temporary private registry |
| `--demo` | Report `MIBDEMO.EXE` basename to `GetModuleFileNameA` (activates engine's built-in demo / no-CD mode) |
| `--skip-movies` | Skip AVI cutscenes immediately |
| `--native-rw` | Load native `RWL21.DLL` / `RWDL*.DLL` even when the 3-module lift is linked |
| `--native-ddraw` | Forward `DirectDrawCreate` to system `ddraw.dll` instead of built-in 8-bit `softdd` |
| `--no-compat-color` | With `--native-ddraw`, skip `__COMPAT_LAYER=256COLOR` relaunch |
| `--headless` | Run on an offscreen Win32 desktop (`native32_headless`) |
| `--capture-dir <dir>` | Save distinct rendered 640×480 frames as P6 PPMs (`softdd` mode) |
| `--dry-run` | Map PEs, bind IATs, verify dispatch & `LoadStringA`, then exit `0` |
| `--max-sec <N>` | Clean watchdog exit after `N` seconds |
| `--native-trace` | Log every native Win32 API call |
| `--callbacks` | Log every Windows → guest callback |
| `-h`, `--help` | Show CLI usage (plus `recomp_trace` flags when built with `-DMIB_TRACE=ON`) |

## Step 4: Automated multi-level regression suite (`tools/smoke_levels.py`)

Run the stdlib-only 7-check regression suite on Linux or MinGW-w64 (verifies `--test-gamepad`, `--lang en` vs `--lang it`, scripted warps through eight levels and observed K, L, X and J switches, combat/inventory/Options/Help, isolated `--save-dir` `Save0000.MiB` save/load round-trip, `--demo` missing-Movies boot, and FFmpeg `CREDITS.AVI` playback):

```sh
python3 tools/smoke_levels.py --game-dir ./game --cd-dir /path/to/mib-disc
```

The harness checks for normal script completion. Each tested switch needs a configuration read and a change in the captured frame. The suite makes no independent JNY claim. The demo-mode check requires the retail host to open New York. When testing movies, each open must have its own close with decoded frames, including credits. Relative capture paths use the launch directory.

Honors `$MIB_GAME_DIR` and `$MIB_CD_DIR`, and sets `SDL_VIDEODRIVER=dummy` + `SDL_AUDIODRIVER=dummy` automatically.

| Flag | Effect |
| --- | --- |
| `--game-dir <dir>` | Path to installed Men in Black game directory (required, or `$MIB_GAME_DIR`) |
| `--cd-dir <dir>` | Optional path to extracted disc / `Movies/` directory (or `$MIB_CD_DIR`) |
| `--bin <path>` | Path to compiled `mib-recomp` binary (default: `build-linux/mib-recomp`) |
| `--lang {en,it,de,fr,ru}` | Runtime `RT_STRING` language to verify in gameplay runs (default: `en`) |
| `--out-dir <dir>` | Keep logs and PPM captures in `<dir>` instead of a temporary directory |
| `--json <path>` | Write structured JSON telemetry report to `<path>` |
| `--skip-avi` | Skip the FFmpeg AVI & `CREDITS.AVI` cutscene check |

## Pre-commit repository hygiene checks

All generated files (`work/`, `src/recomp/`, `build-linux/`, `build-cmake/`, `build-win32/`, `build-win64/`, `frames/`) are ignored by Git. Before every commit or push, run:

```sh
python3 -B -m py_compile run_lift.py tools/catalog.py tools/check_lift.py tools/fingerprint_build.py tools/smoke_levels.py tests/test_repo.py
bash -n build-linux.sh
python3 -B -m unittest discover -s tests -v
python3 "${PCRECOMP:-../pcrecomp}/tools/audit_repo.py" .
```

## Platform notes

- **Linux / WSL2**:
  - The native host targets 64-bit `HLE_BASED` (`-DRECOMP_MEM_BASE=0x100000000000ull`), enabling both SDL2 + `SDL2_ttf` and 64-bit FFmpeg (`libav*`) on standard Ubuntu/Debian/WSL2 installs.
  - `gcc -m32` (`gcc-multilib`) is only needed for `tools/check_lift.py`'s `flat32` compile verification and Unicorn `difftest.py`.
  - If `clang-cl` is installed on Linux without Windows SDK headers, pass `RECOMP_CC=gcc` when running `pcrecomp`'s own C compiler selftests.
- **Windows**:
  - `build.cmd` builds a self-contained static-CRT 32-bit x86 `mib-recomp.exe` with zero external VC++ redistributable dependencies.
  - Default `softdd` mode runs windowed at 640×480 on modern Windows 10/11 desktops without forcing a 256-color display mode switch; `--native-ddraw` opts into real `ddraw.dll`.
  - If `--game-dir` sits on a case-sensitive volume (such as NTFS case-sensitive folders or WSL2 `\\wsl.localhost\`), `mib_win32_native.c`'s `CreateFileA` and `LoadImageA` shims automatically resolve asset paths case-insensitively.
