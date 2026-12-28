"""Package the game-free Windows x64 launcher. PyInstaller runs in a fresh external directory."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launcher import art, builder, core  # noqa: E402


def audit(exe):
    from PyInstaller.archive.readers import CArchiveReader

    bundle = CArchiveReader(str(exe))
    entries = {name.replace('\\', '/'): name for name in bundle.toc}
    for relative in builder.payload():
        if bundle.extract(entries[relative]) != (ROOT / relative).read_bytes():
            raise ValueError(f'Packaged file does not match source: {relative}')
    forbidden = ('.exe', '.bin', '.iso', '.cue', '.img', '.bmp', '.avi', '.wav', '.mib',
                 '.cea', '.cem', '.rwx', '.sht', 'rwl21.dll', 'rwdl8d21.dll')
    for path in entries:
        key = path.casefold()
        if (key.startswith(('game/', 'work/', 'src/recomp/', 'pcrecomp/'))
                or key.endswith(forbidden)
                or (key.endswith(('.c', '.h')) and path not in builder.payload())):
            raise ValueError(f'Unexpected entry in launcher: {path}')
    print(f'Inspected {len(entries)} bundle entries. Verified {len(builder.payload())} build inputs.')


def copy_notices(dist):
    from importlib.metadata import distribution

    package = distribution('pyinstaller')
    license_file = next(p for p in package.files if p.name == 'COPYING.txt' and '.dist-info' in str(p))
    for name, src in [('Python', Path(sys.base_prefix) / 'LICENSE.txt'),
                      ('Tk', Path(sys.base_prefix) / 'tcl/tk8.6/license.terms'),
                      ('PyInstaller', package.locate_file(license_file))]:
        shutil.copyfile(src, dist / f'{name}-License.txt')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path, help='New folder outside any Git checkout')
    args = parser.parse_args()
    if os.name != 'nt' or struct.calcsize('P') != 8:
        parser.error('Use 64-bit Windows Python.')
    target = core.private(args.output)
    if target.exists() or target.is_relative_to(ROOT):
        parser.error('Choose a new output folder outside the source directory.')
    builder.check_payload()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix='mib-package-') as name:
        temp = Path(name)
        icon = temp / 'orbit.ico'
        icon.write_bytes(art.ico())
        dist = temp / 'dist'
        args = [sys.executable, '-B', '-m', 'PyInstaller', '--windowed', '--onefile', '--noupx',
                '--name', 'MIB Recomp Launcher', '--icon', icon, '--log-level', 'WARN',
                '--specpath', temp, '--workpath', temp / 'build', '--distpath', dist,
                '--paths', ROOT, '--exclude-module', 'PIL', '--exclude-module', 'numpy']
        for relative in builder.payload():
            args += ['--add-data', f'{ROOT / relative}:{Path(relative).parent.as_posix()}']
        env = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(temp / 'pyinstaller'),
                   TMP=str(temp), TEMP=str(temp), PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([*args, ROOT / 'Play.pyw'], cwd=temp, check=True, timeout=600, env=env)
        launcher = dist / 'MIB Recomp Launcher.exe'
        audit(launcher)
        copy_notices(dist)
        for action in ('--check', '--check-ui'):
            subprocess.run([launcher, action], check=True, cwd=temp, timeout=60, env=env)
        sha = hashlib.sha256(launcher.read_bytes()).hexdigest()
        (dist / 'SHA256SUMS.txt').write_text(f'{sha}  {launcher.name}\n', encoding='ascii')
        for f in ('NOTICE', 'LICENSE', 'LICENSE-ADDENDUM.md', 'LICENSE-MIT'):
            shutil.copyfile(ROOT / f, dist / f)
        shutil.copyfile(ROOT / 'docs/launcher.md', dist / 'Launcher.md')
        dist.rename(target)
    print(f'{target / launcher.name}\nSHA-256 {sha}')


if __name__ == '__main__':
    main()
