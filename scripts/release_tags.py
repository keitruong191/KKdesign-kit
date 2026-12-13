#!/usr/bin/env python3
"""Tag an owner-published marketplace release, Python 3.9+. Maintainer only.

Run by the `Marketplace release tags` workflow after both provider snapshots
are published. It checks both snapshots against each other and against the
source they were built from, then creates `v<version>`, `v<version>-claude`
and `v<version>-codex` and a draft GitHub release. Nothing is created until
every check passes, and an existing tag or release is never moved or changed.
Uses only the `gh` CLI and the standard library; not part of the skill payload.
"""
import argparse
import base64
import json
import re
import subprocess
import sys

SHA = re.compile(r'[0-9a-f]{40}')
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(?:(?:a|b|rc)[0-9]+)?')
REPO_URL = 'https://github.com/keitruong191/KKdesign-kit.git'
# provider -> (catalog file in the snapshot, how to read its version)
CATALOGS = {
    'claude': ('.claude-plugin/marketplace.json', lambda d: d['plugins'][0]['version']),
    'codex': ('plugins/kkdesign-kit/.codex-plugin/plugin.json', lambda d: d['version']),
}


class ReleaseError(Exception):
    pass


def plan(snapshots, source_version, source_on_main):
    """Return the release plan, or raise ReleaseError naming the first problem.

    snapshots: {provider: {'commit', 'provenance', 'catalogVersion'}} for
    claude and codex. source_version(commit) gives manifest.json's version at
    that source commit; source_on_main(commit) says whether main contains it.
    """
    if set(snapshots) != set(CATALOGS):
        raise ReleaseError('Both the claude and codex snapshot commits are required.')
    for provider, snap in snapshots.items():
        if not SHA.fullmatch(snap['commit']):
            raise ReleaseError(f'{provider} distribution commit must be a full lowercase SHA.')
        prov = snap['provenance']
        if prov.get('provider') != provider:
            raise ReleaseError(f'{provider} snapshot {snap["commit"]} has PROVENANCE provider {prov.get("provider")!r}.')
        if snap['catalogVersion'] != prov.get('version'):
            raise ReleaseError(f'{provider} snapshot catalog version {snap["catalogVersion"]} differs from PROVENANCE version {prov.get("version")}.')
    claude, codex = snapshots['claude'], snapshots['codex']
    if claude['commit'] == codex['commit']:
        raise ReleaseError('The claude and codex distribution commits must differ.')
    version = claude['provenance']['version']
    if codex['provenance']['version'] != version:
        raise ReleaseError(f'Snapshot versions differ: claude {version}, codex {codex["provenance"]["version"]}.')
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ReleaseError(f'Snapshot version {version!r} is not a release version.')
    canonical = claude['provenance'].get('canonicalCommit')
    if codex['provenance'].get('canonicalCommit') != canonical:
        raise ReleaseError('The two snapshots were built from different canonical commits.')
    if not isinstance(canonical, str) or not SHA.fullmatch(canonical):
        raise ReleaseError('PROVENANCE canonicalCommit must be a full lowercase SHA.')
    found = source_version(canonical)
    if found != version:
        raise ReleaseError(f'manifest.json at canonical commit {canonical} is version {found}, not {version}.')
    if not source_on_main(canonical):
        raise ReleaseError(f'Canonical commit {canonical} is not on main; release only reviewed, merged source.')
    tag = 'v' + version
    return {
        'version': version,
        'prerelease': not version.replace('.', '').isdigit(),
        'tags': {tag: canonical, tag + '-claude': claude['commit'], tag + '-codex': codex['commit']},
    }


def notes(release):
    version = release['version']
    tags = release['tags']
    tag = 'v' + version
    return f"""KKdesign-kit {version} marketplace release. Publish only after owner approval and native install verification.

| Tag | Commit |
| --- | --- |
| `{tag}` (source) | `{tags[tag]}` |
| `{tag}-claude` | `{tags[tag + '-claude']}` |
| `{tag}-codex` | `{tags[tag + '-codex']}` |

Claude Code:

```sh
claude plugin marketplace add '{REPO_URL}#{tag}-claude' --scope user &&
test "$(git -C "${{CLAUDE_CONFIG_DIR:-$HOME/.claude}}/plugins/marketplaces/kkdesign-kit-marketplace" rev-parse HEAD)" = {tags[tag + '-claude']} &&
claude plugin install kkdesign-kit@kkdesign-kit-marketplace --scope user
```

Codex:

```sh
codex plugin marketplace add {REPO_URL} --ref {tag}-codex &&
codex plugin add kkdesign-kit@kkdesign-kit-codex
```
"""


def gh(*args, check=True):
    result = subprocess.run(['gh', *args], capture_output=True, text=True)
    if check and result.returncode:
        raise ReleaseError(f'gh {" ".join(args)} failed: {result.stderr.strip()}')
    return result


def read_file(repo, path, ref):
    out = gh('api', f'repos/{repo}/contents/{path}?ref={ref}', '--jq', '.content').stdout
    return json.loads(base64.b64decode(out))


def exists(*args):
    return gh(*args, check=False).returncode == 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--repo', required=True, help='owner/name')
    parser.add_argument('--claude-commit', required=True)
    parser.add_argument('--codex-commit', required=True)
    parser.add_argument('--create', action='store_true', help='create the tags and draft release after every check passes')
    args = parser.parse_args(argv)
    repo = args.repo
    try:
        snapshots = {}
        for provider, commit in (('claude', args.claude_commit), ('codex', args.codex_commit)):
            if not SHA.fullmatch(commit):
                raise ReleaseError(f'{provider} distribution commit must be a full lowercase SHA.')
            path, read_version = CATALOGS[provider]
            snapshots[provider] = {
                'commit': commit,
                'provenance': read_file(repo, 'PROVENANCE.json', commit),
                'catalogVersion': read_version(read_file(repo, path, commit)),
            }
        release = plan(
            snapshots,
            lambda c: read_file(repo, 'manifest.json', c)['version'],
            lambda c: gh('api', f'repos/{repo}/compare/main...{c}', '--jq', '.status').stdout.strip() in ('behind', 'identical'),
        )
        tag = 'v' + release['version']
        if exists('release', 'view', tag, '--repo', repo):
            raise ReleaseError(f'Release {tag} already exists; refusing to overwrite it.')
        for name in release['tags']:
            if exists('api', f'repos/{repo}/git/ref/tags/{name}'):
                raise ReleaseError(f'Tag {name} already exists; refusing to move it.')
        print(json.dumps(release, indent=2))
        if not args.create:
            return 0
        for name, commit in release['tags'].items():
            gh('api', '--method', 'POST', f'repos/{repo}/git/refs', '-f', f'ref=refs/tags/{name}', '-f', f'sha={commit}')
            print(f'Created tag {name} at {commit}')
        flags = ['--prerelease'] if release['prerelease'] else []
        gh('release', 'create', tag, '--repo', repo, '--verify-tag', '--draft', *flags,
           '--title', f'KKdesign-kit {release["version"]}', '--notes', notes(release))
        print(f'Created draft release {tag}')
        return 0
    except (ReleaseError, KeyError, ValueError) as error:
        print(f'release_tags: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
