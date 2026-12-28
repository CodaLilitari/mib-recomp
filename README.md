# Men in Black: The Game — Static Recompilation

Static recompilation of the **Windows PC version** of *Men in Black: The Game* (Gigawatt Studios / Gremlin Interactive / SouthPeak Interactive, 1997) from its shipping 32-bit binaries (`MiB.exe` / `MIB.exe` + Criterion RenderWare 2.1 `RWL21.DLL` + `RWDL8D21.DLL`) to C, running natively on **64-bit Linux and Windows** (`win32hle`, `HLE_BASED`) and **32-bit Windows** (`native32`, MSVC x86) using sp00nz's [PCRecomp](https://github.com/sp00nznet/pcrecomp) runtimes. The [toolkit manifest](data/toolkit.json) pins our [integration build](https://github.com/CodaLilitari/pcrecomp/blob/1e52b912c765e875af082d49f9aef6f91f95cbce/docs/INTEGRATION.md). This is an independent project, not affiliated with or endorsed by sp00nz or the original copyright holders.

> [!NOTE]
> **Playable from New Game to the ending on UK English and Italian 1.00.** Windows and Linux x64 produced identical [campaign reports](docs/campaign.md) for each edition, including 222 checkpoints and 32 menu saves and reloads. The test host controls time and skips movies. Both ordinary x64 players also won the last exchange from a game-created save, played the ending and returned to the title. Windows x86 has boot and menu coverage. Continuous play and physical input and audio devices still need hands-on testing.

**Play with [OpenMIB](https://github.com/CodaLilitari/OpenMIB).** Its [Windows launcher](https://github.com/CodaLilitari/OpenMIB/releases/latest) lets you choose **Original** or **Enhanced** during setup. It builds a hybrid player from your UK English or Italian 1.00 disc, with optional HD graphics and restored audio.

## Graphical launcher

**[Download the Windows x64 launcher](https://github.com/CodaLilitari/mib-recomp/releases/latest/download/MIB-Recomp-Windows-x64.zip)** · [SHA-256](https://github.com/CodaLilitari/mib-recomp/releases/latest/download/MIB-Recomp-Windows-x64.zip.sha256) · [Release notes](https://github.com/CodaLilitari/mib-recomp/releases/latest)

Extract the ZIP and open **MIB Recomp Launcher.exe**. On Linux, run `python3 -B Play.pyw` from this checkout with Python and Tk. Choose your own UK English or Italian 1.00 game folder or disc image. If you already use OpenMIB, the launcher can reuse its original game folder.

**Set up** builds a personal x64 player or registers one you built earlier. It tests the main menu before enabling **Play**. Each edition has separate saves and display settings. Repeat play works offline. See the [launcher guide](docs/launcher.md) for supported images, Linux dependencies, offline setup and packaging.

## Screenshots

Captured directly from our native 64-bit Linux `mib-recomp` build (640×480 own-build captures across verified UK/EU English and Italian 1.00 retail discs):

| UK/EU English Main Menu (`9000.bin`) | MIB Headquarters — Shooting Gallery (English) |
| --- | --- |
| ![UK/EU English Main Menu rendered by mib-recomp](docs/screenshots/09-main-menu-en.png) | ![MIB Headquarters Shooting Gallery in English](docs/screenshots/10-mib-hq-en.png) |

| Level 1: New York (3D Elevator & Officer James) | Arctic Helipad — Agent K |
| --- | --- |
| ![Level 1 New York 3D elevator and Officer James](docs/screenshots/03-level1-newyork-3d.png) | ![Agent K at the Arctic Base Helipad](docs/screenshots/06-arctic-agentk.png) |

| Amazon Compound Dock — Agent L | Arctic Underground — Biomechanical Alien Tunnel |
| --- | --- |
| ![Agent L on the moonlit Amazon compound dock](docs/screenshots/07-amazon-agentl.png) | ![Arctic Underground biomechanical alien tunnel in 3D](docs/screenshots/08-underground-alien-tunnel.png) |

Additional Italian 1.00 edition 640×480 captures in `docs/screenshots/`: [01-main-menu.png](docs/screenshots/01-main-menu.png) (Italian Main Menu), [02-loading-screen.png](docs/screenshots/02-loading-screen.png) (Animated Loading Screen), [04-level1-newyork-walking.png](docs/screenshots/04-level1-newyork-walking.png) (Level 1 New York Walking), and [05-mib-hq-agentk.png](docs/screenshots/05-mib-hq-agentk.png) (MIB HQ — Agent K, Italian).

## Status

| Stage | Measured receipt |
| --- | --- |
| Verified retail builds | **Two Gremlin Interactive EU 1.00 discs** fingerprinted in [data/known-builds.json](data/known-builds.json): **`retail-en-1.00`** (UK/EU English, `MIB.exe`, `1997-10-28 17:49:39 UTC`, `498,688` B, SHA-256 `165b799b...117aa7`) and **`retail-it-1.00`** (Italian, `MiB.exe`, `1997-10-30 16:23:59 UTC`, `499,200` B, SHA-256 `d13a6f64...6e9731`). Both share 100% SHA-256 byte-identical RenderWare 2.1 DLLs (`RWL21.DLL` + `RWDL8D21.DLL`, `2.1.06 FCS`), intact `.reloc`, and no DRM (`tools/fingerprint_build.py`, `--any-build`). |
| 3-module catalog & lift | The Italian and UK English executables have 4,866 and 4,859 catalog entries respectively. The two shared DLLs add 2,304 and 1,769. Both lifts have 24 chunks, zero errors, zero unimplemented instructions and one recorded missing terminator in `RWL21.DLL`. |
| Dual-arch compile and Unicorn comparison | Both editions compile 25/25 units in each memory model. The 140-function sample per edition has 51 full matches, 58 partial matches, 25 functions with no completed inputs and six known differences. [Current and historical checks](docs/bringup.md#3-module-lift-compile-and-differential-verification) include a separate sweep of all 418 eligible EXE entries. |
| Campaign on x64 `win32hle` (previous pin) | [Build the optional test host and use the MCP or CLI](docs/campaign.md). The route reaches the final fight, checks the ending and title, then selects Credits independently. The controls are absent from normal player builds. |
| Native Linux host (`win32hle`) | Both editions pass all seven smoke checks at the current pin. Earlier build results follow. **Playable (64-bit `HLE_BASED`)** with zero modifications to `pcrecomp`: `./build-linux.sh` (`LIFT_OPT=-O1` `14 MB`, `0` warnings) & `CMake + Ninja` (`56/56`, `0` warnings). In-memory PE32 `.reloc` loading (`373` bound imports, `0` unresolved), all 8 levels + agents `J`/`K`/`L`/`X`, combat/inventory, `--save-dir` `Save%04d.MiB` save/load round-trip, FFmpeg MS Video 1 AVIs + `CREDITS.AVI`, DirectSound + WinMM PCM audio, `--lang <auto|en|it|de|fr|ru>`, SDL2 GameController + WINMM joystick (`--test-gamepad` PASS), and modern display scaling (`--scale`, `--integer-scale`, `--scale-mode`, `--aspect`, `--bars`). Automated regression suite `tools/smoke_levels.py`: **`7/7` PASS** ([bring-up](docs/bringup.md#stage-3-all-8-levels-agents-combat-saveload-and-smoke-suite)). |
| Native Windows host (`native32`, previous pin) | **Built & live-booted (32-bit MSVC x86)** via `build.cmd` (`amd64_x86` + Ninja, `31/31` targets, `0` warnings, MSVC 19.51 on Windows 11). Live headless boot: **`BOOT_RC=0`**, `0` unresolved across `373` IAT slots, `82` flips, **`307,200 / 307,200` pixel parity (`0` diffs)** against Linux `win32hle`. Built-in 8-bit `softdd` + `--native-ddraw`, lifted or `--native-rw` RenderWare, private `reg32`, `--lang`, and `--demo`. ([bring-up](docs/bringup.md#stage-4-windows-32-bit-native32-host-and-mingw-check)). |
| Verified symbols | **`671`** verified symbols each in [symbols/mib-en-1.00.csv](symbols/mib-en-1.00.csv) and [symbols/mib-it-1.00.csv](symbols/mib-it-1.00.csv) (`454` functions, `98` vtables, `90` thunks incl. all `84` resolved `RWL21.DLL` ordinal imports, `29` globals; `670` `confirmed`, `1` `high`), recovered via retail leftover `Data/MiBd.exe`. |

## Supported builds

Two retail European PC CD-ROM releases are verified and registered in [data/known-builds.json](data/known-builds.json):

| Build ID | Edition / Publisher | SKU / `setup.lid` | Executable | PE Timestamp (UTC) | SHA-256 | Symbol Map |
| --- | --- | --- | --- | --- | --- | --- |
| `retail-en-1.00` | English UK/EU PC CD-ROM (Gremlin Interactive) | `MIW1P2A0AAA2` / `0009` | `MIB.exe` (`498,688` B) | `1997-10-28 17:49:39` | `165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7` | [symbols/mib-en-1.00.csv](symbols/mib-en-1.00.csv) (`671`) |
| `retail-it-1.00` | Italian EU PC CD-ROM (Gremlin Interactive) | `MIW1P2F0AAA2` / `0010` | `MiB.exe` (`499,200` B) | `1997-10-30 16:23:59` | `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731` | [symbols/mib-it-1.00.csv](symbols/mib-it-1.00.csv) (`671`) |

Every verified executable embeds a 5-language `RT_STRING` resource table (`de`, `en`, `fr`, `it`, `ru`) selectable at runtime with `--lang <auto|en|it|de|fr|ru>`, while menu art, voices, and dubbed cutscenes come from your own regional disc assets. Other regional PC releases (US SouthPeak Interactive, German, French, Russian, or `MIBDEMO.EXE`) can be inspected with `tools/fingerprint_build.py` and lifted with `run_lift.py --any-build` — see [docs/editions.md](docs/editions.md).

## Quickstart (Linux)

```sh
git clone --branch integration https://github.com/CodaLilitari/pcrecomp pcrecomp
git -C pcrecomp checkout 1e52b912c765e875af082d49f9aef6f91f95cbce
git clone https://github.com/CodaLilitari/mib-recomp
cd mib-recomp
python3 -m pip install -r requirements.txt
python3 -m pip install unicorn  # optional: required for Unicorn difftest in check_lift.py

# Copy your own legally obtained retail files (MiB.exe / MIB.exe, RWL21.DLL, RWDL8D21.DLL, Art/, Audio/, Data/, etc.) into ./game
python3 tools/fingerprint_build.py --game-dir ./game
python3 tools/catalog.py --game-dir ./game
python3 run_lift.py --game-dir ./game
python3 tools/check_lift.py --game-dir ./game --check-baseline  # UK and Italian 1.00 baselines

# Build the native 64-bit Linux host (or use cmake -S . -B build-cmake -G Ninja -DPCRECOMP=../pcrecomp && cmake --build build-cmake -j)
./build-linux.sh

# Play (pass --cd-dir /path/to/disc if Movies/ is on disc, --save-dir ./saves to keep ./game clean, --lang en for English HUD strings)
./build-linux/mib-recomp --game-dir ./game --save-dir ./saves

# Optional: run the automated 7-check multi-level, save/load, --lang, AVI & gamepad regression suite
python3 tools/smoke_levels.py --game-dir ./game --cd-dir /path/to/disc
```

## Quickstart (Windows — 32-bit `native32` MSVC)

Requires Visual Studio 2022/2026 (or Build Tools) with **C++ x86/x64 build tools**, CMake, Ninja, and Python 3.10+:

```bat
git clone --branch integration https://github.com/CodaLilitari/pcrecomp pcrecomp
git -C pcrecomp checkout 1e52b912c765e875af082d49f9aef6f91f95cbce
git clone https://github.com/CodaLilitari/mib-recomp
cd mib-recomp
py -3 -m pip install -r requirements.txt

rem Copy your legally obtained retail installation into .\game
py -3 tools\catalog.py --game-dir game
py -3 run_lift.py --game-dir game

rem Configure and build 32-bit x86 mib-recomp.exe using the 64-bit-hosted MSVC cross compiler (amd64_x86)
build.cmd

rem Play windowed via built-in 8-bit softdd (add --cd-dir <disc> if Movies\ is on disc, or --native-ddraw for system ddraw.dll)
build-win32\mib-recomp.exe --game-dir game --lang en
```

## Documentation

- [docs/building.md](docs/building.md): Linux (`./build-linux.sh` / CMake) and Windows (`build.cmd` MSVC `native32` / MinGW `win32hle`) build instructions, `game/` layout, and complete CLI & env reference
- [Campaign and MCP guide](docs/campaign.md) covers full routes, manual controls, reproducible saves and movie checks.
- [docs/bringup.md](docs/bringup.md): PE profile, boot trace, `671`-symbol recovery, RenderWare 2.1 multi-module receipts, Stage 3 (all 8 levels + save/load), Stage 4 (Windows 11 `native32` pixel parity), and Stage 5 (scaling, gamepad & 16-bit/hi-res evaluation)
- [docs/editions.md](docs/editions.md): verified `retail-en-1.00` & `retail-it-1.00` comparison, 3-day executable lineage, VA shift table, 5-language `RT_STRING` audit, `--lang`, `MIBDEMO.EXE`, and build fingerprinting
- [docs/dev-leftovers.md](docs/dev-leftovers.md): clean-room retail disc forensic audit (`AgentX`, `733` uncompiled plain-text scripts, leftover `Data/MiBd.exe` & `Data/MiB.exe`, `.RWX`/`.RWV`/`.RWH` sources, `Audio/BBBBBB.wav`, `RWDL6DHW.DLL` NB09 overlay, and EN vs IT diff)
- [ROADMAP.md](ROADMAP.md): five completed bring-up stages and open polish items
- [CHANGELOG.md](CHANGELOG.md): release history and verification milestones
- [AGENTS.md](AGENTS.md): contributor and AI agent rules

## Bring your own copy (zero game files)

This repository contains **no retail game files and no lifted C** (lifted C is a derivative work of the original binaries). Supply your own legally obtained CD-ROM or installation of *Men in Black: The Game*. `game/`, `work/`, `src/recomp/`, `build-linux/`, `build-cmake/`, `build-win32/`, `build-win64/`, and `frames/` remain local and gitignored, enforced by [tests/test_repo.py](tests/test_repo.py) and `pcrecomp/tools/audit_repo.py` in CI.

## Credits

- **Andrei Kiralv**: project lead
- **Vespera** (Antigravity, Google DeepMind): disc and binary forensics, RenderWare 2.1 analysis, `671`-symbol recovery, multi-module lift pipeline, native Linux `win32hle` host (AVI, audio, scaling, SDL2 gamepad), Windows 32-bit `native32` host, multi-edition tooling, verification checks, and documentation
- **Coda** (Codex, OpenAI) added the [recomp.board manifest](.recomp.json), reviewed the recompilation and fixed edition checks, host behavior and verification coverage. Coda also built the x64 campaign tester, MCP controls, route, movie timing checks and [desktop launcher](docs/launcher.md).
- **sp00nz** and the contributors to [pcrecomp](https://github.com/sp00nznet/pcrecomp): the static recompilation toolchain, `win32hle`, and `native32` runtimes. `run_lift.py` and `tools/catalog.py` are adapted from sp00nz's [Hellbender](https://github.com/sp00nznet/hellbender) project under [LICENSE-MIT](LICENSE-MIT).

## License

Licensed under the [Apache License 2.0](LICENSE) with the [mib-recomp AI Attribution Addendum](LICENSE-ADDENDUM.md). Adapted files (`run_lift.py`, `tools/catalog.py`) are under sp00nz's [MIT License](LICENSE-MIT). See [NOTICE](NOTICE) for full attribution and third-party notices.

Not affiliated with or endorsed by Gigawatt Studios, Gremlin Interactive, SouthPeak Interactive, Columbia Pictures, Sony Pictures Entertainment, Criterion Software (RenderWare), or sp00nz. All trademarks belong to their respective owners.
