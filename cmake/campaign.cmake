# Separate binary and build directory. No trace or clock changes in a normal
# player. The translation unit is checked against both pinned retail editions.
file(STRINGS "${MIB_GEN_DIR}/mib_build.h" id REGEX "^#define MIB_BUILD_ID ")
if(id MATCHES "\"retail-en-1\\.00\"$")
  set(edition EN)
  set(update 00419A60)
  set(seed 00444770)
elseif(id MATCHES "\"retail-it-1\\.00\"$")
  set(edition IT)
  set(update 00419A70)
  set(seed 00444850)
else()
  message(FATAL_ERROR "The campaign tester requires UK or Italian retail 1.00")
endif()
set(unit "${MIB_GEN_DIR}/mib/recomp_0004.c")
file(STRINGS "${unit}" boundary REGEX "^void sub_${update}\\(void\\)")
if(NOT boundary)
  message(FATAL_ERROR "Unexpected update translation. Check data/toolkit.json and regenerate.")
endif()
set_property(SOURCE "${unit}" APPEND PROPERTY COMPILE_DEFINITIONS RECOMP_TRACE)
set_property(SOURCE "${PCRECOMP_GEN_SOURCES}" APPEND PROPERTY COMPILE_OPTIONS -O1)
# Only the mixer gets a simulated performance counter. SDL screen pacing
# and the watchdog still use a real clock.
set_property(SOURCE "${PCRECOMP}/runtime/win32hle/dsound.c" APPEND PROPERTY COMPILE_DEFINITIONS
  SDL_GetPerformanceCounter=mib_qa_counter SDL_GetPerformanceFrequency=mib_qa_frequency)
set(qa src/runtime/mib_campaign.c src/runtime/mib_campaign_time.c)
target_sources(mib-recomp PRIVATE ${qa})
set_source_files_properties(${qa} PROPERTIES COMPILE_DEFINITIONS "MIB_QA_${edition}")
if(MINGW)
  set_source_files_properties(${qa} PROPERTIES COMPILE_OPTIONS "-include;posix.h")
  # Newer winpthreads inlines clock_gettime into clock_gettime64.
  include(CheckSymbolExists)
  set(CMAKE_REQUIRED_LIBRARIES winpthread)
  check_symbol_exists(clock_gettime64 "pthread.h;time.h" MIB_CLOCK64)
  unset(CMAKE_REQUIRED_LIBRARIES)
  if(MIB_CLOCK64)
    set_property(SOURCE src/runtime/mib_campaign_time.c APPEND PROPERTY COMPILE_DEFINITIONS MIB_CLOCK64)
    target_link_options(mib-recomp PRIVATE -Wl,--wrap=clock_gettime64)
  endif()
endif()
target_link_options(mib-recomp PRIVATE
  "-Wl,--wrap=sub_${seed}" -Wl,--wrap=clock_gettime -Wl,--wrap=hle_mono_ns
  -Wl,--wrap=win32hle_register -Wl,--wrap=SDL_OpenAudioDevice -Wl,--wrap=SDL_PauseAudioDevice)
set_target_properties(mib-recomp PROPERTIES OUTPUT_NAME mib-campaign)
