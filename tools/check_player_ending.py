#!/usr/bin/env python3
"""Earn a save at victory and verify the ending with the ordinary x64 player."""

import argparse
from collections import deque
import json
import os
from pathlib import Path
import subprocess
import sys

import campaign as qa
import smoke_levels as smoke
from campaign import checked

# Times start at the first title screen. Loading and playing movies take
# real time here. Never time a combat input against a machine's load speed.
SCRIPT = """\
0.5 click 200 145
1.8 snap load_dialog
2.2 click 496 80
3.2 snap load_preview
3.6 click 496 80
66 move 575 351
68 snap after_ending
70 click 164 333
163 snap after_credits
164 quit
"""
MENUS = (("after_ending", (575, 351)), ("after_credits", (164, 333)))


class ObservedRun(qa.Run):
    """Retain just the last two reference pictures in memory."""

    def __enter__(self):
        self.frames = deque(maxlen=2)
        return super().__enter__()

    def frame(self):
        pixels = super().frame()
        self.frames.append(pixels)
        return pixels


def earn_victory(game):
    """Verify the full route, then replay the final fight to make one extra save."""
    parts, route_hash = qa.read_route()
    replay = qa.Replay(game, parts, route_hash)
    for _ in parts:
        record = replay.next_part()
        print(f"PASS {record['part']}", file=sys.stderr, flush=True)
    report = replay.report()
    expected = replay.baseline["editions"][game.build]["report_sha256"]
    checked(report["campaign_finished"] and qa.observation_digest(report) == expected,
            "use the reference campaign host for this test")
    last = report["parts"][-1]
    menus = tuple(game.frames)
    checked([qa.digest(p) for p in menus] == [p["frame"] for p in last["checks"][-2:]],
            "missing verified reference menus")
    checked(game.slot_hash() == last["loaded"], "last ordinary save changed")
    game.start()
    state = qa.drive(game, qa.actions(qa.LOAD, menus=True))
    checked(qa.position(state) == last["start"], "failed to resume the final encounter")
    for test, known in zip(parts[-1]["checks"], last["checks"], strict=True):
        waited = qa.wait_for_duel(game) if "wait" in test else 0
        state = qa.drive(game, qa.actions(test["inputs"]))
        point = qa.check_state(state, test["expect"], test["id"])
        checked({"id": test["id"], **point, "waited": waited,
                 "frame": qa.digest(game.frame())} == known, "second fight changed")
        if test["id"] == "victory":
            break
    checked(qa.boss(state)["health"] == 0 and state["finale"] == 0,
            "expected victory before the ending")
    saved = qa.drive(game, qa.actions(qa.SAVE, menus=True))
    checked(saved["mode"] == 6 and saved["finale"] == 0 and
            saved["player"]["health"] > 0 and qa.boss(saved)["health"] == 0,
            "victory save menu did not open")
    game.stop(verify=True)
    checked(game.slot_hash() != last["loaded"], "victory was not saved")
    return menus, expected


def match_menu(actual, expected, pointer):
    """The 32 x 32 animated cursor can be in a different phase on a live clock."""
    checked(len(actual) == len(expected) == qa.FRAME_BYTES, "bad menu size")
    x, y = pointer
    for row in range(480):
        start = row * 640 * 3
        end = start + 640 * 3
        if y - 16 <= row < y + 16:
            left, right = start + (x - 16) * 3, start + (x + 16) * 3
            equal = (actual[start:left] == expected[start:left] and
                     actual[right:end] == expected[right:end])
        else:
            equal = actual[start:end] == expected[start:end]
        checked(equal, f"unexpected menu pixels on row {row}")


def verify_player(code, output, build, captures, menus):
    checked(build in qa.EDITIONS, "unsupported edition")
    tel = smoke.parse_telemetry(output)
    checked(smoke.script_ok(code, tel), "player did not complete the script cleanly")
    expected = [("PUB.AVI", 244), ("TDL.AVI", 301), ("GIGAWATT.AVI", 121),
                ("SF_EJ.AVI", 593 if qa.LANGUAGES[build] == "en" else 626),
                ("CREDITS.AVI", 1059)]
    movies = [(m["name"].upper(), m["frames"]) for m in tel["movies"]]
    checked(not tel["movie_errors"] and movies == expected, f"unexpected movie playback {movies}")
    checked("SAVE0000.MIB" in tel["reads_between_snaps"].get(("load_preview", "after_ending"), [])
            and not any(name.endswith(".MIB") for name in tel["io_writes"]),
            "expected to load the victory save without overwriting it")
    checked(tel["audio"] and tel["audio"]["nonzero_frames"] > 0, "no mixed audio")
    events = []
    for line in output.splitlines():
        if smoke.AVI_OPEN_RE.match(line):
            events.append("open")
        elif smoke.AVI_CLOSE_RE.match(line):
            events.append("closed")
        elif match := smoke.SNAP_RE.match(line):
            events.append(match.group(1))
        elif line.startswith("[script] ") and "click (164, 333)" in line:
            events.append("credits_click")
    checked(events == ["open", "closed"] * 3 + ["load_dialog", "load_preview", "open", "closed",
            "after_ending", "credits_click", "open", "closed", "after_credits"],
            "ending, title and Credits events out of order")
    pictures = {}
    for (name, pointer), reference in zip(MENUS, menus, strict=True):
        w, h, rgb = smoke.read_ppm_rgb(captures / (name + ".ppm"))
        checked((w, h) == (640, 480) and tel["snaps"][name]["bpp"] == 8, "expected the game menu")
        match_menu(rgb, reference, pointer)
        pictures[name] = qa.digest(rgb)
    return {"decoded_frames": dict(movies), "menu_sha256": pictures,
            "menu_pixels_checked_each": 640 * 480 - 32 * 32,
            "mixed_nonzero_frames": tel["audio"]["nonzero_frames"]}


def play(game, player, menus):
    script = game.root / "ending.script"
    script.write_text(SCRIPT, encoding="ascii")
    captures = game.root / "menus"
    captures.mkdir()
    victory = game.slot_hash()
    print("Playing the ending and Credits on the normal clock", file=sys.stderr, flush=True)
    proc = subprocess.run(
        [player, "--headless", "--game-dir", game.inputs, "--cd-dir", game.disc,
         "--save-dir", game.overlay, "--lang", game.language, "--script", script,
         "--capture-dir", captures, "--max-sec", "310"],
        env=dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy"),
        cwd=game.root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", timeout=360,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    checked(game.slot_hash() == victory, "victory save changed")
    return {"victory_save_sha256": victory,
            **verify_player(proc.returncode, proc.stdout, game.build, captures, menus)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, type=Path, help="mib-campaign test executable")
    parser.add_argument("--player", required=True, type=Path, help="normal x64 FFmpeg player")
    parser.add_argument("--game-dir", required=True, type=Path)
    parser.add_argument("--cd-dir", required=True, type=Path)
    parser.add_argument("--edition", required=True, choices=qa.EDITIONS)
    options = parser.parse_args()
    player = options.player.resolve(strict=True)
    if not player.is_file() or player.samefile(options.host):
        parser.error("choose the separate player executable")
    with ObservedRun(options.host, options.game_dir, options.cd_dir, edition=options.edition) as game:
        menus, digest = earn_victory(game)
        result = play(game, player, menus)
    print(json.dumps({"build": options.edition, "campaign_sha256": digest, **result}, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (qa.CampaignError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"ending check failed ({exc})")
