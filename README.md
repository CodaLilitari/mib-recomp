# Men in Black: The Game — Static Recompilation

Static recompilation of the **Windows PC version** of *Men in Black: The Game* (Gigawatt Studios / Gremlin Interactive / SouthPeak Interactive, 1997) from its shipping 32-bit binaries (`MiB.exe` + Criterion RenderWare 2.1 `RWL21.DLL` + `RWDL8D21.DLL`) to C, running natively on **64-bit Linux** via sp00nz's unmodified [pcrecomp](https://github.com/sp00nznet/pcrecomp) (`0498c7f`) `win32hle` runtime. This is an independent project, not affiliated with or endorsed by sp00nz or the original copyright holders.

> [!NOTE]
> **Playable on Linux (`win32hle`, 64-bit `HLE_BASED`).** All three core binaries lift with `0` errors and `0` unimplemented instructions (`8,948` dispatch entries), compile with `0` warnings via `./build-linux.sh` or `CMake + Ninja`, decode real MS Video 1 (`MSVC`) AVI cutscenes via optional FFmpeg, mix DirectSound + WinMM PCM audio, and run full-color 640×480 RenderWare 2.1 3D gameplay from the Main Menu into playable Level 1 (New York) with live keyboard movement. Full 8-level playthrough verification and the Windows 32-bit `native32` host are next — see [ROADMAP.md](ROADMAP.md).

## Screenshots

Captured directly from our native 64-bit Linux `build-linux/mib-recomp` binary (Italian 1.00 PC CD-ROM, 640×480):

| Main Menu (`9000.bin`) | Animated Loading Screen |
| --- | --- |
| ![Main menu rendered by mib-recomp on Linux](docs/screenshots/01-main-menu.png) | ![Animated Italian loading screen rendered by mib-recomp](docs/screenshots/02-loading-screen.png) |

| Level 1: New York (3D RenderWare 2.1 Spawn) | Level 1: New York (Live Keyboard Walking) |
| --- | --- |
| ![Level 1 New York 3D character and elevator](docs/screenshots/03-level1-newyork-3d.png) | ![Officer James walking down New York corridor in 3D](docs/screenshots/04-level1-newyork-walking.png) |

## Status

| Stage | Measured receipt (Italian 1.00 PC CD-ROM, `MIW1P2F0AAA2`) |
| --- | --- |
| Retail binaries | `MiB.exe` (`1997-10-30 16:23:59 UTC`, `499,200` B, SHA-256 `d13a6f64...6e9731`, MSVC 4.20 static `LIBCMT`, intact `.reloc`, no DRM) + `RWL21.DLL` (`2.1.06 FCS`) + `RWDL8D21.DLL` (`2.1.06 FCS`). Fingerprinted in [data/known-builds.json](data/known-builds.json) (`--any-build` overrides). |
| 3-module catalog & lift | `MiB.exe` (`0x00400000`, `4,875` funcs, `95.5%`) + `RWL21.DLL` (`0x10400000`, `2,304` funcs, `95.5%`) + `RWDL8D21.DLL` (`0x11000000`, `1,769` funcs, `97.6%`) = **`8,948` unique dispatch entries** (`5,428` bodies + `3,520` alias stubs), **`0` lift errors**, **`0` unimplemented instructions**, `24` chunks + `recomp_dispatch.c` (`921,019` lines in `16.7s`). |
| Dual-arch compile check | **`25 / 25`** generated C units compile cleanly in both `flat32` (`gcc -m32`, `-DRECOMP_FLAT_MEMORY`) and `based64` (`gcc`, `-DRECOMP_MEM_BASE=0x100000000000ull`). |
| Unicorn differential test | Default 3-module sweep (`seed 7`, `50` cases/fn): `mib` **`59 / 60`** (`1` known), `rwl21` **`36 / 40`** (`4` known CRT), `rwdl8d21` **`38 / 40`** (`2` known), **`0` unexpected diffs**. Exhaustive `mib` sweep (`419` leaves): **`393 / 419`** exact match, `23` documented CRT/harness diffs (`0` unexpected, `0` lifter bugs) ([bring-up](docs/bringup.md#3-module-lift-compile-and-differential-verification)). |
| Native Linux host (`win32hle`) | **Playable (64-bit `HLE_BASED`)** with zero modifications to `sp00nznet/pcrecomp`: compiles with **`0` warnings** via `./build-linux.sh` (`LIFT_OPT=-O1` default `14 MB`, `-O0` `27 MB`, `WITH_FFMPEG=0` `27 MB`) and `CMake + Ninja` (`56/56` targets, `0` warnings). Relocates `RWL21.DLL` and `RWDL8D21.DLL` in memory via PE `.reloc`, binds all `373` imports (`0` unresolved). |
| Video, audio & gameplay | Decodes real `320×240` MS Video 1 (`MSVC`) + `22050Hz` PCM AVI cutscenes (`PUB.AVI`, `TDL.AVI`, `GIGAWATT.AVI`, `NY_IJ.AVI`) via optional FFmpeg (or skips cleanly with `--skip-movies`), mixes DirectSound + WinMM PCM audio (`520,710 / 663,552` nonzero stereo frames, `peak=32768 @ 44100Hz`), and runs playable 640×480 RenderWare 2.1 Level 1 New York (`~16.9` FPS post-boot, WinMM timer-paced) ([bring-up](docs/bringup.md#native-linux-host-bring-up)). |
| Verified symbols | **`230`** entries in [symbols/mib-it-1.00.csv](symbols/mib-it-1.00.csv) (`101` functions, `90` thunks incl. all `84` resolved `RWL21.DLL` ordinal imports, `10` vtables, `29` globals; `212` `confirmed`, `18` `high`). |
| Windows `native32` host | Planned for Milestone C (`CMakeLists.txt` MSVC x86 scaffold in place; see [ROADMAP.md](ROADMAP.md)). |

## Supported builds

The first verified retail build is the **Italian 1.00 PC CD-ROM** (`MIW1P2F0AAA2`, published by Gremlin Interactive Ltd., `MiB.exe` PE timestamp `1997-10-30 16:23:59 UTC`, `499,200` bytes, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`).

`MiB.exe` ships with a 5-language `RT_STRING` resource table (`DE`, `EN`, `FR`, `IT`, `RU`), while disc assets (README, installer, menu bitmaps) are regionalized. Other regional PC releases (such as the US SouthPeak Interactive release or German, French, and Russian editions) can be tested with `run_lift.py --any-build` and registered in [data/known-builds.json](data/known-builds.json) once fingerprinted.

## Quickstart (Linux)

```sh
git clone https://github.com/sp00nznet/pcrecomp pcrecomp
git -C pcrecomp checkout 0498c7fa5c2ddfbdca7243185c75f9be851d62bd
git clone https://github.com/CodaLilitari/mib-recomp
cd mib-recomp
python3 -m pip install -r requirements.txt
python3 -m pip install unicorn  # required for Unicorn differential tests in check_lift.py

# Copy your own legally obtained retail files (MiB.exe, RWL21.DLL, RWDL8D21.DLL, Art/, Audio/, Data/, etc.) into ./game (see docs/building.md)
python3 tools/catalog.py --game-dir ./game
python3 run_lift.py --game-dir ./game
python3 tools/check_lift.py --game-dir ./game --check-baseline

# Build the native 64-bit Linux host (or use cmake -S . -B build-cmake -G Ninja -DPCRECOMP=../pcrecomp && cmake --build build-cmake -j)
./build-linux.sh

# Play (pass --cd-dir /path/to/disc if Movies/ is on disc rather than inside ./game, or --skip-movies to jump straight to the menu)
./build-linux/mib-recomp --game-dir ./game
```

## Documentation

- [docs/building.md](docs/building.md): prerequisites, `game/` layout from your own CD-ROM, 3-module lift flags, `./build-linux.sh` / CMake options, and all runtime CLI flags
- [docs/bringup.md](docs/bringup.md): PE profile, boot trace, RenderWare 2.1 multi-module receipts, solved Linux bring-up hurdles, and `-O0`/`-O1`/AVI/audio benchmarks
- [ROADMAP.md](ROADMAP.md): five-stage path from static lift to full 8-level parity, Windows `native32`, and modern comfort
- [CHANGELOG.md](CHANGELOG.md)
- [AGENTS.md](AGENTS.md): contributor and AI agent rules

## Bring your own copy (zero game files)

This repository contains **no retail game files and no lifted C** (lifted C is a derivative work of the original binaries). Supply your own legally obtained CD-ROM or installation of *Men in Black: The Game*. `game/`, `work/`, `src/recomp/`, `build-linux/`, `build-cmake/`, and `frames/` remain local and gitignored, enforced by [tests/test_repo.py](tests/test_repo.py) and `pcrecomp/tools/audit_repo.py` in CI.

## Credits

- **Andrei Kiralv**: project lead
- **Vespera** (Antigravity, Google DeepMind): disc and binary forensics, RenderWare 2.1 analysis, symbol recovery, multi-module lift pipeline, native Linux `win32hle` host and AVI playback, verification checks, and documentation
- **sp00nz** and the contributors to [pcrecomp](https://github.com/sp00nznet/pcrecomp): the static recompilation toolchain and `win32hle` runtime. `run_lift.py` and `tools/catalog.py` are adapted from sp00nz's [Hellbender](https://github.com/sp00nznet/hellbender) project under [LICENSE-MIT](LICENSE-MIT).

## License

Licensed under the [Apache License 2.0](LICENSE) with the [mib-recomp AI Attribution Addendum](LICENSE-ADDENDUM.md). Adapted files (`run_lift.py`, `tools/catalog.py`) are under sp00nz's [MIT License](LICENSE-MIT). See [NOTICE](NOTICE) for full attribution and third-party notices.

Not affiliated with or endorsed by Gigawatt Studios, Gremlin Interactive, SouthPeak Interactive, Columbia Pictures, Sony Pictures Entertainment, Criterion Software (RenderWare), or sp00nz. All trademarks belong to their respective owners.
