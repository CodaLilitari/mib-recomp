@echo off
rem Configure and build the Windows 32-bit native32 host with MSVC + Ninja.
rem Uses the 64-bit-hosted x86 compiler (amd64_x86) so 400-function lifted C
rem chunks never exhaust 32-bit cl.exe heap (C1002).
rem
rem Prerequisites:
rem   - Visual Studio 2022/2026 (or Build Tools) with C++ x86/x64 tools + CMake/Ninja
rem   - Lifted C generated via:
rem       py -3 tools\catalog.py --game-dir game
rem       py -3 run_lift.py --game-dir game
rem   - Sibling ..\pcrecomp checkout (or set PCRECOMP=<path>)
setlocal

set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" set "VSWHERE=%ProgramFiles%\Microsoft Visual Studio\Installer\vswhere.exe"
if not exist "%VSWHERE%" (
  echo vswhere.exe not found. Install Visual Studio Build Tools with C++ x86/x64 tools.
  exit /b 1
)

for /f "usebackq delims=" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VS=%%i"
if not defined VS (
  echo Visual Studio with C++ x86/x64 tools not found.
  exit /b 1
)

call "%VS%\VC\Auxiliary\Build\vcvarsall.bat" amd64_x86 >nul || exit /b 1

if not defined BUILD_DIR set "BUILD_DIR=build-win32"
if not defined BUILD_TYPE set "BUILD_TYPE=RelWithDebInfo"

if defined PCRECOMP (
  cmake -S . -B "%BUILD_DIR%" -G Ninja "-DCMAKE_BUILD_TYPE=%BUILD_TYPE%" "-DPCRECOMP=%PCRECOMP%" %CMAKE_ARGS% || exit /b 1
) else (
  cmake -S . -B "%BUILD_DIR%" -G Ninja "-DCMAKE_BUILD_TYPE=%BUILD_TYPE%" %CMAKE_ARGS% || exit /b 1
)

cmake --build "%BUILD_DIR%" %*
