# Men in Black: The Game — Static Recompilation

Static recompilation of the **Windows PC version** of *Men in Black: The Game* (Gigawatt Studios / Gremlin Interactive / SouthPeak Interactive, 1997) from its shipping 32-bit executable, `MiB.exe`, to C using sp00nz's [pcrecomp](https://github.com/sp00nznet/pcrecomp) toolchain (`0498c7f`). This is an independent project, not affiliated with or endorsed by sp00nz or the original copyright holders.

> [!NOTE]
> **Static lift verified; host bring-up next.** `MiB.exe` catalogs, lifts to C with zero errors and zero unimplemented instructions, compiles cleanly in both 32-bit flat and 64-bit based modes, and passes Unicorn differential verification with zero unexpected divergences. Criterion RenderWare 2.1 (`RWL21.DLL` + `RWDL8D21.DLL`) has also been proven multi-module liftable with 94.3% Win32 HLE coverage already in `pcrecomp`. There is no playable host executable yet — see [ROADMAP.md](ROADMAP.md) and [docs/bringup.md](docs/bringup.md).

## Status

| Stage | Measured receipt (`MiB.exe`, Italian 1.00 PC CD-ROM) |
| --- | --- |
| Retail build | `MIW1P2F0AAA2` (Gremlin Interactive), `MiB.exe` dated `1997-10-30 16:23:59 UTC`, `499,200` bytes, SHA-256 `d13a6f64...6e9731`. MSVC 4.20, static `LIBCMT`, intact `.reloc`, no RTTI, no packer/DRM. `run_lift.py` checks [data/known-builds.json](data/known-builds.json) (`--any-build` overrides). |
| Function catalog | `4,875` functions (`2,176` starts, `2,699` aliases incl. `1,295` C++ EH funclets, `88` thunks, `1,438` leaves), `329,108` instructions, `321,388 / 336,384` bytes (`95.5%` of `.text`); native `.reloc` scan recovers 100% of `868` vtable methods across `61` vtables. |
| Static lift (`drive32`) | `4,875` dispatch entries (`3,441` lifted bodies, `1,434` alias stubs, `+0` outside catalog), **`0` lift errors**, **`0` unimplemented instructions**, **`0` no-terminator**, `5` catch frames, `13` `.c` chunks (`250,450` lines in `5.0s`). |
| Dual-arch compile | **`14 / 14`** translation units (`13` chunks + `recomp_dispatch.c`) compile cleanly with both `gcc -m32` flat (`-DRECOMP_FLAT_MEMORY`) and 64-bit `gcc` based (`-DRECOMP_MEM_BASE=0x100000000000ull`). |
| Unicorn differential test | Default check (`60` leaves × `50` cases, seed `7`): **`59 / 60` exact match**, `1` known CRT x87 diff (`sub_0044888E`), **`0` unexpected diffs**. Exhaustive sweep of all `419` eligible leaves: **`393 / 419` exact match**, `23` documented CRT/harness diffs (`0` unexpected, `0` lifter bugs), `3` not reported ([bring-up](docs/bringup.md#lift-and-verification-receipts)). |
| Verified symbols | **`230`** entries in [symbols/mib-it-1.00.csv](symbols/mib-it-1.00.csv) (`101` functions, `90` thunks incl. all `84` resolved `RWL21.DLL` ordinal imports, `10` vtables, `29` globals; `212` `confirmed`, `18` `high`). |
| RenderWare 2.1 multi-module probe | `RWL21.DLL` (`0x10400000`), selected 8-bit driver `RWDL8D21.DLL` (`0x11000000`), and `RWDL8B21.DLL` (`0x12000000`) all lift with **`0` errors** and **`0` real unimplemented instructions** (including hand-assembled `cseg` rasterizers) and compile `100%` in both `flat32` and `based64`. Combined 3-module Win32 surface (`MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL`): **`150 / 159` (`94.3%`)** already in `pcrecomp/runtime/win32hle` ([bring-up](docs/bringup.md#renderware-21-multi-module-lift-feasibility)). |
| Host executable | Not started yet — next milestone is multi-module `win32hle` / `native32` first boot ([ROADMAP.md](ROADMAP.md)). |

## Supported builds

The first verified retail build is the **Italian 1.00 PC CD-ROM** (`MIW1P2F0AAA2`, published by Gremlin Interactive Ltd., `MiB.exe` PE timestamp `1997-10-30 16:23:59 UTC`, `499,200` bytes, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`).

`MiB.exe` ships with a 5-language `RT_STRING` resource table (`DE`, `EN`, `FR`, `IT`, `RU`), while disc assets (README, installer, menu bitmaps) are regionalized. Other regional PC releases (such as the US SouthPeak Interactive release or German, French, and Russian editions) can be tested with `run_lift.py --any-build` and registered in [data/known-builds.json](data/known-builds.json) once fingerprinted.

## Quickstart

```sh
git clone https://github.com/sp00nznet/pcrecomp pcrecomp
git -C pcrecomp checkout 0498c7fa5c2ddfbdca7243185c75f9be851d62bd
git clone https://github.com/CodaLilitari/mib-recomp
cd mib-recomp
python3 -m pip install -r requirements.txt
python3 -m pip install unicorn  # required for Unicorn differential tests in check_lift.py
# Copy your own legally obtained MiB.exe + assets into game/ (see docs/building.md)
python3 tools/catalog.py
python3 run_lift.py
python3 tools/check_lift.py --check-baseline
```

## Documentation

- [docs/building.md](docs/building.md): prerequisites, `game/` layout from your own CD-ROM, and exact catalog/lift/check/audit commands
- [docs/bringup.md](docs/bringup.md): PE profile, boot trace, bring-up hazards, RenderWare 2.1 multi-module lift receipts, and Unicorn differential verification
- [ROADMAP.md](ROADMAP.md): five-stage path from static lift to full 8-level parity and modern comfort
- [CHANGELOG.md](CHANGELOG.md)
- [AGENTS.md](AGENTS.md): contributor and AI agent rules

## Bring your own copy (zero game files)

This repository contains **no retail game files and no lifted C** (lifted C is a derivative work of the original binary). Supply your own legally obtained CD-ROM or installation of *Men in Black: The Game*. `game/`, `work/`, and `src/recomp/` remain local and gitignored, enforced by [tests/test_repo.py](tests/test_repo.py) and `pcrecomp/tools/audit_repo.py` in CI.

## Credits

- **Andrei Kiralv**: project lead
- **Vespera** (Antigravity, Google DeepMind): disc and binary forensics, RenderWare 2.1 analysis, symbol recovery, lift pipeline, verification checks, and documentation
- **sp00nz** and the contributors to [pcrecomp](https://github.com/sp00nznet/pcrecomp): the static recompilation toolchain. `run_lift.py` and `tools/catalog.py` are adapted from sp00nz's [Hellbender](https://github.com/sp00nznet/hellbender) project under [LICENSE-MIT](LICENSE-MIT).

## License

Licensed under the [Apache License 2.0](LICENSE) with the [mib-recomp AI Attribution Addendum](LICENSE-ADDENDUM.md). Adapted files (`run_lift.py`, `tools/catalog.py`) are under sp00nz's [MIT License](LICENSE-MIT). See [NOTICE](NOTICE) for full attribution and third-party notices.

Not affiliated with or endorsed by Gigawatt Studios, Gremlin Interactive, SouthPeak Interactive, Columbia Pictures, Sony Pictures Entertainment, Criterion Software (RenderWare), or sp00nz. All trademarks belong to their respective owners.
