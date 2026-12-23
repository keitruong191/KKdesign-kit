#!/usr/bin/env python3
"""Start a project from an open-source design system that stays at its own origin.

The kit ships only a catalog per system (templates/design-systems/*.json): addresses at a pinned
version, sizes, SHA-256 checksums and licenses. ``fetch`` lists what it would download and does
nothing else; with ``--write``, after the user agreed, it downloads exactly those files, checks
them and writes an ordinary local source under ``design/system/``. The foundation always comes
whole; components are chosen, and what they import comes along. ``brand`` recolors the foundation
from the files already in the project; ``add`` downloads more components.

Downloaded files are data: they are parsed, never executed, and stored with a ``.txt`` suffix so
that the app's compiler, linter and Tailwind do not pick them up.
"""

import argparse
import hashlib
import html
import json
import math
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import uuid

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from kkdesign_conform import normalize_color  # noqa: E402
from kkdesign_core import atomic_write_bytes, json_bytes, load  # noqa: E402
from kkdesign_project import _acquire_lock, _no_symlink, _release_lock  # noqa: E402

CATALOGS = ROOT / 'templates/design-systems'
SYSTEMS_DIR = 'design/system'
CONFIG_PATH = 'design/system/sources.json'
SCHEMA_VERSION = '1.0.0'
_TIMEOUT = 30
_MAX_FILE = 2 * 1024 * 1024
_HEX = re.compile(r'#?([0-9a-fA-F]{6})')
STEPS = (('50', .97), ('100', .94), ('200', .885), ('300', .81), ('400', .71), ('500', .63), ('600', .55),
         ('700', .48), ('800', .41), ('900', .35), ('950', .26))
# Color names every shadcn/ui theme defines; a source without one of them is not converted.
COLOR_NAMES = (
    'background', 'foreground', 'card', 'card-foreground', 'popover', 'popover-foreground', 'primary',
    'primary-foreground', 'secondary', 'secondary-foreground', 'muted', 'muted-foreground', 'accent',
    'accent-foreground', 'destructive', 'border', 'input', 'ring', 'chart-1', 'chart-2', 'chart-3', 'chart-4',
    'chart-5', 'sidebar', 'sidebar-foreground', 'sidebar-primary', 'sidebar-primary-foreground',
    'sidebar-accent', 'sidebar-accent-foreground', 'sidebar-border', 'sidebar-ring')
# The steps of Tailwind's spacing scale; every value is the step times the --spacing base.
SPACING_STEPS = ('0', '0.5', '1', '1.5', '2', '2.5', '3', '3.5', '4', '5', '6', '7', '8', '9', '10', '11', '12',
                 '14', '16', '20', '24', '28', '32', '36', '40', '44', '48', '52', '56', '60', '64', '72', '80', '96')
# shadcn/ui derives its radius scale from one base value.
RADIUS_FACTORS = (('sm', .6), ('md', .8), ('lg', 1), ('xl', 1.4), ('2xl', 1.8), ('3xl', 2.2), ('4xl', 2.6))


class SystemsError(ValueError):
    pass


# Color math -----------------------------------------------------------------------------------

def _linear(channel):
    return channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4


def _channels(color):
    return [_linear(int(color[index:index + 2], 16) / 255) for index in (1, 3, 5)]


def _luminance(color):
    red, green, blue = _channels(color)
    return .2126 * red + .7152 * green + .0722 * blue


def contrast(first, second):
    """Unrounded WCAG contrast ratio of two opaque #rrggbb colors."""
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + .05) / (low + .05)


def to_oklch(color):
    """(lightness, chroma, hue in degrees) of #rrggbb."""
    red, green, blue = _channels(color)
    long = (.4122214708 * red + .5363325363 * green + .0514459929 * blue) ** (1 / 3)
    medium = (.2119034982 * red + .6806995451 * green + .1073969566 * blue) ** (1 / 3)
    short = (.0883024619 * red + .2817188376 * green + .6299787005 * blue) ** (1 / 3)
    lightness = .2104542553 * long + .7936177850 * medium - .0040720468 * short
    a = 1.9779984951 * long - 2.4285922050 * medium + .4505937099 * short
    b = .0259040371 * long + .7827717662 * medium - .8086757660 * short
    return lightness, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def _in_gamut(lightness, chroma, hue):
    a, b = chroma * math.cos(math.radians(hue)), chroma * math.sin(math.radians(hue))
    long = (lightness + .3963377774 * a + .2158037573 * b) ** 3
    medium = (lightness - .1055613458 * a - .0638541728 * b) ** 3
    short = (lightness - .0894841775 * a - 1.2914855480 * b) ** 3
    return all(-1e-4 <= value <= 1.0001 for value in (
        4.0767416621 * long - 3.3077115913 * medium + .2309699292 * short,
        -1.2684380046 * long + 2.6097574011 * medium - .3413193965 * short,
        -.0041960863 * long - .7034186147 * medium + 1.7076147010 * short))


def ramp(brand):
    """Eleven steps with the brand's hue; chroma falls off toward both ends and stays inside sRGB."""
    _, chroma, hue = to_oklch(brand)
    steps = {}
    for name, lightness in STEPS:
        amount = chroma * min(1, 1.15 - abs(lightness - .6) * 1.6)
        while amount > 0 and not _in_gamut(lightness, amount, hue):
            amount -= .002
        steps[name] = normalize_color('oklch(%.4f %.4f %.2f)' % (lightness, max(amount, 0), hue))
    return steps


def text_on(background):
    """White or near-black, whichever reads better; pure black where near-black misses 4.5:1."""
    best = max(('#ffffff', '#0a0a0a'), key=lambda color: contrast(color, background))
    if contrast(best, background) < 4.5:
        best = max(('#ffffff', '#000000'), key=lambda color: contrast(color, background))
    return best


def parse_brand(text):
    match = _HEX.fullmatch((text or '').strip())
    if not match:
        raise SystemsError('Brand color must be a six-digit hex color such as #2457A6')
    return '#' + match.group(1).lower()


def brand_colors(brand, light, dark, destructive):
    """Colors the brand replaces in each mode, the ramp and warnings. light/dark are page backgrounds."""
    steps = ramp(brand)

    def first(names, background, minimum):
        """The brand itself, else the first step that reaches the ratio, else the last one tried."""
        candidates = [brand] + [steps[name] for name in names]
        return next((color for color in candidates if contrast(color, background) >= minimum), candidates[-1])
    darker, lighter = ('600', '700', '800', '900', '950'), ('400', '300', '200', '100', '50')
    modes = {}
    for mode, background, primary, names in (
            ('light', light, brand, darker), ('dark', dark, first(lighter, dark, 7), lighter)):
        ring = first(names, background, 3)
        modes[mode] = {'primary': primary, 'primary-foreground': text_on(primary), 'ring': ring,
                       'sidebar-primary': primary, 'sidebar-primary-foreground': text_on(primary),
                       'sidebar-ring': ring, 'brand-text': first(names, background, 4.5)}
    warnings = []
    on_page = contrast(brand, light)
    if on_page < 4.5:
        warnings.append('The brand color as text on the light background reaches only %.2f:1. Use color.brand-text '
                        '(%s) for links and text buttons.' % (on_page, modes['light']['brand-text']))
    if on_page < 3:
        warnings.append('A solid brand button has %.2f:1 against the light background; WCAG asks 3:1 where the '
                        'fill alone shows that it is a control.' % on_page)
    (lightness, chroma, hue), (error_l, error_c, error_h) = to_oklch(brand), to_oklch(destructive)
    if min(chroma, error_c) > .08 and abs((hue - error_h + 180) % 360 - 180) < 25 and abs(lightness - error_l) < .2:
        warnings.append('The brand color is close to the error color (%s). Destructive actions and errors need an '
                        'icon or wording that sets them apart.' % destructive)
    return modes, steps, warnings


# Catalog --------------------------------------------------------------------------------------

def catalogs():
    return {path.stem: path for path in sorted(CATALOGS.glob('*.json'))}


def load_catalog(identifier):
    available = catalogs()
    if identifier not in available:
        raise SystemsError('Unknown design system: ' + str(identifier) + '. Available: ' + ', '.join(available))
    return load(available[identifier])


def select_components(catalog, text):
    """Resolve 'suggested', 'all', 'none' or a comma list; return (chosen, added dependencies)."""
    known = catalog['components']
    text = (text or '').strip()
    if text == 'none':
        chosen = []
    elif text in ('all', 'suggested'):
        chosen = sorted(known) if text == 'all' else list(catalog['suggested'])
    else:
        chosen = list(dict.fromkeys(re.sub(r'[\s_]+', '-', part.strip().lower())
                                    for part in text.split(',') if part.strip()))
        if not chosen:
            raise SystemsError('Name components, or use suggested, all or none')
        unknown = [name for name in chosen if name not in known]
        if unknown:
            raise SystemsError('Not in ' + catalog['name'] + ' ' + catalog['version'] + ': ' + ', '.join(unknown) +
                               '. Run `list` for the names.')
    seen, queue = set(chosen), list(chosen)
    while queue:
        for dependency in known[queue.pop()]['dependsOn']:
            if dependency not in seen:
                seen.add(dependency)
                queue.append(dependency)
    return chosen, sorted(seen - set(chosen))


def _component_files(catalog, names):
    files = {}
    for name in sorted(names):
        row = catalog['components'][name]
        files[row['file']['target']] = row['file']
        for helper in row.get('helpers', ()):
            files[catalog['helpers'][helper]['target']] = catalog['helpers'][helper]
    return files


def _url(catalog, entry):
    return catalog['origins'][entry['origin']]['base'] + quote(entry['path'], safe='/@')


def _npm(catalog, names):
    return sorted({package for name in names for package in catalog['components'][name]['npm']})


def _describe(catalog, files):
    return {'files': [{'url': _url(catalog, entry), 'target': target, 'bytes': entry['bytes']}
                      for target, entry in sorted(files.items())],
            'totalBytes': sum(entry['bytes'] for entry in files.values())}


# Download -------------------------------------------------------------------------------------

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def _download(url, limit):
    if urlsplit(url).scheme != 'https':
        raise SystemsError('Only HTTPS addresses are allowed: ' + url)
    request = Request(url, headers={'User-Agent': 'kkdesign-kit'})
    with build_opener(_NoRedirect).open(request, timeout=_TIMEOUT) as response:
        return response.read(limit)


def _fetch_files(catalog, files, download):
    """Download every file into memory; any mismatch raises before anything is written."""
    result = {}
    for target, entry in sorted(files.items()):
        url = _url(catalog, entry)
        if entry['bytes'] > _MAX_FILE:
            raise SystemsError('Catalog file exceeds the size limit: ' + entry['path'])
        try:
            data = download(url, entry['bytes'] + 1)
        except (URLError, OSError) as exc:
            raise SystemsError('Download failed, nothing was written: ' + url + ' (' + str(exc) + ')') from exc
        if len(data) != entry['bytes'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise SystemsError('Checksum mismatch, nothing was written: ' + url)
        result[target] = data
    return result


# Conversion (shadcn/ui colors + Tailwind CSS v4 scales) ---------------------------------------

def _theme(text, name):
    """The light and dark variables of one theme in shadcn/ui's themes.ts."""
    block = re.search(r'\{\s*name: "' + re.escape(name) + r'",(.*?)\n  \}', text, re.S)
    modes = {}
    for mode in ('light', 'dark'):
        section = re.search(r'\b' + mode + r': \{(.*?)\}', block.group(1), re.S) if block else None
        rows = re.findall(r'^\s*"?([\w-]+)"?: "([^"]*)",?\s*$', section.group(1), re.M) if section else []
        modes[mode] = dict(rows)
        missing = [key for key in COLOR_NAMES if normalize_color(modes[mode].get(key)) is None]
        if missing:
            raise SystemsError('Theme ' + name + ' has no readable ' + mode + ' color: ' + ', '.join(missing))
    return modes


def _scales(text):
    """Custom properties of the first @theme block of Tailwind's theme.css."""
    text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    block = re.search(r'@theme default \{(.*?)\n\}', text, re.S)
    if not block:
        raise SystemsError('Tailwind theme.css has no default @theme block')
    return {name: ' '.join(value.split())
            for name, value in re.findall(r'--([\w-]+):\s*([^;{}]+);', block.group(1))}


def _length(text):
    match = re.fullmatch(r'(-?\d*\.?\d+)(px|rem)?', text)
    if not match or (not match.group(2) and float(match.group(1))):
        raise SystemsError('Unsupported length: ' + text)
    return {'value': _tidy(float(match.group(1))), 'unit': match.group(2) or 'px'}


def _tidy(number):
    number = round(number, 6)
    return int(number) if number == int(number) else number


def _ratio(text):
    match = re.fullmatch(r'calc\(([\d.]+) / ([\d.]+)\)', text)
    return _tidy(float(match.group(1)) / float(match.group(2)) if match else float(text))


def _color(text):
    """DTCG color; oklch() keeps its exact components with the sRGB hex beside them."""
    normalized = normalize_color(text)
    if normalized is None:
        raise SystemsError('Unsupported color: ' + text)
    match = re.fullmatch(r'oklch\(([\d.]+) ([\d.]+) ([\d.]+)(?: / ([\d.]+)%)?\)', text)
    if match:
        value = {'colorSpace': 'oklch', 'components': [_tidy(float(match.group(index))) for index in (1, 2, 3)]}
        if match.group(4):
            value['alpha'] = _tidy(float(match.group(4)) / 100)
    else:
        value = {'colorSpace': 'srgb', 'components': [round(int(normalized[index:index + 2], 16) / 255, 4)
                                                      for index in (1, 3, 5)]}
        if len(normalized) == 9:
            value['alpha'] = round(int(normalized[7:], 16) / 255, 4)
    value['hex'] = normalized[:7]
    return value


def _shadow(text):
    layers = []
    for layer in re.split(r',\s*(?![^()]*\))', text):
        match = re.fullmatch(r'([^()]*?)\s*(rgb\([^()]*\))', layer)
        lengths = match.group(1).split() if match else []
        if not 2 <= len(lengths) <= 4:
            raise SystemsError('Unsupported shadow: ' + text)
        lengths += ['0'] * (4 - len(lengths))
        alpha = re.search(r'/ ([\d.]+)\)', match.group(2))
        color = _color(match.group(2))
        if alpha:
            color['alpha'] = _tidy(float(alpha.group(1)))
        layers.append(dict(zip(('offsetX', 'offsetY', 'blur', 'spread'), map(_length, lengths)), color=color))
    return layers


def _group(kind, rows, description=None):
    group = {'$type': kind}
    if description:
        group['$description'] = description
    group.update((name, {'$value': value}) for name, value in rows)
    return group


def convert(colors_text, scales_text, theme, brand):
    """Return (tokens, dark, css, report) for the foundation, recolored when brand is given."""
    modes, scales = _theme(colors_text, theme), _scales(scales_text)
    css = {mode: {name: modes[mode][name] for name in COLOR_NAMES} for mode in modes}
    pages = {mode: normalize_color(css[mode]['background'])[:7] for mode in css}
    steps, warnings = {}, []
    if brand:
        overrides, steps, warnings = brand_colors(brand, pages['light'], pages['dark'],
                                                  normalize_color(css['light']['destructive'])[:7])
        for mode in css:
            css[mode].update(overrides[mode])

    def scale(prefix, pattern=r'[\w]+'):
        rows = [(name[len(prefix):], value) for name, value in scales.items()
                if name.startswith(prefix) and re.fullmatch(pattern, name[len(prefix):])]
        if not rows:
            raise SystemsError('Tailwind theme.css has no --' + prefix + '* values')
        return rows
    base = _length(scales.get('spacing', ''))
    radius = _length(modes['light'].get('radius', ''))
    tokens = {'color': _group('color', [(name, _color(value)) for name, value in css['light'].items()])}
    if steps:
        tokens['brand'] = _group('color', [('base', _color(brand))] + [(name, _color(steps[name])) for name in steps],
                                 'Ramp the kit generated from the brand color.')
    tokens['font'] = {
        'family': _group('fontFamily', [(name, [part.strip().strip('\'"') for part in value.split(',')])
                                        for name, value in scale('font-', r'sans|serif|mono')]),
        'size': _group('dimension', [(name, _length(value)) for name, value in scale('text-', r'\d*[a-z]+')]),
        'weight': _group('fontWeight', [(name, int(value)) for name, value in scale('font-weight-')]),
        'line-height': _group('number', [(name.split('--')[0], _ratio(value))
                                         for name, value in scale('text-', r'\w+--line-height')],
                              'Default line height of each font size.'),
        'leading': _group('number', [(name, _ratio(value)) for name, value in scale('leading-')]),
        'tracking': _group('number', [(name, _tidy(float(value[:-2]))) for name, value in scale('tracking-')],
                           'Letter spacing in em.')}
    tokens['spacing'] = _group('dimension', [
        (step.replace('.', '_'), {'value': _tidy(base['value'] * float(step)), 'unit': base['unit']})
        for step in SPACING_STEPS], 'Tailwind steps times the ' + scales['spacing'] + ' base; 0_5 is step 0.5.')
    tokens['radius'] = _group('dimension', [('xs', _length(scales['radius-xs']))] + [
        (name, {'value': _tidy(radius['value'] * factor), 'unit': radius['unit']}) for name, factor in RADIUS_FACTORS])
    tokens['shadow'] = _group('shadow', [(name, _shadow(value)) for name, value in scale('shadow-')])
    tokens['breakpoint'] = _group('dimension', [(name, _length(value)) for name, value in scale('breakpoint-')])
    dark = {'color': _group('color', [(name, _color(value)) for name, value in css['dark'].items()])}
    pairs = []
    for mode in ('light', 'dark'):
        values = {name: normalize_color(value) for name, value in css[mode].items()}
        for name in ('background', 'card', 'popover', 'primary', 'secondary', 'muted', 'accent', 'sidebar',
                     'sidebar-primary', 'sidebar-accent'):
            text = 'foreground' if name == 'background' else name + '-foreground'
            pairs.append({'mode': mode, 'background': name, 'text': text,
                          'ratio': round(contrast(values[text], values[name][:7]), 2)})
        if brand:
            pairs.append({'mode': mode, 'background': 'background', 'text': 'brand-text',
                          'ratio': round(contrast(values['brand-text'], pages[mode]), 2)})
    for pair in pairs:
        if pair['ratio'] < 4.5:
            warnings.append('%s on %s reaches %.2f:1 in %s mode.' % (pair['text'], pair['background'],
                                                                   pair['ratio'], pair['mode']))
    css_scales = {'radius': modes['light']['radius'], 'spacing': scales['spacing']}
    for prefix in ('font-', 'text-', 'leading-', 'tracking-', 'shadow-'):
        css_scales.update((name, value) for name, value in scales.items()
                          if name.startswith(prefix) and not name.startswith('text-shadow'))
    return tokens, dark, (css, css_scales), {'contrast': pairs, 'warnings': warnings}


def _theme_css(css, scales, note):
    lines = ['/* ' + note + ' */', ':root {']
    lines += ['  --%s: %s;' % row for row in list(css['light'].items()) + list(scales.items())]
    lines += ['}', '', '.dark {'] + ['  --%s: %s;' % row for row in css['dark'].items()]
    lines += ['}', '', '@theme inline {'] + ['  --color-%s: var(--%s);' % (name, name) for name in css['light']]
    lines += ['  --radius-%s: calc(var(--radius) * %g);' % row for row in RADIUS_FACTORS]
    return '\n'.join(lines + ['}', ''])


def _components_doc(catalog, names, sources):
    """ds.json: one component per chosen file, with the color tokens its classes name."""
    colors = sorted(COLOR_NAMES, key=len, reverse=True)
    pattern = re.compile(r'(?<![\w-])(?:bg|text|border|ring|fill|stroke|outline|from|to|via|divide|caret|shadow)-'
                         r'(?:[xytrblse]-)?(' + '|'.join(colors) + r')(?![\w-])')
    rows = []
    for name in sorted(names):
        row = catalog['components'][name]
        used = sorted(set(pattern.findall(sources[name].decode('utf-8'))))
        rows.append({'id': name, 'name': name.replace('-', ' ').capitalize(), 'data': {
            'kind': 'component', 'platform': 'web', 'source': row['file']['target'],
            'upstream': _url(catalog, row['file']), 'dependsOn': row['dependsOn'], 'npm': row['npm'],
            'tokens': ['color.' + color for color in used]}})
    return {'schemaVersion': '1.0.0', 'components': rows}


# Preview --------------------------------------------------------------------------------------

_PREVIEW_CSS = '''body{margin:0;font:16px/1.5 system-ui,sans-serif;color:#171717;background:#fff}
main{max-width:1120px;margin:auto;padding:32px 24px}h1{margin:0}h2{margin:40px 0 12px;font-size:20px}
.note{color:#525252}.warn{border-left:4px solid #b45309;padding:4px 12px;margin:8px 0}
.modes{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.mode{background:var(--background);color:var(--foreground);border:1px solid var(--border);border-radius:var(--radius);padding:20px}
.pairs{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:12px}
.pair{padding:10px 12px;border:1px solid var(--border);border-radius:8px;font-size:14px}.pair b{display:block;font-weight:600}
.demo{display:flex;flex-wrap:wrap;gap:12px;align-items:center}.demo span{border-radius:calc(var(--radius) * .8);padding:8px 16px;font-size:14px;font-weight:500}
.solid{background:var(--primary);color:var(--primary-foreground)}.outline{border:1px solid var(--input)}
.focus{border:1px solid var(--ring);box-shadow:0 0 0 3px color-mix(in srgb,var(--ring) 50%,transparent)}
.row{display:flex;flex-wrap:wrap;gap:12px;align-items:end}.box{font-size:12px}.box i{display:block;margin-bottom:4px}
.type{display:flex;gap:20px;align-items:baseline;overflow:hidden;white-space:nowrap}.type small{flex:0 0 120px}'''


def _preview(meta, css, tokens, report, components):
    escape = html.escape

    def variables(mode):
        rows = dict(css[mode], radius=tokens_css(tokens['radius']['lg']['$value']))
        return escape(';'.join('--%s:%s' % row for row in rows.items()), quote=True)

    def tokens_css(value):
        return '%g%s' % (value['value'], value['unit'])

    def values(group):
        return [(name, row['$value']) for name, row in group.items() if not name.startswith('$')]
    out = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
           '<!-- kkdesign-conform-ignore-file: generated token preview -->',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<title>%s foundation</title><style>%s</style></head><body><main>' % (escape(meta['name']), _PREVIEW_CSS),
           '<h1>%s %s</h1>' % (escape(meta['name']), escape(meta['version'])),
           '<p class="note">Brand: %s. A preview of the tokens, not of the real components.</p>'
           % escape(meta['brand'] or 'none (original colors)')]
    out += ['<p class="warn">%s</p>' % escape(text) for text in report['warnings']]
    out.append('<h2>Colors</h2><div class="modes">')
    for mode in ('light', 'dark'):
        link = 'brand-text' if meta['brand'] else 'primary'
        out.append('<section class="mode" style="%s"><b>%s</b><div class="demo" style="margin-top:12px">'
                   '<span class="solid">Primary</span><span class="outline">Outline</span>'
                   '<span class="focus">Focused</span><span style="padding:0;color:var(--%s)">Text link</span></div>'
                   '<div class="pairs">' % (variables(mode), mode.capitalize(), link))
        out += ['<div class="pair" style="background:var(--%s);color:var(--%s)"><b>%s</b>%s · %.2f:1</div>'
                % (pair['background'], pair['text'], pair['background'], pair['text'], pair['ratio'])
                for pair in report['contrast'] if pair['mode'] == mode]
        out.append('</div></section>')
    out.append('</div>')
    if 'brand' in tokens:
        out.append('<h2>Brand ramp</h2><div class="row">')
        out += ['<div class="box"><i style="width:72px;height:48px;border-radius:6px;background:%s"></i>%s<br>%s</div>'
                % (value['hex'], name, value['hex']) for name, value in values(tokens['brand'])]
        out.append('</div>')
    out.append('<h2>Type sizes</h2>')
    out += ['<div class="type" style="font-size:%s;line-height:%g"><small style="font-size:12px">%s · %s</small>'
            'The quick brown fox</div>' % (tokens_css(value), tokens['font']['line-height'][name]['$value'],
                                           name, tokens_css(value)) for name, value in values(tokens['font']['size'])]
    out.append('<h2>Spacing</h2><div class="row">')
    out += ['<div class="box"><i style="width:%s;height:16px;background:#737373"></i>%s</div>'
            % (tokens_css(value), name.replace('_', '.')) for name, value in values(tokens['spacing'])[:22]]
    out.append('</div><h2>Radius and shadow</h2><div class="row">')
    out += ['<div class="box"><i style="width:72px;height:56px;border:1px solid #737373;border-radius:%s"></i>%s</div>'
            % (tokens_css(value), name) for name, value in values(tokens['radius'])]
    out.append('</div><div class="row" style="margin-top:20px">')
    for name, layers in values(tokens['shadow']):
        shadow = ','.join(' '.join(tokens_css(layer[key]) for key in ('offsetX', 'offsetY', 'blur', 'spread')) +
                          ' rgb(0 0 0 / %g)' % layer['color'].get('alpha', 1) for layer in layers)
        out.append('<div class="box"><i style="width:72px;height:56px;margin-left:12px;box-shadow:%s"></i>%s</div>'
                   % (shadow, name))
    out.append('</div><h2>Components in the project</h2><p>%s</p></main></body></html>\n'
               % (escape(', '.join(components)) or 'None yet.'))
    return '\n'.join(out)


# Project files --------------------------------------------------------------------------------

def _build(catalog, brand, chosen, names, foundation, sources):
    """Every generated file of the system as bytes, plus the contrast report."""
    colors, scales = (foundation[catalog['foundation'][key]['target']].decode('utf-8') for key in ('colors', 'scales'))
    tokens, dark, css, report = convert(colors, scales, catalog['defaults']['theme'], brand)
    meta = {'name': catalog['name'], 'version': catalog['version'], 'brand': brand}
    note = '%s %s, brand %s. Generated by KKdesign-kit; change it with kkdesign_systems brand.' % (
        catalog['name'], catalog['version'], brand or 'none')
    generated = {
        'brand.json': json_bytes({'schemaVersion': SCHEMA_VERSION, 'color': brand}),
        'tokens.json': json_bytes(tokens),
        'themes/dark.json': json_bytes(dark),
        'tokens.resolver.json': json_bytes({
            'version': '2025.10', 'sets': {'base': {'sources': [{'$ref': 'tokens.json'}]}},
            'modifiers': {'theme': {'default': 'light', 'contexts': {
                'light': [], 'dark': [{'$ref': 'themes/dark.json'}]}}},
            'resolutionOrder': [{'$ref': '#/sets/base'}, {'$ref': '#/modifiers/theme'}]}),
        'theme.css': _theme_css(*css, note=note).encode('utf-8'),
        'ds.json': json_bytes(_components_doc(catalog, names, sources)),
        'preview.html': _preview(meta, css[0], tokens, report, sorted(names)).encode('utf-8')}
    generated['system.json'] = json_bytes({
        'schemaVersion': SCHEMA_VERSION, 'id': catalog['id'], 'name': catalog['name'],
        'version': catalog['version'], 'theme': catalog['defaults']['theme'],
        'origins': {key: {field: row[field] for field in ('name', 'version', 'license', 'homepage', 'base')}
                    for key, row in catalog['origins'].items()},
        'chosen': sorted(chosen), 'components': sorted(names), 'npm': _npm(catalog, names),
        'generated': {name: hashlib.sha256(data).hexdigest() for name, data in sorted(generated.items())}})
    return generated, report


def _project(value):
    project = Path(value).absolute()
    if not project.is_dir() or project.is_symlink():
        raise SystemsError('Project directory is unavailable: ' + str(value))
    return project


def _existing_sources(project):
    """Ids of the design sources the project already declares."""
    path = project / 'design/sources.json'
    _no_symlink(path, project)
    if not path.is_file():
        return []
    document = load(path)
    rows = document.get('sources', []) if isinstance(document, dict) else []
    return [str(row.get('id')) for row in rows if isinstance(row, dict)]


def _installed(project, catalog):
    root = project / SYSTEMS_DIR / catalog['directory']
    _no_symlink(root / 'system.json', project)
    if not (root / 'system.json').is_file():
        raise SystemsError(catalog['name'] + ' is not in this project yet; run `fetch` first')
    state = load(root / 'system.json')
    if state.get('id') != catalog['id'] or not isinstance(state.get('components'), list) \
            or not isinstance(state.get('generated'), dict):
        raise SystemsError('Unreadable system.json in ' + SYSTEMS_DIR + '/' + catalog['directory'])
    if state.get('version') != catalog['version']:
        raise SystemsError('The project uses %s %s but this kit pins %s. Upgrading is not supported yet; use the '
                           'kit version that fetched it.' % (catalog['name'], state.get('version'), catalog['version']))
    return root, state


def _read(root, project, target):
    path = root.joinpath(*PurePosixPath(target).parts)
    _no_symlink(path, project)
    if not path.is_file():
        raise SystemsError('File is missing from the project: ' + path.relative_to(project).as_posix())
    return path.read_bytes()


def _read_foundation(catalog, root, project):
    result = {}
    for entry in catalog['foundation'].values():
        data = _read(root, project, entry['target'])
        if hashlib.sha256(data).hexdigest() != entry['sha256']:
            raise SystemsError('The original file was changed: ' + entry['target'] + '. Restore it first.')
        result[entry['target']] = data
    return result


def _edited(state, root, project, names):
    """Generated files that no longer match what the kit wrote."""
    edited = []
    for name in names:
        path = root.joinpath(*PurePosixPath(name).parts)
        _no_symlink(path, project)
        if name in state['generated'] and (
                not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != state['generated'][name]):
            edited.append(name)
    return edited


def _replace_files(root, files):
    """Write files one by one, system.json last; put the old bytes back when one fails."""
    before = []
    try:
        for name in sorted(files, key=lambda name: (name == 'system.json', name)):
            path = root.joinpath(*PurePosixPath(name).parts)
            old = path.read_bytes() if path.is_file() else None
            if old == files[name]:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            before.append((path, old))
            atomic_write_bytes(path, files[name])
    except BaseException:
        for path, old in reversed(before):
            if old is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write_bytes(path, old)
        raise


def _locked(project, operation):
    lock = _acquire_lock(project)
    try:
        return operation()
    finally:
        _release_lock(lock)


def fetch(project, identifier, brand, components, write=False, alongside=False, download=_download):
    project, catalog = _project(project), load_catalog(identifier)
    brand = parse_brand(brand) if brand else None
    chosen, added = select_components(catalog, components)
    names = sorted(set(chosen) | set(added))
    foundation = {entry['target']: entry for entry in catalog['foundation'].values()}
    files = dict(foundation, **_component_files(catalog, names))
    target = project / SYSTEMS_DIR / catalog['directory']
    config = project / CONFIG_PATH
    for path in (target, config):
        _no_symlink(path, project)
    if target.exists():
        raise SystemsError('%s/%s already exists and is not overwritten. Use `brand` or `add` to change it.'
                           % (SYSTEMS_DIR, catalog['directory']))
    existing = _existing_sources(project)
    declaration = {'id': catalog['id'], 'provider': 'local', 'location': catalog['directory']}
    result = {'operation': 'fetch', 'written': False, 'system': catalog['name'], 'version': catalog['version'],
              'defaults': catalog['defaults'], 'brand': brand, 'components': sorted(chosen),
              'addedDependencies': added, 'npmNotInstalled': _npm(catalog, names),
              'origins': [{key: row[key] for key in ('name', 'version', 'license', 'homepage')}
                          for row in catalog['origins'].values()],
              'download': _describe(catalog, files), 'target': SYSTEMS_DIR + '/' + catalog['directory'],
              'existingSources': existing}
    if not write:
        result['next'] = 'Nothing was downloaded. Show this to the user and repeat with --write once they agree.'
        return result
    if existing and not alongside:
        raise SystemsError('The project already has design sources (' + ', '.join(existing) + '). Ask the user, '
                           'then repeat with --alongside to keep both.')
    data = _fetch_files(catalog, files, download)
    sources = {name: data[catalog['components'][name]['file']['target']] for name in names}
    generated, report = _build(catalog, brand, chosen, names, data, sources)

    def publish():
        for path in (target, config):
            _no_symlink(path, project)
        if target.exists():
            raise SystemsError(SYSTEMS_DIR + '/' + catalog['directory'] + ' appeared meanwhile; nothing was written')
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = target.with_name('.' + catalog['directory'] + '.' + uuid.uuid4().hex)
        try:
            _replace_files(staging, dict(data, **generated))
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        if config.exists():
            return False
        atomic_write_bytes(config, json_bytes({'sources': [declaration]}), overwrite=False)
        return True
    created = _locked(project, publish)
    result.update(report, written=True, preview=result['target'] + '/preview.html')
    if created and not existing:
        result.update(sourceConfig=CONFIG_PATH, next='Show the preview, then run kkdesign_project init with --sources '
                      + CONFIG_PATH + ' (refresh when the project kit exists).')
    else:
        result.update(declaration=dict(declaration, location=result['target']),
                      next='Show the preview, then add the declaration to the project\'s source config (location is '
                      'relative to that file) and run kkdesign_project refresh.')
    return result


def rebrand(project, identifier, brand, write=False, discard=False):
    project, catalog = _project(project), load_catalog(identifier)
    brand = None if brand == 'none' else parse_brand(brand)

    def run():
        root, state = _installed(project, catalog)
        names = state['components']
        sources = {name: _read(root, project, catalog['components'][name]['file']['target']) for name in names}
        generated, report = _build(catalog, brand, state['chosen'], names,
                                   _read_foundation(catalog, root, project), sources)
        edited = _edited(state, root, project, [name for name in generated if name != 'system.json'])
        result = dict(report, operation='brand', written=False, brand=brand, editedByHand=edited,
                      previousBrand=json.loads(_read(root, project, 'brand.json')).get('color'))
        if not write:
            result['next'] = 'Nothing was changed. Repeat with --write to apply.'
            return result
        if edited and not discard:
            raise SystemsError('These files were edited after the kit wrote them and would be replaced: ' +
                               ', '.join(edited) + '. Ask the user, then repeat with --discard-edits.')
        _replace_files(root, generated)
        result.update(written=True, preview=SYSTEMS_DIR + '/' + catalog['directory'] + '/preview.html',
                      next='Show the preview, then run kkdesign_project refresh so the project kit uses the new colors.')
        return result
    return _locked(project, run) if write else run()


def add(project, identifier, components, write=False, discard=False, download=_download):
    project, catalog = _project(project), load_catalog(identifier)
    chosen, added = select_components(catalog, components)
    root, state = _installed(project, catalog)
    present = set(state['components'])
    new = sorted((set(chosen) | set(added)) - present)
    files = {target: entry for target, entry in _component_files(catalog, new).items()
             if not root.joinpath(*PurePosixPath(target).parts).exists()}
    result = {'operation': 'add', 'written': False, 'components': sorted(set(chosen) - present),
              'alreadyPresent': sorted(set(chosen) & present), 'addedDependencies': sorted(set(added) - present),
              'npmNotInstalled': _npm(catalog, new), 'download': _describe(catalog, files)}
    if not new:
        result['next'] = 'Every component is already in the project.'
        return result
    if not write:
        result['next'] = 'Nothing was downloaded. Show this to the user and repeat with --write once they agree.'
        return result
    data = _fetch_files(catalog, files, download)

    def run():
        root, state = _installed(project, catalog)
        if set(state['components']) != present:
            raise SystemsError('The design system changed meanwhile; nothing was written. Run `add` again.')
        names = sorted(present | set(new))
        sources = {}
        for name in names:
            target = catalog['components'][name]['file']['target']
            sources[name] = data[target] if target in data else _read(root, project, target)
        brand = json.loads(_read(root, project, 'brand.json')).get('color')
        generated, _ = _build(catalog, parse_brand(brand) if brand else None, set(state['chosen']) | set(chosen),
                              names, _read_foundation(catalog, root, project), sources)
        # Colors do not depend on components, so foundation files, edited or not, stay as they are.
        written = ('ds.json', 'preview.html', 'system.json')
        edited = _edited(state, root, project, ('ds.json', 'preview.html'))
        if edited and not discard:
            raise SystemsError('These files were edited after the kit wrote them and would be replaced: ' +
                               ', '.join(edited) + '. Ask the user, then repeat with --discard-edits.')
        fresh = json.loads(generated['system.json'])
        fresh['generated'] = dict(state['generated'], **{name: fresh['generated'][name] for name in written[:2]})
        generated['system.json'] = json_bytes(fresh)
        _replace_files(root, dict(data, **{name: generated[name] for name in written}))
    _locked(project, run)
    result.update(written=True, next='Run kkdesign_project refresh so the project kit lists the new components.')
    return result


def listing():
    rows = []
    for identifier in catalogs():
        catalog = load_catalog(identifier)
        rows.append({'id': catalog['id'], 'name': catalog['name'], 'version': catalog['version'],
                     'platforms': catalog['platforms'], 'defaults': catalog['defaults'],
                     'licenses': sorted({row['license'] for row in catalog['origins'].values()}),
                     'suggested': catalog['suggested'], 'components': sorted(catalog['components'])})
    return {'systems': rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('list', help='design systems and components the kit can fetch (offline)')
    for name, text in (('fetch', 'plan the download; with --write, fetch the system into design/system/'),
                       ('brand', 'recompute the colors for another brand color (offline)'),
                       ('add', 'plan more components; with --write, fetch them')):
        command = commands.add_parser(name, help=text)
        command.add_argument('--project', required=True)
        command.add_argument('--system', default='shadcn-ui')
        command.add_argument('--write', action='store_true', help='apply; without it nothing is downloaded or written')
        if name == 'fetch':
            command.add_argument('--brand', help='six-digit hex; omit to keep the original colors')
            command.add_argument('--components', default='suggested', help='comma list, suggested, all or none')
            command.add_argument('--alongside', action='store_true', help='keep the project\'s current sources too')
        else:
            command.add_argument('--discard-edits', action='store_true', help='replace generated files edited by hand')
            if name == 'brand':
                command.add_argument('--color', required=True, help='six-digit hex, or none for the original colors')
            else:
                command.add_argument('--components', required=True, help='comma list, suggested or all')
    args = parser.parse_args(argv)
    try:
        if args.command == 'list':
            result = listing()
        elif args.command == 'fetch':
            result = fetch(args.project, args.system, args.brand, args.components, args.write, args.alongside)
        elif args.command == 'brand':
            result = rebrand(args.project, args.system, args.color, args.write, args.discard_edits)
        else:
            result = add(args.project, args.system, args.components, args.write, args.discard_edits)
    except (ValueError, OSError, KeyError) as exc:
        sys.stderr.write('Design system error: ' + str(exc) + '\n')
        return 2
    sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
