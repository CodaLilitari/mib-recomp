# Bring-up notes

Unless noted otherwise, virtual addresses refer to the verified Italian 1.00 PC CD-ROM build (`MIW1P2F0AAA2`, Gremlin Interactive, `MiB.exe` PE timestamp `1997-10-30 16:23:59 UTC`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`) mapped at the fixed 3-module bases: `MiB.exe` (`0x00400000`), `RWL21.DLL` (`0x10400000`), and `RWDL8D21.DLL` (`0x11000000`). Verified `MiB.exe` symbols (`230` entries: `101` functions, `90` thunks, `10` vtables, `29` globals) are tracked in [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv).

## Executable profile

| Property | Measured value |
| --- | --- |
| File | `MiB.exe`, `499,200` bytes |
| SHA-256 | `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731` |
| Format | PE32 x86 GUI, `ImageBase` `0x00400000`, `EntryPoint` `0x00445480` (`WinMainCRTStartup`), `WinMain` `0x00403020` |
| Compiler / CRT | Microsoft Visual C++ 4.20 (`MajorLinkerVersion=4, MinorLinkerVersion=20`), static multithreaded CRT (`LIBCMT`), C++ with MSVC EH/SEH, no RTTI, no Debug Directory (`0` `__FILE__` strings) |
| Code section (`.text`) | `0x00401000..0x00453086` (`336,006` virtual bytes / `336,384` raw bytes, Shannon entropy `6.4732`) |
| Relocations (`.reloc`) | Intact (`0x68d2` virtual bytes) |
| Packer / DRM | None (no SafeDisc, SecuROM, UPX, overlay, or TLS callbacks) |

## Import surface

`MiB.exe` imports **224 functions across 9 DLLs**:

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

1. **Command-line flags**: `WinMain` (`0x00403020`) calls `GetCommandLineA` at `0x004030DE` and discards the return value (no active release flags). On startup it saves keyboard state via `GetKeyboardState`, clears `VK_CAPITAL` (inventory toggle) and `VK_NUMLOCK` via `SetKeyboardState`, and restores them on exit.
2. **Demo flag (`0x0041220F`)**: `InitPathsAndRegistry` (`0x00412170`) splits the executable path via `_splitpath`. If the basename equals `"MIBDEMO"` (case-insensitive `_stricmp`), it sets the app name to `"Men in Black Demo"` and sets **`g_Flags (0x0045BC18) |= 0x1000`**, bypassing the CD-ROM check.
3. **Registry layout (`0x00412290..0x0041254F`)**:
   - Reads `PUBLISHER` (`REG_SZ`, `"Gremlin Interactive"` on the Italian CD-ROM) from `HKLM\Software\Gigawatt Studios\<AppName>`.
   - Reads `CDROM` (`g_CdromDir 0x004634F8`), `PATH` (`g_PathDir 0x004604D8`), and `SETUP` (`REG_DWORD`) from `HKLM\Software\<PUBLISHER>\<AppName>\1.0`.
   - `SETUP` (`1..4`, jump table `0x00412984`) routes `ART\`, `ART\3D\`, `DATA\`, `AUDIO\`, and `MOVIES\` between `CDROM` and `PATH` (`1` Minimum, `2` Standard, `3` Maximum). An **undocumented `SETUP = 4` mode** routes all five asset folders — including `MOVIES\` — to `PATH`. `SAVES\` (`0x00460110`) always resolves to `<PATH>\SAVES\`.
4. **CD-ROM check (`CDROM_EnsurePresent` `0x00402B90` / `CDROM_FindDiscDrive` `0x00402C40`)**:
   - Returns immediately if `(g_Flags & 0x1000) != 0`.
   - Otherwise checks `<CDROM>\Movies\Gigawatt.avi` via `FindFirstFileA`; if absent, iterates logical drives `C:\`..`Z:\` via `GetLogicalDrives` → `GetDriveTypeA` → `GetVolumeInformationA` matching volume label `"MiB"` (case-insensitive) plus `Movies\Gigawatt.avi`. On failure, shows localized `RT_STRING` ID 31 retry dialog.
5. **Config & assets**: `MIB.ini` stores `EFFECTSVOL %d`, `MUSICVOL %d`, and an integer option line. Every asset on the disc is an uncompressed loose file (`1,820` 8-bit BMPs, `896` uncompressed PCM WAVs, `44` MS Video 1 `MSVC` 320×240 AVIs, `633` `.cea` animations, `146` `.cem` models, `JASC-PAL` palettes, and compiled `v1.00.37` `.mib`/`.bin` files alongside plain-text source scripts).

## Boot path

Traced execution path from PE entry to playable 3D gameplay (verified end-to-end in `src/runtime/mib_host.c`):

1. **DLL init**: `DllMain(DLL_PROCESS_ATTACH)` runs on `RWDL8D21.DLL` (`0x110597F0`) and `RWL21.DLL` (`0x10445BB0`), both returning `1`.
2. **`WinMainCRTStartup` (`0x00445480`)**: standard MSVC 4.20 static multithreaded CRT init (heap, TLS, stdio, `_cinit` `0x00443F60`), calls `WinMain` (`0x00403020`).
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
6. **`GameMgr_Run` (`0x00419980`) & `RenderWare_RenderFrame` (`0x00440A40`)**: pumps `PeekMessageA`/`TranslateMessage`/`DispatchMessageA`, runs background loading animation (`CARICAMENTO IN CORSO`) on a worker thread (`AnimThread_Start` `0x004134A0` → `CreateThread`), and renders each 3D frame by locking the offscreen DirectDraw surface (`DDLOCK_WAIT | DDLOCK_SURFACEMEMORYPTR = 0x21`) and calling `RwSetUserRasterParameters` → `RwInvalidateCameraViewport` → `RwBeginCameraUpdate` → `RwRenderScene` → optional `TargetSprite_Render` → `RwEndCameraUpdate`.

### Exception frames and WinMM timing notes

- **Exception frames (`fs:[0]`)**: Across all `301` `mov dword ptr fs:[0], esp` sites in `MiB.exe` `.text`, `290` are C++ EH frames targeting `__CxxFrameHandler` (`0x00443C40`, supported by `win32hle/eh32.c`; `216` matched directly by `pcrecomp`'s `eh32.frame()` and `74` where MSVC 4.20 schedules one instruction between `push eax` and `mov dword ptr fs:[0], esp`), `10` are SEH frames targeting `_except_handler3` (`0x00447604` — all `10` in static MSVC 4.20 CRT, `0` in game code; `5` matched by `eh32.frame()`), and `1` is a CRT internal handler (`0x00443EC4`).
- **WinMM timer spin-wait (`0x004085C0`)**: Immediately after `timeSetEvent`, `WinMM_Timer_Start` sets `g_TimerCheck (0x0045F508) = 10` and spins for `1,000 ms` calling `timeGetTime()` waiting for the asynchronous timer callback to write `g_TimerCheck = 0xFFFF` (retries 10× then aborts with `RT_STRING` ID 30). `win32hle`'s timer thread cleanly satisfies this under `mib_host.c`.

## RenderWare 2.1 driver selection and Win32 surface

`RWL21.DLL` (`RwOpen` `0x10038AC0` → `RwFindDisplayDevice` `0x100384E0`) searches the app directory, `GetSystemDirectoryA()`, and `PATH` for `RWDL*.dll` (or `RWDEVICE`), invokes `_rwdev("MSWindows", NULL, sysTable)`, queries each driver's `0xAC`-byte `RwDeviceCaps`, and scores it with:

```text
score = popcount(caps[+0x78] & ~0x2000) - (caps[+0x60] >> 3) - (caps[+0x64] >> 4) - (caps[+0x68] >> 7)
```

Across the six shipped software rasterizers, **`RWDL8D21.DLL` (`2.1.06 FCS`, 8-bit DirectDraw)** wins strictly with score **`+1`** (`RWDL8B21.DLL`: `0`, `RWDLMD21.DLL`: `0`, `RWDL6D21.DLL`: `-1`, `RWDLMB21.DLL`: `-1`, `RWDL6B21.DLL`: `-2`), matching `RWL21.DLL`'s own `1997-05-12` FCS build.

Lifting `MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL` together satisfies all 84 `RWL21.DLL` ordinal imports and `_rwdev` (`0x110044C0`) internally, leaving a combined Win32 import union of **159 unique functions across 8 DLLs** (`373` total IAT slots across the 3 PEs), of which **`150 / 159` (`94.3%`)** already existed in upstream `pcrecomp/runtime/win32hle` (`0498c7f`) and the remaining **9** (`GetKeyboardType`, `SetKeyboardState`, `UnregisterClassA`, `UnrealizeObject`, `GdiFlush`, `GetBitmapBits`, `GetDIBits`, `SetDIBitsToDevice`, `MCIWndCreateA`) are implemented inside `src/runtime/mib_host.c` without modifying `pcrecomp`.

## 3-module lift, compile, and differential verification

Measured on the Italian 1.00 retail installation (`MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL`) with `pcrecomp` `0498c7fa5c2ddfbdca7243185c75f9be851d62bd` and recorded in [data/baseline.json](../data/baseline.json):

| Module | Fixed base | Catalog funcs | Code coverage | Lifted / alias | Lift errors | No-term | Unimpl ops | Chunks / lines | `flat32` & `based64` | Unicorn difftest (`seed 7`, `50` cases/fn) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `mib` (`MiB.exe`) | `0x00400000` | `4,875` (`2,176` starts, `2,699` aliases incl. `1,295` EH funclets, `88` thunks) | `95.5%` (`321,388 / 336,384` B) | `3,441` / `1,434` | `0` | `0` | `0` | `13` / `240,689` | OK | `59 / 60` (`1` known CRT `0x0044888E`, `0` unexpected) |
| `rwl21` (`RWL21.DLL`) | `0x10400000` | `2,304` (`1,324` starts, `980` aliases; `660` export+padded seeds) | `95.5%` (`314,939 / 329,728` B) | `1,283` / `1,021` | `0` | `1` | `0` | `6` / `228,275` | OK | `36 / 40` (`4` known CRT, `0` unexpected) |
| `rwdl8d21` (`RWDL8D21.DLL`) | `0x11000000` | `1,769` (`733` starts, `1,036` aliases incl. `291` in `cseg`; `186` seeds) | `97.6%` (`457,439 / 468,480` B) | `704` / `1,065` | `0` | `0` | `0` | `5` / `434,148` | OK | `38 / 40` (`2` known, `0` unexpected) |
| **Combined** (+`recomp_funcs.h` / `recomp_dispatch.c`: `17,907` lines) | — | **`8,948`** | — | **`5,428` / `3,520`** (`+0` added) | **`0`** | `1` | **`0`** | **`24` chunks (`25` TUs) / `921,019` lines** (`16.7s`) | **`25/25` `flat32` + `25/25` `based64` OK** | **`133 / 140`** exact, `7` known CRT/div0, **`0` unexpected** |

Additional verification receipts:
- **Rebase address choice**: `RWL21.DLL`'s stock `0x10000000` collides with `difftest.py`'s Unicorn scratch mapping; rebasing `RWL21.DLL` to `0x10400000` and `RWDL8D21.DLL` to `0x11000000` keeps all three modules collision-free in both `difftest.py` and the Linux host.
- **Critical entry check (`run_lift.py`)**: verifies `MiB.exe` `EntryPoint` (`0x00445480`), `RWL21.DLL` `DllMain` (`0x10445BB0`) + all 84 ordinal exports imported by `MiB.exe`, and `RWDL8D21.DLL` `DllMain` (`0x110597F0`) + `_rwdev` (`0x110044C0`).
- **Exhaustive `MiB.exe` leaf sweep (`419` eligible leaves × `50` vectors, seed `7`)**: **`393 / 419`** exact match, `23` documented CRT/harness diffs (`0` unexpected, `0` real lifter bugs), `3` not reported (`21` in static MSVC 4.20 CRT `0x00444520..0x00451EC0` — x87 `fnstsw`/depth-0 underflow, 64-bit `div` div0, SEH-framed helper, undefined `OF`/`ZF` on `_allshl`/`_allmul`, `memcpy` jump table — plus `0x0041E891` shared epilogue tail and `0x00421770` void float-epsilon helper matching 100% on memory/flags/branches and differing only in dead `ax` `fnstsw` TOP bits). All `29` documented diffs across the 3 modules are itemized in [data/baseline.json](../data/baseline.json).

## Native Linux host bring-up

The production 64-bit Linux `HLE_BASED` host (`src/runtime/mib_host.c`, `src/runtime/mib_avi.c`, `build-linux.sh`, `CMakeLists.txt`) runs cleanly against unmodified `sp00nznet/pcrecomp` (`0498c7f`) by solving **six bring-up hurdles** via first-registered `win32hle` shims and four `-Wl,--wrap` linker wrappers:

1. **In-memory PE32 `.reloc` loading & `recomp_syscall` stub**: `mib_host.c` maps the user's unmodified retail `MiB.exe`, `RWL21.DLL`, and `RWDL8D21.DLL` directly from `--game-dir`, applying PE32 `IMAGE_REL_BASED_HIGHLOW` relocations in memory to `0x10400000` and `0x11000000` (zero runtime dependency on `work/rebased/`), and supplies a `recomp_syscall` stub for unreachable `int 0x2b` data bytes in `RWL21.DLL` (`sub_10442E90`).
2. **`MSVFW32!MCIWndCreateA` calling convention & FFmpeg AVI playback**: `MCIWndCreateA` is variadic **`cdecl`** (not `stdcall`), so the shim returns `RET(DUMMY_MCI_HWND, 0)` without popping caller arguments, and `SendMessageA(MCIWNDM_GETMODE = 0x046A)` returns `MCI_MODE_STOP` (`0x020D`) once playback finishes or is skipped. When compiled with `-DMIB_WITH_FFMPEG`, `src/runtime/mib_avi.c` decodes the game's `320×240` `msvideo1 (CRAM/pal8)` video to `640×480` BGRA via `libswscale` and resamples `pcm_u8` audio to stereo `S16` via `hle_audio_stream_*`, with Space/ESC skip and a clean no-FFmpeg fallback.
3. **8-bit palettized display capabilities**: RenderWare's `RWDL8D21.DLL` refuses `RwOpen` unless `GetDeviceCaps` reports an 8-bit palettized display (`BITSPIXEL = 8`, `RASTERCAPS = 0x0100 RC_PALETTE`, `SIZEPALETTE = 256`, `NUMRESERVED = 20`) and `GetSystemPaletteEntries` returns the 20 Win95 static system palette colors.
4. **`LoadImageA(LR_LOADFROMFILE)` missing-file return value**: Upstream `win32hle/user32.c` returns a non-zero placeholder handle (`0x1C000003u`) even when the file does not exist, breaking `MiB.exe` (`0x004161B0`)'s fallback from `C:\ART\` to `C:\ART\COMMON\`. Returning true `0` (`NULL`) on missing files restores asset lookup across all menus and levels.
5. **8bpp DIB → 8bpp DirectDraw LUT `BitBlt`**: Upstream `win32hle/gdidc.c` converts 8bpp-to-8bpp blits to grayscale. Wrapping `hle_gdi_surface_dc`, `hle_gdi_release_dc`, and `hle_gdi_make_dib` (`-Wl,--wrap`) with palette tracking restores exact 8-bit indexed LUT blitting for `BitBlt` and `StretchBlt`.
6. **GDI-driven 8-bit DAC palette presentation**: `MiB.exe` (`0x0041DF80`) drives the 8-bit hardware palette through GDI `SelectPalette`/`RealizePalette` without always attaching an `IDirectDrawPalette` to the primary surface. Wrapping `hle_dd_frame` (`-Wl,--wrap=hle_dd_frame`) supplies the realized GDI system palette whenever no DirectDraw palette is attached, yielding full-color 640×480 frames in both live SDL2 windows and headless captures.

### Measured build, FPS, AVI, and audio receipts

All runs executed cleanly with **`0` compiler warnings**, **`0` crashes**, **`373` bound imports (`0` unresolved)**, and **`8,948` dispatch entries**:

| Configuration | Build time | Binary size | Menu ready | Level 1 ready | Flips / FPS | Audio (`hle_audio_tap` @ 44100Hz) | Notes |
| --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| `./build-linux.sh` (`LIFT_OPT=-O0`) | `8.18s` | `27 MB` | `2.40s` | `5.68s` | `206` flips in 16s (`12.9` avg / `~16.9` post-boot, WinMM timer-paced) | `497,404 / 663,552` nonzero stereo frames (`peak=32768`) | Fast dev rebuilds |
| `./build-linux.sh` (`LIFT_OPT=-O1`, default) | `52.93s` | `14 MB` | `2.34s` | `5.27s` (`0.41s` faster) | `211` flips in 16s (`13.2` avg / `~16.9` post-boot) | `520,710 / 663,552` nonzero stereo frames (`peak=32768`) | `0` visual regressions |
| `./build-linux.sh` (`WITH_FFMPEG=0`) | — | `27 MB` | — | — | Compiles & links cleanly (`0` warnings) | — | Clean AVI skip fallback |
| `CMake + Ninja` (`-DPCRECOMP=...`) | `0.7s` cfg, `56/56` targets | — | — | — | `45` flips in 5s into `GameMgr_Run` (`0` warnings) | — | Portable `pcrecomp_gen.cmake` build |
| Real FFmpeg AVI run (`--cd-dir ... --max-movie-sec 2.0 --auto-play --max-sec 22`) | — | `14 MB` | After 3 intro AVIs | After `NY_IJ.AVI` | `175` DD flips into Level 1 3D walking | `640,212 / 969,728` nonzero stereo frames (`peak=32768`) | Decoded `PUB.AVI`, `TDL.AVI` (`5,383` RGB colors), `GIGAWATT.AVI`, `NY_IJ.AVI` |
