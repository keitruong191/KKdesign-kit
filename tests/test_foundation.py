import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import kkdesign_core as core
from kkdesign_core import build_lesson_index, save, validate_foundation
from materialize_example import materialize


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = materialize(Path(self.temp.name) / 'project with spaces')
        self.design = self.root / 'design'
        self.task_path = self.design / 'tasks/demo/task.json'

    def tearDown(self):
        self.temp.cleanup()

    def change(self, path, operation):
        doc = json.loads(path.read_text(encoding='utf-8'))
        operation(doc)
        save(path, doc)

    def result(self):
        return validate_foundation(self.design)

    def fails(self, text):
        result = self.result()
        self.assertEqual(result['status'], 'fail', result)
        self.assertIn(text, '\n'.join(result['errors']))

    def review(self, **updates):
        index = json.loads((self.design / 'lessons-index.json').read_text())
        review = {'status': 'reviewed', 'sourceHash': index['sourceHash'], 'entries': [
            {'lessonId': 'DL-001', 'decision': 'apply', 'reason': 'Explicit task selection.',
             'verification': 'pending', 'evidence': []}]}
        review.update(updates)
        self.change(self.task_path, lambda d: d.update(lessonReview=review))

    def test_portable_fixture_passes_without_memory_figma_or_installed_skills(self):
        self.assertEqual(self.result()['status'], 'pass', self.result())

    def test_markdown_change_stales_index(self):
        path = self.design / 'LESSON.md'
        path.write_text(path.read_text() + '\nNew advice.\n')
        self.fails('stale index')

    def test_index_rebuild_is_deterministic(self):
        self.assertEqual(build_lesson_index(self.design), build_lesson_index(self.design))

    def test_duplicate_lesson_id_rejected(self):
        path = self.design / 'LESSON.md'
        path.write_text(path.read_text() + '\n' + path.read_text())
        self.fails('Duplicate lesson ID')

    def test_missing_lesson_evidence_fails(self):
        (self.root / 'PRODUCT.md').unlink()
        self.fails('Missing reference')

    def test_unknown_lesson_id_fails(self):
        self.review()
        self.change(self.task_path, lambda d: d['lessonReview']['entries'][0].update(lessonId='DL-999'))
        self.fails('unknown lesson ID')

    def test_stale_task_lesson_hash_fails(self):
        self.review(sourceHash='0' * 64)
        self.fails('sourceHash is stale')

    def test_pass_without_evidence_fails(self):
        self.review()
        self.change(self.task_path, lambda d: d['lessonReview']['entries'][0].update(verification='pass'))
        self.fails('claim lacks evidence')

    def test_retrospective_does_not_create_a_pass(self):
        self.review(status='retrospective', reason='Historical mapping.')
        self.change(self.task_path, lambda d: d['lessonReview']['entries'][0].update(verification='pass', evidence=['audit.json']))
        self.fails('cannot declare new pass')

    def test_retrospective_mapping_passes_with_explicit_warning(self):
        self.review(status='retrospective', reason='Historical mapping.')
        self.change(self.task_path, lambda d: d['lessonReview']['entries'][0].update(verification='evidence-mapped', evidence=['audit.json']))
        result = self.result()
        self.assertEqual(result['status'], 'pass', result)
        self.assertTrue(result['warnings'])

    def test_unknown_product_profile_fails(self):
        self.change(self.task_path, lambda d: d.update(productProfileId='missing'))
        self.fails('unknown productProfileId')

    def test_wrong_platform_profile_fails(self):
        self.change(self.task_path, lambda d: d.update(platform='macos'))
        self.fails('profile platform mismatch')

    def test_wrong_platform_lesson_fails(self):
        path = self.design / 'LESSON.md'
        path.write_text(path.read_text(encoding='utf-8').replace('"platforms":["any"]', '"platforms":["macos"]'), encoding='utf-8')
        save(self.design / 'lessons-index.json', {'$schema': 'schemas/lesson-index.schema.json', **build_lesson_index(self.design)})
        self.review()
        self.fails('lesson platform mismatch')

    def test_delivered_task_needs_lesson_review(self):
        self.change(self.task_path, lambda d: d.update(status='delivered'))
        self.fails('pending lesson review')

    def test_stale_profile_source_fails(self):
        (self.root / 'PRODUCT.md').write_text('Changed product record.\n')
        self.fails('stale source')

    def test_observation_without_source_fails(self):
        self.change(self.design / 'profiles/example-web.json', lambda d: d['decisions'][0].update(status='observed'))
        self.fails('lacks evidence')

    def test_profile_schema_does_not_require_figma_keys(self):
        self.assertEqual(self.result()['status'], 'pass')

    def test_unknown_schema_does_not_get_silently_skipped(self):
        self.change(self.design / 'tasks/demo/audit.json', lambda d: d.update({'$schema': '../../schemas/unknown.schema.json'}))
        self.fails('incorrect schema')

    def test_untyped_task_json_is_an_attachment_not_evidence(self):
        # Issue #50: raw captures and unwrapped 0.5.x evidence are kept as history. They do not
        # fail validation, and because they are not evidence nothing can cite them.
        save(self.design / 'tasks/demo/new-evidence.json', {'raw': 'untyped'})
        (self.design / 'tasks/demo/raw').mkdir()
        save(self.design / 'tasks/demo/raw/readback.json', [1, 2])
        result = self.result()
        self.assertEqual(result['status'], 'pass', result['errors'])
        self.assertTrue(any(w.startswith('tasks/demo: 2 JSON file(s) are not wrapped task evidence')
                            for w in result['warnings']))
        self.assertNotIn('tasks/demo/new-evidence.json', result['checkedFiles'])

    def test_json_claiming_task_evidence_is_checked_in_any_subfolder(self):
        (self.design / 'tasks/demo/raw').mkdir()
        save(self.design / 'tasks/demo/raw/claimed.json',
             {'$schema': '../../../schemas/task-evidence.schema.json', 'kind': 'task-evidence'})
        self.fails('record')

    def test_evidence_payload_tampering_fails(self):
        self.change(self.design / 'tasks/demo/audit.json', lambda d: d.update(checks=['invented pass']))
        self.fails('payload hash mismatch')

    def test_task_directory_identity_fails(self):
        self.change(self.task_path, lambda d: d.update(taskId='other'))
        self.fails('taskId differs')

    def test_project_path_escape_fails(self):
        self.review()
        outside = Path(self.temp.name) / 'outside.txt'
        outside.write_text('not project evidence')
        self.change(self.task_path, lambda d: d['lessonReview']['entries'][0].update(evidence=['../../../../outside.txt']))
        self.fails('escapes project')

    def test_external_schema_is_not_fetched(self):
        path = self.design / 'schemas/task.schema.json'
        self.change(path, lambda d: d.update({'$ref': 'https://invalid.example/schema.json'}))
        self.fails('non-local $ref')

    def test_malformed_profile_fails_without_traceback(self):
        self.change(self.design / 'profiles/example-web.json', lambda d: d.update(sources='wrong type'))
        self.fails('is not of type')

    def test_shared_template_cannot_hold_task_decisions(self):
        self.change(self.design / 'task-template.json', lambda d: d.update(status='done'))
        self.fails('Shared task-template.json')

    def test_materialize_refuses_overwrite(self):
        with self.assertRaises(ValueError):
            materialize(self.root)

    def test_cli_nonzero_exit_on_invalid_data(self):
        self.change(self.task_path, lambda d: d.update(productProfileId='unknown'))
        script = Path(__file__).resolve().parents[1] / 'scripts/kkdesign_core.py'
        result = subprocess.run([sys.executable, str(script), 'validate', '--design', str(self.design)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)['status'], 'fail')

    def test_validate_reports_the_package_version_from_the_manifest(self):
        manifest = json.loads((Path(__file__).resolve().parents[1] / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(self.result()['version'], manifest['version'])


class AtomicWriteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.dir = Path(self.temp.name)
        self.path = self.dir / 'value.json'
        self.path.write_bytes(b'old\n')

    def tearDown(self):
        self.temp.cleanup()

    def test_json_bytes_keeps_existing_serialization(self):
        value = {'b': 'é', 'a': [1]}
        self.assertEqual(core.json_bytes(value), (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
        self.assertEqual(core.json_bytes(value, sort_keys=True), '{\n  "a": [\n    1\n  ],\n  "b": "é"\n}\n'.encode('utf-8'))
        self.assertEqual(core.sha256(b''), 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')

    def test_replaces_contents_without_leaving_temporary_files(self):
        core.atomic_write_bytes(self.path, b'new\n')
        self.assertEqual(self.path.read_bytes(), b'new\n')
        self.assertEqual([item.name for item in self.dir.iterdir()], ['value.json'])

    def test_failed_write_keeps_old_contents_and_removes_temporary_file(self):
        for target, error in (('replace', OSError('replace failed')), ('fsync', OSError('fsync failed'))):
            with self.subTest(target=target):
                with mock.patch.object(core.os, target, side_effect=error):
                    with self.assertRaises(OSError):
                        core.save(self.path, {'new': True})
                self.assertEqual(self.path.read_bytes(), b'old\n')
                self.assertEqual([item.name for item in self.dir.iterdir()], ['value.json'])

    def test_no_overwrite_mode_refuses_existing_file(self):
        with self.assertRaises(FileExistsError):
            core.atomic_write_bytes(self.path, b'new\n', overwrite=False)
        self.assertEqual(self.path.read_bytes(), b'old\n')
        fresh = self.dir / 'fresh.json'
        core.atomic_write_bytes(fresh, b'fresh\n', overwrite=False)
        self.assertEqual(fresh.read_bytes(), b'fresh\n')
        self.assertEqual(sorted(item.name for item in self.dir.iterdir()), ['fresh.json', 'value.json'])

    def test_named_temporary_file_is_exclusive_and_owned_by_the_caller(self):
        temp = self.dir / 'value.json.plan-temp'
        temp.write_bytes(b'foreign')
        with self.assertRaises(FileExistsError):
            core.atomic_write_bytes(self.path, b'new\n', temp=temp)
        self.assertEqual(temp.read_bytes(), b'foreign')
        self.assertEqual(self.path.read_bytes(), b'old\n')


class VersionSourceTests(unittest.TestCase):
    """manifest.json is the single version source; CI and install.sh must not drift."""

    root = Path(__file__).resolve().parents[1]

    def manifest_version(self):
        return json.loads((self.root / 'manifest.json').read_text(encoding='utf-8'))['version']

    def test_install_sh_version_matches_manifest(self):
        text = (self.root / 'install.sh').read_text(encoding='utf-8')
        versions = [line.split('=', 1)[1].strip() for line in text.splitlines()
                    if line.startswith('VERSION=')]
        self.assertEqual(versions, [self.manifest_version()])

    def test_workflows_do_not_hard_code_the_version(self):
        version = self.manifest_version()
        for workflow in sorted((self.root / '.github' / 'workflows').glob('*.yml')):
            with self.subTest(workflow=workflow.name):
                self.assertNotIn(version, workflow.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
