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
DECISIONS_SCHEMA = ROOT / 'schemas/drift-decisions.schema.json'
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



def _token(identifier, name, value, modes=None, kind='color'):
    row = {'id': 'web:' + identifier, 'root': 'web', 'name': name, 'type': kind, 'value': value,
           'file': 'web/theme.css', 'line': 1}
    if modes:
        row['modes'] = modes
    return row


def _index(*tokens):
    return {'kind': 'code-index', 'schemaVersion': '1.0.0', 'tokens': list(tokens),
            'roots': [{'path': 'web', 'platform': 'web', 'limitations': []}]}


def _registry(tokens, modes=()):
    return {'assets': {'tokens': tokens, 'modes': list(modes)}}


class ModeAndDeltaTests(unittest.TestCase):
    def test_light_value_matching_only_the_ds_dark_value_is_reported(self):
        registry = fixture_registry()
        index = _index(_token('--color-surface', '--color-surface', '#111111', {'dark': '#111111'}))
        row = code.drift(index, registry)['findings']['valueMismatch'][0]
        modes = {entry['mode']: entry for entry in row['byMode']}
        self.assertFalse(modes['default']['match'])
        self.assertEqual(modes['default']['ds'], ['#ffffff'])
        self.assertTrue(modes['dark']['match'])
        self.assertIn('clearly different', modes['default']['delta'])

    def test_resolver_mode_without_the_token_keeps_the_default(self):
        index = _index(_token('--color-text-primary', '--color-text-primary', '#1a1a1a', {'dark': '#1a1a1a'}))
        result = code.drift(index, fixture_registry())
        self.assertEqual(result['findings']['valueMismatch'], [])
        self.assertEqual(result['summary']['matched'], 1)

    def test_figma_modes_by_name(self):
        variable = {'id': 'v1', 'name': 'color/brand', 'data': {'resolvedType': 'COLOR', 'valuesByMode': {
            'm1': {'r': 1, 'g': 1, 'b': 1, 'a': 1}, 'm2': {'r': 0, 'g': 0, 'b': 0, 'a': 1}}}}
        modes = [{'id': 'c/m1', 'name': 'Light', 'data': {'modeId': 'm1'}},
                 {'id': 'c/m2', 'name': 'Dark', 'data': {'modeId': 'm2'}}]
        ds = code.ds_tokens(_registry([variable], modes), 16)
        self.assertEqual(ds[0]['byMode'], {'default': ['#ffffff'], 'dark': ['#000000']})
        index = _index(_token('--brand', '--brand', '#000000', {'dark': '#ffffff'}))
        row = code.drift(index, _registry([variable], modes))['findings']['valueMismatch'][0]
        self.assertEqual([entry['match'] for entry in row['byMode']], [False, False])

    def test_registry_without_the_mode_compares_with_every_value(self):
        token = {'id': 'color.brand', 'data': {'$type': 'color', '$value': '#2457a6'}}
        row = code.drift(_index(_token('--brand', '--brand', '#2457a6', {'dark': '#5b8def'})),
                         _registry([token]))['findings']['valueMismatch'][0]
        dark = row['byMode'][1]
        self.assertIn('no dark mode', dark['note'])

    def test_delta(self):
        self.assertAlmostEqual(code.delta_e('#ffffff', '#ffffff'), 0)
        self.assertIn('barely visible', code.describe_delta('color', '#1a1a1a', ['#1b1a1a']))
        self.assertIn('alpha 50% vs 100%', code.describe_delta('color', '#2457a680', ['#2457a6']))
        self.assertEqual(code.describe_delta('dimension', 12.0, [8.0, 16.0]), '+4px')
        self.assertEqual(code.mode_label('Dark high contrast'), 'dark')
        self.assertEqual(code.mode_label('Light'), 'default')
        self.assertEqual(code.mode_label('Brand B'), 'brand b')


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.index, _ = code.build_index(FIXTURE, code.empty_index(), ROOTS)
        self.registry = fixture_registry()

    def drift(self, document, index=None):
        return code.drift(index or self.index, self.registry, decisions=document)

    def test_states_follow_the_values(self):
        document = code.empty_decisions()
        result = self.drift(document)
        self.assertEqual(result['summary']['states']['open'], 6)
        document, change = code.decide(document, result, 'web:--color-text-primary', choice='code',
                                       reason='Shipped', mode='default')
        self.assertEqual(change['recorded']['dsValues'], ['#1a1a1a'])
        document, _ = code.decide(document, result, 'android:@dimen/radius_md', choice='ds')
        document, _ = code.decide(document, result, 'web:--accent-blue', ds_id='color.brand.primary', choice='ds')
        self.assertEqual(schema_errors(document, DECISIONS_SCHEMA), [])
        self.assertEqual(code.validate_decisions(document), [])
        result = self.drift(document)
        text = {row['name']: row for row in result['findings']['valueMismatch']}
        self.assertEqual(text['--color-text-primary']['byMode'][0]['state'], 'decided')
        self.assertEqual(text['--color-text-primary']['byMode'][0]['decision']['choice'], 'code')
        self.assertEqual(result['summary']['states']['decided'], 3)

        changed = json.loads(json.dumps(self.index))
        for token in changed['tokens']:
            if token['id'] == 'web:--color-text-primary':
                token['value'] = '#333333'
            if token['id'] == 'android:@dimen/radius_md':
                token['value'] = '8dp'
        changed['tokens'] = [token for token in changed['tokens'] if token['id'] != 'web:--accent-blue']
        result = self.drift(document, changed)
        row = next(row for row in result['findings']['valueMismatch'] if row['name'] == '--color-text-primary')
        self.assertEqual((row['state'], row['byMode'][0]['state']), ('stale', 'stale'))
        past = {row['code']: row['state'] for row in result['decisions']}
        self.assertEqual(past, {'android:@dimen/radius_md': 'resolved', 'web:--accent-blue': 'gone'})

    def test_decide_refuses_what_it_cannot_record(self):
        result = self.drift(code.empty_decisions())
        with self.assertRaisesRegex(code.CodeIndexError, 'No drift'):
            code.decide(code.empty_decisions(), result, 'web:--color-surface', choice='ds')
        with self.assertRaisesRegex(code.CodeIndexError, 'needs --reason'):
            code.decide(code.empty_decisions(), result, 'web:--promo-pink', choice='intentional')
        with self.assertRaisesRegex(code.CodeIndexError, 'no drift in mode dark'):
            code.decide(code.empty_decisions(), result, 'web:--color-text-primary', mode='dark', choice='ds')
        with self.assertRaisesRegex(code.CodeIndexError, 'not compared'):
            code.decide(code.empty_decisions(), result, 'web:--color-text-primary', ds_id='color.info', choice='ds')
        with self.assertRaisesRegex(code.CodeIndexError, 'No recorded decision'):
            code.decide(code.empty_decisions(), result, 'web:--promo-pink', clear=True)

    def test_all_modes_replaces_mode_choices_and_clear_removes(self):
        result = self.drift(code.empty_decisions())
        document, _ = code.decide(code.empty_decisions(), result, 'web:--color-text-primary', mode='default',
                                  choice='code')
        document, change = code.decide(document, result, 'web:--color-text-primary', choice='ds')
        self.assertEqual(len(change['replaced']), 1)
        self.assertEqual([row['mode'] for row in document['decisions']], ['all'])
        document, change = code.decide(document, result, 'web:--color-text-primary', clear=True)
        self.assertEqual(document['decisions'], [])

    def test_import_merges_by_token_and_mode(self):
        result = self.drift(code.empty_decisions())
        current, _ = code.decide(code.empty_decisions(), result, 'web:--color-text-primary', mode='default',
                                 choice='code')
        current, _ = code.decide(current, result, 'android:@dimen/radius_md', choice='ds')
        incoming, _ = code.decide(code.empty_decisions(), result, 'web:--color-text-primary', mode='default',
                                  choice='ds')
        incoming, _ = code.decide(incoming, result, 'web:--promo-pink', choice='intentional', reason='Campaign')
        merged, change = code.import_decisions(current, incoming)
        choices = {row['code']: row['choice'] for row in merged['decisions']}
        self.assertEqual(choices, {'web:--color-text-primary': 'ds', 'android:@dimen/radius_md': 'ds',
                                   'web:--promo-pink': 'intentional'})
        self.assertEqual((len(change['added']), len(change['changed'])), (1, 1))

    def test_validate_decisions(self):
        row = {'code': 'web:a', 'ds': None, 'mode': 'all', 'choice': 'intentional', 'codeValues': ['#000000'],
               'dsValues': [], 'decidedAt': '2026-12-16'}
        errors = code.validate_decisions({'kind': 'drift-decisions', 'decisions': [row, dict(row)]})
        self.assertTrue(any('needs a reason' in error for error in errors))
        self.assertTrue(any('duplicate' in error for error in errors))

    def test_html_shows_choices_and_escapes(self):
        index = json.loads(json.dumps(self.index))
        index['tokens'].append(_token('<script>alert(1)</script>', '<script>alert(1)</script>', '#123456'))
        result = self.drift(code.empty_decisions(), index)
        document, _ = code.decide(code.empty_decisions(), result, 'web:--color-text-primary', choice='code',
                                  reason='Brand <b>ok</b>')
        page = code.drift_html(self.drift(document, index), {'date': '2026-12-16', 'registry': 'design/sources.json',
                                                             'roots': index['roots']})
        self.assertNotIn('<script>alert', page)
        self.assertEqual(page.count('<script'), 2)  # the data block and the page's own script
        self.assertIn('&lt;script&gt;', page)
        self.assertIn('\\u003cscript\\u003e', page)
        data = page.split('<script type="application/json" id="kk-data">')[1].split('</script>')[0]
        data = json.loads(data)
        keys = {item['key'] for item in data['items']}
        self.assertIn('web:--color-text-primary|color.text.primary|default', keys)
        self.assertIn('web:--promo-pink||all', keys)
        self.assertIn('data-key="web:--promo-pink||all"', page)
        self.assertIn('Brand &lt;b&gt;ok&lt;/b&gt;', page)
        self.assertIn('Code wins', page)
        self.assertIn('Designs use DS <code>color.text.primary</code>', page)
        self.assertIn('To do: update the DS', page)
        self.assertIn('background:#222222', page)
        self.assertNotIn('http', page.split('<footer>')[0].replace('https://', ''))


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

    def test_decide_preview_write_and_html(self):
        self.run_cli('index', '--project', str(self.project), '--root', 'web', '--platform', 'web', '--write')
        args = ('decide', '--project', str(self.project), '--code', 'web:--color-text-primary', '--choice', 'code',
                '--reason', 'Shipped')
        preview = self.run_cli(*args)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(json.loads(preview.stdout)['status'], 'preview')
        self.assertFalse((self.project / code.DECISIONS_PATH).exists())
        self.assertEqual(self.run_cli(*args, '--write').returncode, 0)
        both = self.run_cli('decide', '--project', str(self.project), '--code', 'web:--promo-pink')
        self.assertIn('--choice, or --clear', both.stderr)
        drift = self.run_cli('drift', '--project', str(self.project), '--html')
        self.assertEqual(drift.returncode, 0, drift.stderr)
        report = json.loads(drift.stdout)
        self.assertEqual(report['html'], code.HTML_PATH)
        self.assertEqual(report['summary']['states']['decided'], 1)
        self.assertIn('Code wins', (self.project / code.HTML_PATH).read_text(encoding='utf-8'))
        self.assertEqual(self.run_cli('validate', '--project', str(self.project)).returncode, 0)
        self.assertEqual(project.validate_drift_decisions(self.project), [])
        exported = self.project / 'exported.json'
        exported.write_text(json.dumps({'kind': 'drift-decisions', 'schemaVersion': '1.0.0', 'decisions': [
            {'code': 'web:--promo-pink', 'ds': None, 'mode': 'all', 'choice': 'intentional', 'reason': 'Campaign',
             'codeValues': ['#ff00aa'], 'dsValues': [], 'decidedAt': '2026-12-16'}]}), encoding='utf-8')
        mixed = self.run_cli('decide', '--project', str(self.project), '--import', str(exported), '--code', 'x')
        self.assertIn('--import goes alone', mixed.stderr)
        imported = self.run_cli('decide', '--project', str(self.project), '--import', str(exported), '--write')
        self.assertEqual(imported.returncode, 0, imported.stderr)
        self.assertEqual(len(json.loads(imported.stdout)['added']), 1)
        saved = json.loads((self.project / code.DECISIONS_PATH).read_text(encoding='utf-8'))
        self.assertEqual(len(saved['decisions']), 2)
        exported.write_text('{"kind": "drift-decisions", "decisions": "no"}', encoding='utf-8')
        bad = self.run_cli('decide', '--project', str(self.project), '--import', str(exported))
        self.assertIn('not a valid drift decisions file', bad.stderr)
        (self.project / code.DECISIONS_PATH).write_text('{"kind": "drift-decisions", "decisions": [{}]}',
                                                       encoding='utf-8')
        self.assertTrue(project.validate_drift_decisions(self.project))
        self.assertEqual(self.run_cli('validate', '--project', str(self.project)).returncode, 1)
        self.assertEqual(self.run_cli('drift', '--project', str(self.project)).returncode, 1)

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
