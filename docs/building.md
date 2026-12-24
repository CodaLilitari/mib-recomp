# Building

At the current stage, this repository produces and verifies the statically lifted C for `MiB.exe`. There is no playable host executable yet (see [ROADMAP.md](../ROADMAP.md) and [docs/bringup.md](bringup.md)).

## Prerequisites

- **Your own copy of *Men in Black: The Game* (1997, Windows PC CD-ROM).** The first verified build is the Italian 1.00 PC CD-ROM (`MIW1P2F0AAA2`, Gremlin Interactive, `MiB.exe` dated `1997-10-30 16:23:59 UTC`). Other regional Windows releases (US SouthPeak, DE, FR, RU) can be lifted with `--any-build` and registered in [data/known-builds.json](../data/known-builds.json).
- **Python 3.10 or newer** with `capstone` and `pefile`:
  ```sh
  python3 -m pip install -r requirements.txt
  ```
- **For `tools/check_lift.py` (32-bit/64-bit compile check + Unicorn differential tests)**:
  - `unicorn` (`pip install unicorn`)
  - A 32-bit-capable GCC (`gcc -m32`) and 64-bit GCC. On Ubuntu / Debian / WSL2:
    ```sh
    sudo apt install gcc gcc-multilib libc6-dev-i386
    ```
    *(Only the C compiler is required; lifted code and `pcrecomp`'s `win32hle` runtime are pure C.)*
- **`pcrecomp`** cloned beside this repository (`../pcrecomp`), or anywhere else with `PCRECOMP` pointing to it. Checkout the exact commit pinned in [data/toolkit.json](../data/toolkit.json):
  ```sh
  git clone https://github.com/sp00nznet/pcrecomp ../pcrecomp
  git -C ../pcrecomp checkout 0498c7fa5c2ddfbdca7243185c75f9be851d62bd
  ```

## Preparing the `game/` folder

Copy your legally obtained retail installation (Maximum Install plus the RenderWare 2.1 DLLs) into `game/` inside this repository. Note that on the retail CD-ROM, InstallShield 5's `data1.cab` is pure external-file metadata — every game file exists uncompressed on the disc:

```text
game/MiB.exe          SHA-256 d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731
game/MIB.bin
game/MIB.ini
game/MiB.pal
game/RWL21.DLL        (and RWDL8D21.DLL, RWDL8B21.DLL, RWDL6D21.DLL, RWDL6B21.DLL,
                       RWDLMD21.DLL, RWDLMB21.DLL, RWDL6DHW.DLL from Program DLLs/)
game/Art/
game/Audio/
game/Data/
game/Movies/          (optional on disc, or copy here for full-HDD SETUP=4 operation)
game/SAVES/
```

The retail installer copies `Program DLLs/` into `<WINSYSDIR>`, while placing them alongside `MiB.exe` in `game/` keeps the folder self-contained. Never commit anything inside `game/`.

## Catalog, lift, check, and audit

Set `PCRECOMP` if your `pcrecomp` clone is not at `../pcrecomp`:

```sh
export PCRECOMP=/path/to/pcrecomp
```

Run the pipeline from the repository root:

```sh
python3 tools/catalog.py                     # -> work/mib.functions.json (4,875 functions, 95.5% .text)
python3 run_lift.py                          # -> src/recomp/gen/mib/ (13 chunks, 250,450 lines, ~5s)
python3 tools/check_lift.py --check-baseline # compiles 14/14 flat32 + 14/14 based64 + 60-leaf Unicorn difftest
```

Useful CLI options:

- **Point at an executable outside `game/`**:
  ```sh
  python3 tools/catalog.py --exe /path/to/MiB.exe --force
  python3 run_lift.py --exe /path/to/MiB.exe
  python3 tools/check_lift.py --exe /path/to/MiB.exe --check-baseline
  ```
- **Try an unregistered regional build** (e.g., US SouthPeak, DE, FR, RU):
  ```sh
  python3 run_lift.py --exe /path/to/MiB.exe --any-build
  ```
- **Select target architecture or sweep all eligible leaves in `check_lift.py`**:
  ```sh
  python3 tools/check_lift.py --arch flat32              # gcc -m32 only
  python3 tools/check_lift.py --arch based64             # 64-bit HLE_BASED only
  python3 tools/check_lift.py --count 419 --cases 50 --seed 7 --check-baseline
  ```
- **Force padded-pointer seeding** (automatically used if a build has stripped `.reloc`):
  ```sh
  python3 tools/catalog.py --force --padded-seeds
  ```

On the verified Italian 1.00 build, `tools/check_lift.py --check-baseline` reports `14 of 14` files compiled in both `flat32` and `based64`, `59 match, 1 known differ, 0 unexpected differ, 0 not reported` on the default 60-leaf sweep, and `[baseline] matches`.

All generated files stay inside `work/` and `src/recomp/`, which Git ignores.

Before every commit or push, run both repository hygiene checks:

```sh
python3 -B -m unittest discover -s tests -v
python3 "${PCRECOMP:-../pcrecomp}/tools/audit_repo.py" .
```

## Platform notes (Linux / WSL2 and Windows)

- **Linux / WSL2**:
  - `gcc -m32` (`gcc-multilib`) compiles flat 32-bit translation units (`-DRECOMP_FLAT_MEMORY`) and runs `difftest.py`.
  - 64-bit `gcc` compiles `HLE_BASED` translation units (`-DRECOMP_MEM_BASE=0x100000000000ull`), which is the recommended layout for 64-bit Linux `win32hle` builds where 64-bit `libavcodec` / `libavformat` (`MSVC` AVI decoding) and Vulkan dev libraries are available.
  - If `clang-cl` is installed on Linux without Windows SDK headers, pass `RECOMP_CC=gcc` when running `pcrecomp`'s own C compiler selftests.
- **Windows (Phase 2 `native32` target)**:
  - The static lift (`catalog.py` + `run_lift.py`) runs identically under Python 3.10+ on Windows.
  - Future Phase 2 `native32` host builds will target 32-bit x86 MSVC / `clang-cl` (`vcvarsall amd64_x86` + CMake/Ninja) using `${PCRECOMP}/runtime/native32/`.
