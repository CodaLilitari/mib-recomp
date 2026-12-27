#!/usr/bin/env bash
# Private test target. Source from build-linux.sh to use exactly its object
# list and feature flags. Never glob old objects from another build.
if [[ "$0" == "$BASH_SOURCE" ]]; then
    echo "Use MIB_CAMPAIGN=1 bash build-linux.sh" >&2
    exit 1
fi
(
    set -euo pipefail
    if grep -qx '#define MIB_BUILD_ID "retail-en-1.00"' "$GEN_DIR/mib_build.h"; then
        edition=EN update=00419A60 seed=00444770
    elif grep -qx '#define MIB_BUILD_ID "retail-it-1.00"' "$GEN_DIR/mib_build.h"; then
        edition=IT update=00419A70 seed=00444850
    else
        echo "The campaign test host requires UK or Italian retail 1.00." >&2
        exit 1
    fi
    echo "=== Linking optional campaign test host ($edition) ==="
    qa="$BUILD_DIR/campaign-obj"
    mkdir -p "$qa"
    mapfile -t hits < <(grep -l "^void sub_${update}(void)" "$GEN_DIR"/mib/recomp_0*.c)
    if (( ${#hits[@]} != 1 )); then
        echo "Could not identify the unique game update translation." >&2
        exit 1
    fi
    unit="${hits[0]}"
    all=()
    changed=0
    for o in "${HLE_OBJS[@]}" "${GEN_OBJS[@]}" "${HOST_OBJS[@]}"; do
        case "$o" in
            "$OBJ/gen_mib_$(basename "$unit" .c).o")
                "$CC" $LIFT_OPT -fwrapv -std=gnu11 -w $COMMON_DEFS -DRECOMP_TRACE \
                    -I"$GEN_DIR" -I"$PCRECOMP/runtime/recomp32" -I"$PCRECOMP/runtime" \
                    -c "$unit" -o "$qa/update.o"
                all+=("$qa/update.o")
                changed=$((changed | 1)) ;;
            "$OBJ/hle_dsound.o")
                objcopy --redefine-sym SDL_GetPerformanceCounter=mib_qa_counter \
                    --redefine-sym SDL_GetPerformanceFrequency=mib_qa_frequency \
                    "$o" "$qa/dsound.o"
                all+=("$qa/dsound.o")
                changed=$((changed | 2)) ;;
            *) all+=("$o") ;;
        esac
    done
    if (( changed != 3 )); then
        echo "Missing game update or DirectSound object." >&2
        exit 1
    fi
    for name in mib_campaign mib_campaign_time; do
        "$CC" $HOST_OPT -Wall -Wextra -std=gnu11 $COMMON_DEFS $SDL_CFLAGS "-DMIB_QA_$edition" \
            -I"$GEN_DIR" -I"$PCRECOMP/runtime/recomp32" -I"$HLE" -I"$PCRECOMP/runtime" \
            -c "$REPO_DIR/src/runtime/$name.c" -o "$qa/$name.o"
        all+=("$qa/$name.o")
    done
    wraps=(
        -Wl,--wrap=sub_"$seed" -Wl,--wrap=clock_gettime -Wl,--wrap=hle_mono_ns \
        -Wl,--wrap=win32hle_register -Wl,--wrap=SDL_OpenAudioDevice -Wl,--wrap=SDL_PauseAudioDevice \
        -Wl,--wrap=hle_gdi_surface_dc -Wl,--wrap=hle_gdi_release_dc \
        -Wl,--wrap=hle_gdi_make_dib -Wl,--wrap=hle_dd_frame
    )
    "$CC" $HOST_OPT "${all[@]}" "${wraps[@]}" \
        $SDL_LIBS $FFMPEG_LIBS -lpthread -lm -ldl -o "$BUILD_DIR/mib-campaign"
    # Other local test links can reuse this exact set without executing a
    # generated shell script, globbing a stale object or touching the player.
    {
        printf '%s\n' "mib-campaign-v1 $edition"
        printf '%s\n' "${all[@]#"$BUILD_DIR"/}"
        printf '%s\n' "${wraps[@]}"
    } > "$qa/link.txt"
)
