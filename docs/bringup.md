# Bring-up notes

Unless noted otherwise, virtual addresses refer to `MiB.exe` from the verified Italian 1.00 PC CD-ROM build (`MIW1P2F0AAA2`, Gremlin Interactive, PE timestamp `1997-10-30 16:23:59 UTC`, SHA-256 `d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731`, `ImageBase` `0x00400000`). Verified symbols (`230` entries: `101` functions, `90` thunks, `10` vtables, `29` globals) are tracked in [symbols/mib-it-1.00.csv](../symbols/mib-it-1.00.csv).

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

Traced execution path from PE entry to the first rendered 3D/menu frame:

1. **`WinMainCRTStartup` (`0x00445480`)**: standard MSVC 4.20 static multithreaded CRT init (heap, TLS, stdio, `_cinit` `0x00443F60`), calls `WinMain` (`0x00403020`).
2. **`WinMain` (`0x00403020`)**: saves `hInstance` (`g_hInstance 0x0045F4B0`), installs `CrashFilter_UnhandledException` (`0x00402F30`) via `SetUnhandledExceptionFilter`, runs `InitPathsAndRegistry` (`0x00412170`), builds `<g_ArtDir>COMMON\`, resets Caps/NumLock, and calls `GameMain` (`0x0042EE40`).
3. **`GameMain` (`0x0042EE40`)**: opens `<PATH>\MIB.bin` via `BinStream_OpenRead` (`0x00411AC0`), constructs the `0xE4`-byte `GameMgr` (`g_GameMgr 0x00463858`, vtable `0x00455200`, default level `"NEWYORK"`), deserializes `MIB.bin` (`0x0041BDC0`: intro AVI sequence `PUB.AVI`/`TDL.AVI`/`GIGAWATT.AVI`, fonts, loading frames `M910T000..011.BMP`, explosions), then drives `GameMgr_Init` (`0x004187C0`) → `GameMgr_Run` (`0x00419980`) → `GameMgr_Shutdown` (`0x00419660`).
4. **`GameMgr_Init` (`0x004187C0`)**:
   - Checks desktop color depth via `GetDeviceCaps(GetDC(NULL), BITSPIXEL)` (`>= 8` required; aborts with `RT_STRING` ID 45 otherwise).
   - Registers `"Men in Black"` window class (`WndProc` `0x004066D0`), creates fullscreen `WS_POPUP | WS_EX_TOPMOST` window (`g_hWnd 0x0045B6E8`).
   - **`DirectDraw_Init` (`0x00406BC0`)**: `DirectDrawCreate`, `SetCooperativeLevel(DDSCL_EXCLUSIVE | DDSCL_FULLSCREEN)`, `SetDisplayMode(640, 480, 8)`, creates primary + back flipping surfaces, 256-color `IDirectDrawPalette` (`DDPCAPS_8BIT`), and `DDSCAPS_OFFSCREENPLAIN` surface.
   - **Intro AVIs (`MCIWnd_PlayAVI` `0x00417140`)**: calls `lpDD->FlipToGDISurface()`, pauses DirectDraw & SoundMgr, opens `<MOVIES\><file>` with `MCIWndCreateA(hWnd, hInst, 0xC00A, ...)`, sends `MCIWNDM_SETZOOM` (`0x46C`, `200%` = 320×240 → 640×480), `MCIWNDM_SETVOLUME` (`0x46E`), `MCIWNDM_PLAY` (`0x806`), and polls `MCIWNDM_GETMODE` (`0x46A`) for `MCI_MODE_STOP` (`0x20D`) / `MCI_MODE_NOT_READY` (`0x20C`) or Spacebar after 2 s.
   - **`DirectSound_Init` (`0x0041E700`) → `SoundMgr_InitChannels` (`0x0041E8B0`) → `WinMM_Timer_Start` (`0x004085C0`)**: opens exclusive DirectSound primary buffer (`22050 Hz`, 16-bit mono), starts the periodic `timeSetEvent` audio streaming timer, and loads `MIB.ini` (`0x00412050`). Failure offers `RT_STRING` ID 32 to continue silent.
   - **`Input_Init` (`0x00414720`)**: queries `GetKeyboardType`, `joyGetPos`, `joyGetDevCapsA`.
   - **`RenderWare_Init` (`0x0041DC00`)**: calls `RwOpen("MSWindows", NULL)`, `RwSetShapePath("<ART\3D\>TEXTURES", 1)`, enables gamma/dithering, opens texture dictionary, locks DirectDraw surface (`0x00407510`) → `RwCreateUserRaster(640, 480, 8, lpSurface)` → unlocks (`0x00407610`), and builds `CAMERA` (`0x00410D40` / `0x00410F40`).
   - Loads initial palette (`0x0041DF80` / `0x00407BE0`), displays `LOGO.BMP`, creates the RenderWare scene, and loads UI shots `9000.bin` (main menu), `9800.bin` (options/help), and `9805.bin`.
5. **`GameMgr_Run` (`0x00419980`) & `RenderWare_RenderFrame` (`0x00440A40`)**: pumps `PeekMessageA`/`TranslateMessage`/`DispatchMessageA` (`WaitMessage` when inactive), runs background loading animation on a worker thread (`AnimThread_Start` `0x004134A0` → `CreateThread`), and renders each 3D frame by locking the offscreen DirectDraw surface (`DDLOCK_WAIT | DDLOCK_SURFACEMEMORYPTR = 0x21`) and calling `RwSetUserRasterParameters` → `RwInvalidateCameraViewport` → `RwBeginCameraUpdate` → `RwRenderScene` → optional `TargetSprite_Render` → `RwEndCameraUpdate`.

### Known bring-up hazards

1. **WinMM timer spin-wait (`0x004085C0`)**: Immediately after `timeSetEvent`, `WinMM_Timer_Start` sets `g_TimerCheck (0x0045F508) = 10` and spins for `1,000 ms` calling `timeGetTime()` without pumping messages, waiting for the asynchronous timer callback to write `g_TimerCheck = 0xFFFF` (retries 10× then aborts with `RT_STRING` ID 30). Under `win32hle` (where `timeSetEvent` callbacks run on a pthread taking the guest lock), `timeGetTime()` must briefly yield the guest lock so the timer thread can fire.
2. **Exception frames (`fs:[0]`)**: Across all `301` `mov dword ptr fs:[0], esp` sites in `MiB.exe` `.text`, `290` are C++ EH frames targeting `__CxxFrameHandler` (`0x00443C40`, supported by `win32hle/eh32.c`; `216` matched directly by `pcrecomp`'s `eh32.frame()` and `74` where MSVC 4.20 schedules one instruction between `push eax` and `mov dword ptr fs:[0], esp`), `10` are SEH frames targeting `_except_handler3` (`0x00447604` — all `10` in static MSVC 4.20 CRT, `0` in game code; `5` matched by `eh32.frame()`), and `1` is a CRT internal handler (`0x00443EC4`).
3. **MCIWnd AVI player (`MSVFW32.dll!MCIWndCreateA`)**: Not yet in upstream `win32hle`. Because `MCIWnd_PlayAVI` sends only 4 messages (`0x46C`, `0x46E`, `0x806`, `0x46A` waiting for `0x20D`), a minimal ~25-line shim gets past intro videos into the main menu on Day 1, and full MS Video 1 (`MSVC`) decoding can bind to 64-bit `libavformat`/`libavcodec`.
4. **Desktop color depth**: `GameMgr_Init` (`0x004187F3`) requires `GetDeviceCaps(GetDC(NULL), BITSPIXEL) >= 8` (avoiding 24bpp per `README.TXT`).

## RenderWare 2.1 multi-module lift feasibility

### Driver discovery and selection

`RWL21.DLL` (`RwOpen` `0x10038AC0` → `RwFindDisplayDevice` `0x100384E0`) searches the app directory, `GetSystemDirectoryA()`, and `PATH` for `RWDL*.dll` (or the explicit path in `RWDEVICE`), loads each candidate via `LoadLibraryA` + `GetProcAddress("_rwdev")`, queries its `0xAC`-byte `RwDeviceCaps`, and scores it with:

```text
score = popcount(caps[+0x78] & ~0x2000) - (caps[+0x60] >> 3) - (caps[+0x64] >> 4) - (caps[+0x68] >> 7)
```

Across the six shipped software rasterizers, **`RWDL8D21.DLL` (`2.1.06 FCS`, 8-bit DirectDraw)** wins strictly with score **`+1`** (`RWDL8B21.DLL`: `0`, `RWDLMD21.DLL`: `0`, `RWDL6D21.DLL`: `-1`, `RWDLMB21.DLL`: `-1`, `RWDL6B21.DLL`: `-2`), matching `RWL21.DLL`'s own `1997-05-12` FCS build.

### Multi-module lift and compile probe

All three RenderWare DLLs retain intact `.reloc` sections and were rebased, cataloged, lifted (`pcrecomp` `0498c7f`), compile-checked in both `flat32` and `based64`, and Unicorn-difftested outside this repository:

| Module | Rebased VA range | Catalog funcs (`.text` / `cseg`) | Coverage | Lifted / alias | Errors | Unimpl ops | Chunks / lines | `flat32` | `based64` | Unicorn difftest (`40` leaves × `30` cases) |
| --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- | --- | --- |
| `RWL21.DLL` | `0x10400000..0x10466000` | `2,314` (`2,308` / `6`) | `95.5%` | `1,283` / `1,031` | `0` | `0` | `6` / `228,360` | `7/7 OK` | `7/7 OK` | `36/40` ok (`4` CRT-only diffs; `36/36` RW exact) |
| `RWDL8D21.DLL` | `0x11000000..0x1108F000` | `1,769` (`1,478` / `291`) | `97.6%` | `704` / `1,065` | `0` | `0` | `5` / `434,148` | `6/6 OK` | `6/6 OK` | `38/40` ok (`2` CRT/div0 harness diffs) |
| `RWDL8B21.DLL` | `0x12000000..0x1208E000` | `1,815` (`1,498` / `317`) | `98.3%` | `708` / `1,107` | `0` | `0` real (`1` false-seed `sti`) | `5` / `432,518` | `6/6 OK` | `6/6 OK` | `38/40` ok (`2` CRT/div0 harness diffs) |

Notes from the probe:
- **Rebase address choice**: `RWL21.DLL`'s default `0x10000000` collides with `difftest.py`'s Unicorn scratch mapping; rebasing `RWL21.DLL` to `0x10400000` and `RWDL8D21.DLL` to `0x11000000` avoids all address collisions.
- **Hand-assembled `cseg` rasterizers**: Zero real unimplemented instructions exist anywhere in `RWL21.DLL`, `RWDL8D21.DLL`, or `RWDL8B21.DLL`. The lone `sti` reported in `RWDL8B21.DLL` (`0x12062450`) is a false-positive seed landing 1 byte inside `8B FB` (`mov edi, ebx`) at `0x1206244F`.
- **Difftest anomalies**: All `4` `RWL21.DLL` diffs (`memcpy` jump table, `_aullrem` div0, two `_fltin2` x87 helpers) and both `RWDL8*` diffs (`idiv` div0 status label, `_CIlog` empty-stack `fyl2x`) are static CRT / isolated-harness artifacts; every tested RenderWare function matched 100%.

### Combined 3-module Win32 HLE coverage (`MiB.exe` + `RWL21.DLL` + `RWDL8D21.DLL`)

Lifting `MiB.exe`, `RWL21.DLL`, and `RWDL8D21.DLL` together satisfies all 84 `RWL21.DLL` ordinal imports and `_rwdev` (`0x110044C0`) internally, leaving a combined Win32 import union of **159 functions across 8 DLLs**, of which **`150 / 159` (`94.3%`)** already exist in upstream `pcrecomp/runtime/win32hle` (`0498c7f`):

| Win32 DLL | In `win32hle` | Missing shims (`9` total) |
| --- | ---: | --- |
| `KERNEL32.DLL` | `88 / 88` (`100%`) | *(none — host also intercepts `LoadLibraryA` / `GetProcAddress("_rwdev")` for lifted `RWDL8D21.DLL`)* |
| `ADVAPI32.DLL` | `3 / 3` (`100%`) | *(none)* |
| `DDRAW.DLL` | `1 / 1` (`100%`) | *(none)* |
| `DSOUND.DLL` | `1 / 1` (`100%`) | *(none)* |
| `WINMM.DLL` | `5 / 5` (`100%`) | *(none)* |
| `USER32.DLL` | `32 / 35` (`91.4%`) | `GetKeyboardType`, `SetKeyboardState`, `UnregisterClassA` |
| `GDI32.DLL` | `20 / 25` (`80.0%`) | `UnrealizeObject`, `GdiFlush`, `GetBitmapBits`, `GetDIBits`, `SetDIBitsToDevice` *(last 3 are GDI fallback only, unused by `RwCreateUserRaster`)* |
| `MSVFW32.DLL` | `0 / 1` (`0%`) | `MCIWndCreateA` |
| **Total** | **`150 / 159` (`94.3%`)** | **`9` shims** |

This confirms a 100% native Linux (`win32hle`) multi-module port is directly feasible without clean-room reimplementing RenderWare 2.1.

## Lift and verification receipts

Measured on `MiB.exe` (Italian 1.00, SHA-256 `d13a6f64...6e9731`) with `pcrecomp` commit `0498c7fa5c2ddfbdca7243185c75f9be851d62bd` and recorded in [data/baseline.json](../data/baseline.json):

- **Catalog (`tools/catalog.py`)**: Because `.reloc` is intact, `disasm32.py`'s native relocation-aware scan recovers 100% of `868` vtable methods (`61` vtables) and `1,986` `.reloc` data-to-code pointers while keeping all `1,295` MSVC C++ EH unwind funclets classified as aliases (avoiding premature function-body clamping). Result: **`4,875` functions** (`2,176` starts, `2,699` aliases, `88` thunks, `1,438` leaves), `329,108` instructions, `321,388 / 336,384` code bytes (`95.5%` of `.text`).
- **Lift (`run_lift.py` via `drive32.py`)**: **`4,875` dispatch entries** (`3,441` lifted bodies, `1,434` alias stubs, `+0` outside catalog), **`0` lift errors**, **`0` unimplemented instructions**, **`0` no-terminator**, `5` catch frames, `13` `.c` chunks (`recomp_0000.c`..`recomp_0012.c`) + `recomp_funcs.h` + `recomp_dispatch.c`, **`250,450` generated lines** in `5.0s`.
- **Compile check (`tools/check_lift.py --arch both`)**:
  - `flat32` (`gcc -m32 -O0 -fwrapv -DRECOMP_FLAT_MEMORY`): **`14 / 14` files compile cleanly**.
  - `based64` (`gcc -O0 -fwrapv -DRECOMP_MEM_BASE=0x100000000000ull`): **`14 / 14` files compile cleanly**.
- **Unicorn differential test (`difftest.py`, 50 random vectors/function, seed `7`)**:
  - **Default check (`--count 60`)**: **`59 / 60` exact match**, `1` known CRT diff (`sub_0044888E`, `34/50`: CRT x87 `exp`/`f2xm1` `fnstsw` TOP bits `0x30`/`0x38` + empty-stack underflow), **`0` unexpected diffs**, `0` not reported.
  - **Exhaustive sweep (`--count 419`, all eligible leaf functions)**: **`393 / 419` exact match**, `23` documented diffs (**`0` unexpected, `0` real lifter bugs**), `3` not reported:
    - `21` in static MSVC 4.20 CRT (`0x00444520..0x00451EC0`): `14` x87 `fnstsw`/`fldcw`/empty-stack underflow helpers, `3` 64-bit integer divide-by-zero `#DE` vs return (`0x0044C6E0`, `0x0044C750`, `0x00451EC0`), `1` SEH-framed helper (`0x00444520`), `1` `_allshl` undefined `OF` (`0x00444650`), `1` `_allmul` undefined `ZF` (`0x0044A640`), and `1` `memmove`/`memcpy` internal jump table (`0x0044BB80`).
    - `2` in the game range: `0x0041E891` (shared epilogue tail `mov esp, ebp; pop ebp; ret`, not a standalone entry) and `0x00421770` (void float-epsilon check matching 100% on memory, flags, and branches, differing only in dead `ax` `fnstsw` TOP bits `0x3800`).
    - All `23` entries are itemized with root causes in [data/baseline.json](../data/baseline.json).
