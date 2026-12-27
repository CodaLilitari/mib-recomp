#!/usr/bin/env python3
"""Automated Stage 3/5 regression suite for mib-recomp.

Verifies:
  1. WINMM joystick & SDL2 GameController keyboard bridge (--test-gamepad)
  2. Multi-language RT_STRING LCID resolution (--lang en vs --lang it)
  3. Scripted warps across 8 retail levels and configuration reads during
     switches to K, L, X and J, plus combat, inventory, Options/Help, audio,
     and pixel deltas. No separate JNY read or full playthrough is assumed.
  4. End-to-end Save & Load round-trip (SAVES/Save0000.MiB in an isolated
     --save-dir overlay so --game-dir is never modified)
  5. MIBDEMO mode + missing-Movies graceful boot
  6. FFmpeg MS Video 1 AVI cutscene & Credits playback (when Movies/ present)

Uses only the Python standard library (zero external dependencies).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PureWindowsPath

if __package__:
    from .campaign import private_inputs
else:
    from campaign import private_inputs

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BIN = REPO_ROOT / "build-linux" / "mib-recomp"

SNAP_RE = re.compile(
    r"\[snap\]\s+(\S+)\s+->\s+.*?\((?:guest )?(\d+)x(\d+)\s+(\d+)bpp,\s+nonblack=(\d+),\s+colors=(\d+),\s+t=([0-9.]+)s\)"
)
AUDIO_RE = re.compile(r"audio=(\d+)/(\d+)\s+nonzero frames\s+\(peak=(\d+)\s+@\s+(\d+)Hz\)")
FLIPS_RE = re.compile(r"flips=(\d+)\s+\(([0-9.]+)\s+avg FPS\)")
IO_RE = re.compile(r'\[io\]\s+(READ|WRITE)\s+"([^"]+)"')
SUMMARY_RE = re.compile(r"^\[mib-host\] (.+?) after [0-9.]+s: flips=\d+", re.MULTILINE)
LANG_RE = re.compile(r"\[lang\]\s+LoadStringA\(id=(\d+),\s+lcid=(0x[0-9A-Fa-f]+)/([a-z]+)\)\s+->\s+\"([^\"]*)\"")
AVI_OPEN_RE = re.compile(r"\[avi\]\s+opened\s+\"([^\"]+)\"")
AVI_CLOSE_RE = re.compile(r"\[avi\]\s+closed\s+\(decoded\s+(\d+)\s+video frames\)")


def read_ppm_rgb(path: Path) -> tuple[int, int, bytes]:
    """Read a binary P6 PPM image into (width, height, rgb_bytes)."""
    raw = path.read_bytes()
    if not raw.startswith(b"P6"):
        raise ValueError(f"not a P6 PPM: {path}")
    idx = 2
    tokens: list[bytes] = []
    n = len(raw)
    while len(tokens) < 3 and idx < n:
        while idx < n and raw[idx] in b" \t\r\n":
            idx += 1
        if idx < n and raw[idx] == ord("#"):
            while idx < n and raw[idx] != ord("\n"):
                idx += 1
            continue
        start = idx
        while idx < n and raw[idx] not in b" \t\r\n":
            idx += 1
        tokens.append(raw[start:idx])
    if len(tokens) != 3:
        raise ValueError(f"malformed PPM header: {path}")
    # Single whitespace byte separates maxval from pixel payload
    idx += 1
    w, h, maxval = int(tokens[0]), int(tokens[1]), int(tokens[2])
    if maxval != 255:
        raise ValueError(f"unsupported PPM maxval {maxval}: {path}")
    payload = raw[idx : idx + w * h * 3]
    if len(payload) != w * h * 3:
        raise ValueError(f"truncated PPM payload ({len(payload)} != {w * h * 3}): {path}")
    return w, h, payload


def ppm_changed_pixels(a: Path, b: Path) -> int:
    """Count RGB pixels that differ between two equal-sized P6 PPM frames."""
    wa, ha, ba = read_ppm_rgb(a)
    wb, hb, bb = read_ppm_rgb(b)
    if (wa, ha) != (wb, hb):
        raise ValueError(f"size mismatch: {a} ({wa}x{ha}) vs {b} ({wb}x{hb})")
    mv_a = memoryview(ba)
    mv_b = memoryview(bb)
    changed = 0
    for off in range(0, len(ba), 3):
        if mv_a[off : off + 3] != mv_b[off : off + 3]:
            changed += 1
    return changed


def has_movies_dir(directory: Path | None) -> bool:
    if not directory or not directory.is_dir():
        return False
    for child in directory.iterdir():
        if child.is_dir() and child.name.lower() == "movies":
            for f in child.iterdir():
                if f.is_file() and f.name.lower() == "gigawatt.avi":
                    return True
    return False


def run_host(
    binary: Path,
    args: list[str],
    timeout: int = 120,
    extra_env: dict[str, str] | None = None,
) -> tuple[int, str, float]:
    env = os.environ.copy()
    env["SDL_VIDEODRIVER"] = "dummy"
    env["SDL_AUDIODRIVER"] = "dummy"
    if extra_env:
        env.update(extra_env)
    t0 = time.monotonic()
    proc = subprocess.run(
        [str(binary), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )
    return proc.returncode, proc.stdout, time.monotonic() - t0


def parse_telemetry(output: str) -> dict:
    snaps = {}
    for m in SNAP_RE.finditer(output):
        snaps[m.group(1)] = {
            "w": int(m.group(2)),
            "h": int(m.group(3)),
            "bpp": int(m.group(4)),
            "nonblack": int(m.group(5)),
            "colors": int(m.group(6)),
            "t": float(m.group(7)),
        }
    audio = None
    m_aud = AUDIO_RE.search(output)
    if m_aud:
        audio = {
            "nonzero_frames": int(m_aud.group(1)),
            "total_frames": int(m_aud.group(2)),
            "peak": int(m_aud.group(3)),
            "rate": int(m_aud.group(4)),
        }
    flips = None
    m_fl = FLIPS_RE.search(output)
    if m_fl:
        flips = {"count": int(m_fl.group(1)), "avg_fps": float(m_fl.group(2))}
    # Guest file names use backslashes even on a Linux host. Compare entire
    # names so a read of OLDNEWYORK.MIB or NEWYORK.MIB.bak cannot qualify.
    reads, writes = [], []
    reads_between_snaps = {}
    previous_snap = None
    pending_reads = []
    movies = []
    movie_errors = []
    for line in output.splitlines():
        if m := IO_RE.match(line):
            name = PureWindowsPath(m.group(2)).name.upper()
            if m.group(1) == "READ":
                reads.append(name)
                pending_reads.append(name)
            else:
                writes.append(name)
        elif m := SNAP_RE.match(line):
            reads_between_snaps[previous_snap, m.group(1)] = pending_reads
            previous_snap, pending_reads = m.group(1), []
        elif m := AVI_OPEN_RE.match(line):
            movies.append({"name": PureWindowsPath(m.group(1)).name, "frames": None})
        elif m := AVI_CLOSE_RE.match(line):
            # The host has one active movie. A close never names the file.
            if movies and movies[-1]["frames"] is None:
                movies[-1]["frames"] = int(m.group(1))
            else:
                movie_errors.append("close without open")
    for movie in movies:
        if movie["frames"] is None:
            movie_errors.append(f"{movie['name']}: missing close")
        elif not movie["frames"]:
            movie_errors.append(f"{movie['name']}: zero frames")
    lang_calls = [
        {"id": int(m.group(1)), "lcid": m.group(2), "tag": m.group(3), "text": m.group(4)}
        for m in LANG_RE.finditer(output)
    ]
    fatals = [line for line in output.splitlines() if "FATAL" in line or "stub " in line]
    return {
        "snaps": snaps,
        "audio": audio,
        "flips": flips,
        "io_reads": reads,
        "io_writes": writes,
        "reads_between_snaps": reads_between_snaps,
        "stop_reasons": SUMMARY_RE.findall(output),
        "lang_calls": lang_calls,
        "movies": movies,
        "movie_errors": movie_errors,
        "fatals": fatals,
    }


def script_ok(rc: int, tel: dict) -> bool:
    """A zero exit alone also occurs on guest exit and older host timeouts."""
    return rc == 0 and not tel["fatals"] and tel["stop_reasons"] == ["Script completed"]


def capture_delta(cap: Path, tel: dict, before: str, after: str) -> int:
    """Ignore files left over from a previous run without matching snap events."""
    pa, pb = cap / f"{before}.ppm", cap / f"{after}.ppm"
    if before not in tel["snaps"] or after not in tel["snaps"] or not pa.is_file() or not pb.is_file():
        return -1
    return ppm_changed_pixels(pa, pb)


def check_gamepad(binary: Path) -> dict:
    rc, out, dt = run_host(binary, ["--test-gamepad"], timeout=20)
    ok = rc == 0 and "[gamepad-test] PASS:" in out
    return {
        "name": "gamepad_selftest",
        "ok": ok,
        "rc": rc,
        "elapsed_s": round(dt, 2),
        "detail": out.strip().splitlines()[-1] if out.strip() else "",
    }


def check_lang_strings(binary: Path, game_dir: Path, cd_dir: Path | None) -> dict:
    common = ["--game-dir", str(game_dir)]
    if cd_dir:
        common += ["--cd-dir", str(cd_dir)]
    rc_en, out_en, dt1 = run_host(binary, [*common, "--lang", "en", "--dump-strings"], timeout=20)
    rc_it, out_it, dt2 = run_host(binary, [*common, "--lang", "it", "--dump-strings"], timeout=20)
    en_ok = (
        rc_en == 0
        and "lcid=0x0409" in out_en
        and "Please insert the Men in Black CDROM into drive." in out_en
        and "Cheat: All Weapons" in out_en
        and "Cheat: Go to level %s" in out_en
    )
    it_ok = (
        rc_it == 0
        and "lcid=0x0410" in out_it
        and "Inserisci il CD-ROM Men in Black nel drive." in out_it
        and "Codice: Tutte le armi" in out_it
        and "Codice: Vai al livello %s" in out_it
    )
    return {
        "name": "lang_rt_string",
        "ok": en_ok and it_ok,
        "elapsed_s": round(dt1 + dt2, 2),
        "en_0x0409_ok": en_ok,
        "it_0x0410_ok": it_ok,
    }


def check_levels_part1(binary: Path, game_dir: Path, cd_dir: Path | None, work: Path, lang: str) -> dict:
    cap = work / "part1_cap"
    sav = work / "part1_sav"
    scr = work / "part1.script"
    cap.mkdir(parents=True, exist_ok=True)
    sav.mkdir(parents=True, exist_ok=True)

    # The initial agent is embedded in the level. Exercise J separately via
    # a swap so the host must actually open its configuration.
    scr.write_text(
        "\n".join([
            "0.5  snap  00_menu",
            "1.0  click 140 270",
            "2.0  snap  00_options",
            "2.3  click 140 145",
            "3.2  snap  00_help",
            "3.6  tap   ESC",
            "4.3  tap   ESC",
            "5.0  click 200 82",
            "12.5 snap  01_newyork",
            "12.9 tap   ESC",
            "13.5 type  DOUGMATIC",
            "14.7 tap   ESC",
            "15.3 type  GIVEME",
            "16.4 tap   ESC",
            "17.0 type  LOADME",
            "18.1 tap   HOME",
            "18.7 keydown ALT",
            "19.1 snap  01_newyork_combat",
            "19.3 keyup ALT",
            "19.6 tap   CAPS",
            "20.4 snap  01_inventory",
            "20.8 tap   CAPS",
            "21.4 tap   ESC",
            "22.0 type  HQ",
            "29.5 snap  02_hq_j",
            "29.8 keydown UP",
            "31.0 keyup UP",
            "31.3 snap  02_hq_j_walk",
            "31.7 tap   ESC",
            "32.3 type  AGENTK",
            "37.0 snap  02_hq_k",
            "37.4 tap   ESC",
            "38.0 type  ARCTIC",
            "45.5 snap  03_arctic_k",
            "45.8 keydown UP",
            "47.0 keyup UP",
            "47.3 snap  03_arctic_k_walk",
            "47.7 tap   ESC",
            "48.3 type  AGENTL",
            "53.0 snap  03_arctic_l",
            "53.4 tap   ESC",
            "54.0 type  AMAZON",
            "61.5 snap  04_amazon_l",
            "61.8 keydown UP",
            "63.0 keyup UP",
            "63.3 snap  04_amazon_l_walk",
            "63.7 tap   ESC",
            "64.3 type  AGENTX",
            "69.0 snap  04_amazon_x",
            "69.4 tap   ESC",
            # X shares J's body. Switch via K for a visible model change.
            "70.0 type  AGENTK",
            "74.7 snap  04_amazon_k",
            "75.1 tap   ESC",
            "75.7 type  AGENTJ",
            "80.4 snap  04_amazon_j",
            "81.0 quit",
        ]) + "\n",
        encoding="utf-8",
    )

    args = [
        "--game-dir", str(game_dir),
        "--save-dir", str(sav),
        "--lang", lang,
        "--skip-movies",
        "--headless",
        "--capture-dir", str(cap),
        "--script", str(scr),
        "--max-sec", "105",
    ]
    if cd_dir:
        args += ["--cd-dir", str(cd_dir)]
    rc, out, dt = run_host(binary, args, timeout=120)
    (work / "part1.log").write_text(out, encoding="utf-8")
    tel = parse_telemetry(out)
    swaps = [
        ("AGENTK.BIN", "02_hq_j_walk", "02_hq_k"),
        ("AGENTL.BIN", "03_arctic_k_walk", "03_arctic_l"),
        ("AGENTX.BIN", "04_amazon_l_walk", "04_amazon_x"),
        ("AGENTK.BIN", "04_amazon_x", "04_amazon_k"),
        ("AGENTJ.BIN", "04_amazon_k", "04_amazon_j"),
    ]
    agents = [name for name, before, after in swaps if name in tel["reads_between_snaps"].get((before, after), [])]
    deltas = {}
    for label, fa, fb in [
        ("newyork_combat", "01_newyork", "01_newyork_combat"),
        ("hq_walk", "02_hq_j", "02_hq_j_walk"),
        ("arctic_walk", "03_arctic_k", "03_arctic_k_walk"),
        ("amazon_walk", "04_amazon_l", "04_amazon_l_walk"),
    ]:
        deltas[label] = capture_delta(cap, tel, fa, fb)
    for name, before, after in swaps:
        deltas[f"swap_{after}"] = capture_delta(cap, tel, before, after)

    req_levels = ["NEWYORK.MIB", "HQ.MIB", "ARCTIC.MIB", "AMAZON.MIB"]
    levels_ok = all(lvl in tel["io_reads"] for lvl in req_levels)
    agents_ok = len(agents) == len(swaps)
    snaps_ok = all(
        k in tel["snaps"] and tel["snaps"][k]["colors"] >= 50
        for k in ("01_newyork", "01_newyork_combat", "01_inventory", "02_hq_j", "03_arctic_k", "04_amazon_l",
                  *(after for _, _, after in swaps))
    )
    ui_ok = all(k in tel["snaps"] and tel["snaps"][k]["nonblack"] > 10000 for k in ("00_menu", "00_options", "00_help"))
    deltas_ok = all(v > 500 for v in deltas.values())
    lang_ok = any(c["id"] == 39 and c["tag"] == lang for c in tel["lang_calls"]) and any(
        c["id"] == 43 and c["tag"] == lang for c in tel["lang_calls"]
    )
    audio_ok = bool(tel["audio"] and tel["audio"]["nonzero_frames"] > 0 and tel["audio"]["peak"] > 0)
    ok = script_ok(rc, tel) and levels_ok and agents_ok and snaps_ok and ui_ok and deltas_ok and lang_ok and audio_ok

    return {
        "name": "levels_part1_menu_combat_agents",
        "ok": ok,
        "rc": rc,
        "elapsed_s": round(dt, 2),
        "stop_reasons": tel["stop_reasons"],
        "levels_loaded": [lvl for lvl in req_levels if lvl in tel["io_reads"]],
        "agents_loaded": list(dict.fromkeys(agents)),
        "deltas": deltas,
        "lang_calls": len(tel["lang_calls"]),
        "audio": tel["audio"],
        "flips": tel["flips"],
        "fatals": tel["fatals"],
    }


def check_levels_part2(binary: Path, game_dir: Path, cd_dir: Path | None, work: Path, lang: str) -> dict:
    cap = work / "part2_cap"
    sav = work / "part2_sav"
    scr = work / "part2.script"
    cap.mkdir(parents=True, exist_ok=True)
    sav.mkdir(parents=True, exist_ok=True)

    # NewYork -> Gallery -> Frales -> UnderGnd -> Temple
    scr.write_text(
        "\n".join([
            "0.5  click 200 82",
            "8.0  tap   ESC",
            "8.6  type  DOUGMATIC",
            "9.8  tap   ESC",
            "10.4 type  GALLERY",
            "18.0 snap  05_gallery",
            "18.3 keydown UP",
            "19.5 keyup UP",
            "19.8 snap  05_gallery_walk",
            "20.2 tap   ESC",
            "20.8 type  FRALES",
            "28.5 snap  06_frales",
            "28.8 keydown RIGHT",
            "29.5 keyup RIGHT",
            "29.7 keydown UP",
            "30.8 keyup UP",
            "31.1 snap  06_frales_walk",
            "31.5 tap   ESC",
            "32.1 type  UNDERGND",
            "40.0 snap  07_undergnd",
            "40.3 keydown UP",
            "41.5 keyup UP",
            "41.8 snap  07_undergnd_walk",
            "42.2 tap   ESC",
            "42.8 type  TEMPLE",
            "50.5 snap  08_temple",
            "50.8 keydown UP",
            "52.0 keyup UP",
            "52.3 snap  08_temple_walk",
            "53.0 quit",
        ]) + "\n",
        encoding="utf-8",
    )

    args = [
        "--game-dir", str(game_dir),
        "--save-dir", str(sav),
        "--lang", lang,
        "--skip-movies",
        "--headless",
        "--capture-dir", str(cap),
        "--script", str(scr),
        "--max-sec", "95",
    ]
    if cd_dir:
        args += ["--cd-dir", str(cd_dir)]
    rc, out, dt = run_host(binary, args, timeout=110)
    (work / "part2.log").write_text(out, encoding="utf-8")
    tel = parse_telemetry(out)
    deltas = {}
    for label, fa, fb in [
        ("gallery_walk", "05_gallery", "05_gallery_walk"),
        ("frales_walk", "06_frales", "06_frales_walk"),
        ("undergnd_walk", "07_undergnd", "07_undergnd_walk"),
        ("temple_walk", "08_temple", "08_temple_walk"),
    ]:
        deltas[label] = capture_delta(cap, tel, fa, fb)

    req_levels = ["GALLERY.MIB", "FRALES.MIB", "UNDERGND.MIB", "TEMPLE.MIB"]
    levels_ok = all(lvl in tel["io_reads"] for lvl in req_levels)
    snaps_ok = all(
        k in tel["snaps"] and tel["snaps"][k]["colors"] >= 50
        for k in ("05_gallery", "06_frales", "07_undergnd", "08_temple")
    )
    deltas_ok = all(v > 200 for v in deltas.values())
    audio_ok = bool(tel["audio"] and tel["audio"]["nonzero_frames"] > 0 and tel["audio"]["peak"] > 0)
    ok = script_ok(rc, tel) and levels_ok and snaps_ok and deltas_ok and audio_ok

    return {
        "name": "levels_part2_gallery_frales_undergnd_temple",
        "ok": ok,
        "rc": rc,
        "elapsed_s": round(dt, 2),
        "stop_reasons": tel["stop_reasons"],
        "levels_loaded": [lvl for lvl in req_levels if lvl in tel["io_reads"]],
        "deltas": deltas,
        "audio": tel["audio"],
        "flips": tel["flips"],
        "fatals": tel["fatals"],
    }


def check_save_load_roundtrip(binary: Path, game_dir: Path, cd_dir: Path | None, work: Path, lang: str) -> dict:
    sav_dir = work / "saveload_overlay"
    if sav_dir.exists():
        # A repeated --out-dir must start with an empty slot, without deleting any prior save.
        sav_dir = Path(tempfile.mkdtemp(prefix="saveload_overlay-", dir=work))
    cap_save = work / "saveload_cap_save"
    cap_load = work / "saveload_cap_load"
    scr_save = work / "saveload_save.script"
    scr_load = work / "saveload_load.script"
    for d in (sav_dir, cap_save, cap_load):
        d.mkdir(parents=True, exist_ok=True)

    scr_save.write_text(
        "\n".join([
            "0.5  click 200 82",
            "8.0  tap   ESC",
            "8.6  type  DOUGMATIC",
            "9.8  tap   ESC",
            "10.4 type  ARCTIC",
            "18.0 tap   ESC",
            "18.6 type  AGENTK",
            "23.0 keydown UP",
            "24.0 keyup UP",
            "24.3 snap  before_save",
            "24.7 tap   F10",
            "25.7 snap  save_dialog",
            # Leave enough time for the preview, then separate selection and activation.
            "27.5 click 496 80",
            "28.6 click 496 80",
            "29.8 type  SMOKESAV",
            "31.4 tap   ENTER",
            "33.2 snap  after_save",
            "34.0 quit",
        ]) + "\n",
        encoding="utf-8",
    )

    scr_load.write_text(
        "\n".join([
            "0.5  click 200 145",
            "1.8  snap  load_dialog",
            "2.2  click 496 80",
            "3.2  snap  load_preview",
            "3.6  click 496 80",
            "11.5 snap  after_load",
            "11.8 keydown UP",
            "12.8 keyup UP",
            "13.1 snap  after_load_walk",
            "13.8 quit",
        ]) + "\n",
        encoding="utf-8",
    )

    common = ["--game-dir", str(game_dir), "--save-dir", str(sav_dir), "--lang", lang, "--skip-movies", "--headless"]
    if cd_dir:
        common += ["--cd-dir", str(cd_dir)]

    rc1, out1, dt1 = run_host(binary, [*common, "--capture-dir", str(cap_save), "--script", str(scr_save), "--max-sec", "60"], timeout=75)
    (work / "saveload_save.log").write_text(out1, encoding="utf-8")
    tel1 = parse_telemetry(out1)

    save_file = None
    saves_sub = sav_dir / "SAVES"
    if saves_sub.is_dir():
        for f in saves_sub.iterdir():
            if f.name.lower() == "save0000.mib":
                save_file = f
                break

    save_bytes = save_file.stat().st_size if save_file else 0
    save_hdr_ok = False
    if save_file and save_bytes > 100_000:
        hdr = save_file.read_bytes()[:64]
        save_hdr_ok = b"Gigawatt Studios" in hdr and b"Save Game File" in hdr

    rc2, out2, dt2 = run_host(binary, [*common, "--capture-dir", str(cap_load), "--script", str(scr_load), "--max-sec", "40"], timeout=55)
    (work / "saveload_load.log").write_text(out2, encoding="utf-8")
    tel2 = parse_telemetry(out2)

    wrote_save = "SAVE0000.MIB" in tel1["io_writes"]
    restored_from_save = "SAVE0000.MIB" in tel2["io_reads"] and "NEWYORK.MIB" not in tel2["io_reads"]
    walk_delta = capture_delta(cap_load, tel2, "after_load", "after_load_walk")
    load_colors = tel2["snaps"].get("after_load", {}).get("colors", 0)
    ok = (
        script_ok(rc1, tel1)
        and script_ok(rc2, tel2)
        and wrote_save
        and save_hdr_ok
        and restored_from_save
        and load_colors >= 100
        and walk_delta > 1000
    )

    return {
        "name": "save_load_roundtrip",
        "ok": ok,
        "rc_save": rc1,
        "rc_load": rc2,
        "stop_reasons_save": tel1["stop_reasons"],
        "stop_reasons_load": tel2["stop_reasons"],
        "save_write_observed": wrote_save,
        "elapsed_s": round(dt1 + dt2, 2),
        "save_bytes": save_bytes,
        "save_header_valid": save_hdr_ok,
        "restored_without_newyork": restored_from_save,
        "after_load_colors": load_colors,
        "after_load_walk_delta": walk_delta,
        "fatals": tel1["fatals"] + tel2["fatals"],
    }


@contextlib.contextmanager
def without_movies(game_dir: Path):
    """The host also searches a full install when no separate disc is present."""
    if not has_movies_dir(game_dir):
        yield game_dir
        return
    base = Path(tempfile.gettempdir()).resolve()
    if any(base.is_relative_to(root.resolve()) for root in (game_dir, REPO_ROOT)):
        raise ValueError("use a temporary directory outside the installation and repository")
    with tempfile.TemporaryDirectory(prefix="mib-no-movies-", dir=base) as temp:
        source = Path(temp) / "game"
        private_inputs(game_dir, source)
        yield source


def check_demo_and_avi(binary: Path, game_dir: Path, cd_dir: Path | None, work: Path, skip_avi: bool) -> list[dict]:
    results = []

    # 1. --demo without --cd-dir (graceful missing-Movies + MIBDEMO CD bypass)
    cap_d = work / "demo_cap"
    sav_d = work / "demo_sav"
    scr_d = work / "demo.script"
    cap_d.mkdir(parents=True, exist_ok=True)
    sav_d.mkdir(parents=True, exist_ok=True)
    scr_d.write_text("0.5 snap menu\n1.0 click 200 82\n8.5 snap ny\n9.0 quit\n", encoding="utf-8")
    with without_movies(game_dir) as source:
        rc_d, out_d, dt_d = run_host(
            binary,
            [
                "--game-dir", str(source),
                "--save-dir", str(sav_d),
                "--lang", "en",
                "--demo",
                "--headless",
                "--capture-dir", str(cap_d),
                "--script", str(scr_d),
                "--max-sec", "30",
            ],
            timeout=45,
            extra_env={"MIB_CD_DIR": ""},
        )
    (work / "demo.log").write_text(out_d, encoding="utf-8")
    tel_d = parse_telemetry(out_d)
    ny_colors = tel_d["snaps"].get("ny", {}).get("colors", 0)
    read_ny = "NEWYORK.MIB" in tel_d["reads_between_snaps"].get(("menu", "ny"), [])
    absent = (re.findall(r"^\[mib-host\] Config: [^\n]*\bmovies=(\S+)", out_d, re.M)
              == ["absent"] and not AVI_OPEN_RE.search(out_d))
    results.append({
        "name": "demo_mode_missing_movies",
        "ok": (script_ok(rc_d, tel_d) and "Booting C:\\MIBDEMO.EXE" in out_d
               and absent and read_ny and ny_colors >= 100),
        "movies_absent": absent,
        "rc": rc_d,
        "stop_reasons": tel_d["stop_reasons"],
        "newyork_read": read_ny,
        "elapsed_s": round(dt_d, 2),
        "ny_colors": ny_colors,
        "fatals": tel_d["fatals"],
    })

    # 2. FFmpeg AVI & Credits playback (when Movies/ is available)
    movies_ok = has_movies_dir(cd_dir) or has_movies_dir(game_dir)
    if not skip_avi and movies_ok:
        cap_a = work / "avi_cap"
        sav_a = work / "avi_sav"
        scr_a = work / "avi.script"
        cap_a.mkdir(parents=True, exist_ok=True)
        sav_a.mkdir(parents=True, exist_ok=True)
        scr_a.write_text("0.6 click 140 336\n3.5 snap after_credits\n4.0 quit\n", encoding="utf-8")
        args_a = [
            "--game-dir", str(game_dir),
            "--save-dir", str(sav_a),
            "--lang", "en",
            "--max-movie-sec", "1.2",
            "--headless",
            "--capture-dir", str(cap_a),
            "--script", str(scr_a),
            "--max-sec", "30",
        ]
        if cd_dir:
            args_a += ["--cd-dir", str(cd_dir)]
        rc_a, out_a, dt_a = run_host(binary, args_a, timeout=45)
        (work / "avi.log").write_text(out_a, encoding="utf-8")
        tel_a = parse_telemetry(out_a)
        decoded = [movie for movie in tel_a["movies"] if movie["frames"]]
        decoded_names = {movie["name"].upper() for movie in decoded}
        total_frames = sum(movie["frames"] for movie in decoded)
        ok_a = (
            script_ok(rc_a, tel_a)
            and not tel_a["movie_errors"]
            and "CREDITS.AVI" in decoded_names
            and len(decoded_names) >= 2
            and total_frames >= 20
            and bool(tel_a["audio"] and tel_a["audio"]["nonzero_frames"] > 0)
        )
        results.append({
            "name": "avi_cutscenes_and_credits",
            "ok": ok_a,
            "rc": rc_a,
            "elapsed_s": round(dt_a, 2),
            "stop_reasons": tel_a["stop_reasons"],
            "avis_decoded": [movie["name"] for movie in decoded],
            "movies": tel_a["movies"],
            "movie_errors": tel_a["movie_errors"],
            "total_video_frames": total_frames,
            "audio": tel_a["audio"],
            "fatals": tel_a["fatals"],
        })
    return results


def main() -> int:
    ap = argparse.ArgumentParser(description="Automated multi-level, save/load, --lang, AVI & gamepad smoke suite for mib-recomp.")
    ap.add_argument("--game-dir", default=os.environ.get("MIB_GAME_DIR", ""), help="Path to installed Men in Black game directory")
    ap.add_argument("--cd-dir", default=os.environ.get("MIB_CD_DIR", ""), help="Optional path to extracted disc/Movies directory")
    ap.add_argument("--bin", dest="binary", default=str(DEFAULT_BIN), help="Path to compiled mib-recomp binary")
    ap.add_argument("--lang", default="en", choices=["en", "it", "de", "fr", "ru"], help="Runtime RT_STRING language to verify (default: en)")
    ap.add_argument("--out-dir", default="", help="Keep logs/captures in this directory (default: temporary dir)")
    ap.add_argument("--json", dest="json_out", default="", help="Write structured JSON report to this path")
    ap.add_argument("--skip-avi", action="store_true", help="Skip FFmpeg AVI & Credits cutscene test")
    args = ap.parse_args()

    if not args.game_dir:
        ap.error("--game-dir (or MIB_GAME_DIR) is required")
    game_dir = Path(args.game_dir).resolve()
    cd_dir = Path(args.cd_dir).resolve() if args.cd_dir else None
    binary = Path(args.binary).resolve()
    if not binary.is_file():
        print(f"ERROR: binary not found: {binary}", file=sys.stderr)
        return 2
    if not game_dir.is_dir():
        print(f"ERROR: game directory not found: {game_dir}", file=sys.stderr)
        return 2

    cleanup = False
    if args.out_dir:
        work = Path(args.out_dir).resolve()
        work.mkdir(parents=True, exist_ok=True)
    else:
        work = Path(tempfile.mkdtemp(prefix="mib-smoke-"))
        cleanup = True

    t0 = time.monotonic()
    try:
        checks: list[dict] = []
        checks.append(check_gamepad(binary))
        checks.append(check_lang_strings(binary, game_dir, cd_dir))

        # Run independent heavy gameplay suites in parallel to keep wall-clock fast
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            f_p1 = pool.submit(check_levels_part1, binary, game_dir, cd_dir, work, args.lang)
            f_p2 = pool.submit(check_levels_part2, binary, game_dir, cd_dir, work, args.lang)
            f_sl = pool.submit(check_save_load_roundtrip, binary, game_dir, cd_dir, work, args.lang)
            checks.append(f_p1.result())
            checks.append(f_p2.result())
            checks.append(f_sl.result())

        checks.extend(check_demo_and_avi(binary, game_dir, cd_dir, work, args.skip_avi))

        all_ok = all(c["ok"] for c in checks)
        report = {
            "ok": all_ok,
            "elapsed_s": round(time.monotonic() - t0, 2),
            "lang": args.lang,
            "checks": checks,
        }

        print("=== mib-recomp Stage 3/5 Smoke Suite ===")
        for c in checks:
            status = "PASS" if c["ok"] else "FAIL"
            print(f"  [{status}] {c['name']:44s} ({c['elapsed_s']:5.2f}s)")
        print(f"Overall: {'PASS' if all_ok else 'FAIL'} ({sum(c['ok'] for c in checks)}/{len(checks)} checks, {report['elapsed_s']:.2f}s)")

        if args.json_out:
            Path(args.json_out).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(f"JSON report written to: {args.json_out}")

        return 0 if all_ok else 1
    finally:
        if cleanup:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
