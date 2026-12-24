# Working on mib-recomp

Rules for every contributor, human or AI. Current measured status lives in [README.md](README.md) and [docs/bringup.md](docs/bringup.md).

## Never commit the game or lifted output

- **Zero retail game files** in HEAD or git history: no `.exe`, `.dll`, `.iso`, `.img`, `.cue`, `.ccd`, `.sub`, `.cab`, `.ex_`, `.bmp`, `.wav`, `.avi`, `.cea`, `.cem`, `.mib`, `.bin`, `.dat`, `.sht`, `.scn`, `.lvl`, `.ply`, `.wpn`, `.itm`, `.pal`, `.rwh`, `.rwv`, `.rwx`, or installer/driver files.
- **Zero lifted or generated code** in HEAD or git history: no `src/recomp/gen/`, no `recomp_0*.c`, no `recomp_dispatch.c`, no `recomp_funcs.h`, no disassembly dumps, decompiled code, function byte dumps, or IDA/Ghidra databases. All generated output stays under `work/`, `src/recomp/`, `build*/`, and `frames/`, which Git ignores.
- **Hand-written runtime code lives in `src/runtime/`**: clearly mark each file `Hand-written ... NOT auto-generated` and never place lifted C or copied guest bytes there.
- **Derived metadata is welcome**: SHA-256 build fingerprints (`data/known-builds.json`), toolkit pins (`data/toolkit.json`), lift summary counts (`data/baseline.json`), verified symbol tables (`symbols/*.csv`), analysis notes (`docs/`), and screenshots captured from our own recompiled executable strictly under `docs/screenshots/`.
- Repository tests (`tests/test_repo.py`) must pass with no copy of the game present.

## Ways of working

- Treat the user's `game/` folder and any extracted CD-ROM directory as **read-only**. Never modify retail files in place.
- **Address convention**: unless noted otherwise, virtual addresses refer to the verified Italian 1.00 PC CD-ROM build (`MIW1P2F0AAA2`, PE timestamp `1997-10-30 16:23:59 UTC`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`) at fixed multi-module bases: `MiB.exe` (`0x00400000`), `RWL21.DLL` (`0x10400000`), and `RWDL8D21.DLL` (`0x11000000`).
- Ground every claim in measured receipts, engine math, or disassembled bytes; cite evidence in `symbols/*.csv` comments and mark unverified hypotheses explicitly as guesses.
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
bash -n build-linux.sh
python3 -B -m unittest discover -s tests -v
python3 "${PCRECOMP:-../pcrecomp}/tools/audit_repo.py" .
git status --short
```

When changing the lift pipeline, host runtime, or `data/toolkit.json`, also re-run `tools/catalog.py`, `run_lift.py`, `tools/check_lift.py --arch both --check-baseline`, and `./build-linux.sh`, and update `data/baseline.json` in the same commit.

## Credits

[NOTICE](NOTICE) credits the project's human and AI collaborators by name, and [LICENSE-ADDENDUM.md](LICENSE-ADDENDUM.md) preserves those credits across all redistributions and derivative works. Always write **Vespera** in full (never shortened). Add yourself to [NOTICE](NOTICE) and [README.md](README.md) when you contribute.
