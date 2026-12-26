#!/usr/bin/env python3
"""Rebase and catalog MiB.exe + RenderWare 2.1 DLLs with pcrecomp's disasm32.

Fixed virtual address layout (matching src/runtime/ multi-module host):
  - mib:      MiB.exe       @ 0x00400000  (native .reloc-aware scan; preserves 1,295 C++ EH funclets)
  - rwl21:    RWL21.DLL     @ 0x10400000  (rebased via pcrecomp tools/pe/rebase.py; exports + padded seeds)
  - rwdl8d21: RWDL8D21.DLL  @ 0x11000000  (rebased via pcrecomp tools/pe/rebase.py; exports + padded seeds)

    python tools/catalog.py --game-dir game            # all 3 modules -> work/
    python tools/catalog.py --game-dir game --exe-only # MiB.exe only
    python tools/catalog.py --force                    # regenerate catalogs

The toolkit is ../pcrecomp (sp00nznet/pcrecomp, main), or $PCRECOMP.

Adapted from sp00nz's Hellbender project (LICENSE-MIT).
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PCR = os.environ.get('PCRECOMP', os.path.join(ROOT, '..', 'pcrecomp'))
WORK = os.path.join(ROOT, 'work')
REBASED = os.path.join(WORK, 'rebased')

EXE_CANDIDATES = ('MiB.exe', 'MIBDEMO.EXE')
DLL_SUBDIRS = ('program dlls', 'shared dlls')

MODULES = (
    {'id': 'mib', 'file': 'MiB.exe', 'base': 0x00400000, 'use_seeds': False},
    {'id': 'rwl21', 'file': 'RWL21.DLL', 'base': 0x10400000, 'use_seeds': True},
    {'id': 'rwdl8d21', 'file': 'RWDL8D21.DLL', 'base': 0x11000000, 'use_seeds': True},
)
MODULE_BY_ID = {m['id']: m for m in MODULES}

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


def find_in_dir_ci(directory, filename):
    """Find a file inside directory case-insensitively, or return None."""
    if not os.path.isdir(directory):
        return None
    want = filename.lower()
    for entry in os.listdir(directory):
        if entry.lower() == want:
            full = os.path.join(directory, entry)
            if os.path.isfile(full):
                return full
    return None


def find_exe_file(game_dir, exe_override=None):
    """Locate MiB.exe or MIBDEMO.EXE inside game_dir (case-insensitive)."""
    if exe_override:
        return exe_override if os.path.isfile(exe_override) else None
    for cand in EXE_CANDIDATES:
        hit = find_in_dir_ci(game_dir, cand)
        if hit:
            return hit
    return None


def find_module_file(game_dir, filename, exe_override=None):
    """Locate filename in game_dir, Program DLLs/, or Shared DLLs/ (case-insensitive)."""
    if filename.lower() == 'mib.exe':
        return find_exe_file(game_dir, exe_override=exe_override)
    hit = find_in_dir_ci(game_dir, filename)
    if hit:
        return hit
    if os.path.isdir(game_dir):
        for entry in sorted(os.listdir(game_dir)):
            if entry.lower() in DLL_SUBDIRS:
                sub = os.path.join(game_dir, entry)
                hit = find_in_dir_ci(sub, filename)
                if hit:
                    return hit
    return None


def select_modules(modules_arg, exe_only):
    """Return ordered list of module spec dicts from CLI flags."""
    if exe_only:
        return [MODULE_BY_ID['mib']]
    if not modules_arg or modules_arg.strip().lower() == 'all':
        return list(MODULES)
    chosen = []
    for tok in modules_arg.split(','):
        key = tok.strip().lower()
        if not key:
            continue
        if key not in MODULE_BY_ID:
            sys.exit('unknown module %r (expected mib, rwl21, rwdl8d21, or all)' % key)
        if MODULE_BY_ID[key] not in chosen:
            chosen.append(MODULE_BY_ID[key])
    if not chosen:
        sys.exit('no modules selected')
    return chosen


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def toolkit_commit(pcr):
    try:
        return subprocess.run(['git', '-C', pcr, 'rev-parse', 'HEAD'],
                              capture_output=True, text=True, check=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def catalog_tools():
    # Include scanner bytes for uncommitted changes and source archives without .git.
    return {'commit': toolkit_commit(PCR), 'driver': sha256_file(__file__),
            **{p: sha256_file(Path(PCR, 'tools', p)) for p in ('pe/rebase.py', 'disasm/disasm32.py')}}


def catalog_key(mod, digest, tools, padded):
    return {'sha256': digest, 'base': mod['base'], 'tools': tools, 'padded': padded}


def receipt_path(mod):
    return Path(WORK, mod['id'] + '.catalog-inputs.json')


def product_hashes(mod):
    return {'pe': sha256_file(Path(REBASED, mod['file'])),
            'catalog': sha256_file(Path(WORK, mod['id'] + '.functions.json'))}


def verified_catalog(mod, digest, tools, padded=None):
    """Accept either documented seed mode downstream, match the exact mode on reuse."""
    try:
        receipt = json.loads(receipt_path(mod).read_text(encoding='utf-8'))
        mode = receipt['inputs']['padded'] if padded is None else padded
        if type(mode) is bool and receipt['inputs'] == catalog_key(mod, digest, tools, mode):
            if receipt['outputs'] == product_hashes(mod):
                return receipt
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def generated_hashes(directory):
    root = Path(directory)
    return {p.relative_to(root).as_posix(): sha256_file(p)
            for p in sorted(root.rglob('*')) if p.suffix in ('.c', '.h') and p.is_file()}


def has_base_relocs(exe):
    """Return True if the PE image retains an intact base relocation directory."""
    import pefile

    pe = pefile.PE(exe, fast_load=True)
    pe.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_BASERELOC']]
    )
    ok = bool(getattr(pe, 'DIRECTORY_ENTRY_BASERELOC', None))
    pe.close()
    return ok


def export_and_padded_seeds(path, include_exports=True):
    """Code addresses from PE exports and padded code pointers in non-code sections."""
    import pefile

    pe = pefile.PE(path, fast_load=False)
    base = pe.OPTIONAL_HEADER.ImageBase
    img = pe.get_memory_mapped_image()
    code = [
        (base + s.VirtualAddress, base + s.VirtualAddress + s.Misc_VirtualSize)
        for s in pe.sections
        if s.Characteristics & 0x20000000
    ]
    in_code = lambda v: any(a <= v < b for a, b in code)  # noqa: E731
    out = set()

    if include_exports and hasattr(pe, 'DIRECTORY_ENTRY_EXPORT'):
        for sym in pe.DIRECTORY_ENTRY_EXPORT.symbols:
            if sym.address:
                v = base + sym.address
                if in_code(v):
                    out.add(v)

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

    pe.close()
    return sorted(out)


def rebase_module(src_path, dst_path, base):
    """Relocate src_path to fixed VA `base` and write to dst_path using pcrecomp rebase.py."""
    pe_tools = os.path.join(PCR, 'tools', 'pe')
    if pe_tools not in sys.path:
        sys.path.insert(0, pe_tools)
    from rebase import rebase  # noqa: E402

    data, size, linked = rebase(src_path, base)
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    with open(dst_path, 'wb') as f:
        f.write(data)
    return size, linked


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game-dir', default=None,
                    help='game install directory (default: $MIB_GAME_DIR, dirname(--exe), or ./game)')
    ap.add_argument('--exe', default=None, help='path to MiB.exe (overrides MiB.exe inside --game-dir)')
    ap.add_argument('--modules', default='all',
                    help='comma-separated modules to catalog: mib,rwl21,rwdl8d21 or all (default: all)')
    ap.add_argument('--exe-only', action='store_true', help='catalog MiB.exe only (shorthand for --modules mib)')
    ap.add_argument('--force', action='store_true', help='rebuild rebased PEs and catalogs even if present')
    ap.add_argument('--padded-seeds', action='store_true',
                    help='force padded-pointer --seed-functions on MiB.exe even when .reloc is intact')
    a = ap.parse_args(argv)

    disasm = os.path.join(PCR, 'tools', 'disasm', 'disasm32.py')
    if not os.path.exists(disasm):
        sys.exit('no pcrecomp at %s (clone it beside this folder, or set PCRECOMP)' % PCR)

    if a.game_dir:
        game_dir = os.path.abspath(a.game_dir)
    elif a.exe:
        game_dir = os.path.dirname(os.path.abspath(a.exe))
    else:
        game_dir = os.path.abspath(os.environ.get('MIB_GAME_DIR', os.path.join(ROOT, 'game')))

    selected = select_modules(a.modules, a.exe_only)
    os.makedirs(REBASED, exist_ok=True)
    layout_path = os.path.join(WORK, 'layout.json')
    layout = json.loads(Path(layout_path).read_text(encoding='utf-8')) if os.path.exists(layout_path) else {}
    tools = catalog_tools()

    for mod in selected:
        mid, fname, base = mod['id'], mod['file'], mod['base']
        src = find_module_file(game_dir, fname, exe_override=a.exe)
        if not src:
            sys.exit(
                'no %s found in %s (or Program DLLs / Shared DLLs): copy your own game folder to game/ (docs/building.md)'
                % (fname, game_dir)
            )

        rebased_pe = os.path.join(REBASED, fname)
        cat = os.path.join(WORK, mid + '.functions.json')
        logp = os.path.join(WORK, mid + '.catalog.log')

        digest = sha256_file(src)
        use_seeds = mod['use_seeds'] or (mid == 'mib' and (a.padded_seeds or not has_base_relocs(src)))
        layout[fname] = '0x%08X' % base
        if not a.force and verified_catalog(mod, digest, tools, use_seeds):
            print('[catalog] %s verified cache (%s)' % (mid, digest[:12]))
            continue

        # Invalidate before changing either product. An interrupted scan must never be reusable.
        receipt_path(mod).unlink(missing_ok=True)
        size, linked = rebase_module(src, rebased_pe, base)
        note = '' if base == linked else ' (linked 0x%08X)' % linked
        src_name = os.path.basename(src)
        alias = '' if src_name.lower() == fname.lower() else ' (from %s)' % src_name
        print('[rebase] %-14s 0x%08X-0x%08X%s%s' % (fname, base, base + size, note, alias))
        cmd = [sys.executable, disasm, rebased_pe, '-o', cat]
        if use_seeds:
            seeds = os.path.join(WORK, mid + '.seeds.json')
            found = export_and_padded_seeds(rebased_pe, include_exports=(mid != 'mib'))
            with open(seeds, 'w', encoding='utf-8', newline='\n') as f:
                json.dump(found, f)
            print('[catalog] %s: %d seeds (exports + padded data pointers)' % (mid, len(found)))
            cmd.extend(['--seed-functions', seeds])
        else:
            print('[catalog] %s: intact .reloc detected; using disasm32 native relocation-aware scan' % mid)

        with open(logp, 'w', encoding='utf-8') as log:
            rc = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT).returncode
        if rc:
            print('disasm32 failed for %s (rc=%d), see %s' % (mid, rc, logp))
            return 1

        if sha256_file(src) != digest:
            sys.exit('%s changed during cataloging, retry' % fname)
        receipt = {'inputs': catalog_key(mod, digest, tools, use_seeds), 'outputs': product_hashes(mod)}
        receipt_path(mod).write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
        with open(logp, encoding='utf-8', errors='replace') as log:
            for line in log:
                if any(k in line for k in ('Functions:', 'Instructions:', 'Byte coverage:', 'C++ EH stubs')):
                    print('  [%s] %s' % (mid, line.strip()))

    with open(layout_path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(layout, f, indent=2)
        f.write('\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
