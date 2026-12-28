"""Build the existing x64 player outside the checkout, using a verified private toolchain."""
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from zipfile import ZipFile

from .media import ROOT, RECIPE, absolute, digest, plain, require

HIDE = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
WINDOWS = sys.platform == 'win32'
PACKAGES = RECIPE['packages']
PLAYER = 'mib-recomp.exe' if WINDOWS else 'mib-recomp'
BASELINE = json.loads((ROOT / 'data/baseline.json').read_bytes())
PIN = json.loads((ROOT / 'data/toolkit.json').read_bytes())['commit']


def payload():
    """Only authored sources, recipes and attribution. Never collect checkout directories."""
    return (
        'LICENSE', 'LICENSE-ADDENDUM.md', 'LICENSE-MIT', 'NOTICE',
        'data/launcher.json', 'data/known-builds.json', 'data/baseline.json', 'data/toolkit.json',
        'CMakeLists.txt', 'cmake/mingw.cmake', 'cmake/utf8.rc', 'cmake/utf8.manifest',
        'tools/catalog.py', 'run_lift.py',
        'src/runtime/mib_avi.c', 'src/runtime/mib_avi.h',
        'src/runtime/mib_host.c', 'src/runtime/mib_identity.h',
    )


def check_payload():
    for name in payload():
        require(plain(ROOT / name).is_file(), f'Launcher is missing {name}.')
    require(PACKAGES['pcrecomp']['url'].endswith('/' + PIN) and
            BASELINE['pcrecomp_commit'] == PIN, 'The toolkit and baseline revisions differ.')


def tools():
    return PACKAGES if WINDOWS else {'pcrecomp': PACKAGES['pcrecomp']}


def caches(paths):
    return tuple(absolute(p) for p in (paths if isinstance(paths, (list, tuple)) else [paths]))


def locate(spec, paths):
    # Existing archives may be spread across several offline caches.
    return next((p for p in paths if (p / spec['file']).is_file()), paths[0])


def missing(cache):
    paths = caches(cache)
    return sum(row['size'] for row in tools().values() if not (locate(row, paths) / row['file']).is_file())


def obtain(spec, cache, online, progress=lambda n: None):
    """Resolve a pinned dependency. Never send game data or user-supplied locations."""
    name, size = spec['file'], spec['size']
    require(name and Path(name).name == name and ':' not in name, 'Invalid dependency filename.')
    target = cache / name

    def verify(file):
        require(plain(file).is_file() and file.stat().st_size == size and
                digest(file) == spec['sha256'],
                f'{name} failed verification. Move the bad download aside and try again.')

    if target.exists():
        verify(target)
        return target
    require(online, f'{name} is missing. Allow downloads or choose a complete tools cache.')
    url = spec['url']
    require(url.startswith('https://'), 'Expected an HTTPS download.')
    with tempfile.TemporaryDirectory(dir=cache, prefix='.download-') as tmp:
        pending = Path(tmp) / 'part'
        with urllib.request.urlopen(url, timeout=60) as stream, pending.open('xb') as out:
            require(stream.url.startswith('https://'), 'Insecure download redirect.')
            while part := stream.read(1024 * 1024):
                require(out.tell() + len(part) <= size, f'{name} exceeds its expected size.')
                out.write(part)
                progress(out.tell() / size)
        verify(pending)
        pending.replace(target)
    return target


def member_path(key, name):
    if key in ('capstone', 'pefile'):
        return 'python/Lib/site-packages/' + name
    path = name.partition('/')[2]
    if key == 'pcrecomp':
        if path.startswith(('tools/', 'runtime/', 'cmake/', 'LICENSES/')) or path in ('NOTICE', 'LICENSE'):
            return key + '/' + path
    elif key in ('sdl', 'fonts', 'ffmpeg'):
        path = path.removeprefix('x86_64-w64-mingw32/')
        if (path.startswith(('include/', 'bin/', 'lib/')) and
                path.lower().endswith(('.dll', '.h', '.dll.a'))):
            return key + '/' + path
        if any(w in path.lower() for w in ('license', 'copying', 'notice')):
            return key + '/' + path
    return None


def unpack(key, archive, dest):
    if key in ('compiler', 'python'):
        # Only the two verified vendor archives. Treat the SFX as data.
        tar = Path(os.environ['SystemRoot']) / 'System32/tar.exe'
        members = []
        if key == 'compiler':
            # No C++, Fortran, debugger, editors, or 32-bit SDK.
            programs = 'gcc cc cpp as ld ar ranlib cmake ninja windres dlltool nm strip objdump objcopy'
            members = ['w64devkit/bin/' + name + '.exe' for name in programs.split()]
            members += ['w64devkit/libexec/gcc/x86_64-w64-mingw32/16.2.0/' + name + '.exe'
                        for name in ('cc1', 'collect2', 'lto-wrapper')]
            members += ['w64devkit/' + name for name in ('include', 'lib', 'share/cmake-4.5')]
        proc = subprocess.run([tar, '-xf', archive, '-C', dest, *members], cwd=dest, timeout=600,
                              creationflags=HIDE, stdin=subprocess.DEVNULL, capture_output=True)
        require(proc.returncode == 0, f'Cannot unpack {key}. ' +
                proc.stderr.decode('utf-8', 'replace')[-450:])
        return
    with ZipFile(archive) as package:
        for item in package.infolist():
            if item.is_dir():
                continue
            name = member_path(key, item.filename)
            if not name:
                continue
            require(not PurePosixPath(name).is_absolute() and '..' not in name.split('/') and
                    ':' not in name and '\\' not in name, 'Invalid tool archive path.')
            p = dest / name
            p.parent.mkdir(exist_ok=True, parents=True)
            with package.open(item) as data, p.open('xb') as out:
                shutil.copyfileobj(data, out)


def environment():
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(
        ('PYTHON', '_PYI_', 'MIB_', 'PCRECOMP', 'CMAKE_', 'GCC_', 'OPENMIB_', 'TCL_', 'TK_'))
        and k.upper() not in ('CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH', 'LIBRARY_PATH',
                              'COMPILER_PATH', 'CC', 'CFLAGS', 'LDFLAGS', 'MAKEFLAGS')}
    original = env.pop('LD_LIBRARY_PATH_ORIG', None)
    if getattr(sys, 'frozen', False):
        if original is None:
            env.pop('LD_LIBRARY_PATH', None)
        else:
            env['LD_LIBRARY_PATH'] = original
    env.update(PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', OPENBLAS_NUM_THREADS='1',
               OMP_NUM_THREADS='1')
    return env


def prepare(work, cache, online, progress):
    check_payload()
    require(WINDOWS or sys.platform.startswith('linux'), 'Choose a Windows or Linux x64 system.')
    if not WINDOWS:
        for name in ['cmake', 'ninja', 'pkg-config', 'cc']:
            require(shutil.which(name), f'Install {name} to build locally. See the launcher guide.')
        for package in ['capstone', 'pefile']:
            from importlib.util import find_spec
            require(find_spec(package), f'Install {package} for this Python interpreter first.')
    paths = caches(cache)
    cache = paths[0]
    if not cache.is_dir() and missing(paths):
        require(online, 'Choose a tools cache or allow the required downloads.')
        cache.mkdir(parents=True, exist_ok=True)
    required = (1450 if WINDOWS else 500) * 1024**2
    if cache.is_dir() and os.stat(cache).st_dev == os.stat(work).st_dev:
        required += missing(paths)
    require(shutil.disk_usage(work).free > required,
            f'Free at least {required // 1024**2 + 1} MiB on the setup drive.')
    sdk = work / 'sdk'
    sdk.mkdir()
    count = len(tools())
    for i, (key, spec) in enumerate(tools().items()):
        label = 'Preparing ' + key
        progress(label, (i / count) * 0.32)
        package = obtain(spec, locate(spec, paths), online,
                         lambda f: progress('Downloading ' + key, ((i + f * .75) / count) * .32))
        unpack(key, package, sdk)
    return sdk, sdk / 'pcrecomp'


def validate_summary(path, edition):
    result = json.loads(path.read_bytes())
    expected = {**BASELINE, **BASELINE['edition_overrides'].get(f'retail-{edition}-1.00', {})}
    require(result['build'] == f'retail-{edition}-1.00' and
            result['exe_sha256'] == expected['exe_sha256'] and
            result['modules'] == ['mib', 'rwl21', 'rwdl8d21'] and
            result['dispatch_entries'] == expected['dispatch_entries'] and
            result['compiled_units'] == expected['compiled_units'] and
            result['lift_errors'] == result['unimplemented_total'] == 0,
            'The local build did not match the verified edition. See the setup log.')


def build(game, edition, dest, cache, online, log, progress):
    """Use the same catalog, lift and CMake targets as a manual build."""
    dest.mkdir()
    with tempfile.TemporaryDirectory(prefix='work-', dir=dest.parent) as tmp:
        work = Path(tmp)
        sdk, toolkit = prepare(work, cache, online, progress)
        project, output = work / 'src', work / 'out'
        for name in payload():
            target = project / name
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, target)
        env = environment()
        env.update(PCRECOMP=str(toolkit), TMP=str(work), TEMP=str(work), TMPDIR=str(work))
        configure = ['-DCMAKE_BUILD_TYPE=Release', '-DPCRECOMP=' + env['PCRECOMP']]
        if WINDOWS:
            system = Path(os.environ['SystemRoot'])
            binaries = sdk / 'w64devkit/bin'
            env['PATH'] = os.pathsep.join(map(str, [binaries, system / 'System32', system]))
            python, cmake = sdk / 'python/python.exe', binaries / 'cmake.exe'
            configure += ['-DMIB_MEDIA_SDK=' + str(sdk), '-DCMAKE_OBJECT_PATH_MAX=220',
                          '-DCMAKE_C_COMPILER=' + str(binaries / 'gcc.exe'),
                          '-DCMAKE_MAKE_PROGRAM=' + str(binaries / 'ninja.exe')]
        else:
            python, cmake = sys.executable, shutil.which('cmake')

        def run(title, part, args, timeout=900):
            progress(title, part)
            print(title, file=log, flush=True)
            proc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=log,
                                  stderr=subprocess.STDOUT, cwd=project, env=env,
                                  timeout=timeout, creationflags=HIDE)
            require(proc.returncode == 0, f'{title} failed ({proc.returncode}). See the setup log.')

        for script, title, part in [('tools/catalog.py', 'Reading the game modules', .35),
                                    ('run_lift.py', 'Translating your edition', .51)]:
            run(title, part, [python, '-B', '-u', script, '--game-dir', game])
        validate_summary(project / 'work/lift_summary.json', edition)
        run('Configuring the x64 player', .66, [cmake, '-S', project, '-B', output, '-G', 'Ninja', *configure])
        run('Compiling the x64 player', .71, [cmake, '--build', output, '--parallel', '2'], 1800)
        progress('Finishing the player', .96)
        shutil.copy2(output / PLAYER, dest / PLAYER)
        if WINDOWS:
            for group in ('sdl', 'fonts', 'ffmpeg'):
                for dll in (sdk / group / 'bin').glob('*.dll'):
                    if not dll.name.lower().startswith(('avfilter-', 'avdevice-')):
                        shutil.copyfile(dll, dest / dll.name)
    return dest / PLAYER
