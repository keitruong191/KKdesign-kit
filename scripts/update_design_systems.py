#!/usr/bin/env python3
"""Maintainer tool: rebuild templates/design-systems/shadcn-ui.json from the pinned upstream files.

Downloads the files at the two tags below, measures their size and SHA-256 and reads component
dependencies from the imports in the source. (The upstream registry list misses some of them.)
The catalog stores addresses and checksums only; upstream content never enters this repository.
Not part of the installed package: `python scripts/update_design_systems.py` after changing a tag.
"""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
SHADCN, TAILWIND = '4.24.1', '4.3.0'
APP = 'apps/v4/registry/'
STYLE = APP + 'new-york-v4/'
ORIGINS = {
    'shadcn-ui': {
        'name': 'shadcn/ui', 'version': SHADCN, 'license': 'MIT', 'homepage': 'https://ui.shadcn.com',
        'base': 'https://raw.githubusercontent.com/shadcn-ui/ui/shadcn@' + SHADCN + '/'},
    'tailwindcss': {
        'name': 'Tailwind CSS', 'version': TAILWIND, 'license': 'MIT', 'homepage': 'https://tailwindcss.com',
        'base': 'https://raw.githubusercontent.com/tailwindlabs/tailwindcss/v' + TAILWIND + '/'},
}
FOUNDATION = {
    'colors': ('shadcn-ui', APP + 'themes.ts', 'source/themes.ts.txt'),
    'scales': ('tailwindcss', 'packages/tailwindcss/theme.css', 'source/tailwind-theme.css.txt'),
    'license-shadcn-ui': ('shadcn-ui', 'LICENSE.md', 'licenses/shadcn-ui.md'),
    'license-tailwindcss': ('tailwindcss', 'LICENSE', 'licenses/tailwindcss.txt'),
}
SUGGESTED = ['button', 'input', 'textarea', 'select', 'checkbox', 'radio-group', 'switch', 'card', 'dialog',
             'tabs', 'badge', 'alert']
# Listed upstream, but their files do not exist at this tag.
MISSING = {'toast'}


def download(origin, path):
    with urlopen(ORIGINS[origin]['base'] + path, timeout=60) as response:
        return response.read()


def entry(origin, path, target, data):
    return {'origin': origin, 'path': path, 'target': target, 'bytes': len(data),
            'sha256': hashlib.sha256(data).hexdigest()}


def main():
    listing = download('shadcn-ui', STYLE + 'ui/_registry.ts').decode('utf-8')
    names = [name for name in re.findall(r'^    name: "([a-z0-9-]+)"', listing, re.M) if name not in MISSING]
    with ThreadPoolExecutor(8) as pool:
        sources = dict(zip(names, pool.map(lambda name: download('shadcn-ui', STYLE + 'ui/' + name + '.tsx'), names)))
        foundation = {key: entry(*row, data) for (key, row), data in
                      zip(FOUNDATION.items(), pool.map(lambda row: download(row[0], row[1]), FOUNDATION.values()))}
    components, helpers = {}, {}
    for name in sorted(sources):
        text = sources[name].decode('utf-8')
        imports = set(re.findall(r'from "([^"]+)"', text))
        local = {tuple(item.rsplit('/', 2)[-2:]) for item in imports if item.startswith('@/')}
        unknown = {item for item in local if item[0] not in ('ui', 'hooks')} | \
            {item for item in local if item[0] == 'ui' and item[1] not in sources}
        if unknown or any(item.startswith('.') for item in imports):
            raise SystemExit(name + ': unsupported import ' + repr(sorted(unknown) or sorted(imports)))
        for kind, helper in sorted(local):
            if kind == 'hooks' and helper not in helpers:
                path = STYLE + 'hooks/' + helper + '.ts'
                helpers[helper] = entry('shadcn-ui', path, 'source/hooks/' + helper + '.ts.txt',
                                        download('shadcn-ui', path))
        packages = {'/'.join(item.split('/')[:2 if item.startswith('@') else 1])
                    for item in imports if not item.startswith('@/')} - {'react'}
        row = {'file': entry('shadcn-ui', STYLE + 'ui/' + name + '.tsx', 'source/ui/' + name + '.tsx.txt',
                             sources[name]),
               'dependsOn': sorted(item for kind, item in local if kind == 'ui' and item != name),
               'npm': sorted(packages)}
        hooks = sorted(item for kind, item in local if kind == 'hooks')
        if hooks:
            row['helpers'] = hooks
        components[name] = row
    document = {
        'schemaVersion': '1.0.0', 'id': 'shadcn-ui', 'name': 'shadcn/ui', 'version': SHADCN,
        'platforms': ['web'], 'converter': 'shadcn-tailwind-v4', 'directory': 'shadcn',
        'defaults': {'theme': 'neutral', 'primitives': 'Radix', 'style': 'New York'},
        'origins': ORIGINS, 'foundation': foundation, 'suggested': SUGGESTED, 'helpers': helpers,
        'components': components}
    target = ROOT / 'templates/design-systems/shadcn-ui.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes((json.dumps(document, indent=2, ensure_ascii=False) + '\n').encode('utf-8'))
    print(len(components), 'components,', target.stat().st_size, 'bytes')


if __name__ == '__main__':
    main()
