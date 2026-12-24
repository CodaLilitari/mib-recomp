# Building

This repository lifts `MiB.exe`, `RWL21.DLL`, and `RWDL8D21.DLL` to C and builds a native **64-bit Linux** playable executable (`build-linux/mib-recomp` or `build-cmake/mib-recomp`) using sp00nz's unmodified `pcrecomp` `win32hle` runtime. See [ROADMAP.md](../ROADMAP.md) for the planned Windows 32-bit `native32` target.

## Prerequisites

- **Your own copy of *Men in Black: The Game* (1997, Windows PC CD-ROM).** The first verified build is the Italian 1.00 PC CD-ROM (`MIW1P2F0AAA2`, Gremlin Interactive, `MiB.exe` dated `1997-10-30 16:23:59 UTC`). Other regional Windows releases (US SouthPeak, DE, FR, RU) can be lifted with `--any-build` and registered in [data/known-builds.json](../data/known-builds.json).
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
- **`pcrecomp`** cloned beside this repository (`../pcrecomp`), or anywhere else with `PCRECOMP` pointing to it. Checkout the exact commit pinned in [data/toolkit.json](../data/toolkit.json):
  ```sh
  git clone https://github.com/sp00nznet/pcrecomp ../pcrecomp
  git -C ../pcrecomp checkout 0498c7fa5c2ddfbdca7243185c75f9be851d62bd
  ```

## Preparing the `game/` folder

Copy your legally obtained retail installation (Maximum Install plus the RenderWare 2.1 DLLs) into `game/` inside this repository (or keep it anywhere on disk and pass `--game-dir <path>` / `MIB_GAME_DIR=<path>`). On the retail CD-ROM, InstallShield 5's `data1.cab` is pure external-file metadata — every game file exists uncompressed on the disc:

```text
game/MiB.exe          SHA-256 d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731
game/MIB.bin
game/MIB.ini
game/MiB.pal
game/RWL21.DLL        (or inside game/Program DLLs/; located case-insensitively)
game/RWDL8D21.DLL     (2.1.06 FCS 8-bit DirectDraw software rasterizer)
game/Art/
game/Audio/
game/Data/
game/Movies/          (optional here; otherwise pass --cd-dir /path/to/disc at runtime)
game/SAVES/
```

Both the lift pipeline and the Linux host locate `MiB.exe`, `RWL21.DLL`, and `RWDL8D21.DLL` case-insensitively in `<game-dir>/` or `<game-dir>/Program DLLs/`. At runtime, `mib-recomp` relocates `RWL21.DLL` (`0x10400000`) and `RWDL8D21.DLL` (`0x11000000`) in memory using their intact PE `.reloc` sections, so it never depends on `work/rebased/`. Never commit anything inside `game/`.

## Step 1: 3-module catalog, lift, and verification

Set `PCRECOMP` if your `pcrecomp` clone is not at `../pcrecomp`:

```sh
export PCRECOMP=/path/to/pcrecomp
```

Run the 3-module pipeline from the repository root:

```sh
python3 tools/catalog.py --game-dir ./game                     # -> work/{mib,rwl21,rwdl8d21}.functions.json (8,948 funcs)
python3 run_lift.py --game-dir ./game                          # -> src/recomp/gen/{mib,rwl21,rwdl8d21}/ + dispatch (~17s)
python3 tools/check_lift.py --game-dir ./game --check-baseline # compiles 25/25 flat32 + 25/25 based64 + 3-module Unicorn difftest
```

Pipeline CLI flags:

- `--game-dir <dir>`: retail install root (defaults to `$MIB_GAME_DIR`, `dirname(--exe)`, or `./game`).
- `--exe <path>`: override the path to `MiB.exe`.
- `--modules <list>`: comma-separated subset of `mib,rwl21,rwdl8d21` or `all` (default: `all`).
- `--exe-only`: shorthand for `--modules mib` (single-EXE lift without RenderWare DLLs).
- `--any-build` (`run_lift.py`): bypass the SHA-256 check against [data/known-builds.json](../data/known-builds.json) for other regional builds.
- `--force` / `--padded-seeds` (`tools/catalog.py`): force regeneration or force padded-pointer seeding even when `.reloc` is intact.
- `--arch {flat32,based64,both}` (default `both`), `--count <N>` (default `60` for `MiB.exe`), `--dll-count <N>` (default `40` per DLL), `--cases <N>` (default `50`), `--seed <N>` (default `7`), `--skip-difftest`, `--check-baseline` (`tools/check_lift.py`).

On the verified Italian 1.00 build, `tools/check_lift.py --check-baseline` compiles `25 of 25` files cleanly in both `flat32` and `based64`, matches `59/60` (`mib`), `36/40` (`rwl21`), and `38/40` (`rwdl8d21`) with `0` unexpected diffs, and prints `[baseline] matches`.

## Step 2: Building the native Linux host

### Option A: `./build-linux.sh`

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

### Option B: CMake + Ninja

```sh
cmake -S . -B build-cmake -G Ninja -DPCRECOMP=../pcrecomp
cmake --build build-cmake -j
```

Pass `-DMIB_WITH_FFMPEG=OFF` to disable FFmpeg detection, or `-DPCRECOMP_GEN_OPT=ON` to optimize generated C through `pcrecomp_gen.cmake`.

## Step 3: Running `mib-recomp`

Interactive windowed play:

```sh
./build-linux/mib-recomp --game-dir ./game
```

If `Movies/` remains on your disc extract rather than inside `./game`:

```sh
./build-linux/mib-recomp --game-dir ./game --cd-dir /path/to/mib-disc
```

Runtime CLI options (also honors `$MIB_GAME_DIR` and `$MIB_CD_DIR`):

| Flag | Effect |
| --- | --- |
| `--game-dir <dir>` | Installed game directory (default: `$MIB_GAME_DIR` or `./game`) |
| `--cd-dir <dir>` | Optional disc / `Movies/` directory mapped to `D:\` (default: same as `--game-dir`) |
| `--skip-movies` | Skip AVI cutscenes immediately |
| `--max-movie-sec <N>` | Cap each AVI cutscene to `N` seconds (useful for automated tests) |
| `--fullscreen` | Start in fullscreen mode (`F11` toggles) |
| `--headless` | Run without opening an SDL2 window (also triggered when `SDL_VIDEODRIVER=dummy`) |
| `--auto-play` | Run scripted Main Menu → `NUOVA PARTITA` → Level 1 New York walking sequence |
| `--max-sec <N>` | Clean watchdog exit after `N` seconds |
| `--capture-dir <dir>` | Save distinct rendered 640×480 frames as PPMs |
| `--trace` | Enable verbose `win32hle` Win32 API trace |
| `-h`, `--help` | Show CLI usage |

Deterministic headless smoke test (runs with zero display/audio hardware):

```sh
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
  ./build-linux/mib-recomp --game-dir ./game --skip-movies --auto-play --max-sec 16 --capture-dir ./frames
```

## Pre-commit repository hygiene checks

All generated files (`work/`, `src/recomp/`, `build-linux/`, `build-cmake/`, `frames/`) are ignored by Git. Before every commit or push, run:

```sh
bash -n build-linux.sh
python3 -B -m unittest discover -s tests -v
python3 "${PCRECOMP:-../pcrecomp}/tools/audit_repo.py" .
```

## Platform notes (Linux / WSL2 and Windows)

- **Linux / WSL2**:
  - The native host targets 64-bit `HLE_BASED` (`-DRECOMP_MEM_BASE=0x100000000000ull`), which enables both SDL2 + `SDL2_ttf` and 64-bit FFmpeg (`libav*`) on standard Ubuntu/Debian/WSL2 installs.
  - `gcc -m32` (`gcc-multilib`) is only needed for `tools/check_lift.py`'s `flat32` compile verification and Unicorn `difftest.py`.
  - If `clang-cl` is installed on Linux without Windows SDK headers, pass `RECOMP_CC=gcc` when running `pcrecomp`'s own C compiler selftests.
- **Windows (Milestone C `native32` target)**:
  - The Python lift pipeline (`tools/catalog.py` + `run_lift.py`) runs identically under Python 3.10+ on Windows.
  - Native 32-bit Windows MSVC x86 host support (`${PCRECOMP}/runtime/native32/` via `CMakeLists.txt`) is scaffolded and planned for Milestone C.
