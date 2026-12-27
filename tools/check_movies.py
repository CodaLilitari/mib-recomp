#!/usr/bin/env python3
"""Exercise normal FFmpeg decode, EOF, skip and timeout without playing or saving media."""
import argparse
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def build(exe, toolkit):
    flags = subprocess.check_output(
        ["pkg-config", "--libs", "--cflags", "sdl2", "libavcodec", "libavformat", "libavutil",
         "libswscale", "libswresample"], timeout=20, text=True)
    runtime = toolkit / "runtime"
    include = [ROOT / "src/runtime", runtime / "win32hle", runtime, runtime / "recomp32"]
    subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-O2", "-Wall", "-Wextra",
                    "-DMIB_WITH_FFMPEG", "-DRECOMP_MEM_BASE=0x100000000000ull", "-DRECOMP_LOCAL_REGS",
                    "-DRECOMP_RETADDR=0u", *("-I" + str(p) for p in include), ROOT / "tests/movie_sink.c",
                    *shlex.split(flags), "-lm", "-o", exe], check=True, timeout=120)


def check(exe, movie):
    result = subprocess.run([exe, movie], capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise ValueError(f"{movie.name} failed decoder checks ({result.returncode})\n{result.stderr[-350:]}")
    row = json.loads(result.stdout)
    observed = row.pop("pts")
    times = subprocess.check_output(["ffprobe", "-v", "error", "-threads", "1", "-select_streams",
                                     "v:0", "-show_entries", "frame=best_effort_timestamp", "-of",
                                     "csv=p=0", movie], text=True, timeout=120)
    expected = [int(s.split(",")[0]) for s in times.splitlines() if s]
    if not expected or observed != expected:
        raise ValueError(f"{movie.name} presentation timestamps differ from ffprobe")
    return dict(row, frames=len(observed), held=row["intervals"] - len(observed),
                trailing=row["intervals"] - 1 - observed[-1])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("movies", type=Path, help="path to the disc's Movies directory")
    cli.add_argument("--toolkit", default=os.environ.get("PCRECOMP", ROOT.parent / "pcrecomp"), type=Path)
    args = cli.parse_args()
    files = sorted(f for f in args.movies.iterdir() if f.suffix.lower() == ".avi" and f.is_file())
    if not files:
        cli.error("no AVI files found")
    results = {}
    with tempfile.TemporaryDirectory(prefix="mib-film-test-") as temp:
        exe = Path(temp) / "sink"
        build(exe, args.toolkit)
        for movie in files:
            results[movie.name] = check(exe, movie)
            print("PASS", movie.name, file=sys.stderr, flush=True)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
