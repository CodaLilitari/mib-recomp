"""Synthetic campaign protocol tests. No game, display, MCP or compiler needed."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import campaign as qa


def state(**options):
    data = dict(protocol=1, build=qa.EDITIONS[0], tick=0, level="FRALES", scene=296,
                shot=2962, movies=0, finale=0, credits=0, mode=1,
                clock_us=2000, timers=1, blocks=2, seeds=1)
    data["player"] = dict(name="P", heading=42, health=11, x=0.25, y=1.0, z=3.0,
                          animation="", weapon="", item="", ammo=0)
    data["actors"] = [dict(name="SKIP", heading=146, health=100, x=0, y=1, z=2)]
    return dict(data, **options)


class RouteTests(unittest.TestCase):
    def test_baseline_is_bound_to_the_route_and_both_editions(self):
        parts, sha = qa.read_route()
        baseline = json.loads(qa.BASELINE.read_bytes())
        self.assertEqual(baseline["route_sha256"], sha)
        self.assertEqual(set(baseline["editions"]), set(qa.EDITIONS))
        for row in baseline["editions"].values():
            self.assertEqual(list(row["sections"]), [p["id"] for p in parts])
            for value in [row["report_sha256"], *row["sections"].values()]:
                self.assertRegex(value, r"^[a-f0-9]{64}$")

    def test_unchanged_outcome_with_different_picture_or_save_fails(self):
        record = {"part": "first", "saved": "a", "checks": [{"health": 11, "frame": "x"}]}
        edition = qa.EDITIONS[0]
        known = {"schema": 1, "route_sha256": "r", "editions": {
            edition: {"sections": {"first": qa.observation_digest(record)}}}}
        qa.verify_section(dict(record, counters={"copies": 2}), edition, "r", known)
        for bad in [dict(record, saved="b"), dict(record, checks=[{"health": 11, "frame": "y"}])]:
            with self.assertRaisesRegex(qa.CampaignError, "differs"):
                qa.verify_section(bad, edition, "r", known)
        with self.assertRaisesRegex(qa.CampaignError, "route changed"):
            qa.verify_section(record, edition, "other", known)

    def test_complete_route(self):
        parts, sha = qa.read_route()
        self.assertEqual(sha, qa.digest(qa.ROUTE.read_bytes()))
        self.assertEqual((parts[0]["id"], parts[-1]["id"]), ("apartment", "final-duel"))
        tests = [c for p in parts for c in p["checks"]]
        self.assertEqual((len(parts), len(tests)), (33, 222))
        self.assertEqual({c["expect"]["level"] for c in tests}, qa.LEVELS - {"GALLERY"})
        self.assertEqual([c["id"] for c in tests if "wait" in c], ["facing"])
        self.assertEqual(sum(a[0] for a in qa.actions("click@0,479")), 7)
        for sequence in (qa.LOAD, qa.SAVE, qa.NEW_GAME):
            self.assertTrue(qa.actions(sequence, menus=True))

    def test_preflight(self):
        route = json.loads(qa.ROUTE.read_bytes())
        for bad in [dict(id="apartment"), dict(inputs="up:2 f9:1"), dict(inputs="up:2 601"),
                    dict(wait="always"), dict(expect={}), dict(include="external")]:
            other = copy.deepcopy(route)
            other["parts"][0]["checks"][0].update(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                qa.read_route(Mock(read_bytes=lambda: json.dumps(other).encode()))
        route["parts"].pop()
        with self.assertRaisesRegex(ValueError, "duel"):
            qa.read_route(Mock(read_bytes=lambda: json.dumps(route).encode()))

    def test_commands_are_bounded(self):
        self.assertEqual(qa.command(1, ["up", "right"]), b"STEP 1 9 -1 -1 0\n")
        self.assertEqual(qa.command(600, [], 639, 479, True), b"STEP 600 0 639 479 1\n")
        for args in [(True,), (0,), (601,), ("1",), (1, "up"), (1, ["q"]),
                     (1, ["ctrl", "ctrl"]), (1, [], None, 0), (1, [], 0, 0, 1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                qa.command(*args)
        for line in ("", "0", "jump:1", "click@640,0", "click@1,1:2", "press@3,4",
                     "press@400,480:1", "up:0010", "esc:2", "1 " * 513):
            with self.subTest(line=line[:12]), self.assertRaises(ValueError):
                qa.actions(line)

    def test_strict_observations(self):
        qa.validate_state(state(), 0, qa.EDITIONS[0])
        for bad in [dict(protocol=True), dict(tick=1), dict(actors=[{}]), dict(player={}),
                    dict(level="bad/name"), dict(finale=1), dict(counters={"x": True}),
                    dict(build=qa.EDITIONS[1]), dict(counters={"path/x": 1})]:
            with self.subTest(bad=bad), self.assertRaises(qa.CampaignError):
                qa.validate_state(state(**bad), 0, qa.EDITIONS[0])
        with self.assertRaises(qa.CampaignError):
            qa.check_state(state(), {"health": 10}, "point")
        with self.assertRaises(qa.CampaignError):
            qa.check_state(state(timers=0), {}, "point")

    def test_only_wait_for_actual_duel(self):
        game = Mock()
        early = state()
        early["actors"][0]["heading"] = 59
        game.observe.return_value = early
        game.advance.return_value = state()
        self.assertEqual(qa.wait_for_duel(game), 1)
        game.advance.assert_called_once_with(1)
        game.advance.return_value = early
        with patch.object(qa, "DUEL_WAIT", 2), self.assertRaisesRegex(qa.CampaignError, "timed out"):
            qa.wait_for_duel(game)
        for bad in (state(actors=[]), state(shot=1), state(mode=2), state(actors=state()["actors"] * 2)):
            game.observe.return_value = bad
            with self.assertRaises(qa.CampaignError):
                qa.wait_for_duel(game)

    def test_credits_alone_cannot_win(self):
        points = [dict(level="FRALES", shot=2962, health=11, mode=m, boss_health=h, finale=f, credits=c)
                  for m, h, f, c in [(1, 1, 0, 0), (1, 0, 0, 0), (2, 0, 1, 0), (2, 0, 1, 1)]]
        qa.verify_finish(100, points)
        for index, bad in [(0, {"boss_health": 100}), (1, {"health": 0}), (2, {"finale": 0}),
                           (2, {"credits": 1}), (3, {"mode": 1}), (3, {"boss_health": 1})]:
            other = copy.deepcopy(points)
            other[index].update(bad)
            with self.assertRaises(qa.CampaignError):
                qa.verify_finish(100, other)
        for start, incomplete in [(0, points), (100, points[-1:])]:
            with self.assertRaises(qa.CampaignError):
                qa.verify_finish(start, incomplete)

    def test_saves_and_manual_control_cannot_mix(self):
        game = Mock(part=0, build=qa.EDITIONS[0], steps=0)
        session = qa.Session(game, qa.read_route())
        game.overlay = Mock()
        session.replay = qa.Replay(game, *session.route)
        session.replay.records.append({"saved": "original"})
        game.slot_hash.return_value = "replaced"
        with self.assertRaisesRegex(qa.CampaignError, "changed slot"):
            session.replay_next()
        self.assertFalse(session.report()["campaign_finished"])
        with self.assertRaisesRegex(qa.CampaignError, "stopped"):
            session.replay_next()
        for method in (session.start, lambda: session.advance(2, []), lambda: session.click(4, 5)):
            with self.assertRaises(qa.CampaignError):
                method()
        game.start.assert_not_called()
        game.part = 1
        with self.assertRaises(qa.CampaignError):
            qa.Replay(game, *session.route)

    def test_png_is_in_memory(self):
        self.assertTrue(qa.png(b"abc" * (640 * 480)).startswith(b"\x89PNG\r\n\x1a\n"))
        with self.assertRaises(qa.CampaignError):
            qa.png(b"short")


class PrivateRunTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.game = self.root / "originals"
        self.game.mkdir()
        for folder in ("Art", "Audio", "Data", "Program DLLs", "Shared DLLs", "SaVes"):
            (self.game / folder).mkdir()
        for path in ("MIB.exe", "MIB.bin", "MiB.ini", "Program DLLs/RWL21.DLL",
                     "Shared DLLs/RWDL8D21.dll", "Shared DLLs/extra.dat", "SaVes/Save0000.MiB"):
            (self.game / path).write_bytes(b"original")

    def test_inputs_and_cleanup(self):
        with qa.Run(sys.executable, self.game, self.root) as run:
            self.assertEqual(sorted(p.name.lower() for p in run.inputs.iterdir()),
                             sorted("art audio data mib.exe mib.bin mib.ini rwl21.dll rwdl8d21.dll".split()))
            (run.inputs / "MiB.ini").write_bytes(b"temporary")
            with self.assertRaises(qa.CampaignError):
                run.slot_hash()
            slot = run.overlay / qa.SLOT
            slot.parent.mkdir()
            slot.write_bytes(b"new")
            self.assertEqual(run.slot_hash(), qa.digest(b"new"))
        self.assertFalse(run.root.exists())
        self.assertEqual((self.game / "MiB.ini").read_bytes(), b"original")
        self.assertEqual((self.game / "SaVes/Save0000.MiB").read_bytes(), b"original")

    def test_disallow_temp_inside_retail(self):
        with patch.object(qa.tempfile, "gettempdir", return_value=str(self.game)):
            with self.assertRaisesRegex(qa.CampaignError, "temp"):
                with qa.Run(sys.executable, self.game, self.root):
                    self.fail("unexpected launch")

    def test_unexpected_input_rejected(self):
        (self.game / "MIB.bin").unlink()
        with self.assertRaisesRegex(qa.CampaignError, "missing"):
            with qa.Run(sys.executable, self.game, self.root):
                self.fail("unexpected launch")

    def test_edition_language_does_not_depend_on_installer_metadata(self):
        for build, language in (("retail-en-1.00", "en"), ("retail-it-1.00", "it")):
            with self.subTest(build=build), qa.Run(sys.executable, self.game, self.root,
                                                   edition=build) as run:
                with patch.object(qa.subprocess, "Popen", side_effect=OSError("stub")) as launch:
                    with self.assertRaisesRegex(OSError, "stub"):
                        run.start()
                    args = launch.call_args.args[0]
                    self.assertEqual(args[args.index("--lang") + 1], language)

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX reply pipe")
    def test_frame_and_stop(self):
        host = self.root / "test-child"
        host.write_text("#!" + sys.executable + "\n" + """
import sys, os
with os.fdopen(int(os.environ['MIB_CAMPAIGN_FD']), 'wb', buffering=0) as out:
    out.write(%r)
    assert sys.stdin.buffer.readline() == b'FRAME\\n'
    out.write(b'RGB 640 480\\n' + b'abc' * (640 * 480))
    assert sys.stdin.buffer.readline() == b'STEP 1 0 -1 -1 0\\n'
    out.write(%r)
    assert sys.stdin.buffer.readline() == b''
""" % ((json.dumps(state()) + "\n").encode(), (json.dumps(state(tick=1)) + "\n").encode()))
        host.chmod(0o700)
        with qa.Run(host, self.game, self.root) as run:
            self.assertEqual(run.start()["tick"], 0)
            self.assertEqual(run.frame(), b"abc" * (640 * 480))
            with self.assertRaises(ValueError):
                run.advance(1, ["d"])
            self.assertEqual(run.advance(1)["tick"], 1)
            run.stop(verify=True)
            with self.assertRaises(qa.CampaignError):
                run.observe()

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX reply pipe")
    def test_bad_or_stalled_child(self):
        host = self.root / "test-child"
        for body in ["pass", "import time\ntime.sleep(15)", "import os\n"
                     "os.write(int(os.environ['MIB_CAMPAIGN_FD']), b'X' * 17000)"]:
            host.write_text("#!" + sys.executable + "\n" + body + "\n")
            host.chmod(0o700)
            with qa.Run(host, self.game, self.root, timeout=1) as run:
                with self.assertRaises(qa.CampaignError):
                    run.start()
                self.assertIsNone(run.proc)
                self.assertIsNone(run.pipe)


if __name__ == "__main__":
    unittest.main()
