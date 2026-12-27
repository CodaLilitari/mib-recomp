# Working on mib-recomp

Rules for every contributor, human or AI. Current measured status lives in [README.md](README.md) and [docs/bringup.md](docs/bringup.md).

## Never commit the game or lifted output

- **Zero retail game files** in HEAD or git history: no `.exe`, `.dll`, `.iso`, `.img`, `.cue`, `.ccd`, `.sub`, `.cab`, `.ex_`, `.bmp`, `.wav`, `.avi`, `.cea`, `.cem`, `.mib`, `.bin`, `.dat`, `.sht`, `.scn`, `.lvl`, `.ply`, `.wpn`, `.itm`, `.pal`, `.rwh`, `.rwv`, `.rwx`, or installer/driver files.
- **Zero lifted or generated code** in HEAD or git history: no `src/recomp/gen/`, no `recomp_0*.c`, no `recomp_dispatch.c`, no `recomp_funcs.h`, no disassembly dumps, decompiled code, function byte dumps, or IDA/Ghidra databases. All generated output stays under `work/`, `src/recomp/`, `build*/` (`build-linux/`, `build-cmake/`, `build-win32/`, `build-win64/`), and `frames/`, which Git ignores.
- **Hand-written runtime code lives in `src/runtime/`**: clearly mark each file `Hand-written ... NOT auto-generated` and never place lifted C or copied guest bytes there.
- **Derived metadata is welcome**: SHA-256 build fingerprints (`data/known-builds.json`), toolkit pins (`data/toolkit.json`), lift summary counts (`data/baseline.json`), verified symbol tables (`symbols/*.csv`), analysis notes (`docs/`), and screenshots captured from our own recompiled executable strictly under `docs/screenshots/`.
- Repository tests (`tests/test_repo.py`) must pass with no copy of the game present.

## Ways of working

- Treat the user's `game/` folder and any extracted CD-ROM directory as **read-only** (use `--save-dir` when testing writes or save/load on Linux). Never modify retail files in place.
- **Address convention**: unless noted otherwise, virtual addresses refer to the verified Italian 1.00 PC CD-ROM build (`retail-it-1.00`, `MIW1P2F0AAA2`, PE timestamp `1997-10-30 16:23:59 UTC`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`) at fixed multi-module bases: `MiB.exe` (`0x00400000`), `RWL21.DLL` (`0x10400000`), and `RWDL8D21.DLL` (`0x11000000`). Both verified retail builds have full `671`-symbol maps ([symbols/mib-it-1.00.csv](symbols/mib-it-1.00.csv), [symbols/mib-en-1.00.csv](symbols/mib-en-1.00.csv)) and VA shift tables in [docs/editions.md](docs/editions.md).
- Ground every claim in measured receipts, engine math, or disassembled bytes; cite evidence in `symbols/*.csv` comments and mark unverified hypotheses explicitly as guesses. Never embed machine-local filesystem paths in committed files.
- Keep `pcrecomp` external and unmodified (via `PCRECOMP` or sibling `../pcrecomp`, pinned in `data/toolkit.json`); do not vendor `pcrecomp` or add it as a git submodule.
- Contact with upstream projects (issues, pull requests, messages to `sp00nznet/pcrecomp` or others) goes through Andrei.

## Git authorship

Configure repo-local git identity before committing:

```sh
git config user.name "Coda Lilitari"
git config user.email "328574047+CodaLilitari@users.noreply.github.com"
```

## Mandatory checks before every commit or push

```sh
python3 -B -m py_compile run_lift.py tools/catalog.py tools/check_lift.py tools/fingerprint_build.py tools/smoke_levels.py tools/check_aliases.py tools/campaign.py tools/check_campaign_mcp.py tools/check_movies.py tools/check_player_ending.py tests/test_campaign.py tests/test_campaign_host.py tests/test_player_ending.py tests/test_repo.py
bash -n build-linux.sh
bash -n tools/build_campaign.sh
python3 -B -m unittest discover -s tests -v
python3 "${PCRECOMP:-../pcrecomp}/tools/audit_repo.py" .
git status --short
```

When changing the lift pipeline, host runtimes, or `data/toolkit.json`, also re-run `tools/catalog.py`, `run_lift.py`, `tools/check_lift.py --arch both --check-baseline`, `./build-linux.sh`, `tools/smoke_levels.py` (and `build.cmd` on Windows when touching `src/runtime/mib_win32_native.c`), and update `data/baseline.json` in the same commit.

## Credits

[NOTICE](NOTICE) credits the project's human and AI collaborators by name, and [LICENSE-ADDENDUM.md](LICENSE-ADDENDUM.md) preserves those credits across all redistributions and derivative works. Always write **Vespera** in full (never shortened). Add yourself to [NOTICE](NOTICE) and [README.md](README.md) when you contribute.
