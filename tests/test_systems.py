import hashlib
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
from urllib.error import URLError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import kkdesign_conform as conform  # noqa: E402
import kkdesign_install  # noqa: E402
import kkdesign_project as project_kit  # noqa: E402
import kkdesign_run  # noqa: E402
import kkdesign_systems as systems  # noqa: E402

BRANDS = ('#2457a6', '#16a34a', '#facc15', '#111111', '#dc2626', '#ffffff', '#777777')


def synthetic_theme():
    """A made-up theme in the shape of the upstream file."""
    def rows(light):
        values = {name: 'oklch(0.97 0 0)' if light else 'oklch(0.2 0 0)' for name in systems.COLOR_NAMES}
        values.update({name: 'oklch(0.2 0 0)' if light else 'oklch(0.98 0 0)' for name in values
                       if name.endswith('foreground')})
        values.update(background='oklch(1 0 0)' if light else 'oklch(0.145 0 0)',
                      primary='oklch(0.205 0 0)' if light else 'oklch(0.3 0 0)',
                      destructive='oklch(0.577 0.245 27.325)')
        values['primary-foreground'] = values['sidebar-primary-foreground'] = 'oklch(0.985 0 0)'
        values['sidebar-primary'] = values['primary'] if light else 'oklch(0.488 0.243 264.376)'
        if light:
            values['radius'] = '0.625rem'
        else:
            values['border'] = 'oklch(1 0 0 / 10%)'
        return ''.join('        %s: "%s",\n' % ('"%s"' % key if '-' in key else key, value)
                       for key, value in values.items())
    return ('export const THEMES = [\n  {\n    name: "neutral",\n    cssVars: {\n      light: {\n' + rows(True) +
            '      },\n      dark: {\n' + rows(False) + '      },\n    },\n  },\n]\n').encode()


SCALES = b'''@theme default {
  --font-sans: ui-sans-serif, 'Segoe UI',
    sans-serif;
  --font-mono: monospace;
  --color-red-500: oklch(63.7% 0.237 25.331);
  --spacing: 0.25rem;
  --breakpoint-md: 48rem;
  --text-sm: 0.875rem;
  --text-sm--line-height: calc(1.25 / 0.875);
  --text-5xl: 3rem;
  --text-5xl--line-height: 1;
  --font-weight-bold: 700;
  --tracking-tight: -0.025em;
  --leading-tight: 1.25;
  --radius-xs: 0.125rem;
  --shadow-2xs: 0 1px rgb(0 0 0 / 0.05);
  --shadow-md: 0 4px 6px -1px rgb(0 0 0 / 0.1), 0 2px 4px -2px rgb(0 0 0 / 0.1);
  --text-shadow-sm: 0px 1px 0px rgb(0 0 0 / 0.075);
}
'''
UPSTREAM = {
    'themes.ts': synthetic_theme(), 'theme.css': SCALES, 'LICENSE': b'Synthetic license\n',
    'button.tsx': b'<button className="bg-primary text-primary-foreground hover:bg-primary/90" />\n',
    'dialog.tsx': b'<div className="bg-background border-t-border" />\n', 'badge.tsx': b'<i className="bg-muted" />\n',
    'use-mobile.ts': b'export const synthetic = true\n'}


def synthetic_catalog():
    def entry(name, target):
        return {'origin': 'demo', 'path': name, 'target': target, 'bytes': len(UPSTREAM[name]),
                'sha256': hashlib.sha256(UPSTREAM[name]).hexdigest()}

    def component(name, *depends, **extra):
        return dict({'file': entry(name + '.tsx', 'source/ui/' + name + '.tsx.txt'), 'dependsOn': list(depends),
                     'npm': ['pkg-' + name]}, **extra)
    return {'schemaVersion': '1.0.0', 'id': 'demo', 'name': 'Demo DS', 'version': '1.0.0', 'platforms': ['web'],
            'directory': 'demo', 'defaults': {'theme': 'neutral'},
            'origins': {'demo': {'name': 'Demo', 'version': '1.0.0', 'license': 'MIT', 'homepage': 'https://example.com',
                                 'base': 'https://example.com/pinned/'}},
            'foundation': {'colors': entry('themes.ts', 'source/themes.ts.txt'),
                           'scales': entry('theme.css', 'source/theme.css.txt'),
                           'license': entry('LICENSE', 'licenses/demo.txt')},
            'suggested': ['button'], 'helpers': {'use-mobile': entry('use-mobile.ts', 'source/hooks/use-mobile.ts.txt')},
            'components': {'button': component('button'), 'dialog': component('dialog', 'button'),
                           'badge': component('badge', helpers=['use-mobile'])}}


class SystemsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name).resolve()
        self.project, catalogs = base / 'app', base / 'catalogs'
        self.project.mkdir()
        catalogs.mkdir()
        (catalogs / 'demo.json').write_text(json.dumps(synthetic_catalog()), encoding='utf-8')
        patcher = patch.object(systems, 'CATALOGS', catalogs)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.requests = []
        self.root = self.project / 'design/system/demo'

    def download(self, url, limit):
        self.requests.append(url)
        return UPSTREAM[url.rsplit('/', 1)[1]][:limit]

    def fetch(self, brand='#2457A6', components='button', **options):
        return systems.fetch(self.project, 'demo', brand, components, write=True, download=self.download, **options)

    def tokens(self, name='tokens.json'):
        return json.loads((self.root / name).read_text(encoding='utf-8'))

    def tree(self):
        return {path.relative_to(self.project).as_posix(): path.read_bytes()
                for path in self.project.rglob('*') if path.is_file() and '.kkdesign-kit' not in path.parts}

    def test_plan_is_offline_and_lists_dependencies(self):
        result = systems.fetch(self.project, 'demo', '#2457A6', 'dialog', download=self.download)
        self.assertEqual((result['written'], result['addedDependencies']), (False, ['button']))
        self.assertEqual(result['npmNotInstalled'], ['pkg-button', 'pkg-dialog'])
        self.assertIn('https://example.com/pinned/button.tsx', [row['url'] for row in result['download']['files']])
        self.assertEqual(self.requests, [])
        self.assertEqual(self.tree(), {})

    def test_foundation_is_whole_without_components(self):
        self.fetch(components='none')
        tokens = self.tokens()
        self.assertEqual(set(tokens), {'color', 'brand', 'font', 'spacing', 'radius', 'shadow', 'breakpoint'})
        self.assertEqual(set(tokens['font']), {'family', 'size', 'weight', 'line-height', 'leading', 'tracking'})
        self.assertEqual(self.tokens('ds.json')['components'], [])
        self.assertEqual(tokens['spacing']['0_5']['$value'], {'value': .125, 'unit': 'rem'})
        self.assertEqual(tokens['radius']['md']['$value'], {'value': .5, 'unit': 'rem'})
        self.assertEqual(tokens['font']['line-height']['sm']['$value'], 1.428571)
        self.assertEqual(tokens['font']['family']['sans']['$value'], ['ui-sans-serif', 'Segoe UI', 'sans-serif'])
        self.assertEqual([len(tokens['shadow'][name]['$value']) for name in ('2xs', 'md')], [1, 2])
        self.assertEqual(tokens['shadow']['md']['$value'][0]['spread'], {'value': -1, 'unit': 'px'})
        self.assertEqual(self.tokens('themes/dark.json')['color']['border']['$value']['alpha'], .1)

    def test_fetched_system_goes_through_init(self):
        result = self.fetch(components='dialog')
        self.assertFalse([path for path in self.root.rglob('*.tsx')])
        plan = project_kit.init_project(self.project, self.project / result['sourceConfig'])
        project_kit.apply_plan(self.project, plan['id'])
        source = json.loads((self.project / 'design/sources.json').read_text(encoding='utf-8'))['sources'][0]
        self.assertEqual([item['id'] for item in source['assets']['components']], ['button', 'dialog'])
        self.assertEqual(source['assets']['components'][0]['data']['tokens'],
                         ['color.primary', 'color.primary-foreground'])
        self.assertEqual({item['id'] for item in source['assets']['modes']}, {'theme/light', 'theme/dark'})
        screen = self.project / 'src/screen.css'
        screen.parent.mkdir()
        screen.write_text('.a{color:oklch(0.7 0.2 300)}', encoding='utf-8')
        output = io.StringIO()
        with patch('os.getcwd', return_value=str(self.project)), redirect_stdout(output):
            conform.main(['check', '--project', str(self.project), 'src', 'design/system', '--fail-on', 'none'])
        findings = json.loads(output.getvalue())['findings']
        self.assertEqual({finding['path'] for finding in findings}, {'src/screen.css'})

    def test_bad_download_writes_nothing(self):
        def failing(url, limit):
            if url.endswith('dialog.tsx'):
                raise URLError('offline')
            return self.download(url, limit)
        cases = {'Checksum mismatch': lambda url, limit: self.download(url, limit).replace(b'bg-primary', b'bg-danger!'),
                 'Checksum': lambda url, limit: self.download(url, limit) + b'x', 'Download failed': failing}
        for message, download in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                systems.fetch(self.project, 'demo', None, 'dialog', write=True, download=download)
            self.assertEqual(list(self.project.iterdir()), [])

    def test_failed_write_leaves_no_partial_system(self):
        real = systems.atomic_write_bytes

        def broken(path, data, **options):
            if path.name == 'system.json':
                raise OSError('disk full')
            real(path, data, **options)
        with patch.object(systems, 'atomic_write_bytes', broken), self.assertRaises(OSError):
            self.fetch()
        self.assertEqual(self.tree(), {})
        self.fetch()
        before = self.tree()
        with patch.object(systems, 'atomic_write_bytes', side_effect=OSError('disk full')), self.assertRaises(OSError):
            systems.rebrand(self.project, 'demo', '#16a34a', write=True)
        self.assertEqual(self.tree(), before)

    def test_existing_systems_are_not_overwritten(self):
        self.fetch()
        before = self.tree()
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.fetch()
        self.assertEqual(self.tree(), before)

    def test_existing_sources_need_agreement(self):
        (self.project / 'design').mkdir()
        (self.project / 'design/sources.json').write_text('{"sources": [{"id": "own-ds"}]}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'own-ds'):
            self.fetch()
        self.assertEqual(self.requests, [])
        result = self.fetch(alongside=True)
        self.assertEqual(result['declaration']['location'], 'design/system/demo')

    def test_brands_are_readable_in_both_modes(self):
        light, dark = '#ffffff', '#0a0a0a'
        for brand in BRANDS:
            modes, steps, _ = systems.brand_colors(brand, light, dark, '#e7000b')
            self.assertEqual(modes['light']['primary'], brand)
            self.assertEqual(len(steps), 11)
            for mode, page in (('light', light), ('dark', dark)):
                with self.subTest(brand=brand, mode=mode):
                    colors = modes[mode]
                    self.assertGreaterEqual(systems.contrast(colors['primary'], colors['primary-foreground']), 4.5)
                    self.assertGreaterEqual(systems.contrast(colors['brand-text'], page), 4.5)
                    self.assertGreaterEqual(systems.contrast(colors['ring'], page), 3)
        # Every gray has a readable text color, also where near-black alone falls short.
        for level in range(256):
            gray = '#' + '%02x' % level * 3
            self.assertGreaterEqual(systems.contrast(gray, systems.text_on(gray)), 4.5, gray)

    def test_brand_warnings(self):
        def warnings(brand):
            return ' '.join(systems.brand_colors(brand, '#ffffff', '#0a0a0a', '#e7000b')[2])
        self.assertIn('close to the error color', warnings('#dc2626'))
        self.assertIn('brand-text', warnings('#facc15'))
        self.assertEqual(warnings('#2457a6'), '')

    def test_brand_replaces_every_brand_role_and_can_be_removed(self):
        self.fetch(brand=None)
        original = self.tokens()
        self.assertNotIn('brand', original)
        plan = systems.rebrand(self.project, 'demo', '#16A34A')
        self.assertEqual((plan['written'], self.tokens()), (False, original))
        systems.rebrand(self.project, 'demo', '#16A34A', write=True)
        colors, dark = self.tokens()['color'], self.tokens('themes/dark.json')['color']
        self.assertEqual({colors[name]['$value']['hex'] for name in ('primary', 'sidebar-primary')}, {'#16a34a'})
        self.assertEqual(dark['sidebar-primary'], dark['primary'])
        self.assertEqual(colors['destructive'], original['color']['destructive'])
        self.assertIn('--primary: #16a34a;', (self.root / 'theme.css').read_text(encoding='utf-8'))
        systems.rebrand(self.project, 'demo', 'none', write=True)
        self.assertEqual(self.tokens(), original)

    def test_add_keeps_brand_and_foundation(self):
        self.fetch(brand='#16A34A')
        before = self.tree()
        self.requests.clear()
        result = systems.add(self.project, 'demo', 'badge,button', write=True, download=self.download)
        self.assertEqual((result['components'], result['alreadyPresent']), (['badge'], ['button']))
        self.assertEqual([url.rsplit('/', 1)[1] for url in self.requests], ['use-mobile.ts', 'badge.tsx'])
        after = self.tree()
        changed = {name.rsplit('/', 1)[1] for name in after if after[name] != before.get(name)}
        self.assertEqual(changed, {'ds.json', 'preview.html', 'system.json', 'badge.tsx.txt', 'use-mobile.ts.txt'})
        self.assertEqual(systems.rebrand(self.project, 'demo', '#111111')['editedByHand'], [])
        self.assertIn('already', systems.add(self.project, 'demo', 'badge', write=True)['next'])

    def test_hand_edits_are_not_replaced_silently(self):
        self.fetch()
        tokens = self.root / 'tokens.json'
        tokens.write_bytes(tokens.read_bytes().replace(b'0.875', b'0.9'))
        systems.add(self.project, 'demo', 'badge', write=True, download=self.download)
        self.assertIn(b'0.9', tokens.read_bytes())
        with self.assertRaisesRegex(ValueError, 'tokens.json'):
            systems.rebrand(self.project, 'demo', '#111111', write=True)
        systems.rebrand(self.project, 'demo', '#111111', write=True, discard=True)
        self.assertNotIn(b'0.9,', tokens.read_bytes())
        source = self.root / 'source/themes.ts.txt'
        source.write_bytes(source.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, 'original file was changed'):
            systems.rebrand(self.project, 'demo', '#2457a6', write=True)

    def test_other_pinned_version_stops(self):
        self.fetch()
        state = self.tokens('system.json')
        (self.root / 'system.json').write_text(json.dumps(dict(state, version='0.9.0')), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Upgrading is not supported'):
            systems.add(self.project, 'demo', 'badge', write=True, download=self.download)

    def test_command_line_errors(self):
        for arguments, message in ((['fetch', '--brand', 'blue'], 'six-digit hex'),
                                   (['fetch', '--components', 'buton'], 'Not in Demo DS'),
                                   (['add', '--components', 'badge'], 'run `fetch` first')):
            errors = io.StringIO()
            with self.subTest(arguments), redirect_stderr(errors):
                self.assertEqual(systems.main(arguments[:1] + ['--project', str(self.project), '--system', 'demo'] +
                                              arguments[1:]), 2)
            self.assertIn(message, errors.getvalue())

    def test_downloads_are_https_without_redirects(self):
        with self.assertRaisesRegex(ValueError, 'HTTPS'):
            systems._download('http://example.com/file', 10)
        self.assertIsNone(systems._NoRedirect().redirect_request(None, None, 302, 'Found', {}, 'https://example.org'))


class CatalogTest(unittest.TestCase):
    def test_shadcn_catalog_is_pinned_and_closed(self):
        catalog = systems.load_catalog('shadcn-ui')
        components = catalog['components']
        for origin in catalog['origins'].values():
            self.assertRegex(origin['base'], r'^https://raw\.githubusercontent\.com/[^/]+/[^/]+/(shadcn@|v)' +
                             re.escape(origin['version']) + '/$')
        rows = list(catalog['foundation'].values()) + list(catalog['helpers'].values()) + \
            [row['file'] for row in components.values()]
        self.assertEqual(len({row['target'] for row in rows}), len(rows))
        for row in rows:
            self.assertRegex(row['sha256'], r'^[0-9a-f]{64}$')
            self.assertRegex(row['target'], r'^(source|licenses)/[\w./-]+\.(txt|md)$')
            self.assertNotIn('..', row['path'] + row['target'])
            self.assertLessEqual(row['bytes'], systems._MAX_FILE)
        for name, row in components.items():
            self.assertLessEqual(set(row['dependsOn']), set(components), name)
            self.assertLessEqual(set(row.get('helpers', ())), set(catalog['helpers']), name)
        self.assertLessEqual(set(catalog['suggested']), set(components))
        self.assertEqual(components['dialog']['dependsOn'], ['button'])
        self.assertEqual(systems.select_components(catalog, 'Radio Group, date-picker'.split(',')[0])[0], ['radio-group'])

    def test_helper_is_packaged_and_documented(self):
        self.assertIn('kkdesign_systems', kkdesign_run.HELPERS)
        self.assertIn('kkdesign_systems.py', kkdesign_install.SCRIPTS)
        for guide in ('references/helpers.md', 'references/design-systems.md'):
            self.assertIn('kkdesign_systems', (ROOT / guide).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
