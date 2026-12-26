# Development Leftovers, Cut Content & Debug Artifacts

Clean-room forensic audit of uncompiled development scripts, cut assets, secret character definitions, stray build files, leftover executables, and embedded debug metadata shipped on the Italian 1.00 PC CD-ROM of *Men in Black: The Game* (1997, Gigawatt Studios / Gremlin Interactive, SKU `MIW1P2F0AAA2`).

Unless noted otherwise, all counts, timestamps (UTC), SHA-256 hashes, and virtual addresses are measured directly from the retail disc image (`4,791` files, ISO mastered `1997-10-31`) and the verified root executable `MiB.exe` (`499,200` bytes, PE timestamp `1997-10-30 16:23:59 UTC`, ImageBase `0x00400000`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`). Verified runtime symbols are tracked in [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv) and architecture context lives in [bringup.md](bringup.md).

## Summary of Findings

| Category | Retail Disc Artifacts | Key Measured Findings |
| --- | --- | --- |
| **Secret player config (`AgentX`)** | `Data/AgentX.ply`, `Data/AGENTX.bin`, `Art/3D/AGENTX.{cem,cea,RWH}`, `Art/3D/Textures/head_{f,b}.bmp` | Complete playable cheat character (`AGENTX` code in `CheatHandler` `0x00415916`) mapping photographic front/back developer head textures onto Agent J's 36-tag skeleton; forked from an earlier `AgentJ.ply` stat tuning pass and wired into mission briefing/intro tables across all 8 `.mib` files. |
| **Uncompiled plain-text scripts** | `733` text scripts under `Data/` (`8` `.lvl`, `92` `.scn`, `228` `.sht`, `383` `Common/*.dat`, `1` stray `Arctic/1322XXX.dat`, `10` `.wpn`, `6` `.itm`, `5` `.ply`) | Shipped alongside all `32` compiled `v1.00.37` binaries (`MIB.bin`, `8` `.mib`, `23` `.bin`). Exposes 3-era studio history (`Insomniac Studios, Inc.` -> `Chronic Entertainment, Inc.` -> `Gigawatt Studios Inc.`), `1` cut scene (`Frales/289.scn`), `31` unreferenced `.sht` files (incl. clickable level-select cheat screen `HQ/1069.sht` + `Art/HQ/LvlCheat.bmp` and demo teaser `NewYork/1149.sht` + `Art/Common/Demo1.bmp`), `76` unreferenced `Common/*.dat` definitions, active leftover `debugtext`/`debugvalue` compiled into `NEWYORK.mib`, and `1` missing `.cea` + `31` missing `.wav` shipping references. |
| **Leftover executables in `Data/`** | `Data/MiBd.exe` (`1,226,240` B), `Data/MiB.exe` (`499,200` B) | Both shipped inside `Data/` (and installed by `Max and Std install`). `Data/MiBd.exe` (`1997-10-29 12:38:57 UTC`) is an unstripped MSVC 4.20 debug build embedding `163` `C:\Projects\` source/PDB paths, `44` extra `RWL21.DLL` debug/authoring imports (`128` vs `84`), and command-line debug verbosity parsing. `Data/MiB.exe` (`1997-10-29 12:39:16 UTC`) differs from the Oct 30 retail `MiB.exe` by a single 5-instruction (`0x10`-byte) `RwSetTextureFrame` bugfix at `0x0042367D`. |
| **RenderWare 3D sources & dev batch files** | `2` `.RWX`, `4` `.RWV`, `147` `.RWH`, `2` `Audio/*.BAT` | Leftover plain-text 3D Studio -> RenderWare sources (`V050M000` Chubby, `V155M000` Frales transforming bug, `V250M141` Frales human-form bug), `147` `3ds2rwx V2.0a` tag headers (`1` orphan `V261M000.RWH` with no `.cem`), and `2` batch audio conversion scripts (`282` `wc *.WAV /r22050 /m /16` commands, `100%` of referenced WAVs present). |
| **Stray unindexed WAV (`Audio/BBBBBB.wav`)** | `Audio/BBBBBB.wav` (`306,728` B, omitted from `data1.cab`) | Mastered `1997-10-31 16:24:12 UTC` with zero game references and unique SHA-256, yet proven mathematically (`r = 1.000000`, identical `17,996` zero crossings, identical RIFF/`fmt `/`smpl` loop chunk) to be the exact `+3.44 dB` (`1.4858x`) peak-normalized duplicate of `Audio/28310100.wav` (Frales Island's `Ocean` ambient loop). |
| **`RWDL6DHW.DLL` NB09 debug overlay** | `Program DLLs/RWDL6DHW.DLL` (`169,428` B debug payload) | Legacy `1996-07-22` RenderWare `2.01 MR1` S3 ViRGE HW driver retaining full CodeView `NB09` symbols: `202` modules (`3` C driver sources + `21` `corel.lib`/`rendl6d.lib` objects), `929` global publics (`195` RW/S3 symbols), `93` driver procs, and `1,108` type records (`47` RenderWare/S3 internal structs). |

---

The scripts contain editable game logic and data. The debug executable contains C++ filenames and paths. We found no corresponding C++ implementation files on this image.

## 1. `AgentX.ply` and Player Configuration Audit

### 1.1 Comparison of All Five `.ply` Configs and Compiled `AGENT*.bin` Files

All five plain-text player configurations under `Data/` compile 1-to-1 into `v1.00.37` `Player File` binaries (`Data/AGENT*.bin`, all stamped `1997-10-30`). Every `.ply` file declares `object 25 Player`, `scale 1.0`, `AttackType 0`, `JumpInfo 0.15 -0.06 -0.05 0.05`, and identical block percentages (`75 / 50 / 30 / 15 / 15` across attack types `0..4`).

| Property | `AgentJ.ply` | `AgentJNY.ply` | `AgentK.ply` | `AgentL.ply` | `AgentX.ply` |
| --- | --- | --- | --- | --- | --- |
| **Plain-text size / lines** | `10,085` B / `376` | `9,553` B / `375` | `8,536` B / `325` | `8,576` B / `323` | `9,048` B / `333` |
| **Compiled `.bin` size** | `30,746` B (`AGENTJ.bin`) | `20,358` B (`AGENTJNY.bin`) | `30,857` B (`AGENTK.bin`) | `30,607` B (`AGENTL.bin`) | `30,621` B (`AGENTX.bin`) |
| **Plain-text mtime (UTC)** | `1997-10-29` | `1997-10-15` | `1997-10-15` | `1997-10-15` | `1997-10-15` |
| **Model (`HighPoly` -> `.cem`)** | `P250M000.cem` (`v1.0.2`) | `P253M000.cem` (`v1.0.2`) | `P251M000.cem` (`v1.0.2`) | `P252M000.cem` (`v1.0.2`) | **`AGENTX.cem` (`v1.0.3`)** |
| **Model on disc (`.cem` / `.rwh`)** | Yes / Yes | Yes / Yes | Yes / Yes | Yes / Yes | **Yes (`68,244` B) / Yes (`1,112` B)** |
| **Animation set (`.cea`)** | `40` `P250m*.cea` (`40/40` on disc) | `39` `P250m*.cea` (`39/39` on disc) | `41` `P251m*.cea` (`41/41` on disc) | `41` `P252m*.cea` (`41/41` on disc) | **`40` `P250m*.cea` (`40/40` on disc)** |
| **Spin speeds (Stand/Walk/Quick)** | `9.0 / 7.0 / 13.0` | `9.0 / 7.0 / 13.0` | `9.0 / 7.0 / 13.0` | `9.0 / 7.0 / 13.0` | **`7.0 / 5.0 / 11.0`** |
| **JumpForward / JumpHigh** | `0.20 / 0.36` | `0.27 / 0.38` | `0.22 / 0.35` | `0.22 / 0.35` | `0.20 / 0.36` |
| **Melee damage (strong/left/right)** | `10 / 20 / 15` | `10 / 20 / 15` | `10 / 15 / 20` | `25 / 10 / 15` | **`20 / 10 / 15`** |
| **Resistances (types 0/1/2/3)** | `0 / 0 / 20 / 20` | `0 / 0 / 0 / 0` | `20 / 0 / 0 / 0` | `-15 / 0 / 0 / 0` | **`0 / 0 / 0 / 0`** |
| **KickNode** | `TAG_footr_01` | `TAG_footr_01` | `tag_footl_01` | `tag_Lfootr` | `TAG_footr_01` |
| **InventoryBackdrop** | `m800t002.bmp` | `m800t001.bmp` | `m800t003.bmp` | `m800t004.bmp` | `m800t002.bmp` (Agent J) |
| **AudioDirectory / PlaySounds** | `AgentJ` (`12/12` found) | `AgentJ` (`12/12` found) | `AgentK` (`12/12` found) | `AgentL` (`10/12`; missing `hit3.wav`, `hit4.wav`) | `AgentJ` (`12/12` found) |
| **Equipped weapons** | `Gun01.wpn`, `Neural.wpn` | `Data\pistol.wpn` | `Gun01.wpn`, `Neural.wpn` | `Gun01.wpn`, `Neural.wpn` | `Gun01.wpn`, `Neural.wpn` |
| **Notable differences** | Adds `frame 19` `Injector` msg on `P250m033`; `26` commented debug `#equip` lines | Plainclothes NY James; lacks `13610101.wav` syringe sound | Only agent with `+20` melee resistance | `disable glasses`; `-15` melee resistance; `hit3`/`hit4` absent on disc | Earlier fork of `AgentJ.ply`; lacks `frame 19` `Injector` msg and `#equip` list |

### 1.2 Identity, Assets, and Runtime Wiring of `AgentX`

1. **Who `AgentX` is**: `AgentX` is a fully shipped, playable **developer easter-egg character** built by swapping Agent J's head textures for a real studio photograph of a Gigawatt Studios team member:
   - `Art/3D/AGENTX.cem` (`68,244` B, header `Gigawatt Studios / Men In Black v1.0.3 / Model File`, `1997-10-14`) and `Art/3D/AGENTX.RWH` (`1,112` B, `1997-09-09`, generated from `<AGENTX.3DS>` by `3ds2rwx V2.0a`) share the exact 36-tag humanoid hierarchy of Agent J (`TAG_pelvis` through `TAG_node_c`, including `TAG_glasses`).
   - Inside `AGENTX.cem`'s `TELT`/`STNG` texture list, the body reuses Agent J's black-suit textures (`P250T020`, `P250T030`, `P250T031`), while Agent J's head textures (`P250t010.bmp`, `P250t011.bmp`) are replaced by **`HEAD_F`** and **`HEAD_B`**. Both exist on disc as `Art/3D/Textures/head_f.bmp` and `Art/3D/Textures/head_b.bmp` (`17,462` B each, `128x128` 8-bit indexed BMPs): front and back photographic portraits of a fair-skinned man with tousled dark-brown hair, a soul patch, and a dark collared shirt against a white studio backdrop.
   - An unused companion animation `Art/3D/AGENTX.cea` (`49,176` B, `v1.0.3`) also ships on disc, though `AgentX.ply` and `AGENTX.bin` drive the character using Agent J's full `40`-file `P250m*.cea` animation bank (all `40/40` present on disc) and `Audio/AgentJ/` voice bank (all `12/12` referenced sounds present).
2. **Lineage from an earlier `AgentJ.ply`**: Diffing `AgentX.ply` (`1997-10-15`) against `AgentJ.ply` (`1997-10-29`) confirms `AgentX.ply` was cloned before Agent J's late-October tuning pass. `AgentX` retains slower turn rates (`7.0 / 5.0 / 11.0` vs `9.0 / 7.0 / 13.0`), swapped `strong`/`left` melee damage (`20 / 10` vs `10 / 20`), zero weapon resistances (`0 / 0` vs `20 / 20`), and omits the `frame 19` `Injector` cleanup message added to `AgentJ.ply`'s syringe animation (`P250m033.rwv`).
3. **Executable (`MiB.exe`) cheat integration**: Disassembly of `CheatHandler` (`0x004148F0`) in `MiB.exe` confirms `AGENTX` is an active built-in cheat code alongside `AGENTJ`, `AGENTK`, and `AGENTL`:
   - Typing **`DOUGMATIC`** (`0x004150C1`, string at `0x0045BF88`) enables cheat mode (`CheatsEnabled`, plays `CHEATS.WAV`, prints `"Cheats enabled."`).
   - Once enabled, `CheatHandler` matches **`KILLEM`** (`0x004151B7`), **`GIVEME`** (`0x00415277`), **`LOADME`** (`0x0041533A`), **`HEALME`** (`0x004153FD`), **`PROTECTME`** (`0x004154C0`), **`MOVEME`** (`0x00415583`), character-swap codes **`AGENTJ`** (`0x004155F8`), **`AGENTK`** (`0x00415702`), **`AGENTL`** (`0x0041580C`), **`AGENTX`** (`0x00415916`), programmer credit easter eggs **`KNAACK`** (`0x00415A33`) and **`WILLIAMS`** (`0x00415ABB`, invoking `RT_STRING` ID 46: `"Robert Knaack and Michael Williams"`), and an 8-entry level-warp table at `0x0045BEB0..0x0045BECF` (`AMAZON`, `ARCTIC`, `FRALES`, `HQ`, `NEWYORK`, `GALLERY`, `TEMPLE`, `UNDERGND`, iterated backward at `0x00415B43..0x00415CD5`).
   - Both character swaps and level warps explicitly suppress execution when `"NEWYORK"` is involved (because New York requires plainclothes `AgentJNY`). As a minor copy-paste quirk in `CheatHandler`, `AGENTX` triggers `CHEATS.WAV` **twice** when used outside New York (`0x00415945` unconditionally before the `"NEWYORK"` guard and again at `0x004159D2` after it).
4. **Compiled `.mib` and `.lvl` references**: `AgentX` is formally integrated into the mission movie tables so playing as Agent X does not fail cutscene lookups:
   - `Data/Amazon.lvl`, `Data/Arctic.lvl`, and `Data/Frales.lvl` carry active `IntroMovie AgentX 0 <AgentJ intro AVI>` entries (`Amz_IJ.avi`, `Arc_IJ.avi`, `SF_IJ.avi`), while `Data/Temple.lvl` has `#IntroMovie AgentX 0 Amz_IJ.avi` commented out and `Amazon.lvl`/`Arctic.lvl` comment out `#OutroMovie AgentX 1 Amz_BJ.avi` / `Arc_BJ.avi`.
   - All **8** compiled `Data/*.mib` files embed `AGENTX` three times in their shared briefing movie table alongside `ARC_BJ.AVI`, `AMZ_BJ.AVI`, and `SF_BJ.AVI`, plus a fourth hit in `AMAZON.mib`, `ARCTIC.mib`, and `FRALES.mib` for their intro movies.
5. **Prototype & cut player definitions in `Data/Common/`**:
   - `Data/Common/JANEWAY.DAT` (`2,308` B, unreferenced) declares `object 25 Player` using an extinct early model prefix `P010m000.rwx` and animations `P010m001..360.rwv` (none of `P010*` exist on disc) — an early prototype player configuration preceding the final `P250..P253` numbering.
   - `Data/Common/EvilJ.dat` (`9,928` B, unreferenced) defines `object 22 EvilJ` on Agent J's `P250m000.rwx` model, annotated as Agent J's evil twin adversary.
   - `Data/Common/Agenth.dat` (`4,073` B, unreferenced) defines `object 24 AgentH` on `V260m000.rwx` with `HoldWeapon Gun01`.

---

## 2. Plain-Text Scripts vs Compiled `v1.00.37` `.mib`/`.bin` Audit

### 2.1 Complete Inventory and Studio / Binary Version Progression

The retail disc ships **`733` plain-text source scripts** under `Data/` alongside **`32` compiled `v1.00.37` binary data files** (`MIB.bin`, `8` `Data/*.mib`, `23` `Data/*.bin`). Exact case-insensitive counts:

- **Plain-text sources**: `8` `Data/*.lvl`, `92` `Data/<Level>/*.scn`, `228` `Data/**/*.sht` (`225` level shots + `3` root UI shots `9000.sht`, `9800.sht`, `9805.sht`), `383` `Data/Common/*.dat`, `1` stray shot backup `Data/Arctic/1322XXX.dat`, `10` `Data/*.wpn`, `6` `Data/*.itm`, `5` `Data/*.ply`.
- **Compiled binaries**: `1` root `MIB.bin` (`Game Manager File`), `8` `Data/*.mib` (`Level File`, all compiled `1997-10-30 23:10..23:12 UTC`), and `23` `Data/*.bin` (`10` `Weapon File`, `5` `Player File`, `5` `Item File`, `3` `Shot File`, compiled `1997-10-30 23:12` through `1997-10-31 00:56 UTC` for `9000.bin`).

Note on `Data/Shotgun.itm` vs `Data/ShotGun.wpn`: `Data/Shotgun.itm` (`1,655` B, `1997-10-02 17:05 UTC`) and `Data/ShotGun.wpn` (`1,655` B, `1997-10-15 12:43 UTC`) are **byte-for-byte identical** (`SHA-256` prefix `353346d5cfb14027`, declaring `object 41 ShotGun`), explaining why `6` `.itm` + `10` `.wpn` sources compile cleanly into `5` Item `.bin` + `10` Weapon `.bin` files (`SHOTGUN.bin` is a `Weapon File`).

#### Binary Format Header Progression (`Art/3D/` and `Data/`)

| File Group | File Count | ASCII Header Banner | Version | Notes |
| --- | ---: | --- | --- | --- |
| `Art/3D/*.cea` (earlier batch) | `485` | `Chronic Entertainment Inc.` / `Men In Black` / `Animation File` | `v1.0.2` | `1997-10-14` mtime; explains `.cea` ("Chronic Entertainment Animation") |
| `Art/3D/*.cem` (earlier batch) | `122` | `Chronic Entertainment Inc.` / `Men In Black` / `Model File` | `v1.0.2` | `1997-10-14` mtime; explains `.cem` ("Chronic Entertainment Model") |
| `Art/3D/*.cea` (later batch) | `148` | `Gigawatt Studios` / `Men In Black` / `Animation File` | `v1.0.3` | Includes `AGENTX.cea`, `B070..B090`, `E040..E050`, late creature/prop updates |
| `Art/3D/*.cem` (later batch) | `24` | `Gigawatt Studios` / `Men In Black` / `Model File` | `v1.0.3` | Includes `AGENTX.cem`, `P250L000.cem`, `V104M000.cem`, `V151M000.cem` |
| `MIB.bin` | `1` | `Gigawatt Studios` / `Men in Black` / `Game Manager File` | `v1.00.37` | Compiled from an unshipped master game config (not present in plain text on disc) |
| `Data/*.mib` | `8` | `Gigawatt Studios` / `Men in Black` / `Level File` | `v1.00.37` | `AMAZON`, `ARCTIC`, `FRALES`, `GALLERY`, `HQ`, `NEWYORK`, `TEMPLE`, `UNDERGND` |
| `Data/*.bin` | `23` | `Gigawatt Studios` / `Men in Black` / `{Weapon,Player,Item,Shot} File` | `v1.00.37` | `10` Weapon, `5` Player, `5` Item, `3` Shot (`9000`, `9800`, `9805`) |

#### Studio Name & Copyright Evolution in Plain-Text Scripts (`733` Files)

Scanning header comments across all `733` plain-text scripts traces three consecutive studio names used during production (`1996`–`1997`):

| Copyright / Studio Notice Pattern | Script Count | Where Found |
| --- | ---: | --- |
| `copyright 1996, Insomniac Studios, Inc.` | `221` | Most `.sht` templates across all 8 levels + `9000.sht`, `9800.sht`, `Arctic/1322XXX.dat` |
| `Insomniac Studios Inc.` / `Copyright (c) 1997 - All Rights Reserved.` | `89` | `Data/Common/t06..t17`, `tar06..tar17`, `targ01..targ17`, `target01..target17`, `Probe1.dat`, `Probe14.dat` |
| `copyright 1997, Insomniac Studios, Inc.` | `6` | Late HQ shots (`HQ/1014.sht`, `1069.sht`, `1071.sht`, `1081.sht`, `Copy of 1081.sht`, `Good1081.sht`) |
| `copyright 1996, Chronic Entertainment, Inc.` | `1` | `Data/9805.sht` |
| `Chronic Entertainment Inc.` / `Copyright (C) 1997 - All Rights Deserved` | `1` | `Data/NewYork/109.scn` *(carries the typo "Deserved")* |
| `Gigawatt Studios Inc.` / `Copyright (C) 1997 - All Rights Deserved` | `8` | All 8 `Data/*.lvl` level manifests *(all 8 carry the typo "Deserved")* |

*(Note: "Insomniac Studios, Inc." here is Gigawatt Studios' own 1996 pre-rebrand working name, distinct from Insomniac Games.)*

### 2.2 Cut Scenes, Unreferenced Shots, and Backup Files

Cross-referencing `.lvl` -> `.scn` -> `.sht` graphs against all `8` compiled `.mib` files reveals `0` missing `.scn`/`.sht`/`.dat` dependencies in the active plain-text graph, but significant cut and backup material left on disc:

1. **Unreferenced scene (`1` of `92` `.scn` files)**:
   - `Data/Frales/289.scn` (references `Data/Frales/2891.sht`, reusing backdrop `Art/Frales/28860000.bmp` and referencing `FralesChubby1` + shot transitions to `2885`). Neither `289.scn` nor `2891.sht` is listed in `Frales.lvl`.
2. **Unreferenced shots (`31` `.sht` files not referenced in any `.scn`, plus `Frales/2891.sht`)**:
   - **Developer level-select cheat screen (`Data/HQ/1069.sht`, `1997-10-15`, commented out in `HQ/106.scn`)**: Loads **`Art/HQ/LvlCheat.bmp`** (`640x480` 8-bit BMP, still present on disc!) displaying 5 clickable level thumbnails mapped via `message 794 GameMgr <Level> 0 0` to `Arctic`, `Undergnd`, `NewYork`, `Amazon`, and `Frales`. Not compiled into `HQ.mib`.
   - **Playable-demo teaser screen (`Data/NewYork/1149.sht`, `1997-10-15`, commented out in `NewYork/114.scn`)**: Displays **`Art/Common/Demo1.bmp`** (`640x480` 8-bit BMP, still present on disc — a 3x3 level collage captioned *"MIB / MEN IN BLACK / COMING SOON / GIGAWATT STUDIOS"* — and also referenced inside `MIB.bin`), plays `Gigawatt.avi`, and exits the demo.
   - **Internal workstation asset paths**: Three unreferenced Arctic shots (`Arctic/1275.SHT`, `Arctic/1312.SHT`, `Arctic/1313.SHT`) still point to an unmapped developer directory `Assets\Matic\310\3101\2D\31011200.bmp` (matching the "Matic" naming seen in the `DOUGMATIC` cheat code).
   - **Cut camera angles & rooms (`23` `.sht` files)**: `HQ/1014.sht` (commented in `101.scn`), `HQ/1033.sht`, `HQ/1034.sht` (whose backdrops `10330000.bmp`/`10340000.bmp` were deleted), `Arctic/{1222,1224,1227,1256,1272,1273,1276,1277,1292,1293,1333}.SHT` (`1256`/`1292` commented in `125.scn`/`129.scn`), `Amazon/{1534,1535,1536,1552}.SHT`, `Temple/{1622,1632,1633}.sht`, and `Frales/{2822,2823}.sht` (whose backdrops were later reused in `2811.sht`/`2851.sht`). Additionally, `Gallery/105.scn` comments out three deleted shots `1052.sht..1054.sht`, and `NewYork/109.scn` leaves a template placeholder `#shot filename.sht`.
   - **Stray developer backup copies (`4` files)**:
     - `Data/HQ/Good1081.sht` and `Data/HQ/Copy of 1081.sht`: **byte-for-byte identical** (`12,338` B, `1997-10-26 17:59 UTC`) snapshots of `HQ/1081.sht` before its `1997-10-30 00:33 UTC` revision (`16,989` B).
     - `Data/Amazon/X1641.sht` (`16,250` B, `1997-08-15`): older draft of `Amazon/1641.SHT` (`11,691` B, `1997-10-15`).
     - `Data/Arctic/1322XXX.dat` (`5,868` B, `1997-09-11`): older backup of `Arctic/1322.sht` (`4,867` B, `1997-10-15`) saved with a `.dat` extension inside `Data/Arctic/`.

### 2.3 Compiled vs Plain-Text & Disc Asset Reconciliation

Comparing every asset filename string embedded in all `32` compiled binaries (`MIB.bin` + `Data/*.mib` + `Data/*.bin`) plus `MiB.exe` against the `733` plain-text scripts and the raw disc filesystem yields an exact reconciliation:

| Asset Class | On Disc | Referenced in Compiled `.mib`/`.bin` | In Compiled Only (Not in Plain Text) | On Disc Only (Not in Compiled / `MiB.exe`) | In Compiled Yet Missing From Disc |
| --- | ---: | ---: | ---: | ---: | ---: |
| **3D Models (`.cem`)** | `146` | `92` | `0` | **`54`** | `0` |
| **3D Animations (`.cea`)** | `633` | `472` | `0` | **`162`** | **`1`** (`v152m400.cea`) |
| **Cutscene Videos (`.avi`)** | `44` | `38` (+`3` EXE-only) | `11` (`PUB`, `TDL`, 9 `*_B[JKL].AVI`) | **`3`** (`D_NYFLL1`, `D_SHOT2`, `MIB_GEN`) | `0` |
| **Audio WAVs (unique names)** | `570` (`896` files) | `447` | `0` | **`150`** unique names | **`31`** |
| **2D Art BMPs (excl. `3D/Textures`)** | `1,510` | `1,533` (incl. shared names) | `17` (`M910T000..011`, `MIBFONT1..5`) | **`162`** | — |
| **3D Model Textures (`Art/3D/Textures`)** | `301` | — | — | **`49`** (not in any `.cem` `STNG` or `.mib`/`.bin`) | — |
| **Actor/Object Scripts (`Common/*.dat`)** | `383` | `307` reachable | — | **`76`** unreferenced | `0` |

Key findings from the reconciliation:

1. **Compiled-only assets (`17` BMPs, `11` AVIs)**: Every single compiled-only asset comes from unshipped master metadata compiled into `MIB.bin` (`PUB.AVI`, `TDL.AVI`, loading animation frames `M910T000..011.BMP`, and bitmap fonts `MIBFONT1..5.BMP`) and the shared 9-entry briefing table (`{AMZ,ARC,SF}_B{J,K,L}.AVI`) injected into all `8` `.mib` files.
2. **Cut weapons, items, creatures, and LODs (`76` `.dat`, `54` `.cem`, `162` `.cea`, `49` textures)**:
   - **Cut Arctic & Amazon gameplay items/weapons**: `MACHETTE.DAT` (`O090M000.cem`, "Miner 4 Machette", `TAG_w7grip01`/`TAG_w7edge01`), `SPIKESHO.DAT` (`O100M000.cem`, Arctic spiked snowshoes, `TAG_snwshuz1`/`TAG_snwshuz2`), `O420M000.cem` (dog food prop, `TAG_dogfud01..03`), `W100M000.cem` (prod weapon, `TAG_prodhand`/`TAG_prodball`), `W110M000.cem` (`TAG_chubgun`/`TAG_chubxhr`), and `A020M000.cem` (`TAG_d4ammo01`).
   - **Cut enemies & NPCs**: `RABDOG01..07.DAT` (seven Arctic "Rabid Dog" variants scripted to run across snowdrifts), `EvilJ.dat`, `JANEWAY.DAT`, `Agenth.dat`, `Bug1.dat` / `BugGun.dat`, `PlatSG0..4.dat` (unused Shooting Gallery platforms), plus unused character/prop models `V011`, `V013`, `V053`, `V104`, `V151`, `V200`, `V201`, `V270`, `V274`, `V431`, `V701`, and twenty unused Shooting Gallery target variants `V502M000..V521M000.cem` (`V500`/`V501` are the two used in `Gallery`).
   - **Disabled Low-Poly LOD models (`5` `.cem` files)**: `P250L000.cem` (`v1.0.3`), `P251L000.cem`, `P252L000.cem`, `V250L000.cem`, and `V260L000.cem` (`v1.0.2`). Every `LowPoly` directive in the player and actor scripts was commented out before shipping, leaving all 5 low-poly meshes and their `*.cea` files unused.
   - **Unused 3D textures (`49` BMPs)** include an unused `SLIME.BMP` / `SLIME1..3.BMP` / `SLIMEMSK.BMP` animated slime texture set and `E010t003/004.bmp`.
   - **Unused cutscenes (`3` AVIs, `320x240`, `15.0 fps`)**: `D_NYFLL1.AVI` (`1,630,858` B, `5.00 s`, commented out in `NewYork/1172.sht`), `D_SHOT2.AVI` (`1,483,110` B, `5.67 s`, zero script references), and `MIB_GEN.AVI` (`1,568,784` B, `5.13 s`, commented out in `NewYork/1191.sht`, `Amazon/1821.sht`, and `Undergnd/1432.sht`).
3. **Shipping retail broken asset references**:
   - **Missing compiled `.cea` (`1`)**: `v152m400.cea` is compiled into both `FRALES.mib` and `TEMPLE.mib` (via `Common/bug.dat` and `Common/Fbug03.dat`), yet `Art/3D/` contains only `V152M070`, `V152M320`, `V152M330`, `V152M340`, and `V152M360.cea`.
   - **Missing compiled `.wav` (`31`)**: Includes filename typos compiled straight into level binaries (`1281200.wav` in `AMAZON.mib` missing a digit vs `12812002.wav`; `ampv68.wav` in `AMAZON.mib` missing the leading zero vs `ampv068.wav`), cut music tracks (`mibthem3.wav` in `GALLERY.mib`, `song6.wav` in `NEWYORK.mib`), unshipped voice/SFX lines (`10410001..0004/0100.wav`, `10510100.wav`, `hqvv016a.wav`, `20110101.wav`, `prst001..003.wav`, `francon4.wav`, `rough04b.wav`, `nyvv015.wav`, `ampv005/045.wav`, `arpv029/042.wav`, `11110201.wav`, `12110001.wav`, `13110200.wav`, `13210001/0101.wav`, `13310102/0104.wav`, `14620201.wav`, `16010100.wav`), plus `AgentL.ply`/`AGENTL.bin` referencing `hit3.wav` and `hit4.wav` while `Audio/AgentL/` only ships `hit1.wav` and `hit2.wav`.

### 2.4 Developer Notes, Localization Traces, and Leftover Debug Directives

- **Active debug directives compiled into retail `NEWYORK.mib`**: `Data/NewYork/1121.sht` (lines 34–35) leaves active **`debugtext BombRoom =`** and **`debugvalue BombRoom`** statements enabled. Inspection of `Data/NEWYORK.mib` confirms the literal string `"BombRoom ="` was compiled directly into the retail binary (rendered in debug builds via `CmdDebugText` / `CmdDebugValue`, ignored in release builds).
- **Staff mentions & candid comments**:
  - `Data/SMG.wpn` and `Data/Common/SMG.DAT` carry a note attributing a design decision to **"Matt"** (stating the SMG will never be used by a player).
  - `Data/Frales/2961.sht` credits **"Skip"** for a boss-fight shot transition trigger (`SkpChub1.dat`, `skipgry1.dat`, `skpfrg1/3.dat`, `skpprob*.dat` share the `Skp` prefix).
  - Twenty-eight Probe actor scripts (`AMProbe1..5.dat`, `amprobe6..9.dat`, `Probe2..13.dat`, `probe15..19.dat`, `skpproba/b.dat`) repeat an identical candid developer comment describing animation slot `12` as an explicit hack working around a bug in the animation system.
  - All five `.ply` files and over a hundred actor `.dat` scripts retain `# 4 = unused so far` in their `AttackType` header documentation.
- **Italian localization pipeline evidence**: Comparing `Data/Gallery/2011..2041.sht` (`PrintText` directives printing *"Scarso"*, *"Buono"*, *"Totale"*, *"su"*) and `Data/*.wpn`/`.itm` (`Description` fields *"Fucile contra"*, *"Neuralizzatore"*, *"Idolo olmeco"*, *"Biglietto"*) against `GALLERY.mib` and `*.bin` confirms Italian in-game HUD/inventory text was localized directly in the plain-text scripts before the `1997-10-30 23:10..23:12 UTC` compilation pass.

---

## 3. Leftover Executables in `Data/` (`Data/MiBd.exe` and `Data/MiB.exe`)

Beyond the root `MiB.exe`, the retail CD-ROM — and InstallShield's `Max and Std install` group — ships **two additional full game executables inside `Data/`** built the day before the Gold Master:

| File | Size (bytes) | PE Timestamp (UTC) | `.text` VSize | `RWL21.DLL` Imports | Debug Dir / Paths | SHA-256 |
| --- | ---: | --- | ---: | ---: | --- | --- |
| `MiB.exe` (root, retail) | `499,200` | `1997-10-30 16:23:59` | `0x52086` | `84` | None (`0` paths) | `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731` |
| `Data/MiB.exe` (day-prior release) | `499,200` | `1997-10-29 12:39:16` | `0x52076` | `84` | None (`0` paths) | `2cacdd69d30db0703f85f2021912c1abe8587c1f6208c62c20152d0c203151cf` |
| `Data/MiBd.exe` (unstripped debug) | `1,226,240` | `1997-10-29 12:38:57` | `0xDC616` | **`128`** | Misc + FPO + **NB10** (`163` paths) | `fab074591ebf230f54ad6796862af771d55e5254b6416ccdff0e430ce04afe7d` |

### 3.1 Exact Binary Diff: `Data/MiB.exe` (Oct 29) vs Root `MiB.exe` (Oct 30)

Instruction-level and relocation-aware comparison across every section proves that **only one 5-instruction (`0x10`-byte) patch** separates the Oct 29 leftover `Data/MiB.exe` from the Oct 30 retail `MiB.exe`:

- **Pre-`0x004235D0` `.text`**: `0` mnemonic or instruction-size differences.
- **Patched function (`0x004235D0`, length `0xD0` -> `0xE0`)**: This loop iterates a model's `0x370`-byte `TexMap` entries, calling `RwFindNamedTexture` (`0x00443A50`), `RwReadNamedTexture` (`0x00443A4A`), `RwForAllClumpsInHierarchyPointer` (`0x00443A32`), and `RwReadMaskRaster`/`RwMaskTexture`/`RwDestroyRaster` (`0x0044399C`/`0x00443996`/`0x00443990`). The Oct 30 build appends 5 instructions at `0x0042367D..0x00423688` calling **`RwSetTextureFrame(tex, frameIndex)`** (`0x00443A5C`, passing `*(esi+0x00)` and `*(esi+0x30)`) at the end of each iteration so animated/indexed model textures initialize to the scripted frame.
- **Post-`0x004236A0` `.text` (shifted `+0x10`)**: `0` unexplained non-relocation/non-`rel32` byte differences.
- **`.rsrc` section**: All `126` differing bytes are strictly the `42` `TimeDateStamp` dwords inside resource directory headers (`0x34572E72` -> `0x3458B49D`); every icon, dialog, string table, and version payload is byte-identical.

### 3.2 `Data/MiBd.exe` Debug Build Forensics

Built 19 seconds before `Data/MiB.exe` (`1997-10-29 12:38:57 UTC`), `Data/MiBd.exe` is an unoptimized MSVC 4.20 debug build (`LIBCMTD`-style assertions and heap leak checks) with major value for clean-room reverse engineering of `MiB.exe`:

- **CodeView NB10 PDB reference & Debug Directory**: Contains 3 debug directory entries (`IMAGE_DEBUG_TYPE_MISC` `272` B naming `MiBd.exe`, `IMAGE_DEBUG_TYPE_FPO` `5,888` B, and `IMAGE_DEBUG_TYPE_CODEVIEW` `47` B pointing to **`C:\Projects\MiB\Debug\MiBd.pdb`**).
- **Engine and project path references (`163` embedded paths)**:
  - **`161` engine source/header paths under `C:\Projects\Engine\Source\`**: The paths identify many classes (`Game.cpp`, `GameMgr.cpp`, `Level.cpp`, `Scene.cpp`, `SceneData.cpp`, `SceneTransform.cpp`, `Shot.cpp`, `Actor.cpp`, `Creature.cpp`, `Player.cpp`, `Object.cpp`, `Item.cpp`, `Weapon.cpp`, `Ammo.cpp`, `Brain.cpp`, `Trigger.cpp`, `Control.cpp`, `Inventory.cpp`, `Health.cpp`, `Alert.cpp`, `ExplosionMgr.cpp`, `OverlayMgr.cpp`, `SaveLoad.cpp`, `Script.cpp`, `ScrptObj.cpp`, `Expression.cpp`, `Variable.cpp`, `Event.cpp`, `EventMsg.cpp`, `MsgQueue.cpp`, `DxDraw.cpp`, `RenderMgr.cpp`, `Rwfuncs.cpp`, `Camera.cpp`, `Light*.cpp`, `Model*.cpp`, `Anim*.cpp`, `Cel2D.cpp`, `Frame*.cpp`, `Sprite2D.cpp`, `Raster*.cpp`, `Texture.cpp`, `Palette.cpp`, `Font.cpp`, `TextBox.cpp`, `SoundMgr.cpp`, `SoundStatic*.cpp`, `SoundStream*.cpp`, `Movie.cpp`, `PlayerMovie.cpp`, `InputMgr.cpp`, `File.cpp`, `FileBin.cpp`, `System.cpp`, `Platform.cpp`, `Thread.cpp`, `Timer.cpp`, `Debug.cpp`, `Fatal.cpp`, `Memory.cpp`, `Heap.cpp`, `StrRes.cpp`, `String.cpp`, plus **`33` script-command units `Cmd*.cpp`** including `CmdDebugText.cpp` and `CmdDebugValue.cpp`, and **`8` script-function units `Func*.cpp`/`*.hpp`**).
  - **`1` game-specific unit under `C:\Projects\MiB\Source\`**: `Local.cpp`.
- **`44` extra `RWL21.DLL` imports (`128` vs `84`)**: Adds `RwSetDebugOutputState`, `RwReadShape`, immediate/builder primitives (`RwClumpBegin`/`End`, `RwModelBegin`/`End`, `RwCone`, `RwCylinder`, `RwDisc`, `RwQuad`, `RwSphere`, `RwVertex`, `RwSetSurface*`), debug scene introspection (`RwGetSceneNumClumps`/`Lights`, `RwForAllClumpsInScenePointer`, `RwGetClumpVertex`/`Parent`/`NumChildren`/`Tag`/`Data`), and interactive free-camera controls (`RwPanCamera`, `RwRevolveCamera`, `RwTiltCamera`, `RwVCMoveCamera`, `RwWCMoveCamera`).
- **Command-line debug verbosity flag (`0x00490612`)**: Disassembling `WinMain` in `Data/MiBd.exe` explains why release `MiB.exe` (`0x004030DE`) calls `GetCommandLineA` and discards its return value: in `MiBd.exe`, `System.cpp` calls `strchr(GetCommandLineA(), ' ')` followed by `atoi(...)` and stores the result into `g_DebugLevel` (`0x004FC940`), which was `#ifdef _DEBUG`-stripped in release builds. `MiBd.exe` also replaces `DOUGMATIC` with `CheatGame` and enables verbose logging (`DEBUG LOG - %s`, `Frame Rate Regulator Activated/Deactivated`, camera/clump dumps, and `MiBBug.exe "%s"` crash reporting).

---

## 4. Leftover RenderWare 3D Sources and Development Audio Files

### 4.1 RenderWare `.RWX`, `.RWV`, and `.RWH` Sources (`Art/3D/`)

Six uncompiled RenderWare ASCII 3D model/animation files and all `147` clump-tag header files shipped inside `Art/3D/` alongside their compiled `.cem`/`.cea` binaries:

| File (`Art/3D/`) | Size (B) | Mtime (UTC) | Structure / Geometry | Actor / Usage | Compiled Counterpart (`1997-10-14`) |
| --- | ---: | --- | --- | --- | --- |
| `V050M000.RWX` | `36,981` | `1997-09-18 12:18` | `867` lines, `20` clumps (`19` tags), `207` verts, `314` polys, `4` textures (`v050t001..004.bmp`) | Chubby alien (`Chubby*.dat`, `SkpChub1.dat`) | `V050M000.cem` (`38,084` B) |
| `V155M000.RWX` | `148,119` | `1997-09-25 18:11` | `3,069` lines, `94` clumps (`93` tags), `619` verts, `811` polys, `5` textures (`v150t000/001`, `V252t000/001`, `V258t012`) | Frales transforming bug (`Fbug02.dat`) | `V155M000.cem` (`130,292` B) |
| `V155M000.RWV` | `116,490` | `1997-09-25 18:11` | `940` lines: `10` frames x `93` node 3x4 transforms (`930` rows) | Frales bug (`Fbug02.dat`) | `V155M000.cea` (`63,416` B) |
| `V155M001.RWV` | `700,353` | `1997-09-25 18:50` | `5,640` lines: `60` frames x `93` transforms (`5,580` rows) | Frales bug (`Fbug02.dat`) | `V155M001.cea` (`379,816` B) |
| `V155M141.RWV` | `23,364` | `1997-09-25 18:37` | `188` lines: `2` frames x `93` transforms (`186` rows) | Frales bug (`Fbug02.dat`) | `V155M141.cea` (`12,792` B) |
| `V250M141.RWV` | `3,762` | `1997-09-25 18:47` | `31` lines: `1` frame x `30` transforms (`30` rows) | Frales human-form bug (`Fbug01.dat`) | `V250M141.cea` (`2,180` B) |

- **`.RWH` Clump Tag Headers (`147` files, `93,604` B total)**: Every single `.RWH` file (`147/147`) carries the Criterion converter banner `Created from 3D Studio File <*.3DS> by 3ds2rwx V2.0a`, defining **`2,184`** `#define TAG_*` clump indices across all models (`1` to `101` tags per model).
- **Sole orphan `.RWH` (`Art/3D/V261M000.RWH`, `1,034` B, `1997-07-18 16:02 UTC`)**: The only `.RWH` among the `147` without a companion `.cem` (`147` `.RWH` vs `146` `.cem`). Its tag hierarchy (`TAG_node_c`, `TAG_m2shad01`, `TAG_m2chst01`, `TAG_m2rarm02`, `TAG_m2rarm01`, `TAG_handr`, `TAG_node_r`, `TAG_m2rdig02`) matches the `m2*` Miner/Agent-H skeleton used by `V260M000.cem` and `V201M000.cem`, indicating a removed character variant whose `.3DS` header survived.

### 4.2 Leftover Audio Batch Scripts (`Audio/*.BAT`)

Two DOS batch conversion scripts remain in `Audio/` (both terminating with a DOS `0x1A` EOF byte and invoking `wc <FILENAME>.WAV /r22050 /m /16` — batch resampling audio to `22,050 Hz` mono 16-bit PCM):

- **`Audio/MAIN.BAT`** (`3,770` B, `1997-10-27 16:14 UTC`): `121` `wc` commands targeting NPC dialogue and SFX in `Audio/` (all `121/121` WAVs present on disc).
- **`Audio/AgentL/AGENTL.BAT`** (`5,003` B, `1997-10-27 16:46 UTC`): `161` `wc` commands targeting Agent L's localized voice lines (`AMPV*`, `ARPV*`, `SFPV*`, etc.; all `161/161` WAVs present in `Audio/AgentL/`).

### 4.3 Forensic Analysis of Stray Unindexed `Audio/BBBBBB.wav`

`Audio/BBBBBB.wav` is the **sole game-folder file on the entire `4,791`-file disc omitted from InstallShield's `data1.cab`** (`4,791` disc files − `4,775` CAB entries − `15` root InstallShield files = `1` file).

| Measured Attribute | `Audio/BBBBBB.wav` | `Audio/28310100.wav` (Matched Reference) |
| --- | --- | --- |
| **File size (bytes)** | `306,728` | `306,728` *(exact match)* |
| **Disc mtime (UTC)** | **`1997-10-31 16:24:12`** *(ISO burn day)* | `1997-10-14 12:00:00` |
| **Indexed in `data1.cab`** | **No** | Yes (`Max install`) |
| **SHA-256** | `eb12fc9a3d2591fd65713d7fc968d91a999007e3ae53e25d244eb3e214d39470` | Unique (different sample scaling) |
| **PCM format (`fmt ` chunk)** | Uncompressed PCM (`1`), `22,050 Hz`, `16`-bit, mono (`44,100 B/s`) | Byte-identical `44`-byte RIFF/`fmt `/`data` header |
| **Data payload / duration** | `306,616` B (`153,308` samples = `6.9527 s`) | `306,616` B (`153,308` samples = `6.9527 s`) |
| **Trailing `smpl` chunk** | `60` B at offset `306,660` (`1` loop: sample `48`..`153,257`) | **Byte-identical `60`-byte `smpl` chunk** |
| **Peak / RMS level** | `32,767` (`-0.00 dBFS`) / `5,113.43` (`-16.13 dBFS`) | `3,441.46` RMS (`-19.57 dBFS`) |
| **Leading / trailing silence** | `0.000 s` / `0.000 s` (steady `-12.3` to `-18.2 dBFS` 0.5 s profile) | Continuous ambient loop |
| **Zero crossings** | **`17,996`** (`1,294.2 Hz` avg) | **`17,996`** *(exact match)* |
| **Waveform correlation** | **Pearson `r = 1.000000`**, RMS amplitude ratio **`1.4858x` (`+3.44 dB`)** | Referenced as `Ocean` loop in `Data/Frales.lvl`, `Data/Frales/280.scn`, `Data/FRALES.mib` |
| **Disc string references** | `0` game references *(substring appears only as filler in DX5 `REND32.DLL`)* | Active Frales Island ocean ambience |

**Conclusion**: Comparing `BBBBBB.wav`'s file and PCM SHA-256 hashes against all `896` WAVs on disc finds zero byte-exact duplicates (`8` other duplicate WAV groups exist elsewhere in `Audio/`), but waveform analysis against the sole identical-size WAV on disc (`Audio/28310100.wav`) proves `BBBBBB.wav` is a **peak-normalized (`+3.44 dB`) export of Frales Island's `Ocean` ambient loop** saved into `Audio\` on `1997-10-31 16:24:12 UTC` — after `data1.cab` was compiled — and accidentally swept into the Nero ISO master.

---

## 5. `Program DLLs/RWDL6DHW.DLL` Embedded CodeView NB09 Debug Overlay

Among the ten Criterion RenderWare DLLs in `Program DLLs/`, nine are stripped `2.1` builds from March–May 1997 (`Linker 4.20`), while **`Program DLLs/RWDL6DHW.DLL`** (`544,724` bytes, PE timestamp `1996-07-22 17:43:10 UTC`, `Linker 3.00`, SHA-256 `6f6d0c93731e8db94a066363d6eb505eaf0ee34361ffbf2347193973976ce463`) is an older **RenderWare `2.01 MR1` 16-bit S3 ViRGE (`S3DTKW.dll`) hardware driver** that retains a **`169,428`-byte embedded debug overlay** (`31.1%` of the DLL).

### 5.1 Debug Directory and NB09 Subsection Layout

| PE Debug Entry / NB09 Subsection | File Offset / Entries | Size (bytes) | Contents |
| --- | ---: | ---: | --- |
| `IMAGE_DEBUG_TYPE_MISC` (type `4`) | `0x5BA00` | `272` | Build output path: `lib\nondebug\rwdl6dhw.dll` |
| `IMAGE_DEBUG_TYPE_FPO` (type `3`) | `0x5BB10` | `5,888` | Frame Pointer Omission unwind records |
| `IMAGE_DEBUG_TYPE_CODEVIEW` (type `2`, `NB09`) | `0x5D210` (`lfoDir = 0x27050`) | `163,268` | `285` subsection directory entries (broken down below) |
| — `sstModule` (`0x120`) | `202` entries | `12,986` | `3` driver `.obj`s, `9` `corel.lib` `.obd`s, `12` `rendl6d.lib` `.obd`s, `90` `LIBCMT` `.obj`s, `86` import stubs, `2` exp/res |
| — `sstAlignSym` (`0x125`) | `73` entries | `19,068` | `93` `S_LPROC32`, `69` `S_GPROC32`, `315` `0x0200` locals, `73` `S_COMPILE` (`MSVC 10.00` / `LINK 2.60.5112`) |
| — `sstSrcModule` (`0x127`) | `3` entries | `10,716` | Line-number tables for `.\src\init.c`, `.\src\gewhwren.c`, `.\src\gewhwdev.c` |
| — `sstGlobalPub` (`0x12A`) | `1` entry (`936` recs) | `44,020` | `929` `S_GDATA32` public symbols (`195` RW/S3/DD symbols, `719` CRT/import symbols) |
| — `sstGlobalSym` (`0x129`) | `1` entry (`827` recs) | `26,612` | `645` `S_UDT`, `93` `S_PROCREF`, `84` `S_LDATA32`, `5` `S_ALIGN` (`281` RW/S3/DD) |
| — `sstGlobalTypes` (`0x12B`) | `1` entry (`1,108` types) | `44,600` | `165` structs (`161` unique), `5` unions — including `47` RenderWare 2.x / S3 ViRGE structs |
| — `sstFileIndex` (`0x133`) | `1` entry (`3` refs) | `872` | `.\src\init.c`, `.\src\gewhwren.c`, `.\src\gewhwdev.c` |
| — `sstLibraries` (`0x128`) | `1` entry (`9` libs) | `209` | `d:\MSDEV\LIB\{gdi32,user32,kernel32,LIBCMT,OLDNAMES}.lib`, `parts\nondebug\{corel,rendl6d}.lib`, `.\lib\{s3dtkw,ddraw}.lib` |
| — `sstSegMap` / `sstStaticSym` (`0x12D`/`0x134`) | `1` / `1` | `184` / `168` | Segment map and `2` `S_DATAREF` static refs |

### 5.2 Recovered Source Modules, Functions, and RenderWare 2.x Internal Types

Because `RWDL6DHW.DLL` statically linked Criterion's shared **`parts\nondebug\corel.lib`** (`9` `.obd` objects: `polytest`, `fixmaths`, `tranvect`, `genoct`, `asmglob`, `resample`, `clear`, `genmatch`, `gendev`) and **`parts\nondebug\rendl6d.lib`** (`12` `.obd` 15-bit software fallback rasterizer objects: `gpcfs15`, `gpcfl15`, `gpcsm15`, `gtexdi15`, `gpcdi15`, `gtexfl15`, `gpoint15`, `gwire15`, `gflat15`, `gsmoo15`, `gtexfs15`, `gtexsm15`), its NB09 overlay exposes exact RenderWare 2.x internal names and struct layouts applicable when reversing `RWL21.DLL` and `RWDL8D21.DLL`:

- **Driver C sources (`93` functions across `3` files)**:
  - `.\src\init.c` (`29` functions): DirectDraw & S3 ViRGE surface/Z-buffer/texture-cache setup (`initDirectDraw`, `exitDirectDraw`, `initScreen`, `initMemoryBuffer`, `allocZBuffer`, `freeZBuffer`, `FillZBuffer`, `FillDevBuffer`, `allocTextureBuffer`, `S3dTouchTexture`, `getOffScreenSurface`, `getOffScreenTexture`, `SendDrawBuffer`, `SendTextureBuffer`, `linearToPhysical`, `waitforengineidle`, `doInit`, `doShutDown`).
  - `.\src\gewhwren.c` (`18` functions): Hardware span/triangle dispatchers (`common_gouraud`, `common_texture`, `_rwhw{,zi,sd,sdzi,ci,zci,sdci,sdzci}{fill,tex}`).
  - `.\src\gewhwdev.c` (`46` functions): RenderWare `_rwdev` driver entry and callbacks (`_rwdev`, `rwhwopen`, `rwhwinit`, `rwhwcheckinit`, `rwhwcleanup`, `rwhwcontrol`, `rwhwgetinfo`, `rwhwviewport`, `rwhwupdate`, `rwhwupdatecam`, `rwhwsync`, `rwhwrelease`, `rwhwclear`, `rwhwzclear`, `rwhwclearbackdrop`, `rwhwmakepixmap`, `rwhwkillpixmap`, `rwhwconvertimage`, `rwhwremapimage`, `rwhwdestroyraster`, `rwhwsetrgb`, `rwhwgetrgb`, `rwhwInitTextureCache`, `rwhwTouchTexture`, `initrwpalette`, `buildwindowspalette`, `buildattentable`, `_rwWinGetCameraImage`).
- **Key `corel.lib` & `rendl6d.lib` internal symbols (`195` RW/S3 public symbols in `sstGlobalPub`)**:
  - Core geometry, math, and palette engine: `__rwtransformvertices@20`, `__rwFaceTest@4`, `__rwSlopeTest@12`, `__rwFixMul@8`, `__rwFixDiv@8`, `__rwaF64{Add,Sub,Mul,Div}@20`, `__rwgenopengendev@20`, `__rwgenclosegendev@0`, `__rwgenidralloc@8`, `__rwgenidrfree@0`, `__rwgeninitcartesian@0`, `__rwgenpalchanged@0`, `__rwopenlogperspective@0`, `__rwcloselogperspective@0`, `__rwresetocttree@8`, `__rwmatchocttree@4`, `__rwdestroyocttree@0`, `__rwpalmatch@4`, `__rwSetDisplayGamma@4`, `__rwapplygamma@8`, `__rwundogamma@8`, `_rwclear8@16`, `_rwclear16@16`, `_rwzclear@16`, `__rwgento{8,555,565,8bitgrayscale}`, `__rwto24@20`.
  - Software 15-bit rasterizer matrix (`rendl6d.lib`): `__rwgen{,z,ci,zci}{point,line,wire}15@8`, `__rwgen{,sd}{,z}{,ci}{fill,tex}15@8`, and perspective-corrected / unlit / dithered triangle rasterizers `__rwgen{,pc}{,di,sd}{,ul}{,z,ci,zci}tritex15@16`.
  - Globals shared across driver architecture: `_rwCurrentInst`, `_rwCurrentInstancePtr`, `_rwUseDithAcross`, `_rwUseDithBack`, `_rwcpGLog`, `_rwcpGBit`, `__rwcpGLogTable`, `__rwnpGEdgeLog`, `__rwnpGEdgeAnti`, `__rwtbGTrap`, `__rwcurcamtexture`, `__rwmetapal`, `__rwpxd`, `__rwstride`, `__rwzstride`, `__rwvpr`, `__rwvpb`.
- **Key RenderWare 2.x & S3 ViRGE struct definitions (`sstGlobalTypes`, `47` render/driver structs)**:
  - RenderWare core & scene graph: `_rwinstance`, `_rwdisplaydevice`, `RwDeviceCapabilities`, `_scene`, `_camera`, `_clump`, `_rwnode`, `_rwbranchnode`, `_rwmolecularnode`, `_polylist`, `_rwpolygon`, `_rwvertex`, `_rwmaterial`, `_rwtexcoords`, `_rwbox`, `_rwslab`, `_rwinterval`, `_rwidr`, `_rwimmediatecache`, `_rwsrcglobal`, `_rwvc`, `RwMatrix4d`, `RwV3d`, `RwPoint3d`, `RwSplitPoint3d`, `_rwsplitfixed`, `RwVList`, `RwRect`, `RwPaletteEntry`.
  - Textures, rasters & Windows backend: `RwRaster`, `_RwTexture`, `_RwTextureDict`, `_RwTextureTablePair`, `RwWinBitmapRaster`, `RwWinCameraData`, `RwWinCameraImage`, `RwWinOutputSize`.
  - S3 ViRGE toolkit (`S3DTKW.dll`): `_S3DTK_LIB_INIT`, `_s3dtk_function_list`, `S3DTK_SURFACE`, `_s3dtk_vertex_tex`, `rwhwTextureTag`, `rwhwTextureCacheTag`.

---

## 6. Cross-Edition Comparison: UK/EU English (`MIW1P2A0AAA2`) vs Italian (`MIW1P2F0AAA2`)

Comparing the Italian 1.00 disc (`MIW1P2F0AAA2`, `4,791` files, mastered `1997-10-31`) against the 2-day-earlier UK/EU English PC CD-ROM (`MIW1P2A0AAA2`, Gremlin Interactive, `setup.lid = 0009`, `VERSION = F1.0`, `3,882` files, mtimes `1997-10-28`) confirms that **the Italian release was mastered directly from an uncleaned development working tree**, whereas the English disc was staged cleanly:

| Artifact Category | UK/EU English (`MIW1P2A0AAA2`, `1997-10-28`) | Italian (`MIW1P2F0AAA2`, `1997-10-31`) |
| --- | --- | --- |
| **Plain-text source scripts (`Data/`)** | **Stripped (`0` files)** — no `.lvl`, `.scn`, `.sht`, `.ply`, `.wpn`, `.itm`, or `Common/*.dat` | **`733` files** shipped alongside compiled `.mib`/`.bin` |
| **Leftover EXEs in `Data/`** | **Stripped (`0` files)** | **`Data/MiB.exe`** (`499,200` B) + **`Data/MiBd.exe`** (`1,226,240` B) |
| **RenderWare 3D sources (`Art/3D/`)** | **Stripped (`0` files)** — no `.RWH`, `.RWV`, or `.RWX` | `147` `.RWH` + `4` `.RWV` + `2` `.RWX` |
| **Dev audio batch scripts & stray WAV** | **Stripped (`0` files)** — no `MAIN.BAT`, `AGENTL.BAT`, or `BBBBBB.wav` (`0` unindexed files) | `2` `.BAT` scripts + unindexed `Audio/BBBBBB.wav` |
| **Compiled `AgentX` & cut-content art** | **Present**: `Data/AGENTX.BIN` (`30,621` B), `Art/3D/AGENTX.{CEM,CEA}`, `HEAD_{F,B}.BMP`, `Art/HQ/LVLCHEAT.BMP` (`308,280` B), `Art/COMMON/DEMO1.BMP` (`308,278` B) | **Present** (identical compiled `AgentX` assets, `LvlCheat.bmp`, `Demo1.bmp`) |
| **`RWDL6DHW.DLL` (NB09 debug overlay)** | **Present** under `Shared DLLs/RWDL6DHW.DLL` (byte-identical SHA-256 `6f6d0c93...`) | **Present** under `Program DLLs/RWDL6DHW.DLL` (byte-identical) |
| **Standalone icon (`MIB.ICO`)** | **Present** (`8,662` B, SHA-256 `569dd9ae...`) | Absent |

### Verified 3-Day Executable Build Lineage (`1997-10-28` -> `1997-10-30`)

Cross-referencing all three executables confirms an exact consecutive 3-day build progression across the two Gremlin Interactive EU masters:

1. **`1997-10-28 17:49:39 UTC` — UK/EU English `MIB.exe`** (`498,688` B, EP `0x00445390`, `VS_FF_DEBUG` flag set, SHA-256 `165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7`): baseline European Gold Master (`VERSION = F1.0`).
2. **`1997-10-29 12:38:57` / `12:39:16 UTC` — Italian leftover `Data/MiBd.exe` & `Data/MiB.exe`** (`1,226,240` B, SHA-256 `fab074591ebf230f54ad6796862af771d55e5254b6416ccdff0e430ce04afe7d`; `499,200` B, EP `0x00445470`, SHA-256 `2cacdd69d30db0703f85f2021912c1abe8587c1f6208c62c20152d0c203151cf`): cleared `VS_FF_DEBUG`, added `iswspace`/`iswctype` (`0x00414000`, `+2` CRT functions), and expanded the CP1252 glyph mapper (`0x0043F4D0`, `+0xF0` B) for localized European characters.
3. **`1997-10-30 16:23:59 UTC` — Italian retail root `MiB.exe`** (`499,200` B, EP `0x00445480`, `VERSION = F1.2`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`): appended the single 5-instruction (`0x10`-byte) `RwSetTextureFrame` fix at `0x0042367D` inside `Object_SetupTexMaps` (`0x004235D0`).
