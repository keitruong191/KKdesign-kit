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
import kkdesign_conform as conform
import kkdesign_project as project

SCRIPT = ROOT / 'scripts/kkdesign_conform.py'


def _token(identity, data, name=None, source='ds'):
    return {'id': identity, 'name': name or identity, 'sourceId': source, 'data': data}


def _registry(tokens=(), components=()):
    assets = {'tokens': list(tokens), 'styles': [], 'components': list(components), 'variants': [], 'modes': []}
    return {
        'schemaVersion': '1.0.0', 'kind': 'source-registry',
        'sources': [{'id': 'ds', 'provider': 'local', 'location': 'ds', 'revision': 'local:0',
                     'contentHash': '0' * 64, 'capturedAt': '2026-01-01T00:00:00Z',
                     'coverage': {key: 'available' if assets[key] else 'empty' for key in assets},
                     'limitations': [], 'assets': assets}],
        'assets': assets, 'precedence': 'later-source-wins', 'overrides': []}


BASE_TOKENS = [
    _token('color.brand', {'$type': 'color', '$value': '#2457A6'}),
    _token('color.surface', {'$type': 'color', '$value': '#FFFFFF'}),
    _token('space.2', {'$type': 'dimension', '$value': '8px'}),
    _token('space.4', {'$type': 'dimension', '$value': '1rem'}),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()

    def tearDown(self):
        self.temp.cleanup()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def run_check(self, files, tokens=BASE_TOKENS, config=None, components=()):
        paths = [self.write(rel, text) for rel, text in files.items()]
        return conform.check(paths, self.root, _registry(tokens, components), conform.load_config(None)
                             if config is None else self._config(config))

    def _config(self, document):
        path = self.write('design/conformance.json', json.dumps(
            dict({'schemaVersion': '1.0.0', 'kind': 'conformance-config'}, **document)))
        return conform.load_config(path)

    @staticmethod
    def brief(report):
        return [(finding['path'], finding['line'], finding['ruleId'], finding['value'])
                for finding in report['findings']]


class ValueTests(unittest.TestCase):
    def test_color_forms_normalize_to_lower_hex(self):
        self.assertEqual(conform.normalize_color('#ABC'), '#aabbcc')
        self.assertEqual(conform.normalize_color('#2457A6FF'), '#2457a6')
        self.assertEqual(conform.normalize_color('#2457a680'), '#2457a680')
        self.assertEqual(conform.normalize_color('rgb(36, 87, 166)'), '#2457a6')
        self.assertEqual(conform.normalize_color('rgb(36 87 166 / 50%)'), '#2457a680')
        self.assertEqual(conform.normalize_color('rgba(100%, 0%, 0%, 1)'), '#ff0000')
        self.assertEqual(conform.normalize_color('hsl(0, 0%, 100%)'), '#ffffff')
        self.assertEqual(conform.normalize_color('hsl(120deg 100% 25%)'), '#008000')
        for text in ('#12345', 'red', 'rgb(1,2)', 'var(--x)', None):
            self.assertIsNone(conform.normalize_color(text))

    def test_oklch_and_oklab_convert_to_srgb_hex(self):
        cases = {
            'oklch(1 0 0)': '#ffffff',
            'oklch(0 0 0)': '#000000',
            'oklch(0.62796 0.25768 29.2339)': '#ff0000',
            'oklch(0.86644 0.29483 142.4953)': '#00ff00',
            'oklch(0.45201 0.31321 264.052)': '#0000ff',
            'oklab(0.62796 0.22486 0.12585)': '#ff0000',
            'oklch(0.145 0 0)': '#0a0a0a',               # shadcn/ui neutral foreground
            'oklch(0.577 0.245 27.325)': '#e7000b',      # Tailwind red-600: outside sRGB, clipped
            'oklch(54.6% 0.245 262.881)': '#155dfc',     # Tailwind blue-600
            'OKLCH(62.796% 64.42% 29.2339deg)': '#ff0000',
            'oklch(0.62796 0.25768 0.0812053turn)': '#ff0000',
            'oklch(0.62796 0.25768 -330.7661)': '#ff0000',
            'oklch(1 0 none / 10%)': '#ffffff1a',
            'oklch(0.62796_0.25768_29.2339_/_0.5)': '#ff000080',
        }
        for text, expected in cases.items():
            self.assertEqual(conform.normalize_color(text), expected, text)
        self.assertEqual(conform.normalize_color('rgb(36_87_166)'), '#2457a6')
        for text in ('oklch(0.6 0.2)', 'oklch(0.6 0.2 20px)', 'oklch(0.6deg 0.2 20)', 'oklch(0.6 0.2 20%)',
                     'oklch(nan 0 0)', 'oklch(from red l c h)', 'oklch(var(--l) 0.2 20)', 'lch(50 20 20)'):
            self.assertIsNone(conform.normalize_color(text), text)

    def test_oklch_token_values(self):
        tokens = [
            _token('color.text', {'$type': 'color', '$value': 'oklch(0.577 0.245 27.325)'}),
            _token('color.ink', {'$type': 'color', '$value': {'colorSpace': 'oklch', 'components': [0.145, 0, 'none']}}),
            _token('color.line', {'$type': 'color', '$value': {'colorSpace': 'oklab', 'components': [1, 0, 0],
                                                               'alpha': 0.1}}),
            _token('color.hex', {'$type': 'color', '$value': {'colorSpace': 'oklch', 'components': [0.5, 0, 0],
                                                              'hex': '#2457A6'}}),
        ]
        context = conform.build_context(_registry(tokens), conform.load_config(None))
        self.assertEqual(sorted(context['colors']), ['#0a0a0a', '#2457a6', '#e7000b', '#ffffff1a'])

    def test_token_values_in_every_registry_shape(self):
        tokens = [
            _token('figma-1', {'resolvedType': 'COLOR', 'valuesByMode': {
                'light': {'r': 1, 'g': 1, 'b': 1, 'a': 1},
                'dark': {'type': 'VARIABLE_ALIAS', 'id': 'figma-2'}}}, name='color/surface'),
            _token('figma-2', {'resolvedType': 'COLOR', 'valuesByMode': {'m': {'r': 0, 'g': 0, 'b': 0, 'a': 1}}},
                   name='color/ink'),
            _token('color/brand/primary', {'resolvedValue': '#2457A6'}),
            _token('dtcg.object', {'$type': 'color', '$value': {'colorSpace': 'srgb', 'components': [1, 0, 0]}}),
            _token('dtcg.alias', {'$type': 'color', '$value': '{dtcg.object}'}),
            _token('space/200', {'resolvedValue': '8'}),
            _token('figma-gap', {'resolvedType': 'FLOAT', 'scopes': ['GAP'], 'valuesByMode': {'m': 12}},
                   name='layout/stack'),
            _token('size.dimension', {'$type': 'dimension', '$value': {'value': 1.5, 'unit': 'rem'}},
                   name='spacing large'),
            _token('radius.card', {'$type': 'dimension', '$value': '12px'}),
            _token('type.size.title', {'$type': 'dimension', '$value': '28px'}),
        ]
        context = conform.build_context(_registry(tokens), conform.load_config(None))
        self.assertEqual(sorted(context['colors']), ['#000000', '#2457a6', '#ff0000', '#ffffff'])
        self.assertEqual([token['id'] for token in context['colors']['#000000']], ['figma-1', 'figma-2'])
        self.assertEqual([token['id'] for token in context['colors']['#ff0000']], ['dtcg.object', 'dtcg.alias'])
        self.assertEqual(sorted(context['scale']), [8.0, 12.0, 24.0])
        self.assertNotIn(28.0, context['scale'])


class RuleTests(Base):
    def test_css_rules_and_token_definitions(self):
        report = self.run_check({'app.css': (
            ':root { --brand: #2457A6; $legacy: #123456; }\n'
            '#fff, .a:hover { color: #2457a6; background: RGB(255, 255, 255); }\n'
            '.b { padding: 0 1rem 13px auto; margin: -8px calc(8px + 3px) var(--x); gap: 0.5rem !important; }\n'
            '/* color: #abcdef; padding: 3px */\n'
            '@media (min-width: 600px) { .c { border-color: #ABCDEF; margin-top: 2em; } }\n')})
        self.assertEqual(self.brief(report), [
            ('app.css', 2, 'raw-color-has-token', '#2457a6'),
            ('app.css', 2, 'raw-color-has-token', 'RGB(255, 255, 255)'),
            ('app.css', 3, 'spacing-off-scale', '13px'),
            ('app.css', 5, 'color-off-palette', '#ABCDEF'),
        ])
        first = report['findings'][0]
        self.assertEqual((first['column'], first['endColumn']), (25, 32))
        self.assertEqual(first['suggestion'], {'tokens': [{'id': 'color.brand', 'name': 'color.brand',
                                                           'sourceId': 'ds'}]})
        spacing = report['findings'][2]
        self.assertEqual([step['value'] for step in spacing['suggestion']['nearest']], ['8px', '16px'])
        self.assertEqual(report['summary'], {'note': 1, 'warning': 3, 'error': 0, 'suppressed': 0})

    def test_oklch_literals_are_checked(self):
        tokens = BASE_TOKENS + [_token('color.danger', {'$type': 'color', '$value': 'oklch(0.577 0.245 27.325)'})]
        report = self.run_check({
            'src/a.css': ':root { --rogue: oklch(0.7 0.2 150); }\n'
                         '.a { color: oklch(0.6 0.2 20); }\n'
                         '.b { color: oklch(0.577 0.245 27.325); }\n'
                         '.c { color: #e7000b; }\n'
                         '.d { color: oklch(0.467 0.139 259); }\n',  # one step per channel from #2457A6
            'src/b.tsx': 'export const B = () => <p className="bg-[oklch(0.6_0.2_20)]" />\n'}, tokens)
        found = [(item['path'], item['line'], item['ruleId'],
                  [token['id'] for token in item.get('suggestion', {}).get('tokens', [])])
                 for item in report['findings']]
        self.assertEqual(found, [
            ('src/a.css', 2, 'color-off-palette', []),
            ('src/a.css', 3, 'raw-color-has-token', ['color.danger']),
            ('src/a.css', 4, 'raw-color-has-token', ['color.danger']),
            ('src/a.css', 5, 'raw-color-has-token', ['color.brand']),
            ('src/b.tsx', 1, 'color-off-palette', [])])

    def test_jsx_strings_styles_and_false_positive_guards(self):
        report = self.run_check({'src/Screen.tsx': (
            "import React, { useState } from 'react';\n"
            "// a comment with #2457A6 and don't\n"
            "export function Screen(): JSX.Element {\n"
            "  const [open] = useState<Item>(false);\n"
            "  return (<div style={{ padding: 13, marginTop: '16px', gap: '0.25rem', color: '#2457a6' }}>\n"
            "    <p>Don't stop: #ffffff is text</p>\n"
            "    <a href=\"#add\" className=\"bg-[#123456]\">Add</a>\n"
            "    <span style={{ paddingHorizontal: 8, margin: '0 auto' }} />\n"
            "  </div>);\n"
            "}\n"
            "const Box = styled.div`\n  padding: 10px 8px;\n  color: #fff;\n`;\n")})
        self.assertEqual(self.brief(report), [
            ('src/Screen.tsx', 5, 'spacing-off-scale', '13'),
            ('src/Screen.tsx', 5, 'spacing-off-scale', "0.25rem"),
            ('src/Screen.tsx', 5, 'raw-color-has-token', '#2457a6'),
            ('src/Screen.tsx', 7, 'color-off-palette', '#123456'),
            ('src/Screen.tsx', 12, 'spacing-off-scale', '10px'),
            ('src/Screen.tsx', 13, 'raw-color-has-token', '#fff'),
        ])

    def test_html_style_blocks_attributes_and_scripts(self):
        report = self.write('page.html', (
            '<!doctype html><html><head><style>\n.x { padding: 6px; }\n</style></head>\n'
            '<body style="background: #FFFFFF">\n'
            '<a href="#cafe" id="fade">Link</a>\n'
            '<svg><path fill="#2457A6" d="M0"/></svg>\n'
            '<script>document.body.style.color = "#bad";</script>\n'
            '</body></html>\n'))
        result = conform.check([report], self.root, _registry(BASE_TOKENS), conform.load_config(None))
        self.assertEqual(self.brief(result), [
            ('page.html', 2, 'spacing-off-scale', '6px'),
            ('page.html', 4, 'raw-color-has-token', '#FFFFFF'),
            ('page.html', 6, 'raw-color-has-token', '#2457A6'),
            ('page.html', 7, 'color-off-palette', '#bad'),
        ])

    def test_vue_single_file_component(self):
        config = {'components': {'modules': ['@acme/ui']}}
        report = self.run_check({'src/Panel.vue': (
            '<template>\n  <AcmeCard :style="{ padding: \'20px\' }">\n    <VDialog />\n  </AcmeCard>\n'
            '</template>\n<script setup>\nimport { AcmeCard } from \'@acme/ui\';\n'
            'import { VDialog } from \'vuetify/components\';\nconst accent = \'#2457A6\';\n</script>\n'
            '<style scoped>\n.panel { margin: 5px; }\n</style>\n')}, config=config)
        self.assertEqual(self.brief(report), [
            ('src/Panel.vue', 3, 'component-outside-ds', 'VDialog'),
            ('src/Panel.vue', 9, 'raw-color-has-token', '#2457A6'),
            ('src/Panel.vue', 12, 'spacing-off-scale', '5px'),
        ])

    def test_component_rule_modules_relative_imports_and_allow_lists(self):
        config = {'components': {'modules': ['@acme/ui', '@acme/ui/*'], 'allow': ['Tooltip'],
                                 'allowModules': ['@acme/router']}}
        text = ("import { Button } from '@acme/ui';\nimport Icon from '@acme/ui/icon';\n"
                "import { Modal as Dialog, Tooltip } from '@mui/material';\nimport * as Mui from '@mui/x';\n"
                "import Link from 'next/link';\nimport { Route } from '@acme/router';\n"
                "import { Row } from './Row';\nimport { Badge } from 'synthetic-badges';\n"
                "export const A = () => (<>\n  <Button /><Icon /><Dialog /><Tooltip /><Mui.Grid />\n"
                "  <Link /><Route /><Row /><Local /><Badge />\n</>);\n")
        report = self.run_check({'a.jsx': text}, config=config,
                                components=[{'id': 'c1', 'name': 'Badge', 'sourceId': 'ds', 'data': {}}])
        self.assertEqual([(finding['line'], finding['value']) for finding in report['findings']],
                         [(10, 'Dialog'), (10, 'Mui')])
        self.assertIn('"@mui/material"', report['findings'][0]['message'])

    def test_rules_without_inputs_are_reported_not_run(self):
        report = self.run_check({'a.css': '.a { color: #123; padding: 3px; }'}, tokens=[])
        reasons = {rule['id']: rule.get('reason') for rule in report['rules'] if not rule['enabled']}
        self.assertEqual(sorted(reasons), sorted(conform.RULES))
        self.assertIn('components.modules', reasons['component-outside-ds'])
        self.assertEqual(report['findings'], [])
        scale_only = self.run_check({'b.css': '.a { padding: 3px 4px; }'}, tokens=[],
                                    config={'spacing': {'scale': [4, '0.5rem']}})
        self.assertEqual(self.brief(scale_only), [('b.css', 1, 'spacing-off-scale', '3px')])

    def test_rule_levels_and_off(self):
        report = self.run_check({'a.css': '.a { color: #2457A6; background: #010203; padding: 3px; }'},
                                config={'rules': {'raw-color-has-token': 'error', 'color-off-palette': 'off'}})
        self.assertEqual([(finding['ruleId'], finding['level']) for finding in report['findings']],
                         [('raw-color-has-token', 'error'), ('spacing-off-scale', 'warning')])
        self.assertEqual(conform.exit_code(report, 'error'), 1)
        self.assertEqual(conform.exit_code(report, 'none'), 0)
        only_notes = self.run_check({'b.css': '.b { color: #010203; }'})
        self.assertEqual(conform.exit_code(only_notes, 'warning'), 0)
        self.assertEqual(conform.exit_code(only_notes, 'note'), 1)


class NativeRuleTests(Base):
    def test_swift_colors_spacing_and_definitions(self):
        report = self.run_check({'ios/Theme.swift': (
            'extension Color {\n    static let brand = Color(red: 36/255, green: 87/255, blue: 166/255)\n}\n'
            'enum Spacing { static let odd: CGFloat = 13 }\n'
            'struct Card: View {\n'
            '    var body: some View {\n'
            '        VStack(spacing: 13) {\n'
            '            Text("a").padding(16).padding(.horizontal, 10)\n'
            '                .foregroundColor(Color(red: 36/255, green: 87/255, blue: 166/255))\n'
            '                .background(Color(hex: "#010203"))\n'
            '                .padding(EdgeInsets(top: 8, leading: 12, bottom: 8, trailing: 12))\n'
            '            // .padding(13) in a comment\n'
            '            Text("b").background(Color.brand).padding(Spacing.odd)\n'
            '        }\n    }\n}\n')})
        self.assertEqual(self.brief(report), [
            ('ios/Theme.swift', 7, 'spacing-off-scale', '13'),
            ('ios/Theme.swift', 8, 'spacing-off-scale', '10'),
            ('ios/Theme.swift', 9, 'raw-color-has-token', 'Color(red: 36/255, green: 87/255, blue: 166/255)'),
            ('ios/Theme.swift', 10, 'color-off-palette', 'Color(hex: "#010203")'),
            ('ios/Theme.swift', 11, 'spacing-off-scale', '12'),
            ('ios/Theme.swift', 11, 'spacing-off-scale', '12')])
        self.assertIn('(#2457a6) equals token color.brand', report['findings'][2]['message'])

    def test_kotlin_colors_spacing_and_definitions(self):
        report = self.run_check({'android/Screen.kt': (
            'val Brand = Color(0xFF2457A6)\n'
            'private val Light = lightColorScheme(primary = Color(0xFF010203))\n'
            'object Spacing { val odd = 13.dp }\n'
            '@Composable\nfun Screen() {\n'
            '    Column(Modifier.padding(horizontal = 13.dp, vertical = 8.dp), '
            'verticalArrangement = Arrangement.spacedBy(12.dp)) {\n'
            '        Text("x", color = Color(0xFF2457A6))\n'
            '        Box(Modifier.padding(Spacing.odd).background(Color(red = 1, green = 2, blue = 3)))\n'
            '    }\n}\n')})
        self.assertEqual(self.brief(report), [
            ('android/Screen.kt', 6, 'spacing-off-scale', '13'),
            ('android/Screen.kt', 6, 'spacing-off-scale', '12'),
            ('android/Screen.kt', 7, 'raw-color-has-token', 'Color(0xFF2457A6)'),
            ('android/Screen.kt', 8, 'color-off-palette', 'Color(red = 1, green = 2, blue = 3)')])

    def test_native_suppressions_and_ignore_values(self):
        files = {'ios/A.swift': ('struct A: View {\n  var body: some View {\n'
                                 '    Text("a").padding(13) // kkdesign-conform-ignore-line\n'
                                 '      .background(Color(hex: "#010203"))\n  }\n}\n')}
        report = self.run_check(files, config={'ignore': [
            {'path': 'ios/**', 'rules': ['color-off-palette'], 'values': ['#010203'], 'reason': 'Legacy art'}]})
        self.assertEqual(report['findings'], [])
        self.assertEqual(report['summary']['suppressed'], 2)

    def test_native_build_folders_are_skipped(self):
        self.write('ios/Pods/Lib/View.swift', 'struct V: View { var body: some View { Text("").padding(13) } }\n')
        self.write('android/.gradle/x/A.kt', 'fun a() { Modifier.padding(13.dp) }\n')
        files, _ = conform.collect_files([self.root], self.root, conform.load_config(None))
        self.assertEqual(files, [])


class SuppressionTests(Base):
    def test_inline_comments_and_config_ignore_list(self):
        config = {'spacing': {'allow': ['1px']}, 'colors': {'allow': ['#000']},
                  'ignore': [{'path': 'legacy/**', 'reason': 'Old screens, tracked separately'},
                             {'rules': ['color-off-palette'], 'values': ['#ABCDEF'], 'reason': 'Chart color'}]}
        report = self.run_check({
            'a.css': ('.a { padding: 3px; } /* kkdesign-conform-ignore-line */\n'
                      '/* kkdesign-conform-ignore-next-line spacing-off-scale */\n'
                      '.b { padding: 5px; color: #123456; }\n'
                      '.c { border-width: 1px; margin: 1px; color: #000000; background: #abcdef; }\n'),
            'legacy/old.css': '.d { padding: 7px; }\n',
            'b.css': '/* kkdesign-conform-ignore-file color-off-palette */\n.e { color: #111; margin: 9px; }\n',
        }, config=config)
        self.assertEqual(self.brief(report), [
            ('a.css', 3, 'color-off-palette', '#123456'),
            ('b.css', 2, 'spacing-off-scale', '9px'),
        ])
        kinds = sorted((item['path'], item['line'], item['suppression']['kind']) for item in report['suppressed'])
        self.assertEqual(kinds, [('a.css', 1, 'inSource'), ('a.css', 3, 'inSource'), ('a.css', 4, 'external'),
                                 ('b.css', 2, 'inSource'), ('legacy/old.css', 1, 'external')])
        self.assertEqual(report['summary']['suppressed'], 5)

    def test_drift_config(self):
        config = self._config({'drift': {'exclude': ['*pageSize'], 'componentPrefixes': ['XX']}})
        self.assertEqual((config['driftExclude'], config['componentPrefixes']), (['*pageSize'], ['XX']))
        self.assertEqual(conform.load_config(None)['componentPrefixes'], [])

    def test_invalid_configs_are_rejected(self):
        bad = [
            {'kind': 'other'},
            {'unknown': True},
            {'rules': {'no-such-rule': 'warning'}},
            {'rules': {'spacing-off-scale': 'fatal'}},
            {'ignore': [{'path': 'a/**'}]},
            {'ignore': [{'reason': 'nothing to match'}]},
            {'ignore': [{'rules': ['nope'], 'reason': 'x'}]},
            {'spacing': {'scale': ['wide']}},
            {'spacing': {'remBase': 0}},
            {'colors': {'allow': ['blue']}},
            {'components': {'modules': 'one'}},
            {'drift': {'other': []}},
            {'drift': {'componentPrefixes': ['X-']}},
            {'drift': {'exclude': 'pageSize'}},
        ]
        for document in bad:
            path = self.write('bad.json', json.dumps(dict({'schemaVersion': '1.0.0', 'kind': 'conformance-config'},
                                                          **document)))
            with self.subTest(document=document), self.assertRaises(conform.ConformError):
                conform.load_config(path)


class FileTests(Base):
    def test_collection_skips_with_reasons(self):
        self.write('src/a.css', '.a{}')
        self.write('src/node_modules/pkg/b.css', '.b{color:#123}')
        self.write('src/legacy/c.css', '.c{}')
        self.write('src/notes.md', '#123')
        self.write('dist/d.css', '.d{}')
        self.write('src/e.min.css', '.e{}')
        (self.root / 'src/bad.css').write_bytes(b'\xff\xfe')
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        other = Path(outside.name) / 'x.css'
        other.write_text('.x{}', encoding='utf-8')
        config = self._config({'exclude': ['src/legacy/**']})
        report = conform.check([self.root / 'src', self.root / 'src/notes.md', self.root / 'dist/d.css',
                                self.root / 'missing.css', other], self.root, _registry(BASE_TOKENS), config)
        self.assertEqual(report['files']['checked'], ['src/a.css'])
        reasons = {item['path']: item['reason'] for item in report['files']['skipped']}
        self.assertEqual(reasons['src/notes.md'], 'not a supported UI file type')
        self.assertEqual(reasons['dist/d.css'], 'excluded by default or config exclude')
        self.assertEqual(reasons['src/bad.css'], 'not UTF-8 text')
        self.assertEqual(reasons['missing.css'], 'not found')
        self.assertEqual(reasons[str(other)], 'outside the project root')
        self.assertNotIn('src/legacy/c.css', reasons)


class SarifTests(Base):
    def test_sarif_log_shape(self):
        report = self.run_check({'a.css': '.a { color: #2457A6; padding: 3px; } /* kkdesign-conform-ignore-line '
                                          'spacing-off-scale */\n'})
        log = conform.to_sarif(report, self.root)
        self.assertEqual(log['version'], '2.1.0')
        run = log['runs'][0]
        driver = run['tool']['driver']
        self.assertEqual([rule['id'] for rule in driver['rules']], list(conform.RULES))
        self.assertEqual(driver['version'], report['tool']['version'])
        self.assertEqual(run['originalUriBaseIds']['PROJECTROOT']['uri'], self.root.as_uri() + '/')
        first, suppressed = run['results']
        self.assertEqual(first['ruleId'], 'raw-color-has-token')
        self.assertEqual(driver['rules'][first['ruleIndex']]['id'], first['ruleId'])
        location = first['locations'][0]['physicalLocation']
        self.assertEqual(location['artifactLocation'], {'uri': 'a.css', 'uriBaseId': 'PROJECTROOT'})
        self.assertEqual(location['region'], {'startLine': 1, 'startColumn': 13, 'endColumn': 20})
        self.assertEqual(len(first['partialFingerprints'][conform.FINGERPRINT_KEY]), 64)
        self.assertEqual(suppressed['suppressions'][0]['kind'], 'inSource')
        notifications = run['invocations'][0]['toolExecutionNotifications']
        self.assertEqual([item['message']['text'].split()[0] for item in notifications], ['component-outside-ds'])

    def test_fingerprint_survives_line_moves(self):
        first = self.run_check({'a.css': '.a { color: #2457A6; }\n'})['findings'][0]['fingerprint']
        moved = self.run_check({'a.css': '\n\n.a { color: #2457A6; }\n'})['findings'][0]['fingerprint']
        self.assertEqual(first, moved)


class ProjectIntegrationTests(unittest.TestCase):
    """The bundled example against a project initialized from the prototype DS, through the CLI."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        base = Path(cls.temp.name).resolve()
        fixture = ROOT / 'examples/prototype'
        shutil.copytree(fixture / 'ds', base / 'inputs/ds')
        shutil.copy(fixture / 'sources.json', base / 'inputs/sources.json')
        cls.project = base / 'atlas'
        plan = project.init_project(cls.project, base / 'inputs/sources.json', None)
        project.inspect_plan(cls.project, plan['id'])
        project.apply_plan(cls.project, plan['id'])
        shutil.copytree(ROOT / 'examples/conformance/src', cls.project / 'src')
        shutil.copy(ROOT / 'examples/conformance/conformance.json', cls.project / 'design/conformance.json')

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def cli(self, *arguments, stdin=None):
        return subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), *arguments], cwd=self.project,
                              input=stdin, capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))

    def test_example_matches_expected_findings(self):
        result = self.cli('check', 'src')
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        expected = json.loads((ROOT / 'examples/conformance/expected-findings.json').read_text(encoding='utf-8'))
        self.assertEqual([{key: finding[key] for key in ('path', 'line', 'ruleId', 'value')}
                          for finding in report['findings']], expected['findings'])
        self.assertEqual([{'path': item['path'], 'line': item['line'], 'ruleId': item['ruleId'],
                           'kind': item['suppression']['kind']} for item in report['suppressed']],
                         expected['suppressed'])
        self.assertEqual(report['inputs']['registry'], 'design/sources.json')
        self.assertEqual(report['inputs']['config'], 'design/conformance.json')
        self.assertEqual(report['inputs']['spacingScale'], ['4px', '8px', '12px', '16px', '24px', '32px'])
        self.assertTrue(all(rule['enabled'] for rule in report['rules']))

    def test_project_kit_still_validates_with_a_conformance_config(self):
        self.assertEqual(project.validate_project(self.project)['errors'], [])

    def test_cli_formats_exit_codes_and_file_lists(self):
        sarif = self.cli('check', 'src', '--format', 'sarif')
        self.assertEqual(sarif.returncode, 1)
        self.assertEqual(json.loads(sarif.stdout)['version'], '2.1.0')
        text = self.cli('check', 'src/flawed.css', '--format', 'text', '--fail-on', 'none')
        self.assertEqual(text.returncode, 0)
        self.assertIn('src/flawed.css:6:33: warning [spacing-off-scale]', text.stdout)
        self.assertTrue(text.stdout.endswith(', 1 suppressed\n'), text.stdout)
        listed = self.cli('check', '--files-from', '-', '--fail-on', 'error', stdin='src/flawed.css\nREADME.md\n\n')
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertEqual(json.loads(listed.stdout)['files']['skipped'], [{'path': 'README.md', 'reason': 'not found'}])
        rules = self.cli('rules')
        self.assertEqual([rule['id'] for rule in json.loads(rules.stdout)], list(conform.RULES))

    def test_cli_errors_exit_two_and_output_is_never_overwritten(self):
        self.assertEqual(self.cli('check').returncode, 2)
        self.assertEqual(self.cli('check', 'src', '--registry', 'missing.json').returncode, 2)
        self.assertEqual(self.cli('check', 'src', '--config', 'design/sources.json').returncode, 2)
        self.assertEqual(self.cli('nope').returncode, 2)
        output = self.project / 'report.sarif'
        self.addCleanup(lambda: output.unlink() if output.exists() else None)
        self.assertEqual(self.cli('check', 'src', '--format', 'sarif', '--output', str(output)).returncode, 1)
        before = output.read_bytes()
        again = self.cli('check', 'src', '--output', str(output))
        self.assertEqual(again.returncode, 2)
        self.assertEqual(output.read_bytes(), before)


class PackagingTests(unittest.TestCase):
    def test_helper_is_dispatched_installed_and_listed(self):
        import kkdesign_install
        import kkdesign_run
        manifest = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('kkdesign_conform', kkdesign_run.HELPERS)
        self.assertIn('kkdesign_conform.py', kkdesign_install.SCRIPTS)
        for rel in ('scripts/kkdesign_conform.py', 'references/conformance.md',
                    'examples/conformance/conformance.json', 'examples/conformance/expected-findings.json',
                    'examples/conformance/src/FlawedScreen.tsx', 'examples/conformance/src/flawed.css'):
            self.assertIn(rel, manifest['requiredResources'])
            self.assertTrue((ROOT / rel).is_file(), rel)
        self.assertIn('kkdesign_conform', (ROOT / 'references/helpers.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()


class HookTests(Base):
    def setUp(self):
        super().setUp()
        self.write('design/sources.json', json.dumps(_registry(BASE_TOKENS)))
        self.screen = self.write('src/Screen.jsx', "export const S = () => <div style={{ padding: 10, "
                                                   "color: '#2457A6', background: '#010203' }} />;\n")

    def payload(self, **tool_input):
        return {'session_id': 's', 'cwd': str(self.root), 'hook_event_name': 'PostToolUse',
                'tool_name': 'Write', 'tool_input': tool_input}

    def test_paths_from_claude_and_codex_payloads(self):
        self.assertEqual(conform.hook_files(self.payload(file_path=str(self.screen))), [str(self.screen)])
        self.assertEqual(conform.hook_files(self.payload(file_path='src/Screen.jsx')), [str(self.screen)])
        patch = ('*** Begin Patch\n*** Update File: src/a.css\n*** Move to: src/b.css\n@@\n-x\n+y\n'
                 '*** Add File: src/c.tsx\n+x\n*** Delete File: src/d.css\n*** End Patch\n')
        codex = {'cwd': str(self.root), 'tool_name': 'apply_patch', 'tool_input': {'command': patch}}
        self.assertEqual(conform.hook_files(codex), [str(self.root / 'src' / name)
                                                     for name in ('a.css', 'b.css', 'c.tsx')])
        codex['tool_input']['command'] = ['apply_patch', patch]
        self.assertEqual(len(conform.hook_files(codex)), 3)
        for bad in (None, [], {'tool_input': 'x'}, {'tool_input': {'command': 'ls -la'}}):
            self.assertEqual(conform.hook_files(bad), [])

    def test_swift_and_kotlin_edits_are_checked(self):
        swift = self.write('ios/Card.swift', 'struct Card: View {\n  var body: some View { Text("a").padding(13) }\n}\n')
        kotlin = self.write('android/Card.kt', 'fun Card() { Text("a", color = Color(0xFF2457A6)) }\n')
        context = conform.run_hook(self.payload(file_path=str(swift)))['hookSpecificOutput']['additionalContext']
        self.assertIn('ios/Card.swift:2:', context)
        self.assertIn('[spacing-off-scale]', context)
        context = conform.run_hook(self.payload(file_path=str(kotlin)))['hookSpecificOutput']['additionalContext']
        self.assertIn('equals token color.brand', context)

    def test_findings_become_agent_context_without_blocking(self):
        output = conform.run_hook(self.payload(file_path=str(self.screen)))
        self.assertEqual(set(output), {'hookSpecificOutput'})
        self.assertEqual(output['hookSpecificOutput']['hookEventName'], 'PostToolUse')
        context = output['hookSpecificOutput']['additionalContext']
        self.assertIn('src/Screen.jsx:1:', context)
        self.assertIn('[spacing-off-scale]', context)
        self.assertIn('Nearest steps: 8px (space.2), 16px (space.4)', context)
        self.assertIn('equals token color.brand', context)
        self.assertNotIn('#010203', context)  # notes are below the default hook level
        self.assertNotIn(str(self.root), context)

    def test_quiet_cases(self):
        clean = self.write('src/Clean.css', '.a { padding: 8px; color: var(--brand); }\n')
        notes = self.write('src/Notes.md', 'padding: 3px')
        self.assertIsNone(conform.run_hook(self.payload(file_path=str(clean))))
        self.assertIsNone(conform.run_hook(self.payload(file_path=str(notes))))
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        loose = Path(outside.name) / 'loose.css'
        loose.write_text('.a { padding: 3px; }', encoding='utf-8')
        self.assertIsNone(conform.run_hook(self.payload(file_path=str(loose))))
        self._config({'hook': {'enabled': False}})
        self.assertIsNone(conform.run_hook(self.payload(file_path=str(self.screen))))

    def test_level_cap_and_invalid_config(self):
        self._config({'hook': {'level': 'note'}})
        context = conform.run_hook(self.payload(file_path=str(self.screen)))['hookSpecificOutput']['additionalContext']
        self.assertIn('#010203', context)
        many = self.write('src/many.css', ''.join('.c%d { padding: %dpx; }\n' % (i, 100 + i) for i in range(40)))
        context = conform.run_hook(self.payload(file_path=str(many)))['hookSpecificOutput']['additionalContext']
        self.assertIn('... 20 more', context)
        self.assertLessEqual(len(context), conform.HOOK_CONTEXT_LIMIT)
        self.write('design/conformance.json', '{"schemaVersion": "1.0.0", "kind": "conformance-config", '
                                              '"hook": {"level": "loud"}}')
        context = conform.run_hook(self.payload(file_path=str(self.screen)))['hookSpecificOutput']['additionalContext']
        self.assertIn('config hook takes enabled', context)

    def test_cli_hook_always_exits_zero(self):
        for stdin, has_output in ((json.dumps(self.payload(file_path=str(self.screen))), True),
                                  ('not json', False), ('', False), ('{"tool_input": {}}', False)):
            result = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), 'hook'], input=stdin,
                                    capture_output=True, text=True, timeout=60, cwd=self.root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(bool(result.stdout.strip()), has_output, stdin)
            if has_output:
                self.assertIn('additionalContext', json.loads(result.stdout)['hookSpecificOutput'])


class HookConfigTests(Base):
    def test_generated_commands(self):
        root = '/opt/kit with space/kkdesign-kit'  # a string: the POSIX form must not go through Windows paths
        claude = conform.hook_config('claude', root, 'posix')['hooks']['PostToolUse'][0]
        self.assertEqual(claude['matcher'], 'Write|Edit|MultiEdit')
        handler = claude['hooks'][0]
        self.assertEqual(handler['type'], 'command')
        self.assertEqual(handler['command'], "/bin/sh '/opt/kit with space/kkdesign-kit/scripts/"
                                             "kkdesign_setup_posix.sh' --package-root '/opt/kit with space/"
                                             "kkdesign-kit' --helper kkdesign_conform hook")
        codex = conform.hook_config('codex', root, 'posix')['hooks']['PostToolUse'][0]
        self.assertEqual(codex['matcher'], 'apply_patch|Edit|Write')
        self.assertNotIn('commandWindows', codex['hooks'][0])
        win = r'C:\Users\A B\.claude\plugins\cache\kk\kkdesign-kit\0.7.0'
        claude_win = conform.hook_config('claude', win, 'windows')['hooks']['PostToolUse'][0]['hooks'][0]
        self.assertEqual(claude_win['shell'], 'powershell')
        self.assertTrue(claude_win['command'].startswith('& "$env:SystemRoot\\System32\\WindowsPowerShell'))
        self.assertIn('-File "' + win + '\\scripts\\kkdesign_setup_windows.ps1" -PackageRoot "' + win
                      + '" -Helper kkdesign_conform hook', claude_win['command'])
        codex_win = conform.hook_config('codex', win, 'windows')['hooks']['PostToolUse'][0]['hooks'][0]
        self.assertTrue(codex_win['commandWindows'].startswith('"%SystemRoot%\\System32'))
        self.assertNotIn('ExecutionPolicy', codex_win['commandWindows'] + claude_win['command'])

    def test_write_merges_updates_and_removes(self):
        settings = self.root / '.claude/settings.local.json'
        settings.parent.mkdir()
        other = {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'echo other'}]}
        settings.write_text(json.dumps({'permissions': {'allow': ['Read']},
                                        'hooks': {'PostToolUse': [other], 'Stop': [other]}}), encoding='utf-8')
        old_root = self.root / 'kit-0.6.0'
        self.assertEqual(conform.update_hook_file(settings, 'claude', old_root, 'posix'), 'added')
        self.assertEqual(conform.update_hook_file(settings, 'claude', old_root, 'posix'), 'unchanged')
        new_root = self.root / 'kit-0.7.0'
        self.assertEqual(conform.update_hook_file(settings, 'claude', new_root, 'posix'), 'updated')
        document = json.loads(settings.read_text(encoding='utf-8'))
        self.assertEqual(document['permissions'], {'allow': ['Read']})
        self.assertEqual(document['hooks']['Stop'], [other])
        groups = document['hooks']['PostToolUse']
        self.assertEqual(groups[0], other)
        self.assertEqual(len(groups), 2)
        self.assertIn('kit-0.7.0', groups[1]['hooks'][0]['command'])
        self.assertEqual(conform.update_hook_file(settings, 'claude', new_root, 'posix', remove=True), 'removed')
        self.assertEqual(json.loads(settings.read_text(encoding='utf-8'))['hooks'],
                         {'PostToolUse': [other], 'Stop': [other]})
        self.assertEqual(conform.update_hook_file(settings, 'claude', new_root, 'posix', remove=True), 'unchanged')
        fresh = self.root / 'home/.codex/hooks.json'
        self.assertEqual(conform.update_hook_file(fresh, 'codex', new_root, 'posix'), 'added')
        self.assertEqual(conform.update_hook_file(fresh, 'codex', new_root, 'posix', remove=True), 'removed')
        self.assertEqual(json.loads(fresh.read_text(encoding='utf-8')), {})

    def test_write_refuses_unreadable_layouts_and_links(self):
        broken = self.write('broken.json', '{"hooks": ')
        layout = self.write('layout.json', '{"hooks": {"PostToolUse": {"matcher": "x"}}}')
        for path in (broken, layout):
            before = path.read_bytes()
            with self.assertRaises(conform.ConformError):
                conform.update_hook_file(path, 'claude', self.root, 'posix')
            self.assertEqual(path.read_bytes(), before)
        if hasattr(os, 'symlink'):
            target = self.write('target.json', '{}')
            link = self.root / 'link.json'
            try:
                os.symlink(target, link)
            except OSError:
                return
            with self.assertRaises(conform.ConformError):
                conform.update_hook_file(link, 'claude', self.root, 'posix')

    def test_cli_hook_config(self):
        printed = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), 'hook-config', '--harness', 'codex',
                                  '--platform', 'posix'], capture_output=True, text=True, timeout=60)
        self.assertEqual(printed.returncode, 0, printed.stderr)
        handler = json.loads(printed.stdout)['hooks']['PostToolUse'][0]['hooks'][0]
        self.assertEqual(handler['command'], conform.hook_command(ROOT, 'posix'))
        self.assertIn(str(ROOT), handler['command'])
        target = self.root / 'hooks.json'
        written = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), 'hook-config', '--harness', 'codex',
                                  '--write', str(target)], capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(written.stdout)['result'], 'added')
        both = subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), 'hook-config', '--harness', 'codex',
                               '--write', str(target), '--remove', str(target)], capture_output=True, text=True)
        self.assertEqual(both.returncode, 2)

    def test_manifest_records_the_hook_as_optional(self):
        manifest = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))
        self.assertIn('optional-conformance-hook', manifest['implemented'])
        self.assertNotIn('optional-hooks', manifest['planned'])
        self.assertFalse((ROOT / 'hooks').exists() or (ROOT / '.claude-plugin/hooks.json').exists())
