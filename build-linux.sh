#!/usr/bin/env bash
# Portable native Linux 64-bit HLE_BASED build script for mib-recomp.
# Links lifted MiB.exe + RWL21.DLL + RWDL8D21.DLL against pcrecomp's win32hle.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
PCRECOMP="${PCRECOMP:-$REPO_DIR/../pcrecomp}"
GEN_DIR="${GEN_DIR:-$REPO_DIR/src/recomp/gen}"
BUILD_DIR="${BUILD_DIR:-$REPO_DIR/build-linux}"
CC="${CC:-gcc}"
LIFT_OPT="${LIFT_OPT:--O1}"
HOST_OPT="${HOST_OPT:--O2}"
WITH_FFMPEG="${WITH_FFMPEG:-auto}"
JOBS="${JOBS:-$(nproc 2>/dev/null || echo 4)}"

if [ ! -d "$PCRECOMP/runtime/win32hle" ]; then
    echo "ERROR: pcrecomp checkout not found at: $PCRECOMP" >&2
    echo "Set PCRECOMP=/path/to/pcrecomp (or clone sibling ../pcrecomp)." >&2
    exit 1
fi

if [ ! -f "$GEN_DIR/recomp_dispatch.c" ] || [ ! -f "$GEN_DIR/mib_build.h" ]; then
    echo "ERROR: Generated C not found in: $GEN_DIR" >&2
    echo "Run 'python3 run_lift.py --game-dir <path-to-mib>' first." >&2
    exit 1
fi

HLE="$PCRECOMP/runtime/win32hle"
OBJ="$BUILD_DIR/obj"
mkdir -p "$OBJ"

COMMON_DEFS="-DRECOMP_MEM_BASE=0x100000000000ull -DRECOMP_LOCAL_REGS -DRECOMP_RETADDR=0u"
SDL_CFLAGS="$(pkg-config --cflags sdl2 SDL2_ttf)"
SDL_LIBS="$(pkg-config --libs sdl2 SDL2_ttf)"

FFMPEG_DEFS=""
FFMPEG_CFLAGS=""
FFMPEG_LIBS=""
if [ "$WITH_FFMPEG" != "0" ] && [ "$WITH_FFMPEG" != "off" ]; then
    if pkg-config --exists libavcodec libavformat libavutil libswscale libswresample 2>/dev/null; then
        FFMPEG_DEFS="-DMIB_WITH_FFMPEG"
        FFMPEG_CFLAGS="$(pkg-config --cflags libavcodec libavformat libavutil libswscale libswresample)"
        FFMPEG_LIBS="$(pkg-config --libs libavcodec libavformat libavutil libswscale libswresample)"
        echo "=== FFmpeg detected: AVI cutscene playback enabled ==="
    elif [ "$WITH_FFMPEG" = "1" ] || [ "$WITH_FFMPEG" = "on" ]; then
        echo "ERROR: WITH_FFMPEG requested, but FFmpeg dev packages were not found via pkg-config." >&2
        exit 1
    else
        echo "=== FFmpeg not found: building with AVI skip fallback ==="
    fi
fi

# Parallel compile job limiter
running=0
run_job() {
    "$@" &
    running=$((running + 1))
    if [ "$running" -ge "$JOBS" ]; then
        wait -n
        running=$((running - 1))
    fi
}

echo "=== Compiling win32hle runtime (64-bit HLE_BASED, $HOST_OPT) ==="
HLE_OBJS=()
for c in "$HLE"/*.c; do
    bn="$(basename "$c" .c)"
    case "$bn" in
        *_selftest|host|d3d_vulkan) continue ;;
    esac
    o="$OBJ/hle_${bn}.o"
    HLE_OBJS+=("$o")
    if [ ! -f "$o" ] || [ "$c" -nt "$o" ]; then
        run_job "$CC" $HOST_OPT -std=gnu11 -Wall -Wno-unused-function -Wno-unused-but-set-variable \
            $COMMON_DEFS $SDL_CFLAGS \
            -I"$PCRECOMP/runtime/recomp32" -I"$HLE" -I"$PCRECOMP/runtime" \
            -c "$c" -o "$o"
    fi
done

echo "=== Compiling lifted chunks ($LIFT_OPT -fwrapv) ==="
GEN_OBJS=()
for c in "$GEN_DIR"/*/recomp_*.c "$GEN_DIR"/recomp_*.c; do
    [ -f "$c" ] || continue
    case "$(basename "$c")" in
        recomp_part.c) continue ;;
    esac
    rel="${c#"$GEN_DIR"/}"
    key="${rel//\//_}"
    key="${key%.c}"
    o="$OBJ/gen_${key}.o"
    GEN_OBJS+=("$o")
    if [ ! -f "$o" ] || [ "$c" -nt "$o" ] || [ "$GEN_DIR/recomp_funcs.h" -nt "$o" ] || [ "$GEN_DIR/mib_build.h" -nt "$o" ]; then
        run_job "$CC" $LIFT_OPT -w -fwrapv -std=gnu11 $COMMON_DEFS \
            -I"$GEN_DIR" -I"$PCRECOMP/runtime/recomp32" -I"$PCRECOMP/runtime" \
            -c "$c" -o "$o"
    fi
done

echo "=== Compiling mib-recomp host runtime ($HOST_OPT) ==="
HOST_OBJS=()
for c in "$REPO_DIR/src/runtime/mib_host.c" "$REPO_DIR/src/runtime/mib_avi.c"; do
    bn="$(basename "$c" .c)"
    o="$OBJ/runtime_${bn}.o"
    HOST_OBJS+=("$o")
    run_job "$CC" $HOST_OPT -std=gnu11 -Wall -Wextra -Wno-unused-function \
        $COMMON_DEFS $FFMPEG_DEFS $SDL_CFLAGS $FFMPEG_CFLAGS \
        -I"$REPO_DIR/src/runtime" -I"$GEN_DIR" \
        -I"$PCRECOMP/runtime/recomp32" -I"$HLE" -I"$PCRECOMP/runtime" \
        -c "$c" -o "$o"
done

wait

echo "=== Linking $BUILD_DIR/mib-recomp ==="
"$CC" $HOST_OPT "${HLE_OBJS[@]}" "${GEN_OBJS[@]}" "${HOST_OBJS[@]}" \
    -Wl,--wrap=hle_gdi_surface_dc \
    -Wl,--wrap=hle_gdi_release_dc \
    -Wl,--wrap=hle_gdi_make_dib \
    -Wl,--wrap=hle_dd_frame \
    $SDL_LIBS $FFMPEG_LIBS -lpthread -lm -ldl \
    -o "$BUILD_DIR/mib-recomp"

ls -lh "$BUILD_DIR/mib-recomp"

# The normal player has neither a control pipe nor test timing overrides.
if [[ ${MIB_CAMPAIGN:-0} == 1 ]]; then
    # shellcheck source=tools/build_campaign.sh
    source "$REPO_DIR/tools/build_campaign.sh"
fi
