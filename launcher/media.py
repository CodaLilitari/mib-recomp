"""Read-only edition checks and a local disc reader adapted from our OpenMIB setup."""
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
from typing import Callable
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
RECIPE = json.loads((ROOT / 'data/launcher.json').read_bytes())
RECIPES = RECIPE['editions']
KNOWN = json.loads((ROOT / 'data/known-builds.json').read_bytes())
CORE = ('RWL21.DLL', 'RWDL8D21.DLL')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def plain(path):
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and
            not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            f'Use an ordinary file or folder instead of a link. {path}')
    return path


def absolute(path):
    path = Path(os.path.abspath(Path(path).expanduser()))
    for p in (*reversed(path.parents), path):
        if p.is_symlink() or p.exists():
            plain(p)
    return path


def digest(path):
    check = hashlib.sha256()
    with plain(path).open('rb') as stream:
        while chunk := stream.read(1024 * 1024):
            check.update(chunk)
    return check.hexdigest()


def child(parent, name, optional=False):
    items = [x for x in parent.iterdir() if x.name.casefold() == name.casefold()]
    if not items and optional:
        return None
    require(len(items) == 1, f'Expected one {name} in {parent}. Choose the main game folder.')
    return plain(items[0])


def folder(game):
    """Fingerprint an installation in place. User INI files and saves need not be pristine."""
    game = absolute(game)
    require(game.is_dir(), f'Game folder not found. {game}')
    exe = child(game, 'MIB.exe')
    require(exe.is_file() and exe.stat().st_size <= 1024 * 1024, 'Invalid MIB.exe')
    known = KNOWN.get(digest(exe))
    require(known, 'Choose the UK English or Italian 1.00 PC release. This file is not recognized.')
    for name in CORE:
        info = known['companion_dlls'][name]
        file = child(game, name, optional=True)
        if not file:
            for sub in ('Program DLLs', 'Shared DLLs'):
                directory = child(game, sub, optional=True)
                if directory and directory.is_dir():
                    file = child(directory, name, optional=True)
                    if file:
                        break
        require(file and file.is_file() and file.stat().st_size == info['size'] and
                digest(file) == info['sha256'], f'Missing or incorrect {name}. Select the complete game.')
    data = child(game, 'Data')
    require(data.is_dir(), 'Missing Data folder.')
    for p in (child(game, 'MIB.bin'), child(data, '9000.bin')):
        require(p.is_file() and p.stat().st_size > 0, f'Missing or empty {p.name}.')
    for label in ('Audio', 'Art'):
        p = child(game, label)
        require(p.is_dir() and any(p.iterdir()), f'The {label} directory is empty.')
    return known['default_asset_language']


def movie_root(path):
    path = absolute(path)
    require(path.is_dir(), 'Select a disc folder containing Movies.')
    root = path.parent if path.name.lower() == 'movies' else path
    movies = child(root, 'Movies')
    require(movies.is_dir() and any(p.suffix.lower() == '.avi' and plain(p).is_file()
                                    for p in movies.iterdir()), 'No AVI files in Movies.')
    return root


def key_for(relative):
    require(relative.isascii() and 0 < len(relative) < 240 and '..' not in relative and
            all(re.fullmatch(r'[a-z0-9_][a-z0-9_.~-]*', part) and not part.endswith('.')
                for part in relative.split('/')), f'Invalid disc path {relative!r}')


ROOT_FILES = {'mib.exe', 'mib.ini', 'mib.bin', 'mib.pal'}
DRIVERS = {'rwl21.dll', 'rwdl8d21.dll'}
DRIVER_DIRS = {r['drivers'].lower() for r in RECIPES.values()}
TYPES = {'data': {'.mib', '.bin'}, 'art': {'.bmp', '.cea', '.cem', '.rwh', '.rwv', '.rwx'},
         'audio': {'.wav'}, 'movies': {'.avi'}}
IMAGES = {'.iso', '.bin', '.img'}
MAX_IMAGE = 900 * 1024 * 1024
MAX_ASSET = 32 * 1024 * 1024
MAX_FILES = 5200
BLOCK = 2048


@dataclass(frozen=True)
class File:
    size: int
    read: Callable[[], bytes]


def selected(path):
    """Only PC runtime inputs. Never copy the setup program or auxiliary development files."""
    root, sep, name = path.lower().partition('/')
    if not sep:
        return root in ROOT_FILES | DRIVERS
    if root in DRIVER_DIRS:
        return name in DRIVERS
    return root in TYPES and Path(name).suffix in TYPES[root]


def wanted_folder(path):
    root = path.lower().split('/')[0]
    return root in TYPES or path.lower() in DRIVER_DIRS


def record(table, name, item):
    if not selected(name):
        return
    key = name.lower()
    root, sep, rest = key.partition('/')
    if root in DRIVER_DIRS:
        key_for(rest)
    else:
        key_for(key)
    require(not any(re.fullmatch(r'(?:aux|con|nul|prn|com[0-9]|lpt[0-9])(?:\..*)?', component)
                    for component in key.split('/')), 'Unsupported device name in disc path')
    require(key not in table, f'Duplicate disc path {key}')
    require(len(table) < MAX_FILES and 0 < item.size <= MAX_ASSET, 'Unsupported file count or size')
    table[key] = item


class Joliet:
    """Read the contiguous extents used by these discs. No writes, OS mounts or shell tools."""

    def __init__(self, stream):
        self.stream = stream
        size = stream.seek(0, os.SEEK_END)
        require(20 * BLOCK <= size <= MAX_IMAGE, 'Unexpected CD image size')
        stream.seek(0)
        header = stream.read(20 * 2352)
        formats = [(stride, skip) for stride, skip in ((2048, 0), (2352, 16), (2352, 24))
                   if size % stride == 0 and
                   header[16*stride+skip:16*stride+skip+7] == b'\1CD001\1']
        require(len(formats) == 1, 'Expected an ISO or raw 2352-byte sector CD image')
        self.stride, self.skip = formats[0]
        self.blocks = size // self.stride
        self.seen = set()
        for block in range(16, min(self.blocks, 48)):
            desc = self.get(block, BLOCK)
            require(desc[1:7] == b'CD001\1', 'Unexpected volume descriptor')
            if desc[0] == 255:
                break
            if desc[0] == 2 and desc[88:91] in (b'%/@', b'%/C', b'%/E'):
                count = self.number(desc, 80, 4)
                require(18 < count <= self.blocks and self.number(desc, 128, 2) == BLOCK,
                        'Unsupported CD geometry')
                self.blocks = count
                self.root = self.extent(desc[156:190])
                return
        raise ValueError('Missing Joliet directory. Use the original PC disc or an intact copy of its files.')

    @staticmethod
    def number(data, pos, n):
        value = int.from_bytes(data[pos:pos+n], 'little')
        require(value == int.from_bytes(data[pos+n:pos+2*n], 'big'), 'Conflicting CD length fields')
        return value

    def extent(self, data):
        require(len(data) >= 34 and data[0] == len(data) and not data[1] and
                not (data[25] & 0x80) and not data[26] and not data[27],
                'Unsupported CD extent')
        sector, size = (self.number(data, i, 4) for i in (2, 10))
        require(sector < self.blocks and size <= (self.blocks-sector) * BLOCK, 'CD extent outside image')
        return sector, size

    def get(self, sector, size):
        count = (size + BLOCK - 1) // BLOCK
        require(0 <= sector and 0 < size <= MAX_ASSET and sector+count <= self.blocks,
                'CD read outside volume')
        self.stream.seek(sector * self.stride)
        data = self.stream.read(count * self.stride)
        require(len(data) == count * self.stride, 'Incomplete CD image')
        if not self.skip:
            return data[:size]
        view = memoryview(data)
        return b''.join(view[i+self.skip:i+self.skip+BLOCK]
                        for i in range(0, len(view), self.stride))[:size]

    def collect(self):
        table = {}

        def visit(start, length, prefix, depth):
            require(depth <= 4 and len(self.seen) < 128 and start not in self.seen and
                    0 < length <= 2**21, 'Invalid CD directory tree')
            self.seen.add(start)
            data = self.get(start, length)
            pos = 0
            while pos < length:
                n = data[pos]
                if n == 0:
                    pos += BLOCK - pos % BLOCK
                    continue
                require(34 <= n <= min(length-pos, BLOCK-pos % BLOCK), 'Invalid directory record length')
                entry = data[pos:pos+n]
                pos += n
                m = entry[32]
                require(0 < m <= n-33, 'Truncated disc filename')
                if m == 1 and entry[33] in (0, 1):
                    continue
                name = entry[33:33+m].decode('utf-16-be').removesuffix(';1')
                require(name not in ('', '.', '..') and not any(c in name for c in '/\\:\0'),
                        'Invalid CD filename')
                path = prefix + name
                if entry[25] & 2:
                    if wanted_folder(path):
                        visit(*self.extent(entry), path + '/', depth + 1)
                elif selected(path):
                    start_at, size = self.extent(entry)
                    record(table, path, File(size, lambda a=start_at, b=size: self.get(a, b)))
        visit(*self.root, '', 0)
        return table


def cue_image(cue):
    """Accept a single local data track at sector zero, never an arbitrary path."""
    require(cue.stat().st_size <= 65536, 'Unexpected CUE size')
    lines = [line.strip() for line in cue.read_text(encoding='utf-8-sig').splitlines()
             if line.strip() and not line.lstrip().upper().startswith('REM ')]
    require(len(lines) == 3 and re.fullmatch(r'TRACK\s+01\s+MODE(?:1/(?:2048|2352)|2/2352)', lines[1], re.I)
            and re.fullmatch(r'INDEX\s+01\s+00:00:00', lines[2], re.I),
            'Select a single data track beginning at 00:00:00, or choose the raw image directly.')
    match = re.fullmatch(r'FILE\s+(?:"([^"]+)"|(\S+))\s+BINARY', lines[0], re.I)
    require(match, 'Invalid CUE file record')
    name = match[1] or match[2]
    require(not any(c in name for c in '/\\:\0') and Path(name).suffix.lower() in IMAGES,
            'Place the matching image next to the CUE.')
    return plain(cue.with_name(name))


@contextmanager
def disc(source, temporary=None):
    source = plain(absolute(source))
    require(source.is_file(), 'Select a game disc root or a supported image.')
    if source.suffix.lower() == '.cue':
        source = cue_image(source)
    if source.suffix.lower() == '.zip':
        require(source.stat().st_size <= MAX_IMAGE, 'Unexpected ZIP size')
        with ZipFile(source) as archive, tempfile.TemporaryFile(dir=temporary) as image:
            members = [m for m in archive.infolist() if not m.is_dir() and
                       Path(m.filename).suffix.lower() in IMAGES and 20*BLOCK <= m.file_size <= MAX_IMAGE]
            require(len(members) == 1, 'Choose a ZIP with one ISO, IMG or BIN inside.')
            require(shutil.disk_usage(temporary or tempfile.gettempdir()).free > members[0].file_size,
                    'Not enough space to read the ZIP. Choose the original image instead.')
            with archive.open(members[0]) as packed:
                shutil.copyfileobj(packed, image, 1024 * 1024)
            require(image.tell() == members[0].file_size, 'Incomplete ZIP member')
            yield Joliet(image).collect()
    else:
        require(source.suffix.lower() in IMAGES, 'Choose ISO, IMG, BIN, CUE, ZIP or a folder.')
        with source.open('rb') as image:
            yield Joliet(image).collect()


def installed_name(key):
    # Preserve the reference's top-level names even on a case-sensitive host.
    if '/' in key:
        first, rest = key.split('/', 1)
        return first.capitalize() + '/' + rest
    return {'mib.exe': 'MiB.exe', 'mib.pal': 'MiB.pal', 'mib.bin': 'MiB.bin', 'mib.ini': 'MiB.ini'}.get(
        key, key.upper())


def identify(table):
    require('mib.exe' in table, 'Missing MiB.exe. Select the root of the PC disc.')
    digest = hashlib.sha256(table['mib.exe'].read()).hexdigest()
    require(digest in KNOWN, 'Select the UK English or Italian 1.00 PC release.')
    ed = KNOWN[digest]['default_asset_language']
    files = {k: v for k, v in table.items() if k.split('/')[0] not in DRIVER_DIRS}
    for name in DRIVERS:
        official = RECIPES[ed]['drivers'].lower() + '/' + name
        if official in table:
            files[name] = table[official]
        require(name in files, f'Missing {name}. Select the complete PC disc.')
    for group, expected in RECIPES[ed]['groups'].items():
        sizes = [f.size for k, f in files.items() if section(k) == group]
        require((len(sizes), sum(sizes)) == (expected['count'], expected['size']),
                f'The {group} files do not match the {RECIPES[ed]["title"]} disc.')
    return ed, files


def section(key):
    return key.partition('/')[0] if '/' in key else 'base'


def inspect(source, temporary=None):
    source = absolute(source)
    if source.is_dir():
        return folder(source)
    with disc(source, temporary) as table:
        return identify(table)[0]


def extract(table, output, progress):
    """Call only with a new staging directory. Publish after every group matches."""
    ed, files = identify(table)
    output.mkdir()
    total = sum(f.size for f in files.values())
    require(shutil.disk_usage(output).free > total, 'Not enough space to import this disc.')
    done = 0
    for group, expected in RECIPES[ed]['groups'].items():
        sha = hashlib.sha256()
        for key, entry in sorted(files.items()):
            if section(key) != group:
                continue
            data = entry.read()
            require(len(data) == entry.size, 'Incomplete disc data.')
            sha.update((key + '\0' + hashlib.sha256(data).hexdigest() + '\n').encode('ascii'))
            dest = output / installed_name(key)
            dest.parent.mkdir(exist_ok=True, parents=True)
            with dest.open('xb') as f:
                f.write(data)
            done += len(data)
            progress('Importing ' + group, done / total)
        require(sha.hexdigest() == expected['sha256'], f'The {group} files differ from this edition.')
    require(folder(output) == ed, 'Edition changed during import.')
    return ed
