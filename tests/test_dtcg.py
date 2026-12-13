"""DTCG Format/Resolver Module 2025.10 import and export, on synthetic token files."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import kkdesign_sources as sources
from kkdesign_sources import export_dtcg, scan_sources, validate_registry

EXAMPLE = ROOT / 'examples/sources/dtcg'


class DtcgImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def scan(self, files, name='dtcg'):
        root = self.base / name
        for relative, value in files.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value), encoding='utf-8')
        registry = scan_sources({'sources': [{'id': name, 'provider': 'local', 'location': name}]}, self.base)
        self.assertEqual(validate_registry(registry), [])
        return registry

    def tokens(self, registry):
        return {row['id']: row['data'] for row in registry['assets']['tokens']}

    def test_example_resolver_reads_root_alias_extends_deprecated_and_theme_modes(self):
        shutil.copytree(EXAMPLE, self.base / 'dtcg')
        registry = scan_sources({'sources': [{'id': 'dtcg', 'provider': 'local', 'location': 'dtcg'}]}, self.base)
        self.assertEqual(validate_registry(registry), [])
        tokens = self.tokens(registry)
        self.assertEqual(tokens['color.accent.$root'], {'$type': 'color', '$value': '{color.blue.500}'})
        self.assertEqual(tokens['color.accent.legacy']['$deprecated'], 'Use color.accent')
        # Type comes from the alias target when the token and its groups have none.
        self.assertEqual(tokens['button.primary.padding'], {'$type': 'dimension', '$value': '{space.md}'})
        # $extends copies button.primary; the extending group's own token wins.
        self.assertEqual(tokens['button.secondary.padding']['$value'], '{space.md}')
        self.assertEqual(tokens['button.secondary.background']['$value'], '{surface.background}')
        modes = {row['id']: row['data'] for row in registry['assets']['modes']}
        self.assertEqual(set(modes), {'theme/light', 'theme/dark'})
        self.assertTrue(modes['theme/light']['default'])
        self.assertEqual(modes['theme/light']['tokens'], {})
        self.assertEqual(modes['theme/dark']['tokens']['surface.background']['$value'], '{color.gray.900}')
        source = registry['sources'][0]
        self.assertEqual(source['coverage']['modes'], 'available')
        self.assertEqual(source['limitations'], [])

    def test_names_aliases_and_types_follow_the_format_rules(self):
        with self.assertRaisesRegex(ValueError, 'must not be empty or contain'):
            self.scan({'tokens.json': {'color': {'{bad}': {'$type': 'color', '$value': '#000000'}}}}, 'braces')
        with self.assertRaisesRegex(ValueError, 'alias cycle'):
            self.scan({'tokens.json': {'$type': 'color', 'a': {'$value': '{b}'}, 'b': {'$value': '{a}'}}}, 'cycle')
        with self.assertRaisesRegex(ValueError, 'alias type mismatch'):
            self.scan({'tokens.json': {'size': {'$type': 'dimension', '$value': {'value': 4, 'unit': 'px'}},
                                       'tone': {'$type': 'color', '$value': '{size}'}}}, 'mismatch')
        with self.assertRaisesRegex(ValueError, 'no inherited, explicit or alias-derived'):
            self.scan({'tokens.json': {'loose': {'$value': '{elsewhere.token}'}}}, 'untyped')
        with self.assertRaisesRegex(ValueError, r'\$extends cycle'):
            self.scan({'tokens.json': {'a': {'$extends': '{b}'}, 'b': {'$extends': '{a}'}}}, 'extends')
        with self.assertRaisesRegex(ValueError, r'\$root must be a token'):
            self.scan({'tokens.json': {'a': {'$root': {'b': {}}}}}, 'root')

    def test_alias_type_comes_before_the_group_type(self):
        # Format 2025.10: own $type, then the referenced token's type, then the closest group $type.
        registry = self.scan({'tokens.json': {
            'size': {'$type': 'dimension', 'sm': {'$value': {'value': 4, 'unit': 'px'}}},
            'semantic': {'$type': 'color', 'gap': {'$value': '{size.sm}'},
                         'ink': {'$value': '{elsewhere.ink}'}}}}, 'order')
        tokens = self.tokens(registry)
        self.assertEqual(tokens['semantic.gap']['$type'], 'dimension')
        self.assertEqual(tokens['semantic.ink']['$type'], 'color')

    def test_resolver_accepts_dot_slash_paths(self):
        resolver = {'version': '2025.10', 'sets': {'base': {'sources': [{'$ref': './tokens.json'}]}},
                    'resolutionOrder': [{'$ref': '#/sets/base'}]}
        registry = self.scan({'tokens.json': {'a': {'$type': 'number', '$value': 1}},
                              'tokens.resolver.json': resolver}, 'dotslash')
        self.assertEqual(self.tokens(registry)['a']['$value'], 1)

    def test_outside_aliases_pointers_and_custom_types_become_limitations(self):
        registry = self.scan({'tokens.json': {
            'brand': {'$type': 'color', '$value': '{core.blue}'},
            'border': {'$type': 'border', '$value': {'color': '{core.blue}', 'width': {'$ref': '#/missing/$value'},
                                                    'style': {'$ref': 'other.json#/style'}}},
            'glow': {'$type': 'x-glow', '$value': 1},
            'group': {'$deprecated': True, '$type': 'number', 'old': {'$value': 2}}}})
        limitations = registry['sources'][0]['limitations']
        self.assertTrue(any('outside this source' in note and '{core.blue}' in note for note in limitations))
        self.assertTrue(any('$ref pointers' in note and '#/missing/$value' in note and 'other.json#/style' in note
                            for note in limitations))
        self.assertTrue(any('x-glow' in note for note in limitations))
        self.assertIs(self.tokens(registry)['group.old']['$deprecated'], True)

    def test_resolver_rules(self):
        base = {'color': {'$type': 'color', 'bg': {'$value': '#FFFFFF'}}}
        with self.assertRaisesRegex(ValueError, 'version "2025.10"'):
            self.scan({'tokens.json': base, 'tokens.resolver.json': {'resolutionOrder': []}}, 'version')
        resolver = {'version': '2025.10', 'sets': {'base': {'sources': [{'$ref': '../outside.json'}]}},
                    'resolutionOrder': [{'$ref': '#/sets/base'}]}
        with self.assertRaisesRegex(ValueError, 'traversal'):
            self.scan({'tokens.resolver.json': resolver}, 'escape')
        unused = {'version': '2025.10', 'sets': {'base': {'sources': [{'$ref': 'core.json'}]}},
                  'resolutionOrder': [{'$ref': '#/sets/base'}]}
        with self.assertRaisesRegex(ValueError, 'does not use it'):
            self.scan({'tokens.json': base, 'core.json': base, 'tokens.resolver.json': unused}, 'unused')
        no_default = {'version': '2025.10', 'sets': {'base': {'sources': [{'$ref': 'tokens.json'}]}},
                      'modifiers': {'density': {'contexts': {
                          'compact': [{'space': {'$type': 'number', 'gap': {'$value': 4}}}],
                          'roomy': [{'space': {'$type': 'number', 'gap': {'$value': 12}}}]}}},
                      'resolutionOrder': [{'$ref': '#/sets/base'}, {'$ref': '#/modifiers/density'}]}
        registry = self.scan({'tokens.json': base, 'tokens.resolver.json': no_default}, 'nodefault')
        self.assertNotIn('space.gap', self.tokens(registry))
        modes = {row['id']: row['data']['tokens'] for row in registry['assets']['modes']}
        self.assertEqual(modes['density/roomy'], {'space.gap': {'$type': 'number', '$value': 12}})
        self.assertTrue(any('without a default' in note for note in registry['sources'][0]['limitations']))

    def test_content_hash_covers_files_the_resolver_references(self):
        shutil.copytree(EXAMPLE, self.base / 'dtcg')
        config = {'sources': [{'id': 'dtcg', 'provider': 'local', 'location': 'dtcg'}]}
        before = scan_sources(config, self.base)['sources'][0]['contentHash']
        dark = self.base / 'dtcg/themes/dark.json'
        dark.write_text(dark.read_text().replace('gray.100', 'blue.500'), encoding='utf-8')
        after = scan_sources(config, self.base)['sources'][0]
        self.assertNotEqual(before, after['contentHash'])

    def test_git_source_reads_resolver_files_from_the_commit(self):
        repo = self.base / 'repo'
        shutil.copytree(EXAMPLE, repo / 'tokens')
        for command in (['init', '-q'], ['add', '-A'],
                        ['-c', 'user.email=fixture@example.invalid', '-c', 'user.name=Fixture',
                         'commit', '-qm', 'synthetic fixture']):
            subprocess.run(['git', '-C', str(repo), *command], check=True)
        (repo / 'tokens/themes/dark.json').write_text('{"uncommitted": true}', encoding='utf-8')
        registry = scan_sources({'sources': [{'id': 'git-ds', 'provider': 'git', 'location': 'repo',
                                              'subdir': 'tokens'}]}, self.base)
        modes = {row['id']: row['data'] for row in registry['assets']['modes']}
        self.assertIn('surface.background', modes['theme/dark']['tokens'])


class DtcgExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        shutil.copytree(EXAMPLE, self.base / 'dtcg')
        self.registry = scan_sources({'sources': [{'id': 'dtcg', 'provider': 'local', 'location': 'dtcg'}]},
                                     self.base)

    def tearDown(self):
        self.temp.cleanup()

    def test_export_round_trips_tokens_and_theme_modes(self):
        tokens, resolver, skipped = export_dtcg(self.registry)
        self.assertEqual(skipped, [])
        self.assertEqual(resolver['version'], '2025.10')
        self.assertEqual(resolver['modifiers']['theme']['default'], 'light')
        out = self.base / 'exported/dtcg'
        out.mkdir(parents=True)
        (out / 'tokens.json').write_text(json.dumps(tokens), encoding='utf-8')
        (out / 'tokens.resolver.json').write_text(json.dumps(resolver), encoding='utf-8')
        again = scan_sources({'sources': [{'id': 'dtcg', 'provider': 'local', 'location': 'dtcg'}]},
                             self.base / 'exported')
        self.assertEqual(again['assets'], self.registry['assets'])

    def test_provider_native_tokens_and_other_modes_are_skipped_not_guessed(self):
        registry = scan_sources({'sources': [
            {'id': 'figma', 'provider': 'figma', 'location': 'https://www.figma.com/design/AbCdEf123/Synthetic',
             'capture': 'capture.json'}]}, self._figma_capture())
        tokens, resolver, skipped = export_dtcg(registry)
        self.assertEqual(tokens, {})
        self.assertTrue(skipped)
        self.assertTrue(all(item['reason'] for item in skipped))

    def _figma_capture(self):
        base = self.base / 'figma'
        base.mkdir()
        shutil.copy(ROOT / 'examples/sources/figma-capture.json', base / 'capture.json')
        capture = json.loads((base / 'capture.json').read_text())
        capture['fileKey'] = 'AbCdEf123'
        (base / 'capture.json').write_text(json.dumps(capture), encoding='utf-8')
        return base

    def test_token_that_is_also_a_group_is_skipped(self):
        rows = [('color', {'$type': 'color', '$value': '#000000'}),
                ('color.text', {'$type': 'color', '$value': '#111111'})]
        skipped = []
        tree = sources._nest_tokens(rows, skipped)
        self.assertEqual(tree, {'color': {'$type': 'color', '$value': '#000000'}})
        self.assertEqual(skipped[0]['id'], 'color.text')

    def test_cli_writes_once_and_never_overwrites(self):
        registry = self.base / 'sources.json'
        registry.write_text(json.dumps(self.registry), encoding='utf-8')
        out = self.base / 'export'
        command = [sys.executable, '-B', str(ROOT / 'scripts/kkdesign_sources.py'), 'export-dtcg',
                   '--registry', str(registry), '--out', str(out)]
        first = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(json.loads(first.stdout)['files'], ['tokens.json', 'tokens.resolver.json'])
        before = (out / 'tokens.json').read_bytes()
        second = subprocess.run(command, capture_output=True, text=True)
        self.assertNotEqual(second.returncode, 0)
        self.assertIn('Refusing to overwrite', second.stderr)
        self.assertEqual((out / 'tokens.json').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
