#!/usr/bin/env python3
"""Compile every lifted C file and verify leaf functions against Unicorn.

No game binary is executed natively; only isolated leaf functions are compared
against Unicorn emulation via pcrecomp's tools/lift/difftest.py.

    python tools/check_lift.py                      # 32-bit flat + 64-bit based compile, then 60 leaves
    python tools/check_lift.py --arch flat32        # 32-bit gcc -m32 only
    python tools/check_lift.py --count 100 --check-baseline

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
DATA = os.path.join(ROOT, 'data')
NAME = 'mib'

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


def generated_c_files():
    chunks = sorted(glob.glob(os.path.join(GEN, NAME, 'recomp_0*.c')))
    dispatch = os.path.join(GEN, 'recomp_dispatch.c')
    if not chunks or not os.path.exists(dispatch):
        sys.exit('no lifted C in %s: run `python run_lift.py` first' % GEN)
    return chunks + [dispatch]


def compile_all(mode, cc='gcc'):
    files = generated_c_files()
    flags = ARCH_FLAGS[mode]
    with tempfile.TemporaryDirectory() as out:
        def one(path):
            obj = os.path.join(out, os.path.basename(path) + '.o')
            return subprocess.run([cc, *flags, '-c', path, '-o', obj],
                                  capture_output=True, text=True)

        with ThreadPoolExecutor(os.cpu_count() or 4) as pool:
            results = list(pool.map(one, files))

    bad = [(f, r.stderr) for f, r in zip(files, results) if r.returncode]
    for f, err in bad:
        print('FAILED [%s] %s\n%s' % (mode, os.path.basename(f), err[:800]))
    print('[%s] compiled %d of %d files cleanly' % (mode, len(files) - len(bad), len(files)))
    return len(files) - len(bad), len(files), not bad


def load_known_diffs():
    base_path = os.path.join(DATA, 'baseline.json')
    if not os.path.exists(base_path):
        return {}
    base = json.load(open(base_path, encoding='utf-8'))
    raw = base.get('known_difftest_diffs', {})
    return {int(k, 16): v for k, v in raw.items()}


def compare_leaves(exe, count, seed, cases):
    cat_path = os.path.join(WORK, NAME + '.functions.json')
    if not os.path.exists(cat_path):
        sys.exit('no catalog at %s: run `python tools/catalog.py` first' % cat_path)
    if not os.path.exists(exe):
        sys.exit('no executable at %s' % exe)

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
        '--pe', exe,
        '--gen', os.path.join(GEN, NAME),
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
            print('%s  [known: %s]' % (x, known_map[va]))
        else:
            unexpected_diffs.append(x)
            print('%s  [UNEXPECTED]' % x)
    unreported = len(picked) - len(same) - len(differ)
    print(
        '[difftest] %d leaf functions picked (%d eligible, seed=%d, cases=%d): '
        '%d match, %d known differ, %d unexpected differ, %d not reported'
        % (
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


def check_baseline():
    base_path = os.path.join(DATA, 'baseline.json')
    stats_path = os.path.join(WORK, NAME + '.lift_stats.json')
    cat_path = os.path.join(WORK, NAME + '.functions.json')
    if not os.path.exists(base_path):
        print('[baseline] data/baseline.json not present yet; skipping')
        return True
    base = json.load(open(base_path, encoding='utf-8'))
    st = json.load(open(stats_path, encoding='utf-8'))
    cat = json.load(open(cat_path, encoding='utf-8'))
    funcs = cat['functions']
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
        'generated_lines': st['generated_lines'],
    }
    moved = [k for k in actual if k in base and base[k] != actual[k]]
    for k in moved:
        print('baseline moved: %s was %r, now %r' % (k, base[k], actual[k]))
    print('[baseline]', 'MISMATCH' if moved else 'matches')
    return not moved


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--exe', default=os.path.join(ROOT, 'game', 'MiB.exe'))
    ap.add_argument('--arch', choices=('flat32', 'based64', 'both'), default='both')
    ap.add_argument('--cc', default='gcc')
    ap.add_argument('--count', type=int, default=60)
    ap.add_argument('--cases', type=int, default=50, help='random input vectors per function')
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--skip-difftest', action='store_true')
    ap.add_argument('--check-baseline', action='store_true')
    a = ap.parse_args(argv)

    modes = ('flat32', 'based64') if a.arch == 'both' else (a.arch,)
    ok = True
    for mode in modes:
        _, _, m_ok = compile_all(mode, cc=a.cc)
        ok = ok and m_ok

    if not a.skip_difftest:
        res = compare_leaves(a.exe, a.count, a.seed, a.cases)
        ok = ok and res['matched'] > 0 and res['unexpected_diffs'] == 0

    if a.check_baseline:
        ok = ok and check_baseline()

    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
