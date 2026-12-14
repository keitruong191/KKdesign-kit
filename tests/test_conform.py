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
