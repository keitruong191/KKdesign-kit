"""Release tag planning refuses inconsistent or unreviewed snapshots."""
import copy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import release_tags

SOURCE = 'a' * 40
CLAUDE = 'c' * 40
CODEX = 'd' * 40


def snapshots(version='0.5.0a4'):
    def snap(provider, commit):
        return {
            'commit': commit,
            'catalogVersion': version,
            'provenance': {'provider': provider, 'version': version, 'canonicalCommit': SOURCE},
        }
    return {'claude': snap('claude', CLAUDE), 'codex': snap('codex', CODEX)}


def run(snaps, manifest='0.5.0a4', on_main=True):
    return release_tags.plan(snaps, lambda c: manifest, lambda c: on_main)


class ReleaseTagPlanTests(unittest.TestCase):
    def test_tags_source_and_both_snapshots(self):
        release = run(snapshots())
        self.assertEqual(release['tags'], {
            'v0.5.0a4': SOURCE, 'v0.5.0a4-claude': CLAUDE, 'v0.5.0a4-codex': CODEX})
        self.assertTrue(release['prerelease'])
        self.assertFalse(run(snapshots('1.0.0'), manifest='1.0.0')['prerelease'])
        notes = release_tags.notes(release)
        self.assertIn('#v0.5.0a4-claude', notes)
        self.assertIn('--ref v0.5.0a4-codex', notes)
        self.assertIn(f'rev-parse HEAD)" = {CLAUDE}', notes)

    def assert_refused(self, snaps, message, **kwargs):
        with self.assertRaisesRegex(release_tags.ReleaseError, message):
            run(snaps, **kwargs)

    def test_refusals(self):
        snaps = snapshots()
        del snaps['codex']
        self.assert_refused(snaps, 'Both')
        snaps = snapshots()
        snaps['claude']['commit'] = 'C' * 40
        self.assert_refused(snaps, 'full lowercase SHA')
        snaps = snapshots()
        snaps['codex']['commit'] = CLAUDE
        self.assert_refused(snaps, 'must differ')
        snaps = snapshots()
        snaps['codex']['provenance']['provider'] = 'claude'
        self.assert_refused(snaps, 'PROVENANCE provider')
        snaps = snapshots()
        snaps['codex']['catalogVersion'] = '0.5.0a3'
        self.assert_refused(snaps, 'catalog version')
        snaps = snapshots()
        for snap in snaps.values():
            snap['provenance']['version'] = snap['catalogVersion'] = '0.5.0a4'
        snaps['codex'] = copy.deepcopy(snapshots('0.5.0a5')['codex'])
        self.assert_refused(snaps, 'versions differ')
        snaps = snapshots()
        snaps['codex']['provenance']['canonicalCommit'] = 'b' * 40
        self.assert_refused(snaps, 'different canonical')
        self.assert_refused(snapshots('0.5.0a4 '), 'not a release version', manifest='0.5.0a4 ')
        self.assert_refused(snapshots(), 'manifest.json', manifest='0.5.0a3')
        self.assert_refused(snapshots(), 'not on main', on_main=False)


if __name__ == '__main__':
    unittest.main()
