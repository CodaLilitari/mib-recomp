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

# On the pinned toolkit realpath() uses a drive prefix, but the overlay
# normalizer expects a leading slash. Adapt that one function in the build
# directory, retaining the original normalization of the rest of the path.
# This matches OpenMIB's Windows player. The user's toolkit stays untouched.
function(mib_windows_overlay sources)
  set(source "${PCRECOMP}/runtime/win32hle/hle_path.c")
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${source}")
  file(READ "${source}" code)
  string(SHA256 sha "${code}")
  if(NOT sha STREQUAL "74d6e04498fd94b5d68186517ec4e7621cb278c1d7b27ef5d1deb24338295de7")
    message(FATAL_ERROR "Unknown save overlay implementation. Use the pcrecomp pin in data/toolkit.json.")
  endif()
  set(start "static int normalize_absolute(const char *path, char *out, size_t n) {")
  string(REPLACE "${start}" "${start}
    if (path && path[0] && path[1] == ':' && path[2] == '/' && n > 2) {
        out[0] = path[0];
        out[1] = ':';
        out += 2;
        path += 2;
        n -= 2;
    }" adjusted "${code}")
  set(local "${CMAKE_CURRENT_BINARY_DIR}/mib_overlay.c")
  file(CONFIGURE OUTPUT "${local}" CONTENT "${adjusted}" @ONLY NEWLINE_STYLE LF)
  list(REMOVE_ITEM ${sources} "${source}")
  list(APPEND ${sources} "${local}")
  set(${sources} "${${sources}}" PARENT_SCOPE)
endfunction()
