"""Synthetic smoke receipts. No game, host binary, or external codec needed."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import smoke_levels as smoke


def snap(label):
    return f"[snap] {label} -> frame.ppm (640x480 8bpp, nonblack=307200, colors=121, t=2.0s)\n"


def read(name):
    return f'[io] READ  "C:\\DATA\\{name}"\n'


def movie(name, frames):
    return f'[avi] opened "{name}"\n[avi] closed (decoded {frames} video frames)\n'


DONE = ("[mib-host] Script completed after 9.00s: flips=72 (8.0 avg FPS), "
        "audio=500/900 nonzero frames (peak=40 @ 44100Hz)\n")
TIMEOUT = DONE.replace("Script completed", "Watchdog timeout")
DEMO = "[mib-host] Booting C:\\MIBDEMO.EXE\n" + snap("menu") + read("NewYork.mib") + snap("ny")
INTRO = movie("/movies/Intro.avi", 30)
CREDITS = movie(r"D:\Movies\Credits.AVI", 18)


class SmokeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.args = (Path("unused"), self.work, None, self.work)

    def check_media(self, demo=DEMO, avi=INTRO + CREDITS, stop=DONE):
        logs = [(0, demo + stop, 1.0), (0, avi + stop, 1.0)]
        with patch.object(smoke, "run_host", side_effect=logs), \
             patch.object(smoke, "has_movies_dir", return_value=True):
            return smoke.check_demo_and_avi(*self.args, False)

    def test_expected_stop_required_even_on_successful_exit(self):
        for stop in ("", TIMEOUT, TIMEOUT + DONE, DONE.replace("Script completed", "Guest ExitProcess(0)")):
            with self.subTest(stop=stop):
                demo, avi = self.check_media(stop=stop)
                self.assertFalse(demo["ok"])
                self.assertFalse(avi["ok"])
        self.assertFalse(smoke.script_ok(124, smoke.parse_telemetry(DONE)))

    def test_demo_requires_newyork_read_between_menu_and_gameplay(self):
        self.assertTrue(self.check_media()[0]["ok"])
        for replacement in ("", read("oldNewYork.mib"), read("NewYork.mib.bak"),
                            read("NewYork.mib").replace("READ", "WRITE")):
            with self.subTest(replacement=replacement):
                demo = read("NewYork.mib") + DEMO.replace(read("NewYork.mib"), replacement)
                self.assertFalse(self.check_media(demo=demo)[0]["ok"])

    def test_each_movie_needs_its_own_positive_frame_count(self):
        report = self.check_media()[1]
        self.assertTrue(report["ok"])
        self.assertEqual(report["total_video_frames"], 48)
        self.assertEqual(report["movies"][-1], {"name": "Credits.AVI", "frames": 18})
        for invalid in (
            INTRO + movie("CREDITS.AVI", 0),
            INTRO + '[avi] opened "CREDITS.AVI"\n',
            '[avi] opened "CREDITS.AVI"\n' + INTRO + '[avi] closed (decoded 30 video frames)\n',
            INTRO + CREDITS + '[avi] closed (decoded 30 video frames)\n',
            movie("INTRO.AVI", 0) + movie("CREDITS.AVI", 30),
            movie("CREDITS.AVI", 30),
            movie("INTRO.AVI", 1) + CREDITS,
        ):
            with self.subTest(avi=invalid):
                self.assertFalse(self.check_media(avi=invalid)[1]["ok"])

    def test_agent_swaps_need_config_reads_inside_their_capture_windows(self):
        def fake_host(binary, args, timeout):
            script = Path(args[args.index("--script") + 1]).read_text().splitlines()
            out = "".join(read(name + ".mib") for name in ("NewYork", "HQ", "Arctic", "Amazon"))
            out += "".join(f'[lang] LoadStringA(id={i}, lcid=0x0409/en) -> "mock"\n' for i in (39, 43))
            for line in script:
                _, event, *args = line.split()
                if event == "snap":
                    out += snap(args[0])
                elif event == "type" and args[0].startswith("AGENT"):
                    out += read(args[0] + ".BIN")
            return 0, out + DONE, 1.0

        with patch.object(smoke, "capture_delta", return_value=1000), \
             patch.object(smoke, "run_host", side_effect=fake_host):
            good = smoke.check_levels_part1(*self.args, "en")
        self.assertTrue(good["ok"])
        self.assertEqual(good["agents_loaded"], ["AGENTK.BIN", "AGENTL.BIN", "AGENTX.BIN", "AGENTJ.BIN"])

        log = (self.work / "part1.log").read_text()
        for name in ("AGENTJ.BIN", "AGENTX.BIN"):
            misplaced = read(name) + log.replace(read(name), "")
            with self.subTest(name=name), patch.object(smoke, "capture_delta", return_value=1000), \
                 patch.object(smoke, "run_host", return_value=(0, misplaced, 1.0)):
                bad = smoke.check_levels_part1(*self.args, "en")
                self.assertFalse(bad["ok"])
                self.assertNotIn(name, bad["agents_loaded"])
