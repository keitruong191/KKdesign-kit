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
import kkdesign_native as native  # noqa: E402
import kkdesign_project as project  # noqa: E402
import kkdesign_sources as sources  # noqa: E402
from kkdesign_core import schema_errors  # noqa: E402

FIXTURE = ROOT / 'examples/code'
SCHEMA = ROOT / 'schemas/code-index.schema.json'
DECISIONS_SCHEMA = ROOT / 'schemas/drift-decisions.schema.json'
ROOTS = [('web', 'web', [], []), ('ios', 'ios', [], []), ('android', 'android', [], [])]
NATIVE_ROOTS = [('swift', 'ios', [], []), ('compose', 'android', [], []), ('web-js', 'web', [], [])]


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
        self.assertTrue(all(row['coverage'] == {'tokens': 'partial', 'components': 'partial'} for row in self.index['roots']))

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

    def test_oklch_custom_properties_match_oklch_tokens(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            (project / 'design').mkdir()
            (project / 'web').mkdir()
            (project / 'web/theme.css').write_text(
                ':root { --primary: oklch(0.577 0.245 27.325); --line: oklch(0.922 0 0); }\n'
                '.dark { --primary: oklch(0.704 0.191 22.216); --line: oklch(1 0 0 / 10%); }\n', encoding='utf-8')
            index = code.build_index(project, code.empty_index(), [('web', 'web', [], [])])[0]
            tokens = {row['name']: row for row in index['tokens']}
            self.assertEqual(tokens['--primary']['value'], '#e7000b')
            self.assertEqual(tokens['--line']['modes'], {'dark': '#ffffff1a'})
            registry = _registry([{'id': 'color.primary', 'name': 'primary', 'sourceId': 'ds', 'data': {
                '$type': 'color', '$value': {'colorSpace': 'oklch', 'components': [0.577, 0.245, 27.325]}}}])
            self.assertEqual(code.drift(index, registry)['summary']['dsTokens'], 1)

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
        record, tokens, _, skipped = code.scan_root(self.project, 'web', 'web')
        self.assertNotIn('web:--leak', {row['id'] for row in tokens})
        self.assertIn({'path': 'web/leak.css', 'reason': 'symbolic link not followed'}, skipped)

    def test_android_doctype_is_refused(self):
        values = self.project / 'android/res/values'
        values.mkdir(parents=True)
        (values / 'colors.xml').write_text('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "y">]>'
                                           '<resources><color name="a">#fff</color></resources>', encoding='utf-8')
        record, tokens, _, skipped = code.scan_root(self.project, 'android', 'android')
        self.assertEqual(tokens, [])
        self.assertEqual(skipped[0]['reason'], 'DOCTYPE or ENTITY declarations are not accepted')

    def test_validate_reports_unknown_root(self):
        index = code.empty_index()
        index['tokens'].append({'id': 'x:a', 'root': 'x', 'name': 'a', 'type': 'color', 'value': '#ffffff',
                                'file': 'x/a.css', 'line': 1})
        self.assertEqual(code.validate_index(index), ['token x:a points to unknown root x'])


class NativeHelperTests(unittest.TestCase):
    def test_comments_are_blanked_but_strings_kept(self):
        text = 'let a = "https://x" // Color(red: 1, green: 0, blue: 0)\n/* outer /* inner */ still */ let b = 1'
        clean = native.blank_comments(text)
        self.assertEqual(len(clean), len(text))
        self.assertIn('"https://x"', clean)
        self.assertNotIn('Color', clean)
        self.assertNotIn('still', clean)
        self.assertIn('let b = 1', clean)

    def test_swift_colors(self):
        cases = {
            'Color(red: 36/255, green: 87/255, blue: 166/255)': ('color', '#2457a6'),
            'Color(.sRGB, red: 1, green: 0, blue: 0, opacity: 0.5)': ('color', '#ff000080'),
            'UIColor(red: 1, green: 1, blue: 1, alpha: 1)': ('color', '#ffffff'),
            '#colorLiteral(red: 0, green: 0, blue: 0, alpha: 1)': ('color', '#000000'),
            'Color(hex: "#2457A6")': ('color', '#2457a6'),
            'Color(hex: 0x2457A6)': ('color', '#2457a6'),
            'Color(white: 0.5)': ('color', '#808080'),
            'Color("BrandPrimary")': ('alias', 'BrandPrimary'),
            'UIColor(named: "BrandPrimary")': ('alias', 'BrandPrimary'),
            'Color(hex: "#2457A6FF")': (None, None),  # 8 digits: ARGB or RGBA, not guessed
            'Color(red: 36, green: 87, blue: 166)': (None, None),  # out of the 0-1 range
            'Color(.sRGBLinear, red: 1, green: 0, blue: 0)': (None, None),
        }
        for text, expected in cases.items():
            found = list(native.color_calls(text, 'swift'))
            self.assertEqual((found[0][2], found[0][3]), expected, text)

    def test_kotlin_colors(self):
        cases = {
            'Color(0xFF2457A6)': ('color', '#2457a6'),
            'Color(0x802457A6)': ('color', '#2457a680'),
            'Color(0x2457A6)': ('color', '#2457a600'),  # an Int without alpha is transparent
            'Color(red = 0x24, green = 0x57, blue = 0xA6)': ('color', '#2457a6'),
            'Color(36, 87, 166)': ('color', '#2457a6'),
            'Color(1f, 0f, 0f, 0.5f)': ('color', '#ff000080'),
            'Color(android.graphics.Color.parseColor("#2457A6"))': ('color', '#2457a6'),
            'Color("#802457A6".toColorInt())': ('color', '#2457a680'),
            'colorResource(R.color.brand_primary)': ('alias', '@color/brand_primary'),
            'Color(red, green, blue)': (None, None),
            'Color(1f, 0, 0)': (None, None),
        }
        for text, expected in cases.items():
            found = list(native.color_calls(text, 'kotlin'))
            self.assertEqual((found[0][2], found[0][3]), expected, text)

    def test_declarations_skip_function_bodies_and_views(self):
        swift = ('enum Spacing { static let md: CGFloat = 16 }\n'
                 'struct Card: View {\n  let tint = Color(white: 1)\n  var body: some View {\n'
                 '    let inner = Color(white: 0)\n    return Text("x")\n  }\n}\n'
                 'func make() { let local = Color(white: 0.5) }\n')
        rows, _ = native.token_rows(native.blank_comments(swift), 'swift')
        self.assertEqual([(row['name'], row['value']) for row in rows], [('Spacing.md', '16pt')])
        kotlin = 'object Spacing { val md = 16.dp; val label = "x" }\nfun f() { val inner = 4.dp }\nval Top = 2.dp\n'
        rows, _ = native.token_rows(native.blank_comments(kotlin), 'kotlin')
        self.assertEqual([(row['name'], row['value']) for row in rows], [('Spacing.md', '16dp'), ('Top', '2dp')])

    def test_swift_numbers_need_a_dimension_name(self):
        rows, _ = native.token_rows('enum Limits { static let retries = 3 }\nenum Corner { static let md = 8.0 }\n',
                                    'swift')
        self.assertEqual([(row['name'], row['value']) for row in rows], [('Corner.md', '8pt')])

    def test_swift_app_logic_numbers_are_not_dimensions(self):
        swift = ('enum Layout {\n  static let pageSize = 20\n  static let maxPixelSize: CGFloat = 2048\n'
                 '  static let streamingBatchSize = 64\n  static let gutter: CGFloat = 12\n}\n'
                 'enum ImageCache { static let thumbnailSize: CGFloat = 120 }\n')
        rows, notes = native.token_rows(native.blank_comments(swift), 'swift')
        self.assertEqual([(row['name'], row['value']) for row in rows], [('Layout.gutter', '12pt')])
        self.assertTrue(any('app logic' in note for note in notes))

    def test_dynamic_colors_are_a_note(self):
        rows, notes = native.token_rows('extension Color { static let bg = UIColor { _ in .black } }', 'swift')
        self.assertEqual(rows, [])
        self.assertTrue(any('Dynamic colors' in note for note in notes))
        rows, notes = native.token_rows('extension Color { static let bg = Color(light: 1, dark: 2) }', 'swift')
        self.assertEqual(rows, [])
        self.assertTrue(any('Light/dark helpers' in note for note in notes))

    def test_swift_computed_light_dark_and_switch(self):
        swift = """
extension Color {
    static let neutral900 = Color(hex: "#1A1A1A")
    static var primary: Color { .adaptive(light: .neutral900, dark: neutral50) }
    static var accent: Color { return Color(light: Color(hex: "#2457A6"), dark: Palette.blue300) }
    static var body: Color {
        get { .neutral900 }
    }
}
enum Theme {
    static var text: Color { .neutral900 }
    static func spacing(_ token: SpacingToken) -> CGFloat {
        switch token {
        case .xs, .tight: 4
        case .md: return 12
        default: 0
        }
    }
    static func label(_ key: String) -> String { switch key { case .a: "x" } }
}
enum RadiusToken {
    case sm, md
    var value: CGFloat {
        switch self {
        case .sm: 4
        case .md:
            let base = 4
            return base * 2
        }
    }
}
struct Card: View { var body: some View { Text("x") } }
"""
        rows, notes = native.token_rows(native.blank_comments(swift), 'swift')
        brief = [(row['name'], row['kind'], row['value'], row['mode'], row.get('alternatives')) for row in rows]
        self.assertEqual(brief, [
            ('Color.neutral900', 'color', '#1a1a1a', 'default', None),
            ('Color.primary', 'alias', 'Color.neutral900', 'default', ['neutral900']),
            ('Color.primary', 'alias', 'Color.neutral50', 'dark', ['neutral50']),
            ('Color.accent', 'color', '#2457a6', 'default', None),
            ('Color.accent', 'alias', 'Palette.blue300', 'dark', None),
            ('Theme.text', 'alias', 'Theme.neutral900', 'default', ['Color.neutral900', 'neutral900']),
            ('Theme.spacing.xs', 'dimension', '4pt', 'default', None),
            ('Theme.spacing.tight', 'dimension', '4pt', 'default', None),
            ('Theme.spacing.md', 'dimension', '12pt', 'default', None),
            ('RadiusToken.sm', 'dimension', '4pt', 'default', None)])
        self.assertTrue(any('Switch cases' in note for note in notes))
        spans = native.definition_spans(native.blank_comments(swift), 'swift')
        self.assertTrue(any(swift[start:end].strip().startswith('.adaptive') for start, end in spans))

    def test_swift_semantic_tokens_resolve_in_the_index(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'App'
            root.mkdir()
            (root / 'Colors.swift').write_text(
                'extension Color {\n  static let neutral900 = Color(hex: "#1A1A1A")\n'
                '  static let neutral50 = Color(hex: "#F5F5F5")\n'
                '  static var primary: Color { .adaptive(light: .neutral900, dark: .neutral50) }\n}\n'
                'enum Theme { static var text: Color { .neutral900 } }\n', encoding='utf-8')
            index, _ = code.build_index(Path(folder), code.empty_index(), [('App', 'ios', [], [])])
        tokens = {row['id']: row for row in index['tokens']}
        primary = tokens['App:Color.primary']
        self.assertEqual((primary['value'], primary['modes'], primary['aliasOf']),
                         ('#1a1a1a', {'dark': '#f5f5f5'}, 'Color.neutral900'))
        self.assertEqual(tokens['App:Theme.text']['aliasOf'], 'Color.neutral900')

    def test_theme_leaves(self):
        text = ("import x from 'y'\nexport default {\n  colors: { brand: '#2457A6', ...x, fn: rgb(1), "
                "'quoted-key': \"#fff\" },\n  space: { 1: 4, neg: -2 },\n  t: `a${b}`,\n  method() { return 1 },\n}\n")
        leaves, skipped = native.theme_leaves(text)
        self.assertEqual([(path, value) for path, _, value, _ in leaves],
                         [(['colors', 'brand'], '#2457A6'), (['colors', 'quoted-key'], '#fff'),
                          (['space', '1'], '4'), (['space', 'neg'], '-2')])
        self.assertEqual(skipped, 4)

    def test_components(self):
        swift = ('struct Row<T>: View, Equatable { var body: some View { EmptyView() } }\n'
                 'struct Model: Codable {}\nstruct Row_Previews: PreviewProvider {}\n')
        self.assertEqual([name for name, _ in native.components(swift, 'swift')], ['Row'])
        kotlin = ('@Composable\nfun Card() {}\n@Composable\nprivate fun Inner() {}\n'
                  '@Preview(showBackground = true)\n@Composable\nfun CardPreview() {}\nfun Helper() {}\n'
                  '@Composable\ninternal fun Badge(text: String) {}\n')
        self.assertEqual([name for name, _ in native.components(kotlin, 'kotlin')], ['Card', 'Badge'])
        web = ('export default function Card() {}\nexport const Badge = () => null;\nexport const API_URL = "x";\n'
               'export class Modal {}\nfunction Local() {}\n')
        self.assertEqual([name for name, _ in native.components(web, 'js')], ['Card', 'Badge', 'Modal'])
        self.assertEqual(native.pascal_from_stem('promo-card'), 'PromoCard')
        self.assertIsNone(native.pascal_from_stem('index'))

    def test_web_components_exported_apart_from_their_declaration(self):
        def names(text):
            return [name for name, _ in native.components(text, 'js')]

        listed = ('import { Slot } from "radix-ui"\nfunction Card() {}\nconst CardTitle = () => null\n'
                  'const Base = () => null\nfunction Hidden() {}\nconst cardVariants = {}\n'
                  'type CardProps = {}\nconst CardContext = React.createContext<string>("")\n'
                  'export {\n  Card,\n  CardTitle, // note\n  Base as Button,\n  cardVariants,\n  Slot,\n'
                  '  CardContext,\n  type CardProps,\n}\n')
        self.assertEqual(names(code._js_clean(listed)), ['Card', 'CardTitle', 'Button'])
        self.assertEqual(native.components(listed, 'js')[0][1], listed.index('Card() {}'))
        self.assertEqual(names('function Card() {}\nexport { Card as default }\n'), ['Card'])
        self.assertEqual(names('function Card() {}\nexport default Card'), ['Card'])
        self.assertEqual(names('const Card = () => null;\nexport default React.memo(Card);\n'), ['Card'])
        self.assertEqual(names('export function Card() {}\nexport { Card }\n'), ['Card'])
        self.assertEqual(names('export { Card } from "./card"\nexport * from "./badge"\n'), [])
        self.assertEqual(names('import { Card } from "./card"\nexport { Card }\nexport default Card\n'), [])
        self.assertEqual(names('export const CardContext = createContext(null)\n'), [])


class NativeIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index, cls.report = code.build_index(FIXTURE, code.empty_index(), NATIVE_ROOTS)
        cls.tokens = {row['id']: row for row in cls.index['tokens']}
        cls.components = {row['id']: row for row in cls.index['components']}
        cls.result = code.drift(cls.index, fixture_registry())

    def test_index_matches_schema(self):
        self.assertEqual(self.index['schemaVersion'], '1.2.0')
        self.assertEqual(schema_errors(self.index, SCHEMA), [])
        self.assertEqual(code.validate_index(self.index), [])
        roots = {row['path']: row for row in self.index['roots']}
        self.assertEqual(roots['swift']['readers'], ['xcassets', 'swift', 'components'])
        self.assertTrue(all(row['confidence'] == 'heuristic' for row in self.index['tokens']))

    def test_swift_reader(self):
        self.assertEqual(self.tokens['swift:Color.brandPrimary']['value'], '#2457a6')
        self.assertEqual(self.tokens['swift:Color.brandPrimary']['line'], 5)
        self.assertEqual(self.tokens['swift:Color.link']['aliasOf'], 'Color.brandPrimary')
        self.assertEqual(self.tokens['swift:Spacing.md']['value'], '16pt')
        self.assertEqual(self.tokens['swift:Radius.md']['value'], '6pt')
        self.assertNotIn('swift:Strings.retries', self.tokens)
        self.assertFalse(any('old' in key.lower() or 'dynamic' in key.lower() for key in self.tokens))
        self.assertFalse(any('Test' in key for key in list(self.tokens) + list(self.components)))

    def test_compose_reader(self):
        scheme = self.tokens['compose:colorScheme.surface']
        self.assertEqual((scheme['value'], scheme['modes']), ('#ffffff', {'dark': '#181818'}))
        primary = self.tokens['compose:colorScheme.primary']
        self.assertEqual((primary['aliasOf'], primary['modes']), ('BrandPrimary', {'dark': '#5b8def'}))
        self.assertEqual(self.tokens['compose:TextPrimary']['value'], '#222222')
        self.assertEqual(self.tokens['compose:Spacing.space4']['value'], '16dp')
        self.assertNotIn('compose:Old', self.tokens)

    def test_js_theme_reader(self):
        self.assertEqual(self.tokens['web-js:colors.brand.primary']['value'], '#2457a6')
        self.assertEqual(self.tokens['web-js:colors.surface'], dict(self.tokens['web-js:colors.surface'],
                                                                    value='#111111', onlyMode='dark'))
        self.assertEqual(self.tokens['web-js:radii.md']['value'], '8px')
        self.assertEqual(self.tokens['web-js:colors.danger']['value'], '#d92d20')  # Tailwind DEFAULT dropped
        self.assertEqual(self.tokens['web-js:spacing.4']['value'], '1rem')
        self.assertNotIn('web-js:content', self.tokens)
        web = next(row for row in self.report['roots'] if row['path'] == 'web-js')
        self.assertTrue(any('not plain literals' in note for note in web['limitations']))

    def test_components_and_component_drift(self):
        self.assertEqual(sorted(row['name'] for row in self.index['components']),
                         ['PrimaryButton', 'PrimaryButton', 'PrimaryButton', 'PromoBanner', 'PromoCard', 'RatingStars'])
        findings = self.result['findings']
        self.assertEqual({row['name'] for row in findings['componentCodeOnly']},
                         {'PromoBanner', 'PromoCard', 'RatingStars'})
        self.assertEqual([row['ds'] for row in findings['componentDsUnused']], ['text.field'])
        self.assertEqual(self.result['summary']['componentsMatched'], 3)
        self.assertIn('Components only in code', code.drift_text(self.result))

    def test_native_drift(self):
        findings = self.result['findings']
        mismatch = {row['name'] for row in findings['valueMismatch']}
        self.assertEqual(mismatch, {'TextPrimary', 'colorScheme.surface', 'Color.danger', 'Radius.md', 'colors.info'})
        surface = next(row for row in findings['valueMismatch'] if row['name'] == 'colorScheme.surface')
        self.assertEqual([entry['mode'] for entry in surface['byMode'] if not entry['match']], ['dark'])
        self.assertTrue(all(row.get('confidence') == 'heuristic' for row in findings['valueMismatch']))
        self.assertEqual({row['name'] for row in findings['codeOnly']}, {'Palette.promoPink', 'colors.promo'})
        self.assertIn('[heuristic]', code.drift_text(self.result))

    def test_component_decisions(self):
        component = 'swift:component:PromoBanner'
        with self.assertRaisesRegex(code.CodeIndexError, 'ds .use a DS component. or intentional'):
            code.decide(code.empty_decisions(), self.result, component, choice='code')
        document, change = code.decide(code.empty_decisions(), self.result, component, choice='intentional',
                                       reason='Marketing only')
        self.assertEqual(change['recorded']['ds'], None)
        self.assertEqual(schema_errors(document, DECISIONS_SCHEMA), [])
        result = code.drift(self.index, fixture_registry(), decisions=document)
        row = next(row for row in result['findings']['componentCodeOnly'] if row['code'] == component)
        self.assertEqual(row['state'], 'decided')
        page = code.drift_html(result, {'date': '2026-12-16', 'registry': 'design/sources.json',
                                        'roots': self.index['roots'], 'decisions': document})
        self.assertIn('Components only in code', page)
        self.assertIn('App-specific on purpose', page)
        self.assertIn('Use a DS component', page)
        self.assertIn('heuristic</span>', page)
        gone = dict(self.index, components=[row for row in self.index['components'] if row['id'] != component])
        past = code.drift(gone, fixture_registry(), decisions=document)['decisions']
        self.assertEqual([(row['code'], row['state']) for row in past], [(component, 'gone')])

    def test_readers_can_be_limited_and_bad_readers_refused(self):
        record, tokens, components, _ = code.scan_root(FIXTURE, {'path': 'swift', 'platform': 'ios',
                                                                 'readers': ['components']})
        self.assertEqual((tokens, len(components)), ([], 2))
        self.assertEqual(record['readers'], ['components'])
        with self.assertRaisesRegex(code.CodeIndexError, 'do not apply to ios'):
            code.scan_root(FIXTURE, {'path': 'swift', 'platform': 'ios', 'readers': ['compose']})

    def test_theme_file_globs_and_component_globs(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / 'app/styles').mkdir(parents=True)
            (base / 'app/ui').mkdir(parents=True)
            (base / 'app/styles/palette.ts').write_text("export const p = { color: { ink: '#111111' } }", encoding='utf-8')
            (base / 'app/ui/Card.tsx').write_text('export function Card() { return null }', encoding='utf-8')
            _, tokens, components, _ = code.scan_root(base, 'app', 'web')
            self.assertEqual((tokens, components), ([], []))
            _, tokens, components, _ = code.scan_root(base, 'app', 'web', theme_files=['app/styles/*.ts'],
                                                      component_dirs=['app/ui/**'])
            self.assertEqual([row['id'] for row in tokens], ['app:color.ink'])
            self.assertEqual([row['id'] for row in components], ['app:component:Card'])

    def test_old_schema_index_is_read_and_upgraded(self):
        old, _ = code.build_index(FIXTURE, code.empty_index(), ROOTS)
        old['schemaVersion'] = '1.0.0'
        old.pop('components')
        for row in old['tokens']:
            row.pop('reader', None)
            row.pop('confidence', None)
        for row in old['roots']:
            for key in ('readers', 'themeFiles', 'componentDirs'):
                row.pop(key)
            row['coverage'] = {'tokens': 'partial'}
        self.assertEqual(schema_errors(old, SCHEMA), [])
        self.assertEqual(code.validate_index(old), [])
        self.assertTrue(code.drift(old, fixture_registry())['findings']['valueMismatch'])
        upgraded, report = code.build_index(FIXTURE, old, [row for row in old['roots']])
        self.assertEqual((upgraded['schemaVersion'], report['upgraded']), ('1.2.0', 'schemaVersion 1.0.0 -> 1.2.0'))
        self.assertEqual(upgraded['roots'][0]['readers'], ['android-xml', 'compose', 'components'])
        self.assertEqual(code.validate_index(dict(old, schemaVersion='2.0.0'))[0][:13], 'schemaVersion')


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

    def test_native_roots_readers_and_components(self):
        for name in ('swift', 'compose'):
            shutil.copytree(FIXTURE / name, self.project / name)
        bad = self.run_cli('index', '--project', str(self.project), '--root', 'swift', '--platform', 'ios',
                           '--readers', 'css')
        self.assertIn('None of --readers css applies', bad.stderr)
        unknown = self.run_cli('index', '--project', str(self.project), '--root', 'swift', '--platform', 'ios',
                               '--readers', 'kotlin')
        self.assertIn('Unknown reader', unknown.stderr)
        alone = self.run_cli('index', '--project', str(self.project), '--readers', 'swift')
        self.assertIn('go with --root', alone.stderr)
        written = self.run_cli('index', '--project', str(self.project), '--root', 'swift', '--platform', 'ios',
                               '--root', 'compose', '--platform', 'android', '--readers', 'swift,compose,components',
                               '--write')
        self.assertEqual(written.returncode, 0, written.stderr)
        report = json.loads(written.stdout)
        self.assertEqual([row['readers'] for row in report['roots']],
                         [['swift', 'components'], ['compose', 'components']])
        self.assertIn('swift:component:PromoBanner', report['componentChanges']['added'])
        rerun = json.loads(self.run_cli('index', '--project', str(self.project)).stdout)
        self.assertEqual(rerun['changeCounts'], {'added': 0, 'removed': 0, 'changed': 0})
        self.assertEqual({row['path']: row['readers'] for row in rerun['roots']}['swift'], ['swift', 'components'])
        decided = self.run_cli('decide', '--project', str(self.project), '--code', 'compose:component:RatingStars',
                               '--choice', 'ds', '--write')
        self.assertEqual(decided.returncode, 0, decided.stderr)
        drift = self.run_cli('drift', '--project', str(self.project), '--html', '--format', 'text')
        self.assertIn('`RatingStars`', drift.stdout)
        self.assertIn('use a ds component', drift.stdout)
        self.assertEqual(self.run_cli('validate', '--project', str(self.project)).returncode, 0)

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


class RelationTests(unittest.TestCase):
    FILES = {
        'src/components/ui/button.tsx': 'function Button() { return <button /> }\nexport { Button }\n',
        'src/components/ui/card.tsx': 'import * as React from "react"\nexport function Card() { return <div /> }\n'
                                      'export const CardTitle = () => <h3 />\n',
        'src/components/ui/index.ts': 'export * from "./button"\n',
        'src/components/table.tsx': (
            'import { Button as Action } from "@/components/ui/button"\nimport { Card } from "./ui/card"\n'
            'import { Star } from "icons"\nimport { Chip } from "@acme/ui"\n'
            '// <CardTitle /> in a comment\nconst note = "Handle"\n'
            'const columns = [{ cell: () => <Handle /> }]\n'
            'function Handle() { const ref = useRef<CardTitle>(null); return <Action ref={ref} /> }\n'
            'function Unused() { return <Missing /> }\n'
            'export function Table() { return <Card icon={Star}><Star /><Chip />{render(columns)}</Card> }\n'
            'function usePlain() { throw new Error("only within <Card />") }\n'
            'export const Quote = () => { usePlain(); return <p>Don\'t <Card /> or you can\'t</p> }\n'
            'export const Hint = () => { usePlain(); return <p /> }\n'
            'export const Plain = () => <p title="columns">Handle.columns</p>\n'),
        'src/components/loop.tsx': 'export const LoopA = () => <LoopB />\nexport const LoopB = () => <LoopA />\n',
        'src/components/logo.vue': '<template><i /></template>\n',
        'src/features/login/login-form.tsx': (
            'import { Button } from "@/components/ui"\nimport * as UI from "../../components/ui/card"\n'
            'export default () => <UI.Card><UI.CardTitle /><Button /></UI.Card>\n'),
        'src/app/login/page.tsx': ('import Form from "../../features/login/login-form"\n'
                                   'export default function Page() { return <Form /> }\n'),
        'src/app/home/page.tsx': ('import { Table } from "@/components/table"\nimport { Gone } from "@/components/gone"\n'
                                  'export default function Page() { return <><Table /><Gone /></> }\n'),
        'src/app/team/components/table.tsx': 'export function Table() { return <CardTitle2 /> }\n'
                                             'export const CardTitle2 = () => <b />\n',
        'src/app/team/page.tsx': 'import { Table } from "./components/table"\n'
                                 'export default function TeamPage() { return <Table /> }\n',
        'src/app/icons.tsx': 'export const Dot = () => <svg />\n',
        'src/app/home/page.test.tsx': 'import { Table } from "@/components/table"\n'
                                      'export const TablePage = () => <Table />\n',
    }

    TABLE = 'src:component:src/components/table.tsx#Table'

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.project = Path(cls.temporary.name).resolve()
        (cls.project / 'design').mkdir()
        for name, text in cls.FILES.items():
            path = cls.project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
        cls.index, cls.report = code.build_index(cls.project, code.empty_index(), [('src', 'web')], ['@acme/*'])
        cls.rows = {row['id']: row for row in cls.index['components']}

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def uses(self, identifier):
        return self.rows[identifier]['uses']

    def test_index_records_what_each_component_uses(self):
        self.assertEqual(schema_errors(self.index, SCHEMA), [])
        self.assertEqual(code.validate_index(self.index), [])
        table = self.rows[self.TABLE]
        self.assertEqual(table['uses'], ['src:component:Button', 'src:component:Card'])  # Button through a helper
        self.assertEqual(table['packageUses'], ['@acme/ui#Chip'])
        self.assertEqual(self.uses('src:component:Plain'), [])  # helper names in text and strings
        self.assertEqual(self.uses('src:component:Hint'), [])  # a tag named in an error message
        self.assertEqual(self.uses('src:component:Quote'), ['src:component:Card'])  # apostrophes are no strings
        self.assertEqual(self.uses('src:component:LoopA'), ['src:component:LoopB'])
        self.assertNotIn('uses', self.rows['src:component:Logo'] if 'src:component:Logo' in self.rows else {})
        self.assertEqual(self.report['roots'][0]['pages'], 4)

    def test_pages_and_import_forms(self):
        pages = {key: row for key, row in self.rows.items() if row.get('role') == 'page'}
        form = 'src:page:src/features/login/login-form.tsx#LoginForm'
        self.assertEqual(sorted(pages), ['src:page:src/app/home/page.tsx#Page', 'src:page:src/app/login/page.tsx#Page',
                                         'src:page:src/app/team/page.tsx#TeamPage', form])  # not the unused icon, not the test file
        self.assertEqual(pages[form]['uses'], ['src:component:Button', 'src:component:Card',
                                               'src:component:CardTitle'])  # barrel file and namespace import
        self.assertEqual(pages['src:page:src/app/login/page.tsx#Page']['uses'], [form])
        self.assertEqual(pages['src:page:src/app/home/page.tsx#Page']['uses'], [self.TABLE])
        self.assertTrue(any(note.startswith('1 component use(s) could not be linked')
                            for note in self.index['roots'][0]['limitations']))

    def test_same_name_in_two_files_keeps_two_trees(self):
        # The first file (by path) gives the name its id; the other is a tree-only row.
        self.assertEqual(self.rows['src:component:Table']['file'], 'src/app/team/components/table.tsx')
        other = self.rows['src:component:src/components/table.tsx#Table']
        self.assertEqual((other['role'], other['packageUses']), ('duplicate', ['@acme/ui#Chip']))
        self.assertEqual(self.uses('src:page:src/app/team/page.tsx#TeamPage'), ['src:component:Table'])

    def test_pages_stay_out_of_drift(self):
        registry = DriftOptionTests.registry(['Button', 'Card'])
        result = code.drift(self.index, registry)
        self.assertFalse(any(':page:' in row['code'] for row in result['findings']['componentCodeOnly']))
        plain = dict(self.index, components=[row for row in self.index['components'] if not row.get('role')])
        self.assertEqual(code.drift(plain, registry), result)

    def test_validate_reports_a_use_of_an_unknown_component(self):
        broken = dict(self.index, components=[row for row in self.index['components']
                                              if row['id'] != 'src:component:Card'])
        self.assertTrue(any('uses unknown component src:component:Card' in error
                            for error in code.validate_index(broken)))

    def test_tree_both_ways(self):
        relations = code.relations
        made = relations.text(relations.query(self.index, component='src/app/home/page.tsx'))
        self.assertEqual(made, 'Page  src/app/home/page.tsx:3\n└─ Table  src/components/table.tsx:10\n   ├─ Button\n   ├─ Card\n'
                               '   └─ Chip  (@acme/ui)\n')
        used = relations.query(self.index, used_by='Button')
        self.assertEqual((used['direct'], used['total'], len(used['pages'])), (2, 4, 3))
        self.assertEqual([child['name'] for child in used['tree']['children']], ['LoginForm', 'Table'])
        self.assertEqual(relations.query(self.index, used_by='Chip')['total'], 2)
        loop = relations.text(relations.query(self.index, component='LoopA'))
        self.assertIn('└─ LoopB\n   └─ LoopA (*)', loop)
        cut = relations.text(relations.query(self.index, component='src/app/login/page.tsx', depth=1))
        self.assertIn('└─ LoginForm  src/features/login/login-form.tsx:3 (+3)', cut)

    def test_tree_overview_and_errors(self):
        relations = code.relations
        overview = relations.query(self.index)
        self.assertEqual([row['file'] for row in overview['pages']],
                         ['src/app/home/page.tsx', 'src/app/login/page.tsx', 'src/app/team/page.tsx'])
        self.assertEqual([(row['name'], row['usedBy']) for row in overview['mostUsed'][:2]], [('Card', 3), ('Button', 2)])
        self.assertIn('Used in the most places:', relations.text(overview))
        for query, message in ((dict(component='Page'), 'fits several'), (dict(component='Buton'), 'did you mean Button'),
                               (dict(component='A', used_by='B'), 'not both'), (dict(depth=0), 'depth')):
            with self.assertRaisesRegex(ValueError, message):
                relations.query(self.index, **query)
        with self.assertRaisesRegex(ValueError, 'no component relations'):
            relations.query(code.empty_index())

    def test_command(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory).resolve() / 'app'
            shutil.copytree(self.project, project)
            (project / 'design/conformance.json').write_text(
                json.dumps({'schemaVersion': '1.0.0', 'kind': 'conformance-config',
                            'components': {'modules': ['@acme/ui']}}), encoding='utf-8')

            def run(*args):
                return subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/kkdesign_code.py'), *args,
                                       '--project', str(project)], capture_output=True, text=True, encoding='utf-8')

            written = run('index', '--root', 'src', '--platform', 'web', '--write')
            self.assertEqual(written.returncode, 0, written.stderr)
            self.assertIn('├─ Button', run('tree', '--component', self.TABLE).stdout)
            found = json.loads(run('tree', '--used-by', 'Chip', '--format', 'json').stdout)
            self.assertEqual(found['tree']['children'][0]['name'], 'Table')
            self.assertEqual(run('tree', '--component', 'Nope').returncode, 1)
            self.assertEqual(run('validate').returncode, 0)


class DriftOptionTests(unittest.TestCase):
    @staticmethod
    def registry(names):
        return {'assets': {'tokens': [], 'modes': [], 'variants': [],
                           'components': [{'id': str(number), 'name': name, 'data': {}}
                                          for number, name in enumerate(names)]}}

    @staticmethod
    def index(components, tokens=()):
        return {'tokens': list(tokens), 'roots': [],
                'components': [{'id': 'ios:component:' + name, 'name': name} for name in components]}

    def test_component_prefixes_suffixes_and_slash_names(self):
        index = self.index(['XXButton', 'XXToastView', 'XXDropDownSelector', 'Avatar'])
        registry = self.registry(['Button', 'Toast', 'Forms/Dropdown', 'Avatar'])
        plain = code.drift(index, registry)
        self.assertEqual(plain['summary']['componentsMatched'], 1)
        result = code.drift(index, registry, prefixes=['XX'])
        self.assertEqual(result['summary']['componentsMatched'], 4)
        self.assertEqual(result['findings']['componentDsUnused'], [])
        self.assertEqual(code.strip_prefix('XXLabel', ['XX']), 'Label')
        self.assertEqual(code.strip_prefix('XXL', ['XX']), 'XXL')
        self.assertEqual(code.strip_prefix('Xxtra', ['XX']), 'Xxtra')

    def test_parts_of_a_matched_web_component_are_not_listed(self):
        def row(name, file):
            return {'id': 'web:component:' + name, 'root': 'src', 'name': name, 'file': file, 'line': 1}

        index = dict(self.index([]), components=[
            row('Card', 'src/card.tsx'), row('CardHeader', 'src/card.tsx'), row('Cardinal', 'src/card.tsx'),
            row('CardGallery', 'src/gallery.tsx'), row('AlertBox', 'src/alert.tsx')])
        result = code.drift(index, self.registry(['Card', 'Alert']))
        self.assertEqual(sorted(item['name'] for item in result['findings']['componentCodeOnly']),
                         ['AlertBox', 'CardGallery', 'Cardinal'])
        self.assertEqual((result['summary']['componentsMatched'], result['summary']['componentParts']), (1, 1))
        self.assertIn('1 more are parts of a matched component', code.drift_text(result))
        swift = dict(index, components=[dict(item, file='Card.swift') for item in index['components'][:2]])
        self.assertEqual(code.drift(swift, self.registry(['Card']))['summary']['componentParts'], 0)

    def test_prefix_hint(self):
        index = self.index(['ABButton', 'ABToast', 'ABCard', 'ABChip', 'Spacer'])
        result = code.drift(index, self.registry(['Button', 'Toast', 'Card', 'Chip']))
        self.assertTrue(any('start with "AB"' in note and 'ABButton' in note for note in result['limitations']))
        result = code.drift(index, self.registry(['Button']), prefixes=['AB'])
        self.assertFalse(any('componentPrefixes' in note for note in result['limitations']))

    def test_exclude_globs(self):
        tokens = [{'id': 'ios:Layout.pageSize', 'name': 'Layout.pageSize', 'type': 'dimension', 'value': '20pt'},
                  {'id': 'ios:Layout.gutter', 'name': 'Layout.gutter', 'type': 'dimension', 'value': '12pt'}]
        index = self.index(['DebugPanel', 'Button'], tokens)
        result = code.drift(index, self.registry(['Button']), exclude=['*pagesize', 'ios:component:Debug*'])
        self.assertEqual([row['name'] for row in result['findings']['codeOnly']], ['Layout.gutter'])
        self.assertEqual(result['findings']['componentCodeOnly'], [])
        self.assertEqual(result['summary']['excluded'], 2)
        self.assertIn('left out by drift.exclude', code.drift_text(result))
