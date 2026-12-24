#!/usr/bin/env python3
"""Compile every lifted C file and verify leaf functions against Unicorn.

Supports the full 3-module static lift (MiB.exe + RWL21.DLL + RWDL8D21.DLL) as
well as single-EXE lifts (--exe-only). Compiles every chunk + recomp_dispatch.c
under both 32-bit flat (gcc -m32) and 64-bit HLE_BASED, runs Unicorn
differential checks via pcrecomp's tools/lift/difftest.py, and optionally
verifies exact parity against data/baseline.json.

    python tools/check_lift.py --game-dir game --arch both --check-baseline
    python tools/check_lift.py --game-dir game --exe-only --arch flat32

Requires gcc (with -m32 multilib for flat32), plus capstone, pefile and unicorn
for differential verification.
"""
import argparse
import glob
import json
import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PCR = os.path.abspath(os.environ.get('PCRECOMP', os.path.join(ROOT, '..', 'pcrecomp')))
GEN = os.path.join(ROOT, 'src', 'recomp', 'gen')
WORK = os.path.join(ROOT, 'work')
REBASED = os.path.join(WORK, 'rebased')
DATA = os.path.join(ROOT, 'data')

sys.path.insert(0, os.path.join(ROOT, 'tools'))
from catalog import find_module_file, select_modules  # noqa: E402

COMMON_FLAGS = [
    '-O0',
    '-w',
    '-fwrapv',
    '-std=gnu11',
    '-DRECOMP_LOCAL_REGS',
    '-DRECOMP_RETADDR=0u',
    '-I' + GEN,
    '-I' + os.path.join(PCR, 'runtime', 'recomp32'),
    '-I' + os.path.join(PCR, 'runtime'),
]

ARCH_FLAGS = {
    'flat32': ['-m32', '-DRECOMP_FLAT_MEMORY'] + COMMON_FLAGS,
    'based64': ['-DRECOMP_MEM_BASE=0x100000000000ull'] + COMMON_FLAGS,
}


def generated_c_files(selected):
    files = []
    for mod in selected:
        chunks = sorted(glob.glob(os.path.join(GEN, mod['id'], 'recomp_0*.c')))
        if not chunks:
            sys.exit('no lifted chunks for %s in %s: run `python run_lift.py` first'
                     % (mod['id'], os.path.join(GEN, mod['id'])))
        files.extend(chunks)
    dispatch = os.path.join(GEN, 'recomp_dispatch.c')
    if not os.path.exists(dispatch):
        sys.exit('no %s: run `python run_lift.py` first' % dispatch)
    return files + [dispatch]


def compile_all(selected, mode, cc='gcc'):
    files = generated_c_files(selected)
    flags = ARCH_FLAGS[mode]
    with tempfile.TemporaryDirectory() as out:
        def one(path):
            rel = os.path.relpath(path, GEN).replace(os.sep, '_')
            obj = os.path.join(out, rel + '.o')
            return subprocess.run([cc, *flags, '-c', path, '-o', obj],
                                  capture_output=True, text=True)

        with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
            results = list(pool.map(one, files))

    bad = [(f, r.stderr) for f, r in zip(files, results) if r.returncode]
    for f, err in bad:
        print('FAILED [%s] %s\n%s' % (mode, os.path.relpath(f, GEN), err[:800]))
    print('[%s] compiled %d of %d files cleanly' % (mode, len(files) - len(bad), len(files)))
    return len(files) - len(bad), len(files), not bad


def load_known_diffs():
    base_path = os.path.join(DATA, 'baseline.json')
    if not os.path.exists(base_path):
        return {}
    base = json.load(open(base_path, encoding='utf-8'))
    raw = base.get('known_difftest_diffs', {})
    return {int(k, 16): v for k, v in raw.items()}


def compare_module_leaves(mod, pe_path, count, seed, cases):
    mid = mod['id']
    cat_path = os.path.join(WORK, mid + '.functions.json')
    if not os.path.exists(cat_path):
        sys.exit('no catalog at %s: run `python tools/catalog.py` first' % cat_path)
    if not os.path.exists(pe_path):
        sys.exit('no PE at %s' % pe_path)

    functions = json.load(open(cat_path, encoding='utf-8'))['functions']
    leaves = [
        f['address']
        for f in functions
        if f.get('entry_kind') == 'start'
        and not f.get('is_thunk')
        and 8 <= f.get('num_instructions', 0) <= 400
        and not f.get('calls_to')
    ]
    picked = random.Random(seed).sample(leaves, min(count, len(leaves)))
    cmd = [
        sys.executable,
        os.path.join(PCR, 'tools', 'lift', 'difftest.py'),
        '-v',
        '--seed', str(seed),
        '--cases', str(cases),
        '--pe', pe_path,
        '--gen', os.path.join(GEN, mid),
        *('%08X' % a for a in picked),
    ]
    run = subprocess.run(cmd, capture_output=True, text=True)
    lines = run.stdout.splitlines()
    same = [x for x in lines if x.startswith('ok ')]
    differ = [x for x in lines if x.startswith('DIFF')]
    known_map = load_known_diffs()
    known_diffs = []
    unexpected_diffs = []
    for x in differ:
        parts = x.split()
        va = int(parts[1][4:], 16) if len(parts) > 1 and parts[1].startswith('sub_') else None
        if va in known_map:
            known_diffs.append((x, known_map[va]))
            print('  [%s] %s  [known: %s]' % (mid, x, known_map[va]))
        else:
            unexpected_diffs.append(x)
            print('  [%s] %s  [UNEXPECTED]' % (mid, x))
    unreported = len(picked) - len(same) - len(differ)
    print(
        '[difftest:%s] %d leaf functions picked (%d eligible, seed=%d, cases=%d): '
        '%d match, %d known differ, %d unexpected differ, %d not reported'
        % (
            mid,
            len(picked),
            len(leaves),
            seed,
            cases,
            len(same),
            len(known_diffs),
            len(unexpected_diffs),
            unreported,
        )
    )
    if not same or unexpected_diffs:
        tail = (run.stdout[-800:] + '\n' + run.stderr[-800:]).strip()
        if tail:
            print(tail)
    return {
        'module': mid,
        'eligible_leaves': len(leaves),
        'picked': len(picked),
        'seed': seed,
        'cases': cases,
        'matched': len(same),
        'differed': len(differ),
        'known_diffs': len(known_diffs),
        'unexpected_diffs': len(unexpected_diffs),
        'not_reported': unreported,
        'diff_lines': differ,
        'returncode': run.returncode,
    }


def check_baseline(selected):
    base_path = os.path.join(DATA, 'baseline.json')
    if not os.path.exists(base_path):
        print('[baseline] data/baseline.json not present yet; skipping')
        return True
    base = json.load(open(base_path, encoding='utf-8'))
    mods_base = base.get('modules', {})
    moved = []

    for mod in selected:
        mid = mod['id']
        stats_path = os.path.join(WORK, mid + '.lift_stats.json')
        cat_path = os.path.join(WORK, mid + '.functions.json')
        if not os.path.exists(stats_path) or not os.path.exists(cat_path):
            sys.exit('missing lift/catalog artifacts for %s in work/' % mid)
        st = json.load(open(stats_path, encoding='utf-8'))
        funcs = json.load(open(cat_path, encoding='utf-8'))['functions']
        actual = {
            'catalog_functions': len(funcs),
            'catalog_starts': sum(1 for f in funcs if f.get('entry_kind') != 'alias'),
            'catalog_aliases': sum(1 for f in funcs if f.get('entry_kind') == 'alias'),
            'catalog_thunks': sum(1 for f in funcs if f.get('is_thunk')),
            'dispatch_entries': st['dispatch_entries'],
            'lifted_bodies': st['lifted'],
            'alias_stubs': st['alias_stubs'],
            'added_outside_catalog': st['added'],
            'lift_errors': st['errors'],
            'no_terminator': st['no_terminator'],
            'eh_catch_functions': st['catch'],
            'unimplemented_total': sum(st['unimplemented'].values()),
            'chunks': st['files'],
            'chunk_lines': st['chunk_lines'],
        }
        want_mod = mods_base.get(mid, {})
        for k, v in actual.items():
            if k in want_mod and want_mod[k] != v:
                moved.append(('%s.%s' % (mid, k), want_mod[k], v))

    if [m['id'] for m in selected] == ['mib', 'rwl21', 'rwdl8d21']:
        summary_path = os.path.join(WORK, 'lift_summary.json')
        if os.path.exists(summary_path):
            summ = json.load(open(summary_path, encoding='utf-8'))
            for k in (
                'dispatch_entries',
                'lifted_bodies',
                'alias_stubs',
                'added_outside_catalog',
                'lift_errors',
                'no_terminator',
                'eh_catch_functions',
                'unimplemented_total',
                'chunks',
                'compiled_units',
                'generated_lines',
            ):
                if k in base and base[k] != summ.get(k):
                    moved.append((k, base[k], summ.get(k)))

    for k, old, new in moved:
        print('baseline moved: %s was %r, now %r' % (k, old, new))
    print('[baseline]', 'MISMATCH' if moved else 'matches')
    return not moved


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--game-dir', default=None,
                    help='game install directory (default: $MIB_GAME_DIR, dirname(--exe), or ./game)')
    ap.add_argument('--exe', default=None, help='path to MiB.exe (overrides MiB.exe inside --game-dir)')
    ap.add_argument('--modules', default='all',
                    help='comma-separated modules to check: mib,rwl21,rwdl8d21 or all (default: all)')
    ap.add_argument('--exe-only', action='store_true', help='check MiB.exe only (shorthand for --modules mib)')
    ap.add_argument('--arch', choices=('flat32', 'based64', 'both'), default='both')
    ap.add_argument('--cc', default='gcc')
    ap.add_argument('--count', type=int, default=60, help='leaf functions to test for MiB.exe')
    ap.add_argument('--dll-count', type=int, default=40, help='leaf functions to test per RenderWare DLL')
    ap.add_argument('--cases', type=int, default=50, help='random input vectors per function')
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--skip-difftest', action='store_true')
    ap.add_argument('--check-baseline', action='store_true')
    a = ap.parse_args(argv)

    if a.game_dir:
        game_dir = os.path.abspath(a.game_dir)
    elif a.exe:
        game_dir = os.path.dirname(os.path.abspath(a.exe))
    else:
        game_dir = os.path.abspath(os.environ.get('MIB_GAME_DIR', os.path.join(ROOT, 'game')))

    selected = select_modules(a.modules, a.exe_only)
    modes = ('flat32', 'based64') if a.arch == 'both' else (a.arch,)
    ok = True
    for mode in modes:
        _, _, m_ok = compile_all(selected, mode, cc=a.cc)
        ok = ok and m_ok

    if not a.skip_difftest:
        for mod in selected:
            mid = mod['id']
            pe_path = os.path.join(REBASED, mod['file'])
            if not os.path.exists(pe_path):
                pe_path = find_module_file(game_dir, mod['file'], exe_override=a.exe) or pe_path
            n = a.count if mid == 'mib' else a.dll_count
            res = compare_module_leaves(mod, pe_path, n, a.seed, a.cases)
            ok = ok and res['matched'] > 0 and res['unexpected_diffs'] == 0

    if a.check_baseline:
        ok = ok and check_baseline(selected)

    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
