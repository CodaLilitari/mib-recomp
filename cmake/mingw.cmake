# MinGW can use pkg-config or a locally supplied set of development packages
# unpacked as {sdl,fonts,ffmpeg}/{include,lib,bin}. Never download dependencies.
option(MIB_WITH_FFMPEG "Play AVIs with FFmpeg when available" ON)
set(MIB_MEDIA_SDK "" CACHE PATH "Optional SDL2, SDL2_ttf and FFmpeg SDK root")
add_library(mib_sdl INTERFACE)
add_library(mib_ffmpeg INTERFACE)
set(MIB_FFMPEG_ENABLED OFF)
if(MIB_MEDIA_SDK)
  foreach(dir IN ITEMS sdl fonts)
    target_include_directories(mib_sdl INTERFACE
      "${MIB_MEDIA_SDK}/${dir}/include" "${MIB_MEDIA_SDK}/${dir}/include/SDL2")
    target_link_directories(mib_sdl INTERFACE "${MIB_MEDIA_SDK}/${dir}/lib")
  endforeach()
  target_link_libraries(mib_sdl INTERFACE SDL2_ttf SDL2)
  if(MIB_WITH_FFMPEG)
    target_include_directories(mib_ffmpeg INTERFACE "${MIB_MEDIA_SDK}/ffmpeg/include")
    target_link_directories(mib_ffmpeg INTERFACE "${MIB_MEDIA_SDK}/ffmpeg/lib")
    target_link_libraries(mib_ffmpeg INTERFACE avformat avcodec avutil swscale swresample)
    set(MIB_FFMPEG_ENABLED ON)
  endif()
else()
  find_package(PkgConfig REQUIRED)
  pkg_check_modules(SDL2 REQUIRED IMPORTED_TARGET sdl2 SDL2_ttf)
  target_link_libraries(mib_sdl INTERFACE PkgConfig::SDL2)
  if(MIB_WITH_FFMPEG)
    pkg_check_modules(FFMPEG IMPORTED_TARGET libavcodec libavformat libavutil libswscale libswresample)
    if(FFMPEG_FOUND)
      target_link_libraries(mib_ffmpeg INTERFACE PkgConfig::FFMPEG)
      set(MIB_FFMPEG_ENABLED ON)
    endif()
  endif()
endif()
message(STATUS "MinGW-w64 AVI support: ${MIB_FFMPEG_ENABLED}")

# The current pin handles drive letters itself. Refuse to build against the
# old implementation, which could leak writes into the user's installation.
set(overlay "${PCRECOMP}/runtime/win32hle/hle_path.c")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${overlay}")
file(READ "${overlay}" overlay_source)
string(REPLACE "\r\n" "\n" overlay_source "${overlay_source}")
string(SHA256 overlay_sha "${overlay_source}")
if(NOT overlay_sha STREQUAL "cbcd28b8355badeaa0fff0e9a297a3139448a8b44d3e84a2a7a5e53996454837")
  message(FATAL_ERROR "Unknown save overlay implementation. Use the pcrecomp pin in data/toolkit.json.")
endif()

# windres hands absolute include paths to a second shell without quoting
# them. Keep all preprocessor arguments relative, including in spaced paths.
function(mib_windows_manifest target)
  configure_file(cmake/utf8.rc utf8.rc COPYONLY)
  configure_file(cmake/utf8.manifest utf8.manifest COPYONLY)
  add_custom_command(
    OUTPUT utf8.o
    COMMAND "${CMAKE_RC_COMPILER}" --preprocessor=gcc --preprocessor-arg=-E
            --preprocessor-arg=-xc -i utf8.rc -o utf8.o -O coff
    DEPENDS "${CMAKE_CURRENT_BINARY_DIR}/utf8.rc" "${CMAKE_CURRENT_BINARY_DIR}/utf8.manifest"
    VERBATIM)
  target_sources("${target}" PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/utf8.o")
endfunction()
