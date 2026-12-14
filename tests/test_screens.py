import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import kkdesign_screens as screens  # noqa: E402
import kkdesign_project as project  # noqa: E402
from kkdesign_core import schema_errors  # noqa: E402

LOCATION = 'https://www.figma.com/design/EXAMPLEKEY123/Synthetic-App'
SCHEMA = ROOT / 'schemas/screen-index.schema.json'

# Synthetic get_metadata output in the shape Figma MCP returns for a page: a canvas root,
# sections (one nested), top-level frames, labels, inner frames and instances.
PAGE = '''<canvas id="1:1" name="App screens" x="0" y="0" width="0" height="0">
  <section id="2:1" name="Auth" x="0" y="0" width="2000" height="1000">
    <section id="2:2" name="Login" x="100" y="50" width="1400" height="900">
      <frame id="3:1" name="Login · Default" x="50" y="75" width="393" height="852">
        <instance id="3:2" name="Button" x="20" y="700" width="353" height="48" />
        <frame id="3:3" name="Container" x="0" y="100" width="393" height="200" />
      </frame>
      <frame id="3:4" name="Login · Error" x="500" y="75" width="393" height="852">
        <text id="3:5" name="Title" x="0" y="0" width="100" height="20" />
      </frame>
      <frame id="3:6" name="Login · Loading" x="950" y="75" width="393" height="852" />
      <text id="3:7" name="Login · Default" x="50" y="42" width="100" height="21" />
    </section>
  </section>
  <section id="4:1" name="Settings" x="0" y="1200" width="900" height="1000">
    <frame id="5:1" name="Settings" x="50" y="75" width="393" height="852">
      <instance id="5:2" name="Row" x="0" y="0" width="393" height="56" />
    </frame>
    <frame id="5:3" name="Profile" x="500" y="75" width="393" height="852">
      <instance id="5:4" name="Row" x="0" y="0" width="393" height="56" />
    </frame>
  </section>
  <frame id="6:1" name="Loose screen" x="3000" y="0" width="393" height="852">
    <instance id="6:2" name="Row" x="0" y="0" width="393" height="56" />
  </frame>
  <symbol id="7:1" name="Local component" x="3500" y="0" width="100" height="40" />
  <instance id="7:2" name="Local component" x="3500" y="100" width="100" height="40" />
</canvas>
IMPORTANT: After you call this tool, you MUST call get_design_context if trying to implement the design.'''

OTHER_PAGE = '''<canvas id="9:1" name="Archive" x="0" y="0" width="0" height="0">
  <frame id="9:2" name="Old home" x="0" y="0" width="393" height="852" />
</canvas>'''


def scan(text=PAGE):
    return screens.parse_figma_metadata(text, LOCATION)


def build(index, *texts, **kwargs):
    return screens.build_index(index, LOCATION, [scan(t) for t in texts], today=kwargs.pop('today', '2026-12-14'),
                               **kwargs)


def by_id(index, kind='screens'):
    return {row['id']: row for row in index[kind]}


class ParseTests(unittest.TestCase):
    def test_sections_are_flows_and_top_level_frames_are_screens(self):
        result = scan()
        self.assertEqual([s['id'] for s in result['scopes']], ['1:1'])
        self.assertEqual({f['id'] for f in result['flows']}, {'2:1', '2:2', '4:1'})
        self.assertEqual({s['id'] for s in result['screens']}, {'3:1', '3:4', '3:6', '5:1', '5:3', '6:1'})
        login = next(f for f in result['flows'] if f['id'] == '2:2')
        self.assertEqual(login['parentFlowId'], '2:1')
        self.assertEqual(login['sectionPath'], ['Auth', 'Login'])
        self.assertEqual((login['x'], login['y']), (100, 50))
        error = next(s for s in result['screens'] if s['id'] == '3:4')
        self.assertEqual(error['flowId'], '2:2')
        self.assertEqual(error['page'], {'id': '1:1', 'name': 'App screens'})
        self.assertEqual(error['state'], {'label': 'Error', 'kind': 'error'})
        self.assertEqual(error['link'], LOCATION + '?node-id=3-4')
        loose = next(s for s in result['screens'] if s['id'] == '6:1')
        self.assertIsNone(loose['flowId'])
        self.assertTrue(next(s for s in result['screens'] if s['id'] == '3:6')['empty'])

    def test_state_words(self):
        self.assertEqual(screens.screen_state('2.2 · Recovery consent · Unchecked')['kind'], 'selection')
        self.assertEqual(screens.screen_state('3 · Deletion failed')['kind'], 'error')
        self.assertEqual(screens.screen_state('Search - No results')['kind'], 'empty')
        self.assertIsNone(screens.screen_state('Settings'))
        self.assertIsNone(screens.screen_state('Login · Profile'))
        self.assertIsNone(screens.screen_state('Loading'))  # a single word is a screen name

    def test_section_root_without_page(self):
        result = scan('<section id="2:2" name="Login" x="0" y="0" width="10" height="10">'
                      '<frame id="3:1" name="Login" x="0" y="0" width="1" height="1" /></section>')
        self.assertEqual(result['scopes'][0]['kind'], 'section')
        self.assertIsNone(result['screens'][0]['page'])

    def test_rejects_bad_input(self):
        for text in ('No nodeId was provided. Listing the top-level pages', '<canvas id="1:1"',
                     '<!DOCTYPE x><canvas id="1:1" name="p"/>'):
            with self.assertRaises(ValueError):
                scan(text)
        with self.assertRaises(ValueError):
            scan('<canvas id="1:1" name="p"><frame id="2:1" name="a"/><frame id="2:1" name="b"/></canvas>')


class IndexTests(unittest.TestCase):
    def setUp(self):
        self.first, self.report = build(screens.empty_index(), PAGE)

    def test_first_index_is_valid_and_lists_everything_as_added(self):
        self.assertEqual(schema_errors(self.first, SCHEMA), [])
        self.assertEqual(screens.validate_index(self.first), [])
        self.assertEqual(self.report['counts'], {'flows': 3, 'screens': 6, 'missing': 0})
        self.assertEqual(len(self.report['added']), 9)
        self.assertEqual(self.first['sources'][0]['scans'][0]['scope'], '1:1')

    def test_rescan_without_change_reports_nothing(self):
        again, report = build(self.first, PAGE, today='2026-12-20')
        for key in ('added', 'relinked', 'changed', 'missing', 'needsConfirmation'):
            self.assertEqual(report[key], [], key)
        row = by_id(again)['3:1']
        self.assertEqual((row['firstSeen'], row['lastSeen']), ('2026-12-14', '2026-12-20'))

    def test_new_id_with_same_name_and_section_is_relinked(self):
        changed = PAGE.replace('id="3:4"', 'id="8:4"')
        again, report = build(self.first, changed)
        self.assertEqual(report['relinked'][0]['from'], '3:4')
        self.assertEqual(report['relinked'][0]['reason'], 'same name and section')
        row = by_id(again)['8:4']
        self.assertEqual(row['previousIds'], ['3:4'])
        self.assertEqual(row['firstSeen'], '2026-12-14')
        self.assertNotIn('3:4', by_id(again))

    def test_renamed_copy_at_same_place_is_relinked_by_position(self):
        changed = PAGE.replace('id="3:6" name="Login · Loading"', 'id="8:6" name="Login · Spinner"')
        again, report = build(self.first, changed)
        self.assertEqual(report['relinked'][0]['reason'], 'same section, position and size')
        self.assertEqual(by_id(again)['8:6']['previousIds'], ['3:6'])

    def test_same_name_in_another_section_asks_the_user(self):
        moved = PAGE.replace('<frame id="5:3" name="Profile" x="500"', '<frame id="8:3" name="Profile" x="700"')
        moved = moved.replace('<section id="4:1" name="Settings"', '<section id="4:9" name="Account"')
        again, report = build(self.first, moved)
        confirm = [item for item in report['needsConfirmation'] if item['kind'] == 'screen']
        self.assertEqual(confirm[0]['old']['id'], '5:3')
        self.assertEqual(confirm[0]['reason'], 'same name in another section')
        self.assertEqual(by_id(again)['5:3']['status'], 'missing')
        self.assertEqual(by_id(again)['8:3']['status'], 'present')
        linked, report = build(self.first, moved, links=[('5:3', '8:3'), ('4:1', '4:9')])
        self.assertEqual(by_id(linked)['8:3']['previousIds'], ['5:3'])
        self.assertEqual({item['reason'] for item in report['relinked']}, {'confirmed by user'})
        self.assertNotIn('5:3', by_id(linked))

    def test_two_candidates_are_not_guessed(self):
        doubled = PAGE.replace('id="3:1" name="Login · Default" x="50"', 'id="8:1" name="Login · Default" x="2400"').replace(
            '<frame id="3:6" name="Login · Loading" x="950"', '<frame id="8:2" name="Login · Default" x="1950"')
        again, report = build(self.first, doubled)
        self.assertEqual(report['relinked'], [])
        self.assertEqual({c['id'] for c in report['needsConfirmation'][0]['candidates']}, {'8:1', '8:2'})
        self.assertEqual(by_id(again)['3:1']['status'], 'missing')

    def test_deleted_screen_is_missing_then_pruned(self):
        deleted = PAGE.replace('<frame id="5:1" name="Settings" x="50" y="75" width="393" height="852">\n'
                               '      <instance id="5:2" name="Row" x="0" y="0" width="393" height="56" />\n'
                               '    </frame>\n', '')
        again, report = build(self.first, deleted, today='2026-12-15')
        self.assertEqual([item['id'] for item in report['missing']], ['5:1'])
        row = by_id(again)['5:1']
        self.assertEqual((row['status'], row['missingSince']), ('missing', '2026-12-15'))
        self.assertEqual(schema_errors(again, SCHEMA), [])
        still, report = build(again, deleted, today='2026-12-16')
        self.assertEqual(report['missing'], [])
        self.assertEqual(by_id(still)['5:1']['missingSince'], '2026-12-15')
        pruned, report = build(again, deleted, prune=True)
        self.assertEqual([item['id'] for item in report['pruned']], ['5:1'])
        self.assertNotIn('5:1', by_id(pruned))
        back, report = build(again, PAGE)
        self.assertEqual(by_id(back)['5:1']['status'], 'present')
        self.assertNotIn('missingSince', by_id(back)['5:1'])

    def test_pages_not_scanned_are_kept(self):
        both, _ = build(self.first, OTHER_PAGE)
        self.assertEqual(by_id(both)['3:1']['status'], 'present')
        self.assertEqual(by_id(both)['9:2']['status'], 'present')
        self.assertEqual([s['scope'] for s in both['sources'][0]['scans']], ['1:1', '9:1'])

    def test_bad_links_and_overlapping_scans_fail(self):
        with self.assertRaises(ValueError):
            build(self.first, PAGE, links=[('3:1', '3:4')])
        with self.assertRaises(ValueError):
            build(self.first, PAGE, links=[('nope', '3:4')])
        with self.assertRaises(ValueError):
            build(self.first, PAGE, PAGE)

    def test_find_by_words_and_flow(self):
        hits = screens.find(self.first, query='login error')['screens']
        self.assertEqual([h['id'] for h in hits], ['3:4'])
        self.assertEqual(screens.find(self.first, query='LOGIN')['screens'][0]['sectionPath'], ['Auth', 'Login'])
        flows = screens.find(self.first, flow='auth')['flows']
        self.assertEqual(flows[0]['id'], '2:1')
        self.assertEqual({s['id'] for s in flows[0]['screens']}, {'3:1', '3:4', '3:6'})
        self.assertEqual(flows[0]['stateKinds'], ['default', 'error', 'loading'])
        self.assertEqual(screens.find(self.first, query='login', page='archive')['screens'], [])


# A later scan of the Login section alone, as get_metadata returns it for that node: the
# section's own coordinates and no page or parent section. One new screen was added.
LOGIN_SECTION = '''<section id="2:2" name="Login" x="100" y="50" width="1900" height="900">
  <frame id="3:1" name="Login · Default" x="50" y="75" width="393" height="852" />
  <frame id="3:4" name="Login · Error" x="500" y="75" width="393" height="852" />
  <frame id="3:8" name="Login · Empty" x="1400" y="75" width="393" height="852" />
</section>'''


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.index, _ = build(screens.empty_index(), PAGE)

    def test_gaps_lists_missing_states_per_screen(self):
        result = screens.gaps(self.index, 'login')
        self.assertEqual(result['required'], ['loading', 'empty', 'error'])
        login = next(f for f in result['flows'] if f['id'] == '2:2')
        self.assertEqual([(s['screen'], s['missing']) for s in login['screens']], [('Login', ['empty'])])
        self.assertEqual(login['placeholders'], ['Login · Loading'])
        settings = screens.gaps(self.index, 'settings')['flows'][0]
        self.assertEqual({s['screen']: s['missing'] for s in settings['screens']},
                         {'Settings': ['loading', 'empty', 'error'], 'Profile': ['loading', 'empty', 'error']})
        custom = screens.gaps(self.index, 'login', required=['success', 'error'], not_applicable=['success'])
        self.assertEqual(custom['required'], ['error'])
        self.assertEqual(custom['flows'][0]['screens'][0]['missing'], [])

    def test_state_kinds_from_words(self):
        self.assertEqual(screens.state_kind('Error (offline)'), 'error')
        self.assertEqual(screens.state_kind('Permission prompt'), 'permission prompt')
        self.assertEqual(screens.base_name('2.2 · Recovery consent · Checked'), '2.2 · Recovery consent')
        self.assertEqual(screens.base_name('Settings'), 'Settings')

    def test_next_screen_goes_right_of_the_last_one(self):
        login = screens.find(self.index, flow='login')['flows'][0]
        self.assertEqual(login['nextScreen'], {'relativeTo': '2:2', 'x': 1400, 'y': 75, 'width': 393,
                                               'height': 852, 'gap': 57, 'fitsInSection': False})
        settings = next(f for f in self.index['flows'] if f['id'] == '4:1')
        self.assertEqual(screens.placement(self.index, settings)['x'], 950)
        auth = next(f for f in self.index['flows'] if f['id'] == '2:1')
        self.assertIsNone(screens.placement(self.index, auth)['width'])

    def test_section_scan_keeps_page_parents_and_detects_deletions(self):
        again, report = build(self.index, LOGIN_SECTION)
        self.assertEqual([item['id'] for item in report['added']], ['3:8'])
        self.assertEqual([item['id'] for item in report['missing']], ['3:6'])
        self.assertEqual(report['changed'], [])
        added = by_id(again)['3:8']
        self.assertEqual(added['sectionPath'], ['Auth', 'Login'])
        self.assertEqual(added['page'], {'id': '1:1', 'name': 'App screens'})
        self.assertEqual(added['scope'], '1:1')
        login = by_id(again, 'flows')['2:2']
        self.assertEqual((login['parentFlowId'], login['x'], login['width']), ('2:1', 100, 1900))
        self.assertEqual(by_id(again)['5:1']['status'], 'present')
        self.assertEqual(schema_errors(again, SCHEMA), [])
        full, report = build(again, PAGE.replace('<frame id="3:6"', '<frame id="3:8" name="Login · Empty" x="1400" y="75" width="393" height="852" />\n      <frame id="3:6"'))
        self.assertEqual(by_id(full)['3:6']['status'], 'present')


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        (self.project / 'design/captures').mkdir(parents=True)
        self.xml = self.project / 'design/captures/app-screens.xml'
        self.xml.write_text(PAGE, encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args):
        return subprocess.run([sys.executable, '-I', '-B', str(ROOT / 'scripts/kkdesign_screens.py'), *args],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8', timeout=60)

    def test_preview_does_not_write_and_write_does(self):
        args = ('index', '--project', str(self.project), '--location', LOCATION, '--metadata', str(self.xml))
        preview = self.run_cli(*args)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(json.loads(preview.stdout)['status'], 'preview')
        self.assertFalse((self.project / 'design/screens.json').exists())
        written = self.run_cli(*args, '--write')
        self.assertEqual(written.returncode, 0, written.stderr)
        self.assertTrue((self.project / 'design/screens.json').is_file())
        found = self.run_cli('find', '--project', str(self.project), '--flow', 'login')
        self.assertEqual(found.returncode, 0, found.stderr)
        self.assertEqual(len(json.loads(found.stdout)['flows'][0]['screens']), 3)
        self.assertEqual(project.validate_screen_index(self.project), [])
        gaps = self.run_cli('gaps', '--project', str(self.project), '--flow', 'login', '--require', 'Loading,success')
        self.assertEqual(gaps.returncode, 0, gaps.stderr)
        self.assertEqual(json.loads(gaps.stdout)['flows'][0]['screens'][0]['missing'], ['success'])
        task_dir = self.project / 'design/tasks/login-states'
        task_dir.mkdir(parents=True)
        (task_dir / 'task.json').write_text(json.dumps({'states': {
            'required': ['Empty', {'state': 'Error (offline)'}], 'notApplicable': ['Loading']}}), encoding='utf-8')
        gaps = self.run_cli('gaps', '--project', str(self.project), '--flow', 'login', '--task', 'login-states')
        self.assertEqual(gaps.returncode, 0, gaps.stderr)
        result = json.loads(gaps.stdout)
        self.assertEqual((result['required'], result['requiredFrom']), (['empty', 'error'], 'task login-states'))
        missing = self.run_cli('gaps', '--project', str(self.project), '--flow', 'login', '--task', '../x')
        self.assertEqual(missing.returncode, 1)
        checked = self.run_cli('validate', '--project', str(self.project))
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)

    def test_broken_index_fails_validation(self):
        (self.project / 'design/screens.json').write_text('{"kind": "screen-index"}', encoding='utf-8')
        self.assertTrue(project.validate_screen_index(self.project))
        result = self.run_cli('find', '--project', str(self.project), '--query', 'x')
        self.assertEqual(result.returncode, 1)


if __name__ == '__main__':
    unittest.main()
