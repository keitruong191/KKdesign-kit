#!/usr/bin/env python3
"""Rule-based design-system conformance check for UI source files.

Reads the project's source registry (`design/sources.json`) and an optional
`design/conformance.json`, then scans CSS, HTML, JS/TS(X), Vue and Svelte files
for raw colors that duplicate a token, spacing off the token scale and
components imported from outside the declared DS modules. Swift (SwiftUI/UIKit)
and Kotlin (Compose) files get the color and spacing rules: color calls such as
`Color(red:green:blue:)` or `Color(0xFF2457A6)` and literal `.padding(...)`,
stack `spacing:` and `Arrangement.spacedBy(...)` values; type- and file-level
constants are token definitions and are not reported. Native files are read
with patterns, not compiled. No AI, network,
browser or third-party package is used, and no file is written unless
`--output` is given. Output is JSON (default), SARIF 2.1.0 or text.

Exit codes: 0 no finding at or above `--fail-on`; 1 such findings exist;
2 invalid arguments, registry or config.
"""
import argparse
import colorsys
import fnmatch
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from kkdesign_core import atomic_write_bytes, json_bytes, package_version  # noqa: E402
from kkdesign_sources import validate_registry  # noqa: E402
import kkdesign_native as native  # noqa: E402

SCHEMA_VERSION = '1.0.0'
EXIT_OK, EXIT_FINDINGS, EXIT_ERROR = 0, 1, 2
LEVELS = ('note', 'warning', 'error')
CONFIG_PATH = 'design/conformance.json'
REGISTRY_PATH = 'design/sources.json'
INFORMATION_URI = 'https://github.com/keitruong191/kkdesign-kit'
FINGERPRINT_KEY = 'kkdesignConform/v1'

RULES = {
    'raw-color-has-token': {
        'level': 'warning',
        'short': 'Raw color literal duplicates a design token',
        'help': 'This color equals a registry token value. Reference the token (CSS variable, theme key or '
                'class) so the value follows DS changes and theme modes.',
    },
    'color-off-palette': {
        'level': 'note',
        'short': 'Raw color literal is not in the DS palette',
        'help': 'No registry color token has this value. Use the closest approved token, or record the '
                'exception in the conformance ignore list with a reason.',
    },
    'spacing-off-scale': {
        'level': 'warning',
        'short': 'Spacing value is off the DS spacing scale',
        'help': 'Margin, padding and gap values should come from the spacing tokens. Use a scale step, '
                'or record the exception in the conformance ignore list with a reason.',
    },
    'component-outside-ds': {
        'level': 'warning',
        'short': 'Component imported from a package outside the DS',
        'help': 'This JSX/template component comes from a package that is not a declared DS module. Use the '
                'DS component, or add the package to components.allowModules if it is not a UI library.',
    },
}

EXTENSIONS = {
    '.css': 'css', '.scss': 'css', '.less': 'css', '.pcss': 'css',
    '.html': 'html', '.htm': 'html',
    '.js': 'script', '.jsx': 'script', '.ts': 'script', '.tsx': 'script', '.mjs': 'script', '.cjs': 'script',
    '.vue': 'sfc', '.svelte': 'sfc',
    '.swift': 'swift', '.kt': 'kotlin',
}
DEFAULT_EXCLUDE = tuple('**/' + name + '/**' for name in (
    'node_modules', '.git', 'dist', 'build', '.next', 'out', 'coverage', 'vendor', '.kkdesign-kit', 'Pods',
    'Carthage', 'DerivedData', '.build', '.swiftpm', '.gradle')) + (
    '**/*.min.js', '**/*.min.css')
DEFAULT_ALLOW_MODULES = ('react', 'react-dom', 'react-dom/*', 'react-native', 'next', 'next/*', 'vue',
                         'vue-router', 'svelte', 'svelte/*', '@sveltejs/kit', '$app/*', 'react-router',
                         'react-router-dom', '@remix-run/*', '@react-navigation/*')
SPACING_PROPERTIES = frozenset(
    [side for base in ('margin', 'padding') for side in
     (base, base + '-top', base + '-right', base + '-bottom', base + '-left', base + '-block',
      base + '-block-start', base + '-block-end', base + '-inline', base + '-inline-start',
      base + '-inline-end')]
    + ['gap', 'row-gap', 'column-gap', 'grid-gap', 'grid-row-gap', 'grid-column-gap'])
SPACING_WORDS = frozenset(('space', 'spaces', 'spacing', 'spacer', 'spacers', 'gap', 'gutter'))
MAX_FILE_BYTES = 2 * 1024 * 1024

_HEX = r'#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![0-9a-zA-Z_-])'
_FUNC = r'(?:rgba?|hsla?|oklch|oklab)\(\s*[^()]*\)'
COLOR_LITERAL = re.compile(r'(?<![&\w$-])(?:' + _HEX + '|' + _FUNC + ')', re.I)
NOT_COLOR_CONTEXT = re.compile(r'(?:\b(?:href|to|id|for|name|xlink:href|url|path|hash|anchor)\s*[=:]\s*'
                               r'[{(]?\s*[\'"`]?|url\(\s*[\'"]?)$', re.I)
DECLARATION = re.compile(r'(?<![\w$-])(-{0,2}[A-Za-z][\w-]*)\s*:\s*([^;{}]*?)\s*(?=;|}|$)', re.M)
JS_SPACING = re.compile(r'(?<![\w$])[\'"]?(margin|padding|gap|rowGap|columnGap|gridGap|gridRowGap|gridColumnGap|'
                        r'(?:margin|padding)(?:Top|Right|Bottom|Left|Block|BlockStart|BlockEnd|Inline|'
                        r'InlineStart|InlineEnd|Horizontal|Vertical))[\'"]?\s*:\s*'
                        r'(-?\d*\.?\d+(?![\w.%])|([\'"`])((?:(?!\3).)*)\3)')
STYLE_BLOCK = re.compile(r'(<style\b[^>]*>)(.*?)</style\s*>', re.S | re.I)
STYLE_ATTRIBUTE = re.compile(r'(?<![\w-])style\s*=\s*(["\'])(.*?)\1', re.S | re.I)
COLOR_ATTRIBUTE = re.compile(r'(?<![\w:-])(fill|stroke|color|bgcolor|stop-color|flood-color|lighting-color)'
                             r'\s*=\s*(["\'])(.*?)\2', re.S | re.I)
SCRIPT_BLOCK = re.compile(r'(<script\b[^>]*>)(.*?)</script\s*>', re.S | re.I)
IMPORT = re.compile(r'(?<![\w$.])import\s+(?:type\s+)?([\w$\s{},*]+?)\s+from\s+([\'"])([^\'"]+)\2', re.S)
JSX_ELEMENT = re.compile(r'(?<![\w$.)\]])<([A-Z][\w$]*)(?:\.[\w$.]+)?(?=[\s/>])')
CSS_COMMENT = re.compile(r'/\*.*?\*/', re.S)
LENGTH = re.compile(r'^(-?)(\d*\.?\d+)(px|rem)?$', re.I)
SUPPRESS = re.compile(r'kkdesign-conform-(ignore-line|ignore-next-line|ignore-file)\b[ \t]*([\w, -]*)')
IDENTIFIER = re.compile(r'^[A-Z][A-Za-z0-9_$]*$')


class ConformError(ValueError):
    """Invalid input: exit code 2."""


# ---------------------------------------------------------------- values

def _hex_color(red, green, blue, alpha=1.0):
    def channel(value):
        return '%02x' % max(0, min(255, int(round(value))))
    text = '#' + channel(red) + channel(green) + channel(blue)
    if alpha < 0.999:
        text += channel(alpha * 255)
    return text


def _channel(part, scale=255.0):
    part = part.strip()
    if part.endswith('%'):
        return float(part[:-1]) / 100 * scale
    return float(part)


_OK_NUMBER = re.compile(r'([+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?)(%|deg|grad|rad|turn)?')
_HUE_UNITS = {None: 1.0, 'deg': 1.0, 'grad': 0.9, 'rad': 180 / math.pi, 'turn': 360.0}


def _ok_number(part, percent, hue=False):
    """One oklch()/oklab() component; percent is the value of 100%."""
    if part == 'none':
        return 0.0
    match = _OK_NUMBER.fullmatch(part)
    unit = match.group(2) if match else None
    if not match or (unit not in _HUE_UNITS if hue else unit not in (None, '%')):
        raise ValueError('unsupported color component: ' + part)
    number = float(match.group(1))
    if hue:
        return number * _HUE_UNITS[unit]
    return number / 100 * percent if unit == '%' else number


def _ok_color(space, first, second, third, alpha=1.0):
    """sRGB hex of an OKLCH (hue in degrees) or OKLab color; out-of-gamut channels are clipped, as browsers do."""
    lightness = max(0.0, min(1.0, first))
    if space == 'oklch':
        chroma, angle = max(0.0, second), math.radians(third % 360)
        second, third = chroma * math.cos(angle), chroma * math.sin(angle)
    long = (lightness + 0.3963377774 * second + 0.2158037573 * third) ** 3
    medium = (lightness - 0.1055613458 * second - 0.0638541728 * third) ** 3
    short = (lightness - 0.0894841775 * second - 1.2914855480 * third) ** 3

    def encode(channel):
        channel = max(0.0, min(1.0, channel))
        return 255 * (12.92 * channel if channel <= 0.0031308 else 1.055 * channel ** (1 / 2.4) - 0.055)
    return _hex_color(encode(4.0767416621 * long - 3.3077115913 * medium + 0.2309699292 * short),
                      encode(-1.2684380046 * long + 2.6097574011 * medium - 0.3413193965 * short),
                      encode(-0.0041960863 * long - 0.7034186147 * medium + 1.7076147010 * short),
                      max(0.0, min(1.0, alpha)))


def normalize_color(text):
    """Lowercase #rrggbb or #rrggbbaa of a hex, rgb(), hsl(), oklch() or oklab() color, else None."""
    if not isinstance(text, str):
        return None
    text = text.strip().lower()
    match = re.fullmatch(r'#([0-9a-f]{3,8})', text)
    if match:
        digits = match.group(1)
        if len(digits) in (3, 4):
            digits = ''.join(char * 2 for char in digits)
        if len(digits) not in (6, 8):
            return None
        if len(digits) == 8 and digits.endswith('ff'):
            digits = digits[:6]
        return '#' + digits
    match = re.fullmatch(r'(rgba?|hsla?|oklch|oklab)\(\s*([^()]*)\)', text)
    if not match:
        return None
    # Tailwind arbitrary values write spaces as underscores: bg-[oklch(0.6_0.2_20)]
    parts = [part for part in re.split(r'[\s,/_]+', match.group(2).strip()) if part]
    if len(parts) not in (3, 4):
        return None
    try:
        space = match.group(1)
        if space in ('oklch', 'oklab'):
            return _ok_color(space, _ok_number(parts[0], 1.0), _ok_number(parts[1], 0.4),
                             _ok_number(parts[2], 0.4, hue=space == 'oklch'),
                             _ok_number(parts[3], 1.0) if len(parts) == 4 else 1.0)
        alpha = _channel(parts[3], 1.0) if len(parts) == 4 else 1.0
        if match.group(1).startswith('rgb'):
            return _hex_color(_channel(parts[0]), _channel(parts[1]), _channel(parts[2]), alpha)
        hue = float(re.sub(r'deg$', '', parts[0])) % 360 / 360
        saturation, lightness = _channel(parts[1], 1.0), _channel(parts[2], 1.0)
    except ValueError:
        return None
    red, green, blue = colorsys.hls_to_rgb(hue, lightness, saturation)
    return _hex_color(red * 255, green * 255, blue * 255, alpha)


def _token_color(value):
    """Color of a registry token value in any supported shape (DTCG, Figma RGBA, MCP string)."""
    if isinstance(value, str):
        return normalize_color(value)
    if not isinstance(value, dict):
        return None
    if isinstance(value.get('hex'), str):
        color = normalize_color(value['hex'])
        alpha = value.get('alpha', 1)
        if color and isinstance(alpha, (int, float)) and alpha < 0.999 and len(color) == 7:
            color += '%02x' % int(round(alpha * 255))
        return color
    components = value.get('components')
    if value.get('colorSpace') == 'srgb' and isinstance(components, list) and len(components) == 3 \
            and all(isinstance(part, (int, float)) for part in components):
        alpha = value.get('alpha', 1)
        return _hex_color(*(part * 255 for part in components), alpha if isinstance(alpha, (int, float)) else 1)
    if value.get('colorSpace') in ('oklch', 'oklab') and isinstance(components, list) and len(components) == 3 \
            and all(part == 'none' or isinstance(part, (int, float)) for part in components):
        alpha = value.get('alpha', 1)
        return _ok_color(value['colorSpace'], *(0.0 if part == 'none' else part for part in components),
                         alpha if isinstance(alpha, (int, float)) else 1)
    if all(isinstance(value.get(key), (int, float)) for key in 'rgb'):
        alpha = value.get('a', 1)
        return _hex_color(value['r'] * 255, value['g'] * 255, value['b'] * 255,
                          alpha if isinstance(alpha, (int, float)) else 1)
    return None


def _length_px(value, rem_base, unitless_px=True):
    """Pixels of a px/rem length (or a bare number when unitless_px), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if unitless_px else None
    if isinstance(value, dict) and isinstance(value.get('value'), (int, float)) \
            and value.get('unit') in ('px', 'rem'):
        return float(value['value']) * (rem_base if value['unit'] == 'rem' else 1)
    if not isinstance(value, str):
        return None
    match = LENGTH.match(value.strip())
    if not match or (match.group(3) is None and not unitless_px):
        return None
    number = float(match.group(2)) * (-1 if match.group(1) else 1)
    return number * rem_base if (match.group(3) or '').lower() == 'rem' else number


def _format_px(number):
    return ('%g' % round(number, 4)) + 'px'


# ---------------------------------------------------------------- registry and config

def _token_values(token, by_id, seen=()):
    """Concrete values of a token across modes, following `{alias}` and Figma VARIABLE_ALIAS."""
    data = token.get('data') if isinstance(token.get('data'), dict) else {}
    raw = []
    if '$value' in data:
        raw.append(data['$value'])
    if 'resolvedValue' in data:
        raw.append(data['resolvedValue'])
    if isinstance(data.get('valuesByMode'), dict):
        raw.extend(data['valuesByMode'].values())
    values = []
    for value in raw:
        target = None
        if isinstance(value, str):
            match = re.fullmatch(r'\{([^{}]+)\}', value.strip())
            target = match.group(1) if match else None
        elif isinstance(value, dict) and value.get('type') == 'VARIABLE_ALIAS':
            target = value.get('id')
        if target is None:
            values.append(value)
        elif target in by_id and target not in seen:
            values.extend(_token_values(by_id[target], by_id, seen + (target,)))
    return values


def _is_color_token(token):
    data = token.get('data') if isinstance(token.get('data'), dict) else {}
    return data.get('$type') == 'color' or data.get('resolvedType') == 'COLOR' or 'color' in _words(token)


def _words(token):
    text = ' '.join(str(token.get(key, '')) for key in ('id', 'name')).lower()
    return set(word for word in re.split(r'[^a-z0-9]+', text) if word)


def _is_spacing_token(token):
    data = token.get('data') if isinstance(token.get('data'), dict) else {}
    if data.get('$type') not in (None, 'dimension', 'number') or data.get('resolvedType') not in (None, 'FLOAT'):
        return False
    scopes = data.get('scopes')
    if isinstance(scopes, list) and 'GAP' in scopes:
        return True
    return bool(_words(token) & SPACING_WORDS)


def load_registry(path):
    try:
        registry = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ConformError('Cannot read source registry ' + str(path) + ': ' + str(error)) from error
    errors = validate_registry(registry)
    if errors:
        raise ConformError('Invalid source registry ' + str(path) + ': ' + '; '.join(errors[:5]))
    return registry


def _string_list(value, label):
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise ConformError(label + ' must be an array of non-empty strings')
    return list(value)


def load_config(path):
    """Read and check design/conformance.json; returns a normalized dict."""
    if path is None:
        document = {}
    else:
        try:
            document = json.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, ValueError) as error:
            raise ConformError('Cannot read conformance config ' + str(path) + ': ' + str(error)) from error
    if not isinstance(document, dict):
        raise ConformError('Conformance config must be a JSON object')
    if document and (document.get('schemaVersion') != SCHEMA_VERSION or document.get('kind') != 'conformance-config'):
        raise ConformError('Conformance config needs schemaVersion "1.0.0" and kind "conformance-config"')
    unknown = set(document) - {'$schema', 'schemaVersion', 'kind', 'rules', 'include', 'exclude', 'spacing',
                               'colors', 'components', 'ignore', 'hook', 'drift'}
    if unknown:
        raise ConformError('Unknown conformance config keys: ' + ', '.join(sorted(unknown)))
    rules = document.get('rules', {})
    if not isinstance(rules, dict) or any(rule not in RULES or level not in LEVELS + ('off',)
                                          for rule, level in rules.items()):
        raise ConformError('config rules maps a known rule id to "off", "note", "warning" or "error"; known: '
                           + ', '.join(sorted(RULES)))
    spacing = document.get('spacing', {})
    colors = document.get('colors', {})
    components = document.get('components', {})
    for label, section, keys in (('spacing', spacing, {'scale', 'allow', 'remBase', 'properties'}),
                                 ('colors', colors, {'allow'}),
                                 ('components', components, {'modules', 'allow', 'allowModules'})):
        if not isinstance(section, dict) or set(section) - keys:
            raise ConformError('config ' + label + ' must be an object with keys ' + ', '.join(sorted(keys)))
    rem_base = spacing.get('remBase', 16)
    if isinstance(rem_base, bool) or not isinstance(rem_base, (int, float)) or rem_base <= 0:
        raise ConformError('config spacing.remBase must be a positive number')
    scale = []
    for item in spacing.get('scale', []) if isinstance(spacing.get('scale', []), list) else [None]:
        px = _length_px(item, rem_base)
        if px is None:
            raise ConformError('config spacing.scale entries must be px/rem lengths or numbers')
        scale.append(px)
    allow_px = []
    for item in spacing.get('allow', []) if isinstance(spacing.get('allow', []), list) else [None]:
        px = _length_px(item, rem_base)
        if px is None:
            raise ConformError('config spacing.allow entries must be px/rem lengths or numbers')
        allow_px.append(px)
    properties = _string_list(spacing.get('properties'), 'config spacing.properties')
    allowed_colors = []
    for item in _string_list(colors.get('allow'), 'config colors.allow'):
        color = normalize_color(item)
        if color is None:
            raise ConformError('config colors.allow entries must be hex, rgb(), hsl(), oklch() or oklab() colors: ' + item)
        allowed_colors.append(color)
    hook = document.get('hook', {})
    if not isinstance(hook, dict) or set(hook) - {'enabled', 'level'} or \
            not isinstance(hook.get('enabled', True), bool) or hook.get('level', 'warning') not in LEVELS:
        raise ConformError('config hook takes enabled (true/false) and level ("note", "warning" or "error")')
    drift = document.get('drift', {})
    if not isinstance(drift, dict) or set(drift) - {'exclude', 'componentPrefixes'}:
        raise ConformError('config drift must be an object with keys componentPrefixes, exclude')
    prefixes = _string_list(drift.get('componentPrefixes'), 'config drift.componentPrefixes')
    if any(not prefix.strip() or not prefix.strip().isidentifier() for prefix in prefixes):
        raise ConformError('config drift.componentPrefixes entries must be name prefixes such as "XX"')
    ignore = document.get('ignore', [])
    if not isinstance(ignore, list):
        raise ConformError('config ignore must be an array')
    entries = []
    for entry in ignore:
        if not isinstance(entry, dict) or set(entry) - {'path', 'rules', 'values', 'reason'}:
            raise ConformError('config ignore entries take path, rules, values and reason')
        if not isinstance(entry.get('reason'), str) or not entry['reason'].strip():
            raise ConformError('every config ignore entry needs a non-empty reason')
        if 'path' in entry and (not isinstance(entry['path'], str) or not entry['path']):
            raise ConformError('config ignore path must be a non-empty glob')
        rules_list = _string_list(entry.get('rules'), 'config ignore rules')
        if any(rule not in RULES for rule in rules_list):
            raise ConformError('config ignore rules must be known rule ids')
        values = _string_list(entry.get('values'), 'config ignore values')
        if not ('path' in entry or rules_list or values):
            raise ConformError('a config ignore entry needs at least path, rules or values')
        entries.append({'path': entry.get('path'), 'rules': rules_list,
                        'values': [normalize_color(value) or value.strip().lower() for value in values],
                        'reason': entry['reason'].strip()})
    return {
        'rules': dict(rules),
        'include': _string_list(document.get('include'), 'config include'),
        'exclude': _string_list(document.get('exclude'), 'config exclude'),
        'remBase': float(rem_base), 'scale': scale, 'spacingAllow': allow_px,
        'spacingProperties': properties, 'colorAllow': allowed_colors,
        'modules': _string_list(components.get('modules'), 'config components.modules'),
        'componentAllow': _string_list(components.get('allow'), 'config components.allow'),
        'allowModules': _string_list(components.get('allowModules'), 'config components.allowModules'),
        'ignore': entries,
        'hookEnabled': hook.get('enabled', True), 'hookLevel': hook.get('level', 'warning'),
        'driftExclude': _string_list(drift.get('exclude'), 'config drift.exclude'),
        'componentPrefixes': [prefix.strip() for prefix in prefixes],
    }


def build_context(registry, config):
    """Precompute rule inputs and the rules that cannot run (with reasons)."""
    tokens = [token for token in registry['assets']['tokens'] if isinstance(token, dict)]
    by_id = {token.get('id'): token for token in tokens}
    colors, spacing = {}, {}
    for token in tokens:
        reference = {'id': token.get('id'), 'name': token.get('name'), 'sourceId': token.get('sourceId')}
        if _is_color_token(token):
            for value in _token_values(token, by_id):
                color = _token_color(value)
                if color and reference not in colors.setdefault(color, []):
                    colors[color].append(reference)
        if _is_spacing_token(token):
            for value in _token_values(token, by_id):
                px = _length_px(value, config['remBase'])
                if px is not None and reference not in spacing.setdefault(round(px, 4), []):
                    spacing[round(px, 4)].append(reference)
    scale = {round(px, 4): spacing.get(round(px, 4), []) for px in config['scale']} or spacing
    names = set(config['componentAllow'])
    for category in ('components', 'variants'):
        for asset in registry['assets'].get(category, []):
            for text in (asset.get('name'), (asset.get('data') or {}).get('componentSetName')):
                if isinstance(text, str) and IDENTIFIER.match(text):
                    names.add(text)
    levels, disabled = {}, {}
    for rule, meta in RULES.items():
        level = config['rules'].get(rule, meta['level'])
        if level == 'off':
            disabled[rule] = 'turned off in the conformance config'
        levels[rule] = level
    for rule in ('raw-color-has-token', 'color-off-palette'):
        if not colors and rule not in disabled:
            disabled[rule] = 'the registry has no color token with a readable value'
    if not scale and 'spacing-off-scale' not in disabled:
        disabled['spacing-off-scale'] = ('the registry has no spacing token (id or name with space/spacing/gap) '
                                         'and the config sets no spacing.scale')
    if not config['modules'] and 'component-outside-ds' not in disabled:
        disabled['component-outside-ds'] = 'the config declares no DS code modules (components.modules)'
    properties = SPACING_PROPERTIES | set(config['spacingProperties'])
    return {'colors': colors, 'scale': scale, 'allowPx': set(round(px, 4) for px in config['spacingAllow']),
            'colorAllow': set(config['colorAllow']), 'componentNames': names, 'levels': levels,
            'disabled': disabled, 'properties': properties, 'config': config,
            'allowModules': list(DEFAULT_ALLOW_MODULES) + config['allowModules'],
            'counts': {'tokens': len(tokens), 'colorValues': len(colors), 'spacingSteps': len(scale),
                       'componentNames': len(names)}}


# ---------------------------------------------------------------- scanning

class _Scan:
    def __init__(self, text, path, context):
        self.text, self.path, self.context = text, path, context
        self.findings = []
        self.line_starts = [0] + [match.end() for match in re.finditer('\n', text)]

    def position(self, offset):
        low, high = 0, len(self.line_starts) - 1
        while low < high:
            middle = (low + high + 1) // 2
            if self.line_starts[middle] <= offset:
                low = middle
            else:
                high = middle - 1
        return low + 1, offset - self.line_starts[low] + 1

    def add(self, rule, offset, length, value, message, suggestion=None):
        if rule in self.context['disabled']:
            return
        line, column = self.position(offset)
        finding = {'ruleId': rule, 'level': self.context['levels'][rule], 'path': self.path, 'line': line,
                   'column': column, 'endColumn': column + length, 'value': value, 'message': message}
        if suggestion is not None:
            finding['suggestion'] = suggestion
        self.findings.append(finding)

    # colors
    def color(self, offset, literal, color=None):
        color = color or normalize_color(literal)
        if color is None or color in self.context['colorAllow']:
            return
        shown = literal if color == normalize_color(literal) else literal + ' (' + color + ')'
        tokens = self.context['colors'].get(color) or self._rounded_match(literal, color)
        if tokens:
            names = ', '.join(token['id'] for token in tokens[:3])
            self.add('raw-color-has-token', offset, len(literal), literal,
                     'Raw color ' + shown + ' equals token ' + names + '; reference the token instead.',
                     {'tokens': tokens})
        else:
            self.add('color-off-palette', offset, len(literal), literal,
                     'Raw color ' + shown + ' is not a value of any registry color token.')

    def _rounded_match(self, literal, color):
        """Tokens one step per channel away: an oklch()/oklab() literal is a rounded form of the same color."""
        if not literal.lower().startswith(('oklch', 'oklab')):
            return None
        parts = [int(color[i:i + 2], 16) for i in range(1, len(color), 2)]
        for known, tokens in self.context['colors'].items():
            if len(known) == len(color) and all(
                    abs(int(known[i:i + 2], 16) - part) <= 1 for i, part in zip(range(1, len(known), 2), parts)):
                return tokens
        return None

    def native(self, lang):
        """Swift or Kotlin: color calls and literal spacing in views, not token definitions."""
        clean = native.blank_comments(self.text)
        spans = native.definition_spans(clean, lang)

        def defined(offset):
            return any(low <= offset < high for low, high in spans)

        for start, end, kind, value in native.color_calls(clean, lang):
            if kind != 'color' or defined(start):
                continue
            literal = ' '.join(clean[start:end].split())
            self.color(start, literal, value)
        for offset, number, prop in native.spacing_values(clean, lang):
            if not defined(offset):
                self.spacing(offset, number, prop, unitless_px=True)

    def colors_in(self, start, text, guard_context=False):
        for match in COLOR_LITERAL.finditer(text):
            if guard_context and NOT_COLOR_CONTEXT.search(self.text[max(0, start + match.start() - 40):
                                                                    start + match.start()]):
                continue
            self.color(start + match.start(), match.group(0))

    # spacing
    def spacing(self, offset, value_text, prop, unitless_px=False):
        stripped = value_text
        while True:
            reduced = re.sub(r'[\w-]*\([^()]*\)', lambda match: ' ' * len(match.group(0)), stripped)
            if reduced == stripped:
                break
            stripped = reduced
        stripped = re.sub(r'!important', lambda match: ' ' * len(match.group(0)), stripped, flags=re.I)
        for part in re.finditer(r'\S+', stripped):
            px = _length_px(part.group(0), self.context['config']['remBase'], unitless_px)
            if px is None:
                continue
            magnitude = round(abs(px), 4)
            if magnitude == 0 or magnitude in self.context['scale'] or magnitude in self.context['allowPx']:
                continue
            steps = sorted(self.context['scale'])
            nearest = sorted(steps, key=lambda step: (abs(step - magnitude), step))[:2]
            self.add('spacing-off-scale', offset + part.start(), len(part.group(0)), part.group(0),
                     prop + ' ' + part.group(0) + ' is not on the spacing scale (' +
                     ', '.join(_format_px(step) for step in steps) + ').',
                     {'nearest': [{'value': _format_px(step), 'tokens': self.context['scale'][step]}
                                  for step in sorted(nearest)]})

    def css(self, start, text):
        clean = CSS_COMMENT.sub(lambda match: re.sub(r'[^\n]', ' ', match.group(0)), text)
        clean = re.sub(r'(?m)(?<![:\w"\'(])//[^\n]*', lambda match: ' ' * len(match.group(0)), clean)
        for match in DECLARATION.finditer(clean):
            prop, value = match.group(1), match.group(2)
            if prop.startswith('--') or prop.startswith('$') or not value:
                continue  # custom property / preprocessor variable: a token definition
            value_start = start + match.start(2)
            self.colors_in(value_start, value)
            if prop.lower() in self.context['properties']:
                self.spacing(value_start, value, prop.lower())

    def html(self, start, text):
        covered = []
        for match in STYLE_BLOCK.finditer(text):
            self.css(start + match.start(2), match.group(2))
            covered.append((match.start(), match.end()))
        for match in SCRIPT_BLOCK.finditer(text):
            covered.append((match.start(), match.end()))
        for match in STYLE_ATTRIBUTE.finditer(text):
            if not any(low <= match.start() < high for low, high in covered):
                self.css(start + match.start(2), match.group(2))
        for match in COLOR_ATTRIBUTE.finditer(text):
            if not any(low <= match.start() < high for low, high in covered):
                self.colors_in(start + match.start(3), match.group(3))

    def script(self, start, text, components=True):
        clean, strings = _js_scan(text)
        for quote, body_start, body in strings:
            if quote == '`' and ':' in body:
                self.css(start + body_start, body)  # CSS-in-JS template
            else:
                self.colors_in(start + body_start, body, guard_context=True)
        for match in JS_SPACING.finditer(clean):
            prop = re.sub(r'([A-Z])', lambda upper: '-' + upper.group(1).lower(), match.group(1))
            prop = {'padding-horizontal': 'padding-inline', 'padding-vertical': 'padding-block',
                    'margin-horizontal': 'margin-inline', 'margin-vertical': 'margin-block'}.get(prop, prop)
            if match.group(4) is not None:
                if match.group(3) == '`' and ':' in match.group(4):
                    continue
                self.spacing(start + match.start(4), match.group(4), prop)
            else:
                self.spacing(start + match.start(2), match.group(2), prop, unitless_px=True)
        if components:
            self.components(start, clean)

    def components(self, start, text):
        if 'component-outside-ds' in self.context['disabled']:
            return
        imported = {}
        for match in IMPORT.finditer(text):
            clause, module = match.group(1), match.group(3)
            names = []
            default, _, rest = clause.partition('{')
            for part in default.split(','):
                part = part.strip()
                if part.startswith('* as '):
                    part = part[5:].strip()
                if part:
                    names.append(part)
            for part in rest.rstrip('} \n\t').split(','):
                part = re.sub(r'^type\s+', '', part.strip())
                if part:
                    names.append(re.split(r'\s+as\s+', part)[-1].strip())
            for name in names:
                imported[name] = module
        for match in JSX_ELEMENT.finditer(text):
            name = match.group(1)
            module = imported.get(name)
            if module is None or name in self.context['componentNames']:
                continue
            if module.startswith(('.', '/', '~/', '@/')) and not any(
                    _glob(module, pattern) for pattern in self.context['config']['modules']):
                continue  # the project's own component; it composes the DS
            if any(_glob(module, pattern) for pattern in self.context['config']['modules']):
                continue
            if any(_glob(module, pattern) for pattern in self.context['allowModules']):
                continue
            self.add('component-outside-ds', start + match.start(1), len(name), name,
                     '<' + name + '> comes from "' + module + '", which is not a declared DS module.',
                     {'modules': list(self.context['config']['modules'])})


def _js_scan(text):
    """Blank JS comments (same length) and list string literals as (quote, body offset, body).

    Quoted strings must close on their line, so apostrophes in JSX text do not
    swallow code; template literals may span lines and nest `${...}`.
    """
    chars, strings, index, size = list(text), [], 0, len(text)

    def blank(low, high):
        for position in range(low, high):
            if chars[position] != '\n':
                chars[position] = ' '

    while index < size:
        char = text[index]
        if text.startswith('//', index) and (index == 0 or text[index - 1] not in ':\\'):
            end = text.find('\n', index)
            end = size if end < 0 else end
            blank(index, end)
            index = end
        elif text.startswith('/*', index):
            end = text.find('*/', index + 2)
            end = size if end < 0 else end + 2
            blank(index, end)
            index = end
        elif char in '\'"':
            position = index + 1
            while position < size and text[position] not in (char, '\n'):
                position += 2 if text[position] == '\\' else 1
            if position < size and text[position] == char:
                strings.append((char, index + 1, text[index + 1:position]))
                index = position + 1
            else:
                index += 1
        elif char == '`':
            position, depth = index + 1, 0
            while position < size:
                if text[position] == '\\':
                    position += 2
                    continue
                if text.startswith('${', position):
                    depth += 1
                    position += 2
                    continue
                if depth and text[position] == '}':
                    depth -= 1
                elif not depth and text[position] == '`':
                    break
                position += 1
            strings.append(('`', index + 1, text[index + 1:min(position, size)]))
            index = position + 1
        else:
            index += 1
    return ''.join(chars), strings


def _glob(text, pattern):
    return fnmatch.fnmatchcase(text, pattern) or (
        pattern.startswith('**/') and fnmatch.fnmatchcase(text, pattern[3:]))


def _suppressions(text):
    """Map line number -> (rules or None for all, kind) for inline comments; file-level under key 0."""
    result = {}
    for number, line in enumerate(text.splitlines(), 1):
        for match in SUPPRESS.finditer(line):
            rules = [rule for rule in re.split(r'[\s,]+', match.group(2).strip()) if rule in RULES] or None
            target = {'ignore-line': number, 'ignore-next-line': number + 1, 'ignore-file': 0}[match.group(1)]
            current = result.get(target, ([], 'inSource'))[0]
            result[target] = (None if rules is None or current is None else current + rules, 'inSource')
    return result


def scan_text(text, path, kind, context):
    """Findings for one file's text; `kind` is css, html, script, sfc, swift or kotlin."""
    scan = _Scan(text, path, context)
    if kind in native.LANGUAGES:
        scan.native(kind)
    elif kind == 'css':
        scan.css(0, text)
    elif kind == 'html':
        scan.html(0, text)
        for match in SCRIPT_BLOCK.finditer(text):
            scan.script(match.start(2), match.group(2))
    elif kind == 'script':
        scan.script(0, text)
    else:
        covered = []
        for match in STYLE_BLOCK.finditer(text):
            scan.css(match.start(2), match.group(2))
            covered.append((match.start(), match.end()))
        for match in SCRIPT_BLOCK.finditer(text):
            covered.append((match.start(), match.end()))
        scan.components(0, _js_scan(text)[0])  # imports live in <script>, tags in the template
        for match in SCRIPT_BLOCK.finditer(text):
            scan.script(match.start(2), match.group(2), components=False)
        template = list(text)
        for low, high in covered:
            template[low:high] = [char if char == '\n' else ' ' for char in text[low:high]]
        template = ''.join(template)
        scan.html(0, template)
    unique, seen = [], set()
    for finding in sorted(scan.findings, key=lambda item: (item['line'], item['column'], item['ruleId'])):
        key = (finding['ruleId'], finding['line'], finding['column'])
        if key not in seen:
            seen.add(key)
            unique.append(finding)
    return unique


# ---------------------------------------------------------------- files and report

def _relative(path, root):
    try:
        return Path(os.path.abspath(path)).relative_to(root).as_posix()
    except ValueError:
        return None


def _excluded(rel, config):
    return any(_glob(rel, pattern) for pattern in list(DEFAULT_EXCLUDE) + config['exclude'])


def collect_files(paths, root, config):
    """Expand paths into (relative path, kind) pairs plus skipped entries with reasons."""
    files, skipped, seen = [], [], set()

    def consider(path, explicit):
        rel = _relative(path, root)
        shown = rel if rel is not None else str(path)
        if rel is None:
            skipped.append({'path': shown, 'reason': 'outside the project root'})
            return
        if rel in seen:
            return
        kind = EXTENSIONS.get(Path(rel).suffix.lower())
        if kind is None:
            if explicit:
                skipped.append({'path': rel, 'reason': 'not a supported UI file type'})
            return
        if _excluded(rel, config):
            if explicit:
                skipped.append({'path': rel, 'reason': 'excluded by default or config exclude'})
            return
        if config['include'] and not any(_glob(rel, pattern) for pattern in config['include']):
            if explicit:
                skipped.append({'path': rel, 'reason': 'not matched by config include'})
            return
        seen.add(rel)
        files.append((rel, kind))

    for raw in paths:
        path = Path(raw)
        if not path.is_absolute():
            path = Path(os.getcwd()) / path
        if path.is_symlink():
            skipped.append({'path': _relative(path, root) or str(raw), 'reason': 'symbolic link not followed'})
        elif path.is_dir():
            if _relative(path, root) is None:
                skipped.append({'path': str(raw), 'reason': 'outside the project root'})
                continue
            for directory, subdirectories, names in os.walk(path):
                rel_dir = _relative(directory, root) or ''
                subdirectories[:] = sorted(name for name in subdirectories
                                           if not _excluded((rel_dir + '/' if rel_dir else '') + name + '/x', config)
                                           and not os.path.islink(os.path.join(directory, name)))
                for name in sorted(names):
                    child = Path(directory) / name
                    if not child.is_symlink():
                        consider(child, False)
        elif path.is_file():
            consider(path, True)
        else:
            skipped.append({'path': _relative(path, root) or str(raw), 'reason': 'not found'})
    return files, skipped


def _native_color(finding):
    """Hex of a Swift/Kotlin color call finding, so ignore values can list plain colors."""
    lang = {'.swift': 'swift', '.kt': 'kotlin'}.get(Path(finding['path']).suffix.lower())
    if not lang:
        return None
    for _, _, kind, value in native.color_calls(finding['value'], lang):
        return value if kind == 'color' else None
    return None


def _config_suppression(finding, config):
    for entry in config['ignore']:
        if entry['path'] and not _glob(finding['path'], entry['path']):
            continue
        if entry['rules'] and finding['ruleId'] not in entry['rules']:
            continue
        if entry['values']:
            value = normalize_color(finding['value']) or _native_color(finding) or finding['value'].strip().lower()
            if value not in entry['values']:
                continue
        return entry['reason']
    return None


def _fingerprint(finding, line_text):
    material = '\0'.join((finding['ruleId'], finding['path'], finding['value'], line_text.strip()))
    return hashlib.sha256(material.encode('utf-8')).hexdigest()


def check(paths, root, registry, config, registry_label=REGISTRY_PATH, config_label=None):
    """Run every enabled rule over `paths`; returns the JSON report (see docs/conformance.md)."""
    root = Path(os.path.abspath(root))
    context = build_context(registry, config)
    files, skipped = collect_files(paths, root, config)
    findings, suppressed, checked = [], [], []
    for rel, kind in files:
        path = root / rel
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                skipped.append({'path': rel, 'reason': 'larger than 2 MiB'})
                continue
            text = path.read_bytes().decode('utf-8')
        except UnicodeDecodeError:
            skipped.append({'path': rel, 'reason': 'not UTF-8 text'})
            continue
        except OSError as error:
            skipped.append({'path': rel, 'reason': 'unreadable: ' + error.__class__.__name__})
            continue
        checked.append(rel)
        inline = _suppressions(text)
        lines = text.splitlines()
        for finding in scan_text(text, rel, kind, context):
            line_text = lines[finding['line'] - 1] if finding['line'] - 1 < len(lines) else ''
            finding['fingerprint'] = _fingerprint(finding, line_text)
            reason = None
            for key in (0, finding['line']):
                if key in inline and (inline[key][0] is None or finding['ruleId'] in inline[key][0]):
                    reason = {'kind': 'inSource', 'justification': 'kkdesign-conform comment in the file'}
            if reason is None:
                justification = _config_suppression(finding, config)
                if justification is not None:
                    reason = {'kind': 'external', 'justification': justification}
            if reason is None:
                findings.append(finding)
            else:
                suppressed.append(dict(finding, suppression=reason))
    summary = {level: sum(1 for finding in findings if finding['level'] == level) for level in LEVELS}
    summary['suppressed'] = len(suppressed)
    return {
        'schemaVersion': SCHEMA_VERSION,
        'kind': 'conformance-report',
        'tool': {'name': 'kkdesign_conform', 'version': package_version()},
        'assessment': 'rule-based',
        'inputs': {'registry': registry_label, 'config': config_label, **context['counts'],
                   'spacingScale': [_format_px(step) for step in sorted(context['scale'])]},
        'rules': [{'id': rule, 'level': context['levels'][rule], 'enabled': rule not in context['disabled'],
                   **({'reason': context['disabled'][rule]} if rule in context['disabled'] else {})}
                  for rule in RULES],
        'files': {'checked': checked, 'skipped': skipped},
        'findings': findings,
        'suppressed': suppressed,
        'summary': summary,
        'limitations': [
            'Static text rules only: values built at runtime, from a theme object, through a preprocessor '
            'function or a utility class name are not resolved.',
            'Named CSS colors (red, white) and color functions other than rgb(), hsl(), oklch() and '
            'oklab() are not checked.',
            'A clean report means no supported rule matched; it is not a visual, accessibility or DS review.',
        ],
    }


def exit_code(report, fail_on):
    if fail_on == 'none':
        return EXIT_OK
    threshold = LEVELS.index(fail_on)
    failing = any(LEVELS.index(finding['level']) >= threshold for finding in report['findings'])
    return EXIT_FINDINGS if failing else EXIT_OK


def to_sarif(report, root=None):
    """SARIF 2.1.0 log for a conformance report (code scanning upload, editors)."""
    rule_ids = list(RULES)
    levels = {rule['id']: rule['level'] for rule in report['rules']}
    driver = {
        'name': 'kkdesign-conform',
        'fullName': 'KKdesign-kit design-system conformance check',
        'informationUri': INFORMATION_URI,
        'rules': [{
            'id': rule,
            'name': ''.join(part.capitalize() for part in rule.split('-')),
            'shortDescription': {'text': RULES[rule]['short']},
            'fullDescription': {'text': RULES[rule]['help']},
            'help': {'text': RULES[rule]['help']},
            'defaultConfiguration': {'level': levels[rule] if levels[rule] in LEVELS else 'none',
                                     'enabled': levels[rule] != 'off'},
        } for rule in rule_ids],
    }
    if report['tool'].get('version'):
        driver['version'] = report['tool']['version']

    def result(finding, suppression=None):
        item = {
            'ruleId': finding['ruleId'],
            'ruleIndex': rule_ids.index(finding['ruleId']),
            'level': finding['level'],
            'message': {'text': finding['message']},
            'locations': [{'physicalLocation': {
                'artifactLocation': {'uri': finding['path'], 'uriBaseId': 'PROJECTROOT'},
                'region': {'startLine': finding['line'], 'startColumn': finding['column'],
                           'endColumn': finding['endColumn']}}}],
            'partialFingerprints': {FINGERPRINT_KEY: finding['fingerprint']},
        }
        if 'suggestion' in finding:
            item['properties'] = {'suggestion': finding['suggestion']}
        if suppression is not None:
            item['suppressions'] = [suppression]
        return item

    run = {
        'tool': {'driver': driver},
        'automationDetails': {'id': 'kkdesign-conform/'},
        'columnKind': 'unicodeCodePoints',
        'results': [result(finding) for finding in report['findings']] +
                   [result(finding, finding['suppression']) for finding in report['suppressed']],
        'invocations': [{'executionSuccessful': True, 'toolExecutionNotifications': [
            {'level': 'note', 'message': {'text': rule['id'] + ' not run: ' + rule['reason']}}
            for rule in report['rules'] if not rule['enabled']]}],
    }
    if root is not None:
        run['originalUriBaseIds'] = {'PROJECTROOT': {'uri': Path(os.path.abspath(root)).as_uri() + '/'}}
    return {'$schema': 'https://json.schemastore.org/sarif-2.1.0.json', 'version': '2.1.0', 'runs': [run]}


def to_text(report):
    lines = []
    for finding in report['findings']:
        lines.append('%s:%d:%d: %s [%s] %s' % (finding['path'], finding['line'], finding['column'],
                                               finding['level'], finding['ruleId'], finding['message']))
    for rule in report['rules']:
        if not rule['enabled']:
            lines.append('note: ' + rule['id'] + ' not run: ' + rule['reason'])
    for item in report['files']['skipped']:
        lines.append('note: skipped ' + item['path'] + ': ' + item['reason'])
    summary = report['summary']
    lines.append('%d file(s) checked: %d error(s), %d warning(s), %d note(s), %d suppressed' % (
        len(report['files']['checked']), summary['error'], summary['warning'], summary['note'],
        summary['suppressed']))
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- opt-in agent hook (plan 6.7)

HOOK_MATCHERS = {'claude': 'Write|Edit|MultiEdit', 'codex': 'apply_patch|Edit|Write'}
HOOK_TIMEOUT = 60
HOOK_CONTEXT_LIMIT = 4000
HOOK_MAX_FINDINGS = 20
PATCH_FILE = re.compile(r'^\*\*\* (?:Add File|Update File|Move to): (.+?)\s*$', re.M)


def hook_files(payload):
    """Absolute paths a Claude Code or Codex PostToolUse payload says were written."""
    if not isinstance(payload, dict):
        return []
    cwd = payload.get('cwd') if isinstance(payload.get('cwd'), str) and payload.get('cwd') else os.getcwd()
    tool_input = payload.get('tool_input') if isinstance(payload.get('tool_input'), dict) else {}
    found = []
    for key in ('file_path', 'path'):
        if isinstance(tool_input.get(key), str) and tool_input[key]:
            found.append(tool_input[key])
    patch = tool_input.get('command')
    if isinstance(patch, list):
        patch = '\n'.join(part for part in patch if isinstance(part, str))
    if isinstance(patch, str) and '*** Begin Patch' in patch:
        found.extend(PATCH_FILE.findall(patch))
    paths = []
    for item in found:
        path = os.path.abspath(os.path.join(cwd, os.path.expanduser(item)))
        if path not in paths:
            paths.append(path)
    return paths


def _project_of(path):
    """Nearest ancestor holding design/sources.json, else None."""
    current = Path(path).parent
    for candidate in [current] + list(current.parents):
        if (candidate / REGISTRY_PATH).is_file():
            return candidate
    return None


def _describe(finding):
    text = '- %s:%d:%d %s [%s] %s' % (finding['path'], finding['line'], finding['column'], finding['level'],
                                      finding['ruleId'], finding['message'])
    suggestion = finding.get('suggestion') or {}
    if suggestion.get('nearest'):
        text += ' Nearest steps: ' + ', '.join(
            step['value'] + (' (' + ', '.join(token['id'] for token in step['tokens'][:2]) + ')'
                             if step['tokens'] else '') for step in suggestion['nearest']) + '.'
    return text


def run_hook(payload):
    """Hook output object for a PostToolUse payload, or None when there is nothing to say.

    Never blocks: the edit already happened. Findings are added as context for
    the agent through hookSpecificOutput.additionalContext (Claude Code and Codex).
    """
    groups = {}
    for path in hook_files(payload):
        if Path(path).suffix.lower() not in EXTENSIONS:
            continue
        root = _project_of(path)
        if root is not None:
            groups.setdefault(root, []).append(path)
    lines = []
    for root, paths in sorted(groups.items()):
        config_path = root / CONFIG_PATH
        try:
            config = load_config(config_path if config_path.is_file() else None)
            if not config['hookEnabled']:
                continue
            report = check(paths, root, load_registry(root / REGISTRY_PATH), config,
                           config_label=CONFIG_PATH if config_path.is_file() else None)
        except ConformError as error:
            lines.append('- ' + str(error).replace(str(root) + os.sep, ''))
            continue
        threshold = LEVELS.index(config['hookLevel'])
        lines.extend(_describe(finding) for finding in report['findings']
                     if LEVELS.index(finding['level']) >= threshold)
    if not lines:
        return None
    shown = lines[:HOOK_MAX_FINDINGS]
    if len(lines) > len(shown):
        shown.append('- ... %d more; run kkdesign_conform check for the full report.' % (len(lines) - len(shown)))
    context = ('KKdesign-kit design-system conformance check on the file(s) just edited (rule-based, from '
               'design/sources.json; not a visual review):\n' + '\n'.join(shown) + '\nUse the named DS token, '
               'spacing step or DS component where the finding is real. For an intended exception, add an '
               'ignore entry with a reason to design/conformance.json or a kkdesign-conform-ignore-line comment.')
    if len(context) > HOOK_CONTEXT_LIMIT:
        context = context[:HOOK_CONTEXT_LIMIT - 20].rstrip() + '\n- ... (truncated)'
    return {'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': context}}


def hook_command(package_root, style):
    """Launcher command line for `kkdesign_conform hook`; style is posix, cmd or powershell."""
    root = str(package_root)
    if style == 'posix':
        return ' '.join(shlex.quote(part) for part in (
            '/bin/sh', root.rstrip('/') + '/scripts/kkdesign_setup_posix.sh', '--package-root', root,
            '--helper', 'kkdesign_conform', 'hook'))
    script = root.rstrip('\\/') + r'\scripts\kkdesign_setup_windows.ps1'
    tail = (r'\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -File "' + script
            + '" -PackageRoot "' + root + '" -Helper kkdesign_conform hook')
    if style == 'cmd':
        return '"%SystemRoot%' + tail
    return '& "$env:SystemRoot' + tail


def hook_config(harness, package_root, platform):
    """The hooks JSON block a user adds by hand to enable the opt-in hook."""
    handler = {'type': 'command', 'command': hook_command(package_root, 'posix'), 'timeout': HOOK_TIMEOUT,
               'statusMessage': 'KKdesign-kit conformance check'}
    if platform == 'windows' and harness == 'codex':
        handler['commandWindows'] = hook_command(package_root, 'cmd')
    elif platform == 'windows':
        handler['command'] = hook_command(package_root, 'powershell')
        handler['shell'] = 'powershell'
    return {'hooks': {'PostToolUse': [{'matcher': HOOK_MATCHERS[harness], 'hooks': [handler]}]}}


def _is_our_handler(handler):
    return isinstance(handler, dict) and isinstance(handler.get('command'), str) and \
        'kkdesign_conform hook' in handler['command']


def update_hook_file(path, harness, package_root, platform, remove=False):
    """Add (or with remove, take out) the hook in a settings/hooks JSON file; other entries are kept.

    An older kkdesign_conform hook entry, for example one pointing at a previous
    plugin version, is replaced. Returns 'added', 'updated', 'removed' or 'unchanged'.
    """
    path = Path(path)
    if path.is_symlink():
        raise ConformError('Refusing to write through a symbolic link: ' + str(path))
    if path.exists():
        try:
            document = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as error:
            raise ConformError('Cannot read ' + str(path) + ' as JSON; fix it by hand first: ' + str(error)) from error
    else:
        document = {}
    hooks = document.get('hooks', {}) if isinstance(document, dict) else None
    groups = hooks.get('PostToolUse', []) if isinstance(hooks, dict) else None
    if not isinstance(groups, list) or any(not isinstance(group, dict) for group in groups):
        raise ConformError(str(path) + ' has an unexpected hooks layout; edit it by hand')
    kept, found = [], False
    for group in groups:
        handlers = group.get('hooks') if isinstance(group.get('hooks'), list) else []
        remaining = [handler for handler in handlers if not _is_our_handler(handler)]
        found = found or len(remaining) != len(handlers)
        if remaining or not handlers:
            kept.append(dict(group, hooks=remaining) if handlers else group)
    wanted = hook_config(harness, package_root, platform)['hooks']['PostToolUse'][0]
    if not remove:
        kept.append(wanted)
    if remove and not found:
        return 'unchanged'
    if not remove and wanted in groups and len(kept) == len(groups) and found:
        return 'unchanged'
    new_hooks = dict(hooks)
    if kept:
        new_hooks['PostToolUse'] = kept
    else:
        new_hooks.pop('PostToolUse', None)
    new_document = dict(document)
    if new_hooks:
        new_document['hooks'] = new_hooks
    else:
        new_document.pop('hooks', None)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, json_bytes(new_document))
    return 'removed' if remove else ('updated' if found else 'added')


def _read_list(source):
    text = sys.stdin.read() if source == '-' else Path(source).read_text(encoding='utf-8')
    return [line.strip() for line in text.splitlines() if line.strip()]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    run = commands.add_parser('check', help='check UI files and print a JSON, SARIF or text report')
    run.add_argument('paths', nargs='*', help='files or directories, relative to the current directory')
    run.add_argument('--project', default='.', help='project root holding design/sources.json (default: .)')
    run.add_argument('--registry', help='source registry JSON (default: PROJECT/design/sources.json)')
    run.add_argument('--config', help='conformance config (default: PROJECT/design/conformance.json if present)')
    run.add_argument('--files-from', help='read more paths, one per line, from a file or - for stdin')
    run.add_argument('--format', choices=('json', 'sarif', 'text'), default='json')
    run.add_argument('--fail-on', choices=('error', 'warning', 'note', 'none'), default='warning',
                     help='lowest finding level that makes the exit code 1 (default: warning)')
    run.add_argument('--output', help='write the report to this new file instead of stdout')
    commands.add_parser('rules', help='list rule ids, default levels and descriptions as JSON')
    commands.add_parser('hook', help='opt-in PostToolUse hook: read the agent payload on stdin, report findings '
                                     'as additionalContext; always exits 0')
    config = commands.add_parser('hook-config', help='print the hooks JSON to add by hand to enable the hook')
    config.add_argument('--harness', choices=sorted(HOOK_MATCHERS), required=True)
    config.add_argument('--platform', choices=('posix', 'windows'),
                        default='windows' if os.name == 'nt' else 'posix')
    config.add_argument('--write', metavar='FILE', help='add the hook to this settings/hooks JSON file, keeping '
                        'other entries and replacing an older kkdesign_conform hook')
    config.add_argument('--remove', metavar='FILE', help='take the kkdesign_conform hook out of this file')
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return EXIT_ERROR if exit_.code else EXIT_OK
    if args.command == 'hook':
        try:
            output = run_hook(json.loads(sys.stdin.read() or 'null'))
        except Exception as error:  # a hook must never break the agent's edit loop
            sys.stderr.write('kkdesign_conform hook: ' + str(error) + '\n')
            return EXIT_OK
        if output is not None:
            sys.stdout.write(json.dumps(output, ensure_ascii=False) + '\n')
        return EXIT_OK
    if args.command == 'hook-config':
        root = Path(__file__).resolve().parent.parent
        if args.write and args.remove:
            sys.stderr.write('kkdesign_conform: use --write or --remove, not both\n')
            return EXIT_ERROR
        if args.write or args.remove:
            try:
                result = update_hook_file(args.write or args.remove, args.harness, root, args.platform,
                                          remove=bool(args.remove))
            except (ConformError, OSError) as error:
                sys.stderr.write('kkdesign_conform: ' + str(error) + '\n')
                return EXIT_ERROR
            json.dump({'file': str(args.write or args.remove), 'result': result}, sys.stdout)
            sys.stdout.write('\n')
            return EXIT_OK
        json.dump(hook_config(args.harness, root, args.platform), sys.stdout, indent=2)
        sys.stdout.write('\n')
        return EXIT_OK
    if args.command == 'rules':
        json.dump([{'id': rule, 'level': meta['level'], 'description': meta['short'], 'help': meta['help']}
                   for rule, meta in RULES.items()], sys.stdout, indent=2)
        sys.stdout.write('\n')
        return EXIT_OK
    try:
        root = Path(os.path.abspath(args.project))
        if not root.is_dir():
            raise ConformError('Project root is not a directory: ' + args.project)
        registry_path = Path(args.registry) if args.registry else root / REGISTRY_PATH
        config_path = Path(args.config) if args.config else root / CONFIG_PATH
        if args.config is None and not config_path.is_file():
            config_path = None
        registry = load_registry(registry_path)
        config = load_config(config_path)
        paths = list(args.paths)
        if args.files_from:
            paths += _read_list(args.files_from)
        if not paths:
            raise ConformError('Give at least one file or directory to check')
        report = check(paths, root, registry, config,
                       registry_label=_relative(registry_path, root) or str(registry_path),
                       config_label=None if config_path is None else (_relative(config_path, root)
                                                                       or str(config_path)))
        if args.format == 'sarif':
            payload = json.dumps(to_sarif(report, root), ensure_ascii=False, indent=2) + '\n'
        elif args.format == 'text':
            payload = to_text(report)
        else:
            payload = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
        if args.output:
            with open(args.output, 'x', encoding='utf-8', newline='\n') as handle:
                handle.write(payload)
        else:
            sys.stdout.write(payload)
    except (ConformError, OSError) as error:
        sys.stderr.write('kkdesign_conform: ' + str(error) + '\n')
        return EXIT_ERROR
    return exit_code(report, args.fail_on)


if __name__ == '__main__':
    raise SystemExit(main())
