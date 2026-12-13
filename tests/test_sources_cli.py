import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'kkdesign_sources.py'


class SourcesCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        (self.base / 'lib').mkdir()
        (self.base / 'lib' / 'ds.json').write_text(json.dumps({
            'schemaVersion': '1.0.0', 'tokens': [{'id': 'color.brand', 'name': 'Brand', 'data': {'value': '#000'}}],
            'styles': [], 'components': [], 'variants': [], 'modes': []}), encoding='utf-8')
        self.config = self.base / 'sources.json'
        self.config.write_text(json.dumps({'sources': [{'id': 'lib', 'provider': 'local', 'location': 'lib'}]}),
                               encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), *args], cwd=str(self.base),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)

    def test_scan_prints_registry_and_validate_passes(self):
        result = self.run_cli('scan', '--config', str(self.config), '--base', str(self.base))
        self.assertEqual(result.returncode, 0, result.stderr)
        registry = json.loads(result.stdout)
        self.assertEqual(registry['kind'], 'source-registry')
        self.assertEqual(registry['assets']['tokens'][0]['id'], 'color.brand')
        default_base = self.run_cli('scan', '--config', str(self.config))
        self.assertEqual(default_base.returncode, 0, default_base.stderr)
        path = self.base / 'registry.json'
        path.write_text(result.stdout, encoding='utf-8')
        validated = self.run_cli('validate', '--registry', str(path))
        self.assertEqual(validated.returncode, 0, validated.stderr)
        self.assertEqual(json.loads(validated.stdout), {'status': 'pass', 'errors': []})

    def test_validate_reports_failures_with_nonzero_exit(self):
        registry = json.loads(self.run_cli('scan', '--config', str(self.config)).stdout)
        registry['assets']['tokens'][0]['data']['value'] = '#fff'
        path = self.base / 'registry.json'
        path.write_text(json.dumps(registry), encoding='utf-8')
        result = self.run_cli('validate', '--registry', str(path))
        self.assertEqual(result.returncode, 1)
        report = json.loads(result.stdout)
        self.assertEqual(report['status'], 'fail')
        self.assertTrue(any('Merged assets.tokens' in item for item in report['errors']))

    def test_errors_are_concise_without_tracebacks(self):
        (self.base / 'broken.json').write_text('{not json', encoding='utf-8')
        (self.base / 'bad-config.json').write_text(json.dumps({'sources': [
            {'id': 'lib', 'provider': 'local', 'location': '../outside'}]}), encoding='utf-8')
        cases = (('scan', '--config', str(self.base / 'missing.json')),
                 ('scan', '--config', str(self.base / 'broken.json')),
                 ('scan', '--config', str(self.base / 'bad-config.json')),
                 ('validate', '--registry', str(self.base / 'broken.json')),
                 ('validate', '--registry', str(self.base / 'missing.json')))
        for args in cases:
            with self.subTest(args=args[:1] + (Path(args[-1]).name,)):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, '')
                self.assertNotIn('Traceback', result.stderr)
                report = json.loads(result.stderr)
                self.assertEqual(report['status'], 'fail')
                self.assertTrue(report['errors'][0])

    def test_usage_errors_exit_nonzero(self):
        for args in ((), ('scan',), ('validate',), ('unknown',)):
            with self.subTest(args=args):
                result = self.run_cli(*args)
                self.assertEqual(result.returncode, 2)
                self.assertNotIn('Traceback', result.stderr)


class CaptureFromMcpTests(unittest.TestCase):
    URL = 'https://www.figma.com/design/synthetic-mcp-example/Library'
    EXAMPLES = ROOT / 'examples' / 'sources' / 'figma-mcp'

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', str(SCRIPT), *args], cwd=str(self.base),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)

    def convert(self, *extra, out='capture.json'):
        return self.run_cli('capture-from-mcp', '--location', self.URL, '--out', str(self.base / out), *extra)

    def test_mcp_output_becomes_partial_registry_without_rest(self):
        result = self.convert('--variables', str(self.EXAMPLES / 'variable-defs.json'),
                              '--metadata', str(self.EXAMPLES / 'metadata.xml'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['components'], 3)
        capture = json.loads((self.base / 'capture.json').read_text(encoding='utf-8'))
        self.assertEqual((capture['origin'], capture['fileKey']), ('figma-mcp', 'synthetic-mcp-example'))
        config = self.base / 'sources.json'
        config.write_text(json.dumps({'sources': [{'id': 'figma-mcp', 'provider': 'figma', 'location': self.URL,
                                                   'nodeIds': ['10:1'], 'capture': 'capture.json'}]}),
                          encoding='utf-8')
        scanned = self.run_cli('scan', '--config', str(config))
        self.assertEqual(scanned.returncode, 0, scanned.stderr)
        registry = json.loads(scanned.stdout)
        source = registry['sources'][0]
        self.assertEqual(source['transport'], 'mcp-capture')
        self.assertEqual(source['revision'], 'unknown')
        self.assertEqual(source['coverage'], {'tokens': 'partial', 'styles': 'undeclared', 'components': 'partial',
                                              'variants': 'partial', 'modes': 'unavailable'})
        self.assertTrue(any('selected nodes' in item for item in source['limitations']))
        token = registry['assets']['tokens'][0]
        self.assertEqual((token['id'], token['data']), ('color/brand/primary', {'resolvedValue': '#2457A6'}))
        self.assertEqual([row['id'] for row in registry['assets']['components']], ['10:3', '10:4', '10:5'])
        path = self.base / 'registry.json'
        path.write_text(scanned.stdout, encoding='utf-8')
        self.assertEqual(self.run_cli('validate', '--registry', str(path)).returncode, 0)

    def test_component_sets_and_single_input(self):
        (self.base / 'meta.xml').write_text(
            '<?xml version="1.0"?><component-set id="2:1" name="Button">'
            '<symbol id="2:2" name="Size=Small"/></component-set><text id="2:3" name="Label"/>', encoding='utf-8')
        result = self.convert('--metadata', str(self.base / 'meta.xml'))
        self.assertEqual(result.returncode, 0, result.stderr)
        capture = json.loads((self.base / 'capture.json').read_text(encoding='utf-8'))
        self.assertEqual(capture['componentSets'], [{'id': '2:1', 'name': 'Button'}])
        self.assertEqual(capture['components'], [{'id': '2:2', 'name': 'Size=Small', 'componentSetId': '2:1',
                                                  'variantProperties': {'Size': 'Small'}}])
        self.assertNotIn('variables', capture)

    def test_rejects_unsafe_or_malformed_input_and_never_overwrites(self):
        (self.base / 'existing.json').write_text('{}', encoding='utf-8')
        files = {'entity.xml': '<!DOCTYPE x [<!ENTITY a "b">]><symbol id="1" name="&a;"/>',
                 'broken.xml': '<symbol id="1" name="A">',
                 'noid.xml': '<symbol name="A"/>',
                 'nested.json': json.dumps({'color/a': {'r': 1}}),
                 'secret.json': json.dumps({'link': 'https://user:pw@example.com/x'})}
        for name, text in files.items():
            (self.base / name).write_text(text, encoding='utf-8')
        cases = [('--metadata', 'entity.xml'), ('--metadata', 'broken.xml'), ('--metadata', 'noid.xml'),
                 ('--variables', 'nested.json'), ('--variables', 'secret.json'), ('--variables', 'missing.json')]
        for flag, name in cases:
            with self.subTest(name=name):
                result = self.convert(flag, str(self.base / name))
                self.assertEqual(result.returncode, 1)
                self.assertNotIn('Traceback', result.stderr)
                self.assertFalse((self.base / 'capture.json').exists())
        self.assertEqual(self.convert(out='capture.json').returncode, 1)
        result = self.convert('--variables', str(self.EXAMPLES / 'variable-defs.json'), out='existing.json')
        self.assertEqual(result.returncode, 1)
        self.assertEqual((self.base / 'existing.json').read_text(encoding='utf-8'), '{}')
        bad_url = self.run_cli('capture-from-mcp', '--location', 'https://example.com/design/KEY/x',
                               '--variables', str(self.EXAMPLES / 'variable-defs.json'),
                               '--out', str(self.base / 'capture.json'))
        self.assertEqual(bad_url.returncode, 1)

    def test_short_figma_links_and_screens_without_components(self):
        (self.base / 'screens.xml').write_text(
            '<canvas id="5:1" name="Screens"><frame id="5:2" name="Home"><instance id="5:3" name="Button"/>'
            '</frame></canvas>IMPORTANT: trailing tool note kept as pasted.', encoding='utf-8')
        result = self.run_cli('capture-from-mcp', '--location', 'https://www.figma.com/file/syntheticMcpExample1234?node-id=5-1',
                              '--metadata', str(self.base / 'screens.xml'), '--out', str(self.base / 'capture.json'))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['components'], 0)
        self.assertIn('no component definitions', report['notes'][0])

    def test_component_sets_are_inferred_from_variant_frames_as_figma_emits_them(self):
        (self.base / 'sets.xml').write_text(
            '<canvas id="7:1" name="Page"><section id="7:2" name="Library">'
            '<frame id="7:3" name="Nav-bottom"><symbol id="7:4" name="Tab=Home"/>'
            '<symbol id="7:5" name="Tab=Settings, Badge=True"/></frame>'
            '<frame id="7:6" name="Loose"><symbol id="7:7" name="Size=Large"/><instance id="7:8" name="Icon"/></frame>'
            '<symbol id="7:9" name="Standalone"/>'
            '<frame id="7:10" name="Bar"><instance id="7:11" name="\x08_Status_bar"/></frame>'
            '</section></canvas>', encoding='utf-8')
        result = self.convert('--metadata', str(self.base / 'sets.xml'))
        self.assertEqual(result.returncode, 0, result.stderr)
        capture = json.loads((self.base / 'capture.json').read_text(encoding='utf-8'))
        self.assertEqual(capture['componentSets'], [{'id': '7:3', 'name': 'Nav-bottom'}])
        rows = {row['id']: row for row in capture['components']}
        self.assertEqual(sorted(rows), ['7:4', '7:5', '7:7', '7:9'])
        self.assertEqual(rows['7:5']['variantProperties'], {'Tab': 'Settings', 'Badge': 'True'})
        self.assertEqual(rows['7:5']['componentSetId'], '7:3')
        self.assertNotIn('componentSetId', rows['7:7'])
        self.assertTrue(any('inferred' in item for item in capture['limitations']))
        self.assertTrue(any('control characters' in item for item in capture['limitations']))
        config = self.base / 'sources.json'
        config.write_text(json.dumps({'sources': [{'id': 'f', 'provider': 'figma', 'location': self.URL,
                                                   'capture': 'capture.json'}]}), encoding='utf-8')
        registry = json.loads(self.run_cli('scan', '--config', str(config)).stdout)
        self.assertEqual([row['id'] for row in registry['assets']['variants']], ['7:3'])

    def test_unknown_capture_origin_is_rejected(self):
        (self.base / 'capture.json').write_text(json.dumps({
            'schemaVersion': '1.0.0', 'kind': 'figma-capture', 'origin': 'guess',
            'fileKey': 'synthetic-mcp-example'}), encoding='utf-8')
        config = self.base / 'sources.json'
        config.write_text(json.dumps({'sources': [{'id': 'f', 'provider': 'figma', 'location': self.URL,
                                                   'capture': 'capture.json'}]}), encoding='utf-8')
        result = self.run_cli('scan', '--config', str(config))
        self.assertEqual(result.returncode, 1)
        self.assertIn('origin', result.stderr)


if __name__ == '__main__':
    unittest.main()
