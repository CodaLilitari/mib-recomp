# Regional Editions, Multi-Language Support, and Build Fingerprinting

*Men in Black: The Game* (1997, Gigawatt Studios) shipped across multiple regional Windows PC CD-ROM releases — published by **Gremlin Interactive** in Europe (UK English, Italian, German, French, Russian) and **SouthPeak Interactive** in North America — as well as a playable **`MIBDEMO.EXE`** demo build.

This guide documents our measured findings across verified retail releases, the 5-language `RT_STRING` resource table embedded inside `MiB.exe`, how `--lang` and `MIBDEMO` mode work at runtime, and how to fingerprint and contribute additional regional copies.

---

## Verified Builds in `data/known-builds.json`

Both verified retail PC CD-ROM releases share the **exact same 10 Criterion RenderWare 2.1 DLLs** (100% SHA-256 byte-identical across `RWL21.DLL`, `RWDL8D21.DLL`, `RWDL8B21.DLL`, `RWDL6D21.DLL`, `RWDL6B21.DLL`, `RWDLMD21.DLL`, `RWDLMB21.DLL`, `RWDL6DHW.DLL`, `RWLDXF21.DLL`, and `Rwl3ds21.dll`), identical `MIB.bin` (`v1.00.37`) and `MIB.ini`, identical 224-function / 9-DLL import tables (84 `RWL21.DLL` ordinals), and intact `.reloc` sections:

| Build ID | Edition / Publisher | SKU / `setup.lid` | Executable | Size | PE Timestamp (UTC) | EntryPoint / `WinMain` | SHA-256 | Lift & Difftest Status |
| --- | --- | --- | --- | ---: | --- | --- | --- | --- |
| `retail-en-1.00` | English UK/EU PC CD-ROM (Gremlin Interactive) | `MIW1P2A0AAA2` / `0009` | `MIB.exe` | `498,688` B | `1997-10-28 17:49:39` | `0x00445390` / `0x00403020` | `165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7` | `4,859` EXE / `8,932` 3-module dispatch entries, `0` errors, `0` unimpl, `25/25` 3-module `flat32` + `based64`, 418 EXE entries reported (`0` unexpected diffs), live Linux boot verified |
| `retail-it-1.00` | Italian EU PC CD-ROM (Gremlin Interactive) | `MIW1P2F0AAA2` / `0010` | `MiB.exe` | `499,200` B | `1997-10-30 16:23:59` | `0x00445480` / `0x00403020` | `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731` | `4,866` EXE / `8,939` 3-module dispatch entries, `0` errors, `0` unimpl, `25/25` 3-module `flat32` + `based64`, 418 EXE entries reported (`0` unexpected diffs; baseline) |

### Three-Day Executable Lineage (`1997-10-28` → `1997-10-30`)

Cross-referencing the English UK/EU disc (`1997-10-28`), the two leftover binaries accidentally mastered inside Italian's `Data/` folder (`1997-10-29`, documented in [docs/dev-leftovers.md](dev-leftovers.md)), and the Italian retail root executable (`1997-10-30`) reconstructs the exact build progression:

1. **`1997-10-28 17:49:39 UTC` (`retail-en-1.00`, `MIB.exe`, `498,688` B)**: `.text` virtual size `0x51F16` fits beneath the `0x52000` page boundary, so `.rdata`/`.data`/`.idata`/`.rsrc`/`.reloc` all sit **`0x1000` bytes lower** than in Italian `MiB.exe`. `VS_FIXEDFILEINFO.dwFileFlags` is `0x01` (`VS_FF_DEBUG`, though still an optimized non-debug release build). On the disc, the 10 RenderWare DLLs live in **`Shared DLLs/`** rather than Italian's **`Program DLLs/`** (both folders are located automatically by `tools/catalog.py`, `run_lift.py`, `tools/fingerprint_build.py`, and the host runtimes).
2. **`1997-10-29 12:38:57 UTC` (`Data/MiBd.exe`, `1,226,240` B, SHA-256 `fab074591ebf230f54ad6796862af771d55e5254b6416ccdff0e430ce04afe7d`)** & **`12:39:16 UTC` (`Data/MiB.exe`, `499,200` B, SHA-256 `2cacdd69d30db0703f85f2021912c1abe8587c1f6208c62c20152d0c203151cf`)**: Present only on the Italian disc. Between Oct 28 and Oct 29, Gigawatt added `iswspace()` alongside `isspace()` in the text tokenizer (`0x00414000`, linking static CRT `iswspace` + `iswctype`) and expanded the CP1252 accented-character bitmap font mapper (`0x0043F4D0`), pushing `.text` past `0x52000` (`+0x1000` section shift).
3. **`1997-10-30 16:23:59 UTC` (`retail-it-1.00`, `MiB.exe`, `499,200` B)**: Differs from Oct 29 `Data/MiB.exe` by a single 5-instruction (`0x10` B) fix at `0x0042367D` adding `RwSetTextureFrame()` to texture restoration, plus PE/resource timestamps.

Startup logic (`WinMain` `0x00403020`, `InitPathsAndRegistry` `0x00412170`, `CDROM_EnsurePresent` `0x00402B90`, `DirectDraw_Init` `0x00406BC0`, `WinMM_Timer_Start` `0x004085C0`) is **instruction-for-instruction identical** between `retail-en-1.00` and `retail-it-1.00` (`673 / 673` instructions matched in `InitPathsAndRegistry`, including the undocumented `SETUP = 4` mode).

### Key VA Shift Reference (`retail-it-1.00` → `retail-en-1.00`)

Complete `671`-symbol verified maps exist for both builds in [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv) and [symbols/mib-en-1.00.csv](../symbols/mib-en-1.00.csv) (note that `28` MSVC linker-reordered `.rdata` vtables sit at non-uniform offsets rather than `-0x1000`). The `.text` rows below list exact 1-to-1 matched function-start ranges across all `2,174` matched starts (excluding IT-only CRT helpers `iswspace` at `0x00444AF0` and `iswctype` at `0x00449790`):

| IT v1.00 Start Range | EN v1.00 Start Range | Delta (`EN − IT`) | Matched Funcs | Examples |
| --- | --- | ---: | ---: | --- |
| `0x00401000..0x00414000` | `0x00401000..0x00414000` | `0x0` | `498` | `WinMain` (`0x00403020`), `WndProc` (`0x004066D0`), `DirectDraw_Init` (`0x00406BC0`), `InitPathsAndRegistry` (`0x00412170`) |
| `0x004142B0..0x004235D0` | `0x004142A0..0x004235C0` | `-0x10` | `389` | `CheatHandler` (`0x004148F0` → `0x004148E0`), `GameMgr_Init` (`0x004187C0` → `0x004187B0`), `GameMgr_Run` (`0x00419980` → `0x00419970`), `RenderWare_Init` (`0x0041DC00` → `0x0041DBF0`), `Object_SetupTexMaps` (`0x004235D0` → `0x004235C0`) |
| `0x004236B0..0x00423D90` | `0x00423690..0x00423D70` | `-0x20` | `6` | Texture / hit-reaction helpers (shifted after the Oct 30 `RwSetTextureFrame` fix at `0x0042367D`) |
| `0x00424510..0x00426C10` | `0x00424510..0x00426C10` | `0x0` | `35` | `Object_OnGotShot` (`0x004245F0`), `Object_SpawnExplosion` (`0x004249D0`), `Object_Read` (`0x00426C10`) |
| `0x00427320..0x0043F4D0` | `0x00427330..0x0043F4E0` | `+0x10` | `593` | `Object_Write` (`0x00427320` → `0x00427330`), `GameMain` (`0x0042EE40` → `0x0042EE50`) |
| `0x0043F7B0..0x00444A30` | `0x0043F6D0..0x00444950` | `-0xE0` | `262` | `Font_Read` (`0x0043F7B0` → `0x0043F6D0`), `RenderWare_RenderFrame` (`0x00440A40` → `0x00440960`), `RWL21.DLL` thunks, `__CxxFrameHandler` (`0x00443C40` → `0x00443B60`) |
| `0x00444B00..0x00449710` | `0x00444A10..0x00449620` | `-0xF0` | `141` | `WinMainCRTStartup` (`0x00445480` → `0x00445390`), `_except_handler3` (`0x00447604` → `0x00447514`) |
| `0x00449810..0x00453080` | `0x004496A0..0x00452F10` | `-0x170` | `250` | Remaining static MSVC 4.20 CRT (`CRT_stricmp` `0x00452190` → `0x00452020`, `thunk_KERNEL32_RtlUnwind` `0x00453080` → `0x00452F10`) |
| `.rdata`, `.data`, `.idata`, `.rsrc` | `.rdata`, `.data`, `.idata`, `.rsrc` | `-0x1000` | — | `vtable_GameMgr` (`0x00455200` → `0x00454200`), `g_Flags` (`0x0045BC18` → `0x0045AC18`), `g_TimerCheck` (`0x0045F508` → `0x0045E508`) |

---

## Embedded 5-Language `RT_STRING` Resource Audit

Every verified `MiB.exe` / `MIB.exe` executable ships **five complete Win32 resource language subtrees** across all five resource types (`RT_ICON`, `RT_DIALOG` ID `102`, `RT_STRING` blocks `1..3`, `RT_GROUP_ICON` ID `101`, and `RT_VERSION` ID `1`):

| LCID | Language | `RT_STRING` Count | Notes |
| --- | --- | ---: | --- |
| `0x0407` | German (`de-DE`) | 46 | 11 localized strings (CD prompt, HUD pickups, snapshot, cheats); 35 English |
| `0x0409` | English (`en-US`) | 46 | Master English table (identical across `retail-en-1.00` and `retail-it-1.00`) |
| `0x040C` | French (`fr-FR`) | 46 | 10 localized strings (`ID 37` kept English `'snapshot taken'`); 36 English |
| `0x0410` | Italian (`it-IT`) | 46 | 11 localized strings; 35 English |
| `0x0419` | Russian (`ru-RU`) | 46 | **100% identical to `0x0409` (English)** — placeholder copy of the English table |

### What Is Identical Across All 5 Languages (35 / 46 Strings)

- **IDs `1..30`, `32`, `33`, `45`**: Window title (`'Men In Black'`), DirectDraw/DirectSound/RenderWare/memory/WinMM error dialogs (including `ID 32` audio continue prompt and `ID 45` 256-color check) remain in English across all 5 LCIDs.
- **ID `34` (Fatal Error Footer)**: Contains the publisher support block — in both verified European releases this names **Gremlin Interactive Technical Support** (`email: help@Gremlin.co.uk`, `web: www.gremlin.co.uk`, `phone: 0114 2799020`, `fax: 0114 2738601`). North American **SouthPeak Interactive** pressings are expected to carry SouthPeak contact text here, which `tools/fingerprint_build.py` checks automatically.
- **ID `46` (Programmer Easter Egg)**: `'Robert Knaack and Michael Williams'` — displayed when typing the `KNAACK` / `WILLIAMS` cheat codes.
- **`RT_DIALOG` (ID `102`)** and **`VS_VERSION_INFO` (ID `1`)**: Byte-identical across all 5 LCIDs (`FileVersion 1.00` / fixed `1.0.0.36`, `CompanyName: Gigawatt Studios`, `Comments: "No aliens were harmed in the making of this product."`).

### All 11 Strings That Differ Across Languages

| ID | Purpose | `0x0409` (EN) & `0x0419` (RU) | `0x0410` (IT) | `0x0407` (DE) | `0x040C` (FR) |
| ---: | --- | --- | --- | --- | --- |
| 31 | CD-ROM prompt | `Please insert the Men in Black CDROM into drive.` | `Inserisci il CD-ROM Men in Black nel drive.` | `Bitte legen Sie die Men in Black CD-ROM ins Laufwerk.` | `Veuillez insérer le CD-ROM dans le lecteur de CD-ROM` |
| 35 | HUD item take | `%s taken` | `Utilizzo %s` | `%s genommen` | `%s ramassé` |
| 36 | HUD item pickup | `picked up %s` | `Acquisizione %s` | `%s aufgenommen` | `%s ramassé` |
| 37 | Screenshot toast | `snapshot taken` | `photo utilizzo` | `image genommen` | `snapshot taken` |
| 38 | Cheat (`KILLEM`) | `Cheat: Kill Villians` *(sic)* | `Codice: Uccidi i cattivi` | `Cheat: Töte Gegner` | `Cheat mode : Tuer ennemis` |
| 39 | Cheat (`GIVEME`) | `Cheat: All Weapons` | `Codice: Tutte le armi` | `Cheat: Alle Waffen` | `Cheat mode : Toutes armes disponibles` |
| 40 | Cheat (`LOADME`) | `Cheat: Unlimited Ammo` | `Codice: Munizioni illimitate` | `Cheat: Unbegrenzte Munition` | `Cheat mode : Munitions illimitées` |
| 41 | Cheat (`HEALME`) | `Cheat: Full Health` | `Codice: Piena salute` | `Cheat: Volle Gesundheit` | `Cheat mode : Santé restaurée` |
| 42 | Cheat (`PROTECTME`) | `Cheat: Invulnerable` | `Codice: Invulnerabilità` | `Cheat: Unverwundbar` | `Cheat mode : Invulnerabilité` |
| 43 | Cheat (`MOVEME`) | `Cheat: Go to level %s` | `Codice: Vai al livello %s` | `Cheat: Gehe zu Level %s` | `Cheat mode: Aller au niveau %s` |
| 44 | HUD item found | `Found %s` | `Ritrovamento %s` | `%s gefunden` | `%s trouvé` |

---

## Using `--lang` and Understanding Executable vs Disc Asset Localization

Both the Linux `win32hle` host (`src/runtime/mib_host.c`) and the Windows 32-bit `native32` host (`src/runtime/mib_win32_native.c`) accept:

```sh
--lang <auto|en|it|de|fr|ru>
```

- On x64, `--lang auto` checks the process locale, then the disc and install `Setup.lid` files. With no recognized preference or marker the Italian build now selects Italian. UK uses English. The [campaign client](campaign.md) selects the edition language explicitly.
- **`--lang en`** selects LCID `0x0409` inside `MiB.exe`'s `.rsrc` `RT_STRING` table when servicing `USER32!LoadStringA`, so HUD pickup/status toasts, cheat confirmations, and CD/system dialogs render in native English even when lifting an Italian, German, or French executable.
- **What `--lang` changes vs what comes from your retail disc assets**:
  - `RT_STRING` (`LoadStringA`) controls **runtime HUD notifications, cheat messages, CD prompt, and dialogs**.
  - **Main menu artwork, loading banner, in-world signs, inventory item names, spoken voice lines, and dubbed briefings** live in the disc's data files rather than `MiB.exe`:
    - `79` localized 2D `.BMP` images (`Art/Common/` menus & loading screen, `Art/Arctic/`, `Art/Amazon/`, `Art/HQ/`, `Art/Frales/28030000.BMP`)
    - `18` compiled `v1.00.37` `Data/*.bin` and `Data/*.mib` files (item/weapon names and menu hotspot rects; all `18` have identical byte sizes across EN and IT)
    - `653` localized voice/dialogue `.WAV` files under `Audio/` (`AgentJ/`, `AgentK/`, `AgentL/`, and root dialogue)
    - `14` dubbed cutscene `.AVI` files (`AMZ_B*`, `ARC_B*`, `NY_CJ`, `NY_IJ`, `SF_B*`, `SF_EJ`, `SG_FAIL`, `SG_PASS`; the other `30` AVIs including `PUB.AVI`, `TDL.AVI`, `GIGAWATT.AVI`, and `CREDITS.AVI` are byte-identical across EN and IT).
  - For a 100% English experience (menus, voice acting, cutscenes, and HUD), supply an English retail installation (`retail-en-1.00` or US SouthPeak) to `--game-dir` and `--cd-dir`.

---

## Supporting Other Regional Builds & `MIBDEMO.EXE`

### Lifting Any Regional Release (US SouthPeak, DE, FR, RU)

`MiB.exe` does **not** hardcode `"Gremlin Interactive"` in its registry lookup (`InitPathsAndRegistry` dynamically reads `PUBLISHER` from `HKLM\Software\Gigawatt Studios\<AppName>` and then opens `HKLM\Software\<PUBLISHER>\<AppName>\1.0`). Because both `mib-recomp` hosts (`src/runtime/mib_host.c` on Linux and `src/runtime/mib_win32_native.c` on Windows) accept `--publisher <name>` — and the Linux host also auto-detects Gremlin Interactive vs SouthPeak Interactive from `DATA.TAG` / `README.TXT` and seeds both registry trees — any regional PC release can be lifted and tested today:

```sh
python3 tools/catalog.py --game-dir /path/to/your-mib --force
python3 run_lift.py --game-dir /path/to/your-mib --any-build
```

Verify dual-architecture compilation and Unicorn leaf parity on your build with:

```sh
python3 tools/check_lift.py --game-dir /path/to/your-mib --arch both
```

Both UK and Italian 1.00 have a `--check-baseline` comparison. It chooses by the installed executable digest and requires the corresponding module hashes. A new edition needs its own measured values before it can claim a match.

### Playable Demo (`MIBDEMO.EXE`) & `--demo` Mode

**The October demo is a distinct build.** The [Apaja catalogue](https://apajalista.net/id?id=34904) lists an alternate magazine installer with an internal `MIB.EXE` of 419,840 bytes. Its SHA-256 is `00d7920ec65a7fc29cdf6878f26d7895696976bfa4211b2ef6d4f7b7565df0da`. Static inspection gives version 1.0.0.26, a PE timestamp of 1997-10-07 04:58:02 UTC, entry point `0x00443C60` and 83 RenderWare ordinal imports. Both companion DLLs used here match retail by SHA-256. The installer and demo were not executed. This build stays outside the verified retail list. Passing `--demo` to a retail lift tests the retail mode only. See [OpenMIB](https://github.com/CodaLilitari/OpenMIB) for the data comparison.

Inside `InitPathsAndRegistry` (`0x0041220F` in both verified builds), the game splits `GetModuleFileNameA(NULL)` via `_splitpath`:

- When the executable basename equals **`MIBDEMO`** (case-insensitive), the engine switches its registry app name from `"Men in Black"` to **`"Men in Black Demo"`** and sets **`g_Flags |= 0x1000`**, bypassing `CDROM_EnsurePresent` automatically.
- `tools/catalog.py`, `run_lift.py`, `tools/fingerprint_build.py`, the Linux `win32hle` host (`src/runtime/mib_host.c`), and the Windows `native32` host (`src/runtime/mib_win32_native.c`) all auto-discover either `MiB.exe` or `MIBDEMO.EXE` inside `--game-dir` (or via `--exe` where supported).
- On both hosts (`src/runtime/mib_host.c` and `src/runtime/mib_win32_native.c`), passing `--demo` forces `MIBDEMO.EXE` mode (reporting `MIBDEMO.EXE` to `GetModuleFileNameA` and seeding both `"Men in Black"` and `"Men in Black Demo"` registry keys) to exercise the engine's native `g_Flags |= 0x1000` no-CD path cleanly.

---

## Fingerprinting & Contributing a New Build

Run `tools/fingerprint_build.py` against your own legally obtained installation or disc folder:

```sh
python3 tools/fingerprint_build.py --game-dir /path/to/your-mib
```

It inspects `MiB.exe` / `MIBDEMO.EXE` and any companion RenderWare DLLs (`RWL21.DLL`, `RWDL*.DLL` in the root, `Program DLLs/`, or `Shared DLLs/`), reports SHA-256 / SHA-1 / MD5, PE timestamp, linker/CRT profile, `VS_VERSION_INFO`, embedded `RT_STRING` LCIDs, publisher markers (`Gremlin Interactive` vs `SouthPeak Interactive` vs `MIBDEMO`), and checks against [data/known-builds.json](../data/known-builds.json).

Useful flags:

| Flag | Effect |
| --- | --- |
| `--game-dir <dir>` | Installed game or extracted disc directory (default: `$MIB_GAME_DIR` or `./game`) |
| `--exe <path>` | Inspect a specific executable directly |
| `--show-strings` | Dump all `RT_STRING` IDs that vary across embedded LCIDs |
| `--emit-known-build` | Output only a clean JSON block ready to paste into `data/known-builds.json` |
| `--json` | Emit the full structured fingerprint report as JSON |

To contribute a verified regional build (such as the US **SouthPeak Interactive** edition, German, French, Russian, or **`MIBDEMO.EXE`**):

1. Run `python3 tools/fingerprint_build.py --game-dir /path/to/your-mib --emit-known-build`.
2. Lift and check your build with `tools/catalog.py`, `run_lift.py --any-build`, and `tools/check_lift.py --arch both`.
3. Open a pull request adding **only** the derived metadata JSON entry to [data/known-builds.json](../data/known-builds.json) (never include game binaries, assets, or lifted C files).
