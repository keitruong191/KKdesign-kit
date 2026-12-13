#!/usr/bin/env python3
"""Opt-in probe: does the installed Codex CLI read the Codex plugin layout we ship?

Builds the Codex marketplace, installs it into a disposable CODEX_HOME through
the real `codex plugin` commands, then reads the plugin back over the local
app server (`plugin/read`) and the model-visible skill list
(`codex debug prompt-input`). Checks version, interface, keywords and skill
discovery for the shipped `.codex-plugin/plugin.json` layout.

With --compare-root-manifest it also installs a copy that uses only a root
`plugin.json` with `extensions.com.openai`, the layout newer Codex docs call
canonical, and reports what that CLI reads from it. That comparison is
evidence, not a pass/fail gate.

Never copies authentication or calls a model. Output stays in --output.
"""
import argparse
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import threading
import time
import zipfile

sys.dont_write_bytecode = True
import build_codex_marketplace as codex_marketplace
import kkdesign_install as kit

ROOT = Path(__file__).resolve().parents[1]
CATALOG = 'kkdesign-kit-codex'
SKILL = kit.IDENTIFIER + ':' + kit.IDENTIFIER
APP_SERVER_TIMEOUT = 120


def _env(home):
    env = {key: value for key, value in os.environ.items()
           if not any(word in key.upper() for word in
                      ('TOKEN', 'API_KEY', 'CODEX', 'OPENAI', 'CLAUDE', 'ANTHROPIC'))}
    env.update(HOME=str(home), USERPROFILE=str(home), CODEX_HOME=str(home / '.codex'),
               PYTHONDONTWRITEBYTECODE='1')
    return env


def _run(command, env, cwd):
    result = subprocess.run([str(part) for part in command], env=env, cwd=cwd,
                            capture_output=True, text=True, timeout=300)
    if result.returncode:
        raise ValueError('Command failed: ' + ' '.join(map(str, command[:4])) + '\n' + result.stderr[-2000:])
    return result.stdout


def _git_snapshot(directory, env):
    git_env = dict(env, GIT_AUTHOR_NAME='probe', GIT_AUTHOR_EMAIL='probe@example.invalid',
                   GIT_COMMITTER_NAME='probe', GIT_COMMITTER_EMAIL='probe@example.invalid')
    for command in (['git', 'init', '-q'], ['git', 'add', '-A'], ['git', 'commit', '-q', '-m', 'probe']):
        _run(command, git_env, directory)


def _plugin_read(codex, env, cwd, catalog_path):
    process = subprocess.Popen([codex, 'app-server'], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, env=env, cwd=cwd)
    try:
        def send(message):
            process.stdin.write(json.dumps(message) + '\n')
            process.stdin.flush()

        lines = queue.Queue()

        def pump():
            for line in iter(process.stdout.readline, ''):
                lines.put(line)
            lines.put('')  # end of output
        threading.Thread(target=pump, daemon=True).start()
        deadline = time.monotonic() + APP_SERVER_TIMEOUT

        def receive(identifier):
            while True:
                try:
                    line = lines.get(timeout=max(0.0, deadline - time.monotonic()))
                except queue.Empty:
                    raise ValueError('Codex app server did not answer within '
                                     + str(APP_SERVER_TIMEOUT) + ' seconds') from None
                if not line:
                    raise ValueError('Codex app server closed before answering')
                message = json.loads(line)
                if message.get('id') == identifier:
                    if 'error' in message:
                        raise ValueError('plugin/read failed: ' + json.dumps(message['error']))
                    return message['result']
        send({'id': 1, 'method': 'initialize', 'params': {'clientInfo': {'name': 'kkdesign-probe', 'version': '0'}}})
        receive(1)
        send({'method': 'initialized'})
        send({'id': 2, 'method': 'plugin/read',
              'params': {'pluginName': kit.IDENTIFIER, 'marketplacePath': str(catalog_path)}})
        return receive(2)['plugin']
    finally:
        process.kill()
        process.wait(timeout=30)


def _install_and_read(codex, marketplace, home, work):
    home.mkdir(mode=0o700)
    (home / '.codex').mkdir(mode=0o700)
    env = _env(home)
    _git_snapshot(marketplace, env)
    _run([codex, 'plugin', 'marketplace', 'add', marketplace], env, work)
    added = _run([codex, 'plugin', 'add', kit.IDENTIFIER + '@' + CATALOG], env, work)
    root = next((line.split(':', 1)[1].strip() for line in added.splitlines()
                 if line.startswith('Installed plugin root:')), None)
    plugin = _plugin_read(codex, env, work, marketplace / '.agents/plugins/marketplace.json')
    prompt = _run([codex, 'debug', 'prompt-input', 'probe'], env, work)
    summary = plugin['summary']
    return {'installedRoot': root,
            'installedVersionDirectory': Path(root).name if root else None,
            'localVersion': summary.get('localVersion'),
            'interface': {key: value for key, value in (summary.get('interface') or {}).items() if value},
            'keywords': summary.get('keywords'),
            'skills': [skill['name'] for skill in plugin.get('skills', [])],
            'skillInPromptInput': SKILL + ': (file:' in prompt}


def _root_manifest_copy(source, target):
    shutil.copytree(source, target)
    plugin = target / 'plugins' / kit.IDENTIFIER
    adapter = plugin / '.codex-plugin/plugin.json'
    legacy = json.loads(adapter.read_text(encoding='utf-8'))
    root = {key: legacy[key] for key in ('name', 'version', 'description', 'author', 'homepage',
                                          'repository', 'license', 'keywords') if key in legacy}
    root['extensions'] = {'com.openai': {'interface': legacy['interface']}}
    shutil.rmtree(plugin / '.codex-plugin')
    (plugin / 'plugin.json').write_text(json.dumps(root, indent=2) + '\n', encoding='utf-8')


def probe(output, codex, compare_root):
    output = output.absolute()
    output.mkdir(parents=True, mode=0o700, exist_ok=False)
    version = kit.read_json(ROOT / 'manifest.json')['version']
    adapter = kit.read_json(ROOT / 'packaging/codex/.codex-plugin/plugin.json')
    archive = output / 'codex-marketplace.zip'
    codex_marketplace.package(ROOT, archive)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(output / 'shipped')
    shipped = output / 'shipped/kkdesign-codex-marketplace'
    work = output / 'unrelated project'
    work.mkdir()
    result = {'codexVersion': _run([codex, '--version'], os.environ.copy(), work).strip(),
              'expectedVersion': version}
    result['shipped'] = _install_and_read(codex, shipped, output / 'home-shipped', work)
    observed = result['shipped']
    failures = []
    if observed['installedVersionDirectory'] != version or observed['localVersion'] != version:
        failures.append('installed version does not match manifest.json')
    if observed['interface'].get('displayName') != adapter['interface']['displayName']:
        failures.append('interface.displayName was not read')
    if observed['keywords'] != adapter['keywords']:
        failures.append('keywords were not read')
    if SKILL not in observed['skills'] or not observed['skillInPromptInput']:
        failures.append('skill was not discovered')
    if compare_root:
        _root_manifest_copy(shipped, output / 'root-manifest')
        result['rootManifestOnly'] = _install_and_read(codex, output / 'root-manifest',
                                                       output / 'home-root-manifest', work)
    result['status'] = 'fail' if failures else 'pass'
    result['failures'] = failures
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='new private evidence directory')
    parser.add_argument('--codex', default=shutil.which('codex'), help='Codex CLI (default: codex on PATH)')
    parser.add_argument('--compare-root-manifest', action='store_true',
                        help='also install a root plugin.json-only copy and report what Codex reads')
    args = parser.parse_args()
    if not args.codex:
        parser.exit(2, 'Codex CLI not found; pass --codex\n')
    try:
        result = probe(args.output, args.codex, args.compare_root_manifest)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + '\n')
    print(json.dumps(result, indent=2))
    return 0 if result['status'] == 'pass' else 1


if __name__ == '__main__':
    sys.exit(main())
