# Playing the campaign under test

The [route](../data/campaign.json) starts at **New Game**, completes the final duel on the island and observes the ending request and return to the title. It then opens Credits separately. A test client can also pause the game at an update boundary, inspect the scene, and try its own keyboard and mouse inputs.

## What passed

On 27 December 2026, the Windows x64 and Linux x64 `win32hle` test builds completed both retail 1.00 campaigns through the stdio MCP client. Within each edition, the complete reports matched across platforms, including all frame and save hashes. Each run used the same route, with a fresh save directory, 33 sections, **222 checkpoints** and **32 saves reloaded in new processes**. No level selection, supplied saves, edits to player state, invulnerability or direct calls into mission logic are used. A restart between sections is intentional. It tests the game's save and load menus on the way to the ending. In a separate UK experiment, omitting these restarts changed combat in New York at `crates`. The route is only verified with the documented save sequence.

| Edition | Game updates | Updates waiting for the final turn | Player health at victory | Ending requests | Credits requests |
| --- | ---: | ---: | ---: | ---: | ---: |
| UK English | 52,575 | 119 | 11 | 1 | 1 |
| Italian | 52,614 | 158 | 11 | 1 | 1 |

The route visits New York, HQ, Arctic, Underground, HQ, Amazon, Temple, HQ and Frales. Gallery is the eighth level file and has [separate smoke coverage](bringup.md#stage-3-all-8-levels-agents-combat-saveload-and-smoke-suite). The older smoke routes exercise additional agents, weapons and screens using level selection.

- At each save the game writes slot one. The driver compares its SHA-256 before loading, then checks scene, shot, position, heading and health against the preceding section. A failed section stops the run.
- At each checkpoint the driver checks the declared state, verifies a nonuniform picture and records a SHA-256 of the 640 × 480 RGB frame. The driver compares a [pinned SHA-256 for each section](../data/campaign-baseline.json), including its frames, save hashes, timing and observations. The full MCP client checks the complete report too. JSON keys are sorted with compact separators. OpenMIB checks its additional counters separately. Keep reports local. They contain digests of individual frames and saves, with no picture or save data.
- The first HQ checkpoint waits for the shooting range to appear. An earlier sample at update 1,188 of `rooftop` captured the animated loading logo after the scene had already changed. The same picture also went into the save thumbnail. Moving to update 1,200 removed that variation. Every sampled frame still participates in the full digest.
- During the final exchange the driver waits at most 240 updates for the opponent to face heading 146 in shot 2962. The 39 extra updates on the Italian edition all occur here. The final checks see the opponent's health at 100, then 1 and 0 while the player survives. They require `SF_EJ`, title mode and **then** a separate Credits selection. Merely opening the menu cannot pass.
- The test runs with dummy video and audio, the original random generator seeded with 1, a 500 µs clock increment per simulated time query, the measured 250 ms timer and a synchronously drained mixer. A game update can contain many time queries. The observer stops just before the next update, at `0x00419A60` (UK) or `0x00419A70` (Italian). Actor lists may include inactive objects.

The controlled runner skips movies and counts requests at the movie interface. The [normal player check](#check-the-ordinary-player) exercises decoded playback on the regular clock. This evidence covers one path under controlled timing. Live controller input, speakers, a continuous single-process playthrough, other editions and the separate Windows x86 `native32` host require their own tests.

## Build the test host

Use the [build guide](building.md) to prepare a verified installation and the pinned PCRecomp checkout. Use one external working directory per edition. The example below copies the hand-written build inputs to a fresh, private location outside Git. Set `REPO`, `PCRECOMP`, `GAME`, `DISC` and `WORK` to absolute paths. `DISC` is the directory containing `Movies`. The Python used for the lift needs the normal toolkit dependencies.

```sh
export PCRECOMP
mkdir -p "$WORK"
cp -R "$REPO"/{src,tools,data,run_lift.py,build-linux.sh} "$WORK/"
cd "$WORK"
python3 -B tools/catalog.py --game-dir "$GAME"
python3 -B run_lift.py --game-dir "$GAME"
MIB_CAMPAIGN=1 WITH_FFMPEG=1 JOBS=1 bash build-linux.sh
```

A separate external working copy prevents one edition from replacing the other. The shell build produces `build-linux/mib-recomp` for normal play **and** `build-linux/mib-campaign` for testing. It also records the exact test objects for [OpenMIB's separate comparison](https://github.com/CodaLilitari/OpenMIB/blob/main/docs/campaign.md). Neither the regular executable nor the toolkit acquires the test controls.

Alternatively, select a dedicated CMake build directory. This option produces only the tester there. It requires x64 Linux or MinGW-w64 with the GNU linker. The MSVC x86 build uses a different runtime.

```sh
cmake -S "$REPO" -B "$WORK/qa" -G Ninja -DCMAKE_BUILD_TYPE=Release \
  -DPCRECOMP="$PCRECOMP" -DMIB_GEN_DIR="$WORK/src/recomp/gen" -DMIB_CAMPAIGN=ON
cmake --build "$WORK/qa" -j 1
```

On Windows use `gcc`, Ninja and the [MinGW media dependencies](building.md#option-2-windows-64-bit-win32hle-mingw-w64--sdl2). Use absolute paths with forward slashes for CMake. Put the SDL2, SDL2_ttf, FFmpeg (if enabled) and compiler runtime DLL directories on the test process's `PATH`. The test program is `qa/mib-campaign.exe`. For normal play configure a second directory with `-DMIB_CAMPAIGN=OFF`.

## Run once or use an agent

Use Python 3.11 or newer. The CLI needs only the standard library. This Bash example writes all reports outside the repository. Use `retail-it-1.00` with the Italian host, installation and disc.

```sh
cd "$REPO"
args=(--host "$WORK/build-linux/mib-campaign" --game-dir "$GAME"
      --cd-dir "$DISC" --edition retail-en-1.00)
python3 -B tools/campaign.py "${args[@]}" --through apartment > "$WORK/first.json"
python3 -B tools/campaign.py "${args[@]}" > "$WORK/full.json"
```

A partial run has `campaign_finished: false`. An input error, failure to reload or missed checkpoint produces a nonzero exit. The end-to-end MCP client also checks discovery, manual control, image opt-in, invalid inputs and the separation of manual and scripted runs.

```sh
python3 -m venv "$WORK/client"
"$WORK/client/bin/python" -m pip install -r requirements-campaign.txt
"$WORK/client/bin/python" -B tools/check_campaign_mcp.py "${args[@]}" --full > "$WORK/mcp.json"
```

Omit `--full` for two sections. The Windows venv interpreter is `client/Scripts/python.exe`. To use another MCP client, configure an on-demand **stdio** server. Replace the example paths with absolute paths to your own copies. The normal player cannot be used as the test host.

```json
{
  "mcpServers": {
    "mib-uk": {
      "command": "/work/client/bin/python",
      "args": [
        "-B", "/src/mib-recomp/tools/campaign.py", "--mcp",
        "--host", "/work/build-linux/mib-campaign",
        "--game-dir", "/games/uk", "--cd-dir", "/discs/uk",
        "--edition", "retail-en-1.00"
      ]
    }
  }
}
```

Call `mib_route_info` to list the sections, checkpoints and buttons. Choose one mode per server process.

| Goal | Tool calls |
| --- | --- |
| Automatic campaign | Call `mib_replay_next` once per section in order, starting with the first. Allow several minutes per call on slower hosts. Read `mib_report` between calls or use `{"full":true}` to export the observations. |
| Manual exploration | `mib_start` boots at the title. `mib_click` accepts `{"x":200,"y":82}`. `mib_advance` accepts `{"ticks":12,"keys":["up"]}` or `{"ticks":1,"keys":[]}` to release. `mib_observe` reads paused state. `mib_start` restarts while retaining only this session's saves. |
| Optional private picture | Add `--frames` to the server arguments to expose `mib_frame`. It returns an in-memory PNG of the paused game to your client. Enable it only if that client should receive images. |

Each command allows 1–600 updates, distinct named buttons and optional mouse coordinates inside a 640 × 480 frame. The five terminal letters are restricted to the in-game terminal. Specifying the edition also selects its HUD language, even for an installation without `Setup.lid`. The driver enforces a per-command deadline (45 seconds by default, `--timeout` in 1–300) and a one-million-update session limit. Clients have no tool to set paths, inject code, read arbitrary memory or write game state.

Use trusted local binaries and installations. The runner chooses an isolated temporary working directory, excludes existing saves and copies mutable configuration. On Linux it links selected read-only inputs into that temporary directory. On Windows it copies the required game files once per session, so leave space on the temporary volume. Normal shutdown removes the session and its saves. No background service, network listener or global client registration is needed.

## Check the ordinary player

Use the same installation, arguments, test build and an **FFmpeg-enabled** x64 player. The following command is independent of the MCP client. It replays the complete route and adds roughly four minutes of real-time playback. Use the regular `mib-recomp.exe` on Windows.

```sh
python3 -B tools/check_player_ending.py "${args[@]}" \
  --player "$WORK/build-linux/mib-recomp" > "$WORK/ending.json"
```

The test runs the final duel a second time from the last earned save. It checks every observation through the winning hit, then uses the save menu once more before the ending. The ordinary player starts in its own process, plays the three opening movies, loads that victory save, plays `SF_EJ` and returns to the title. A separate click must start Credits and return again. This keeps the normal player's movie test independent of the computer's loading speed.

The test requires 593 UK or 626 Italian ending pictures and 1,059 Credits pictures, in order, with a non-silent mixer and the victory save unchanged. It compares each title screen with the verified campaign picture. Only the 32 × 32 animated cursor can be in a different phase on the normal clock. The test compares the other 306,176 pixels of each menu and reports both full hashes. All 222 controlled checkpoints still compare the entire frame. The extra save, captures and scripts are temporary.

Separate headless runs on Windows and Linux x64 also loaded an earned save **before** the last hit, with the player at 11 health and the opponent at 1. Both players won on both discs, decoded the complete ending and accepted the Credits click. The real-time inputs needed different timing on the two platforms. A key press during loading can miss the attack.

## Movie checks

With the Linux SDL2 and FFmpeg development packages, `ffprobe` and the pinned `PCRECOMP` available, run `python3 -B tools/check_movies.py "$DISC/Movies" > "$WORK/movies.json"`. The harness uses the normal decoder, a virtual clock and a discard sink. It compares every presentation timestamp with `ffprobe` and tests early exits for skip and timeout.

| Edition | AVIs | Decoded pictures | Display intervals | Held intervals | Holds after last picture | Source audio sample frames |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| UK | 44 | 13,823 | 16,006 | 2,183 | 291 | 23,246,301 |
| Italy | 44 | 15,111 | 15,984 | 873 | 133 | 23,214,049 |

Both discs have 43 movies with audio and a silent `TDL`. Some MS Video 1 files end in intervals that repeat the last picture. The player now waits to the scheduled end, including 32 trailing intervals in `ARC_IK` on each disc. The UK ending `SF_EJ` had three such intervals. This test does not measure physical A/V sync.

## Provenance

Vespera's lift, symbols and hosts underpin these checks. Coda adapted OpenMIB's synchronized clock experiment and authored the controls, route and assertions from local runs. [Axel Torsson's walkthrough](https://gameboomers.com/wtcheats/pcMm/MIBTorsson.htm) provided puzzle hints. All positions, inputs, timings and outcomes were measured in the game.
