import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import kkdesign_code as code  # noqa: E402
import kkdesign_sources as sources  # noqa: E402

FIXTURE = ROOT / 'examples/figma-variables/registry.json'


def fixture():
    return json.loads(FIXTURE.read_text(encoding='utf-8'))


def leaf(tree, path):
    node = tree
    for part in path.split('.'):
        node = node[part]
    return node


class FigmaToDtcgTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tokens, cls.resolver, cls.contexts, cls.skipped = sources.figma_to_dtcg(fixture())

    def test_skipped(self):
        self.assertEqual([(row['name'], row['reason']) for row in self.skipped],
                         [('Colors/Base/white', 'remote duplicate of a local variable'),
                          ('Meta/build-label', 'STRING variable with no DTCG type')])

    def test_values_types_and_names(self):
        white = leaf(self.tokens, 'Colors.Base.white')
        self.assertEqual(white['$value'], {'colorSpace': 'srgb', 'components': [1.0, 1.0, 1.0], 'hex': '#FFFFFF'})
        self.assertEqual(white['$extensions']['com.kkdesign.figma'],
                         {'variableId': 'VariableID:9:1', 'name': 'Colors/Base/white',
                          'collectionId': 'VariableCollectionId:1:100'})
        self.assertEqual(leaf(self.tokens, 'Colors.Background.bg-primary')['$value'], '{Colors.Base.white}')
        overlay = leaf(self.tokens, 'Colors.Background.bg-overlay')
        self.assertEqual((overlay['$value']['hex'], overlay['$value']['alpha'], overlay['$description']),
                         ('#030712', 0.8, 'Scrim behind modals'))
        self.assertIn('$root', self.tokens['Colors']['Brand'])
        self.assertEqual(set(self.tokens['Colors']['Gray']), {'50', '500', '900', '950 (darkest)', '950'})
        self.assertEqual(leaf(self.tokens, 'Spacing.spacing-xs')['$value'], {'value': 4, 'unit': 'px'})
        self.assertEqual(leaf(self.tokens, 'Font weight.semibold'), dict(leaf(self.tokens, 'Font weight.semibold'),
                                                                        **{'$type': 'fontWeight', '$value': 600}))
        self.assertEqual(leaf(self.tokens, 'Typography.font-family-display')['$value'],
                         '{Font family.font-family-body}')

    def test_resolver_and_contexts(self):
        self.assertEqual({name: (entry['default'], sorted(entry['contexts']))
                          for name, entry in self.resolver['modifiers'].items()},
                         {'theme': ('light', ['dark', 'light']), 'typography': ('inter', ['inter', 'sf-pro'])})
        dark = self.contexts['contexts/theme-dark.json']
        self.assertEqual(leaf(dark, 'Colors.Background.bg-primary'),
                         {'$type': 'color', '$value': '{Colors.Gray.950 (darkest)}'})
        self.assertNotIn('text-tertiary', dark['Colors']['Text'])  # same value in both modes
        self.assertEqual(self.contexts['contexts/theme-light.json'], {})
        self.assertEqual(leaf(self.contexts['contexts/typography-sf-pro.json'], 'Typography.gap-paragraph')['$value'],
                         '{Spacing.spacing-xs}')

    def test_deterministic(self):
        self.assertEqual(sources.figma_to_dtcg(fixture()), (self.tokens, self.resolver, self.contexts, self.skipped))

    def test_kit_native_variables(self):
        registry = {'assets': {
            'modes': [{'id': 'c1/m1', 'name': 'Light', 'data': {'collectionId': 'c1', 'modeId': 'm1'}},
                      {'id': 'c1/m2', 'name': 'Dark', 'data': {'collectionId': 'c1', 'modeId': 'm2'}}],
            'tokens': [
                {'id': 'v1', 'name': 'base/ink', 'data': {'resolvedType': 'COLOR', 'variableCollectionId': 'c1',
                                                         'valuesByMode': {'m1': {'r': 0, 'g': 0, 'b': 0, 'a': 1},
                                                                          'm2': {'r': 1, 'g': 1, 'b': 1, 'a': 1}}}},
                {'id': 'v2', 'name': 'text/body', 'data': {
                    'resolvedType': 'COLOR', 'variableCollectionId': 'c1',
                    'valuesByMode': {'m1': {'type': 'VARIABLE_ALIAS', 'id': 'v1'},
                                     'm2': {'type': 'VARIABLE_ALIAS', 'id': 'v1'}}}},
                {'id': 'v3', 'name': 'flag', 'data': {'resolvedType': 'BOOLEAN', 'valuesByMode': {'m1': True}}},
                {'id': 'plain', 'name': 'plain', 'data': {'$type': 'color', '$value': '#000'}}]}}
        tokens, resolver, contexts, skipped = sources.figma_to_dtcg(registry)
        self.assertEqual(leaf(tokens, 'text.body')['$value'], '{base.ink}')
        self.assertEqual(leaf(contexts['contexts/theme-dark.json'], 'base.ink')['$value']['hex'], '#FFFFFF')
        self.assertNotIn('body', contexts['contexts/theme-dark.json'].get('text', {}))
        self.assertEqual(resolver['modifiers']['theme']['default'], 'light')
        self.assertEqual({row['id'] for row in skipped}, {'v3', 'plain'})

    def test_output_scans_and_drift_sees_modes(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / 'ds'
            result = subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/kkdesign_sources.py'),
                                     'figma-to-dtcg', '--registry', str(FIXTURE), '--out', str(out)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['tokens'], 25)
            again = subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/kkdesign_sources.py'),
                                    'figma-to-dtcg', '--registry', str(FIXTURE), '--out', str(out)],
                                   capture_output=True, text=True)
            self.assertNotEqual(again.returncode, 0)
            self.assertIn('Refusing to overwrite', again.stdout + again.stderr)
            registry = sources.scan_sources({'sources': [{'id': 'ds', 'provider': 'local', 'location': 'ds'}]},
                                            Path(folder))
        self.assertEqual(sources.validate_registry(registry), [])
        self.assertEqual(len(registry['assets']['tokens']), 25)
        self.assertEqual(sorted(row['id'] for row in registry['assets']['modes']),
                         ['theme/dark', 'theme/light', 'typography/inter', 'typography/sf-pro'])
        self.assertEqual(registry['sources'][0].get('limitations', []), [])
        ds = {row['id']: row for row in code.ds_tokens(registry, 16)}
        self.assertEqual(ds['Colors.Background.bg-primary']['byMode'], {'default': ['#ffffff'], 'dark': ['#030712']})


class ContextTypeTests(unittest.TestCase):
    def test_context_token_takes_the_base_type(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / 'ds'
            (root / 'contexts').mkdir(parents=True)
            color = {'colorSpace': 'srgb', 'components': [0, 0, 0], 'hex': '#000000'}
            (root / 'tokens.json').write_text(json.dumps({
                'ink': {'$type': 'color', '$value': color}, 'text': {'$value': '{ink}'}}), encoding='utf-8')
            (root / 'contexts/dark.json').write_text(json.dumps({
                'text': {'$value': dict(color, components=[1, 1, 1], hex='#FFFFFF')}}), encoding='utf-8')
            (root / sources.RESOLVER_FILE).write_text(json.dumps({
                'version': '2025.10', 'sets': {'base': {'sources': [{'$ref': 'tokens.json'}]}},
                'modifiers': {'theme': {'default': 'light', 'contexts': {
                    'light': [], 'dark': [{'$ref': 'contexts/dark.json'}]}}},
                'resolutionOrder': [{'$ref': '#/sets/base'}, {'$ref': '#/modifiers/theme'}]}), encoding='utf-8')
            registry = sources.scan_sources({'sources': [{'id': 'ds', 'provider': 'local', 'location': 'ds'}]},
                                            Path(folder))
        dark = next(row for row in registry['assets']['modes'] if row['id'] == 'theme/dark')
        self.assertEqual(dark['data']['tokens']['text']['$type'], 'color')


if __name__ == '__main__':
    unittest.main()
