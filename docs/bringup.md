# Bring-up notes

Unless noted otherwise, virtual addresses refer to the verified Italian 1.00 PC CD-ROM build (`retail-it-1.00`, `MIW1P2F0AAA2`, Gremlin Interactive, `MiB.exe` PE timestamp `1997-10-30 16:23:59 UTC`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`) mapped at the fixed 3-module bases: `MiB.exe` (`0x00400000`), `RWL21.DLL` (`0x10400000`), and `RWDL8D21.DLL` (`0x11000000`).

- Verified `671`-symbol maps for both retail builds live in [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv) and [symbols/mib-en-1.00.csv](../symbols/mib-en-1.00.csv).
- Regional build differences, the Oct 28/29/30 3-day executable lineage, VA shift tables, and the 5-language `RT_STRING` audit live in [docs/editions.md](editions.md).
- Clean-room retail disc forensics (`AgentX`, `733` uncompiled scripts, leftover `Data/MiBd.exe` & `Data/MiB.exe`, `.RWX`/`.RWV`/`.RWH`, `Audio/BBBBBB.wav`, `RWDL6DHW.DLL` CodeView NB09 overlay) live in [docs/dev-leftovers.md](dev-leftovers.md).

## Executable profile

| Property | Measured value (`retail-it-1.00`) | Measured value (`retail-en-1.00`) |
| --- | --- | --- |
| File | `MiB.exe`, `499,200` bytes | `MIB.exe`, `498,688` bytes |
| SHA-256 | `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731` | `165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7` |
| PE Timestamp (UTC) | `1997-10-30 16:23:59` (`0x3458B49F`) | `1997-10-28 17:49:39` (`0x345625B3`) |
| Format & entry | PE32 x86 GUI, `ImageBase` `0x00400000`, `EntryPoint` `0x00445480`, `WinMain` `0x00403020` | PE32 x86 GUI, `ImageBase` `0x00400000`, `EntryPoint` `0x00445390`, `WinMain` `0x00403020` |
| Compiler / CRT | MSVC 4.20 (`Linker 4.20`), static `LIBCMT`, C++ EH/SEH, no RTTI, no Debug Dir | MSVC 4.20 (`Linker 4.20`), static `LIBCMT`, C++ EH/SEH, no RTTI, `VS_FF_DEBUG` flag set in `VS_VERSION_INFO` |
| Code section (`.text`) | `0x00401000..0x00453086` (`336,384` raw B, entropy `6.4732`) | `0x00401000..0x00452F16` (`335,872` raw B; `.rdata`..`.reloc` sit `-0x1000` lower) |
| Relocations (`.reloc`) | Intact (`0x68d2` virtual bytes) | Intact |
| Packer / DRM | None (no SafeDisc, SecuROM, UPX, overlay, or TLS callbacks) | None |

## `671`-symbol recovery from `Data/MiBd.exe`

The Italian retail disc accidentally shipped an unstripped day-prior MSVC 4.20 debug build (`Data/MiBd.exe`, `1,226,240` B, `1997-10-29 12:38:57 UTC`, SHA-256 `fab074591ebf230f54ad6796862af771d55e5254b6416ccdff0e430ce04afe7d`, NB10 PDB path `C:\Projects\MiB\Debug\MiBd.pdb`) embedding `163` `C:\Projects\` source paths (see [docs/dev-leftovers.md](dev-leftovers.md)). Clean-room 1-to-1 structural cross-matching against `Data/MiBd.exe` expanded our verified symbol maps from `230` → **`671` symbols (`+441`)** in both [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv) and [symbols/mib-en-1.00.csv](../symbols/mib-en-1.00.csv):

- **Composition (`671` each)**: `454` `func` (`454/454` verified `entry_kind == 'start'` in each build's `.functions.json`), `98` `vtable`, `90` `thunk` (including all `84` `RWL21.DLL` ordinals), and `29` `data` globals (`670` `confirmed`, `1` `high`).
- **Recovered engine architecture**:
  - Proven exact `iBase` 4-slot root interface (`dtor_scalar`, `HandleMessage`, `Read`, `Write`), refining 10 earlier `high` entries to `confirmed` and separating true `vtable_Level` (`0x00454160`, 4-slot) from `vtable_SoundStaticJob` (`0x00454818`, 10-slot).
  - Complete `98`-vtable class hierarchy: core/utilities (`iBase`, `Named`, `Numbered`, `String`, `StrRes`, `File`, `FileBin`, `Timer`, `MsgQueue`, `Raster`, `Palette`, `Font`), scene/2D/3D (`Game`, `Level`, `Shot`, `Scene`, `SceneTransform`, `Camera`, `Model`, `Anim`, `Light*`, `Object2D`/`Anim2D`/`Frame2D`/`Cel2D`/`Sprite2D`, `TextBox`, `Control`, `Element`, `Trigger`, `Brain`, `Variable`, `Movie`, `PlayerMovie`, `GameMgr`, `SoundMgr`, `Thread`, `InputMgr`), all `5` `Sound*` classes (`Sound`, `SoundStatic`, `SoundStream`, `SoundStreamJob`, `SoundStaticJob`), and all `9` `Object` subclasses (`Object`, `Weapon`, `Health`, `Ammo`, `Item`, `Creature`, `Platform`, `Actor`, `Player` including `Object_SetupTexMaps` `0x004235D0`, the exact Oct 30 `RwSetTextureFrame` patch site).
  - Complete scripting VM (`42` vtables + `179` methods): `Script`, `ScrptObj`, `Command` + all **`32` `Cmd*` command classes** (`Command_CreateFromFile` `0x00434730`, including `0x00401000` `CmdDebugText_Execute`), and `Expression` + all **`8` `Func*` expression functions** (`Expression_CreateFromFile` `0x00439190`).
- **UK/EU English alignment**: `symbols/mib-en-1.00.csv` was verified directly against `MIB.exe` `.text`/`.rdata`/`.data` by slot-by-slot vtable matching, catching **`28` MSVC linker-reordered `.rdata` vtables** that do not sit at a uniform `IT - 0x1000` offset (e.g. `vtable_Weapon` `0x004532D0`, `vtable_Player` `0x004533B8`, `vtable_Actor` `0x004535F8`, `vtable_Camera` `0x00453840`).

## Import surface

Both verified executables import the exact same **224 functions across 9 DLLs**:

| DLL | Imports | Role |
| --- | ---: | --- |
| `RWL21.DLL` | 84 | Criterion RenderWare 2.1 runtime (all 84 imported by ordinal; every thunk `0x004438FA..0x00443AEC` resolved in [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv)) |
| `KERNEL32.dll` | 82 | File I/O, threads (`CreateThread`), heap, critical sections, TLS, SEH, drive/volume queries |
| `USER32.dll` | 33 | Window creation/pump, keyboard polling (`GetAsyncKeyState`/`GetKeyboardState`), localized `LoadStringA` |
| `GDI32.dll` | 14 | 8-bit palette & DC blitting helpers |
| `WINMM.dll` | 5 | `timeGetTime`, `timeSetEvent`/`timeKillEvent` (streaming audio timer), `joyGetDevCapsA`/`joyGetPos` |
| `ADVAPI32.dll` | 3 | `RegOpenKeyExA`, `RegQueryValueExA`, `RegCloseKey` |
| `DDRAW.dll` | 1 | `DirectDrawCreate` (thunk `0x00443AF2`, called from `DirectDraw_Init` `0x00406BC0`) |
| `DSOUND.dll` | 1 | `DirectSoundCreate` (thunk `0x004438F4`, called from `DirectSound_Init` `0x0041E700`) |
| `MSVFW32.dll` | 1 | `MCIWndCreateA` (thunk `0x004438EE`, called from `MCIWnd_PlayAVI` `0x00417140`) |

There are **zero** Direct3D, DirectInput, Glide, Bink, or Smacker imports. All 3D characters and props render through Criterion RenderWare 2.1 (`RwOpen("MSWindows", NULL)` at `0x0041DC36`, binding a `RwCreateUserRaster` onto the locked DirectDraw surface) composited over 640×480 8-bit pre-rendered BMP backgrounds.

## Startup, registry, and CD-ROM check

1. **Command-line flags**: `WinMain` (`0x00403020`) calls `GetCommandLineA` at `0x004030DE` and discards the return value in release builds (in leftover `Data/MiBd.exe`, `System.cpp` parses an integer debug verbosity level into `g_DebugLevel`). On startup it saves keyboard state via `GetKeyboardState`, clears `VK_CAPITAL` (inventory toggle) and `VK_NUMLOCK` via `SetKeyboardState`, and restores them on exit.
2. **Demo flag (`0x0041220F`)**: `InitPathsAndRegistry` (`0x00412170`) splits the executable path via `_splitpath`. If the basename equals `"MIBDEMO"` (case-insensitive `_stricmp`), it sets the app name to `"Men in Black Demo"` and sets **`g_Flags (0x0045BC18) |= 0x1000`**, bypassing the CD-ROM check.
3. **Registry layout (`0x00412290..0x0041254F`)**:
   - Reads `PUBLISHER` (`REG_SZ`, `"Gremlin Interactive"` on both European CD-ROMs) from `HKLM\Software\Gigawatt Studios\<AppName>`.
   - Reads `CDROM` (`g_CdromDir 0x004634F8`), `PATH` (`g_PathDir 0x004604D8`), and `SETUP` (`REG_DWORD`) from `HKLM\Software\<PUBLISHER>\<AppName>\1.0`.
   - `SETUP` (`1..4`, jump table `0x00412984`) routes `ART\`, `ART\3D\`, `DATA\`, `AUDIO\`, and `MOVIES\` between `CDROM` and `PATH` (`1` Minimum, `2` Standard, `3` Maximum). An **undocumented `SETUP = 4` mode** routes all five asset folders — including `MOVIES\` — to `PATH`. `SAVES\` (`0x00460110`) always resolves to `<PATH>\SAVES\`.
4. **CD-ROM check (`CDROM_EnsurePresent` `0x00402B90` / `CDROM_FindDiscDrive` `0x00402C40`)**:
   - Returns immediately if `(g_Flags & 0x1000) != 0`.
   - Otherwise checks `<CDROM>\Movies\Gigawatt.avi` via `FindFirstFileA`; if absent, iterates logical drives `C:\`..`Z:\` via `GetLogicalDrives` → `GetDriveTypeA` → `GetVolumeInformationA` matching volume label `"MiB"` (case-insensitive) plus `Movies\Gigawatt.avi`. On failure, shows localized `RT_STRING` ID 31 retry dialog.
5. **Config & assets**: `MIB.ini` stores `EFFECTSVOL %d`, `MUSICVOL %d`, and an integer option line. Every asset on the disc is an uncompressed loose file (`1,820` 8-bit BMPs, `896` uncompressed PCM WAVs, `44` MS Video 1 `MSVC` 320×240 AVIs, `633` `.cea` animations, `146` `.cem` models, `JASC-PAL` palettes, and compiled `v1.00.37` `.mib`/`.bin` files).

## Boot path

Traced execution path from PE entry to playable 3D gameplay (verified end-to-end on both Linux `win32hle` and Windows `native32`):

1. **DLL init**: `DllMain(DLL_PROCESS_ATTACH)` runs on `RWDL8D21.DLL` (`0x110597F0`) and `RWL21.DLL` (`0x10445BB0`), both returning `1`.
2. **`WinMainCRTStartup` (`0x00445480` IT / `0x00445390` EN)**: standard MSVC 4.20 static multithreaded CRT init (heap, TLS, stdio, `_cinit` `0x00443F60`), calls `WinMain` (`0x00403020`).
3. **`WinMain` (`0x00403020`)**: saves `hInstance` (`g_hInstance 0x0045F4B0`), installs `CrashFilter_UnhandledException` (`0x00402F30`), runs `InitPathsAndRegistry` (`0x00412170`) and `CDROM_EnsurePresent` (`0x00402B90`), builds `<g_ArtDir>COMMON\`, resets Caps/NumLock, and calls `GameMain` (`0x0042EE40`).
4. **`GameMain` (`0x0042EE40`)**: opens `<PATH>\MIB.bin` via `BinStream_OpenRead` (`0x00411AC0`), constructs the `0xE4`-byte `GameMgr` (`g_GameMgr 0x00463858`, vtable `0x00455200`, default level `"NEWYORK"`), deserializes `MIB.bin` (`0x0041BDC0`: intro AVI sequence `PUB.AVI`/`TDL.AVI`/`GIGAWATT.AVI`, fonts, loading frames `M910T000..011.BMP`, explosions), then drives `GameMgr_Init` (`0x004187C0`) → `GameMgr_Run` (`0x00419980`) → `GameMgr_Shutdown` (`0x00419660`).
5. **`GameMgr_Init` (`0x004187C0`)**:
   - Checks desktop color depth via `GetDeviceCaps(GetDC(NULL), BITSPIXEL)` (`>= 8` required; aborts with `RT_STRING` ID 45 otherwise).
   - Registers `"Men in Black"` window class (`WndProc` `0x004066D0`), creates fullscreen `WS_POPUP | WS_EX_TOPMOST` window (`g_hWnd 0x0045B6E8`).
   - **`DirectDraw_Init` (`0x00406BC0`)**: `DirectDrawCreate`, `SetCooperativeLevel(DDSCL_EXCLUSIVE | DDSCL_FULLSCREEN)`, `SetDisplayMode(640, 480, 8)`, creates primary + back flipping surfaces, 256-color `IDirectDrawPalette` (`DDPCAPS_8BIT`), and `DDSCAPS_OFFSCREENPLAIN` surface.
   - **Intro AVIs (`MCIWnd_PlayAVI` `0x00417140`)**: calls `lpDD->FlipToGDISurface()`, pauses DirectDraw & SoundMgr, opens `<MOVIES\><file>` with `MCIWndCreateA(hWnd, hInst, 0xC00A, ...)`, sends `MCIWNDM_SETZOOM` (`0x46C`, `200%` = 320×240 → 640×480), `MCIWNDM_SETVOLUME` (`0x46E`), `MCIWNDM_PLAY` (`0x806`), and polls `MCIWNDM_GETMODE` (`0x46A`) for `MCI_MODE_STOP` (`0x20D`) / `MCI_MODE_NOT_READY` (`0x20C`) or Spacebar after 2 s.
   - **`DirectSound_Init` (`0x0041E700`) → `SoundMgr_InitChannels` (`0x0041E8B0`) → `WinMM_Timer_Start` (`0x004085C0`)**: opens exclusive DirectSound primary buffer (`22050 Hz`, 16-bit mono), starts the periodic `timeSetEvent` audio streaming timer, and loads `MIB.ini` (`0x00412050`).
   - **`Input_Init` (`0x00414720`)**: queries `GetKeyboardType`, `joyGetPos`, `joyGetDevCapsA`.
   - **`RenderWare_Init` (`0x0041DC00`)**: calls `RwOpen("MSWindows", NULL)` (discovering and loading lifted `RWDL8D21.DLL!_rwdev` at `0x110044C0`), `RwSetShapePath("<ART\3D\>TEXTURES", 1)`, enables gamma/dithering, opens texture dictionary, locks DirectDraw surface (`0x00407510`) → `RwCreateUserRaster(640, 480, 8, lpSurface)` → unlocks (`0x00407610`), and builds `CAMERA` (`0x00410D40` / `0x00410F40`).
   - Loads initial palette (`0x0041DF80` / `0x00407BE0`), displays `LOGO.BMP`, creates the RenderWare scene, and loads UI shots `9000.bin` (main menu), `9800.bin` (options/help), and `9805.bin`.
6. **`GameMgr_Run` (`0x00419980`) & `RenderWare_RenderFrame` (`0x00440A40`)**: pumps `PeekMessageA`/`TranslateMessage`/`DispatchMessageA`, runs background loading animation on a worker thread (`AnimThread_Start` `0x004134A0` → `CreateThread`), and renders each 3D frame by locking the offscreen DirectDraw surface (`DDLOCK_WAIT | DDLOCK_SURFACEMEMORYPTR = 0x21`) and calling `RwSetUserRasterParameters` → `RwInvalidateCameraViewport` → `RwBeginCameraUpdate` → `RwRenderScene` → optional `TargetSprite_Render` → `RwEndCameraUpdate`.

### Exception frames and WinMM timing notes

- **Exception frames (`fs:[0]`)**: Across all `301` `mov dword ptr fs:[0], esp` sites in `MiB.exe` `.text`, `290` are C++ EH frames targeting `__CxxFrameHandler` (`0x00443C40`, supported by `win32hle/eh32.c` and `native32`; `216` matched directly by `pcrecomp`'s `eh32.frame()` and `74` where MSVC 4.20 schedules one instruction between `push eax` and `mov dword ptr fs:[0], esp`), `10` are SEH frames targeting `_except_handler3` (`0x00447604` — all `10` in static MSVC 4.20 CRT, `0` in game code), and `1` is a CRT internal handler (`0x00443EC4`).
- **WinMM timer spin-wait (`0x004085C0`)**: Immediately after `timeSetEvent`, `WinMM_Timer_Start` sets `g_TimerCheck (0x0045F508) = 10` and spins for `1,000 ms` calling `timeGetTime()` waiting for the asynchronous timer callback to write `g_TimerCheck = 0xFFFF` (retries 10× then aborts with `RT_STRING` ID 30). Both `win32hle`'s timer thread and Windows native WinMM timers satisfy this cleanly.

## RenderWare 2.1 driver selection and Win32 surface

`RWL21.DLL` (`RwOpen` `0x10038AC0` → `RwFindDisplayDevice` `0x100384E0`) searches the app directory, `GetSystemDirectoryA()`, and `PATH` for `RWDL*.dll` (or `RWDEVICE`), invokes `_rwdev("MSWindows", NULL, sysTable)`, queries each driver's `0xAC`-byte `RwDeviceCaps`, and scores it with:

```text
score = popcount(caps[+0x78] & ~0x2000) - (caps[+0x60] >> 3) - (caps[+0x64] >> 4) - (caps[+0x68] >> 7)
```

Across the six shipped software rasterizers, **`RWDL8D21.DLL` (`2.1.06 FCS`, 8-bit DirectDraw)** wins strictly with score **`+1`** (`RWDL8B21.DLL`: `0`, `RWDLMD21.DLL`: `0`, `RWDL6D21.DLL`: `-1`, `RWDLMB21.DLL`: `-1`, `RWDL6B21.DLL`: `-2`), matching `RWL21.DLL`'s own `1997-05-12` FCS build.

Lifting `MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL` together satisfies all 84 `RWL21.DLL` ordinal imports and `_rwdev` (`0x110044C0`) internally, leaving a combined Win32 import union of **159 unique functions across 8 DLLs** (`373` total IAT slots across the 3 PEs), of which **`150 / 159` (`94.3%`)** already existed in upstream `pcrecomp/runtime/win32hle` (`0498c7f`) and the remaining **9** (`GetKeyboardType`, `SetKeyboardState`, `UnregisterClassA`, `UnrealizeObject`, `GdiFlush`, `GetBitmapBits`, `GetDIBits`, `SetDIBitsToDevice`, `MCIWndCreateA`) are implemented inside `src/runtime/mib_host.c` without modifying `pcrecomp`.

## 3-module lift, compile, and differential verification

### Integration checkpoint

With [PCRecomp `1e52b91`](https://github.com/CodaLilitari/pcrecomp/commit/1e52b912c765e875af082d49f9aef6f91f95cbce), each retail edition compiles 25/25 C units under both `flat32` and `based64`. Both Linux x64 builds with FFmpeg passed all seven smoke checks. The previous campaign, ending and Windows x86 results below remain tied to their original toolchain.

| Edition | EXE entries | Total entries | Bodies | Alias stubs | Generated lines | Errors | Unimplemented |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Italian | 4,866 | 8,939 | 5,426 | 3,513 | 922,605 | 0 | 0 |
| UK English | 4,859 | 8,932 | 5,424 | 3,508 | 922,380 | 0 | 0 |

Each EXE lost nine dispatch entries relative to `0498c7f`. All nine addresses remain instruction sites inside other generated functions. One was eligible for the previous leaf sweep, the secondary entry at Italian `0044457B` or UK `0044449B`. Neither DLL changed its entry count. Both editions have eight catch functions and the existing missing terminator in `RWL21.DLL`.

The [baseline](../data/baseline.json) records seed 7 with 50 requested inputs per function. Each edition gave the following results. The last row is an independent sweep that includes the 60 EXE functions in the default sample.

| Sample per edition | Full matches | Partial matches | No completed inputs | Known differences | Inputs matched | Inputs differed | Inputs skipped |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| EXE (60) | 34 | 23 | 2 | 1 | 2,005 | 22 | 973 |
| RWL21 (40) | 12 | 19 | 6 | 3 | 843 | 11 | 1,146 |
| RWDL8D21 (40) | 5 | 16 | 17 | 2 | 461 | 24 | 1,515 |
| Default (140) | 51 | 58 | 25 | 6 | 3,309 | 57 | 3,634 |
| EXE (418) | 185 | 181 | 33 | 19 | 12,100 | 246 | 8,554 |

Every address reported. No unexpected differences appeared. A difference on any completed input places the function in the differences column. A fault or hang on the reference side leaves that input unverified. The full EXE sweep includes two secondary entries per edition. They matched 13 completed inputs and skipped 87.

For a controlled Italian comparison, the same verifier ran the same 140 addresses on the previous and current generated code. The match, difference and skip totals per function stayed equal at 139 addresses. At `1044C710` all three completed inputs changed from differing to matching. The other 47 still skipped. This removes one DLL exception. The full sweep also retired four EXE exceptions from both edition lists. Only one of those four completed all 50 inputs.

### Historical measurements at `0498c7f`

On 26 December 2026 both retail editions compiled all 25 units under each memory model. With seed 7, the earlier verifier reported no differences for 133 of 140 sampled functions. Its totals included skipped inputs. Seven differences per edition matched the documented addresses. Every selected function reported. The Italian baseline matched. A separate Italian to English to Italian run regenerated the same lift summaries and generated-file hashes as clean builds, rejecting stale artifacts at each switch.

Measured on the `retail-it-1.00` installation (`MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL`) with `pcrecomp` `0498c7fa5c2ddfbdca7243185c75f9be851d62bd` and recorded in the [historical baseline](https://github.com/CodaLilitari/mib-recomp/blob/17945e3c667bf4ae18430f633f257d3b98e6c47c/data/baseline.json).

| Module | Fixed base | Catalog funcs | Code coverage | Lifted / alias | Lift errors | No-term | Unimpl ops | Chunks / lines | `flat32` & `based64` | Unicorn difftest (`seed 7`, `50` cases/fn) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `mib` (`MiB.exe`) | `0x00400000` | `4,875` (`2,176` starts, `2,699` aliases incl. `1,295` EH funclets, `88` thunks) | `95.5%` (`321,388 / 336,384` B) | `3,441` / `1,434` | `0` | `0` | `0` | `13` / `240,689` | OK | `59 / 60` (`1` known CRT `0x0044888E`, `0` unexpected) |
| `rwl21` (`RWL21.DLL`) | `0x10400000` | `2,304` (`1,324` starts, `980` aliases; `660` export+padded seeds) | `95.5%` (`314,939 / 329,728` B) | `1,283` / `1,021` | `0` | `1` | `0` | `6` / `228,275` | OK | `36 / 40` (`4` known CRT, `0` unexpected) |
| `rwdl8d21` (`RWDL8D21.DLL`) | `0x11000000` | `1,769` (`733` starts, `1,036` aliases incl. `291` in `cseg`; `186` seeds) | `97.6%` (`457,439 / 468,480` B) | `704` / `1,065` | `0` | `0` | `0` | `5` / `434,148` | OK | `38 / 40` (`2` known, `0` unexpected) |
| **Combined** (+`recomp_funcs.h` / `recomp_dispatch.c`: `17,907` lines) | — | **`8,948`** | — | **`5,428` / `3,520`** (`+0` added) | **`0`** | `1` | **`0`** | **`24` chunks (`25` TUs) / `921,019` lines** (`16.7s`) | **`25/25` `flat32` + `25/25` `based64` OK** | **`133 / 140`** without reported differences, `7` known CRT/div0, **`0` unexpected** |

Additional verification receipts:
- **`retail-en-1.00` parity**: `MIB.exe` catalogs `4,868` funcs (`95.6%` `.text`, `1,295` EH funclets), lifts with **`0` errors, `0` no-terminator, `0` unimplemented** (`8,941` combined 3-module dispatch entries), compiles cleanly (`14/14` EXE / `25/25` 3-module under both `flat32` and `based64`), and matches 59 of 60 EXE functions in the default Unicorn comparison. See the extended results below.
- **Rebase address choice**: `RWL21.DLL`'s stock `0x10000000` collides with `difftest.py`'s Unicorn scratch mapping; rebasing `RWL21.DLL` to `0x10400000` and `RWDL8D21.DLL` to `0x11000000` keeps all three modules collision-free in `difftest.py`, Linux `win32hle`, and Windows `native32`.
- **Critical entry check (`run_lift.py`)**: verifies `MiB.exe` `EntryPoint`, `RWL21.DLL` `DllMain` (`0x10445BB0`) + all 84 ordinal exports imported by `MiB.exe`, and `RWDL8D21.DLL` `DllMain` (`0x110597F0`) + `_rwdev` (`0x110044C0`).

### Secondary entries

The historical 419-function EXE comparison returned 393 matches and 23 differences. Three addresses were absent. PCRecomp emits these as single-line entries that select a path in an enclosing function. The ordinary test driver looks for standalone bodies.

The `--count 419` run at `0498c7f` used a second, local driver for the entries below. The current `--count 418` run uses it for the first and third rows. It reads the actual generated entry and its owner, runs the original entry in Unicorn and compares completed cases to that path in the lifted C. The toolkit remains unchanged. Missing results, unknown owners, inconsistent skip counts and a run with no completed cases fail. A CPU fault or hang does not establish equivalence.

| UK entry → owner | Italian entry → owner | Vectors matched / completed per edition | CPU faults or hangs per edition |
| --- | --- | ---: | ---: |
| `00401BF8` → `00401A60` | `00401BF8` → `00401A60` | 3 / 3 | 47 |
| `0044449B` → `00444440` | `0044457B` → `00444520` | 3 / 3 | 47 |
| `0044BEAF` → `0044BEAD` | `0044C01F` → `0044C01D` | 10 / 10 | 40 |

In the 27 December run each edition reported 419 EXE addresses. The old checker combined 393 ordinary entries with no reported differences and the three secondary entries above into 396 matches. There were 23 documented differences. The old DLL samples had 36 of 40 and 38 of 40 entries without reported differences. The current checker separates incomplete cases.

## Native Linux host bring-up

The production 64-bit Linux `HLE_BASED` host (`src/runtime/mib_host.c`, `src/runtime/mib_avi.c`, `build-linux.sh`, `CMakeLists.txt`) runs cleanly against unmodified `sp00nznet/pcrecomp` (`0498c7f`) by solving **seven bring-up hurdles** via first-registered `win32hle` shims and four `-Wl,--wrap` linker wrappers:

1. **In-memory PE32 `.reloc` loading & `recomp_syscall` stub**: `mib_host.c` maps the user's unmodified retail `MiB.exe` (or `MIBDEMO.EXE`), `RWL21.DLL`, and `RWDL8D21.DLL` directly from `--game-dir`, applying PE32 `IMAGE_REL_BASED_HIGHLOW` relocations in memory to `0x10400000` and `0x11000000` (zero runtime dependency on `work/rebased/`), and supplies a `recomp_syscall` stub for unreachable `int 0x2b` data bytes in `RWL21.DLL` (`sub_10442E90`).
2. **`MSVFW32!MCIWndCreateA` calling convention & FFmpeg AVI playback**: `MCIWndCreateA` is variadic **`cdecl`** (not `stdcall`), so the shim returns `RET(DUMMY_MCI_HWND, 0)` without popping caller arguments, and `SendMessageA(MCIWNDM_GETMODE = 0x046A)` returns `MCI_MODE_STOP` (`0x020D`) once playback finishes or is skipped. When compiled with `-DMIB_WITH_FFMPEG`, `src/runtime/mib_avi.c` decodes the game's `320×240` `msvideo1 (CRAM/pal8)` video to `640×480` BGRA via `libswscale` and resamples `pcm_u8` audio to stereo `S16` via `hle_audio_stream_*`, with Space/ESC skip and a clean no-FFmpeg fallback.
3. **8-bit palettized display capabilities**: RenderWare's `RWDL8D21.DLL` refuses `RwOpen` unless `GetDeviceCaps` reports an 8-bit palettized display (`BITSPIXEL = 8`, `RASTERCAPS = 0x0100 RC_PALETTE`, `SIZEPALETTE = 256`, `NUMRESERVED = 20`) and `GetSystemPaletteEntries` returns the 20 Win95 static system palette colors.
4. **`LoadImageA(LR_LOADFROMFILE)` missing-file return value**: Upstream `win32hle/user32.c` returns a non-zero placeholder handle (`0x1C000003u`) even when the file does not exist, breaking `MiB.exe` (`0x004161B0`)'s fallback from `C:\ART\` to `C:\ART\COMMON\`. Returning true `0` (`NULL`) on missing files restores asset lookup across all menus and levels.
5. **8bpp DIB → 8bpp DirectDraw LUT `BitBlt`**: Upstream `win32hle/gdidc.c` converts 8bpp-to-8bpp blits to grayscale. Wrapping `hle_gdi_surface_dc`, `hle_gdi_release_dc`, and `hle_gdi_make_dib` (`-Wl,--wrap`) with palette tracking restores exact 8-bit indexed LUT blitting for `BitBlt` and `StretchBlt`.
6. **GDI-driven 8-bit DAC palette presentation**: `MiB.exe` (`0x0041DF80`) drives the 8-bit hardware palette through GDI `SelectPalette`/`RealizePalette` without always attaching an `IDirectDrawPalette` to the primary surface. Wrapping `hle_dd_frame` (`-Wl,--wrap=hle_dd_frame`) supplies the realized GDI system palette whenever no DirectDraw palette is attached, yielding full-color 640×480 frames in both live SDL2 windows and headless captures.
7. **Multi-language `.rsrc` `RT_STRING` LCID selection**: Upstream `win32hle/module.c` always picks the first resource language entry (`0x0407` German). Overriding `LoadStringA` walks `MiB.exe`'s 3-level `RT_STRING` tree by target LCID (`0x0407` DE, `0x0409` EN, `0x040C` FR, `0x0410` IT, `0x0419` RU) with UTF-16LE → CP1252 conversion and `--lang auto` fallback (`LC_ALL`/`LC_MESSAGES`/`LANG` → `setup.lid` → `0x0409` EN).

### Measured Linux build, FPS, AVI, and audio receipts

All four `./build-linux.sh` matrix configurations (`LIFT_OPT=-O0/-O1` × `WITH_FFMPEG=0/1`) and `CMake + Ninja` (`56/56` targets) compiled with **`0` warnings**, **`0` crashes**, **`373` bound imports (`0` unresolved)**, and passed `--test-gamepad`:

| Configuration | Build time | Binary size | Menu ready | Level 1 ready | Flips / FPS | Audio (`hle_audio_tap` @ 44100Hz) | Notes |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| `./build-linux.sh` (`LIFT_OPT=-O0`) | `8.18s` | `27 MB` | `2.40s` | `5.68s` | `206` flips in 16s (`12.9` avg / `~16.9` post-boot, WinMM timer-paced) | `497,404 / 663,552` nonzero stereo frames (`peak=32768`) | Fast dev rebuilds |
| `./build-linux.sh` (`LIFT_OPT=-O1`, default) | `52.93s` | `14 MB` | `2.34s` | `5.27s` (`0.41s` faster) | `211` flips in 16s (`13.2` avg / `~16.9` post-boot) | `520,710 / 663,552` nonzero stereo frames (`peak=32768`) | `0` visual regressions |
| `./build-linux.sh` (`LIFT_OPT=-O1 WITH_FFMPEG=0`) | — | `14 MB` | — | — | Compiles & links cleanly (`0` warnings) | — | Clean AVI skip fallback (`-O0` = `27 MB`) |
| `CMake + Ninja` (`-DPCRECOMP=...`) | `0.7s` cfg, `56/56` targets | — | — | — | `45` flips in 5s into `GameMgr_Run` (`0` warnings) | — | Portable `pcrecomp_gen.cmake` build |
| Real FFmpeg AVI run (`--cd-dir ... --max-movie-sec 2.0 --auto-play --max-sec 22`) | — | `14 MB` | After 3 intro AVIs | After `NY_IJ.AVI` | `175` DD flips into Level 1 3D walking | `640,212 / 969,728` nonzero stereo frames (`peak=32768`) | Decoded `PUB.AVI`, `TDL.AVI`, `GIGAWATT.AVI`, `NY_IJ.AVI` |

## Stage 3: All 8 levels, agents, combat, save/load, and smoke suite

**Campaign on 27 December 2026.** The [new campaign runner](campaign.md) plays from the title through the final opponent and ending request using game controls, including 32 saves and reloads. Its 222 checks are independent of the level selection tests below. The [movie audit](campaign.md#movie-checks) covers the 44 local AVIs per edition separately.

**Retest on 26 December 2026.** Both Linux builds passed all seven checks with FFmpeg and the dummy SDL drivers. The revised scripts observed K, L, X and J configurations in their swap windows and frame changes. Both hosts restored saves without a New York read. The first English trial missed the save write and failed. Wider intervals between the save-dialog inputs were followed by a complete passing run for each edition. The scripted routes use warps and the gamepad check is synthetic. The earlier results below describe the original suite.

All 8 retail levels, all playable agents (plus secret dev `AgentX`), combat/inventory, Options/Help/Credits, isolated `--save-dir` Save/Load round-trip, and live UK/EU English edition playback were verified in `build-linux/mib-recomp` with **`0` crashes** and **`0` unimplemented GDI stubs hit** (level/agent transitions driven via `CheatHandler` `0x004148F0`: `ESC` → `DOUGMATIC` → 8-level warp table `0x0045BEB0` and `AGENTJ`/`AGENTK`/`AGENTL`/`AGENTX`):

| Level (`.mib`) | Verified Agent(s) | Rendered Palette Colors | Measured 3D Pixel Delta | Notes |
| --- | --- | ---: | ---: | --- |
| `NewYork` (`NEWYORK.mib`) | `AgentJNY` | `215` | `9,033` px (combat) | Weapon cycling (`2..8`, `HOME`), `ALT` fire, `CAPS LOCK` inventory (`204` colors) |
| `HQ` (`HQ.MiB`) | `AgentJ` → `AgentK` (+ secret `AgentX`) | `213` / `201` (`204` for `AgentX`) | `4,936` px walk / `3,201` px J→K swap | Verified on both `retail-it-1.00` and `retail-en-1.00` (`SHOOTING GALLERY`, `208` colors) |
| `Arctic` (`ARCTIC.MiB`) | `AgentK` → `AgentL` | `188` / `187` | `67,394` px walk / `108,204` px K→L swap | Helipad spawn; also used for Save/Load round-trip |
| `Amazon` (`AMAZON.MiB`) | `AgentL` | `171` | `31,202` px walk | Moonlit compound dock |
| `Gallery` (`GALLERY.MiB`) | `AgentJ` | `86` | `9,387` px walk | Shooting Gallery score HUD (`SCARSO`/`BUONO`/`TOTALE`) |
| `Frales` (`FRALES.MiB`) | `AgentJ` | `160` | `4,399` px walk | Frales Island exterior |
| `UnderGnd` (`UNDERGND.MiB`) | `AgentJ` | `214` | `14,086` px walk | Arctic Underground biomechanical alien tunnel |
| `Temple` (`TEMPLE.MiB`) | `AgentJ` | `151` | `829` px walk | Amazon Temple interior |

- **Options, Help & Credits**: verified `OPZIONI` volume menu, `CONFIGURAZIONE TASTIERA` help screen, and `CREDITI` decoding `CREDITS.AVI` (`320×240 msvideo1`, `22050Hz/1ch` PCM, `18` video frames under `--max-movie-sec 1.2`).
- **Isolated `--save-dir` Save & Load round-trip**: `hle_set_overlay(g_game_dir, g_save_dir)` keeps the retail installation untouched. Pressing `F10` in Arctic (Agent K) and saving Slot 0 wrote a valid `482,345`-byte `SAVES/Save0000.MiB` (`Gigawatt Studios / Men in Black v1.00 / Save Game File`). After a fresh process restart, `LOAD GAME` displayed the saved 320×240 Arctic thumbnail on Slot 0 and restored Arctic + Agent K directly without opening `NEWYORK.mib` (`196` colors, `51,773` px post-reload walking delta, `0` crashes).
- **Live UK/EU English edition (`retail-en-1.00`)**: building an isolated 3-module EN binary (`8,941` dispatch entries, `0` warnings) against the exact same `src/runtime/mib_host.c` (zero hardcoded guest VAs) auto-detected `setup.lid=0009 → lang=en(0x0409)`, booted `0x00445390` → English Main Menu (`docs/screenshots/09-main-menu-en.png`) → `NEWYORK.mib` (`215` colors) → `GIVEME` (`Cheat: All Weapons`) → `HQ.MiB` (`SHOOTING GALLERY`, `docs/screenshots/10-mib-hq-en.png`, `208` colors, `307` flips, `613,594/1,000,448` nonzero audio frames, `0` crashes).
- **Automated regression suite (`tools/smoke_levels.py`)**: **`PASS (7/7 checks, 87.93s)`** covering `gamepad_selftest`, `lang_rt_string` (`--lang en` vs `--lang it`), `levels_part1_menu_combat_agents`, `levels_part2_gallery_frales_undergnd_temple`, `save_load_roundtrip`, `demo_mode_missing_movies` (`--demo` without `--cd-dir` → 216-color Level 1), and `avi_cutscenes_and_credits`.

## Stage 4: Windows 32-bit `native32` host and MinGW check

**Retest on 26 December 2026.** Fresh MSVC x86 builds resolved both matched installations on a case-sensitive share and rejected the opposite executable. Each timed eight-second headless run produced a 640×480 menu capture identical to its Linux counterpart. Interactive DirectDraw now forwards physical cursor calls. Its routing was tested with simulated input only.

### Windows 32-bit `native32` (`src/runtime/mib_win32_native.c`, `build.cmd`, `CMakeLists.txt`)

- **Build verification on Windows 11**: Visual Studio 18 Professional (`MSVC 19.51.36260.0`, `Hostx64\x86\cl.exe`), `CMake 4.3.1-msvc1`, and `Ninja 1.13.2` invoked through `build.cmd` (`vswhere.exe` + `vcvarsall.bat amd64_x86`) built **`31 / 31` targets cleanly in `17s`** with **`0` warnings** on `mib_win32_native.c` at `/W3`.
- **PE layout**: `x86 (0x014C)`, static CRT (`34.2 MB`, zero external VC++ redistributable DLLs), `ImageBase 0x60000000`, `DYNAMICBASE=False`, `NXCOMPAT=True`, `LARGEADDRESSAWARE=True`, `SizeOfStackReserve=0x40000` (keeping the initial process stack below `0x00400000` while `native32_hold_image`/`native32_hold_range` reserve `0x00400000`, `0x10400000`, and `0x11000000`, and `main()` runs lifted code on a dedicated 16 MB worker thread).
- **Runtime architecture**:
  - Auto-detects full 3-module lifted RenderWare (`MiB.exe` + in-memory PE32 `.reloc` for `RWL21.DLL` [`4,770` fixups] and `RWDL8D21.DLL` [`26,157` fixups], `0` unresolved across `373` IAT slots) or `--native-rw` / `--exe-only` native DLL mode (`195` native + `29` shimmed, `0` unresolved).
  - Pre-sets Criterion's `RWDEVICE` environment variable to lifted `RWDL8D21.DLL` before `RWL21.DLL`'s `DllMain` snapshots `GetEnvironmentStringsA`, preventing RWL21's fixed-buffer `PATH` scan from failing on long Windows 10/11 `PATH` variables.
  - Built-in 8-bit software `IDirectDraw` (`softdd`, backed by top-down 8bpp `CreateDIBSection` + `StretchDIBits`) runs windowed and headless safely without forcing 256-color display mode switches; `--native-ddraw` forwards to real `ddraw.dll` (with `__COMPAT_LAYER=256COLOR` unless `--no-compat-color`).
  - Seeds a private temporary `REGEDIT4` file via `native32_registry()` (`SETUP=4`/`3`, leaving `--game-dir` read-only), supports `--lang <auto|en|it|de|fr|ru>` `.rsrc` `RT_STRING`, `--demo` / `MIBDEMO.EXE`, `Program DLLs/` + `Shared DLLs/`, and case-insensitive `CreateFileA`/`LoadImageA` fallback for case-sensitive NTFS / WSL2 volumes.
- **Dry-run & live Windows 11 boot receipts**:
  - Dry-runs (`--dry-run` with `--lang en`, `--demo --lang it`, and `--native-rw --lang de`): all exited `RC=0` with `0` unresolved IATs and exact localized `RT_STRING[31]`.
  - Live Windows 11 headless boot (`--headless --skip-movies --max-sec 8 --lang en --capture-dir ...`): **`BOOT_RC=0`**, `DllMain` `1`/`1`, `LoadLibraryA("RWDL8D21.dll") → lifted 0x11000000`, **`82` flips (`85` presents), `25,253,500` indirect calls, `0` crashes** inside `GameMgr_Run (sub_00419980)`, capturing 640×480 Main Menu matching Linux `win32hle` `docs/screenshots/01-main-menu.png` **`307,200 / 307,200` pixels (`0` diffs, `100.0000%` exact parity)**.

### MinGW-w64 `win32hle` check

On Windows, x64 GCC and Ninja linked both retail editions with SDL2, SDL2_ttf and FFmpeg from a local SDK. The [normal player and dedicated campaign tester](building.md#option-2-windows-64-bit-win32hle-mingw-w64--sdl2) are separate builds. Only the latter uses the test clock. The MSVC x86 results above cover a different host.

## Stage 5: Modern comfort, gamepad, and 16-bit/hi-res RenderWare evaluation

### Linux display scaling & SDL2 GameController (`src/runtime/mib_host.c`)

- **Display comfort**: `--scale <1..4>` (clamped to desktop), `--integer-scale`, `--scale-mode <sharp|smooth|crt|nearest|integer>` (`F12` cycles live), `--aspect <4:3|stretch>` (full-viewport stretch via `hle_screen_hold` without extra linker wraps), `--bars <black|blur>`, and live `Alt+Enter` / `F11` fullscreen toggle preserved even during active AVI cutscenes.
- **SDL2 GameController + `WINMM` joystick bridge** (`--gamepad` default on / `--no-gamepad`): implements live `WINMM` `joyGetNumDevs`, `joyGetDevCapsA` (`JOYCAPSA`), `joyGetPos`, and `joyGetPosEx` alongside an edge-tracked keyboard action bridge (so an idle controller never overrides keyboard input):
  - Left stick / D-pad → Arrow keys (`Move`/`Turn`), Right stick → Menu cursor
  - `A` → `SPACE` (Use/Action), `B` / `LS` → `SHIFT` (Run), `X` / `RT` → `ALT` (Fire/Attack), `LT` / `LB` → `CTRL` (Jump/Aim)
  - `Y` → `CAPS LOCK` (Inventory), `RB` → `HOME` (Cycle Weapons), `Back` → `PGUP` (Cycle Items), `Start` → `ESC` (Menu / AVI skip)
- **Self-test receipt (`--test-gamepad`)**: `[gamepad-test] PASS: joyGetNumDevs=1, joyGetDevCapsA='Synthetic MIB TestPad', joyGetPos=(32768,4768,btns=0xD), VK bridge press/release verified`.

### Measured architectural constraints on 16-bit (`RWDL6D21`/`RWDLMD21`) & hi-res 3D RenderWare

Direct disassembly of `MiB.exe` and `RWL21.DLL` shows why swapping `RWDL8D21.DLL` for a 16-bit driver or enlarging `RwCreateUserRaster` in place is **not cleanly hookable without breaking 2D/3D compositing**:

1. **8-bit palettized surface lock-in**: `GameMgr_Init` (`0x004187C0`) invokes `DirectDrawMgr_ctor` (`0x00406AC0`) and `DirectDraw_Init` (`0x00406BC0`), which hardcode `SetDisplayMode(640, 480, 8)` (`0x00406C61`) and `CreatePalette(DDPCAPS_8BIT)` (`0x00406D67`); `RenderWare_Init` (`0x0041DC00`, `RwCreateUserRaster` call site `0x0041DCEB`) binds `RwCreateUserRaster(640, 480, stride>=640, lpSurface)` directly onto the 8-bit `DDSCAPS_OFFSCREENPLAIN` surface (`[g_DirectDrawMgr+0x101C]`). `RWDL6D21.DLL` and `RWDLMD21.DLL` expect 16-bit RGB555/565 user rasters and score below `RWDL8D21.DLL` (`+1`) in `RwFindDisplayDevice`.
2. **Tight 640×480 8bpp pixel coupling**: the same 640×480 8-bit byte buffer is shared 1:1 across `1,820` 8-bit palettized BMP backdrops, room foredrop occlusion z-masks (`0x004078D0`), the `SaveLoad` 320×240 thumbnail generator (`0x00413650`), `SaveScreenshot_BMP` (`0x00408060`), `RenderWare_ApplyPalette` (`0x0041DF80`, 236 logical entries), `12` hardcoded `push 640`/`push 480` sites, and fixed 640×480 UI hit-rectangles (`9000.sht`, `9800.sht`, `SaveLoad` `0x17F..0x261`).

Keeping authentic 640×480 8-bit rendering internally and scaling cleanly through SDL2 (`4:3` / integer / sharp / smooth / CRT) preserves exact 2D/3D foredrop occlusion, palette fades, and UI hitboxes with zero visual regressions.
