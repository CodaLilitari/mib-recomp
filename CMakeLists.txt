# =============================================================================
# Men in Black: The Game (1997) - static recompilation host
#
# Linux (64-bit win32hle + SDL2 + optional FFmpeg):
#   python3 tools/catalog.py --game-dir /path/to/mib
#   python3 run_lift.py --game-dir /path/to/mib
#   cmake -S . -B build-cmake -G Ninja -DPCRECOMP=../pcrecomp
#   cmake --build build-cmake -j
#   ./build-cmake/mib-recomp --game-dir /path/to/mib
#
# Windows (32-bit native32, MSVC x86 via build.cmd):
#   py -3 tools\catalog.py --game-dir game
#   py -3 run_lift.py --game-dir game
#   build.cmd
#   build-win32\mib-recomp.exe --game-dir game
#
# Windows (64-bit win32hle via MinGW-w64 + SDL2/SDL2_ttf):
#   cmake -S . -B build-win64 -G Ninja -DPCRECOMP=../pcrecomp
#   cmake --build build-win64 -j
# =============================================================================
cmake_minimum_required(VERSION 3.20)
project(mib-recomp C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(NOT CMAKE_BUILD_TYPE AND NOT CMAKE_CONFIGURATION_TYPES)
  set(CMAKE_BUILD_TYPE RelWithDebInfo)
endif()

set(PCRECOMP "${CMAKE_CURRENT_SOURCE_DIR}/../pcrecomp" CACHE PATH "Path to the PCRecomp revision in data/toolkit.json")
if(NOT EXISTS "${PCRECOMP}/cmake/pcrecomp_gen.cmake")
  message(FATAL_ERROR
    "pcrecomp checkout not found at ${PCRECOMP}. "
    "Pass -DPCRECOMP=/path/to/pcrecomp (or clone sibling ../pcrecomp).")
endif()

include("${PCRECOMP}/cmake/pcrecomp_gen.cmake")
set(MIB_GEN_DIR "${CMAKE_CURRENT_SOURCE_DIR}/src/recomp/gen" CACHE PATH "External generated translations")
option(MIB_CAMPAIGN "Build the isolated win32hle campaign tester in this build directory" OFF)
if(MIB_CAMPAIGN AND MSVC)
  message(FATAL_ERROR "Use the Linux or MinGW-w64 win32hle host for campaign tests")
endif()

if(UNIX AND NOT APPLE)
  # ---- Native Linux 64-bit HLE_BASED host (win32hle + SDL2 + optional FFmpeg) ----
  find_package(PkgConfig REQUIRED)
  pkg_check_modules(SDL2 REQUIRED IMPORTED_TARGET sdl2 SDL2_ttf)

  option(MIB_WITH_FFMPEG "Enable FFmpeg AVI cutscene playback when dev libraries are present" ON)
  set(MIB_FFMPEG_ENABLED OFF)
  if(MIB_WITH_FFMPEG)
    pkg_check_modules(FFMPEG IMPORTED_TARGET libavcodec libavformat libavutil libswscale libswresample)
    if(FFMPEG_FOUND)
      set(MIB_FFMPEG_ENABLED ON)
      message(STATUS "mib-recomp: FFmpeg detected â€” AVI cutscene playback enabled")
    else()
      message(STATUS "mib-recomp: FFmpeg not found â€” falling back to AVI skip stub")
    endif()
  endif()

  file(GLOB WIN32HLE_SOURCES CONFIGURE_DEPENDS "${PCRECOMP}/runtime/win32hle/*.c")
  list(FILTER WIN32HLE_SOURCES EXCLUDE REGEX "(_selftest|/host|/d3d_vulkan)\\.c$")

  add_executable(mib-recomp
    src/runtime/mib_host.c
    src/runtime/mib_avi.c
    ${WIN32HLE_SOURCES}
  )

  # Compile generated lifted C cleanly (override with -DPCRECOMP_GEN_OPT=ON for optimized lift)
  pcrecomp_gen_sources(mib-recomp DIR "${MIB_GEN_DIR}")

  target_include_directories(mib-recomp PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src/runtime"
    "${MIB_GEN_DIR}"
    "${PCRECOMP}/runtime/recomp32"
    "${PCRECOMP}/runtime/win32hle"
    "${PCRECOMP}/runtime"
  )

  target_compile_definitions(mib-recomp PRIVATE
    RECOMP_MEM_BASE=0x100000000000ull
    RECOMP_LOCAL_REGS
    RECOMP_RETADDR=0u
  )

  target_link_libraries(mib-recomp PRIVATE PkgConfig::SDL2 pthread m dl)
  if(MIB_FFMPEG_ENABLED)
    target_compile_definitions(mib-recomp PRIVATE MIB_WITH_FFMPEG)
    target_link_libraries(mib-recomp PRIVATE PkgConfig::FFMPEG)
  endif()

  # Linker wrappers keep pcrecomp/runtime/win32hle completely unmodified
  target_link_options(mib-recomp PRIVATE
    -Wl,--wrap=hle_gdi_surface_dc
    -Wl,--wrap=hle_gdi_release_dc
    -Wl,--wrap=hle_gdi_make_dib
    -Wl,--wrap=hle_dd_frame
  )

  set_source_files_properties(src/runtime/mib_host.c src/runtime/mib_avi.c
    PROPERTIES COMPILE_OPTIONS "-Wall;-Wextra;-Wno-unused-function")
  set_source_files_properties(${WIN32HLE_SOURCES}
    PROPERTIES COMPILE_OPTIONS "-Wall;-Wno-unused-function;-Wno-unused-but-set-variable")

elseif(WIN32 AND MSVC)
  # ---- Windows 32-bit native32 MSVC / clang-cl x86 host ----
  if(NOT CMAKE_SIZEOF_VOID_P EQUAL 4)
    message(FATAL_ERROR
      "Windows native32 host must be 32-bit x86 (use build.cmd or vcvarsall.bat amd64_x86).")
  endif()

  option(MIB_TRACE "Enable recomp_trace ring buffer in generated lifted code" OFF)

  add_executable(mib-recomp
    src/runtime/mib_win32_native.c
    "${PCRECOMP}/runtime/native32/native32.c"
    "${PCRECOMP}/runtime/recomp32/image_loader.c"
    "${PCRECOMP}/runtime/recomp32/recomp_trace.c"
  )

  pcrecomp_gen_sources(mib-recomp DIR "${MIB_GEN_DIR}")

  # Static CRT so the executable has zero external 32-bit VC++ redistributable dependencies.
  set_property(TARGET mib-recomp PROPERTY
    MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")

  target_include_directories(mib-recomp PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src/runtime"
    "${MIB_GEN_DIR}"
    "${PCRECOMP}/runtime/native32"
    "${PCRECOMP}/runtime/recomp32"
    "${PCRECOMP}/runtime"
  )

  target_compile_definitions(mib-recomp PRIVATE
    RECOMP_FLAT_MEMORY
    RECOMP_LOCAL_REGS
    RECOMP_RETADDR=0u
    _CRT_SECURE_NO_WARNINGS
  )
  if(MIB_TRACE)
    target_compile_definitions(mib-recomp PRIVATE RECOMP_TRACE=1)
  endif()

  # Linked high and non-relocatable so guest 0x00400000 / 0x10400000 / 0x11000000 stay free.
  # /NXCOMPAT enables DEP so native -> guest callbacks fault into native32's trampoline.
  # /STACK:0x40000 keeps the initial loader stack below 0x00400000 for native32_hold_image;
  # main() runs lifted execution on a dedicated 16 MB worker thread.
  target_link_options(mib-recomp PRIVATE
    /BASE:0x60000000
    /FIXED:NO
    /DYNAMICBASE:NO
    /NXCOMPAT
    /LARGEADDRESSAWARE
    /STACK:0x40000
    /MANIFESTUAC:NO
  )

  target_link_libraries(mib-recomp PRIVATE
    user32 gdi32 kernel32 advapi32 winmm ole32 shell32
  )

  set_source_files_properties(src/runtime/mib_win32_native.c
    PROPERTIES COMPILE_OPTIONS "/W3")

elseif(WIN32 AND MINGW)
  # ---- Windows 64-bit win32hle host via MinGW-w64 (requires MinGW SDL2 + SDL2_ttf) ----
  if(NOT CMAKE_SIZEOF_VOID_P EQUAL 8)
    message(FATAL_ERROR "Use a 64-bit MinGW-w64 toolchain")
  endif()
  include(cmake/mingw.cmake)

  file(GLOB WIN32HLE_SOURCES CONFIGURE_DEPENDS "${PCRECOMP}/runtime/win32hle/*.c")
  list(FILTER WIN32HLE_SOURCES EXCLUDE REGEX "(_selftest|/host|/d3d_vulkan)\\.c$")
  enable_language(RC)
  file(GLOB WIN32HLE_WIN_SOURCES CONFIGURE_DEPENDS "${PCRECOMP}/runtime/win32hle/win/*.c")

  add_executable(mib-recomp
    src/runtime/mib_host.c
    src/runtime/mib_avi.c
    ${WIN32HLE_SOURCES}
    ${WIN32HLE_WIN_SOURCES}
  )
  mib_windows_manifest(mib-recomp)

  pcrecomp_gen_sources(mib-recomp DIR "${MIB_GEN_DIR}")

  target_include_directories(mib-recomp PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/src/runtime"
    "${MIB_GEN_DIR}"
    "${PCRECOMP}/runtime/win32hle/win"
    "${PCRECOMP}/runtime/recomp32"
    "${PCRECOMP}/runtime/win32hle"
    "${PCRECOMP}/runtime"
  )

  target_compile_definitions(mib-recomp PRIVATE
    RECOMP_MEM_BASE=0x100000000000ull
    SDL_MAIN_HANDLED _FILE_OFFSET_BITS=64
    RECOMP_LOCAL_REGS
    RECOMP_RETADDR=0u
  )

  set_source_files_properties(src/runtime/mib_host.c src/runtime/mib_avi.c ${WIN32HLE_SOURCES} ${WIN32HLE_WIN_SOURCES}
    PROPERTIES COMPILE_OPTIONS "-include;posix.h;-Wall;-Wno-unused-function;-Wno-unused-but-set-variable")

  target_link_libraries(mib-recomp PRIVATE mib_sdl ws2_32 winpthread m)
  if(MIB_FFMPEG_ENABLED)
    target_compile_definitions(mib-recomp PRIVATE MIB_WITH_FFMPEG)
    target_link_libraries(mib-recomp PRIVATE mib_ffmpeg)
  endif()

  target_link_options(mib-recomp PRIVATE
    -static-libgcc -Wl,--stack,16777216
    -Wl,--wrap=hle_gdi_surface_dc
    -Wl,--wrap=hle_gdi_release_dc
    -Wl,--wrap=hle_gdi_make_dib
    -Wl,--wrap=hle_dd_frame
  )

else()
  message(FATAL_ERROR "Unsupported platform: configure on Linux (win32hle), Windows MSVC x86 (native32 via build.cmd), or Windows MinGW (win32hle).")
endif()

if(MIB_CAMPAIGN)
  include(cmake/campaign.cmake)
endif()
