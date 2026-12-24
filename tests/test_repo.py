"""Repository hygiene tests: no game files, no lifted C, valid metadata, no dead links."""

import csv
import json
import re
import struct
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FORBIDDEN_EXTENSIONS = {
    # Executables, libraries, drivers, disc images, and installers
    ".exe", ".dll", ".ovl", ".com", ".sys", ".drv", ".vxd", ".ocx", ".cpl",
    ".iso", ".img", ".ima", ".mdf", ".ccd", ".sub", ".cue", ".nrg",
    ".cab", ".hdr", ".ex_", ".ins", ".tag", ".lid", ".zip", ".7z", ".rar",
    ".arj", ".lzh", ".z",
    # Men in Black: The Game assets, compiled binaries, scripts, and media
    ".cea", ".cem", ".mib", ".bin", ".dat", ".sht", ".scn", ".lvl",
    ".ply", ".wpn", ".itm", ".pal", ".rwh", ".rwv", ".rwx",
    ".bmp", ".wav", ".avi", ".mpg", ".smk", ".flc", ".fli", ".mp3", ".ogg",
}

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif"}

FORBIDDEN_PREFIXES = (
    "game/",
    "cd/",
    "disc/",
    "original/",
    "work/",
    "src/recomp/",
    "build/",
    "build-linux/",
    "build-cmake/",
    "build-win32/",
    "build-win64/",
    "builds/",
    "frames/",
    "RecompiledFuncs/",
)

REQUIRED_LEGAL_FILES = ("LICENSE", "LICENSE-ADDENDUM.md", "LICENSE-MIT", "NOTICE")
REQUIRED_HOST_AND_TOOL_FILES = (
    "build-linux.sh",
    "build.cmd",
    "CMakeLists.txt",
    "run_lift.py",
    "src/runtime/mib_host.c",
    "src/runtime/mib_win32_native.c",
    "src/runtime/mib_avi.c",
    "src/runtime/mib_avi.h",
    "tools/catalog.py",
    "tools/check_lift.py",
    "tools/fingerprint_build.py",
    "tools/smoke_levels.py",
)
REQUIRED_DOCS = (
    "README.md",
    "ROADMAP.md",
    "CHANGELOG.md",
    "AGENTS.md",
    "docs/building.md",
    "docs/bringup.md",
    "docs/editions.md",
    "docs/dev-leftovers.md",
)
EXPECTED_SCREENSHOTS = (
    "01-main-menu.png",
    "02-loading-screen.png",
    "03-level1-newyork-3d.png",
    "04-level1-newyork-walking.png",
    "05-mib-hq-agentk.png",
    "06-arctic-agentk.png",
    "07-amazon-agentl.png",
    "08-underground-alien-tunnel.png",
    "09-main-menu-en.png",
    "10-mib-hq-en.png",
)
EXPECTED_SYMBOL_FILES = {
    "mib-it-1.00.csv": 671,
    "mib-en-1.00.csv": 671,
}
EXPECTED_KNOWN_BUILDS = {
    "d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731": "retail-it-1.00",
    "165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7": "retail-en-1.00",
}
SYMBOL_COLUMNS = ["address", "name", "kind", "confidence", "comment"]
FORBIDDEN_LOCAL_PATHS = ("/" + "root/", "/" + "mnt/c/")
SHORT_VESPERA_RE = re.compile(r"\bVesp" + r"er\b")


def repo_files():
    """Return all tracked plus non-ignored working-tree files that git would stage."""
    listed = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted({line for line in listed.stdout.splitlines() if line})


def heading_slugs(markdown_text):
    """Compute GitHub-compatible heading anchor slugs for a Markdown document."""
    headings = re.findall(r"^#+ (.+)$", markdown_text, re.M)
    seen = {}
    slugs = set()
    for h in headings:
        base = re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
        count = seen.get(base, 0)
        slugs.add(base if count == 0 else f"{base}-{count}")
        seen[base] = count + 1
    return slugs


class RepositoryHygieneTest(unittest.TestCase):
    def test_legal_notice_and_text_hygiene(self):
        for rel in REQUIRED_LEGAL_FILES:
            path = ROOT / rel
            with self.subTest(file=rel):
                self.assertTrue(path.is_file(), f"missing required file: {rel}")
                self.assertGreater(path.stat().st_size, 0, f"empty required file: {rel}")
        notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
        self.assertIn("Copyright 2026 Andrei Kiralv", notice)
        self.assertIn("Vespera (Antigravity, Google DeepMind)", notice)
        self.assertIn("LICENSE-ADDENDUM.md", notice)
        self.assertIn("LICENSE-MIT", notice)
        for rel in REQUIRED_DOCS:
            path = ROOT / rel
            with self.subTest(doc=rel):
                self.assertTrue(path.is_file(), f"missing required doc: {rel}")
                self.assertGreater(path.stat().st_size, 0, f"empty doc: {rel}")
        for rel in repo_files():
            if rel.startswith("docs/screenshots/"):
                continue
            text = (ROOT / rel).read_text(encoding="utf-8", errors="strict")
            with self.subTest(hygiene=rel):
                self.assertIsNone(SHORT_VESPERA_RE.search(text), f"do not shorten Vespera in {rel}")
                for bad_path in FORBIDDEN_LOCAL_PATHS:
                    self.assertNotIn(bad_path, text, f"machine-local path {bad_path!r} in {rel}")

    def test_host_tools_and_screenshots_present(self):
        for rel in REQUIRED_HOST_AND_TOOL_FILES:
            with self.subTest(file=rel):
                path = ROOT / rel
                self.assertTrue(path.is_file(), f"missing expected file: {rel}")
                self.assertGreater(path.stat().st_size, 0, f"empty file: {rel}")
        screenshots = sorted((ROOT / "docs/screenshots").glob("*.png"))
        found_names = tuple(p.name for p in screenshots)
        self.assertEqual(found_names, EXPECTED_SCREENSHOTS)
        for png in screenshots:
            with self.subTest(screenshot=png.name):
                data = png.read_bytes()
                self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"), f"invalid PNG: {png.name}")
                self.assertGreaterEqual(len(data), 24, f"truncated PNG: {png.name}")
                self.assertEqual(data[12:16], b"IHDR", f"missing IHDR in {png.name}")
                width, height = struct.unpack(">II", data[16:24])
                self.assertEqual((width, height), (640, 480), f"expected 640x480 PNG: {png.name}")
                self.assertLess(len(data), 1_000_000, f"screenshot unexpectedly large: {png.name}")

    def test_no_game_files_and_no_lifted_code(self):
        files = repo_files()
        self.assertTrue(files, "repository file list is empty")
        for rel in files:
            with self.subTest(path=rel):
                suffix = Path(rel).suffix.lower()
                self.assertNotIn(suffix, FORBIDDEN_EXTENSIONS)
                self.assertFalse(rel.startswith(FORBIDDEN_PREFIXES))
                if rel.startswith("docs/screenshots/"):
                    self.assertEqual(suffix, ".png", "only PNG screenshots belong in docs/screenshots/")
                    continue
                self.assertNotIn(suffix, IMAGE_EXTENSIONS, "image file outside docs/screenshots/")
                data = (ROOT / rel).read_bytes()
                self.assertLess(len(data), 300_000, f"unexpectedly large file: {rel}")
                self.assertNotIn(b"\0", data, "binary file outside docs/screenshots/")
                self.assertIsNone(
                    re.search(rb"^void sub_[0-9A-F]{8}\(void\) \{", data, re.M),
                    "lifted function definition found in repository",
                )
                if rel.endswith((".c", ".h")):
                    self.assertNotIn(b"AUTO-GENERATED by run_lift.py", data)
                    self.assertNotIn(b"recomp_dispatch_table[]", data)

    def test_data_manifests_valid(self):
        toolkit = json.loads((ROOT / "data/toolkit.json").read_text(encoding="utf-8"))
        self.assertTrue(toolkit["repo"].startswith("https://"))
        self.assertTrue(toolkit["branch"])
        self.assertRegex(toolkit["commit"], r"^[0-9a-f]{40}$")

        builds = json.loads((ROOT / "data/known-builds.json").read_text(encoding="utf-8"))
        for digest, expected_name in EXPECTED_KNOWN_BUILDS.items():
            with self.subTest(expected_build=expected_name):
                self.assertIn(digest, builds, f"missing verified build {expected_name} in data/known-builds.json")
                self.assertEqual(builds[digest]["name"], expected_name)
        for digest, entry in builds.items():
            with self.subTest(build=digest):
                self.assertRegex(digest, r"^[0-9a-f]{64}$")
                for key in ("name", "file", "size", "image_base", "entry_point"):
                    self.assertIn(key, entry)
                self.assertIsInstance(entry["size"], int)
                self.assertGreater(entry["size"], 0)
                companion = entry.get("companion_dlls", {})
                self.assertGreaterEqual(len(companion), 8, f"expected 8 companion DLLs for {entry['name']}")
                for dll_name, dll in companion.items():
                    self.assertRegex(dll["sha256"], r"^[0-9a-f]{64}$", dll_name)

        # Both EU 1.00 builds share identical companion RenderWare DLL hashes
        it_dlls = builds["d13a6f64a8a670c5e38af49f33cdbf58a32e8a791a2e827b758b4df5f66e9731"]["companion_dlls"]
        en_dlls = builds["165b799badb9ee48a9d6454cd2471deb92860656d4b0e410f93bd5fcfe117aa7"]["companion_dlls"]
        self.assertEqual({k: v["sha256"] for k, v in it_dlls.items()}, {k: v["sha256"] for k, v in en_dlls.items()})

        baseline = json.loads((ROOT / "data/baseline.json").read_text(encoding="utf-8"))
        self.assertEqual(baseline["pcrecomp_commit"], toolkit["commit"])
        self.assertIn(baseline["exe_sha256"], builds)
        self.assertEqual(baseline["pipeline_modules"], ["mib", "rwl21", "rwdl8d21"])
        for key in (
            "catalog_functions",
            "dispatch_entries",
            "lifted_bodies",
            "alias_stubs",
            "added_outside_catalog",
            "lift_errors",
            "no_terminator",
            "eh_catch_functions",
            "unimplemented_total",
            "chunks",
            "compiled_units",
            "generated_lines",
            "wrapper_lines",
        ):
            self.assertIn(key, baseline)
            self.assertIsInstance(baseline[key], int)
        self.assertEqual(baseline["lift_errors"], 0)
        self.assertEqual(baseline["unimplemented_total"], 0)
        self.assertTrue(baseline["compile_flat32_ok"])
        self.assertTrue(baseline["compile_based64_ok"])
        self.assertEqual(baseline["compiled_units"], baseline["chunks"] + 1)

        build_entry = builds[baseline["exe_sha256"]]
        companion = build_entry.get("companion_dlls", {})
        mods = baseline["modules"]
        self.assertEqual(set(mods), set(baseline["pipeline_modules"]))
        self.assertEqual(sum(m["dispatch_entries"] for m in mods.values()), baseline["dispatch_entries"])
        self.assertEqual(sum(m["lifted_bodies"] for m in mods.values()), baseline["lifted_bodies"])
        self.assertEqual(sum(m["alias_stubs"] for m in mods.values()), baseline["alias_stubs"])
        self.assertEqual(sum(m["chunks"] for m in mods.values()), baseline["chunks"])
        for mid, mod in mods.items():
            with self.subTest(module=mid):
                self.assertRegex(mod["base"], r"^0x[0-9a-fA-F]{8}$")
                self.assertRegex(mod["source_sha256"], r"^[0-9a-f]{64}$")
                self.assertEqual(mod["lift_errors"], 0)
                self.assertEqual(mod["unimplemented_total"], 0)
                if mid == "mib":
                    self.assertEqual(mod["source_sha256"], baseline["exe_sha256"])
                else:
                    self.assertIn(mod["file"], companion)
                    self.assertEqual(mod["source_sha256"], companion[mod["file"]]["sha256"])

        difftests = baseline["difftest_default_seed7"]
        self.assertEqual(set(difftests), set(baseline["pipeline_modules"]))
        for mid, dt in difftests.items():
            with self.subTest(difftest=mid):
                self.assertGreater(dt["matched"], 0)
                self.assertEqual(dt["unexpected_diffs"], 0)

        for addr, reason in baseline.get("known_difftest_diffs", {}).items():
            self.assertRegex(addr, r"^0x[0-9a-fA-F]{8}$")
            self.assertTrue(reason.strip())

    def test_symbols_csv_well_formed(self):
        csv_files = {p.name: p for p in sorted((ROOT / "symbols").glob("*.csv"))}
        for expected_name, expected_count in EXPECTED_SYMBOL_FILES.items():
            self.assertIn(expected_name, csv_files, f"missing expected symbol map: symbols/{expected_name}")
            with self.subTest(expected_csv=expected_name):
                with csv_files[expected_name].open(encoding="utf-8", newline="") as handle:
                    rows = list(csv.DictReader(line for line in handle if not line.startswith("#")))
                self.assertEqual(len(rows), expected_count)

        for csv_name, csv_path in sorted(csv_files.items()):
            with self.subTest(csv=csv_name):
                with csv_path.open(encoding="utf-8", newline="") as handle:
                    reader = csv.DictReader(line for line in handle if not line.startswith("#"))
                    self.assertEqual(reader.fieldnames, SYMBOL_COLUMNS)
                    rows = list(reader)
                self.assertTrue(rows, f"{csv_name} has no symbol rows")
                addresses = [int(row["address"], 16) for row in rows]
                names = [row["name"].strip() for row in rows]
                self.assertEqual(len(addresses), len(set(addresses)), "duplicate symbol address")
                self.assertEqual(addresses, sorted(addresses), f"{csv_name} addresses not sorted ascending")
                self.assertEqual(len(names), len(set(names)), f"duplicate symbol name in {csv_name}")
                for row, address in zip(rows, addresses):
                    self.assertRegex(row["address"], r"^0x[0-9a-fA-F]{8}$")
                    self.assertTrue(row["name"].strip(), f"empty symbol name at {row['address']}")
                    self.assertIn(row["kind"], {"func", "data", "thunk", "iat", "vtable", "label"})
                    self.assertIn(row["confidence"], {"confirmed", "high", "medium", "low"})
                    self.assertTrue(0x00401000 <= address < 0x00484000, row["address"])

    def test_markdown_links_valid(self):
        md_files = [rel for rel in repo_files() if rel.endswith(".md")]
        for required_doc in REQUIRED_DOCS:
            self.assertIn(required_doc, md_files)
        for rel in md_files:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self_slugs = heading_slugs(text)
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if "://" in target or target.startswith("mailto:"):
                    continue
                if target.startswith("#"):
                    with self.subTest(page=rel, link=target):
                        self.assertIn(target[1:], self_slugs, f"missing self-anchor {target} in {rel}")
                    continue
                name, _, heading = target.partition("#")
                with self.subTest(page=rel, link=target):
                    dest = (ROOT / rel).parent / name
                    self.assertTrue(dest.exists(), f"dead link {target} in {rel}")
                    if heading and dest.is_file():
                        slugs = heading_slugs(dest.read_text(encoding="utf-8"))
                        self.assertIn(heading, slugs, f"missing anchor #{heading} in {name}")


if __name__ == "__main__":
    unittest.main()
