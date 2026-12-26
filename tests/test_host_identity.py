"""Exercise the exact C input verifier shared by both hosts without game files."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

RUNTIME = Path(__file__).resolve().parents[1] / "src" / "runtime"


class HostIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = shutil.which("cl") if os.name == "nt" else None
        cc = shutil.which("cc") or shutil.which("clang")
        if not compiler and not cc:
            raise unittest.SkipTest("requires a C compiler (cc, clang or a Visual Studio prompt)")
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name)
        src = folder / "verify.c"
        src.write_text(
            '#include "mib_identity.h"\n'
            'int main(int argc, char **argv) {\n'
            '    return argc == 3 && mib_verify_input("test-build", argv[1], argv[2]) ? 0 : 1;\n'
            '}\n',
            encoding="ascii",
        )
        cls.exe = folder / ("verify.exe" if os.name == "nt" else "verify")
        if compiler:
            cmd = [compiler, "/nologo", "/std:c11", "/W4", "/WX", "/D_CRT_SECURE_NO_WARNINGS",
                   f"/I{RUNTIME}", str(src), f"/Fe{cls.exe}"]
        else:
            cmd = [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", f"-I{RUNTIME}",
                   str(src), "-o", str(cls.exe)]
        subprocess.run(cmd, cwd=folder, check=True, timeout=60)

    def verify(self, path, expected):
        return subprocess.run([self.exe, path, expected], text=True, capture_output=True, timeout=10)

    def test_known_answers_and_padding_boundaries(self):
        sample = self.exe.parent / "test input"
        for data in [b"", b"abc", b"a" * 1_000_000, *(bytes(range(n)) for n in (55, 56, 63, 64, 65, 119, 120))]:
            with self.subTest(size=len(data)):
                sample.write_bytes(data)
                result = self.verify(sample, hashlib.sha256(data).hexdigest())
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_wrong_build_or_absent_digest(self):
        sample = self.exe.parent / "other"
        sample.write_bytes(b"wrong edition")
        for expected in [hashlib.sha256(b"right edition").hexdigest(), ""]:
            result = self.verify(sample, expected)
            self.assertEqual(result.returncode, 1)
            self.assertIn("SHA-256 mismatch", result.stderr)
            self.assertIn("test-build", result.stderr)
            self.assertIn(hashlib.sha256(sample.read_bytes()).hexdigest(), result.stderr)

    def test_missing_file(self):
        result = self.verify(self.exe.parent / "absent", hashlib.sha256(b"").hexdigest())
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read", result.stderr)
