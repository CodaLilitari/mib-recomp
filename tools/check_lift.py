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
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PCR = os.path.abspath(os.environ.get('PCRECOMP', os.path.join(ROOT, '..', 'pcrecomp')))
GEN = os.path.join(ROOT, 'src', 'recomp', 'gen')
WORK = os.path.join(ROOT, 'work')
REBASED = os.path.join(WORK, 'rebased')
DATA = os.path.join(ROOT, 'data')

sys.path.insert(0, os.path.join(ROOT, 'tools'))
from catalog import (catalog_tools, find_module_file, generated_hashes,  # noqa: E402
                     select_modules, sha256_file, verified_catalog)
import check_aliases  # noqa: E402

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


def compile_all(selected, mode, cc='gcc', jobs=None):
    files = generated_c_files(selected)
    flags = ARCH_FLAGS[mode]
    with tempfile.TemporaryDirectory() as out:
        def one(path):
            rel = os.path.relpath(path, GEN).replace(os.sep, '_')
            obj = os.path.join(out, rel + '.o')
            return subprocess.run([cc, *flags, '-c', path, '-o', obj],
                                  capture_output=True, text=True, timeout=300)

        with ThreadPoolExecutor(jobs or min(4, os.cpu_count() or 1)) as pool:
            results = list(pool.map(one, files))

    bad = [(f, r.stderr) for f, r in zip(files, results) if r.returncode]
    for f, err in bad:
        print('FAILED [%s] %s\n%s' % (mode, os.path.relpath(f, GEN), err[:800]))
    print('[%s] compiled %d of %d files cleanly' % (mode, len(files) - len(bad), len(files)))
    return len(files) - len(bad), len(files), not bad


def verify_inputs(selected, game_dir, exe):
    try:
        summary = json.loads(Path(WORK, 'lift_summary.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        sys.exit('missing or invalid lift summary: rerun run_lift.py')
    tools = catalog_tools()
    for mod in selected:
        mid = mod['id']
        src = find_module_file(game_dir, mod['file'], exe_override=exe)
        if not src:
            sys.exit('missing input %s' % mod['file'])
        digest = sha256_file(src)
        receipt = verified_catalog(mod, digest, tools)
        if not receipt or receipt != summary.get('catalogs', {}).get(mid):
            sys.exit('missing or stale %s: rerun tools/catalog.py and run_lift.py' % mid)
        if mid == 'mib' and digest != summary.get('exe_sha256'):
            sys.exit('wrong executable for this lift')
    if (summary.get('lift_errors') != 0 or not Path(GEN, 'mib_build.h').is_file()
            or generated_hashes(GEN) != summary.get('generated_sha256')):
        sys.exit('incomplete or changed generated code: rerun run_lift.py')
    return summary


def load_known_diffs(mod, summary):
    """Apply only the verified edition and module's exceptions."""
    base = json.loads(Path(DATA, 'baseline.json').read_text(encoding='utf-8'))
    builds = json.loads(Path(DATA, 'known-builds.json').read_text(encoding='utf-8'))
    build = builds.get(summary['exe_sha256'], {}).get('name')
    mid = mod['id']
    digest = summary['catalogs'][mid]['inputs']['sha256']
    raw = base['known_difftest_diffs']
    if build not in (base['build'], 'retail-en-1.00'):
        return {}
    if mid == 'mib' and digest != summary['exe_sha256']:
        return {}
    if build == 'retail-en-1.00' and mid == 'mib':
        return {int(en, 16): raw[it] for en, it in base['english_mib_difftest_map'].items()}
    if digest != base['modules'][mid]['source_sha256']:
        return {}
    return {int(k, 16): v for k, v in raw.items() if int(k, 16) >> 20 == mod['base'] >> 20}


def parse_results(run, picked, cases, aliases=None, *, coverage=None):
    """Validate every row and keep reference skips separate from matches."""
    rows, same, differ = {}, [], []
    valid = bool(picked) and cases > 0
    for line in run.stdout.splitlines():
        if not line.startswith(('ok ', 'DIFF', 'PART', 'SKIP', 'MISS', 'UNSUPPORTED')):
            continue
        match = re.fullmatch(
            r'(ok|DIFF|PART|SKIP)\s+sub_([0-9a-fA-F]{8})\s+(\d+)/(\d+) cases match'
            r'(?:, (\d+) differ, (\d+) skipped| \(owner ([0-9A-F]{8}), (\d+) CPU fault/hang skips\))?',
            line)
        if not match:
            valid = False
            continue
        outcome, address, n, total, bad, skipped, owner, alias_skips = match.groups()
        va, n, total = int(address, 16), int(n), int(total)
        if va in rows or (int(owner, 16) if owner else None) != (aliases or {}).get(va):
            valid = False
            continue
        # The local alias driver uses completed inputs as its denominator.
        # PCRecomp uses all requested inputs, even with a partial result.
        if owner:
            skip = int(alias_skips)
            errors = total - n
            label = 'DIFF' if errors else 'ok'
            valid &= 0 < total <= cases and total + skip == cases
        else:
            skip = int(skipped or 0)
            errors = int(bad) if bad is not None else total - n
            if errors:
                label = 'DIFF'
            elif skip:
                label = 'PART' if n else 'SKIP'
            else:
                label = 'ok'
            valid &= total == cases and (skipped is None or skip > 0)
        if errors < 0 or n + errors + skip != cases or outcome != label:
            valid = False
            continue
        rows[va] = (n, errors, skip)
        if errors:
            differ.append(line)
        elif not skip:
            same.append(line)
    if coverage is not None:
        coverage.update(rows)
    valid = (valid and len(rows) == len(picked) and set(rows) == set(picked)
             and any(n + bad for n, bad, _ in rows.values())
             and run.returncode == int(bool(differ)))
    return same, differ, len(set(picked) - rows.keys()), valid


def coverage_counts(rows):
    """A partial comparison can show a difference, never a full pass."""
    skipped = [f'0x{va:08X}' for va, (n, bad, _) in sorted(rows.items()) if not n + bad]
    return {
        'matched': sum(not bad and not skip for _, bad, skip in rows.values()),
        'partial': sum(n > 0 and not bad and skip > 0 for n, bad, skip in rows.values()),
        'skipped': len(skipped),
        'differed': sum(bad > 0 for _, bad, _ in rows.values()),
        'vectors_matched': sum(n for n, _, _ in rows.values()),
        'vectors_differed': sum(bad for _, bad, _ in rows.values()),
        'vectors_skipped': sum(skip for _, _, skip in rows.values()),
        'no_completed_inputs': skipped,
        'differing_entries': [f'0x{va:08X}' for va, (_, bad, _) in sorted(rows.items()) if bad],
    }


def coverage_matches(expected, actual):
    """Check the fixed sample, including functions with no comparable inputs."""
    required = coverage_counts({}).keys() | {
        'seed', 'cases', 'picked', 'eligible_leaves', 'not_reported', 'unexpected_diffs',
    }
    return required <= expected.keys() and all(actual.get(k) == v for k, v in expected.items())


def expected_sample(base, mid, actual):
    """Return the fixed sample to compare, or None for a custom run."""
    expected = base['difftest_default_seed7'][mid]
    if mid == 'mib' and actual['picked'] == actual['eligible_leaves']:
        expected = base['difftest_exhaustive_mib_all_leaves']
    elif actual['picked'] != expected['picked']:
        return None
    if any(actual[k] != expected[k] for k in ('seed', 'cases')):
        return None
    return expected


def compare_module_leaves(mod, pe_path, count, seed, cases, summary):
    mid = mod['id']
    cat_path = os.path.join(WORK, mid + '.functions.json')
    if not os.path.exists(cat_path):
        sys.exit('no catalog at %s: run `python tools/catalog.py` first' % cat_path)
    if not os.path.exists(pe_path):
        sys.exit('no PE at %s' % pe_path)

    functions = json.loads(Path(cat_path).read_bytes())['functions']
    leaves = [
        f['address']
        for f in functions
        if f.get('entry_kind') == 'start'
        and not f.get('is_thunk')
        and 8 <= f.get('num_instructions', 0) <= 400
        and not f.get('calls_to')
    ]
    picked = random.Random(seed).sample(leaves, min(count, len(leaves)))
    gen = Path(GEN, mid)
    aliases = {a: owner for a, (owner, _) in check_aliases.entries(gen, set(picked)).items()}
    groups = [
        ([os.path.join(PCR, 'tools', 'lift', 'difftest.py'), '-v'], [a for a in picked if a not in aliases]),
        ([str(Path(__file__).with_name('check_aliases.py')), '--toolkit', PCR], list(aliases)),
    ]
    same, differ, unreported, complete = [], [], 0, bool(picked)
    outputs, coverage = [], {}
    for driver, addresses in groups:
        if not addresses:
            continue
        cmd = [sys.executable, *driver, '--seed', str(seed), '--cases', str(cases),
               '--pe', pe_path, '--gen', str(gen), *('%08X' % a for a in addresses)]
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=max(120, 20 * len(addresses)))
        outputs.append(run)
        passed, failed, missing, valid = parse_results(run, addresses, cases, aliases, coverage=coverage)
        same.extend(passed)
        differ.extend(failed)
        unreported += missing
        complete = complete and valid
        if not valid:
            print('[difftest:%s] invalid or incomplete child report (exit %d)' % (mid, run.returncode))
    known_map = load_known_diffs(mod, summary)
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
    counts = coverage_counts(coverage)
    print(f'[difftest:{mid}] {len(picked)} leaves ({len(leaves)} eligible, seed={seed}, cases={cases}): '
          f"{counts['matched']} full matches, {counts['partial']} partial, "
          f"{counts['skipped']} without completed inputs, {len(known_diffs)} known differences, "
          f'{len(unexpected_diffs)} unexpected differences, {unreported} missing reports')
    print(f"[vectors:{mid}] {counts['vectors_matched']} match, {counts['vectors_differed']} differ, "
          f"{counts['vectors_skipped']} skipped")
    if counts['no_completed_inputs']:
        print(f"[unverified:{mid}] {', '.join(counts['no_completed_inputs'])}")
    if not (same or counts['partial']) or unexpected_diffs or not complete:
        for run in outputs:
            tail = (run.stdout[-800:] + '\n' + run.stderr[-800:]).strip()
            if tail:
                print(tail)
    return {
        'module': mid,
        'eligible_leaves': len(leaves),
        'picked': len(picked),
        'seed': seed,
        'cases': cases,
        **counts,
        'known_diffs': len(known_diffs),
        'unexpected_diffs': len(unexpected_diffs),
        'not_reported': unreported,
        'diff_lines': differ,
        'returncode': int(bool(differ)) if complete else 2,
        'complete': complete,
    }


def baseline_for(summary):
    """Choose the measured counters by executable hash. Both editions share DLLs."""
    base = json.loads(Path(DATA, 'baseline.json').read_bytes())
    digest = summary.get('exe_sha256')
    if digest == base['exe_sha256'] and summary.get('build') == base['build']:
        return base
    variant = base['edition_overrides'].get(summary.get('build'))
    if not variant or digest != variant['exe_sha256']:
        return None
    mib = dict(base['modules']['mib'], **variant['mib'], source_sha256=digest)
    base['modules']['mib'] = mib
    base['difftest_default_seed7'].update(variant.get('difftest_default_seed7', {}))
    base.update({k: v for k, v in variant.items() if k not in ('mib', 'difftest_default_seed7')})
    base['build'] = summary['build']
    return base


def check_baseline(selected, summary, differential=None):
    base_path = os.path.join(DATA, 'baseline.json')
    if not os.path.exists(base_path):
        print('[baseline] missing data/baseline.json')
        return False
    base = baseline_for(summary)
    if base is None:
        print('[baseline] no baseline for this executable and edition')
        return False
    mods_base = base.get('modules', {})
    moved = []

    for mod in selected:
        mid = mod['id']
        stats_path = os.path.join(WORK, mid + '.lift_stats.json')
        cat_path = os.path.join(WORK, mid + '.functions.json')
        if not os.path.exists(stats_path) or not os.path.exists(cat_path):
            sys.exit('missing lift/catalog artifacts for %s in work/' % mid)
        st = json.loads(Path(stats_path).read_bytes())
        catalog = json.loads(Path(cat_path).read_bytes())
        funcs = catalog['functions']
        stats = catalog['stats']
        actual = {
            'source_sha256': st['source_sha256'],
            'catalog_functions': len(funcs),
            'catalog_starts': sum(1 for f in funcs if f.get('entry_kind') != 'alias'),
            'catalog_aliases': sum(1 for f in funcs if f.get('entry_kind') == 'alias'),
            'catalog_thunks': sum(1 for f in funcs if f.get('is_thunk')),
            'catalog_leaves': stats['leaves'],
            'catalog_instructions': stats['instructions'],
            'catalog_byte_coverage': stats['covered_bytes'],
            'catalog_code_bytes': stats['code_bytes'],
            'catalog_coverage_pct': stats['coverage_pct'],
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
            if want_mod.get(k) != v:
                moved.append(('%s.%s' % (mid, k), want_mod.get(k), v))

    if [m['id'] for m in selected] == ['mib', 'rwl21', 'rwdl8d21']:
        for k in ('dispatch_entries', 'lifted_bodies', 'alias_stubs', 'added_outside_catalog',
                  'lift_errors', 'no_terminator', 'eh_catch_functions', 'unimplemented_total',
                  'chunks', 'compiled_units', 'generated_lines', 'wrapper_lines'):
            if base[k] != summary.get(k):
                moved.append((k, base[k], summary.get(k)))

    for mid, actual in (differential or {}).items():
        expected = expected_sample(base, mid, actual)
        if expected is None:
            print(f'[baseline:{mid}] custom differential sample, checking lift counters only')
            continue
        if not coverage_matches(expected, actual):
            changes = [(f'{mid}.difftest.{k}', v, actual.get(k))
                       for k, v in expected.items() if actual.get(k) != v]
            moved.extend(changes or [(f'{mid}.difftest', 'complete baseline', 'missing fields')])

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
    ap.add_argument('--jobs', type=int, help='parallel compiler processes (default up to four)')
    ap.add_argument('--count', type=int, default=60, help='leaf functions to test for MiB.exe')
    ap.add_argument('--dll-count', type=int, default=40, help='leaf functions to test per RenderWare DLL')
    ap.add_argument('--cases', type=int, default=50, help='random input vectors per function')
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--strict', action='store_true', help='fail if the reference skipped any input')
    ap.add_argument('--skip-difftest', action='store_true')
    ap.add_argument('--check-baseline', action='store_true')
    a = ap.parse_args(argv)
    if a.jobs is not None and a.jobs < 1:
        ap.error('--jobs must be positive')
    if a.strict and a.skip_difftest:
        ap.error('--strict requires differential checks')
    if not a.skip_difftest and min(a.count, a.dll_count, a.cases) < 1:
        ap.error('function and vector counts must be positive')

    if a.game_dir:
        game_dir = os.path.abspath(a.game_dir)
    elif a.exe:
        game_dir = os.path.dirname(os.path.abspath(a.exe))
    else:
        game_dir = os.path.abspath(os.environ.get('MIB_GAME_DIR', os.path.join(ROOT, 'game')))

    selected = select_modules(a.modules, a.exe_only)
    summary = verify_inputs(selected, game_dir, a.exe)
    modes = ('flat32', 'based64') if a.arch == 'both' else (a.arch,)
    ok = True
    for mode in modes:
        _, _, m_ok = compile_all(selected, mode, cc=a.cc, jobs=a.jobs)
        ok = ok and m_ok

    differential = {}
    if not a.skip_difftest:
        for mod in selected:
            mid = mod['id']
            pe_path = os.path.join(REBASED, mod['file'])
            n = a.count if mid == 'mib' else a.dll_count
            res = compare_module_leaves(mod, pe_path, n, a.seed, a.cases, summary)
            differential[mid] = res
            ok = (ok and res['complete'] and res['matched'] + res['partial'] > 0
                  and res['unexpected_diffs'] == 0 and not (a.strict and res['vectors_skipped']))

    if a.check_baseline:
        ok = check_baseline(selected, summary, differential) and ok

    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
