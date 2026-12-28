"""One profile and one private writable overlay per edition. No GUI dependencies."""
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import mmap
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

from . import builder, media
from .builder import PLAYER, WINDOWS
from .media import absolute, digest, plain, require

EDITIONS = {'en': 'UK English', 'it': 'Italian'}
LANGUAGES = ('auto', 'en', 'it', 'de', 'fr', 'ru')
MODES = ('sharp', 'smooth', 'crt', 'nearest', 'integer')
ASPECTS = ('4:3', 'stretch')
BARS = ('black', 'blur')


@dataclass(frozen=True)
class Options:
    lang: str = 'auto'
    scale: int = 2
    mode: str = 'sharp'
    aspect: str = '4:3'
    bars: str = 'black'
    fullscreen: bool = False
    movies: bool = True
    gamepad: bool = True

    def __post_init__(self):
        require(self.lang in LANGUAGES and self.mode in MODES and self.aspect in ASPECTS
                and self.bars in BARS and type(self.scale) is int and 1 <= self.scale <= 4 and
                all(type(flag) is bool for flag in (self.fullscreen, self.movies, self.gamepad)),
                'Choose valid display, language and controller options.')


def default_home():
    if WINDOWS:
        return Path(os.environ['LOCALAPPDATA']) / 'MIBRecomp'
    return Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'mib-recomp'


def private(path):
    path = absolute(path)
    require(path.parent != path and not any((p / '.git').exists() for p in [path, *path.parents]),
            'Select a private launcher data folder outside source control.')
    return path


def edition_key(ed):
    require(ed in EDITIONS, 'Select UK English or Italian.')
    return ed


def independent(home, path):
    require(not (home.is_relative_to(path) or path.is_relative_to(home)),
            'Keep the game and launcher data in separate folders.')


def suggestions():
    """Read only the current OpenMIB pointers and verified game inputs, never its player or saves."""
    base = (Path(os.environ['LOCALAPPDATA']) / 'OpenMIB' if WINDOWS else
            Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'openmib')
    found = {}
    for ed in EDITIONS:
        try:
            folder = absolute(base / ed)
            current = plain(folder / 'current.json')
            if current.stat().st_size > 4096:
                continue
            key = json.loads(current.read_bytes())['current']
            if isinstance(key, str) and re.fullmatch(r'[0-9]{16,21}', key):
                path = folder / key / 'game'
                if media.folder(path) == ed:
                    found[ed] = path
        except (OSError, ValueError, TypeError, KeyError):
            pass
    return found


def write_json(path, data):
    path = absolute(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.write-') as tmp:
        pending = Path(tmp) / 'record'
        pending.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        pending.replace(path)


def read_json(path):
    path = absolute(path)
    require(path.is_file() and path.stat().st_size <= 65536, f'Invalid launcher data in {path.name}.')
    record = json.loads(path.read_bytes())
    require(isinstance(record, dict), f'Invalid launcher data in {path.name}.')
    return record


def profile_path(home, ed):
    return private(home) / 'profiles' / (edition_key(ed) + '.json')


def profile(home, ed):
    path = profile_path(home, ed)
    if not path.exists():
        return None
    p = read_json(path)
    require(p.get('version') == 1 and p.get('edition') == ed and
            all(isinstance(p.get(k), str) and Path(p[k]).is_absolute()
                for k in ('game', 'player', 'cd')) and isinstance(p.get('files'), dict),
            'Invalid player profile. Choose Setup to register the player again.')
    return p


def load_options(home, ed):
    path = private(home) / 'settings' / (edition_key(ed) + '.json')
    if not path.exists():
        return Options()
    try:
        return Options(**read_json(path))
    except (TypeError, ValueError) as exc:
        raise ValueError('Invalid preferences. Save your settings again.') from exc


def save_options(home, ed, opts):
    require(isinstance(opts, Options), 'Invalid preferences.')
    write_json(private(home) / 'settings' / (edition_key(ed) + '.json'), asdict(opts))


def remember(home, ed):
    write_json(private(home) / 'selection.json', {'edition': edition_key(ed)})


def last_edition(home):
    try:
        return edition_key(read_json(private(home) / 'selection.json').get('edition'))
    except (ValueError, OSError, TypeError):
        return None


@contextmanager
def lock(home):
    """The OS releases the lock on exit, even after an interrupted build."""
    home = private(home)
    home.mkdir(parents=True, exist_ok=True)
    path = absolute(home / 'player.lock')
    with path.open('a+b') as f:
        try:
            f.seek(0)
            if WINDOWS:
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('A setup or game is already running. Close it before trying again.') from exc
        try:
            yield
        finally:
            if WINDOWS:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


def validate_player(exe, ed):
    """Sanity check, not code signing. External players must be built by the user."""
    exe = absolute(exe)
    msg = f'Choose your own x64 {PLAYER} built for {EDITIONS[edition_key(ed)]} 1.00.'
    require(exe.name.lower() == PLAYER and exe.is_file() and os.access(exe, os.X_OK)
            and 4096 < exe.stat().st_size < 1024**3, msg)
    expected = next(k for k, v in media.KNOWN.items() if v['default_asset_language'] == ed)
    with exe.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if WINDOWS:
            offset = int.from_bytes(data[60:64], 'little')
            require(data[:2] == b'MZ' and data[offset:offset + 6] == b'PE\0\0\x64\x86', msg)
        else:
            require(data[:6] == b'\x7fELF\x02\x01' and data[18:20] == b'\x3e\0', msg)
        require(data.find(expected.encode('ascii')) >= 0 and data.find(b'--save-dir') >= 0, msg)


def player_files(exe):
    files = [exe]
    if WINDOWS:
        for prefix in ('SDL2', 'SDL2_ttf', 'avcodec-', 'avformat-', 'avutil-', 'swresample-', 'swscale-'):
            files.extend(exe.parent.glob(prefix + ('*' if prefix.endswith('-') else '') + '.dll'))
    return {file.name: digest(file) for file in files}


def command(home, p, opts, *, overlay=None):
    ed = edition_key(p['edition'])
    saves = overlay if overlay is not None else private(home) / 'saves' / ed
    argv = [p['player'], '--game-dir', p['game'], '--cd-dir', p['cd'], '--save-dir', str(saves),
            '--lang', opts.lang, '--scale', str(opts.scale), '--scale-mode', opts.mode,
            '--aspect', opts.aspect, '--bars', opts.bars, '--gamepad' if opts.gamepad else '--no-gamepad']
    if opts.fullscreen:
        argv.append('--fullscreen')
    if not opts.movies:
        argv.append('--skip-movies')
    require(all(len(s.encode('utf-8')) < 1000 for s in argv), 'Please use a shorter file path.')
    return argv


def verify(home, ed):
    p = profile(home, ed)
    require(p, 'Choose Setup to prepare this edition.')
    require(media.folder(p['game']) == ed, 'Game files changed. Run setup again.')
    if p['game'] != p['cd']:
        media.movie_root(p['cd'])
    exe = absolute(p['player'])
    validate_player(exe, ed)
    require(player_files(exe) == p['files'], 'The player or its libraries changed. Run setup again.')
    return p


def log_file(home, ed, action):
    folder = absolute(private(home) / 'logs')
    folder.mkdir(parents=True, exist_ok=True)
    path = absolute(folder / f'{edition_key(ed)}-{action}.log')
    require(not path.exists() or path.stat().st_nlink == 1, 'Choose a private log directory.')
    return path


def make_saves(folder):
    target = absolute(folder / 'SAVES')
    target.mkdir(parents=True, exist_ok=True)
    for item in folder.iterdir():
        plain(item)
    for item in target.iterdir():
        plain(item)


def run(args, env, log, timeout=None):
    result = subprocess.run(args, cwd=Path(args[0]).parent, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=subprocess.STDOUT, creationflags=builder.HIDE,
                            env=env, timeout=timeout)
    require(result.returncode == 0, f'Player exited with code {result.returncode}. See the log.')


def smoke(home, p, log):
    """Prove the menu renders and responds, using a throw-away overlay and muted drivers."""
    with tempfile.TemporaryDirectory(dir=home, prefix='check-') as tmp:
        work = Path(tmp)
        saves, caps = work / 'save', work / 'frames'
        make_saves(saves)
        caps.mkdir()
        script = work / 'menu.script'
        script.write_text('1.0 snap ready\n1.5 click 140 270\n2.5 snap options\n3.0 quit\n',
                          encoding='ascii')
        args = command(home, p, Options(movies=False, gamepad=False), overlay=saves)
        args += ['--headless', '--script', str(script), '--capture-dir', str(caps), '--max-sec', '35']
        env = builder.environment()
        env.update(SDL_VIDEODRIVER='dummy', SDL_AUDIODRIVER='dummy', SDL_RENDER_DRIVER='software')
        log.flush()
        with (work / 'menu.log').open('w+b') as out:
            try:
                run(args, env, out, timeout=65)
            finally:
                out.seek(0)
                text = out.read().decode('utf-8', 'replace')
                print(text, file=log, flush=True)
        require('Script completed' in text and 'Writable save/config overlay:' in text
                and 'RWDL8D21(unres=0) RWL21(unres=0) MiB(unres=0)' in text and 'FATAL' not in text,
                'Menu check failed. See the log for details.')
        frames = []
        for name in ('ready', 'options'):
            data = (caps / (name + '.ppm')).read_bytes()
            header = b'P6\n640 480\n255\n'
            pixels = data[len(header):]
            require(data.startswith(header) and len(pixels) == 640 * 480 * 3
                    and max(pixels) - min(pixels) >= 128, f'Invalid {name} screen.')
            frames.append(pixels[::53])
        require(sum(a != b for a, b in zip(*frames)) > len(frames[0]) // 40,
                'The player did not respond to the Options click. See the log.')


def install(home, source, player=None, movies=None, cache=None, online=False,
            progress=lambda text, fraction: None, edition=None):
    """Verify the input, stage privately, then atomically publish one tested profile."""
    source, home = absolute(source), private(home)
    independent(home, source)
    cd = media.movie_root(movies) if movies else None
    if cd:
        independent(home, cd)
    if player:
        player = absolute(player)
    if cache and not player:
        cache = builder.caches(cache)
        for path in cache:
            independent(path, source)
            if cd:
                independent(path, cd)
    progress('Identifying the game', 0)
    ed = media.folder(source) if source.is_dir() else None
    if ed and edition:
        require(ed == edition, f'This folder is {EDITIONS[ed]}. Select the matching edition.')
    with lock(home):
        versions = absolute(home / 'versions')
        versions.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=versions, prefix='.setup-') as tmp:
            pending = Path(tmp) / 'files'
            pending.mkdir()
            game = source
            if not ed:
                game = pending / 'game'
                with media.disc(source, tmp) as table:
                    ed = media.identify(table)[0]
                    require(edition is None or ed == edition,
                            f'This disc is {EDITIONS[ed]}. Select the matching edition.')
                    media.extract(table, game, lambda t, f: progress(t, .15 * f))
            with log_file(home, ed, 'setup').open('w', encoding='utf-8') as log:
                def step(text, fraction):
                    progress(text, .15 + .79 * fraction)

                exe = player or builder.build(game, ed, pending / 'player',
                                              cache or home / 'downloads', online, log, step)
                progress('Checking the x64 player', .95)
                validate_player(exe, ed)
                p = dict(version=1, edition=ed, player=str(exe), game=str(game),
                         cd=str(cd or game), files=player_files(exe))
                progress('Testing the main menu and Options', .97)
                smoke(home, p, log)
            if any(pending.iterdir()):
                base = versions / (ed + '-' + uuid.uuid4().hex[:12])
                pending.rename(base)
                for name in ('player', 'game', 'cd'):
                    path = Path(p[name])
                    if path.is_relative_to(pending):
                        p[name] = str(base / path.relative_to(pending))
            write_json(profile_path(home, ed), p)
            progress('Ready to play', 1)
            return p


def play(home, ed, opts, test=False):
    home = private(home)
    with lock(home):
        p = verify(home, ed)
        with log_file(home, ed, 'test' if test else 'play').open('w', encoding='utf-8') as log:
            if test:
                smoke(home, p, log)
            else:
                saves = home / 'saves' / ed
                make_saves(saves)
                run(command(home, p, opts), builder.environment(), log)
