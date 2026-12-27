"""Build the real test bridge on Linux without a toolkit, game or generated code."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tools"))
import campaign as qa


@unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("cc"),
                     "Linux with cc required for the POSIX host fixture")
class HostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        root = Path(tmp.name)
        # All the runtime functions are supplied by the fixture.
        (root / "win32hle.h").touch()
        cls.hosts = {}
        for region, build in (("EN", "retail-en-1.00"), ("IT", "retail-it-1.00")):
            (root / "mib_build.h").write_text(f'#define MIB_BUILD_ID "{build}"\n')
            exe = root / region
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror",
                            "-I", root, "-I", ROOT / "src/runtime", f"-DMIB_QA_{region}",
                            HERE / "campaign_host.c", "-o", exe],
                           cwd=root, check=True, timeout=30)
            cls.hosts[build] = exe

    def exchange(self, build, commands, status=0):
        with tempfile.TemporaryFile() as replies:
            fd = replies.fileno()
            result = subprocess.run(
                [self.hosts[build]], env=dict(os.environ, MIB_CAMPAIGN_FD=str(fd)),
                pass_fds=(fd,), input=commands, capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            self.assertEqual(result.stdout, b"")
            replies.seek(0)
            return replies.read(), result.stderr

    def test_real_input_edges_and_frame_stride(self):
        for build in self.hosts:
            with self.subTest(build=build):
                keys = ["up", "alt"]
                commands = (qa.command(600, keys, 639, 479, True) + qa.command(1, keys)
                            + b"FRAME\n" + qa.command(12) + b"QUIT\n")
                replies, events = self.exchange(build, commands)
                self.assertEqual(events, b"key 1 38 72\nkey 1 18 56\nmouse 512 639 479\n"
                                         b"mouse 513 639 479\nmouse 514 639 479\n"
                                         b"key 0 38 72\nkey 0 18 56\n")
                before, after = replies.split(b"RGB 640 480\n")
                row = bytes(639 * 3) + bytes((0x34, 0x12, 0xab))
                self.assertEqual(after[:qa.FRAME_BYTES], row * 480)
                lines = before.splitlines() + after[qa.FRAME_BYTES:].splitlines()
                self.assertEqual(len(lines), 4)
                for tick, obs in zip((0, 600, 601, 613), lines):
                    self.assertIsNone(qa.validate_state(json.loads(obs), tick, build)["player"])

    def test_host_rejects_bad_commands_before_emitting_input(self):
        for line in (b"STEP 0 0 -1 -1 0", b"STEP 601 1 -1 -1 0", b"STEP 1 1 640 0 1",
                     b"STEP 1 0 -1 1 0", b"STEP 1 0 -1 -1 1", b"STEP 1 0 1 1 1 extra",
                     b"STEP 1 17179869184 -1 -1 0", b"SAVE", b"A" * 80,
                     qa.command(2, ["d"]).strip()):  # No terminal at the title screen.
            with self.subTest(line=line):
                out, events = self.exchange(qa.EDITIONS[0], line + b"\n", 3)
                self.assertEqual(json.loads(out)["tick"], 0)
                self.assertEqual(events, b"")
