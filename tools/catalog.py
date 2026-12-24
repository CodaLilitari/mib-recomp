#!/usr/bin/env python3
"""Build the function catalog for game/MiB.exe with pcrecomp's disasm32.

MiB.exe (MSVC 4.20, static LIBCMT, no RTTI) ships with an intact .reloc
section and 1,295 MSVC C++ EH unwind funclets. When .reloc is intact,
disasm32's built-in relocation-aware data scanner recovers every vtable
method and data-referenced code pointer while keeping EH funclets classified
as aliases (forcing them through --seed-functions turns EH funclets into
artificial starts and clamps enclosing functions early). For builds with
stripped relocations (or when --padded-seeds is passed), padded code pointers
in non-code sections are supplied as --seed-functions instead.

    python tools/catalog.py            # -> work/mib.functions.json
    python tools/catalog.py --force    # regenerate

The toolkit is ../pcrecomp (sp00nznet/pcrecomp, main), or $PCRECOMP.

Adapted from sp00nz's Hellbender project (LICENSE-MIT).
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PCR = os.environ.get('PCRECOMP', os.path.join(ROOT, '..', 'pcrecomp'))
WORK = os.path.join(ROOT, 'work')
NAME = 'mib'

# MSVC inter-function padding sequences and preceding ret instructions.
PADS = (
    b'\x8d\x49\x00',
    b'\x8d\xa4\x24\x00\x00\x00\x00',
    b'\x8d\x9b\x00\x00\x00\x00',
    b'\x8d\x64\x24\x00',
    b'\x8b\xc0',
    b'\xcc',
    b'\x90',
    b'\xc3',
)


def has_base_relocs(exe):
    """Return True if the PE image retains an intact base relocation directory."""
    import pefile

    pe = pefile.PE(exe, fast_load=True)
    pe.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_BASERELOC']]
    )
    return bool(getattr(pe, 'DIRECTORY_ENTRY_BASERELOC', None))


def padded_pointers(exe):
    """Code addresses in non-code sections starting right behind padding."""
    import pefile

    pe = pefile.PE(exe, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    img = pe.get_memory_mapped_image()
    code = [
        (base + s.VirtualAddress, base + s.VirtualAddress + s.Misc_VirtualSize)
        for s in pe.sections
        if s.Characteristics & 0x20000000
    ]
    in_code = lambda v: any(a <= v < b for a, b in code)  # noqa: E731
    out = set()
    for s in pe.sections:
        if s.Characteristics & 0x20000000:
            continue
        if s.Name.rstrip(b'\0') in (b'.reloc', b'.rsrc', b'.idata'):
            continue
        lo = s.VirtualAddress
        for o in range(lo, lo + min(s.SizeOfRawData, s.Misc_VirtualSize) - 3, 4):
            v = int.from_bytes(img[o:o + 4], 'little')
            off = v - base
            if in_code(v) and off >= 8 and img[off - 8:off].endswith(PADS):
                out.add(v)
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--exe', default=os.path.join(ROOT, 'game', 'MiB.exe'))
    ap.add_argument('--force', action='store_true', help='rebuild catalog even if it already exists')
    ap.add_argument('--padded-seeds', action='store_true',
                    help='force padded-pointer --seed-functions even when .reloc is intact')
    a = ap.parse_args(argv)

    disasm = os.path.join(PCR, 'tools', 'disasm', 'disasm32.py')
    if not os.path.exists(disasm):
        sys.exit('no pcrecomp at %s (clone it beside this folder, or set PCRECOMP)' % PCR)
    if not os.path.exists(a.exe):
        sys.exit('no %s: copy your own game folder to game/ (docs/building.md)' % a.exe)

    cat = os.path.join(WORK, NAME + '.functions.json')
    if os.path.exists(cat) and not a.force:
        print('catalog already exists at %s (--force to regenerate)' % cat)
        return 0

    os.makedirs(WORK, exist_ok=True)
    logp = os.path.join(WORK, NAME + '.catalog.log')
    cmd = [sys.executable, disasm, a.exe, '-o', cat]
    if a.padded_seeds or not has_base_relocs(a.exe):
        seeds = os.path.join(WORK, NAME + '.seeds.json')
        found = padded_pointers(a.exe)
        with open(seeds, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(found, f)
        print('%d padded-pointer seeds from data sections' % len(found))
        cmd.extend(['--seed-functions', seeds])
    else:
        print('intact .reloc detected; using disasm32 native relocation-aware scan')

    with open(logp, 'w', encoding='utf-8') as log:
        rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT).returncode
    if rc:
        print('disasm32 failed (rc=%d), see %s' % (rc, logp))
        return 1

    with open(logp, encoding='utf-8', errors='replace') as log:
        for line in log:
            if any(k in line for k in ('Functions:', 'Instructions:', 'Byte coverage:', 'C++ EH stubs')):
                print(line.strip())
    return 0


if __name__ == '__main__':
    sys.exit(main())
