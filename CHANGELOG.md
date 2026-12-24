# Changelog

## Unreleased

### Added

- Repository scaffolding, Apache-2.0 licensing (`LICENSE`), AI attribution addendum (`LICENSE-ADDENDUM.md`), sp00nz MIT notice (`LICENSE-MIT`), `NOTICE`, contributor rules (`AGENTS.md`, `CLAUDE.md`), CI workflow (`.github/workflows/ci.yml`), and zero-game-files repository hygiene suite (`tests/test_repo.py`).
- Pinned `pcrecomp` manifest (`data/toolkit.json` at `sp00nznet/pcrecomp` `0498c7f`), Italian 1.00 PC CD-ROM (`MIW1P2F0AAA2`) retail fingerprints for `MiB.exe` and its 8 RenderWare 2.1 companion DLLs (`data/known-builds.json`), and measured lift/difftest baseline (`data/baseline.json`).
- End-to-end 32-bit lift pipeline (`tools/catalog.py`, `run_lift.py`, `tools/check_lift.py`): `4,875` functions (`95.5%` of `.text`), `0` lift errors, `0` unimplemented instructions, `14/14` clean compiles in both `flat32` and `based64`, and `393/419` exact Unicorn leaf matches (`23` documented CRT/harness diffs, `0` unexpected).
- `230` verified symbols (`symbols/mib-it-1.00.csv`, including all `84` resolved `RWL21.DLL` ordinal thunks), full `WinMain`-to-first-frame boot trace, bring-up hazard notes, and RenderWare 2.1 (`RWL21.DLL` + `RWDL8D21.DLL` / `RWDL8B21.DLL`) multi-module lift feasibility receipts in `docs/bringup.md`.
