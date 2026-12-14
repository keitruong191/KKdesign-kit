import json
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest import mock
import subprocess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import kkdesign_project as project
import kkdesign_core as core
import kkdesign_task as tasks


class SharingRetryTests(unittest.TestCase):
    """Windows reports a delete-pending lock to open() as bare EACCES (no winerror)."""

    def run_with(self, errors):
        calls = []

        def operation():
            calls.append(None)
            if errors:
                raise errors.pop(0)
            return b'ok'

        with mock.patch.object(core.os, 'name', 'nt'), mock.patch.object(core.time, 'sleep'):
            return core._sharing_retry(operation), len(calls)

    def test_crt_eacces_without_winerror_is_retried(self):
        self.assertEqual(self.run_with([PermissionError(13, 'Permission denied')]), (b'ok', 2))

    def test_winerror_sharing_violation_is_retried(self):
        error = PermissionError(13, 'in use')
        error.winerror = 32
        self.assertEqual(self.run_with([error]), (b'ok', 2))

    def test_other_permission_errors_are_raised(self):
        error = PermissionError(13, 'denied')
        error.winerror = 1314
        with self.assertRaises(PermissionError):
            self.run_with([error])


class ProjectLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'work space'
        self.root.mkdir()
        self.config = Path(self.temp.name) / 'sources.json'
        self.declarations = [{'id': 'ds', 'provider': 'local', 'location': 'one'}]
        self.write_source('one')

    def write_source(self, location, tokens=None):
        source = self.root.parent / location
        source.mkdir(parents=True, exist_ok=True)
        document = {'schemaVersion': '1.0.0', **{name: [] for name in project.CATEGORIES}}
        document['tokens'] = tokens or []
        (source / 'ds.json').write_text(json.dumps(document), encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, refresh=False, context=None, migration=None):
        self.config.write_text(json.dumps({'sources': self.declarations}), encoding='utf-8')
        context_path = None
        if context is not None:
            context_path = self.root.parent / 'context.json'
            context_path.write_text(json.dumps(context), encoding='utf-8')
        return project._plan(self.root, self.config, context_path, migration, refresh)

    def test_init_stages_portable_stage_a_files_until_explicit_apply(self):
        plan = self.plan()
        self.assertEqual(plan['status'], 'review-required')
        self.assertFalse((self.root / 'design/sources.json').exists())
        details = project.inspect_plan(self.root, plan['id'])
        self.assertTrue(any(change['diff'] for change in details['changes']))
        self.assertEqual(project.apply_plan(self.root, plan['id'])['status'], 'applied')
        self.assertTrue((self.root / 'design/sources.json').is_file())
        self.assertTrue((self.root / 'design/lessons-index.json').is_file())
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')

    def test_product_md_has_platform_section_from_context_only(self):
        plan = self.plan()
        project.apply_plan(self.root, plan['id'])
        text = (self.root / 'PRODUCT.md').read_text(encoding='utf-8')
        self.assertIn('## Platform', text)
        self.assertTrue(text.endswith('-->\n- not decided\n'))
        (self.root / 'PRODUCT.md').unlink()
        plan = self.plan(refresh=True, context={'product': {'name': 'Demo', 'platforms': ['ios', 'web']}})
        product = next(change for change in plan['changes'] if change['path'] == 'PRODUCT.md')
        self.assertIn('+- ios\n+- web\n', product['diff'])

    def test_existing_design_and_product_are_preserved_and_never_overwritten(self):
        self.root.joinpath('PRODUCT.md').write_text('Owner approved facts.\\n')
        self.root.joinpath('DESIGN.md').write_text('Custom guide.\\n')
        plan = self.plan()
        preserved = {item['path'] for item in plan['preserved']}
        self.assertIn('DESIGN.md', preserved)
        self.assertIn('PRODUCT.md', preserved)
        self.assertFalse(plan['conflicts'])
        project.apply_plan(self.root, plan['id'])
        self.assertEqual((self.root / 'PRODUCT.md').read_text(), 'Owner approved facts.\\n')
        self.assertEqual((self.root / 'DESIGN.md').read_text(), 'Custom guide.\\n')

    def test_refresh_preserves_existing_profile_and_lesson_bytes(self):
        first = self.plan(); project.apply_plan(self.root, first['id'])
        profile = self.root / 'design/profiles/adaptive.json'
        lesson = self.root / 'design/LESSON.md'
        profile.write_bytes(profile.read_bytes() + b' ')
        lesson.write_bytes(lesson.read_bytes() + b'\n<!-- preserved -->\n')
        before = profile.read_bytes(), lesson.read_bytes()
        second = self.plan(refresh=True)
        project.apply_plan(self.root, second['id'])
        self.assertEqual((profile.read_bytes(), lesson.read_bytes()), before)

    def test_refresh_preserves_delivered_react_artifacts_and_ignores_runtime_dependencies(self):
        self.write_source('one', [{'id': 'color.primary', 'name': 'Primary', 'data': {'value': '#123456'}}])
        initial = self.plan()
        project.apply_plan(self.root, initial['id'])
        design = self.root / 'design'
        record = project.load(design / 'task-template.json')
        index = project.load(design / 'lessons-index.json')
        profile = project.load(design / 'profiles/adaptive.json')
        record.update({
            'kind': 'design-task', 'status': 'in_progress', 'taskId': 'react-refresh',
            'objective': 'Offline artifact integrity fixture, not browser acceptance.',
            'platform': 'web', 'productProfileId': profile['id'], 'delivery': 'react_prototype',
            'target': {'destination': 'design/prototypes/react-refresh'},
            'sourceDecisions': [{'surface': 'fixture', 'sourceId': 'ds', 'assetIds': ['color.primary']}],
            'designPlan': {
                'platformProfileId': 'web', 'layoutDecisions': [{'decision': 'Synthetic fixture layout.'}],
                'stateDispositions': [{'state': 'default', 'disposition': 'planned'}],
                'referenceExamples': []},
            'lessonReview': {
                'status': 'reviewed', 'sourceHash': index['sourceHash'],
                'entries': [{'lessonId': lesson['id'], 'decision': 'apply',
                             'reason': 'Apply the initialized project lesson to this fixture.',
                             'verification': 'pending', 'evidence': []} for lesson in index['lessons']]}
        })
        record_path = self.root / 'react-record.json'
        record_path.write_text(json.dumps(record), encoding='utf-8')
        tasks.begin(self.root, record_path)
        artifact = design / 'prototypes/react-refresh'
        artifact.mkdir(parents=True)
        entry = artifact / 'App.jsx'
        entry.write_text('export const fixture = true;\n', encoding='utf-8')
        (artifact / 'README.md').write_text('Offline integrity fixture only.\n', encoding='utf-8')
        (artifact / 'package.json').write_text('{"private":true}\n', encoding='utf-8')
        dependency = self.root.parent / 'runtime-command'
        dependency.write_text('color.primary: dependency content must not be a project contract.\n', encoding='utf-8')
        binaries = artifact / 'node_modules/.bin'
        binaries.mkdir(parents=True)
        (binaries / 'vite').symlink_to(dependency)
        payload = self.root / 'fixture-evidence.json'
        payload.write_text('{"scope":"offline integrity fixture, no browser observation"}', encoding='utf-8')
        tasks.add_evidence(self.root, 'react-refresh', 'audit', 'Synthetic integrity fixture.',
                           payload, ['../../prototypes/react-refresh/App.jsx'])
        handoff = self.root / 'fixture-handoff.json'
        handoff.write_text(json.dumps({
            'frameLinks': [], 'createdNodeIds': [], 'modifiedNodeIds': [], 'remainingGaps': [],
            'checks': [{'evidence': ['evidence-0001.json']}],
            'requirementStateMapping': [{'requirement': 'fixture', 'state': 'default'}],
            'artifacts': [{'entry': 'design/prototypes/react-refresh/App.jsx',
                           'instructions': 'design/prototypes/react-refresh/README.md',
                           'launch': {'mode': 'command', 'cwd': 'design/prototypes/react-refresh',
                                      'argv': ['npm', 'run', 'dev']}}]
        }), encoding='utf-8')
        tasks.update_handoff(self.root, 'react-refresh', handoff, 'design_delivered')
        task_path = design / 'tasks/react-refresh/task.json'
        before = task_path.read_bytes(), entry.read_bytes(), dependency.read_bytes()
        self.write_source('one', [{'id': 'color.primary', 'name': 'Primary', 'data': {'value': '#abcdef'}}])

        refresh = self.plan(refresh=True)
        self.assertEqual(refresh['candidateErrors'], [])
        affected = next(item for item in refresh['affectedReferences'] if item['id'] == 'color.primary')
        self.assertIn('design/tasks/react-refresh/task.json', affected['files'])
        self.assertNotIn('design/prototypes/react-refresh/node_modules/.bin/vite', affected['files'])
        project.inspect_plan(self.root, refresh['id'])
        project.apply_plan(self.root, refresh['id'])
        self.assertEqual((task_path.read_bytes(), entry.read_bytes(), dependency.read_bytes()), before)
        self.assertTrue((binaries / 'vite').is_symlink())
        self.assertEqual(tasks.check_task(self.root, 'react-refresh')['status'], 'checked')
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')

        entry.unlink()
        invalid = self.plan(refresh=True)
        self.assertTrue(invalid['candidateErrors'])
        with self.assertRaises(ValueError):
            project.apply_plan(self.root, invalid['id'])
        self.assertEqual(task_path.read_bytes(), before[0])

    def test_relocation_requires_reason_and_records_migration(self):
        first = self.plan(); project.apply_plan(self.root, first['id'])
        self.write_source('two')
        self.declarations[0]['location'] = 'two'
        with self.assertRaisesRegex(ValueError, 'requires --migration'):
            self.plan(refresh=True)
        migrated = self.plan(refresh=True, migration='Repository moved by owner')
        details = project.inspect_plan(self.root, migrated['id'])
        self.assertEqual(details['migration']['reason'], 'Repository moved by owner')
        self.assertEqual(details['migration']['sources'][0]['id'], 'ds')

    def test_refresh_reuses_profile_evidence_outside_design_directory(self):
        initial = self.plan()
        project.apply_plan(self.root, initial['id'])
        evidence = self.root / 'docs/brief.md'
        evidence.parent.mkdir()
        evidence.write_text('Owner-confirmed adaptive settings requirement.\n', encoding='utf-8')
        profile = self.root / 'design/profiles/adaptive.json'
        document = json.loads(profile.read_text())
        document['sources'].append({
            'id': 'brief', 'location': 'docs/brief.md', 'revision': None,
            'observedAt': '2026-11-06', 'sha256': project._hash(evidence.read_bytes())})
        document['decisions'].append({
            'id': 'settings', 'topic': 'Settings scope', 'value': 'Adaptive settings',
            'status': 'confirmed', 'scope': 'Settings surface only', 'sourceIds': ['brief'],
            'recheckWhen': 'When the approved brief changes'})
        profile.write_text(json.dumps(document), encoding='utf-8')
        before = profile.read_bytes()
        refresh = self.plan(refresh=True)
        self.assertEqual(refresh['candidateErrors'], [])
        project.apply_plan(self.root, refresh['id'])
        self.assertEqual(profile.read_bytes(), before)
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')

    def test_source_selection_change_is_a_migration(self):
        self.write_source('repo')
        self.write_source('repo/tokens')
        repo = self.root.parent / 'repo'
        for command in (
                ['git', 'init', '-q'],
                ['git', 'add', '.'],
                ['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'Synthetic committed source']):
            subprocess.run(command, cwd=repo, check=True, capture_output=True)
        self.declarations = [{'id': 'ds', 'provider': 'git', 'location': 'repo'}]
        first = self.plan(); project.apply_plan(self.root, first['id'])
        self.declarations[0]['subdir'] = 'tokens'
        with self.assertRaisesRegex(ValueError, 'requires --migration'):
            self.plan(refresh=True)
        plan = self.plan(refresh=True, migration='Narrowed source selection by owner')
        self.assertEqual(plan['sourceChanges'][0]['after']['selection'], {'subdir': 'tokens'})


    def test_asset_refresh_lists_added_removed_changed_and_actual_references(self):
        self.write_source('one', [
            {'id': 'color.primary', 'name': 'Primary', 'data': {'$value': '#111'}},
            {'id': 'color.old', 'name': 'Old', 'data': {'$value': '#222'}}])
        (self.root / 'design').mkdir()
        (self.root / 'design/asset-notes.txt').write_text('Use color.primary for links.')
        initial = self.plan(); project.apply_plan(self.root, initial['id'])
        self.write_source('one', [
            {'id': 'color.primary', 'name': 'Primary', 'data': {'$value': '#333'}},
            {'id': 'color.new', 'name': 'New', 'data': {'$value': '#444'}}])
        refresh = self.plan(refresh=True)
        delta = refresh['assetChanges']['tokens']
        self.assertEqual(delta['added'], ['color.new'])
        self.assertEqual(delta['removed'], ['color.old'])
        self.assertEqual(delta['changed'], ['color.primary'])
        affected = {item['id']: item['files'] for item in refresh['affectedReferences']}
        self.assertIn('design/asset-notes.txt', affected['color.primary'])
    def refresh_with_task(self):
        self.write_source('one', [
            {'id': 'color.primary', 'name': 'Primary', 'data': {'$type': 'color', '$value': '#111111'}},
            {'id': 'color.old', 'name': 'Old', 'data': {'$type': 'color', '$value': '#222222'}}])
        initial = self.plan(); project.apply_plan(self.root, initial['id'])
        task_dir = self.root / 'design/tasks/checkout'
        task_dir.mkdir(parents=True)
        task = json.loads((Path(project.ROOT) / 'examples/minimal/design/tasks/demo/task.json').read_text())
        profile = json.loads((self.root / 'design/profiles/adaptive.json').read_text())
        task.update(taskId='checkout', objective='Synthetic checkout', productProfileId=profile['id'],
                    screens=['Cart', {'name': 'Payment'}], selectedAssets=['color.old', 'color.primary'])
        (task_dir / 'task.json').write_text(json.dumps(task))
        self.write_source('one', [
            {'id': 'color.primary', 'name': 'Primary', 'data': {'$type': 'color', '$value': '#333333'}},
            {'id': 'color.new', 'name': 'New', 'data': {'$type': 'color', '$value': '#444444'}}])
        return self.plan(refresh=True)

    def test_refresh_report_names_value_changes_and_affected_tasks(self):
        refresh = self.refresh_with_task()
        report = project.plan_report(self.root, refresh['id'])
        self.assertEqual(refresh['report'], report['markdown'])
        self.assertEqual(report['sources'][0]['status'], 'updated')
        self.assertTrue(report['sources'][0]['contentChanged'])
        self.assertEqual(report['changedValues'], [{'category': 'tokens', 'id': 'color.primary', 'change': {
            '$value': {'before': '"#111111"', 'after': '"#333333"'}}}])
        task = report['impact']['tasks'][0]
        self.assertEqual((task['taskId'], task['objective'], task['screens']),
                         ('checkout', 'Synthetic checkout', ['Cart', 'Payment']))
        self.assertEqual(task['removedAssets'], ['tokens:color.old'])
        self.assertEqual(report['removedAssetReferences'], 1)
        markdown = report['markdown']
        for text in ('# Refresh report', '1 added, 1 changed, 1 removed assets; 1 task affected',
                     '`color.primary` (tokens): $value "#111111" \u2192 "#333333"',
                     'Screens: Cart, Payment', 'Removed, needs a replacement: `tokens:color.old`'):
            self.assertIn(text, markdown)

    def test_tampered_report_blocks_apply(self):
        refresh = self.refresh_with_task()
        path = self.root / refresh['planPath']
        plan = json.loads(path.read_text())
        plan['report']['impact']['tasks'] = []
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, 'Plan report does not match'):
            project.apply_plan(self.root, refresh['id'])

    def test_report_tolerates_malformed_task_screens_and_requires_a_report(self):
        refresh = self.refresh_with_task()
        task_path = self.root / 'design/tasks/checkout/task.json'
        self.assertEqual(project._task_summary(self.root, 'checkout')['screens'], ['Cart', 'Payment'])
        task = json.loads(task_path.read_text())
        task['screens'] = 'Home'
        task['designPlan'] = dict(task.get('designPlan') or {}, screens={'name': 'Odd'})
        task_path.write_text(json.dumps(task))
        self.assertEqual(project._task_summary(self.root, 'checkout')['screens'], [])
        again = self.plan(refresh=True)
        self.assertIn('Task `checkout`', again['report'])
        path = self.root / again['planPath']
        plan = json.loads(path.read_text())
        del plan['report']
        path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, 'no change report'):
            project.apply_plan(self.root, again['id'])
        self.assertTrue(refresh['id'])

    def test_report_cli_prints_markdown_and_json(self):
        refresh = self.refresh_with_task()
        script = Path(project.__file__)
        base = [sys.executable, '-B', str(script), 'report', '--project', str(self.root), '--plan', refresh['id']]
        text = subprocess.run(base, capture_output=True, text=True, check=True).stdout
        self.assertTrue(text.startswith('# Refresh report'))
        data = json.loads(subprocess.run(base + ['--format', 'json'], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(data['operation'], 'refresh')
        project.apply_plan(self.root, refresh['id'])
        unchanged = self.plan(refresh=True)
        self.assertIn('No source changed.', unchanged['report'])

    def test_unmanaged_file_is_conflict_on_refresh(self):
        first = self.plan(); project.apply_plan(self.root, first['id'])
        path = self.root / 'design/task-template.json'
        path.write_text('{"owner":"custom"}\n')
        before = path.read_bytes()
        next_plan = self.plan(refresh=True)
        self.assertIn('design/task-template.json', {x['path'] for x in next_plan['conflicts']})
        with self.assertRaisesRegex(ValueError, 'Unresolved plan conflicts'):
            project.apply_plan(self.root, next_plan['id'])
        self.assertEqual(path.read_bytes(), before)

    def test_reordered_lessons_index_is_rewritten_not_a_conflict(self):
        """Issue #50: kkdesign_learn wrote insertion-ordered keys; refresh must not block on them."""
        first = self.plan(); project.apply_plan(self.root, first['id'])
        path = self.root / 'design/lessons-index.json'
        index = json.loads(path.read_text(encoding='utf-8'))
        reordered = dict(reversed(list(index.items())))
        path.write_bytes(core.json_bytes(reordered))  # Same content, another key order.
        self.assertNotEqual(path.read_bytes(), project._json_bytes(index))
        next_plan = self.plan(refresh=True)
        change = next(x for x in next_plan['changes'] if x['path'] == 'design/lessons-index.json')
        self.assertEqual(change['action'], 'update')
        self.assertFalse(next_plan['conflicts'])
        self.assertEqual(project.apply_plan(self.root, next_plan['id'])['status'], 'applied')
        self.assertEqual(path.read_bytes(), project._json_bytes(index))

    def test_changed_lessons_index_content_is_still_a_conflict(self):
        first = self.plan(); project.apply_plan(self.root, first['id'])
        path = self.root / 'design/lessons-index.json'
        index = json.loads(path.read_text(encoding='utf-8'))
        index['lessons'] = index['lessons'][1:]
        path.write_bytes(core.json_bytes(index))
        next_plan = self.plan(refresh=True)
        self.assertIn('design/lessons-index.json', {x['path'] for x in next_plan['conflicts']})

    def test_legacy_task_attachments_do_not_block_refresh(self):
        """Issue #50: raw captures and unwrapped 0.5.x evidence are history, not evidence."""
        first = self.plan(); project.apply_plan(self.root, first['id'])
        task_dir = self.root / 'design/tasks/legacy'
        template = json.loads((self.root / 'design/task-template.json').read_text(encoding='utf-8'))
        lesson_hash = json.loads((self.root / 'design/lessons-index.json').read_text(encoding='utf-8'))['sourceHash']
        template.update({
            'kind': 'design-task', 'status': 'in_progress', 'taskId': 'legacy', 'objective': 'Legacy task.',
            'product': 'Demo', 'platform': 'web', 'productProfileId': 'product-adaptive',
            'target': {'destination': 'design-file://demo/legacy'},
            'designPlan': {'recipeId': None, 'platformProfileId': 'web',
                           'layoutDecisions': [{'decision': 'Reuse existing layout.'}],
                           'stateDispositions': [{'state': 'default', 'disposition': 'planned'}],
                           'accessibilityChecks': [], 'referenceExamples': [], 'policyOverrides': []},
            'lessonReview': {'status': 'reviewed', 'sourceHash': lesson_hash, 'entries': [
                {'lessonId': 'DL-001', 'decision': 'apply', 'reason': 'Confirm scope first.',
                 'verification': 'pending', 'evidence': []}]}})
        record = self.root.parent / 'task.json'
        record.write_text(json.dumps(template), encoding='utf-8')
        tasks.begin(self.root, record)
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')
        for rel, value in (('raw/figma-readback.json', {'nodes': [1, 2]}), ('payloads/p.json', [1, 2]),
                           ('evidence-0001.json', {'summary': 'unwrapped 0.5.x evidence'})):
            (task_dir / rel).parent.mkdir(parents=True, exist_ok=True)
            (task_dir / rel).write_text(json.dumps(value), encoding='utf-8')
        (task_dir / 'raw/broken.json').write_text('{not json', encoding='utf-8')
        result = project.validate_project(self.root)
        self.assertEqual(result['status'], 'pass', result['errors'])
        self.assertTrue(any('tasks/legacy: 4 JSON file(s) are not wrapped task evidence' in w
                            for w in result['warnings']))
        self.assertEqual(tasks.check_task(self.root, 'legacy')['evidenceRecords'], 0)
        next_plan = self.plan(refresh=True)
        self.assertFalse(next_plan['candidateErrors'])
        self.assertEqual(project.apply_plan(self.root, next_plan['id'])['status'], 'applied')
        # A file that claims to be evidence is still checked strictly, wherever it lives.
        (task_dir / 'raw/claimed.json').write_text(json.dumps(
            {'$schema': '../../../schemas/task-evidence.schema.json', 'kind': 'task-evidence'}), encoding='utf-8')
        result = project.validate_project(self.root)
        self.assertEqual(result['status'], 'fail')
        self.assertTrue(any('claimed.json' in e for e in result['errors']))  # Windows paths use backslashes.

    def test_platform_decisions_remain_scoped_and_surface_modes_need_scope(self):
        context = {'product': {'name': 'Demo', 'platforms': ['macos', 'ios']},
                   'requirements': [{'id': 'desktop', 'topic': 'Window behavior', 'value': 'resizable',
                                     'status': 'confirmed', 'scope': 'macOS only', 'platforms': ['macos'],
                                     'sourceIds': ['brief'], 'recheckWhen': 'Window model changes'}],
                   'sources': [{'id': 'brief', 'location': 'PRODUCT.md'}]}
        p = project._profile(context, self.root / 'PRODUCT.md', 'macos')
        self.assertEqual(p['decisions'][0]['status'], 'confirmed')
        self.assertEqual(project._profile(context, self.root / 'PRODUCT.md', 'ios')['decisions'][0]['status'], 'open')
        bad = {'requirements': [{'topic': 'Operate', 'value': 'x'}]}
        with self.assertRaisesRegex(ValueError, 'surface or task locator'):
            project._context_decisions(bad, 'macos')

    def test_interrupted_multifile_apply_recovers_last_valid_state(self):
        plan = self.plan()
        original = project.os.replace
        calls = {'n': 0}

        def fail_second(source, target):
            if Path(target).suffix != '.json':
                calls['n'] += 1
                if calls['n'] == 2:
                    raise OSError('simulated interruption')
            return original(source, target)
        with mock.patch.object(project.os, 'replace', side_effect=fail_second):
            with self.assertRaisesRegex(OSError, 'simulated interruption'):
                project.apply_plan(self.root, plan['id'])
        journal = self.root / '.kkdesign-kit/project/recovery' / (plan['id'] + '.json')
        original_journal = journal.read_text()
        damaged = json.loads(original_journal)
        damaged['entries'][0]['backup'] = 'not the recorded preimage'
        journal.write_text(json.dumps(damaged))
        with self.assertRaisesRegex(ValueError, 'backup does not match'):
            project.recover(self.root, plan['id'])
        self.assertTrue((self.root / 'DESIGN.md').exists())
        journal.write_text(original_journal)
        recovered = project.recover(self.root, plan['id'])
        self.assertEqual(recovered['status'], 'recovered')
        self.assertFalse((self.root / 'DESIGN.md').exists())
        self.assertFalse((self.root / 'design/sources.json').exists())

    def test_symlink_target_is_rejected_before_plan_writes(self):
        external = self.root.parent / 'external'
        external.mkdir()
        (self.root / 'design').symlink_to(external, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Symlink'):
            self.plan()


    def test_unchanged_refresh_has_no_file_updates(self):
        first = self.plan(); project.apply_plan(self.root, first['id'])
        repeated = self.plan(refresh=True)
        self.assertTrue(all(item['action'] == 'unchanged' for item in repeated['changes']))
        self.assertFalse(repeated['sourceChanges'])

    def test_corrupted_staged_content_fails_hash_integrity(self):
        plan = self.plan()
        path = project._plan_path(self.root, plan['id'])
        document = json.loads(path.read_text())
        document['files']['DESIGN.md']['content'] = 'tampered'
        path.write_text(json.dumps(document))
        with self.assertRaisesRegex(ValueError, 'content hash mismatch'):
            project.apply_plan(self.root, plan['id'])
        self.assertFalse((self.root / 'DESIGN.md').exists())

    def test_rollback_restores_the_last_valid_workspace(self):
        plan = self.plan()
        project.apply_plan(self.root, plan['id'])
        result = project.rollback(self.root)
        self.assertEqual(result['status'], 'rolled-back')
        self.assertFalse((self.root / 'PRODUCT.md').exists())
        self.assertFalse((self.root / 'design/sources.json').exists())

    def test_cli_string_paths_apply_and_release_lock(self):
        self.config.write_text(json.dumps({'sources': self.declarations}), encoding='utf-8')
        script = Path(project.__file__)
        initial = subprocess.run([sys.executable, str(script), 'init', '--project', str(self.root),
                                  '--sources', str(self.config)], capture_output=True, text=True)
        self.assertEqual(initial.returncode, 0, initial.stdout + initial.stderr)
        plan_id = json.loads(initial.stdout)['id']
        applied = subprocess.run([sys.executable, str(script), 'apply', '--project', str(self.root),
                                  '--plan', plan_id], capture_output=True, text=True)
        self.assertEqual(applied.returncode, 0, applied.stdout + applied.stderr)
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')
        repeated = self.plan(refresh=True)
        project.apply_plan(str(self.root), repeated['id'])
        self.assertFalse((self.root / '.kkdesign-kit/project/lock').exists())

    def test_interrupted_rollback_recovery_restores_complete_applied_kit(self):
        initial = self.plan()
        project.apply_plan(self.root, initial['id'])
        before = {path.relative_to(self.root).as_posix(): path.read_bytes()
                  for path in self.root.rglob('*')
                  if path.is_file() and '.kkdesign-kit' not in path.parts}
        restore = project._atomic_restore
        calls = 0

        def interrupt(path, data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('simulated rollback interruption')
            restore(path, data)

        with mock.patch.object(project, '_atomic_restore', side_effect=interrupt):
            with self.assertRaisesRegex(OSError, 'rollback interruption'):
                project.rollback(self.root, initial['id'])
        project.recover(self.root)
        after = {path.relative_to(self.root).as_posix(): path.read_bytes()
                 for path in self.root.rglob('*')
                 if path.is_file() and '.kkdesign-kit' not in path.parts}
        self.assertEqual(after, before)
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')

    def test_live_owner_lock_rejects_concurrent_apply(self):
        plan = self.plan()
        lock = project._acquire_lock(self.root)
        try:
            with self.assertRaisesRegex(ValueError, 'in progress'):
                project.apply_plan(self.root, plan['id'])
        finally:
            project._release_lock(lock)
        self.assertFalse((self.root / 'DESIGN.md').exists())

    @staticmethod
    def dead_pid():
        finished = subprocess.run([sys.executable, '-c', 'import os; print(os.getpid())'],
                                  capture_output=True, text=True, check=True)
        return int(finished.stdout)

    def lock_path(self):
        path = self.root / '.kkdesign-kit/project/lock'
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    def test_stale_lock_from_crashed_owner_is_recovered(self):
        plan = self.plan()
        lock = self.lock_path()
        for stale in ((json.dumps({'nonce': 'n' * 32, 'hostname': socket.gethostname(), 'pid': self.dead_pid(),
                                   'createdAt': '2026-01-01T00:00:00Z'}) + '\n'),
                      str(self.dead_pid()) + '\n'):
            with self.subTest(stale=stale):
                lock.write_text(stale, encoding='utf-8')
                held = project._acquire_lock(self.root)
                record = json.loads(lock.read_text(encoding='utf-8'))
                self.assertEqual(record['pid'], project.os.getpid())
                self.assertEqual(record['hostname'], socket.gethostname())
                self.assertRegex(record['nonce'], '^[0-9a-f]{32}$')
                self.assertIn('createdAt', record)
                project._release_lock(held)
                self.assertFalse(lock.exists())
        lock.write_text(str(self.dead_pid()) + '\n', encoding='utf-8')
        self.assertEqual(project.apply_plan(self.root, plan['id'])['status'], 'applied')
        self.assertEqual(sorted(path.name for path in lock.parent.iterdir()
                                if path.name.startswith('lock')), [])

    def test_unverifiable_or_foreign_lock_is_never_removed(self):
        lock = self.lock_path()
        for content, message in (('not a lock record', 'cannot be verified'),
                                 (json.dumps({'nonce': 'n' * 32, 'hostname': socket.gethostname() + '-other',
                                              'pid': self.dead_pid(), 'createdAt': 'x'}), 'in progress')):
            with self.subTest(content=content):
                lock.write_text(content, encoding='utf-8')
                with self.assertRaisesRegex(ValueError, message):
                    project._acquire_lock(self.root)
                self.assertEqual(lock.read_text(encoding='utf-8'), content)

    def test_release_never_removes_a_lock_taken_over_by_another_owner(self):
        held = project._acquire_lock(self.root)
        replacement = json.dumps({'nonce': 'x' * 32, 'hostname': socket.gethostname(), 'pid': 1,
                                  'createdAt': 'x'})
        held.path.write_text(replacement, encoding='utf-8')
        project._release_lock(held)
        self.assertEqual(held.path.read_text(encoding='utf-8'), replacement)
        held.path.unlink()

    def test_concurrent_processes_recovering_a_stale_lock_yield_one_holder(self):
        lock = self.lock_path()
        lock.write_text(json.dumps({'nonce': 'n' * 32, 'hostname': socket.gethostname(),
                                    'pid': self.dead_pid(), 'createdAt': 'x'}), encoding='utf-8')
        gate = Path(self.temp.name) / 'gate'
        gate.mkdir()
        code = (
            "import sys, time; from pathlib import Path\n"
            "sys.path.insert(0, sys.argv[1]); import kkdesign_project as project\n"
            "gate = Path(sys.argv[3]); (gate / ('ready-' + sys.argv[4])).touch()\n"
            "while not (gate / 'go').exists(): time.sleep(0.002)\n"
            "try:\n"
            "    held = project._acquire_lock(sys.argv[2])\n"
            "except ValueError as exc:\n"
            "    print('refused: ' + str(exc)); sys.exit(0)\n"
            "print('acquired', flush=True); time.sleep(2); project._release_lock(held)\n")
        workers = [subprocess.Popen([sys.executable, '-c', code, str(Path(project.__file__).parent),
                                     str(self.root), str(gate), str(index)],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                   for index in range(6)]
        try:
            deadline = time.monotonic() + 60
            while len(list(gate.glob('ready-*'))) < len(workers):
                self.assertLess(time.monotonic(), deadline, 'workers did not start')
                time.sleep(0.01)
            (gate / 'go').touch()
            outputs = [worker.communicate(timeout=60) for worker in workers]
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
        lines = [out.strip() for out, _ in outputs]
        self.assertEqual(lines.count('acquired'), 1, outputs)
        self.assertTrue(all(line == 'acquired' or line == 'refused: Another lifecycle update is in progress'
                            for line in lines), outputs)
        self.assertFalse(lock.exists())
        self.assertEqual([path.name for path in lock.parent.iterdir()], [])

    def test_process_death_during_refresh_recovers_previous_valid_kit(self):
        initial = self.plan()
        project.apply_plan(self.root, initial['id'])
        registry = (self.root / 'design/sources.json').read_bytes()
        self.write_source('one', [{'id': 'space.small', 'name': 'Small', 'data': {'value': 8}}])
        refresh = self.plan(refresh=True)
        code = (
            "import os,sys; from pathlib import Path; "
            "sys.path.insert(0,sys.argv[1]); import kkdesign_project as project\n"
            "original=project._durable_json\n"
            "def interrupt(path,value):\n"
            "    original(path,value)\n"
            "    if value.get('status')=='applying' and any(e['path']=='design/sources.json' "
            "and e.get('written') for e in value.get('entries',[])):\n"
            "        os._exit(77)\n"
            "project._durable_json=interrupt\n"
            "project.apply_plan(sys.argv[2],sys.argv[3])\n")
        crashed = subprocess.run([sys.executable, '-c', code, str(Path(project.__file__).parent),
                                  str(self.root), refresh['id']], capture_output=True, text=True)
        self.assertEqual(crashed.returncode, 77, crashed.stdout + crashed.stderr)
        self.assertNotEqual((self.root / 'design/sources.json').read_bytes(), registry)
        recovered = project.recover(self.root)
        self.assertEqual(recovered['status'], 'recovered')
        self.assertEqual((self.root / 'design/sources.json').read_bytes(), registry)
        self.assertEqual(project.validate_project(self.root)['status'], 'pass')

    def test_visual_reference_is_separate_provenance_and_context_paths_are_rejected(self):
        context = {'visualReferences': [{'id': 'board', 'location': 'https://www.figma.com/design/KEY/title',
                                         'scope': 'Current billing surface', 'status': 'observed'}]}
        profile = project._profile(context, self.root / 'PRODUCT.md', 'adaptive')
        self.assertEqual(profile['decisions'][0]['value']['designation'], 'visual reference; not a product requirement')
        self.assertIn('visual-board', {source['id'] for source in profile['sources']})
        with self.assertRaisesRegex(ValueError, 'absolute paths'):
            project._validate_context_safety({'requirements': [{'value': '/Users/private/file'}]})

    def test_context_credentials_do_not_reach_staged_files(self):
        for value in ('https://example.invalid/?access_token=synthetic-private-value',
                      {'authorization': 'synthetic-private-value'}):
            with self.subTest(valueType=type(value).__name__):
                with self.assertRaisesRegex(ValueError, 'credential') as error:
                    self.plan(context={'requirements': [{'id': 'unsafe', 'value': value}]})
                self.assertNotIn('synthetic-private-value', str(error.exception))
                self.assertFalse((self.root / '.kkdesign-kit/project/plans').exists())


class AgentPointerTests(unittest.TestCase):
    """Consented AGENTS.md/CLAUDE.md pointer blocks go through plan and apply."""

    setUp = ProjectLifecycleTests.setUp
    tearDown = ProjectLifecycleTests.tearDown
    write_source = ProjectLifecycleTests.write_source

    def pointer_plan(self, refresh=False, pointers=None):
        self.config.write_text(json.dumps({'sources': self.declarations}), encoding='utf-8')
        return project._plan(self.root, self.config, None, None, refresh, pointers)

    def test_pointer_is_added_to_a_missing_file_only_after_apply(self):
        plan = self.pointer_plan(pointers=['AGENTS.md'])
        change = next(item for item in plan['changes'] if item['path'] == 'AGENTS.md')
        self.assertEqual(change['action'], 'add')
        self.assertFalse((self.root / 'AGENTS.md').exists())
        project.apply_plan(self.root, plan['id'])
        text = (self.root / 'AGENTS.md').read_text(encoding='utf-8')
        self.assertEqual(text, project.POINTER_BLOCK)
        self.assertIn('[PRODUCT.md](PRODUCT.md)', text)
        self.assertIn('[DESIGN.md](DESIGN.md)', text)
        self.assertFalse((self.root / 'CLAUDE.md').exists())

    def test_existing_agent_file_content_is_preserved(self):
        original = '# Team rules\n\nUse tabs.\n'
        (self.root / 'CLAUDE.md').write_text(original, encoding='utf-8')
        plan = self.pointer_plan(pointers=['CLAUDE.md'])
        self.assertEqual(next(item for item in plan['changes'] if item['path'] == 'CLAUDE.md')['action'], 'update')
        self.assertFalse(plan['conflicts'])
        project.apply_plan(self.root, plan['id'])
        text = (self.root / 'CLAUDE.md').read_text(encoding='utf-8')
        self.assertTrue(text.startswith(original))
        self.assertEqual(text, original + '\n' + project.POINTER_BLOCK)

    def test_refresh_updates_the_block_in_place_without_duplicating(self):
        (self.root / 'AGENTS.md').write_text('Intro.\n', encoding='utf-8')
        project.apply_plan(self.root, self.pointer_plan(pointers=['AGENTS.md'])['id'])
        agents = self.root / 'AGENTS.md'
        stale = agents.read_text(encoding='utf-8').replace('Before UI', 'Old text before UI')
        agents.write_text(stale + 'Outro.\n', encoding='utf-8')
        # Refresh without the flag still maintains an existing block.
        refresh = self.pointer_plan(refresh=True)
        self.assertEqual(next(item for item in refresh['changes'] if item['path'] == 'AGENTS.md')['action'], 'update')
        project.apply_plan(self.root, refresh['id'])
        text = agents.read_text(encoding='utf-8')
        self.assertEqual(text, 'Intro.\n\n' + project.POINTER_BLOCK + 'Outro.\n')
        self.assertEqual(text.count(project.POINTER_START), 1)
        again = self.pointer_plan(refresh=True, pointers=['AGENTS.md'])
        self.assertEqual(next(item for item in again['changes'] if item['path'] == 'AGENTS.md')['action'], 'unchanged')
        project.apply_plan(self.root, again['id'])
        self.assertEqual(agents.read_text(encoding='utf-8'), text)

    def test_declined_consent_plans_and_writes_no_agent_file(self):
        (self.root / 'CLAUDE.md').write_text('Mine.\n', encoding='utf-8')
        plan = self.pointer_plan()
        self.assertFalse({'AGENTS.md', 'CLAUDE.md'} & {item['path'] for item in plan['changes']})
        project.apply_plan(self.root, plan['id'])
        self.assertFalse((self.root / 'AGENTS.md').exists())
        self.assertEqual((self.root / 'CLAUDE.md').read_text(encoding='utf-8'), 'Mine.\n')

    def test_agent_file_edited_after_planning_blocks_apply(self):
        (self.root / 'AGENTS.md').write_text('Before.\n', encoding='utf-8')
        plan = self.pointer_plan(pointers=['AGENTS.md'])
        (self.root / 'AGENTS.md').write_text('Changed meanwhile.\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            project.apply_plan(self.root, plan['id'])
        self.assertEqual((self.root / 'AGENTS.md').read_text(encoding='utf-8'), 'Changed meanwhile.\n')

    def test_malformed_markers_and_unknown_targets_are_rejected(self):
        (self.root / 'AGENTS.md').write_text(project.POINTER_START + '\nno end\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.pointer_plan()
        with self.assertRaises(ValueError):
            self.pointer_plan(pointers=['README.md'])

    def test_rollback_restores_the_original_agent_file(self):
        (self.root / 'CLAUDE.md').write_bytes(b'Windows rules.\r\n')
        plan = self.pointer_plan(pointers=['CLAUDE.md'])
        project.apply_plan(self.root, plan['id'])
        crlf_block = project.POINTER_BLOCK.replace('\n', '\r\n').encode('utf-8')
        self.assertEqual((self.root / 'CLAUDE.md').read_bytes(), b'Windows rules.\r\n\r\n' + crlf_block)
        project.rollback(self.root, plan['id'])
        self.assertEqual((self.root / 'CLAUDE.md').read_bytes(), b'Windows rules.\r\n')

    def test_cli_flag_stages_the_pointer(self):
        self.config.write_text(json.dumps({'sources': self.declarations}), encoding='utf-8')
        with mock.patch('builtins.print') as printed:
            code = project.main(['init', '--project', str(self.root), '--sources', str(self.config),
                                 '--agent-pointer', 'AGENTS.md'])
        self.assertEqual(code, 0)
        result = json.loads(printed.call_args[0][0])
        self.assertIn('AGENTS.md', {item['path'] for item in result['changes']})
        self.assertFalse((self.root / 'AGENTS.md').exists())


if __name__ == '__main__':
    unittest.main()
