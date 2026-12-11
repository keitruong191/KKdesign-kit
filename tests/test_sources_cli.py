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


if __name__ == '__main__':
    unittest.main()
