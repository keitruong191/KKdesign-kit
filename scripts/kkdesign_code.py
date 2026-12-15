#!/usr/bin/env python3
"""Index the tokens an app codebase really uses and report where they drift from the DS.

The index lives in ``design/code-index.json``, apart from the design-system registry
(``design/sources.json``): the DS stays the reference and the code is what gets compared
with it. Reading is static. No source file is executed, imported or built.

Phase 1 reads design tokens from well-structured files only:

- web: CSS custom properties (``--brand: #2457a6``) and SCSS/Less variables
  (``$space-4: 16px``, ``@radius: 8px``) in ``.css .scss .less .pcss`` files;
- ios: asset-catalog colors (``*.xcassets/**/*.colorset/Contents.json``), with the dark
  appearance as mode ``dark``;
- android: ``<color>`` and ``<dimen>`` resources in ``res/values*/*.xml``, with
  ``values-night`` as mode ``dark``.

``index`` scans the given roots (or the stored ones) and writes only with ``--write``.
``drift`` compares the index with the registry and prints a report; it never writes.
``validate`` checks the index file.
"""

import argparse
from datetime import date
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import unicodedata
from xml.etree import ElementTree

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from kkdesign_core import atomic_write_bytes, json_bytes  # noqa: E402
from kkdesign_conform import (ConformError, _hex_color, _length_px, _token_color,  # noqa: E402
                              _token_values, load_config, load_registry, normalize_color)

INDEX_PATH = 'design/code-index.json'
SCHEMA_VERSION = '1.0.0'
PLATFORMS = ('web', 'ios', 'android')
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_FILES = 50000
REPORT_LIMIT = 200
SKIP_DIRECTORIES = frozenset((
    'node_modules', '.git', '.hg', '.svn', 'dist', 'build', '.next', 'out', 'coverage', 'vendor',
    '.kkdesign-kit', 'Pods', 'Carthage', 'DerivedData', '.build', '.swiftpm', '.gradle', '.idea',
    'intermediates', 'generated', '.cxx', '__pycache__'))
WEB_SUFFIXES = ('.css', '.scss', '.less', '.pcss')
NAME_PREFIXES = frozenset(('color', 'colors', 'colour', 'colours', 'clr', 'token', 'tokens', 'theme',
                           'dimen', 'dimens', 'ds'))
DIMENSION_UNITS = {'px': 1.0, 'dp': 1.0, 'dip': 1.0, 'pt': 1.0, 'sp': 1.0}
COLOR_TOLERANCE = 1  # per 0-255 channel, for float components rounded differently
LENGTH_TOLERANCE = 0.01

_CSS_COMMENT = re.compile(r'/\*.*?\*/', re.S)
_LINE_COMMENT = re.compile(r'(^|[\s;{}])//[^\n]*')
_CUSTOM_PROPERTY = re.compile(r'^(--[A-Za-z0-9_-]+)\s*:\s*(.+)$', re.S)
_PREPROCESSOR_VARIABLE = re.compile(r'^([$@])([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.+?)(\s*!default|\s*!global)*$', re.S)
_REFERENCE = re.compile(r'^(?:var\(\s*(--[A-Za-z0-9_-]+)\s*\)|\$([A-Za-z_][A-Za-z0-9_-]*)|@([A-Za-z_][A-Za-z0-9_-]*))$')
_CSS_LENGTH = re.compile(r'^(-?\d*\.?\d+)(px|rem)$', re.I)
_ANDROID_LENGTH = re.compile(r'^(-?\d*\.?\d+)(px|dp|dip|sp|pt)$', re.I)
_ANDROID_COLOR = re.compile(r'^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$')
_ANDROID_REFERENCE = re.compile(r'^@(color|dimen)/([A-Za-z0-9_.]+)$')
_ROOT_SELECTORS = re.compile(r'^(?::root|html|:host|body)\b', re.I)
_DARK = re.compile(r'(?<![a-z])dark(?![a-z])', re.I)
_THEME = re.compile(r'theme|(?<![a-z])light(?![a-z])', re.I)


class CodeIndexError(ValueError):
    """Invalid input or index."""


def _today():
    return date.today().isoformat()


# ---------------------------------------------------------------- names and values

def name_key(name):
    """Words of a token name in a form shared by CSS, Swift, Android and DS ids.

    ``--color-text-primary``, ``$color_text_primary``, ``TextPrimary``, ``text_primary`` and
    ``color.text.primary`` all give ``text primary``.
    """
    text = unicodedata.normalize('NFKD', name or '')
    text = ''.join(char for char in text if not unicodedata.combining(char))
    text = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', text)
    text = re.sub(r'([A-Z]+)([A-Z][a-z])', r'\1 \2', text)
    text = re.sub(r'([A-Za-z])(\d)', r'\1 \2', text)
    words = [word for word in re.split(r'[^a-z0-9]+', text.lower()) if word]
    while len(words) > 1 and words[0] in NAME_PREFIXES:
        words.pop(0)
    return ' '.join(words)


def _format_number(number):
    return '%g' % round(number, 4)


def _length_value(number, unit):
    return _format_number(number) + unit


def dimension_px(value, rem_base):
    """Pixels of a stored code dimension (px, rem, dp, dip, pt, sp), else None."""
    match = re.fullmatch(r'(-?\d*\.?\d+)([a-z]+)', value or '')
    if not match:
        return None
    number, unit = float(match.group(1)), match.group(2)
    if unit == 'rem':
        return number * rem_base
    return number * DIMENSION_UNITS[unit] if unit in DIMENSION_UNITS else None


def _channels(color):
    digits = color.lstrip('#')
    values = [int(digits[i:i + 2], 16) for i in range(0, len(digits), 2)]
    return values + [255] if len(values) == 3 else values


def colors_close(first, second):
    return all(abs(a - b) <= COLOR_TOLERANCE for a, b in zip(_channels(first), _channels(second)))


def _same(kind, first, second):
    if kind == 'color':
        return colors_close(first, second)
    return abs(first - second) <= LENGTH_TOLERANCE


# ---------------------------------------------------------------- paths

def _relative(path, project):
    try:
        return Path(os.path.abspath(path)).relative_to(project).as_posix()
    except ValueError:
        return None


def root_directory(project, root):
    """Resolve a project-relative root, refusing absolute paths, escapes and symlinks."""
    if not isinstance(root, str) or not root.strip():
        raise CodeIndexError('A root is a non-empty project-relative path')
    pure = PurePosixPath(root.replace('\\', '/'))
    if pure.is_absolute() or re.match(r'^[A-Za-z]:', root) or '..' in pure.parts:
        raise CodeIndexError('Root must be a project-relative path inside the project: ' + root)
    current = project
    for part in pure.parts:
        if part == '.':
            continue
        current = current / part
        if current.is_symlink():
            raise CodeIndexError('Root must not pass through a symbolic link: ' + root)
    if not current.is_dir():
        raise CodeIndexError('Root is not a directory in the project: ' + root)
    normalized = pure.as_posix()
    return current, ('.' if normalized in ('', '.') else normalized)


def _matches(rel, patterns):
    return any(fnmatch.fnmatchcase(rel, pattern) or
               (pattern.startswith('**/') and fnmatch.fnmatchcase(rel, pattern[3:])) for pattern in patterns)


def walk_files(project, directory, include, exclude, skipped):
    """Project-relative regular files under directory, without symlinks or build output."""
    found = []
    for current, subdirectories, names in os.walk(directory):
        subdirectories[:] = sorted(name for name in subdirectories if name not in SKIP_DIRECTORIES and
                                   not os.path.islink(os.path.join(current, name)))
        for name in sorted(names):
            path = Path(current) / name
            rel = _relative(path, project)
            if rel is None or path.is_symlink():
                if rel:
                    skipped.append({'path': rel, 'reason': 'symbolic link not followed'})
                continue
            if exclude and _matches(rel, exclude):
                continue
            if include and not _matches(rel, include):
                continue
            found.append((rel, path))
            if len(found) > MAX_FILES:
                raise CodeIndexError('More than %d files under %s; narrow the root or add --exclude'
                                     % (MAX_FILES, _relative(directory, project)))
    return found


def _read_text(path, rel, skipped):
    try:
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            skipped.append({'path': rel, 'reason': 'larger than 2 MiB'})
            return None
        data = path.read_bytes()
    except OSError as exc:
        skipped.append({'path': rel, 'reason': 'unreadable: ' + exc.__class__.__name__})
        return None
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        skipped.append({'path': rel, 'reason': 'not UTF-8 text'})
        return None


# ---------------------------------------------------------------- web reader

def _blank_comments(text):
    """Replace comments with spaces, keeping newlines so line numbers stay right."""
    def blank(match):
        return re.sub(r'[^\n]', ' ', match.group(0))
    text = _CSS_COMMENT.sub(blank, text)
    return _LINE_COMMENT.sub(lambda m: m.group(1) + re.sub(r'[^\n]', ' ', m.group(0)[len(m.group(1)):]), text)


def _css_statements(text):
    """Yield (selector stack, statement, offset) for each declaration-like statement."""
    stack, start, index, depth_interp = [], 0, 0, 0
    length = len(text)
    while index < length:
        char = text[index]
        if char in '"\'':
            end = text.find(char, index + 1)
            index = length if end < 0 else end + 1
            continue
        if char == '#' and index + 1 < length and text[index + 1] == '{':
            depth_interp += 1
            index += 2
            continue
        if char == '}' and depth_interp:
            depth_interp -= 1
            index += 1
            continue
        if char == '{':
            stack.append(text[start:index].strip())
            start = index + 1
        elif char in ';}':
            statement = text[start:index]
            if statement.strip():
                yield list(stack), statement, start
            if char == '}' and stack:
                stack.pop()
            start = index + 1
        index += 1
    if text[start:].strip():
        yield list(stack), text[start:], start


def _web_mode(stack):
    """'default', 'dark', or None when the declaration is scoped to something other than a theme."""
    if not stack:
        return 'default'
    joined = ' '.join(stack)
    if _DARK.search(joined):
        return 'dark'
    if all(_ROOT_SELECTORS.match(part) or _THEME.search(part) or part.startswith('@') for part in stack):
        return 'default'
    return None


def _web_value(raw):
    value = ' '.join(raw.split())
    reference = _REFERENCE.match(value)
    if reference:
        return 'alias', reference.group(1) or ('$' + reference.group(2) if reference.group(2) else '@' + reference.group(3))
    color = normalize_color(value)
    if color:
        return 'color', color
    length = _CSS_LENGTH.match(value)
    if length:
        return 'dimension', _length_value(float(length.group(1)), length.group(2).lower())
    return None, None


def read_web(project, directory, include, exclude, skipped, notes):
    rows, files = [], []
    for rel, path in walk_files(project, directory, include, exclude, skipped):
        if not rel.lower().endswith(WEB_SUFFIXES):
            continue
        text = _read_text(path, rel, skipped)
        if text is None:
            continue
        files.append((rel, text.encode('utf-8')))
        clean = _blank_comments(text)
        scoped = 0
        for stack, statement, offset in _css_statements(clean):
            body = statement.strip()
            lead = len(statement) - len(statement.lstrip())
            match = _CUSTOM_PROPERTY.match(body)
            if match:
                name, raw = match.group(1), match.group(2)
            else:
                match = _PREPROCESSOR_VARIABLE.match(body)
                if not match:
                    continue
                name, raw = match.group(1) + match.group(2), match.group(3)
            mode = _web_mode(stack)
            if mode is None:
                scoped += 1
                continue
            kind, value = _web_value(raw)
            if kind is None:
                continue
            rows.append({'name': name, 'kind': kind, 'value': value, 'mode': mode, 'file': rel,
                         'line': clean.count('\n', 0, offset + lead) + 1})
        if scoped:
            notes.add('Custom properties scoped to component selectors (not :root, html, :host, body or a '
                      'theme/dark selector) are not indexed')
    notes.add('Web theme objects in JS/TS and CSS-in-JS are not read yet')
    return rows, files


# ---------------------------------------------------------------- iOS reader

def _component(text):
    text = str(text).strip()
    if text.lower().startswith('0x'):
        return int(text, 16)
    number = float(text)
    if '.' in text or number <= 1:
        return number * 255
    return number


def read_ios(project, directory, include, exclude, skipped, notes):
    rows, files = [], []
    for rel, path in walk_files(project, directory, include, exclude, skipped):
        parts = PurePosixPath(rel).parts
        if path.name != 'Contents.json' or len(parts) < 2 or not parts[-2].endswith('.colorset') \
                or not any(part.endswith('.xcassets') for part in parts[:-2]):
            continue
        text = _read_text(path, rel, skipped)
        if text is None:
            continue
        files.append((rel, text.encode('utf-8')))
        try:
            document = json.loads(text)
        except json.JSONDecodeError:
            skipped.append({'path': rel, 'reason': 'invalid JSON'})
            continue
        name = parts[-2][:-len('.colorset')]
        for entry in document.get('colors', []) if isinstance(document, dict) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get('color'), dict):
                continue
            appearances = entry.get('appearances') or []
            values = {item.get('appearance'): item.get('value') for item in appearances if isinstance(item, dict)}
            if 'contrast' in values or values.get('luminosity') not in (None, 'dark', 'light', 'any'):
                notes.add('High-contrast asset colors are not indexed')
                continue
            mode = 'dark' if values.get('luminosity') == 'dark' else 'default'
            color = entry['color']
            components = color.get('components')
            if not isinstance(components, dict):
                notes.add('Asset colors that point to system colors are not indexed')
                continue
            try:
                red, green, blue = (_component(components[key]) for key in ('red', 'green', 'blue'))
                alpha = float(components.get('alpha', 1))
            except (KeyError, ValueError, TypeError):
                skipped.append({'path': rel, 'reason': 'unreadable color components'})
                continue
            if color.get('color-space') not in (None, 'srgb', 'extended-srgb'):
                notes.add('Asset colors in ' + str(color.get('color-space')) + ' are compared by their numbers as if sRGB')
            rows.append({'name': name, 'kind': 'color', 'value': _hex_color(red, green, blue, alpha), 'mode': mode,
                         'file': rel, 'line': None})
    notes.add('Colors, spacing and radius declared in Swift/SwiftUI code are not read yet')
    return rows, files


# ---------------------------------------------------------------- Android reader

def _android_color(text):
    digits = text[1:]
    if len(digits) in (3, 4):
        digits = ''.join(char * 2 for char in digits)
    if len(digits) == 8:  # Android is #AARRGGBB
        digits = digits[2:] + digits[:2]
    return normalize_color('#' + digits)


def read_android(project, directory, include, exclude, skipped, notes):
    rows, files = [], []
    for rel, path in walk_files(project, directory, include, exclude, skipped):
        parts = PurePosixPath(rel).parts
        if not rel.endswith('.xml') or len(parts) < 3 or parts[-3] != 'res' or not parts[-2].startswith('values'):
            continue
        qualifiers = parts[-2].split('-')[1:]
        if qualifiers and qualifiers != ['night']:
            notes.add('Resources in qualified folders other than values-night (for example values-sw600dp) '
                      'are not indexed')
            continue
        mode = 'dark' if qualifiers == ['night'] else 'default'
        text = _read_text(path, rel, skipped)
        if text is None:
            continue
        if re.search(r'<!(?:DOCTYPE|ENTITY)', text, re.I):
            skipped.append({'path': rel, 'reason': 'DOCTYPE or ENTITY declarations are not accepted'})
            continue
        try:
            tree = ElementTree.fromstring(text)
        except ElementTree.ParseError:
            skipped.append({'path': rel, 'reason': 'invalid XML'})
            continue
        if tree.tag != 'resources':
            continue
        files.append((rel, text.encode('utf-8')))
        lines = text.splitlines()
        for element in tree:
            if element.tag not in ('color', 'dimen') or not element.get('name'):
                continue
            raw = (element.text or '').strip()
            name = element.get('name')
            line = next((number for number, content in enumerate(lines, 1)
                         if re.search(r'name\s*=\s*["\']' + re.escape(name) + r'["\']', content)), None)
            reference = _ANDROID_REFERENCE.match(raw)
            if reference:
                kind, value = 'alias', '@' + reference.group(1) + '/' + reference.group(2)
            elif element.tag == 'color' and _ANDROID_COLOR.match(raw):
                kind, value = 'color', _android_color(raw)
            elif element.tag == 'dimen' and _ANDROID_LENGTH.match(raw):
                match = _ANDROID_LENGTH.match(raw)
                unit = match.group(2).lower()
                kind, value = 'dimension', _length_value(float(match.group(1)), 'dp' if unit == 'dip' else unit)
            else:
                continue
            # Keyed like a reference (@color/name) so aliases resolve; shown by the plain name.
            rows.append({'name': '@' + element.tag + '/' + name, 'display': name, 'kind': kind, 'value': value, 'mode': mode, 'file': rel, 'line': line})
    notes.add('Compose theme objects (Color(...), dp constants in Kotlin) are not read yet')
    return rows, files


READERS = {'web': read_web, 'ios': read_ios, 'android': read_android}


# ---------------------------------------------------------------- index

def _resolve(rows, notes):
    """Turn reader rows into tokens: follow aliases, merge modes, drop duplicates."""
    by_name = {}
    for row in rows:
        by_name.setdefault((row['name'], row['mode']), row)
    duplicates = len(rows) - len(by_name)
    if duplicates:
        notes.add('%d token definition(s) repeat a name in the same mode; the first one is kept' % duplicates)

    def follow(row, seen):
        while row['kind'] == 'alias':
            target = by_name.get((row['value'], row['mode'])) or by_name.get((row['value'], 'default'))
            if target is None or target['name'] in seen:
                return None
            seen = seen + (target['name'],)
            row = target
        return row

    tokens, unresolved = {}, 0
    for (name, mode), row in by_name.items():
        target = follow(row, (name,))
        if target is None:
            unresolved += 1
            continue
        token = tokens.setdefault(name, {'name': row.get('display', name), 'key': name, 'type': target['kind'],
                                         'value': None, 'modes': {}, 'file': row['file'], 'line': row['line']})
        if token['type'] != target['kind']:
            continue
        if mode == 'default':
            token.update(value=target['value'], file=row['file'], line=row['line'])
            if row['kind'] == 'alias':
                token['aliasOf'] = row['value']
        else:
            token['modes'][mode] = target['value']
    if unresolved:
        notes.add('%d alias(es) point outside the indexed files and are left out' % unresolved)
    result = []
    for token in tokens.values():
        if token['value'] is None:  # only a dark value: keep it as the value, say so
            mode, value = sorted(token['modes'].items())[0]
            token['value'] = value
            token['modes'].pop(mode)
            token['onlyMode'] = mode
        if not token['modes']:
            token.pop('modes')
        result.append(token)
    return result


def scan_root(project, root, platform, include=(), exclude=()):
    """Scan one root; returns its root record and its tokens."""
    if platform not in PLATFORMS:
        raise CodeIndexError('Platform must be one of ' + ', '.join(PLATFORMS) + ': ' + str(platform))
    directory, normalized = root_directory(project, root)
    skipped, notes = [], set()
    rows, files = READERS[platform](project, directory, list(include), list(exclude), skipped, notes)
    tokens = _resolve(rows, notes)
    digest = hashlib.sha256()
    for rel, data in sorted(files):
        digest.update(rel.encode('utf-8') + b'\0' + hashlib.sha256(data).digest())
    prefix = normalized + ':'
    out = []
    for token in sorted(tokens, key=lambda item: item['key']):
        row = {'id': prefix + token['key'], 'root': normalized, 'name': token['name'], 'type': token['type'],
               'value': token['value'], 'file': token['file'], 'line': token['line']}
        for key in ('modes', 'aliasOf', 'onlyMode'):
            if key in token:
                row[key] = token[key]
        out.append(row)
    if not files:
        notes.add('No supported ' + platform + ' token files were found under this root')
    record = {'path': normalized, 'platform': platform, 'include': list(include), 'exclude': list(exclude),
              'indexedAt': _today(), 'contentHash': 'sha256:' + digest.hexdigest(), 'files': len(files),
              'coverage': {'tokens': 'partial'}, 'limitations': sorted(notes)}
    return record, out, skipped


def empty_index():
    return {'$schema': 'schemas/code-index.schema.json', 'kind': 'code-index', 'schemaVersion': SCHEMA_VERSION,
            'roots': [], 'tokens': []}


def validate_index(index):
    """Checks beyond the JSON schema: unique roots and ids, tokens pointing at a known root."""
    if not isinstance(index, dict) or index.get('kind') != 'code-index':
        return ['code index must be an object with kind code-index']
    errors = []
    for key in ('roots', 'tokens'):
        if not isinstance(index.get(key), list):
            errors.append(key + ' must be an array')
    if errors:
        return errors
    roots = set()
    for row in index['roots']:
        if not isinstance(row, dict) or not isinstance(row.get('path'), str):
            errors.append('roots entries need a string path')
            continue
        if row['path'] in roots:
            errors.append('duplicate root ' + row['path'])
        roots.add(row['path'])
    seen = set()
    for row in index['tokens']:
        if not isinstance(row, dict) or not isinstance(row.get('id'), str):
            errors.append('tokens entries need a string id')
            continue
        if row['id'] in seen:
            errors.append('duplicate token id ' + row['id'])
        seen.add(row['id'])
        if row.get('root') not in roots:
            errors.append('token ' + row['id'] + ' points to unknown root ' + str(row.get('root')))
    return errors


def load_index(project, required=False):
    path = Path(project) / INDEX_PATH
    if path.is_symlink():
        raise CodeIndexError(INDEX_PATH + ' must not be a symlink')
    if not path.exists():
        if required:
            raise CodeIndexError(INDEX_PATH + ' does not exist; run kkdesign_code index --write first')
        return empty_index()
    try:
        index = json.loads(path.read_text(encoding='utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CodeIndexError('Invalid ' + INDEX_PATH + ': ' + str(exc)) from exc
    errors = validate_index(index)
    if errors:
        raise CodeIndexError(INDEX_PATH + ' is invalid: ' + '; '.join(errors))
    return index


def _token_signature(row):
    return {key: row.get(key) for key in ('type', 'value', 'modes', 'aliasOf')}


def build_index(project, index, roots):
    """Rescan the given roots (path, platform, include, exclude); keep the other stored roots."""
    scanned_paths = []
    new_roots, new_tokens, report_roots = [], [], []
    for path, platform, include, exclude in roots:
        record, tokens, skipped = scan_root(project, path, platform, include, exclude)
        if record['path'] in scanned_paths:
            raise CodeIndexError('Root given twice: ' + record['path'])
        scanned_paths.append(record['path'])
        new_roots.append(record)
        new_tokens.extend(tokens)
        counts = {'color': 0, 'dimension': 0}
        for token in tokens:
            counts[token['type']] += 1
        report_roots.append({'path': record['path'], 'platform': platform, 'files': record['files'],
                             'tokens': counts, 'limitations': record['limitations'],
                             'skipped': skipped[:40], 'skippedCount': len(skipped)})
    kept_roots = [row for row in index['roots'] if row['path'] not in scanned_paths]
    kept_tokens = [row for row in index['tokens'] if row.get('root') not in scanned_paths]
    old = {row['id']: row for row in index['tokens'] if row.get('root') in scanned_paths}
    new = {row['id']: row for row in new_tokens}
    changes = {'added': sorted(set(new) - set(old)), 'removed': sorted(set(old) - set(new)),
               'changed': sorted(key for key in set(new) & set(old)
                                 if _token_signature(new[key]) != _token_signature(old[key]))}
    result = dict(index)
    result.update({'$schema': 'schemas/code-index.schema.json', 'kind': 'code-index', 'schemaVersion': SCHEMA_VERSION,
                   'roots': sorted(kept_roots + new_roots, key=lambda row: row['path']),
                   'tokens': sorted(kept_tokens + new_tokens, key=lambda row: row['id'])})
    report = {'roots': report_roots, 'keptRoots': [row['path'] for row in kept_roots],
              'changes': {key: value[:REPORT_LIMIT] for key, value in changes.items()},
              'changeCounts': {key: len(value) for key, value in changes.items()}}
    return result, report


# ---------------------------------------------------------------- drift

def _ds_kind(token):
    data = token.get('data') if isinstance(token.get('data'), dict) else {}
    kind = data.get('$type') or data.get('resolvedType') or data.get('type')
    if kind in ('color', 'COLOR'):
        return 'color'
    if kind in ('dimension', 'FLOAT', 'number'):
        return 'dimension'
    return None


def ds_tokens(registry, rem_base):
    """DS color and dimension tokens with every concrete value they take in any mode."""
    tokens = [row for row in registry.get('assets', {}).get('tokens', []) if isinstance(row, dict)]
    by_id = {row.get('id'): row for row in tokens}
    extra = {}
    for mode in registry.get('assets', {}).get('modes', []):
        data = mode.get('data') if isinstance(mode, dict) else None
        if isinstance(data, dict) and isinstance(data.get('tokens'), dict):
            for identifier, token_data in data['tokens'].items():
                extra.setdefault(identifier, []).append({'id': identifier, 'data': token_data})
    result = []
    for row in tokens:
        declared = _ds_kind(row)
        raw = _token_values(row, by_id)
        for variant in extra.get(row.get('id'), []):
            raw.extend(_token_values(variant, by_id))
        colors = [color for color in (_token_color(value) for value in raw) if color]
        lengths = []
        if declared != 'color':
            unitless = declared == 'dimension'
            lengths = [px for px in (_length_px(value, rem_base, unitless) for value in raw) if px is not None]
        if colors and declared in (None, 'color'):
            kind, values = 'color', sorted(set(colors))
        elif lengths and declared in (None, 'dimension') and not re.search(r'opacity|weight|z-?index|line-?height',
                                                                              str(row.get('id')), re.I):
            kind, values = 'dimension', sorted(set(lengths))
        else:
            continue
        result.append({'id': row['id'], 'name': row.get('name', row['id']), 'kind': kind, 'values': values,
                       'keys': {name_key(str(row['id'])), name_key(str(row.get('name', '')))} - {''}})
    return result


def _code_values(token, rem_base):
    raw = [token['value']] + list((token.get('modes') or {}).values())
    if token['type'] == 'color':
        return [value for value in (normalize_color(item) for item in raw) if value]
    return [value for value in (dimension_px(item, rem_base) for item in raw) if value is not None]


def _shown(kind, values):
    return [value if kind == 'color' else _format_number(value) + 'px' for value in values]


def drift(index, registry, rem_base=16.0):
    """Compare indexed code tokens with registry tokens. Read-only."""
    ds = ds_tokens(registry, rem_base)
    by_key = {}
    for row in ds:
        for key in row['keys']:
            by_key.setdefault((row['kind'], key), []).append(row)
    findings = {'valueMismatch': [], 'nameDiffers': [], 'codeOnly': [], 'dsUnused': []}
    used, matched, compared, aliases = set(), 0, 0, 0
    code_kinds = set()
    for token in index.get('tokens', []):
        kind = token.get('type')
        values = _code_values(token, rem_base)
        if kind not in ('color', 'dimension') or not values:
            continue
        if token.get('aliasOf'):
            aliases += 1  # follows another code token, which is compared on its own
            continue
        compared += 1
        code_kinds.add(kind)
        key = name_key(token['name'])
        base = {'code': token['id'], 'name': token['name'], 'file': token.get('file'), 'line': token.get('line'),
                'codeValues': _shown(kind, values)}
        named = by_key.get((kind, key), [])
        if named:
            used.update(row['id'] for row in named)
            pool = [value for row in named for value in row['values']]
            if all(any(_same(kind, value, other) for other in pool) for value in values):
                matched += 1
                continue
            findings['valueMismatch'].append(dict(base, ds=[row['id'] for row in named],
                                                  dsValues=_shown(kind, sorted(set(pool)))))
            continue
        same_value = [row for row in ds if row['kind'] == kind and
                      any(_same(kind, values[0], other) for other in row['values'])]
        if same_value:
            used.update(row['id'] for row in same_value)
            findings['nameDiffers'].append(dict(base, ds=[row['id'] for row in same_value][:5]))
        else:
            findings['codeOnly'].append(base)
    for row in ds:
        if row['kind'] in code_kinds and row['id'] not in used:
            findings['dsUnused'].append({'ds': row['id'], 'name': row['name'], 'dsValues': _shown(row['kind'], row['values'])})
    limitations = []
    for root in index.get('roots', []):
        limitations.extend(root['path'] + ': ' + note for note in root.get('limitations', []))
    if not ds:
        limitations.append('The registry has no color or dimension token with a readable value')
    if any(token.get('modes') for token in index.get('tokens', [])) and \
            not registry.get('assets', {}).get('modes'):
        limitations.append('Code has dark values but the registry has no modes; each code value is compared '
                           'with every value of the matched DS token')
    counts = {key: len(value) for key, value in findings.items()}
    return {
        'summary': {'codeTokens': compared, 'aliases': aliases, 'dsTokens': len(ds), 'matched': matched, **counts},
        'findings': {key: value[:REPORT_LIMIT] for key, value in findings.items()},
        'limitations': limitations,
        'notes': ['Names are matched after lower-casing, splitting camelCase and . - _ / separators and dropping '
                  'prefixes such as color or theme; values are matched with a 1/255 color and 0.01px tolerance.',
                  'nameDiffers and dsUnused are hints, not verdicts: the code index is partial. Confirm with the '
                  'user before renaming a token or treating one as unused.',
                  'Code tokens that only point to another code token (var(--x), @color/x) are counted under '
                  'aliases and not compared again.',
                  'dp, pt and sp are compared as px (1:1); rem uses spacing.remBase of design/conformance.json '
                  'or 16.'],
    }


def drift_text(result):
    summary = result['summary']
    lines = ['# DS and code drift', '',
             '%d code tokens compared with %d DS tokens: %d match, %d value mismatch, %d same value with another '
             'name, %d code only, %d DS tokens not seen in code.' % (
                 summary['codeTokens'], summary['dsTokens'], summary['matched'], summary['valueMismatch'],
                 summary['nameDiffers'], summary['codeOnly'], summary['dsUnused'])]
    titles = (('valueMismatch', 'Value mismatch'), ('nameDiffers', 'Same value, different name'),
              ('codeOnly', 'Code only'), ('dsUnused', 'DS tokens not seen in code'))
    for key, title in titles:
        rows = result['findings'][key]
        if not rows:
            continue
        lines += ['', '## ' + title, '']
        for row in rows:
            if key == 'dsUnused':
                lines.append('- `%s` %s' % (row['ds'], ', '.join(row['dsValues'])))
                continue
            where = (row['file'] + (':' + str(row['line']) if row.get('line') else '')) if row.get('file') else ''
            text = '- `%s` %s (%s)' % (row['name'], ', '.join(row['codeValues']), where)
            if key == 'valueMismatch':
                text += ' vs DS `%s` %s' % (', '.join(row['ds']), ', '.join(row['dsValues']))
            elif key == 'nameDiffers':
                text += ' = DS `%s`' % ', '.join(row['ds'])
            lines.append(text)
    if result['limitations']:
        lines += ['', '## Limitations', ''] + ['- ' + note for note in result['limitations']]
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- CLI

def _roots_from_args(args, index):
    if not args.root:
        if args.platform or args.include or args.exclude:
            raise CodeIndexError('--platform, --include and --exclude go with --root')
        if not index['roots']:
            raise CodeIndexError('No stored roots; give --root PATH --platform web|ios|android')
        return [(row['path'], row['platform'], row.get('include', []), row.get('exclude', [])) for row in index['roots']]
    if not args.platform or len(args.platform) != len(args.root):
        raise CodeIndexError('Give one --platform for each --root, in the same order')
    return [(root, platform, args.include or [], args.exclude or []) for root, platform in zip(args.root, args.platform)]


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    index_cmd = sub.add_parser('index', help='Scan code roots for tokens and compare with design/code-index.json')
    index_cmd.add_argument('--project', required=True)
    index_cmd.add_argument('--root', action='append', help='project-relative code directory; repeat for more')
    index_cmd.add_argument('--platform', action='append', choices=PLATFORMS, help='platform of each --root, in order')
    index_cmd.add_argument('--include', action='append', help='project-relative glob to keep (for the given roots)')
    index_cmd.add_argument('--exclude', action='append', help='project-relative glob to skip (for the given roots)')
    index_cmd.add_argument('--write', action='store_true', help='write design/code-index.json (default: report only)')
    drift_cmd = sub.add_parser('drift', help='Compare design/code-index.json with the DS source registry')
    drift_cmd.add_argument('--project', required=True)
    drift_cmd.add_argument('--registry', help='source registry (default: PROJECT/design/sources.json)')
    drift_cmd.add_argument('--config', help='conformance config for spacing.remBase '
                                            '(default: PROJECT/design/conformance.json if present)')
    drift_cmd.add_argument('--format', choices=('json', 'text'), default='json')
    validate = sub.add_parser('validate', help='Check design/code-index.json')
    validate.add_argument('--project', required=True)
    args = parser.parse_args(argv)
    try:
        project = Path(os.path.abspath(args.project))
        if not (project / 'design').is_dir() or (project / 'design').is_symlink():
            raise CodeIndexError('Project has no design directory; run init first')
        if args.command == 'validate':
            from kkdesign_project import validate_code_index
            errors = validate_code_index(project)
            print(json.dumps({'status': 'fail' if errors else 'pass', 'errors': errors}, ensure_ascii=False, indent=2))
            return int(bool(errors))
        if args.command == 'drift':
            index = load_index(project, required=True)
            registry = load_registry(args.registry or project / 'design/sources.json')
            config_path = args.config or (project / 'design/conformance.json')
            config = load_config(config_path if Path(config_path).is_file() or args.config else None)
            result = drift(index, registry, config['remBase'])
            if args.format == 'text':
                sys.stdout.write(drift_text(result))
            else:
                print(json.dumps({'status': 'pass', 'index': INDEX_PATH, **result}, ensure_ascii=False, indent=2))
            return 0
        current = load_index(project)
        result, report = build_index(project, current, _roots_from_args(args, current))
        if args.write:
            atomic_write_bytes(project / INDEX_PATH, json_bytes(result))
        print(json.dumps({'status': 'written' if args.write else 'preview', 'index': INDEX_PATH, **report},
                         ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, UnicodeError, ConformError) as exc:
        print(json.dumps({'status': 'fail', 'errors': [str(exc)]}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
