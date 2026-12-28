#!/usr/bin/env python3
"""Lift MiB.exe + RenderWare 2.1 DLLs (work/*.functions.json) to C in src/recomp/gen/.

Default 3-module static lift matching src/runtime/ native Linux win32hle host:
  - mib:      MiB.exe       @ 0x00400000 -> src/recomp/gen/mib/
  - rwl21:    RWL21.DLL     @ 0x10400000 -> src/recomp/gen/rwl21/
  - rwdl8d21: RWDL8D21.DLL  @ 0x11000000 -> src/recomp/gen/rwdl8d21/

Emits unified src/recomp/gen/recomp_funcs.h and src/recomp/gen/recomp_dispatch.c
spanning all lifted modules, plus per-module work/<mod>.lift_stats.json and
work/lift_summary.json. Pass --exe-only (or --modules mib) for a single-EXE lift.

    python tools/catalog.py --game-dir game
    python run_lift.py --game-dir game

Use the revision in data/toolkit.json at ../pcrecomp or $PCRECOMP.

Adapted from sp00nz's Hellbender project (LICENSE-MIT).
"""
import argparse
import glob
import json
import os
import shutil
from pathlib import Path
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PCR = os.environ.get('PCRECOMP', os.path.join(HERE, '..', 'pcrecomp'))
DATA = os.path.join(HERE, 'data')
WORK = os.path.join(HERE, 'work')
REBASED = os.path.join(WORK, 'rebased')
OUT = os.path.join(HERE, 'src', 'recomp', 'gen')

sys.path.insert(0, os.path.join(HERE, 'tools'))
from catalog import (MODULES, catalog_tools, find_module_file, generated_hashes,  # noqa: E402
                     select_modules, sha256_file, verified_catalog)


def load_data(filename):
    with open(os.path.join(DATA, filename), encoding='utf-8') as f:
        return json.load(f)


def put(path, text):
    """Write only when changed, avoiding needless rebuilds of unchanged headers."""
    if not os.path.exists(path) or Path(path).read_bytes() != text.encode('utf-8'):
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)


def count_lines(paths):
    total = 0
    for p in paths:
        if os.path.exists(p):
            with open(p, encoding='utf-8', errors='replace') as f:
                total += sum(1 for _ in f)
    return total


def verify_critical_entries(selected_ids, entry_set, rebased_paths):
    """Assert required entrypoints, DllMains, _rwdev, and all 84 RWL21 ordinal exports exist."""
    import pefile

    missing = []
    if 'mib' in selected_ids:
        pe = pefile.PE(rebased_paths['mib'], fast_load=True)
        ep = pe.OPTIONAL_HEADER.ImageBase + pe.OPTIONAL_HEADER.AddressOfEntryPoint
        pe.close()
        if ep not in entry_set:
            missing.append('MiB.exe EntryPoint 0x%08X' % ep)

    if 'rwl21' in selected_ids:
        pe = pefile.PE(rebased_paths['rwl21'], fast_load=False)
        base = pe.OPTIONAL_HEADER.ImageBase
        ep = base + pe.OPTIONAL_HEADER.AddressOfEntryPoint
        if ep not in entry_set:
            missing.append('RWL21.DLL DllMain 0x%08X' % ep)
        exp_by_ord = {
            sym.ordinal: base + sym.address
            for sym in getattr(getattr(pe, 'DIRECTORY_ENTRY_EXPORT', None), 'symbols', ())
            if sym.address
        }
        pe.close()
        if 'mib' in selected_ids:
            mpe = pefile.PE(rebased_paths['mib'], fast_load=False)
            for desc in getattr(mpe, 'DIRECTORY_ENTRY_IMPORT', ()):
                if desc.dll.decode('ascii', 'replace').lower() == 'rwl21.dll':
                    for imp in desc.imports:
                        va = exp_by_ord.get(imp.ordinal)
                        if va is None or va not in entry_set:
                            missing.append('RWL21.DLL#%d (VA %s)' % (imp.ordinal, hex(va) if va else 'MISSING'))
            mpe.close()

    if 'rwdl8d21' in selected_ids:
        pe = pefile.PE(rebased_paths['rwdl8d21'], fast_load=False)
        base = pe.OPTIONAL_HEADER.ImageBase
        ep = base + pe.OPTIONAL_HEADER.AddressOfEntryPoint
        if ep not in entry_set:
            missing.append('RWDL8D21.DLL DllMain 0x%08X' % ep)
        rwdev = None
        for sym in getattr(getattr(pe, 'DIRECTORY_ENTRY_EXPORT', None), 'symbols', ()):
            if sym.name and sym.name.decode('ascii', 'replace') == '_rwdev':
                rwdev = base + sym.address
        pe.close()
        if rwdev is None or rwdev not in entry_set:
            missing.append('RWDL8D21.DLL!_rwdev (%s)' % (hex(rwdev) if rwdev else 'MISSING'))

    if missing:
        sys.exit('dispatch table missing required symbols:\n  ' + '\n  '.join(missing[:20]))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game-dir', default=None,
                    help='game install directory (default: $MIB_GAME_DIR, dirname(--exe), or ./game)')
    ap.add_argument('--exe', default=None, help='path to MiB.exe (overrides MiB.exe inside --game-dir)')
    ap.add_argument('--modules', default='all',
                    help='comma-separated modules to lift: mib,rwl21,rwdl8d21 or all (default: all)')
    ap.add_argument('--exe-only', action='store_true', help='lift MiB.exe only (shorthand for --modules mib)')
    ap.add_argument('--any-build', action='store_true',
                    help='lift binaries not listed in data/known-builds.json')
    ap.add_argument('--split', type=int, default=400, help='functions per generated .c chunk')
    a = ap.parse_args(argv)

    if not os.path.exists(os.path.join(PCR, 'tools', 'lift', 'drive32.py')):
        sys.exit(
            'pcrecomp not found at %s, or too old (no tools/lift/drive32.py):\n'
            '  git clone --branch integration https://github.com/CodaLilitari/pcrecomp %s\n'
            'Check out the commit in data/toolkit.json or point PCRECOMP at that checkout.' % (PCR, os.path.join(HERE, '..', 'pcrecomp'))
        )

    toolkit = load_data('toolkit.json')
    tools = catalog_tools()
    have = tools['commit']
    if have and have != toolkit['commit']:
        print('note: pcrecomp is at %s, while data/toolkit.json pins %s'
              % (have[:7], toolkit['commit'][:7]))

    if a.game_dir:
        game_dir = os.path.abspath(a.game_dir)
    elif a.exe:
        game_dir = os.path.dirname(os.path.abspath(a.exe))
    else:
        game_dir = os.path.abspath(os.environ.get('MIB_GAME_DIR', os.path.join(HERE, 'game')))

    selected = select_modules(a.modules, a.exe_only)
    selected_ids = [m['id'] for m in selected]
    known = load_data('known-builds.json')

    # Verify source binary hashes against data/known-builds.json.
    src_paths = {}
    src_hashes = {}
    for mod in selected:
        mid, fname = mod['id'], mod['file']
        src = find_module_file(game_dir, fname, exe_override=a.exe)
        if not src:
            sys.exit('no %s found in %s (or Program DLLs / Shared DLLs)' % (fname, game_dir))
        src_paths[mid] = src
        src_hashes[mid] = sha256_file(src)

    exe_path = src_paths.get('mib') or find_module_file(game_dir, 'MiB.exe', exe_override=a.exe)
    exe_name = os.path.basename(exe_path) if exe_path else 'MiB.exe'
    exe_digest = src_hashes.get('mib') or (sha256_file(exe_path) if exe_path else None)
    build = known.get(exe_digest) if exe_digest else None
    if build:
        print('build: %s (%s)' % (build['name'], build.get('edition', exe_digest[:12])))
    elif not a.any_build:
        sys.exit(
            '%s (SHA-256 %s) is not in data/known-builds.json (docs/editions.md).\n'
            'Run `python3 tools/fingerprint_build.py --game-dir %s` to inspect/contribute it,\n'
            'or pass --any-build to lift it anyway.' % (exe_name, exe_digest or 'missing', game_dir)
        )
    else:
        print('build: unknown %s (%s, continuing due to --any-build)' % (exe_name, (exe_digest or '?')[:12]))

    if build and not a.any_build:
        companions = build.get('companion_dlls', {})
        for mod in selected:
            if mod['id'] == 'mib':
                continue
            want = companions.get(mod['file'], {}).get('sha256')
            got = src_hashes[mod['id']]
            if want and got != want:
                sys.exit(
                    '%s (SHA-256 %s) does not match %s companion SHA-256 %s.\n'
                    'Pass --any-build to lift it anyway.' % (mod['file'], got, build['name'], want)
                )

    receipts = {}
    for mod in selected:
        mid = mod['id']
        receipts[mid] = verified_catalog(mod, src_hashes[mid], tools)
        if not receipts[mid]:
            sys.exit('missing or stale catalog for %s: rerun tools/catalog.py for these inputs' % mid)

    sys.path[:0] = [os.path.join(PCR, 'tools', 'lift'), os.path.join(PCR, 'tools', 'pe')]
    from drive32 import lift_image  # noqa: E402

    t0 = time.time()
    os.makedirs(OUT, exist_ok=True)
    header = Path(OUT, 'mib_build.h')
    header.unlink(missing_ok=True)
    Path(WORK, 'lift_summary.json').unlink(missing_ok=True)
    # Remove unselected module output dirs so CMake/build-linux globs never link stale chunks.
    for mod in MODULES:
        if mod['id'] not in selected_ids:
            stale = os.path.join(OUT, mod['id'])
            if os.path.isdir(stale):
                shutil.rmtree(stale)

    all_entries = []
    per_module = {}
    rebased_paths = {}
    total_errors = 0

    for mod in selected:
        mid, fname, base = mod['id'], mod['file'], mod['base']
        rebased_pe = os.path.join(REBASED, fname)
        if not os.path.exists(rebased_pe):
            sys.exit('no rebased %s at %s: run `python tools/catalog.py` first' % (fname, rebased_pe))
        cat = os.path.join(WORK, mid + '.functions.json')
        if not os.path.exists(cat):
            sys.exit('no catalog at %s: run `python tools/catalog.py` first' % cat)

        rebased_paths[mid] = rebased_pe
        mod_out = os.path.join(OUT, mid)
        st, entries = lift_image(rebased_pe, cat, mod_out, split=a.split)
        chunk_files = sorted(glob.glob(os.path.join(mod_out, 'recomp_0*.c')))
        mod_lines = count_lines(chunk_files)

        st['module'] = mid
        st['file'] = fname
        st['base'] = '0x%08X' % base
        st['source_sha256'] = src_hashes[mid]
        st['dispatch_entries'] = len(entries)
        st['chunk_lines'] = mod_lines
        st['build'] = build['name'] if build else 'unknown'
        with open(os.path.join(WORK, mid + '.lift_stats.json'), 'w', encoding='utf-8', newline='\n') as f:
            json.dump(st, f, indent=2)
            f.write('\n')

        per_module[mid] = st
        total_errors += st['errors']
        all_entries.extend(entries)

    unique_entries = sorted(set(all_entries))
    if len(unique_entries) != len(all_entries):
        sys.exit(
            'VA collision across lifted modules: %d entries collapsed to %d unique VAs'
            % (len(all_entries), len(unique_entries))
        )

    verify_critical_entries(selected_ids, set(unique_entries), rebased_paths)

    funcs_h = os.path.join(OUT, 'recomp_funcs.h')
    dispatch_c = os.path.join(OUT, 'recomp_dispatch.c')
    put(
        funcs_h,
        '/* AUTO-GENERATED by run_lift.py (%s) */\n#pragma once\n#include <stdint.h>\n\n'
        % ', '.join(selected_ids)
        + ''.join('void sub_%08X(void);\n' % e for e in unique_entries),
    )
    put(
        dispatch_c,
        '/* AUTO-GENERATED by run_lift.py (%s) */\n#include "recomp_types.h"\n#include "recomp_funcs.h"\n\n'
        'const recomp_dispatch_entry_t recomp_dispatch_table[] = {\n'
        % ', '.join(selected_ids)
        + ''.join('    { 0x%08Xu, sub_%08X },\n' % (e, e) for e in unique_entries)
        + '};\nconst uint32_t recomp_dispatch_count = %d;\n' % len(unique_entries),
    )

    wrapper_lines = count_lines([funcs_h, dispatch_c])
    total_chunk_lines = sum(st['chunk_lines'] for st in per_module.values())
    total_lines = total_chunk_lines + wrapper_lines
    total_chunks = sum(st['files'] for st in per_module.values())
    total_bodies = sum(st['lifted'] for st in per_module.values())
    total_aliases = sum(st['alias_stubs'] for st in per_module.values())
    total_added = sum(st['added'] for st in per_module.values())
    total_noterm = sum(st['no_terminator'] for st in per_module.values())
    total_catch = sum(st['catch'] for st in per_module.values())
    total_unimpl = sum(sum(st['unimplemented'].values()) for st in per_module.values())

    summary = {
        'build': build['name'] if build else 'unknown',
        'exe_sha256': exe_digest,
        'modules': selected_ids,
        'dispatch_entries': len(unique_entries),
        'lifted_bodies': total_bodies,
        'alias_stubs': total_aliases,
        'added_outside_catalog': total_added,
        'lift_errors': total_errors,
        'no_terminator': total_noterm,
        'eh_catch_functions': total_catch,
        'unimplemented_total': total_unimpl,
        'chunks': total_chunks,
        'compiled_units': total_chunks + 1,
        'generated_lines': total_lines,
        'wrapper_lines': wrapper_lines,
        'per_module': per_module,
    }
    if not total_errors:
        defines = {'BUILD_ID': summary['build'], 'EXE_SHA256': exe_digest or '',
                   'RWL21_SHA256': src_hashes.get('rwl21', ''),
                   'RWDL8D21_SHA256': src_hashes.get('rwdl8d21', '')}
        put(header, '/* Generated by run_lift.py */\n#pragma once\n' +
            ''.join('#define MIB_%s %s\n' % (k, json.dumps(v)) for k, v in defines.items()))
    summary['catalogs'] = receipts
    summary['generated_sha256'] = generated_hashes(OUT)
    with open(os.path.join(WORK, 'lift_summary.json'), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(summary, f, indent=2)
        f.write('\n')

    print('=' * 72)
    print(
        '  modules: %s\n'
        '  %d dispatch entries (%d bodies, %d alias stubs, +%d added)\n'
        '  errors %d, unimplemented %d, no_term %d, catch %d, %d chunks (+dispatch), %s lines, %.1fs'
        % (
            ', '.join(selected_ids),
            len(unique_entries),
            total_bodies,
            total_aliases,
            total_added,
            total_errors,
            total_unimpl,
            total_noterm,
            total_catch,
            total_chunks,
            format(total_lines, ','),
            time.time() - t0,
        )
    )
    print('=' * 72)
    return 1 if total_errors else 0


if __name__ == '__main__':
    sys.exit(main())
