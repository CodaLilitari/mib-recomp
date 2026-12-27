#!/usr/bin/env python3
"""Local campaign QA. The player, disc and build are chosen by the operator."""

import argparse
import concurrent.futures
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

ROOT = Path(__file__).resolve().parents[1]
ROUTE = ROOT / "data/campaign.json"
BASELINE = ROOT / "data/campaign-baseline.json"
KEYS = ("up down left right shift ctrl alt space home end pgup pgdn caps esc "
        "f10 f9 enter delete insert 1 2 3 4 5 6 7 8 9 0 d a i s y").split()
LANGUAGES = {"retail-en-1.00": "en", "retail-it-1.00": "it"}
EDITIONS = tuple(LANGUAGES)
STEP_LIMIT = 600
MAX_STEPS = 1000000
FRAME_BYTES = 640 * 480 * 3
SLOT = Path("SAVES/Save0000.MiB")


class CampaignError(RuntimeError):
    """A failed test or stopped campaign session."""


def checked(ok, message):
    if not ok:
        raise CampaignError(message)


def number(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def digest(data):
    return hashlib.sha256(data).hexdigest()


def observation_digest(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def verify_section(record, edition, route_sha, baseline):
    """Compare every recorded field. The optional port's counters are checked by the port."""
    checked(baseline["schema"] == 1 and baseline["route_sha256"] == route_sha,
            "route changed since the verified campaign")
    expected = baseline["editions"][edition]["sections"].get(record["part"])
    actual = observation_digest({k: v for k, v in record.items() if k != "counters"})
    checked(expected == actual, f'{record["part"]} differs from {edition} baseline '
            f'({actual}, expected {expected}). Check edition, language and local game data.')


def command(ticks, keys=(), x=None, y=None, down=False):
    if not number(ticks, 1, STEP_LIMIT):
        raise ValueError("ticks must be an integer from 1 to 600")
    if (not isinstance(keys, (list, tuple)) or len(keys) > len(KEYS)
            or any(k not in KEYS for k in keys) or len(keys) != len(set(keys))):
        raise ValueError("expected distinct buttons from " + " ".join(KEYS))
    if type(down) is not bool:
        raise ValueError("down must be boolean")
    if x is None and y is None and not down:
        x = y = -1
    elif not number(x, 0, 639) or not number(y, 0, 479):
        raise ValueError("mouse requires x in 0..639 and y in 0..479")
    mask = sum(1 << KEYS.index(key) for key in keys)
    return f"STEP {ticks} {mask} {x} {y} {int(down)}\n".encode("ascii")


def validate_state(data, tick, build):
    checked(isinstance(data, dict) and number(data.get("protocol"), 1, 1) and
            data.get("build") in EDITIONS and (not build or data["build"] == build) and
            number(data.get("tick"), tick, tick), "wrong host, protocol, edition or tick")
    for key in ("clock_us", "timers", "blocks", "seeds", "mode", "scene", "shot",
                "movies", "finale", "credits"):
        checked(number(data.get(key), 0, 10**14), f"invalid {key}")
    checked(data["finale"] + data["credits"] <= data["movies"], "invalid movie counts")
    # A separate local comparison link may add bounded, monotonic counts.
    counts = data.get("counters", {})
    checked(isinstance(counts, dict) and len(counts) <= 32 and
            all(isinstance(k, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,31}", k)
                and number(v, 0, 2**63 - 1) for k, v in counts.items()), "invalid counters")

    def valid_label(value):
        return isinstance(value, str) and re.fullmatch(r"[-A-Za-z0-9_.]{0,24}", value)

    checked(valid_label(data.get("level")) and "player" in data and
            isinstance(data.get("actors"), list) and len(data["actors"]) <= 32,
            "invalid scene")
    people = data["actors"].copy()
    if data["player"] is not None:
        player = data["player"]
        checked(isinstance(player, dict) and all(valid_label(player.get(k))
                for k in ("animation", "weapon", "item")) and
                number(player.get("ammo"), -(2**31), 2**31 - 1), "invalid player")
        people.append(player)
    for actor in people:
        checked(isinstance(actor, dict) and valid_label(actor.get("name")) and
                all(number(actor.get(k), -(2**31), 2**31 - 1) for k in ("health", "heading"))
                and all(type(actor.get(k)) in (float, int) and
                        -100000 < actor[k] < 100000 for k in ("x", "y", "z")),
                "invalid actor")
    return data


def private_inputs(game, root):
    """Exclude every original save, including case variants and loose files."""
    names = {"art", "audio", "data", "mib.exe", "mib.bin", "mib.ini",
             "mib.pal", "rwl21.dll", "rwdl8d21.dll"}
    root.mkdir()
    seen = set()
    entries = list(game.iterdir())
    # Match the retail host's alternate library locations. A root copy
    # takes precedence. Do not bring in other files from the DLL folders.
    for folder in ("program dlls", "shared dlls"):
        missing = {"rwl21.dll", "rwdl8d21.dll"} - {p.name.lower() for p in entries}
        for sub in game.iterdir():
            if missing and sub.name.lower() == folder and sub.is_dir():
                entries.extend(p for p in sub.iterdir() if p.name.lower() in missing)
    for path in entries:
        name = path.name.lower()
        if name not in names:
            continue
        checked(name not in seen, "ambiguous retail filename")
        checked(path.is_dir() if name in {"art", "audio", "data"} else path.is_file(),
                "unexpected retail file type")
        seen.add(name)
        # Only this private temporary directory has links. The host directs
        # guest writes to a separate overlay. Keep mutable config private.
        target = root / path.name
        if name == "mib.ini":
            checked(path.stat().st_size <= 65536, "unexpected config size")
            target.write_bytes(path.read_bytes())
        elif os.name == "nt":
            # No developer mode, elevated symlinks or write-through hard
            # links needed on Windows. Copy actual data once per session.
            if path.is_dir():
                shutil.copytree(path, target, copy_function=shutil.copyfile)
            else:
                shutil.copyfile(path, target)
        else:
            target.symlink_to(path.resolve(strict=True))
    checked(names - {"mib.ini", "mib.pal"} <= seen, "missing retail inputs")


class Run:
    """A single lineage of game-created saves across fresh child processes."""

    def __init__(self, host, game, disc, *, timeout=45, edition=None):
        self.host = Path(host).resolve(strict=True)
        self.disc = Path(disc).resolve(strict=True)
        self.game = Path(game).resolve(strict=True)
        if not self.host.is_file() or not self.disc.is_dir() or not self.game.is_dir():
            raise ValueError("invalid host, game or disc")
        if not number(timeout, 1, 300) or edition not in (None, *EDITIONS):
            raise ValueError("invalid deadline or edition")
        self.timeout = timeout
        self.build = edition
        self.language = LANGUAGES.get(edition)
        self.proc = self.pipe = self.state = None
        self.buffer = bytearray()
        self.part = 0
        self.steps = 0
        self.temp = None
        self.reader = None

    def __enter__(self):
        base = Path(tempfile.gettempdir()).resolve()
        for directory in (self.game, self.disc, ROOT):
            checked(not base.is_relative_to(directory), "use a private temp area outside inputs and source")
        self.temp = tempfile.TemporaryDirectory(prefix="mib-campaign-", dir=base)
        self.root = Path(self.temp.name)
        self.inputs = self.root / "game"
        self.overlay = self.root / "save"
        try:
            self.overlay.mkdir()
            private_inputs(self.game, self.inputs)
            if os.name == "nt":
                self.reader = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            checked(all(len(os.fsencode(p)) < 850 for p in (self.inputs, self.overlay, self.disc)),
                    "paths too long for the host")
        except BaseException:
            self.close()
            raise
        return self

    def close(self):
        self.stop()
        if self.reader:
            self.reader.shutdown()
            self.reader = None
        if self.temp:
            self.temp.cleanup()
            self.temp = None

    def __exit__(self, *exc):
        self.close()

    def stop(self, *, verify=False):
        child, self.proc = self.proc, None
        if self.pipe is not None:
            os.close(self.pipe)
            self.pipe = None
        if child is not None:
            with contextlib.suppress(OSError):
                child.stdin.close()
            try:
                child.wait(timeout=1)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)
            if child.stdout:
                child.stdout.close()
        self.state = None
        self.buffer.clear()
        if verify:
            checked(child is not None and child.returncode == 0, "unclean campaign host exit")

    def _read(self, deadline, count=None):
        with contextlib.ExitStack() as stack:
            if not self.reader:
                sel = stack.enter_context(selectors.DefaultSelector())
                sel.register(self.pipe, selectors.EVENT_READ)
            while True:
                end = self.buffer.find(b"\n") + 1 if count is None else count
                if 0 < end <= len(self.buffer):
                    out = bytes(self.buffer[:end])
                    del self.buffer[:end]
                    return out
                checked(count is not None or len(self.buffer) < 16384, "oversized host reply")
                remaining = deadline - time.monotonic()
                checked(remaining > 0, "host response timed out")
                if self.reader:
                    # Windows selectors only accept sockets. A blocked pipe
                    # read is released by closing/reaping this child on error.
                    try:
                        data = self.reader.submit(self.proc.stdout.read1, 65536).result(remaining)
                    except concurrent.futures.TimeoutError as err:
                        raise CampaignError("host response timed out") from err
                else:
                    checked(sel.select(remaining), "host response timed out")
                    data = os.read(self.pipe, 16384)
                checked(data, "host stopped before the next update")
                self.buffer.extend(data)

    def _exchange(self, data, tick=None):
        checked(self.proc is not None, "start the campaign first")
        try:
            checked(self.proc.poll() is None, "campaign host exited")
            deadline = time.monotonic() + self.timeout
            if data:
                self.proc.stdin.write(data)
                self.proc.stdin.flush()
            line = self._read(deadline)
            if tick is None:
                if line == b"EMPTY\n":
                    return None
                checked(line == b"RGB 640 480\n", "invalid image header")
                return self._read(deadline, FRAME_BYTES)
            checked(len(line) <= 16384, "oversized observation")
            state = validate_state(json.loads(line), tick, self.build)
            if self.state:
                old, new = self.state.get("counters", {}), state.get("counters", {})
                checked(old.keys() == new.keys() and all(new[k] >= v for k, v in old.items()),
                        "test counters disappeared or went backwards")
                checked(all(state[k] >= self.state[k] for k in
                            ("clock_us", "blocks", "timers", "movies", "finale", "credits", "seeds")),
                        "simulation counters went backwards")
            self.state = state
            self.build = state["build"]
            return state
        except BaseException:
            self.stop()
            raise

    def start(self):
        checked(self.temp and self.part < 256, "campaign is closed or restart limit reached")
        self.stop()
        writer = None
        try:
            env = dict(os.environ, SDL_AUDIODRIVER="dummy", SDL_VIDEODRIVER="dummy", LC_ALL="C")
            if self.reader:
                env["MIB_CAMPAIGN_PIPE"] = "1"
                options = dict(stdout=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                self.pipe, writer = os.pipe()
                env["MIB_CAMPAIGN_FD"] = str(writer)
                options = dict(stdout=subprocess.DEVNULL, pass_fds=(writer,))
            args = [self.host, "--headless", "--skip-movies", "--game-dir", self.inputs,
                    "--cd-dir", self.disc, "--save-dir", self.overlay, "--max-sec", "3600"]
            # A full install can lack the disc's language marker. Make HUD
            # text and the strings in saves repeatable on both platforms.
            if self.language:
                args.extend(("--lang", self.language))
            self.proc = subprocess.Popen(args, cwd=self.root, env=env, stdin=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, **options)
        except BaseException:
            self.stop()
            raise
        finally:
            if writer is not None:
                os.close(writer)
        self.part += 1
        return self._exchange(None, 0)

    def observe(self):
        checked(self.proc and self.proc.poll() is None and self.state, "no active campaign")
        return self.state

    def advance(self, ticks, keys=(), x=None, y=None, down=False):
        data = command(ticks, keys, x, y, down)
        if any(k in KEYS[-5:] for k in keys):
            state = self.observe()
            if (state["level"], state["mode"], state["shot"]) != ("ARCTIC", 1, 1233) or len(keys) != 1:
                raise ValueError("letters are single keys on the Arctic terminal only")
        checked(self.steps + ticks <= MAX_STEPS, "campaign update limit reached")
        tick = self.observe()["tick"] + ticks
        self.steps += ticks
        return self._exchange(data, tick)

    def frame(self):
        return self._exchange(b"FRAME\n")

    def slot_hash(self):
        slot = self.overlay / SLOT
        checked(slot.is_file() and not slot.is_symlink() and 0 < slot.stat().st_size <= 8*1024*1024,
                "expected a game-created save in slot one")
        return digest(slot.read_bytes())


def png(rgb):
    """Return an in-memory true-color PNG. No optional image dependency."""
    checked(rgb and len(rgb) == FRAME_BYTES, "no 640x480 frame available")

    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data)))

    rows = b"".join(b"\0" + rgb[i:i+1920] for i in range(0, FRAME_BYTES, 1920))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 640, 480, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

# The route consists of ordinary buttons only. Save/load clicks go through the
# real game menus. Every restart gets exactly the same private overlay.
NEW_GAME = "12 move@200,82:2 press@200,82:2 24"
LOAD = "12 click@200,145 9 click@496,80 6 click@496,80 20"
SAVE = "f10:2 12 click@496,80 5 click@496,80 5 1:2 4 enter:2 16"
LABEL = re.compile(r"[a-z][a-z0-9-]{0,55}")
LEVELS = {"NEWYORK", "HQ", "ARCTIC", "UNDERGND", "AMAZON", "FRALES", "TEMPLE", "GALLERY"}
DUEL_WAIT = 240
FINISH = "final-duel"


def actions(line, *, menus=False):
    """Expand a bounded input line. No executable expressions or includes."""
    if not isinstance(line, str) or not 0 < len(line) <= 8192 or not line.split():
        raise ValueError("empty or long action list")
    result = []
    for token in line.split():
        if token.isdecimal() and token.isascii():
            result.append((int(token), []))
        elif match := re.fullmatch(r"(move|press|click)@([0-9]{1,3}),([0-9]{1,3})(?::([0-9]{1,3}))?", token):
            kind, x, y, count = match.groups()
            if kind == "click":
                if count is not None:
                    raise ValueError("click duration is fixed")
                result += [(2, [], int(x), int(y), False), (2, [], int(x), int(y), True), (3, [])]
            else:
                if count is None:
                    raise ValueError("missing mouse duration")
                result.append((int(count), [], int(x), int(y), kind == "press"))
        elif match := re.fullmatch(r"([a-z0-9+]+):([0-9]{1,3})", token):
            keys = match[1].split("+")
            if not menus and {"esc", "f9", "f10"}.intersection(keys):
                raise ValueError("save and load belong at part boundaries")
            result.append((int(match[2]), keys))
        else:
            raise ValueError("unrecognized input")
    if len(result) > 512:
        raise ValueError("too many inputs")
    for step in result:
        command(*step)
    return result


def read_route(path=ROUTE):
    raw = path.read_bytes()
    route = json.loads(raw)
    if (not isinstance(route, dict) or set(route) != {"format", "parts"} or not number(route["format"], 1, 1)
            or not isinstance(route["parts"], list) or not 1 <= len(route["parts"]) <= 128):
        raise ValueError("invalid campaign")
    identifiers = set()
    total = 0
    for part in route["parts"]:
        if (not isinstance(part, dict) or set(part) != {"id", "checks"}
                or not isinstance(part["checks"], list) or not 1 <= len(part["checks"]) <= 128):
            raise ValueError("invalid part")
        for obj in [part, *part["checks"]]:
            if (not isinstance(obj, dict) or not isinstance(obj.get("id"), str) or
                    not LABEL.fullmatch(obj["id"]) or obj["id"] in identifiers):
                raise ValueError("invalid or duplicate identifier")
            identifiers.add(obj["id"])
        for test in part["checks"]:
            if set(test) - {"id", "inputs", "expect", "wait"} or not {"inputs", "expect"} <= set(test):
                raise ValueError("invalid checkpoint")
            if "wait" in test:
                if test["wait"] != "duel-facing":
                    raise ValueError("unknown wait condition")
                total += DUEL_WAIT
            expect = test["expect"]
            required = {"level", "shot", "health", "item", "weapon", "ammo", "heading", "x", "y", "z"}
            if (not isinstance(expect, dict) or not required <= set(expect)
                    or set(expect) - required - {"mode", "boss_health", "finale", "credits"}
                    or not isinstance(expect["level"], str) or expect["level"] not in LEVELS
                    or not number(expect["shot"], 1, 99999)
                    or not number(expect["health"], 1, 100) or not number(expect.get("mode", 1), 1, 12)
                    or not number(expect.get("ammo", 0), 0, 10000)
                    or not number(expect.get("boss_health", 0), 0, 100)
                    or not number(expect.get("heading", 0), -360, 360)
                    or any(type(expect[k]) not in (float, int) or not -100000 < expect[k] < 100000
                           for k in ("x", "y", "z") if k in expect)
                    or any(not number(expect.get(k, 0), 0, 1) for k in ("finale", "credits"))
                    or any(not isinstance(expect[k], str) or not re.fullmatch(r"[-A-Za-z0-9_.]{0,24}", expect[k])
                           for k in ("weapon", "item"))):
                raise ValueError("invalid expectations")
            total += sum(a[0] for a in actions(test["inputs"]))
        total += sum(a[0] for a in actions(LOAD + " " + SAVE, menus=True))
    if total > MAX_STEPS:
        raise ValueError("route exceeds the session limit")
    if route["parts"][-1]["id"] != FINISH:
        raise ValueError("campaign must end with the final duel")
    return route["parts"], digest(raw)


def position(state):
    player = state["player"]
    checked(player and player["health"] > 0, "player missing or dead")
    return dict(level=state["level"], scene=state["scene"], shot=state["shot"],
                **{k: player[k] for k in ("x", "y", "z", "heading", "health")})


def boss(state):
    matches = [actor for actor in state["actors"] if actor["name"] == "SKIP"]
    checked(state["level"] == "FRALES" and state["shot"] == 2962 and len(matches) == 1,
            "expected the final opponent in the arena")
    return matches[0]


def wait_for_duel(game):
    """The last voiced exchange has different lengths on the two discs."""
    state = game.observe()
    for elapsed in range(DUEL_WAIT + 1):
        opponent = boss(state)
        checked(state["mode"] == 1 and opponent["health"] == 100 and position(state),
                "unexpected state during final dialogue")
        if opponent["heading"] == 146:
            return elapsed
        if elapsed < DUEL_WAIT:
            state = game.advance(1)
    raise CampaignError("timed out waiting for the opponent to turn")


def check_state(state, expected, where):
    pose = position(state)
    events = {k: state[k] for k in ("finale", "credits")}
    if "boss_health" in expected:
        events["boss_health"] = boss(state)["health"]
    actual = {**state["player"], **pose, "mode": state["mode"], **events}
    for key, want in {"mode": 1, "finale": 0, "credits": 0, **expected}.items():
        checked(actual.get(key) == want, f"{where} expected {key}={want}, observed {actual.get(key)}")
    checked(min(state["timers"], state["blocks"], state["seeds"]) > 0,
            f"{where} missing timer, mixer or seed")
    return {**pose, "mode": state["mode"], "tick": state["tick"], **events,
            **{k: state["player"][k] for k in ("weapon", "ammo", "item")}}


def drive(game, sequence):
    """Dispatch only after validating every step in the supplied batch."""
    state = game.observe()
    for args in sequence:
        state = game.advance(*args)
    return state


def verify_finish(start, points):
    """A menu, a dead opponent or a credits click alone cannot pass."""
    checked(start == 100 and len(points) >= 4, "missing final fight")
    battle, victory, title, credits = points[-4:]
    checked(all(p["level"] == "FRALES" and p["shot"] == 2962 and p["health"] > 0
                for p in points), "left the final encounter")
    checked(0 < battle.get("boss_health", 0) < start and
            [p.get("boss_health") for p in (victory, title, credits)] == [0, 0, 0],
            "the final opponent was not defeated")
    checked([(p["mode"], p["finale"], p["credits"]) for p in points[-4:]] ==
            [(1, 0, 0), (1, 0, 0), (2, 1, 0), (2, 1, 1)],
            "missing ending, title or separate credits request")


class Replay:
    """One uninterrupted chain of new game, normal input and menu saves."""

    def __init__(self, game, parts, route_sha256):
        checked(game.part == 0, "the suite requires a fresh session")
        self.game = game
        self.parts = parts
        self.route_sha256 = route_sha256
        self.baseline = json.loads(BASELINE.read_bytes())
        self.records = []
        self.pose = None
        self.failed = False

    def next_part(self):
        index = len(self.records)
        checked(not self.failed and index < len(self.parts), "replay stopped or finished")
        part = self.parts[index]
        game = self.game
        self.failed = True
        before = None
        if index:
            before = game.slot_hash()
            checked(before == self.records[-1]["saved"], "changed slot before reload")
        else:
            checked(not (game.overlay / SLOT).exists(), "expected an empty save directory")
        state = game.start()
        checked(state["mode"] == 2 and state["shot"] == 0, "expected title screen")
        state = drive(game, actions(LOAD if index else NEW_GAME, menus=True))
        checked(state["mode"] == 1, "failed to enter gameplay")
        if index:
            checked(position(state) == self.pose, f'{part["id"]} reload state mismatch')
        else:
            checked((state["level"], state["shot"]) == ("NEWYORK", 1091), "wrong new game")
        record = {"part": part["id"], "loaded": before, "start": position(state), "checks": []}
        final = part["id"] == FINISH
        opponent = boss(state)["health"] if final else None
        for test in part["checks"]:
            try:
                waited = wait_for_duel(game) if "wait" in test else 0
                state = drive(game, actions(test["inputs"]))
                point = check_state(state, test["expect"], test["id"])
                pixels = game.frame()
                checked(pixels and min(pixels) != max(pixels), f'{test["id"]} blank frame')
                record["checks"].append({"id": test["id"], **point, "waited": waited,
                                         "frame": digest(pixels)})
            except (ValueError, CampaignError, OSError) as err:
                raise CampaignError(f'{part["id"]}/{test["id"]} failed ({err})') from err
        if final:
            verify_finish(opponent, record["checks"])
            checked(game.slot_hash() == before, "the finale modified the save")
            saved = None
        else:
            self.pose = position(state)
            state = drive(game, actions(SAVE, menus=True))
            checked(state["mode"] == 6 and position(state) == self.pose, "unexpected save menu state")
            saved = game.slot_hash()
            checked(saved != before, "no new save after menu input")
        record.update(saved=saved, ticks=state["tick"], mixer_blocks=state["blocks"],
                      timers=state["timers"], seeds=state["seeds"])
        if "counters" in state:
            record["counters"] = state["counters"]
        game.stop(verify=True)
        verify_section(record, game.build, self.route_sha256, self.baseline)
        self.records.append(record)
        self.failed = False
        return record

    def report(self):
        complete = not self.failed and len(self.records) == len(self.parts)
        return {"schema": 1, "build": self.game.build, "route_sha256": self.route_sha256,
                "movies": "skipped", "input": "normal", "clock_us": 500,
                "all_parts": complete, "campaign_finished": complete and self.parts[-1]["id"] == FINISH,
                "updates": self.game.steps, "parts": self.records}


class Session:
    """Manual and scripted control are mutually exclusive for one save lineage."""

    def __init__(self, game, route):
        self.game = game
        self.route = route
        self.replay = None
        self.lock = threading.Lock()

    def start(self) -> dict:
        """Start a fresh title process. Only saves created in this session survive a restart."""
        with self.lock:
            checked(self.replay is None, "cannot mix manual play with the suite")
            return self.game.start()

    def observe(self) -> dict:
        """Read paused state without advancing time. Actors can include inactive objects."""
        with self.lock:
            return self.game.observe()

    def advance(self, ticks: int, keys: list[str], x: int | None = None, y: int | None = None,
                down: bool = False) -> dict:
        """Hold exactly these buttons for 1..600 updates. Empty releases all. Optional 640x480 mouse."""
        with self.lock:
            checked(self.replay is None, "cannot mix manual play with the suite")
            return self.game.advance(ticks, keys, x, y, down)

    def click(self, x: int, y: int) -> dict:
        """Move, left click and release over seven game updates."""
        with self.lock:
            checked(self.replay is None, "cannot mix manual play with the suite")
            command(2, [], x, y, True)
            return drive(self.game, actions(f"click@{x},{y}"))

    def route_info(self) -> dict:
        """List the pinned checkpoints and available controls without launching the game."""
        parts, sha = self.route
        return {"buttons": KEYS[:-5], "terminal_only": KEYS[-5:], "route_sha256": sha,
                "parts": [{"id": p["id"], "checks": [c["id"] for c in p["checks"]]} for p in parts]}

    def replay_next(self) -> dict:
        """Run the next checked part in order. Requires a fresh session on first call."""
        with self.lock:
            if self.replay is None:
                self.replay = Replay(self.game, *self.route)
            try:
                return self.replay.next_part()
            except BaseException:
                self.game.stop()
                raise

    def report(self) -> dict:
        """Summarize only verified, completed parts of the current replay."""
        with self.lock:
            checked(self.replay is not None, "no scripted replay started")
            return self.replay.report()


def serve(session, frames):
    try:
        from mcp.server.fastmcp import FastMCP, Image
        from pydantic import StrictBool, StrictInt
    except ImportError as err:
        raise CampaignError("MCP requires the optional mcp package. See docs/campaign.md") from err
    server = FastMCP("mib-recomp campaign", instructions=(
        "Local game test only. Use mib_route_info first. Choose either mib_replay_next in order "
        "or mib_start for manual control. All saves are temporary."))
    for method in (session.start, session.observe, session.route_info, session.replay_next):
        server.tool(name="mib_" + method.__name__)(method)

    @server.tool()
    def mib_advance(ticks: StrictInt, keys: list[str], x: StrictInt | None = None,
                    y: StrictInt | None = None, down: StrictBool = False) -> dict:
        """Hold these buttons for 1..600 updates. Empty releases all. Optional 640x480 mouse."""
        return session.advance(ticks, keys, x, y, down)

    @server.tool()
    def mib_click(x: StrictInt, y: StrictInt) -> dict:
        """Move, left click and release over seven updates at the supplied 640x480 position."""
        return session.click(x, y)

    @server.tool()
    def mib_report(full: StrictBool = False) -> dict:
        """Verified progress. Request full only to export all observations and frame digests."""
        report = session.report()
        if not full:
            parts = report.pop("parts")
            report.update(completed=len(parts), total=len(session.route[0]),
                          checks=sum(len(p["checks"]) for p in parts),
                          last=parts[-1]["part"] if parts else None)
        return report

    if frames:
        @server.tool()
        def mib_frame():
            """Request the current private game image from a frame-enabled operator."""
            with session.lock:
                return Image(data=png(session.game.frame()), format="png")
    server.run(transport="stdio")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, type=Path)
    parser.add_argument("--game-dir", required=True, type=Path)
    parser.add_argument("--cd-dir", required=True, type=Path)
    parser.add_argument("--edition", choices=EDITIONS)
    parser.add_argument("--timeout", type=int, default=45, help="per-command deadline in seconds")
    parser.add_argument("--mcp", action="store_true", help="serve MCP on stdio")
    parser.add_argument("--frames", action="store_true", help="allow MCP to request images")
    parser.add_argument("--through", help="stop after a named part")
    options = parser.parse_args()
    if (options.mcp and options.through) or (options.frames and not options.mcp):
        parser.error("--through is for CLI runs and --frames requires --mcp")
    route = read_route()
    if options.through and options.through not in {p["id"] for p in route[0]}:
        parser.error("unknown part")
    with Run(options.host, options.game_dir, options.cd_dir, timeout=options.timeout,
             edition=options.edition) as game:
        session = Session(game, route)
        if options.mcp:
            serve(session, options.frames)
        else:
            for part in route[0]:
                record = session.replay_next()
                print(f'PASS {record["part"]} ({record["ticks"]} updates)', file=sys.stderr)
                if part["id"] == options.through:
                    break
            print(json.dumps(session.report(), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (CampaignError, OSError, ValueError) as exc:
        sys.exit(f"campaign failed ({exc})")
