import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import kkdesign_code as code  # noqa: E402
import kkdesign_project as project  # noqa: E402
import kkdesign_sources as sources  # noqa: E402
from kkdesign_core import schema_errors  # noqa: E402

FIXTURE = ROOT / 'examples/code'
SCHEMA = ROOT / 'schemas/code-index.schema.json'
ROOTS = [('web', 'web', [], []), ('ios', 'ios', [], []), ('android', 'android', [], [])]


def fixture_registry():
    config = json.loads((FIXTURE / 'sources.json').read_text(encoding='utf-8'))
    return sources.scan_sources(config, FIXTURE)


class NameAndValueTests(unittest.TestCase):
    def test_name_key_matches_across_platforms(self):
        for name in ('--color-text-primary', '$color_text_primary', 'TextPrimary', 'text_primary',
                     'color.text.primary', 'colorTextPrimary'):
            self.assertEqual(code.name_key(name), 'text primary', name)
        self.assertEqual(code.name_key('space.4'), code.name_key('--space-4'))
        self.assertEqual(code.name_key('space4'), 'space 4')
        self.assertEqual(code.name_key('color'), 'color')  # a lone prefix is kept

    def test_android_argb_becomes_rgba(self):
        self.assertEqual(code._android_color('#802457A6'), '#2457a680')
        self.assertEqual(code._android_color('#FF2457A6'), '#2457a6')
        self.assertEqual(code._android_color('#F00'), '#ff0000')

    def test_dimension_px(self):
        self.assertEqual(code.dimension_px('1rem', 16), 16)
        self.assertEqual(code.dimension_px('12dp', 16), 12)
        self.assertIsNone(code.dimension_px('2em', 16))

    def test_ios_components(self):
        self.assertAlmostEqual(code._component('0.141'), 35.955)
        self.assertEqual(code._component('0x24'), 36)
        self.assertEqual(code._component('26'), 26)
        self.assertEqual(code._component('1'), 255)


class FixtureIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index, cls.report = code.build_index(FIXTURE, code.empty_index(), ROOTS)
        cls.tokens = {row['id']: row for row in cls.index['tokens']}

    def test_index_matches_schema_and_checks(self):
        self.assertEqual(schema_errors(self.index, SCHEMA), [])
        self.assertEqual(code.validate_index(self.index), [])
        self.assertEqual([row['path'] for row in self.index['roots']], ['android', 'ios', 'web'])
        self.assertTrue(all(row['coverage'] == {'tokens': 'partial'} for row in self.index['roots']))

    def test_web_reader(self):
        self.assertEqual(self.tokens['web:--color-surface']['value'], '#ffffff')
        self.assertEqual(self.tokens['web:--color-surface']['modes'], {'dark': '#111111'})
        self.assertEqual(self.tokens['web:--space-4']['value'], '1rem')
        self.assertEqual(self.tokens['web:$space-2']['value'], '8px')
        self.assertEqual(self.tokens['web:--link']['aliasOf'], '--color-brand-primary')
        self.assertEqual(self.tokens['web:--link']['value'], '#2457a6')
        self.assertEqual(self.tokens['web:--color-text-primary']['line'], 4)
        self.assertNotIn('web:--button-bg', self.tokens)  # component-scoped
        web = next(row for row in self.report['roots'] if row['path'] == 'web')
        self.assertTrue(any('component selectors' in note for note in web['limitations']))

    def test_ios_reader(self):
        brand = self.tokens['ios:BrandPrimary']
        self.assertEqual(brand['value'], '#2457a6')
        self.assertEqual(brand['modes'], {'dark': '#5b8def'})
        self.assertEqual(self.tokens['ios:TextPrimary']['value'], '#1a1a1a')

    def test_android_reader(self):
        brand = self.tokens['android:@color/brand_primary']
        self.assertEqual((brand['name'], brand['value'], brand['modes']), ('brand_primary', '#2457a6', {'dark': '#5b8def'}))
        self.assertEqual(self.tokens['android:@dimen/radius_md']['value'], '12dp')
        self.assertEqual(self.tokens['android:@color/link']['aliasOf'], '@color/brand_primary')

    def test_drift_report(self):
        result = code.drift(self.index, fixture_registry())
        findings = result['findings']
        mismatch = {row['name']: row for row in findings['valueMismatch']}
        self.assertEqual(set(mismatch), {'--color-text-primary', 'radius_md'})
        self.assertEqual(mismatch['radius_md']['dsValues'], ['8px'])
        self.assertEqual({row['name'] for row in findings['nameDiffers']}, {'--accent-blue', 'Highlight'})
        self.assertEqual({row['name'] for row in findings['codeOnly']}, {'--promo-pink', 'warning_orange'})
        self.assertEqual([row['ds'] for row in findings['dsUnused']], ['color.info'])
        self.assertEqual(result['summary']['aliases'], 2)
        # Dark values match the DS dark mode, so brand and surface are not reported.
        reported = {row['name'] for rows in findings.values() for row in rows if 'name' in row and 'code' in row}
        self.assertFalse(reported & {'BrandPrimary', 'brand_primary', '--color-surface', '--space-4'})
        self.assertIn('Value mismatch', code.drift_text(result))

    def test_dark_value_without_ds_modes_is_a_limitation(self):
        registry = fixture_registry()
        registry['assets']['modes'] = []
        result = code.drift(self.index, registry)
        self.assertTrue(any('no modes' in note for note in result['limitations']))
        self.assertIn('BrandPrimary', {row['name'] for row in result['findings']['valueMismatch']})


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        (self.project / 'design').mkdir()
        shutil.copytree(FIXTURE / 'web', self.project / 'web')

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_paths_outside_project(self):
        for root in ('../web', '/etc', 'missing'):
            with self.assertRaises(code.CodeIndexError):
                code.scan_root(self.project, root, 'web')
        with self.assertRaises(code.CodeIndexError):
            code.scan_root(self.project, 'web', 'windows')

    @unittest.skipIf(os.name == 'nt', 'symlinks need privileges on Windows')
    def test_symlinks_are_not_followed(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        Path(outside.name, 'leak.css').write_text(':root { --leak: #123456; }', encoding='utf-8')
        os.symlink(outside.name, self.project / 'linked')
        with self.assertRaises(code.CodeIndexError):
            code.scan_root(self.project, 'linked', 'web')
        os.symlink(Path(outside.name, 'leak.css'), self.project / 'web/leak.css')
        record, tokens, skipped = code.scan_root(self.project, 'web', 'web')
        self.assertNotIn('web:--leak', {row['id'] for row in tokens})
        self.assertIn({'path': 'web/leak.css', 'reason': 'symbolic link not followed'}, skipped)

    def test_android_doctype_is_refused(self):
        values = self.project / 'android/res/values'
        values.mkdir(parents=True)
        (values / 'colors.xml').write_text('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "y">]>'
                                           '<resources><color name="a">#fff</color></resources>', encoding='utf-8')
        record, tokens, skipped = code.scan_root(self.project, 'android', 'android')
        self.assertEqual(tokens, [])
        self.assertEqual(skipped[0]['reason'], 'DOCTYPE or ENTITY declarations are not accepted')

    def test_validate_reports_unknown_root(self):
        index = code.empty_index()
        index['tokens'].append({'id': 'x:a', 'root': 'x', 'name': 'a', 'type': 'color', 'value': '#ffffff',
                                'file': 'x/a.css', 'line': 1})
        self.assertEqual(code.validate_index(index), ['token x:a points to unknown root x'])


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        for name in ('web', 'android', 'ds', 'sources.json'):
            source = FIXTURE / name
            (shutil.copytree if source.is_dir() else shutil.copy)(source, self.project / name)
        (self.project / 'design').mkdir()
        registry = sources.scan_sources(json.loads((self.project / 'sources.json').read_text()), self.project)
        (self.project / 'design/sources.json').write_text(json.dumps(registry), encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/kkdesign_code.py'), *args],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', timeout=60)

    def test_index_preview_write_rerun_drift_validate(self):
        args = ('index', '--project', str(self.project), '--root', 'web', '--platform', 'web')
        preview = self.run_cli(*args)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(json.loads(preview.stdout)['status'], 'preview')
        self.assertFalse((self.project / code.INDEX_PATH).exists())
        written = self.run_cli(*args, '--write')
        self.assertEqual(written.returncode, 0, written.stderr)
        added = self.run_cli('index', '--project', str(self.project), '--root', 'android', '--platform', 'android',
                             '--write')
        self.assertEqual(json.loads(added.stdout)['keptRoots'], ['web'])
        (self.project / 'web/src/styles/theme.css').write_text(':root { --color-brand-primary: #000000; }',
                                                               encoding='utf-8')
        rerun = self.run_cli('index', '--project', str(self.project))
        self.assertEqual(rerun.returncode, 0, rerun.stderr)
        changes = json.loads(rerun.stdout)['changes']
        self.assertIn('web:--color-brand-primary', changes['changed'])
        self.assertIn('web:--promo-pink', changes['removed'])
        drift = self.run_cli('drift', '--project', str(self.project), '--format', 'text')
        self.assertEqual(drift.returncode, 0, drift.stderr)
        self.assertIn('# DS and code drift', drift.stdout)
        valid = self.run_cli('validate', '--project', str(self.project))
        self.assertEqual(valid.returncode, 0, valid.stdout)
        self.assertEqual(project.validate_code_index(self.project), [])

    def test_errors(self):
        missing = self.run_cli('drift', '--project', str(self.project))
        self.assertEqual(missing.returncode, 1)
        self.assertIn('does not exist', missing.stderr)
        no_roots = self.run_cli('index', '--project', str(self.project))
        self.assertIn('No stored roots', no_roots.stderr)
        unpaired = self.run_cli('index', '--project', str(self.project), '--root', 'web')
        self.assertIn('one --platform for each --root', unpaired.stderr)
        (self.project / code.INDEX_PATH).write_text('{"kind": "code-index"}', encoding='utf-8')
        self.assertTrue(project.validate_code_index(self.project))
        self.assertEqual(self.run_cli('validate', '--project', str(self.project)).returncode, 1)


if __name__ == '__main__':
    unittest.main()
