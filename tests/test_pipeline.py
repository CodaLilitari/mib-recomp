"""Exercise edition switches and partial child output without a game or toolkit."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import catalog
import check_lift as check
import check_aliases


class CatalogTests(unittest.TestCase):
    def test_switch_and_modified_products(self):
        mod = catalog.MODULES[0]
        tools = {'commit': 'pin'}
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(catalog, WORK=tmp, REBASED=tmp):
            pe = Path(tmp, mod['file'])
            cat = Path(tmp, 'mib.functions.json')
            receipt = catalog.receipt_path(mod)

            def valid(edition, settings=tools, padded=False):
                return catalog.verified_catalog(mod, edition, settings, padded)

            def record(edition):
                pe.write_text(edition)
                cat.write_text('index-' + edition)
                receipt.write_text(json.dumps({
                    'inputs': catalog.catalog_key(mod, edition, tools, False),
                    'outputs': catalog.product_hashes(mod),
                }))

            self.assertIsNone(valid('it'))
            for current, other in [('it', 'en'), ('en', 'it'), ('it', 'en')]:
                record(current)
                self.assertTrue(valid(current))
                self.assertIsNone(valid(other))
                self.assertIsNone(valid(current, padded=True))
                self.assertIsNone(valid(current, {'commit': 'changed'}))
                self.assertIsNone(catalog.verified_catalog(dict(mod, base=0), current, tools))
                cat.write_text('wrong')
                self.assertIsNone(valid(current))
                record(current)
                pe.write_text(other)
                self.assertIsNone(valid(current))
            receipt.write_text('{')
            self.assertIsNone(valid('it'))

    def test_reject_changed_generated_files(self):
        mod = catalog.MODULES[0]
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(check, WORK=tmp, GEN=tmp):
            root = Path(tmp)
            source = root / mod['file']
            source.write_bytes(b'example')
            (root / 'mib_build.h').write_bytes(b'header')
            chunk = root / 'unit.c'
            chunk.write_bytes(b'original')
            summary = {'lift_errors': 0, 'exe_sha256': catalog.sha256_file(source),
                       'catalogs': {'mib': {'verified': True}},
                       'generated_sha256': catalog.generated_hashes(tmp)}
            (root / 'lift_summary.json').write_text(json.dumps(summary))
            with patch.object(check, 'catalog_tools', return_value={}), \
                    patch.object(check, 'verified_catalog', return_value={'verified': True}):
                self.assertEqual(check.verify_inputs([mod], tmp, None), summary)
                chunk.write_bytes(b'changed')
                with self.assertRaisesRegex(SystemExit, 'generated code'):
                    check.verify_inputs([mod], tmp, None)


class DifferentialTests(unittest.TestCase):
    def test_secondary_entry_accounting(self):
        def accepted(line, aliases=None, rc=0):
            run = subprocess.CompletedProcess([], rc, stdout=line)
            return check.parse_results(run, [1], 50, aliases)[-1]

        line = 'ok sub_00000001 3/3 cases match (owner 00000002, 47 CPU fault/hang skips)'
        self.assertTrue(accepted(line, {1: 2}))
        self.assertFalse(accepted(line))
        self.assertFalse(accepted(line, {1: 3}))
        self.assertFalse(accepted('ok sub_00000001 50/50 cases match', {1: 2}))
        for bad in [line.replace('47', '46'), line.replace('3/3', '4/3'),
                    line.replace('3/3', '0/0').replace('47', '50')]:
            self.assertFalse(accepted(bad, {1: 2}))
        different = line.replace('ok', 'DIFF').replace('3/3', '2/3')
        self.assertTrue(accepted(different, {1: 2}, 1))
        self.assertFalse(accepted(different, {1: 2}))

    def test_secondary_entry_identity(self):
        stub = 'void sub_00000001(void) { g_alias_entry = 0x00000001u; sub_00000002(); }'
        body = 'void sub_00000002(void) {\n /* 0x00000002: ret 0x10 */\n}\n'
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            whole = directory / 'recomp_synthetic.c'
            whole.write_text(stub + '\n' + body)
            self.assertEqual(check_aliases.entries(directory, {1}), {1: (2, stub)})
            self.assertEqual(check_aliases.entries(directory, {3}), {})
            whole.write_text(stub + '\n' + stub)
            with self.assertRaisesRegex(ValueError, 'ambiguous'):
                check_aliases.entries(directory, {1})
        self.assertIn('g_esp - 20u', check_aliases.unit(1, 2, stub, body))
        for invalid in (body.replace('ret', 'call'), body + '/* 0x00000003: ret 4 */'):
            with self.assertRaises(ValueError):
                check_aliases.unit(1, 2, stub, invalid)
        with self.assertRaises(ValueError):
            check_aliases.unit(3, 2, stub, body)

    def test_edition_baselines_require_matching_identity(self):
        builds = json.loads(Path(check.DATA, 'known-builds.json').read_bytes())
        for digest, build in builds.items():
            summary = {'exe_sha256': digest, 'build': build['name']}
            base = check.baseline_for(summary)
            self.assertEqual(base['dispatch_entries'], 8941 if build['name'] == 'retail-en-1.00' else 8948)
            self.assertEqual(base['modules']['mib']['source_sha256'], digest)
            for field in ('dispatch_entries', 'lifted_bodies', 'alias_stubs'):
                self.assertEqual(base[field], sum(m[field] for m in base['modules'].values()))
            self.assertIsNone(check.baseline_for(dict(summary, exe_sha256='unknown')))
            other = next(d for d in builds if d != digest)
            self.assertIsNone(check.baseline_for(dict(summary, exe_sha256=other)))

    def test_exceptions_scoped_to_module_and_build(self):
        builds = json.loads(Path(check.DATA, 'known-builds.json').read_bytes())
        mib, rwl, _ = catalog.MODULES
        for digest, build in builds.items():
            english = build['name'] == 'retail-en-1.00'
            summary = {'exe_sha256': digest, 'catalogs': {
                'mib': {'inputs': {'sha256': digest}},
                'rwl21': {'inputs': {'sha256': build['companion_dlls'][rwl['file']]['sha256']}},
            }}
            known = check.load_known_diffs(mib, summary)
            self.assertEqual(len(known), 23)
            self.assertEqual(0x44879E in known, english)
            self.assertEqual(0x44888E in known, not english)
            self.assertEqual(len(check.load_known_diffs(rwl, summary)), 4)
            summary['catalogs']['rwl21']['inputs']['sha256'] = 'changed'
            self.assertFalse(check.load_known_diffs(rwl, summary))
            summary['exe_sha256'] = 'unknown'
            self.assertFalse(check.load_known_diffs(mib, summary))

    def test_child_protocol(self):
        def result(lines, rc):
            run = subprocess.CompletedProcess([], rc, stdout='\n'.join(lines))
            return check.parse_results(run, [1, 2], 50)

        one = 'ok   sub_00000001  50/50 cases match'
        two = 'ok   sub_00000002  50/50 cases match'
        diff = 'DIFF sub_00000002  34/50 cases match'
        self.assertTrue(result([one, two], 0)[-1])
        self.assertTrue(result([one, diff], 1)[-1])
        self.assertEqual(result([one], 2)[2:], (1, False))
        for lines, rc in (([one], 0), ([one, two], 2), ([one, two], -11),
                          ([one, diff], 0), ([one, diff], 2), ([one, one], 0),
                          ([one, two.replace('02 ', '03 ')], 0),
                          ([one, two.replace('50/50', '49/49')], 0),
                          ([one, two.replace('50/50', '49/50')], 0),
                          ([one, two, 'DIFF malformed'], 1)):
            with self.subTest(lines=lines, rc=rc):
                self.assertFalse(result(lines, rc)[-1])
