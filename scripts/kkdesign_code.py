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
``drift`` compares the index with the registry, mode by mode, and prints a report; with
``--html`` it also rebuilds ``design/code-drift.html``, the comparison table.
``decide`` records which side the user says wins for one drifting token in
``design/drift-decisions.json`` (with ``--write``). Nothing here edits code or the DS.
``validate`` checks the index and the decisions.
"""

import argparse
from datetime import date
import fnmatch
import hashlib
import html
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
DECISIONS_PATH = 'design/drift-decisions.json'
HTML_PATH = 'design/code-drift.html'
SCHEMA_VERSION = '1.0.0'
DECISIONS_SCHEMA_VERSION = '1.0.0'
CHOICES = ('code', 'ds', 'intentional')
STATES = ('open', 'decided', 'stale', 'resolved', 'gone')
DECISION_FIELDS = ('code', 'ds', 'mode', 'choice', 'codeValues', 'dsValues', 'reason', 'decidedAt')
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


def mode_label(name):
    """Common mode label for code and DS modes: 'default', 'dark', or the lower-cased name."""
    text = ' '.join(str(name or '').lower().split())
    if _DARK.search(text):
        return 'dark'
    if not text or re.search(r'(?<![a-z])(light|default|base)(?![a-z])', text):
        return 'default'
    return text


def _registry_modes(registry):
    """Figma mode names by mode id, and per-mode token overrides (resolver modifier contexts)."""
    names, overrides = {}, {}
    for mode in registry.get('assets', {}).get('modes', []):
        if not isinstance(mode, dict):
            continue
        data = mode.get('data') if isinstance(mode.get('data'), dict) else {}
        if isinstance(data.get('modeId'), str):
            names[data['modeId']] = mode.get('name') or data['modeId']
        if isinstance(data.get('tokens'), dict):
            label = mode_label(data.get('context') or mode.get('name') or mode.get('id'))
            for identifier, token_data in data['tokens'].items():
                overrides.setdefault(identifier, []).append((label, token_data))
    return names, overrides


def _raw_by_mode(row, by_id, mode_names, overrides):
    """Raw values of a DS token by mode label, following aliases."""
    data = row.get('data') if isinstance(row.get('data'), dict) else {}
    raw = {}

    def add(label, value):
        raw.setdefault(label, []).extend(_token_values({'data': {'$value': value}}, by_id, (row.get('id'),)))

    for key in ('$value', 'resolvedValue'):
        if key in data:
            add('default', data[key])
    by_mode = data.get('valuesByMode')
    if isinstance(by_mode, dict):
        for mode_id, value in by_mode.items():
            add('default' if len(by_mode) == 1 else mode_label(mode_names.get(mode_id, mode_id)), value)
    for label, token_data in overrides.get(row.get('id'), []):
        raw.setdefault(label, []).extend(_token_values({'id': row.get('id'), 'data': token_data}, by_id))
    return raw


def ds_tokens(registry, rem_base):
    """DS color and dimension tokens with their values by mode and every value they take in any mode."""
    tokens = [row for row in registry.get('assets', {}).get('tokens', []) if isinstance(row, dict)]
    by_id = {row.get('id'): row for row in tokens}
    mode_names, overrides = _registry_modes(registry)
    result = []
    for row in tokens:
        declared = _ds_kind(row)
        raw = _raw_by_mode(row, by_id, mode_names, overrides)
        colors = {label: sorted(set(c for c in (_token_color(v) for v in values) if c)) for label, values in raw.items()}
        lengths = {}
        if declared != 'color':
            unitless = declared == 'dimension'
            lengths = {label: sorted(set(px for px in (_length_px(v, rem_base, unitless) for v in values) if px is not None))
                       for label, values in raw.items()}
        if any(colors.values()) and declared in (None, 'color'):
            kind, by_mode = 'color', colors
        elif any(lengths.values()) and declared in (None, 'dimension') and not re.search(
                r'opacity|weight|z-?index|line-?height', str(row.get('id')), re.I):
            kind, by_mode = 'dimension', lengths
        else:
            continue
        by_mode = {label: values for label, values in by_mode.items() if values}
        values = sorted(set(value for values in by_mode.values() for value in values))
        result.append({'id': row['id'], 'name': row.get('name', row['id']), 'kind': kind, 'values': values,
                       'byMode': by_mode,
                       'keys': {name_key(str(row['id'])), name_key(str(row.get('name', '')))} - {''}})
    return result


def _code_values(token, rem_base):
    raw = [token['value']] + list((token.get('modes') or {}).values())
    if token['type'] == 'color':
        return [value for value in (normalize_color(item) for item in raw) if value]
    return [value for value in (dimension_px(item, rem_base) for item in raw) if value is not None]


def _code_by_mode(token, rem_base):
    """Normalized code values by mode label, default first."""
    pairs = [(token.get('onlyMode', 'default'), token['value'])] + sorted((token.get('modes') or {}).items())
    result = []
    for mode, raw in pairs:
        value = normalize_color(raw) if token['type'] == 'color' else dimension_px(raw, rem_base)
        if value is not None:
            result.append((mode_label(mode), value))
    return result


def _shown(kind, values):
    return [value if kind == 'color' else _format_number(value) + 'px' for value in values]


def _lab(color):
    """CIE L*a*b* (D65) of a #rrggbb[aa] color; alpha is ignored."""
    def linear(channel):
        channel /= 255.0
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
    red, green, blue = (linear(part) for part in _channels(color)[:3])
    x = (0.4124 * red + 0.3576 * green + 0.1805 * blue) / 0.95047
    y = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    z = (0.0193 * red + 0.1192 * green + 0.9505 * blue) / 1.08883

    def f(t):
        return t ** (1.0 / 3) if t > 216.0 / 24389 else (24389.0 / 27 * t + 16) / 116
    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(first, second):
    """CIE76 color difference."""
    return sum((a - b) ** 2 for a, b in zip(_lab(first), _lab(second))) ** 0.5


def describe_delta(kind, code_value, ds_values):
    """Difference between a code value and the closest DS value, in words."""
    if not ds_values:
        return None
    if kind == 'color':
        closest = min(ds_values, key=lambda value: delta_e(code_value, value))
        distance = delta_e(code_value, closest)
        level = 'barely visible' if distance < 2 else ('visible' if distance <= 10 else 'clearly different')
        text = 'ΔE %.1f (%s)' % (distance, level)
        alpha_code, alpha_ds = _channels(code_value)[3], _channels(closest)[3]
        if abs(alpha_code - alpha_ds) > COLOR_TOLERANCE:
            text += ', alpha %d%% vs %d%%' % (round(alpha_code / 2.55), round(alpha_ds / 2.55))
        return text
    closest = min(ds_values, key=lambda value: abs(code_value - value))
    return '%+gpx' % round(code_value - closest, 4)


def _compare_modes(kind, code_modes, named, ds_labels):
    """Pair each code mode with the matched DS tokens' values in the same mode."""
    rows = []
    for mode, value in code_modes:
        pool, note = [], None
        for row in named:
            if mode in row['byMode']:
                pool.extend(row['byMode'][mode])
            elif mode in ds_labels:  # mode exists in the DS; this token keeps its default there
                pool.extend(row['byMode'].get('default') or row['values'])
            else:
                pool.extend(row['values'])
                note = 'The DS has no %s mode; compared with every DS value' % mode
        pool = sorted(set(pool))
        match = any(_same(kind, value, other) for other in pool)
        entry = {'mode': mode, 'code': _shown(kind, [value])[0], 'ds': _shown(kind, pool), 'match': match,
                 'delta': None if match else describe_delta(kind, value, pool)}
        if note:
            entry['note'] = note
        rows.append(entry)
    return rows


def drift(index, registry, rem_base=16.0, decisions=None):
    """Compare indexed code tokens with registry tokens. Read-only.

    With ``decisions`` (the drift-decisions document), each finding carries the user's
    recorded choice and its state: open, decided, stale, resolved or gone.
    """
    ds = ds_tokens(registry, rem_base)
    ds_labels = {label for row in ds for label in row['byMode']}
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
        base = {'code': token['id'], 'name': token['name'], 'type': kind, 'file': token.get('file'),
                'line': token.get('line'), 'codeValues': _shown(kind, values)}
        named = by_key.get((kind, key), [])
        if named:
            used.update(row['id'] for row in named)
            by_mode = _compare_modes(kind, _code_by_mode(token, rem_base), named, ds_labels)
            if all(row['match'] for row in by_mode):
                matched += 1
                continue
            pool = [value for row in named for value in row['values']]
            findings['valueMismatch'].append(dict(base, ds=[row['id'] for row in named],
                                                  dsValues=_shown(kind, sorted(set(pool))), byMode=by_mode))
            continue
        same_value = [row for row in ds if row['kind'] == kind and
                      any(_same(kind, values[0], other) for other in row['values'])]
        if same_value:
            used.update(row['id'] for row in same_value)
            findings['nameDiffers'].append(dict(base, ds=[row['id'] for row in same_value][:5],
                                                dsValues=_shown(kind, sorted(set(
                                                    v for row in same_value[:5] for v in row['values'])))))
        else:
            findings['codeOnly'].append(base)
    for row in ds:
        if row['kind'] in code_kinds and row['id'] not in used:
            findings['dsUnused'].append({'ds': row['id'], 'name': row['name'], 'type': row['kind'],
                                         'dsValues': _shown(row['kind'], row['values'])})
    limitations = []
    for root in index.get('roots', []):
        limitations.extend(root['path'] + ': ' + note for note in root.get('limitations', []))
    if not ds:
        limitations.append('The registry has no color or dimension token with a readable value')
    if any(token.get('modes') for token in index.get('tokens', [])) and not (ds_labels - {'default'}):
        limitations.append('Code has dark values but the registry has no modes; each code value is compared '
                           'with every value of the matched DS token')
    counts = {key: len(value) for key, value in findings.items()}
    result = {
        'summary': {'codeTokens': compared, 'aliases': aliases, 'dsTokens': len(ds), 'matched': matched, **counts},
        'findings': findings,
        'limitations': limitations,
        'notes': ['Names are matched after lower-casing, splitting camelCase and . - _ / separators and dropping '
                  'prefixes such as color or theme; values are matched with a 1/255 color and 0.01px tolerance.',
                  'Each code mode is compared with the same DS mode (byMode); a DS without that mode is compared '
                  'with every value of the token.',
                  'nameDiffers and dsUnused are hints, not verdicts: the code index is partial. Confirm with the '
                  'user before renaming a token or treating one as unused.',
                  'Code tokens that only point to another code token (var(--x), @color/x) are counted under '
                  'aliases and not compared again.',
                  'dp, pt and sp are compared as px (1:1); rem uses spacing.remBase of design/conformance.json '
                  'or 16.'],
    }
    apply_decisions(result, index, ds, decisions or empty_decisions())
    result['findings'] = {key: value[:REPORT_LIMIT] for key, value in findings.items()}
    return result


# ---------------------------------------------------------------- decisions

def empty_decisions():
    return {'$schema': 'schemas/drift-decisions.schema.json', 'kind': 'drift-decisions',
            'schemaVersion': DECISIONS_SCHEMA_VERSION, 'decisions': []}


def validate_decisions(document):
    """Checks beyond the JSON schema: one decision per code token, DS token and mode."""
    if not isinstance(document, dict) or document.get('kind') != 'drift-decisions':
        return ['drift decisions must be an object with kind drift-decisions']
    if not isinstance(document.get('decisions'), list):
        return ['decisions must be an array']
    errors, seen = [], set()
    for row in document['decisions']:
        if not isinstance(row, dict) or not isinstance(row.get('code'), str):
            errors.append('decisions entries need a string code')
            continue
        key = (row['code'], row.get('ds'), row.get('mode'))
        if key in seen:
            errors.append('duplicate decision for %s / %s / %s' % key)
        seen.add(key)
        if row.get('choice') not in CHOICES:
            errors.append('decision for %s has choice %r; use one of %s' % (row['code'], row.get('choice'),
                                                                           ', '.join(CHOICES)))
        if row.get('choice') == 'intentional' and not str(row.get('reason') or '').strip():
            errors.append('decision for %s is intentional and needs a reason' % row['code'])
    return errors


def load_decisions(project):
    path = Path(project) / DECISIONS_PATH
    if path.is_symlink():
        raise CodeIndexError(DECISIONS_PATH + ' must not be a symlink')
    if not path.exists():
        return empty_decisions()
    try:
        document = json.loads(path.read_text(encoding='utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CodeIndexError('Invalid ' + DECISIONS_PATH + ': ' + str(exc)) from exc
    errors = validate_decisions(document)
    if errors:
        raise CodeIndexError(DECISIONS_PATH + ' is invalid: ' + '; '.join(errors))
    return document


def _items(findings):
    """Decidable items: one per mismatched mode of a valueMismatch, one per nameDiffers or codeOnly row."""
    for row in findings['valueMismatch']:
        for entry in row['byMode']:
            if not entry['match']:
                yield row, entry, entry['mode'], [entry['code']], entry['ds']
    for kind in ('nameDiffers', 'codeOnly'):
        for row in findings[kind]:
            yield row, None, 'all', row['codeValues'], row.get('dsValues', [])


def _find_decision(decisions, row, mode):
    candidates = row.get('ds') or [None]
    for wanted in (mode, 'all'):
        for ds_id in candidates:
            for decision in decisions:
                if decision['code'] == row['code'] and decision.get('ds') == ds_id and decision['mode'] == wanted:
                    return decision
    return None


def apply_decisions(result, index, ds, document):
    """Attach the user's choices and their state to the findings; list the past ones apart."""
    decisions = document.get('decisions', [])
    used = set()
    counts = {state: 0 for state in STATES}
    for row, entry, mode, code_values, ds_values in _items(result['findings']):
        decision = _find_decision(decisions, row, mode)
        if decision is None:
            state = 'open'
        else:
            used.add(id(decision))
            if decision['mode'] == 'all' and entry is not None:
                same = decision['codeValues'] == row['codeValues'] and decision['dsValues'] == row['dsValues']
            else:
                same = decision['codeValues'] == code_values and decision['dsValues'] == ds_values
            state = 'decided' if same else 'stale'
        counts[state] += 1
        target = entry if entry is not None else row
        target['state'] = state
        if decision is not None:
            target['decision'] = {key: decision[key] for key in DECISION_FIELDS if key in decision}
    for row in result['findings']['valueMismatch']:
        states = [entry['state'] for entry in row['byMode'] if 'state' in entry]
        row['state'] = next(state for state in ('stale', 'open', 'decided') if state in states)
    code_ids = {token['id'] for token in index.get('tokens', [])}
    ds_ids = {row['id'] for row in ds}
    past = []
    for decision in decisions:
        if id(decision) in used:
            continue
        gone = decision['code'] not in code_ids or (decision.get('ds') and decision['ds'] not in ds_ids)
        state = 'gone' if gone else 'resolved'
        counts[state] += 1
        past.append(dict(decision, state=state))
    result['decisions'] = past
    result['summary']['states'] = counts


def _decidable(result, code_id, ds_id, mode):
    """The finding row and the values a new decision snapshots; raises when nothing drifts there."""
    rows = [row for kind in ('valueMismatch', 'nameDiffers', 'codeOnly') for row in result['findings'][kind]
            if row['code'] == code_id]
    if not rows:
        raise CodeIndexError('No drift is reported for code token %s; only a drifting token can be decided '
                             '(run drift to see the ids)' % code_id)
    row = rows[0]
    candidates = row.get('ds') or []
    if ds_id is None:
        if len(candidates) > 1:
            raise CodeIndexError('Code token %s matches several DS tokens (%s); give --ds'
                                 % (code_id, ', '.join(candidates)))
        ds_id = candidates[0] if candidates else None
    elif ds_id not in candidates:
        raise CodeIndexError('DS token %s is not compared with %s in the drift report; use one of: %s'
                             % (ds_id, code_id, ', '.join(candidates) or 'none (code only)'))
    if mode == 'all':
        return row, ds_id, row['codeValues'], row.get('dsValues', [])
    entries = [entry for entry in row.get('byMode', []) if entry['mode'] == mode and not entry['match']]
    if not entries:
        raise CodeIndexError('Code token %s has no drift in mode %s' % (code_id, mode))
    return row, ds_id, [entries[0]['code']], entries[0]['ds']


def decide(document, result, code_id, ds_id=None, mode='all', choice=None, reason=None, clear=False):
    """Return a new decisions document with one choice recorded or cleared, and a change summary."""
    mode = mode_label(mode) if mode != 'all' else 'all'
    decisions = [dict(row) for row in document.get('decisions', [])]
    if clear:
        kept = [row for row in decisions if not (row['code'] == code_id and row['mode'] == mode and
                                                 (ds_id is None or row.get('ds') == ds_id))]
        if len(kept) == len(decisions):
            raise CodeIndexError('No recorded decision for %s%s in mode %s'
                                 % (code_id, ' / ' + ds_id if ds_id else '', mode))
        removed = [row for row in decisions if row not in kept]
        return dict(document, decisions=kept), {'removed': removed}
    if choice not in CHOICES:
        raise CodeIndexError('--choice must be one of ' + ', '.join(CHOICES))
    reason = ' '.join(str(reason or '').split())
    if choice == 'intentional' and not reason:
        raise CodeIndexError('An intentional difference needs --reason')
    row, ds_id, code_values, ds_values = _decidable(result, code_id, ds_id, mode)
    record = {'code': code_id, 'ds': ds_id, 'mode': mode, 'choice': choice, 'codeValues': code_values,
              'dsValues': ds_values, 'decidedAt': _today()}
    if reason:
        record['reason'] = reason
    replaced = [r for r in decisions if r['code'] == code_id and r.get('ds') == ds_id and
                (r['mode'] == mode or mode == 'all')]
    decisions = [r for r in decisions if r not in replaced] + [record]
    decisions.sort(key=lambda r: (r['code'], r.get('ds') or '', r['mode']))
    out = dict(empty_decisions(), **{k: v for k, v in document.items() if k not in ('decisions',)})
    out['decisions'] = decisions
    return out, {'recorded': record, 'replaced': replaced}


def read_decisions_file(path):
    """Read and check a drift-decisions document from any path (for --import)."""
    try:
        document = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CodeIndexError('Cannot read ' + str(path) + ': ' + str(exc)) from exc
    from kkdesign_core import schema_errors
    errors = schema_errors(document, ROOT / 'schemas/drift-decisions.schema.json') + validate_decisions(document)
    if errors:
        raise CodeIndexError(str(path) + ' is not a valid drift decisions file: ' + '; '.join(errors[:5]))
    return document


def import_decisions(document, incoming):
    """Merge every choice of ``incoming`` into ``document``; the same code, DS and mode is replaced.

    A token missing from ``incoming`` is kept, so choices recorded since the page was built survive.
    """
    decisions = [dict(row) for row in document.get('decisions', [])]
    keys = {(row['code'], row.get('ds'), row['mode']) for row in incoming['decisions']}
    kept = [row for row in decisions if (row['code'], row.get('ds'), row['mode']) not in keys]
    old = {(row['code'], row.get('ds'), row['mode']): row for row in decisions}
    added, changed = [], []
    for row in incoming['decisions']:
        key = (row['code'], row.get('ds'), row['mode'])
        if key not in old:
            added.append(row)
        elif old[key] != row:
            changed.append(row)
    merged = sorted(kept + [dict(row) for row in incoming['decisions']],
                    key=lambda r: (r['code'], r.get('ds') or '', r['mode']))
    out = dict(empty_decisions(), **{k: v for k, v in document.items() if k != 'decisions'})
    out['decisions'] = merged
    return out, {'added': added, 'changed': changed, 'unchanged': len(incoming['decisions']) - len(added) - len(changed)}


# ---------------------------------------------------------------- reports

STATE_TITLES = {'stale': 'Re-confirm', 'open': 'Not decided', 'decided': 'Decided', 'resolved': 'Resolved',
                'gone': 'Token gone', 'match': 'Match'}
CHOICE_TITLES = {'code': 'Code wins', 'ds': 'DS wins', 'intentional': 'Intentional difference'}


def drift_text(result):
    summary = result['summary']
    lines = ['# DS and code drift', '',
             '%d code tokens compared with %d DS tokens: %d match, %d value mismatch, %d same value with another '
             'name, %d code only, %d DS tokens not seen in code.' % (
                 summary['codeTokens'], summary['dsTokens'], summary['matched'], summary['valueMismatch'],
                 summary['nameDiffers'], summary['codeOnly'], summary['dsUnused'])]
    states = summary.get('states', {})
    if any(states.values()):
        lines.append('Choices: ' + ', '.join('%d %s' % (states[key], STATE_TITLES[key].lower())
                                             for key in STATES if states.get(key)) + '.')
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
                text += ' vs DS `%s`' % ', '.join(row['ds'])
                parts = []
                for entry in row['byMode']:
                    if entry['match']:
                        continue
                    part = '%s: %s vs %s, %s, %s' % (entry['mode'], entry['code'], ', '.join(entry['ds']),
                                                     entry['delta'], STATE_TITLES[entry['state']].lower())
                    if entry.get('decision'):
                        part += ' (' + CHOICE_TITLES[entry['decision']['choice']].lower() + ')'
                    parts.append(part)
                text += ' [' + '; '.join(parts) + ']'
            else:
                if key == 'nameDiffers':
                    text += ' = DS `%s`' % ', '.join(row['ds'])
                text += ', ' + STATE_TITLES[row['state']].lower()
                if row.get('decision'):
                    text += ' (' + CHOICE_TITLES[row['decision']['choice']].lower() + ')'
            lines.append(text)
    if result.get('decisions'):
        lines += ['', '## Past choices', '']
        for row in result['decisions']:
            lines.append('- `%s`%s %s: %s' % (row['code'], ' / `%s`' % row['ds'] if row.get('ds') else '',
                                              CHOICE_TITLES[row['choice']].lower(), STATE_TITLES[row['state']].lower()))
    if result['limitations']:
        lines += ['', '## Limitations', ''] + ['- ' + note for note in result['limitations']]
    return '\n'.join(lines) + '\n'


_HTML_STYLE = """
:root{color-scheme:light;--ink:#1d2433;--muted:#5b6475;--line:#dfe3ea;--bg:#f6f7f9;--card:#fff}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
main{max-width:1280px;margin:0 auto;padding:32px 24px 64px}h1{font-size:24px;margin:0 0 4px}h2{font-size:17px;margin:36px 0 6px}
p.lead,p.meta,p.hint{color:var(--muted);margin:4px 0}.counts{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0 0;padding:0;list-style:none}
.counts li{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 12px}.counts b{font-size:18px;display:block}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;margin-top:10px}
th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}th{font-size:12px;color:var(--muted);font-weight:600;background:#fafbfc}
tr:last-child td{border-bottom:0}code{font:12px/1.4 ui-monospace,SFMono-Regular,Menlo,monospace;word-break:break-all}
.where{color:var(--muted);font-size:12px}.val code{white-space:nowrap;word-break:normal}.val{display:flex;align-items:center;gap:6px;margin:2px 0}
.sw{width:22px;height:22px;border-radius:5px;border:1px solid rgba(0,0,0,.18);flex:none;background-image:linear-gradient(45deg,#ccc 25%,transparent 25%,transparent 75%,#ccc 75%),linear-gradient(45deg,#ccc 25%,transparent 25%,transparent 75%,#ccc 75%);background-size:8px 8px;background-position:0 0,4px 4px;position:relative;overflow:hidden}
.sw i{position:absolute;inset:0}.badge{display:inline-block;border-radius:999px;padding:2px 9px;font-size:12px;font-weight:600;white-space:nowrap}
.s-stale{background:#fde7d9;color:#8a3200}.s-open{background:#eef0f4;color:#384152}.s-decided{background:#dcf3e5;color:#0d5a2c}
.s-resolved{background:#dbeafe;color:#163f8a}.s-gone{background:#ececec;color:#555}
.choice{font-weight:600}.why{color:var(--muted);font-size:12px;margin-top:2px}.empty{color:var(--muted);font-style:italic}
footer{margin-top:40px;color:var(--muted);font-size:12px}
.bar{position:sticky;top:0;z-index:2;display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:16px 0 0;padding:10px 12px;background:var(--card);border:1px solid var(--line);border-radius:8px}
.bar button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid #9aa3b2;background:#fff;cursor:pointer}
.bar #kk-save{background:#1d4ed8;border-color:#1d4ed8;color:#fff}.bar button:disabled{opacity:.45;cursor:default}
.bar .why{flex-basis:100%}.pick{margin-top:6px;display:flex;flex-direction:column;gap:4px}
.pick select,.pick input{font:inherit;font-size:12px;padding:3px 5px;border:1px solid var(--line);border-radius:5px;max-width:220px}
.kk-note{font-size:12px;color:#8a3200}.kk-note.bad{color:#b42318;font-weight:600}tr.unsaved td{background:#fffbea}
"""
_STATE_ORDER = {'stale': 0, 'open': 1, 'decided': 2}


def _esc(value):
    return html.escape('' if value is None else str(value), quote=True)


def _value_html(kind, value):
    if kind == 'color':
        color = normalize_color(value)
        swatch = '<span class="sw"><i style="background:%s"></i></span>' % color if color else ''
        return '<div class="val">%s<code>%s</code></div>' % (swatch, _esc(value))
    return '<div class="val"><code>%s</code></div>' % _esc(value)


def _badge(state):
    return '<span class="badge s-%s">%s</span>' % (state, _esc(STATE_TITLES[state]))


def _choice_html(decision, state=None):
    if not decision:
        return '<span class="empty">Not chosen yet</span>'
    text = '<div class="choice">%s</div><div class="why">%s%s</div>' % (
        _esc(CHOICE_TITLES[decision['choice']]),
        _esc('All modes' if decision['mode'] == 'all' else 'Mode ' + decision['mode']) + ', ' + _esc(decision['decidedAt']),
        ('. ' + _esc(decision['reason'])) if decision.get('reason') else '')
    if state == 'stale':
        text += '<div class="why">When chosen: code %s, DS %s</div>' % (
            _esc(', '.join(decision['codeValues'])), _esc(', '.join(decision['dsValues']) or 'none'))
    return text


def _design_html(kind, ds_ids, code_values, decision, state):
    """What new designs use, and why that may differ from the shipped app."""
    if not ds_ids:
        uses = 'No DS token has this value. Designs use the closest DS token, not this value.'
    else:
        uses = 'Designs use DS <code>%s</code>.' % _esc(', '.join(ds_ids))
    if state == 'stale':
        todo = 'A value changed since the choice was made. Confirm the choice again.'
    elif not decision:
        todo = 'Choose which side wins.'
    elif decision['choice'] == 'code':
        todo = 'The app ships %s on purpose (code wins). To do: update the DS.' % _esc(', '.join(code_values))
    elif decision['choice'] == 'ds':
        todo = 'To do: change the code to the DS value.'
    else:
        todo = 'Kept different on purpose. Nothing to do.'
    return '<div>%s</div><div class="why kk-todo">%s</div>' % (uses, todo)


def _where(row):
    if not row.get('file'):
        return ''
    return '<div class="where">%s%s</div>' % (_esc(row['file']), _esc(':' + str(row['line'])) if row.get('line') else '')


def _picker(items, row, mode, code_values, ds_values, state, decision):
    """Choice controls for one decidable row; registers the row's data for the page script."""
    options = list(row.get('ds') or [])
    ds_id = decision.get('ds') if decision and decision.get('ds') in options else (options[0] if options else None)
    key = '%s|%s|%s' % (row['code'], ds_id or '', mode)
    items.append({'key': key, 'code': row['code'], 'ds': ds_id, 'dsOptions': options, 'mode': mode,
                  'codeValues': code_values, 'dsValues': ds_values, 'state': state,
                  'choice': decision['choice'] if decision else '', 'reason': (decision or {}).get('reason', '')})
    choice = decision['choice'] if decision else ''
    html_options = ''.join('<option value="%s"%s>%s</option>' % (value, ' selected' if value == choice else '', _esc(label))
                           for value, label in (('', 'Not chosen'),) + tuple(CHOICE_TITLES.items()))
    ds_select = ''
    if len(options) > 1:
        ds_select = '<select class="kk-ds" aria-label="DS token">%s</select>' % ''.join(
            '<option value="%s"%s>%s</option>' % (_esc(value), ' selected' if value == ds_id else '', _esc(value))
            for value in options)
    return ('<div class="pick" data-key="%s"><select class="kk-choice" aria-label="Choice for %s">%s</select>%s'
            '<input class="kk-reason" type="text" maxlength="300" placeholder="Reason (needed for intentional)" '
            'aria-label="Reason" value="%s"><div class="kk-note"></div>%s</div>') % (
        _esc(key), _esc(row['name']), html_options, ds_select, _esc((decision or {}).get('reason', '')),
        _choice_meta(decision, state))


def _choice_meta(decision, state):
    """Date, reason and old values of a recorded choice, shown above the picker."""
    if not decision:
        return '<div class="why kk-meta"></div>'
    text = _esc('All modes' if decision['mode'] == 'all' else 'Mode ' + decision['mode']) + ', ' + \
        _esc(decision['decidedAt'])
    if decision.get('reason'):
        text += '. ' + _esc(decision['reason'])
    if state == 'stale':
        text += '. When chosen: code %s, DS %s' % (_esc(', '.join(decision['codeValues'])),
                                                   _esc(', '.join(decision['dsValues']) or 'none'))
    return '<div class="why kk-meta">%s</div>' % text


def _json_for_script(value):
    """JSON safe inside a <script type="application/json"> element."""
    return json.dumps(value, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


_HTML_SCRIPT = r"""
(function () {
  'use strict';
  var data = JSON.parse(document.getElementById('kk-data').textContent);
  var items = {};
  data.items.forEach(function (item) { items[item.key] = item; });
  var storeKey = 'kkdesign-drift:' + location.pathname;
  var pending = {};
  try { pending = JSON.parse(localStorage.getItem(storeKey) || '{}') || {}; } catch (e) { pending = {}; }
  var bar = document.getElementById('kk-bar');
  var statusEl = document.getElementById('kk-status');
  var saveButton = document.getElementById('kk-save');
  var downloadButton = document.getElementById('kk-download');
  var copyButton = document.getElementById('kk-copy');
  var canWrite = typeof window.showOpenFilePicker === 'function';
  bar.hidden = false;
  if (!canWrite) {
    saveButton.hidden = true;
    document.getElementById('kk-nowrite').hidden = false;
  }

  function today() {
    var d = new Date();
    function two(n) { return (n < 10 ? '0' : '') + n; }
    return d.getFullYear() + '-' + two(d.getMonth() + 1) + '-' + two(d.getDate());
  }
  function persist() {
    try { localStorage.setItem(storeKey, JSON.stringify(pending)); } catch (e) { /* private mode */ }
  }
  function errors() {
    return Object.keys(pending).filter(function (key) {
      return pending[key].choice === 'intentional' && !pending[key].reason.trim();
    });
  }
  function refresh() {
    var count = Object.keys(pending).length;
    var bad = errors();
    document.querySelectorAll('.pick').forEach(function (box) {
      var key = box.getAttribute('data-key');
      var note = box.querySelector('.kk-note');
      var row = box.closest('tr');
      row.classList.toggle('unsaved', !!pending[key]);
      note.textContent = bad.indexOf(key) >= 0 ? 'Intentional needs a reason.' : (pending[key] ? 'Not saved yet' : '');
      note.classList.toggle('bad', bad.indexOf(key) >= 0);
    });
    saveButton.disabled = downloadButton.disabled = copyButton.disabled = !count || bad.length > 0;
    if (!count) { statusEl.textContent = 'Pick a choice on any row, then save.'; }
    else if (bad.length) { statusEl.textContent = 'Add a reason to each intentional difference.'; }
    else { statusEl.textContent = count + ' change' + (count > 1 ? 's' : '') + ' not saved.'; }
  }
  function readBox(box) {
    var item = items[box.getAttribute('data-key')];
    var dsSelect = box.querySelector('.kk-ds');
    return {choice: box.querySelector('.kk-choice').value, reason: box.querySelector('.kk-reason').value,
            ds: dsSelect ? dsSelect.value : item.ds};
  }
  function onChange(event) {
    var box = event.target.closest('.pick');
    var key = box.getAttribute('data-key');
    var item = items[key];
    var now = readBox(box);
    var same = now.choice === item.choice && now.reason.trim() === (item.reason || '') && now.ds === item.ds;
    if (same) { delete pending[key]; } else { pending[key] = now; }
    persist();
    refresh();
  }
  document.querySelectorAll('.pick').forEach(function (box) {
    var key = box.getAttribute('data-key');
    if (!items[key]) { return; }
    if (pending[key]) {
      box.querySelector('.kk-choice').value = pending[key].choice;
      box.querySelector('.kk-reason').value = pending[key].reason;
      var dsSelect = box.querySelector('.kk-ds');
      if (dsSelect && pending[key].ds) { dsSelect.value = pending[key].ds; }
    }
    box.addEventListener('change', onChange);
    box.addEventListener('input', onChange);
  });
  Object.keys(pending).forEach(function (key) { if (!items[key]) { delete pending[key]; } });

  function merged(document_) {
    var out = JSON.parse(JSON.stringify(document_ || {}));
    out.$schema = out.$schema || 'schemas/drift-decisions.schema.json';
    out.kind = 'drift-decisions';
    out.schemaVersion = out.schemaVersion || '1.0.0';
    var decisions = Array.isArray(out.decisions) ? out.decisions : [];
    Object.keys(pending).forEach(function (key) {
      var item = items[key];
      var change = pending[key];
      decisions = decisions.filter(function (row) {
        var sameToken = row.code === item.code && row.mode === item.mode;
        return !(sameToken && (row.ds === change.ds || row.ds === item.ds || item.dsOptions.length === 0));
      });
      if (!change.choice) { return; }
      var record = {code: item.code, ds: change.ds || null, mode: item.mode, choice: change.choice,
                    codeValues: item.codeValues, dsValues: item.dsValues, decidedAt: today()};
      var reason = change.reason.split(/\s+/).join(' ').trim();
      if (reason) { record.reason = reason; }
      decisions.push(record);
    });
    decisions.sort(function (a, b) {
      var left = [a.code, a.ds || '', a.mode], right = [b.code, b.ds || '', b.mode];
      for (var i = 0; i < 3; i++) { if (left[i] !== right[i]) { return left[i] < right[i] ? -1 : 1; } }
      return 0;
    });
    out.decisions = decisions;
    return {$schema: out.$schema, kind: out.kind, schemaVersion: out.schemaVersion, decisions: out.decisions};
  }
  function text(document_) {
    var doc = merged(document_);
    data.decisions = doc;  // later downloads and copies start from what was just saved
    return JSON.stringify(doc, null, 2) + '\n';
  }
  function markSaved(message) {
    Object.keys(pending).forEach(function (key) {
      var box = document.querySelector('.pick[data-key="' + CSS.escape(key) + '"]');
      var badge = box && box.closest('tr').querySelector('.badge');
      if (badge) {
        var chosen = pending[key].choice;
        badge.className = 'badge ' + (chosen ? 's-decided' : 's-open');
        badge.textContent = chosen ? 'Decided' : 'Not decided';
      }
      var todo = box && box.closest('tr').querySelector('.kk-todo');
      var meta = box && box.querySelector('.kk-meta');
      var item = items[key];
      var chosen_ = pending[key].choice;
      if (todo) {
        todo.textContent = !chosen_ ? 'Choose which side wins.' :
          chosen_ === 'code' ? 'The app ships ' + item.codeValues.join(', ') + ' on purpose (code wins). To do: update the DS.' :
          chosen_ === 'ds' ? 'To do: change the code to the DS value.' : 'Kept different on purpose. Nothing to do.';
      }
      if (meta) {
        var reason_ = pending[key].reason.split(/\s+/).join(' ').trim();
        meta.textContent = chosen_ ? (item.mode === 'all' ? 'All modes' : 'Mode ' + item.mode) + ', ' + today() +
          (reason_ ? '. ' + reason_ : '') : '';
      }
      items[key].choice = pending[key].choice;
      items[key].reason = pending[key].reason.trim();
      items[key].ds = pending[key].ds;
    });
    pending = {};
    persist();
    refresh();
    statusEl.textContent = message;
  }

  var handle = null;
  function idb(action, value) {
    return new Promise(function (resolve) {
      if (!window.indexedDB) { resolve(null); return; }
      var open = indexedDB.open('kkdesign-drift', 1);
      open.onupgradeneeded = function () { open.result.createObjectStore('handles'); };
      open.onerror = function () { resolve(null); };
      open.onsuccess = function () {
        try {
          var store = open.result.transaction('handles', action === 'get' ? 'readonly' : 'readwrite').objectStore('handles');
          var request = action === 'get' ? store.get(storeKey) : store.put(value, storeKey);
          request.onsuccess = function () { resolve(request.result || null); };
          request.onerror = function () { resolve(null); };
        } catch (e) { resolve(null); }
      };
    });
  }
  async function pickFile() {
    var types = [{description: 'Drift decisions', accept: {'application/json': ['.json']}}];
    if (data.decisionsExists) {
      var picked = await window.showOpenFilePicker({types: types, multiple: false});
      return picked[0];
    }
    return window.showSaveFilePicker({suggestedName: 'drift-decisions.json', types: types});
  }
  saveButton.addEventListener('click', async function () {
    try {
      handle = handle || await idb('get');
      if (!handle) {
        statusEl.textContent = 'Choose ' + data.decisionsPath + ' in your project.';
        handle = await pickFile();
      }
      if (handle.name !== 'drift-decisions.json' &&
          !window.confirm('This file is named ' + handle.name + ', not drift-decisions.json. Save anyway?')) {
        handle = null;
        return;
      }
      var permission = await handle.queryPermission({mode: 'readwrite'});
      if (permission !== 'granted') { permission = await handle.requestPermission({mode: 'readwrite'}); }
      if (permission !== 'granted') { statusEl.textContent = 'The browser did not allow writing; nothing saved.'; return; }
      var file = await handle.getFile();
      var current = null;
      var raw = await file.text();
      if (raw.trim()) {
        current = JSON.parse(raw);
        if (!current || current.kind !== 'drift-decisions') {
          statusEl.textContent = handle.name + ' is not a drift decisions file; nothing saved.';
          handle = null;
          return;
        }
      }
      var writable = await handle.createWritable();
      await writable.write(text(current || data.decisions));
      await writable.close();
      await idb('put', handle);
      data.decisionsExists = true;
      markSaved('Saved to ' + handle.name + ' at ' + new Date().toLocaleTimeString() +
                '. Rebuild the table (drift --html) to refresh every row.');
    } catch (error) {
      if (error && error.name === 'AbortError') { statusEl.textContent = 'Not saved.'; return; }
      handle = null;
      statusEl.textContent = 'Not saved: ' + (error && error.message ? error.message : error);
    }
  });
  downloadButton.addEventListener('click', function () {
    var blob = new Blob([text(data.decisions)], {type: 'application/json'});
    var link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = 'drift-decisions.json';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
    markSaved('Downloaded drift-decisions.json. Replace ' + data.decisionsPath +
              ' with it, or run: kkdesign_code decide --import <file> --write');
  });
  copyButton.addEventListener('click', async function () {
    try {
      await navigator.clipboard.writeText(text(data.decisions));
      markSaved('Copied. Give it to the agent, or save it and run: kkdesign_code decide --import <file> --write');
    } catch (error) {
      statusEl.textContent = 'Copy failed: ' + (error && error.message ? error.message : error);
    }
  });
  refresh();
})();
"""


def drift_html(result, context):
    """Self-contained HTML table of the drift report with the user's choices.

    No network. A small inline script lets the user pick choices on the page and save them to
    design/drift-decisions.json (File System Access API) or download/copy the file elsewhere.
    """
    summary = result['summary']
    picks = []
    states = summary.get('states', {})
    out = ['<!DOCTYPE html>', '<html lang="en"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           '<title>Code and DS drift</title><style>%s</style></head><body><main>' % _HTML_STYLE,
           '<h1>Code and DS drift</h1>',
           '<p class="lead">Where the app code differs from the design system, which side you chose, and what '
           'designs use. KKdesign-kit never edits the code or the DS: the to-do items are yours.</p>',
           '<p class="meta">Built %s from <code>%s</code> and <code>%s</code>. Code roots: %s.</p>' % (
               _esc(context.get('date')), _esc(INDEX_PATH), _esc(context.get('registry')),
               _esc(', '.join('%s (%s)' % (root['path'], root['platform']) for root in context.get('roots', [])) or 'none')),
           '<div id="kk-bar" class="bar" hidden><button id="kk-save" type="button">Save choices</button>'
           '<button id="kk-download" type="button">Download file</button>'
           '<button id="kk-copy" type="button">Copy</button><span id="kk-status" role="status"></span>'
           '<div id="kk-nowrite" class="why" hidden>This browser cannot write files from a page. Download or copy '
           'the choices, then replace <code>%s</code> or run <code>kkdesign_code decide --import FILE --write</code>.'
           '</div></div>' % _esc(DECISIONS_PATH),
           '<noscript><p class="hint">Turn on JavaScript to choose here, or ask the agent to record a choice.</p>'
           '</noscript>',
           '<ul class="counts">']
    for label, number in (('Match', summary['matched']), ('Re-confirm', states.get('stale', 0)),
                          ('Not decided', states.get('open', 0)), ('Decided', states.get('decided', 0)),
                          ('Resolved', states.get('resolved', 0))):
        out.append('<li><b>%d</b>%s</li>' % (number, _esc(label)))
    out.append('</ul>')

    rows = []
    for row in result['findings']['valueMismatch']:
        for entry in row['byMode']:
            if not entry['match']:
                rows.append((row, entry))
    rows.sort(key=lambda pair: (_STATE_ORDER[pair[1]['state']], pair[0]['name'], pair[1]['mode']))
    out.append('<h2>Same name, different value</h2>')
    out.append('<p class="hint">One row per token and mode. Designs always use the DS token; a choice records '
               'which side should change.</p>')
    if rows:
        out.append('<table><thead><tr><th>State</th><th>Token</th><th>Mode</th><th>Code</th><th>DS</th>'
                   '<th>Difference</th><th>Choice</th><th>Design and to-do</th></tr></thead><tbody>')
        for row, entry in rows:
            out.append('<tr><td>%s</td><td><code>%s</code>%s</td><td>%s</td><td>%s</td><td>%s<div class="where">%s</div></td>'
                       '<td>%s</td><td>%s</td><td>%s</td></tr>' % (
                           _badge(entry['state']), _esc(row['name']), _where(row), _esc(entry['mode']),
                           _value_html(row['type'], entry['code']),
                           ''.join(_value_html(row['type'], value) for value in entry['ds']),
                           _esc(', '.join(row['ds'])), _esc(entry['delta'] or ''),
                           _picker(picks, row, entry['mode'], [entry['code']], entry['ds'], entry['state'],
                                   entry.get('decision')),
                           _design_html(row['type'], row['ds'], [entry['code']], entry.get('decision'), entry['state'])))
        out.append('</tbody></table>')
    else:
        out.append('<p class="empty">No value mismatch.</p>')

    for key, title, hint in (
            ('nameDiffers', 'Same value, different name',
             'Probably the same token under another name. A hint: check before renaming anything.'),
            ('codeOnly', 'Only in code', 'Values no DS token has.')):
        items = sorted(result['findings'][key], key=lambda row: (_STATE_ORDER[row['state']], row['name']))
        out.append('<h2>%s</h2><p class="hint">%s</p>' % (_esc(title), _esc(hint)))
        if not items:
            out.append('<p class="empty">None.</p>')
            continue
        out.append('<table><thead><tr><th>State</th><th>Token</th><th>Code</th><th>DS</th><th>Choice</th>'
                   '<th>Design and to-do</th></tr></thead><tbody>')
        for row in items:
            ds_cell = ''.join(_value_html(row['type'], value) for value in row.get('dsValues', []))
            if row.get('ds'):
                ds_cell += '<div class="where">%s</div>' % _esc(', '.join(row['ds']))
            out.append('<tr><td>%s</td><td><code>%s</code>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                _badge(row['state']), _esc(row['name']), _where(row),
                ''.join(_value_html(row['type'], value) for value in row['codeValues']),
                ds_cell or '<span class="empty">None</span>',
                _picker(picks, row, 'all', row['codeValues'], row.get('dsValues', []), row['state'], row.get('decision')),
                _design_html(row['type'], row.get('ds') or [], row['codeValues'], row.get('decision'), row['state'])))
        out.append('</tbody></table>')

    unused = result['findings']['dsUnused']
    out.append('<h2>DS tokens not seen in code</h2><p class="hint">A hint only: the code index is partial.</p>')
    if unused:
        out.append('<table><thead><tr><th>DS token</th><th>Value</th></tr></thead><tbody>')
        for row in unused:
            out.append('<tr><td><code>%s</code></td><td>%s</td></tr>' % (
                _esc(row['ds']), ''.join(_value_html(row.get('type', 'color'), value) for value in row['dsValues'])))
        out.append('</tbody></table>')
    else:
        out.append('<p class="empty">None.</p>')

    out.append('<h2>Past choices</h2><p class="hint">Choices whose drift is gone, kept for the record.</p>')
    if result.get('decisions'):
        out.append('<table><thead><tr><th>State</th><th>Code token</th><th>DS token</th><th>Choice</th>'
                   '<th>Values when chosen</th></tr></thead><tbody>')
        for row in result['decisions']:
            out.append('<tr><td>%s</td><td><code>%s</code></td><td><code>%s</code></td><td>%s</td><td>%s</td></tr>' % (
                _badge(row['state']), _esc(row['code']), _esc(row.get('ds') or ''), _choice_html(row),
                _esc('code ' + ', '.join(row['codeValues']) + '; DS ' + (', '.join(row['dsValues']) or 'none'))))
        out.append('</tbody></table>')
    else:
        out.append('<p class="empty">None.</p>')

    if result['limitations']:
        out.append('<h2>Limitations</h2><ul>%s</ul>' % ''.join('<li>%s</li>' % _esc(note)
                                                              for note in result['limitations']))
    out.append('<footer>Generated by kkdesign_code drift --html. Choices live in <code>%s</code>: save them '
               'from this page or ask the agent, then rebuild the table.</footer></main>' % _esc(DECISIONS_PATH))
    data = {'items': picks, 'decisions': context.get('decisions') or empty_decisions(),
            'decisionsExists': bool(context.get('decisionsExists')), 'decisionsPath': DECISIONS_PATH}
    out.append('<script type="application/json" id="kk-data">%s</script>' % _json_for_script(data))
    out.append('<script>%s</script></body></html>' % _HTML_SCRIPT)
    return '\n'.join(out) + '\n'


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
    drift_cmd.add_argument('--html', action='store_true',
                           help='also rebuild design/code-drift.html, the comparison table with your choices')
    decide_cmd = sub.add_parser('decide', help='Record which side wins for one drifting token '
                                               '(design/drift-decisions.json); never edits code or DS')
    decide_cmd.add_argument('--project', required=True)
    decide_cmd.add_argument('--code', help='code token id from the drift report, e.g. web:--color-brand')
    decide_cmd.add_argument('--import', dest='import_file',
                            help='merge the choices of a drift-decisions file saved or copied from the table page')
    decide_cmd.add_argument('--ds', help='DS token id (needed when the code token matches several)')
    decide_cmd.add_argument('--mode', default='all', help='mode the choice is for (default: all)')
    decide_cmd.add_argument('--choice', choices=CHOICES, help='code wins, DS wins, or an intentional difference')
    decide_cmd.add_argument('--reason', help='why; required for intentional')
    decide_cmd.add_argument('--clear', action='store_true', help='remove the recorded choice')
    decide_cmd.add_argument('--registry', help='source registry (default: PROJECT/design/sources.json)')
    decide_cmd.add_argument('--config', help='conformance config for spacing.remBase')
    decide_cmd.add_argument('--write', action='store_true', help='write design/drift-decisions.json (default: preview)')
    validate = sub.add_parser('validate', help='Check design/code-index.json')
    validate.add_argument('--project', required=True)
    args = parser.parse_args(argv)
    try:
        project = Path(os.path.abspath(args.project))
        if not (project / 'design').is_dir() or (project / 'design').is_symlink():
            raise CodeIndexError('Project has no design directory; run init first')
        if args.command == 'validate':
            from kkdesign_project import validate_code_index, validate_drift_decisions
            errors = validate_code_index(project)
            decisions_path = project / DECISIONS_PATH
            if decisions_path.exists() or decisions_path.is_symlink():
                errors += ['drift decisions: ' + error for error in validate_drift_decisions(project)]
            print(json.dumps({'status': 'fail' if errors else 'pass', 'errors': errors}, ensure_ascii=False, indent=2))
            return int(bool(errors))
        if args.command in ('drift', 'decide'):
            index = load_index(project, required=True)
            registry_path = args.registry or project / 'design/sources.json'
            registry = load_registry(registry_path)
            config_path = args.config or (project / 'design/conformance.json')
            config = load_config(config_path if Path(config_path).is_file() or args.config else None)
            decisions = load_decisions(project)
            result = drift(index, registry, config['remBase'], decisions)
            if args.command == 'decide':
                if args.import_file:
                    if args.code or args.ds or args.choice or args.clear or args.reason or args.mode != 'all':
                        raise CodeIndexError('--import goes alone; it takes every choice in the file')
                    updated, change = import_decisions(decisions, read_decisions_file(args.import_file))
                else:
                    if not args.code:
                        raise CodeIndexError('Give --code ID, or --import FILE')
                    if args.clear == bool(args.choice):
                        raise CodeIndexError('Give --choice, or --clear to remove a choice')
                    updated, change = decide(decisions, result, args.code, args.ds, args.mode, args.choice,
                                             args.reason, args.clear)
                if args.write:
                    atomic_write_bytes(project / DECISIONS_PATH, json_bytes(updated))
                print(json.dumps({'status': 'written' if args.write else 'preview', 'decisions': DECISIONS_PATH,
                                  **change, 'next': 'Run drift --html to rebuild ' + HTML_PATH},
                                 ensure_ascii=False, indent=2))
                return 0
            extra = {}
            if args.html:
                shown = _relative(registry_path, project) or str(registry_path)
                page = drift_html(result, {'date': _today(), 'registry': shown, 'roots': index.get('roots', []),
                                           'decisions': decisions,
                                           'decisionsExists': (project / DECISIONS_PATH).is_file()})
                atomic_write_bytes(project / HTML_PATH, page.encode('utf-8'))
                extra['html'] = HTML_PATH
            if args.format == 'text':
                sys.stdout.write(drift_text(result))
                if extra:
                    sys.stdout.write('\nWrote ' + HTML_PATH + '\n')
            else:
                print(json.dumps({'status': 'pass', 'index': INDEX_PATH, **extra, **result}, ensure_ascii=False,
                                 indent=2))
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
