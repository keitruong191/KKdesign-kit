#!/usr/bin/env python3
"""Read-only, DS-neutral adapters for local, Git and Figma sources."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urlsplit
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ElementTree

CATEGORIES = ('tokens', 'styles', 'components', 'variants', 'modes')
_SLUG = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
_SHA256 = re.compile(r'^[0-9a-f]{64}$')
_MAX_RESPONSE = 10 * 1024 * 1024
_TIMEOUT = 8
_SECRET_KEY = re.compile(
    r'^(?:(?:figma[_-]?)?(?:access|refresh)[_-]?token|token|secret|client[_-]?secret|'
    r'password|passwd|credentials?|authorization|api[_-]?key|access[_-]?key|private[_-]?key)$', re.I)
_ABSOLUTE_PATH = re.compile(r'^(?:/(?:Users|home|private|tmp|var|Volumes)/|[A-Za-z]:[\\\\/]|~[/\\\\])', re.I)



def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _safe_relative(value, label):
    if not isinstance(value, str) or not value or '\\' in value:
        raise ValueError(label + ' must be a non-empty relative POSIX path')
    path = PurePosixPath(value)
    if (path.is_absolute() or re.match(r'^[A-Za-z]:', value) or
            any(part in ('.', '..') for part in value.split('/'))):
        raise ValueError(label + ' must not be absolute or contain traversal')
    return path


def _local_root(base, location):
    relative = _safe_relative(location, 'Local source location')
    base = Path(base).resolve()
    candidate = base.joinpath(*relative.parts)
    current = base
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Local source contains a symlink: ' + location)
    resolved = candidate.resolve()
    if not resolved.is_relative_to(base):
        raise ValueError('Local source escapes config directory: ' + location)
    if not resolved.exists() or not resolved.is_dir():
        raise ValueError('Local source directory is unavailable: ' + location)
    return resolved


def _read_file(root, filename):
    path = root / filename
    if path.is_symlink():
        raise ValueError('Source file is a symlink: ' + filename)
    if not path.is_file():
        return None
    if path.stat().st_size > _MAX_RESPONSE:
        raise ValueError('Source file exceeds 10 MiB limit: ' + filename)
    return path.read_bytes()


def _asset(category, identifier, name, source_id, data):
    if not isinstance(identifier, str) or not identifier.strip():
        raise ValueError('Asset id must be a non-empty string in ' + category)
    if not isinstance(name, str) or not name.strip():
        raise ValueError('Asset name must be a non-empty string in ' + category)
    if not isinstance(data, dict):
        raise ValueError('Asset data must be a JSON object in ' + category)
    _safe_data(identifier, 'asset.id')
    _safe_data(name, 'asset.name')
    _safe_data(data)
    return {'id': identifier, 'name': name, 'sourceId': source_id, 'data': data}


def _safe_data(value, path='data'):
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str) or _SECRET_KEY.search(key):
                raise ValueError('Credential-like data key rejected at ' + path)
            _safe_data(child, path + '.' + key)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _safe_data(child, path + '[' + str(index) + ']')
    elif isinstance(value, str):
        if _ABSOLUTE_PATH.match(value):
            raise ValueError('Absolute machine path rejected at ' + path)
        parsed = urlsplit(value)
        if parsed.username or parsed.password or (
                parsed.scheme and any(_SECRET_KEY.fullmatch(key) for key, _ in parse_qsl(parsed.query))):
            raise ValueError('Credential-bearing URL rejected at ' + path)


def _canonical_doc(doc, source_id):
    if not isinstance(doc, dict) or doc.get('schemaVersion') != '1.0.0':
        raise ValueError('ds.json must be an object with schemaVersion "1.0.0"')
    assets = {key: [] for key in CATEGORIES}
    for category in CATEGORIES:
        rows = doc.get(category, [])
        if not isinstance(rows, list):
            raise ValueError('ds.json category must be an array: ' + category)
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or set(('id', 'name', 'data')) - row.keys():
                raise ValueError('Each ds.json asset requires id, name and data')
            item = _asset(category, row['id'], row['name'], source_id, row['data'])
            if item['id'] in seen:
                raise ValueError('Duplicate asset id in ' + category + ': ' + item['id'])
            seen.add(item['id'])
            assets[category].append(item)
    return assets


# DTCG Format Module 2025.10 (https://www.designtokens.org/TR/2025.10/format/)
# and Resolver Module 2025.10 (https://www.designtokens.org/TR/2025.10/resolver/).
DTCG_TYPES = frozenset(('color', 'dimension', 'fontFamily', 'fontWeight', 'duration', 'cubicBezier', 'number',
                        'strokeStyle', 'border', 'transition', 'shadow', 'gradient', 'typography'))
DTCG_TOKEN_FIELDS = ('$type', '$value', '$description', '$deprecated', '$extensions')
RESOLVER_FILE = 'tokens.resolver.json'
RESOLVER_VERSION = '2025.10'
_ALIAS = re.compile(r'^\{([^{}]+)\}$')
_MISSING = object()
_NOTE_LIMIT = 5


def _is_token(node):
    return isinstance(node, dict) and '$value' in node


def _pointer_parts(pointer, label):
    if not isinstance(pointer, str) or not pointer.startswith('#/'):
        raise ValueError(label + ' must be a JSON Pointer starting with "#/"')
    return [part.replace('~1', '/').replace('~0', '~') for part in pointer[2:].split('/')]


def _walk(node, parts):
    for part in parts:
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return _MISSING
    return node


def _deep_merge(base, override):
    """Merge token documents: groups merge key by key, a token replaces a token wholesale."""
    if not isinstance(base, dict) or not isinstance(override, dict) or _is_token(base) or _is_token(override):
        return copy.deepcopy(override)
    result = copy.deepcopy(base)
    for key, value in override.items():
        result[key] = _deep_merge(result[key], value) if key in result else copy.deepcopy(value)
    return result


def _extends_target(value, where):
    match = _ALIAS.match(value) if isinstance(value, str) else None
    if match:
        return match.group(1).split('.')
    if isinstance(value, dict) and set(value) == {'$ref'}:
        return _pointer_parts(value['$ref'], 'DTCG $extends at ' + where)
    raise ValueError('DTCG $extends must reference a group: ' + where)


def _resolve_extends(document):
    """Apply group $extends; the extending group's own keys win, cycles are errors."""
    done = {}

    def expand(path, stack):
        key = tuple(path)
        if key in done:
            return done[key]
        where = '.'.join(path) or '(root)'
        if key in stack:
            raise ValueError('DTCG $extends cycle at ' + where)
        node = _walk(document, path)
        result = {}
        if '$extends' in node:
            target_path = _extends_target(node['$extends'], where)
            target = _walk(document, target_path)
            if not isinstance(target, dict) or _is_token(target):
                raise ValueError('DTCG $extends must reference a group: ' + where)
            result = copy.deepcopy(expand(target_path, stack | {key}))
        for name, child in node.items():
            if name == '$extends':
                continue
            if isinstance(child, dict) and not _is_token(child) and not name.startswith('$'):
                child = expand(path + [name], stack | {key})
            result[name] = _deep_merge(result[name], child) if name in result else copy.deepcopy(child)
        done[key] = result
        return result

    return expand([], frozenset())


def _has_extends(node):
    return isinstance(node, dict) and ('$extends' in node or any(
        _has_extends(child) for key, child in node.items() if not key.startswith('$')))


def _embedded_references(value, found):
    """Curly aliases and $ref pointers inside a (composite) token value."""
    if isinstance(value, str):
        match = _ALIAS.match(value)
        if match:
            found.append(('alias', match.group(1)))
    elif isinstance(value, dict):
        if set(value) == {'$ref'} and isinstance(value['$ref'], str):
            found.append(('pointer', value['$ref']))
        else:
            for child in value.values():
                _embedded_references(child, found)
    elif isinstance(value, list):
        for child in value:
            _embedded_references(child, found)
    return found


def _note(label, values):
    values = sorted(set(values))
    shown = ', '.join(values[:_NOTE_LIMIT]) + (', ...' if len(values) > _NOTE_LIMIT else '')
    return label + ' (' + str(len(values)) + '): ' + shown


def _dtcg_tokens(value, fallback_types=None):
    """Flatten a DTCG 2025.10 document to (identity, name, token data) rows plus notes.

    ``fallback_types`` (identity -> $type) is used last, for a resolver context that
    replaces a base token's value without repeating the type the base token had.
    """
    if not isinstance(value, dict):
        raise ValueError('DTCG token document must be a JSON object')
    if _is_token(value):
        raise ValueError('DTCG root cannot itself be a token')
    document = _resolve_extends(value) if _has_extends(value) else value
    rows = {}

    def visit(node, path, inherited_type, inherited_deprecated):
        inherited_type = node.get('$type', inherited_type)
        if '$deprecated' in node:
            inherited_deprecated = node['$deprecated']
        for key, child in node.items():
            if key.startswith('$') and key != '$root':
                continue
            if key != '$root' and (not key or any(char in key for char in '{}.')):
                raise ValueError('DTCG name must not be empty or contain "{", "}" or ".": '
                                 + '.'.join(path + [key]))
            if not isinstance(child, dict):
                continue
            if _is_token(child):
                identity = '.'.join(path + [key])
                if identity in rows:
                    raise ValueError('DTCG flattened token identity collision: ' + identity)
                data = {'$type': None, '$value': child['$value']}
                for field in ('$description', '$extensions'):
                    if field in child:
                        data[field] = child[field]
                deprecated = child.get('$deprecated', inherited_deprecated)
                if deprecated is not None and deprecated is not False:
                    data['$deprecated'] = deprecated
                rows[identity] = {'name': key if key != '$root' else (path[-1] if path else 'root'), 'data': data,
                                  'explicit': child.get('$type'), 'inherited': inherited_type}
            elif key == '$root':
                raise ValueError('DTCG $root must be a token: ' + '.'.join(path + [key]))
            else:
                visit(child, path + [key], inherited_type, inherited_deprecated)

    visit(document, [], None, None)
    outside, pointers, unknown_types = [], [], []

    def alias_of(identity):
        value = rows[identity]['data']['$value']
        match = _ALIAS.match(value) if isinstance(value, str) else None
        return match.group(1) if match else None

    def final_type(identity, seen):
        # Format 2025.10 order: the token's own $type, then the referenced token's
        # type, then the closest group $type. Only an explicit $type can mismatch.
        if identity in seen:
            raise ValueError('DTCG alias cycle: ' + ' -> '.join(seen + [identity]))
        row = rows[identity]
        target = alias_of(identity)
        target_type = final_type(target, seen + [identity]) if target in rows else None
        if row['explicit'] and target_type and row['explicit'] != target_type:
            raise ValueError('DTCG alias type mismatch: ' + identity + ' (' + row['explicit'] + ') -> '
                             + target + ' (' + target_type + ')')
        return row['explicit'] or target_type or row['inherited'] or (fallback_types or {}).get(identity)

    for identity in rows:
        data = rows[identity]['data']
        data['$type'] = final_type(identity, [])
        if not data['$type']:
            raise ValueError('DTCG token has no inherited, explicit or alias-derived $type: ' + identity)
        if data['$type'] not in DTCG_TYPES:
            unknown_types.append(data['$type'])
        for kind, target in _embedded_references(data['$value'], []):
            if kind == 'alias' and target not in rows:
                outside.append('{' + target + '}')
            elif kind == 'pointer' and (not target.startswith('#/')
                                        or _walk(document, _pointer_parts(target, 'DTCG $ref')) is _MISSING):
                pointers.append(target)
    notes = []
    if outside:
        notes.append(_note('DTCG aliases that point outside this source are kept as authored', outside))
    if pointers:
        notes.append(_note('DTCG $ref pointers that do not resolve in this source are kept as authored', pointers))
    if unknown_types:
        notes.append(_note('DTCG $type values outside the 2025.10 format are kept as authored', unknown_types))
    ordered = [(identity, rows[identity]['name'],
                {field: rows[identity]['data'][field] for field in DTCG_TOKEN_FIELDS if field in rows[identity]['data']})
               for identity in rows]
    return ordered, notes


def _dtcg_flatten(value, source_id):
    assets = {key: [] for key in CATEGORIES}
    rows, notes = _dtcg_tokens(value)
    assets['tokens'] = [_asset('tokens', identity, name, source_id, data) for identity, name, data in rows]
    modes = value.get('$modes')
    if modes is not None:
        if not isinstance(modes, dict):
            raise ValueError('DTCG $modes must be an object')
        for mode_id, mode_value in modes.items():
            assets['modes'].append(_asset('modes', str(mode_id), str(mode_id), source_id,
                                          {'value': mode_value}))
    return assets, notes


def _resolver_assets(raw, read, source_id):
    """Read a DTCG Resolver Module 2025.10 document.

    Tokens come from the resolution order with every modifier at its default
    context. Each modifier context becomes a mode asset `<modifier>/<context>`
    holding only the tokens that differ from those defaults. `read(path)`
    returns the bytes of a file beside the resolver, or None.
    """
    try:
        document = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid ' + RESOLVER_FILE + ': ' + str(exc)) from exc
    if not isinstance(document, dict) or document.get('version') != RESOLVER_VERSION:
        raise ValueError(RESOLVER_FILE + ' must be an object with version "' + RESOLVER_VERSION + '"')
    sets, modifiers = document.get('sets', {}), document.get('modifiers', {})
    order = document.get('resolutionOrder')
    if not isinstance(sets, dict) or not isinstance(modifiers, dict):
        raise ValueError('Resolver sets and modifiers must be objects')
    if not isinstance(order, list) or not order:
        raise ValueError('Resolver resolutionOrder must be a non-empty array')
    files = {}

    def local(ref, where):
        parts = _pointer_parts(ref, 'Resolver $ref at ' + where)
        if len(parts) != 2 or parts[0] not in ('sets', 'modifiers'):
            raise ValueError('Resolver $ref must name #/sets/<name> or #/modifiers/<name>: ' + where)
        table = sets if parts[0] == 'sets' else modifiers
        if parts[1] not in table:
            raise ValueError('Resolver $ref names an undefined ' + parts[0][:-1] + ': ' + ref)
        return parts[0], parts[1]

    def external(ref, where):
        path, _, pointer = ref.partition('#')
        while path.startswith('./'):
            path = path[2:]
        _safe_relative(path, 'Resolver $ref at ' + where)
        if not path.endswith('.json'):
            raise ValueError('Resolver $ref must name a .json file: ' + where)
        if path not in files:
            data = read(path)
            if data is None:
                raise ValueError('Resolver $ref file is missing: ' + path)
            files[path] = data
        try:
            tree = json.loads(files[path].decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError('Invalid token file ' + path + ': ' + str(exc)) from exc
        if pointer:
            tree = _walk(tree, _pointer_parts('#' + pointer, 'Resolver $ref at ' + where))
        if not isinstance(tree, dict):
            raise ValueError('Resolver $ref must point to a token object: ' + ref)
        return tree

    def documents(sources, where, stack):
        if not isinstance(sources, list):
            raise ValueError('Resolver sources must be an array: ' + where)
        result = []
        for index, source in enumerate(sources):
            label = where + '[' + str(index) + ']'
            if not isinstance(source, dict):
                raise ValueError('Resolver source must be an object: ' + label)
            if '$ref' not in source:
                result.append(source)
                continue
            ref, overrides = source['$ref'], {k: v for k, v in source.items() if k != '$ref'}
            if not isinstance(ref, str):
                raise ValueError('Resolver $ref must be a string: ' + label)
            if ref.startswith('#'):
                kind, name = local(ref, label)
                if kind != 'sets':
                    raise ValueError('Resolver sources cannot reference a modifier: ' + label)
                result.extend(set_documents(name, stack))
                if overrides:
                    result.append(overrides)
            else:
                tree = external(ref, label)
                result.append(_deep_merge(tree, overrides) if overrides else tree)
        return result

    def set_documents(name, stack):
        if name in stack:
            raise ValueError('Resolver set reference cycle at ' + name)
        entry = sets[name]
        if not isinstance(entry, dict):
            raise ValueError('Resolver set must be an object: ' + name)
        return documents(entry.get('sources'), 'sets.' + name, stack | {name})

    ordered_modifiers = []
    for index, item in enumerate(order):
        if not isinstance(item, dict) or not isinstance(item.get('$ref'), str):
            raise ValueError('Resolver resolutionOrder entries must be {"$ref": ...}: ' + str(index))
        kind, name = local(item['$ref'], 'resolutionOrder[' + str(index) + ']')
        if kind == 'modifiers':
            ordered_modifiers.append(name)
    for name in ordered_modifiers:
        modifier = modifiers[name]
        contexts = modifier.get('contexts') if isinstance(modifier, dict) else None
        if not isinstance(contexts, dict) or not contexts:
            raise ValueError('Resolver modifier needs at least one context: ' + name)
        if 'default' in modifier and modifier['default'] not in contexts:
            raise ValueError('Resolver modifier default is not one of its contexts: ' + name)

    def resolve(selection):
        merged = {}
        for item in order:
            kind, name = local(item['$ref'], 'resolutionOrder')
            if kind == 'sets':
                parts = set_documents(name, frozenset())
            else:
                modifier = modifiers[name]
                context = selection.get(name, modifier.get('default'))
                if context is None:
                    continue
                parts = documents(modifier['contexts'][context], 'modifiers.' + name + '.' + context, frozenset())
            for part in parts:
                merged = _deep_merge(merged, part)
        return merged

    base_rows, notes = _dtcg_tokens(resolve({}))
    assets = {key: [] for key in CATEGORIES}
    assets['tokens'] = [_asset('tokens', identity, name, source_id, data) for identity, name, data in base_rows]
    base = {identity: data for identity, _, data in base_rows}
    without_default = []
    for name in ordered_modifiers:
        modifier = modifiers[name]
        if 'default' not in modifier:
            without_default.append(name)
        for context in modifier['contexts']:
            rows, context_notes = _dtcg_tokens(resolve({name: context}),
                                               {identity: data.get('$type') for identity, data in base.items()})
            notes.extend(note for note in context_notes if note not in notes)
            changed = {identity: data for identity, _, data in rows if base.get(identity) != data}
            assets['modes'].append(_asset('modes', name + '/' + context, context, source_id, {
                'modifier': name, 'context': context, 'default': modifier.get('default') == context,
                'tokens': changed}))
    if without_default:
        notes.append(_note('Resolver modifiers without a default are left out of the base tokens', without_default))
    unused = sorted(set(modifiers) - set(ordered_modifiers))
    if unused:
        notes.append(_note('Resolver modifiers not in resolutionOrder are ignored', unused))
    return assets, files, notes


def _merge_file_payload(ds_raw, tokens_raw, source_id, resolver_raw=None, read=None):
    assets = {key: [] for key in CATEGORIES}
    content_parts = []
    notes = []
    if ds_raw is not None:
        content_parts.append(('ds.json', ds_raw))
        try:
            assets = _canonical_doc(json.loads(ds_raw.decode('utf-8')), source_id)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError('Invalid ds.json: ' + str(exc)) from exc
    token_assets = None
    token_file = RESOLVER_FILE if resolver_raw is not None else 'tokens.json'
    if resolver_raw is not None:
        content_parts.append((RESOLVER_FILE, resolver_raw))
        token_assets, files, notes = _resolver_assets(resolver_raw, read, source_id)
        if tokens_raw is not None and 'tokens.json' not in files:
            raise ValueError('tokens.json sits beside ' + RESOLVER_FILE + ' but the resolver does not use it')
        content_parts.extend(sorted(files.items()))
    elif tokens_raw is not None:
        content_parts.append(('tokens.json', tokens_raw))
        try:
            token_assets, notes = _dtcg_flatten(json.loads(tokens_raw.decode('utf-8')), source_id)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError('Invalid tokens.json: ' + str(exc)) from exc
    if token_assets is not None:
        for category in CATEGORIES:
            if category == 'tokens' and assets[category] and token_assets[category]:
                raise ValueError('Use either ds.json or tokens.json for tokens, not both')
            existing = {asset['id'] for asset in assets[category]}
            for asset in token_assets[category]:
                if asset['id'] in existing:
                    raise ValueError('Duplicate asset id in ' + category + ': ' + asset['id'] +
                                     ' is defined in both ds.json and ' + token_file)
            assets[category].extend(token_assets[category])
    # hash bytes and names with length framing, independent of discovery time.
    digest = hashlib.sha256()
    for filename, raw in content_parts:
        digest.update(filename.encode('utf-8') + b'\0' + raw + b'\0')
    return assets, digest.hexdigest(), notes


def _declared_categories(ds_raw, tokens_raw, resolver_raw, assets):
    declared = set()
    if ds_raw is not None:
        declared.update(key for key in CATEGORIES if key in json.loads(ds_raw.decode('utf-8')))
    if resolver_raw is not None:
        declared.add('tokens')
        if assets['modes'] or json.loads(resolver_raw.decode('utf-8')).get('modifiers'):
            declared.add('modes')
    elif tokens_raw is not None:
        declared.add('tokens')
        if '$modes' in json.loads(tokens_raw.decode('utf-8')):
            declared.add('modes')
    return declared


def _nest_tokens(rows, skipped):
    """Build a DTCG group tree from (id, data) rows; ids are dot-joined paths."""
    tree = {}
    for identity, data in rows:
        parts = identity.split('.')
        bad = [part for index, part in enumerate(parts)
               if not part or any(char in part for char in '{}')
               or (part.startswith('$') and not (part == '$root' and index == len(parts) - 1 and index))]
        if bad:
            skipped.append({'id': identity, 'reason': 'not a valid DTCG token path'})
            continue
        node, clash = tree, False
        for part in parts[:-1]:
            child = node.setdefault(part, {})
            if _is_token(child):
                clash = True
                break
            node = child
        if clash or parts[-1] in node:
            skipped.append({'id': identity, 'reason': 'id is both a token and a group; rename it or use $root'})
            continue
        node[parts[-1]] = {field: data[field] for field in DTCG_TOKEN_FIELDS if field in data}
    return tree


def export_dtcg(registry):
    """Registry tokens as a DTCG 2025.10 document, plus a resolver for modifier modes.

    Only tokens whose data already has `$type` and `$value` are exported;
    provider-native data (Figma variables, MCP values) is listed as skipped
    rather than guessed. Modes from a resolver become modifier contexts; other
    modes are skipped.
    """
    errors = validate_registry(registry)
    if errors:
        raise ValueError('Invalid source registry: ' + '; '.join(errors))
    skipped, rows = [], []
    for asset in registry['assets']['tokens']:
        data = asset['data']
        if '$type' in data and '$value' in data:
            rows.append((asset['id'], data))
        else:
            skipped.append({'id': asset['id'], 'reason': 'no DTCG $type/$value (provider-native data)'})
    tokens = _nest_tokens(rows, skipped)
    modifiers = {}
    for asset in registry['assets']['modes']:
        data = asset['data']
        if not (isinstance(data.get('modifier'), str) and isinstance(data.get('context'), str)
                and isinstance(data.get('tokens'), dict)):
            skipped.append({'id': 'mode:' + asset['id'], 'reason': 'mode is not a resolver modifier context'})
            continue
        modifier = modifiers.setdefault(data['modifier'], {'contexts': {}})
        modifier['contexts'][data['context']] = [_nest_tokens(sorted(data['tokens'].items()), skipped)]
        if data.get('default') is True:
            modifier['default'] = data['context']
    resolver = None
    if modifiers:
        resolver = {'version': RESOLVER_VERSION,
                    'sets': {'base': {'sources': [{'$ref': 'tokens.json'}]}},
                    'modifiers': modifiers,
                    'resolutionOrder': [{'$ref': '#/sets/base'}] + [
                        {'$ref': '#/modifiers/' + name.replace('~', '~0').replace('/', '~1')} for name in modifiers]}
    return tokens, resolver, skipped


# ---------------------------------------------------------------- Figma variables -> DTCG

FIGMA_EXTENSION = 'com.kkdesign.figma'
_SUFFIX = re.compile(r'\s*\([^()]*\)$')


def _figma_snapshot(asset):
    """The Figma variable or mode fields of a registry asset: kit-native data or records[].snapshot."""
    data = asset.get('data') if isinstance(asset.get('data'), dict) else {}
    for record in data.get('records') or []:
        if isinstance(record, dict) and isinstance(record.get('snapshot'), dict):
            return record['snapshot']
    return data


def _figma_collections(registry):
    """Collections by id: name, ordered [(mode id, mode name)] and the default mode id."""
    collections = {}
    for asset in registry.get('assets', {}).get('modes', []):
        if not isinstance(asset, dict):
            continue
        snap = _figma_snapshot(asset)
        collection = snap.get('collection') if isinstance(snap.get('collection'), dict) else None
        if collection and isinstance(collection.get('id'), str):
            entry = collections.setdefault(collection['id'], {
                'name': collection.get('name'), 'default': collection.get('defaultModeId'),
                'modes': [(mode.get('modeId'), mode.get('name')) for mode in collection.get('modes', [])
                          if isinstance(mode, dict) and isinstance(mode.get('modeId'), str)]})
            continue
        if isinstance(snap.get('collectionId'), str) and isinstance(snap.get('modeId'), str):
            entry = collections.setdefault(snap['collectionId'], {'name': None, 'default': None, 'modes': []})
            if snap['modeId'] not in [mode for mode, _ in entry['modes']]:
                entry['modes'].append((snap['modeId'], asset.get('name') or snap['modeId']))
    for entry in collections.values():
        if entry['default'] not in [mode for mode, _ in entry['modes']] and entry['modes']:
            entry['default'] = entry['modes'][0][0]
    return collections


def _slug(text):
    text = re.sub(r'(?i)\s+mode$', '', str(text or '').strip())
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'mode'


def _figma_color(value, alpha=None):
    """DTCG 2025.10 sRGB color from Figma {r, g, b, a} (0-1 channels)."""
    if not isinstance(value, dict) or not all(isinstance(value.get(key), (int, float)) for key in 'rgb'):
        return None
    channels = [min(1.0, max(0.0, float(value[key]))) for key in 'rgb']
    color = {'colorSpace': 'srgb', 'components': [round(channel, 6) for channel in channels],
             'hex': '#' + ''.join('%02X' % int(round(channel * 255)) for channel in channels)}
    opacity = float(value.get('a', 1)) if alpha is None else alpha
    if opacity < 0.9995:
        color['alpha'] = round(opacity, 4)
    return color


def _figma_type(variable):
    """DTCG $type for a Figma variable, or None when it has no DTCG form."""
    kind, scopes = variable.get('resolvedType'), set(variable.get('scopes') or [])
    if kind == 'COLOR':
        return 'color'
    if kind == 'FLOAT':
        if 'FONT_WEIGHT' in scopes:
            return 'fontWeight'
        if scopes and scopes <= {'OPACITY'}:
            return 'number'
        return 'dimension'
    if kind == 'STRING' and scopes & {'FONT_FAMILY'}:
        return 'fontFamily'
    return None


def _figma_paths(variables):
    """DTCG paths by variable id: names split on "/", a trailing "(...)" dropped unless that collides,
    and a token that is also a group moved to $root."""
    raw = {}
    for variable in variables:
        parts = [re.sub(r'[{}.]', '-', part.strip()).lstrip('$') or '-' for part in variable['name'].split('/')]
        raw[variable['id']] = parts
    stripped = {identity: [_SUFFIX.sub('', part) or part for part in parts] for identity, parts in raw.items()}
    counts = {}
    for parts in stripped.values():
        counts[tuple(parts)] = counts.get(tuple(parts), 0) + 1
    originals = {tuple(parts) for parts in raw.values()}
    paths = {}
    for identity, parts in raw.items():
        short = stripped[identity]
        clash = counts[tuple(short)] > 1 or (short != parts and tuple(short) in originals)
        paths[identity] = parts if clash else short
    prefixes = {tuple(parts[:end]) for parts in paths.values() for end in range(1, len(parts))}
    return {identity: parts + ['$root'] if tuple(parts) in prefixes else parts
            for identity, parts in paths.items()}


def figma_to_dtcg(registry):
    """Figma variables of a registry as DTCG 2025.10: (tokens, resolver, contexts, skipped).

    Reads kit-native Figma variable data and ``data.records[].snapshot`` variable snapshots.
    The default mode of each collection is the base value; every other mode of a
    multi-mode collection is a resolver modifier context (``theme`` for light/dark,
    else the collection name) holding the tokens that differ there. Aliases become
    ``{path}``; an alias to a remote copy of a local variable points at the local one;
    an alias with an opacity (no DTCG form) becomes its resolved color. The variable id,
    name and collection are kept in ``$extensions.com.kkdesign.figma``. Deterministic.
    """
    assets = registry.get('assets') if isinstance(registry, dict) else None
    if not isinstance(assets, dict) or not isinstance(assets.get('tokens'), list):
        raise ValueError('Registry needs assets.tokens')
    skipped, variables = [], []
    for asset in assets['tokens']:
        snap = _figma_snapshot(asset) if isinstance(asset, dict) else {}
        if not isinstance(snap.get('valuesByMode'), dict) or not snap.get('resolvedType'):
            if isinstance(asset, dict) and asset.get('id'):
                skipped.append({'id': asset['id'], 'reason': 'not a Figma variable'})
            continue
        variables.append(dict(snap, id=str(snap.get('id') or asset['id']),
                              name=str(snap.get('name') or asset.get('name') or asset['id'])))
    local_names = {variable['name']: variable['id'] for variable in variables if not variable.get('remote')}
    redirect, kept = {}, []
    for variable in variables:
        if variable.get('remote') and variable['name'] in local_names:
            redirect[variable['id']] = local_names[variable['name']]
            skipped.append({'id': variable['id'], 'name': variable['name'],
                            'reason': 'remote duplicate of a local variable'})
        elif _figma_type(variable) is None:
            skipped.append({'id': variable['id'], 'name': variable['name'],
                            'reason': variable.get('resolvedType', '?') + ' variable with no DTCG type'})
        else:
            kept.append(variable)
    by_id = {variable['id']: variable for variable in kept}
    paths = _figma_paths(kept)
    collections = _figma_collections(registry)

    def default_mode(variable):
        modes = list(variable['valuesByMode'])
        collection = collections.get(variable.get('variableCollectionId'))
        if collection and collection['default'] in variable['valuesByMode']:
            return collection['default']
        return modes[0] if modes else None

    def plain(variable, kind, mode, seen=()):
        """A concrete DTCG value for one mode, following aliases (for alias + opacity)."""
        resolved = (variable.get('resolvedValuesByMode') or {}).get(mode)
        if resolved is not None:
            return literal(kind, resolved)
        value = variable['valuesByMode'].get(mode)
        if isinstance(value, dict) and value.get('type') == 'VARIABLE_ALIAS':
            target = by_id.get(redirect.get(value.get('id'), value.get('id')))
            if target is None or target['id'] in seen:
                return None
            return plain(target, kind, default_mode(target) if mode not in target['valuesByMode'] else mode,
                         seen + (target['id'],))
        return literal(kind, value)

    def literal(kind, value):
        if kind == 'color':
            return _figma_color(value)
        if kind in ('dimension', 'number', 'fontWeight'):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            number = int(value) if float(value).is_integer() else value
            return {'value': number, 'unit': 'px'} if kind == 'dimension' else number
        return value if isinstance(value, str) else None

    def token_value(variable, kind, mode):
        value = variable['valuesByMode'].get(mode)
        if isinstance(value, dict) and value.get('type') == 'VARIABLE_ALIAS':
            target = redirect.get(value.get('id'), value.get('id'))
            if target in paths:
                return '{' + '.'.join(paths[target]) + '}'
            return plain(variable, kind, mode)
        if isinstance(value, dict) and isinstance(value.get('color'), dict) and 'opacity' in value:
            resolved = (variable.get('resolvedValuesByMode') or {}).get(mode)
            if resolved is not None:
                return literal(kind, resolved)
            base = plain(dict(variable, valuesByMode={mode: value['color']}, resolvedValuesByMode={}), kind, mode)
            if base is not None and isinstance(value['opacity'], (int, float)):
                base = dict(base, alpha=round(value['opacity'] / 100, 4))
                if base['alpha'] >= 0.9995:
                    base.pop('alpha')
            return base
        return literal(kind, value)

    rows, contexts, modifier_names = [], {}, {}
    for variable in kept:
        kind = _figma_type(variable)
        mode = default_mode(variable)
        value = token_value(variable, kind, mode)
        if value is None:
            skipped.append({'id': variable['id'], 'name': variable['name'], 'reason': 'value not readable'})
            continue
        data = {'$type': kind, '$value': value}
        if isinstance(variable.get('description'), str) and variable['description'].strip():
            data['$description'] = variable['description'].strip()
        data['$extensions'] = {FIGMA_EXTENSION: {key: variable[field] for key, field in (
            ('variableId', 'id'), ('name', 'name'), ('collectionId', 'variableCollectionId')) if variable.get(field)}}
        identity = '.'.join(paths[variable['id']])
        rows.append((identity, data))
        collection_id = variable.get('variableCollectionId')
        collection = collections.get(collection_id) or {'name': None, 'modes': [], 'default': mode}
        mode_names = dict(collection['modes'])
        others = [other for other in variable['valuesByMode'] if other != mode]
        if not others:
            continue
        if collection_id not in modifier_names:
            labels = [_slug(mode_names.get(other, other)) for other in variable['valuesByMode']]
            name = 'theme' if {'light', 'dark'} & set(labels) else _slug(collection['name'] or collection_id)
            while name in modifier_names.values():
                name += '-2'
            modifier_names[collection_id] = name
        modifier = modifier_names[collection_id]
        contexts.setdefault((modifier, _slug(mode_names.get(mode, mode))), [])
        for other in others:
            other_value = token_value(variable, kind, other)
            entry = contexts.setdefault((modifier, _slug(mode_names.get(other, other))), [])
            if other_value is not None and other_value != value:
                entry.append((identity, {'$type': kind, '$value': other_value}))
    tokens = _nest_tokens(rows, skipped)
    tokens['$description'] = 'Converted from Figma variables by kkdesign_sources figma-to-dtcg.'
    context_files = {}
    modifiers = {}
    defaults = {modifier_names[collection_id]: _slug(dict(collections.get(collection_id, {}).get('modes', [])).get(
        collections.get(collection_id, {}).get('default'), collections.get(collection_id, {}).get('default')))
        for collection_id in modifier_names}
    for (modifier, context), entries in sorted(contexts.items()):
        file_name = 'contexts/' + modifier + '-' + context + '.json'
        context_files[file_name] = _nest_tokens(entries, skipped)
        entry = modifiers.setdefault(modifier, {'contexts': {}})
        entry['contexts'][context] = [{'$ref': file_name}]
        if defaults.get(modifier) == context:
            entry['default'] = context
    resolver = None
    if modifiers:
        resolver = {'version': RESOLVER_VERSION, 'sets': {'base': {'sources': [{'$ref': 'tokens.json'}]}},
                    'modifiers': modifiers,
                    'resolutionOrder': [{'$ref': '#/sets/base'}] + [
                        {'$ref': '#/modifiers/' + name.replace('~', '~0').replace('/', '~1')}
                        for name in sorted(modifiers)]}
    return tokens, resolver, context_files, skipped


def _leaf_tokens(node):
    for key, child in node.items():
        if isinstance(child, dict):
            if _is_token(child):
                yield key
            else:
                yield from _leaf_tokens(child)


def _write_new(out, documents):
    """Write JSON documents under out (relative names); refuse before writing if any exists."""
    for name, _ in documents:
        target = out / name
        if target.exists() or target.is_symlink():
            raise ValueError('Refusing to overwrite ' + name + ' in the output directory')
    written = []
    for name, document in documents:
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('x', encoding='utf-8') as handle:
            handle.write(json.dumps(document, ensure_ascii=False, indent=2) + '\n')
        written.append(name)
    return written


def _coverage(assets, declared=None):
    return {category: ('undeclared' if declared is not None and category not in declared else
                       'available' if assets[category] else 'empty') for category in CATEGORIES}


def _read_nested(root, relative):
    parts = _safe_relative(relative, 'Token file path').parts
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Source file is a symlink: ' + relative)
    return _read_file(root, '/'.join(parts))


def _local_source(declaration, base):
    root = _local_root(base, declaration['location'])
    ds_raw = _read_file(root, 'ds.json')
    tokens_raw = _read_file(root, 'tokens.json')
    resolver_raw = _read_file(root, RESOLVER_FILE)
    if ds_raw is None and tokens_raw is None and resolver_raw is None:
        raise ValueError('Source directory must contain ds.json, tokens.json or ' + RESOLVER_FILE)
    assets, digest, notes = _merge_file_payload(ds_raw, tokens_raw, declaration['id'], resolver_raw,
                                                lambda relative: _read_nested(root, relative))
    declared = _declared_categories(ds_raw, tokens_raw, resolver_raw, assets)
    return assets, digest, 'local:' + digest[:16], notes, _coverage(assets, declared)


def _git_source(declaration, base):
    root = _local_root(base, declaration['location'])
    ref = declaration.get('ref', 'HEAD')
    if not isinstance(ref, str) or not ref or ref.startswith('-') or '\x00' in ref:
        raise ValueError('Git ref must be a non-empty revision name')
    subdir = declaration.get('subdir', '.')
    if subdir == '.':
        prefix = ''
    else:
        prefix = str(_safe_relative(subdir, 'Git subdir')) + '/'
    git_env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    revision_result = subprocess.run(
        ['git', '-C', str(root), 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}'],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=15, env=git_env)
    if revision_result.returncode:
        raise ValueError('Git ref is unavailable')
    revision = revision_result.stdout.decode('ascii', 'replace').strip()
    if not re.fullmatch(r'[0-9a-fA-F]{40,64}', revision):
        raise ValueError('Git ref did not resolve to a commit')
    def show(filename):
        command = ['git', '-C', str(root), 'show', revision + ':' + prefix + filename]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                check=False, timeout=15, env=git_env)
        if result.returncode:
            return None
        if len(result.stdout) > _MAX_RESPONSE:
            raise ValueError('Committed source file exceeds 10 MiB limit: ' + filename)
        return result.stdout

    raw = {filename: show(filename) for filename in ('ds.json', 'tokens.json', RESOLVER_FILE)}
    if all(value is None for value in raw.values()):
        raise ValueError('Git ref has no supported ds.json, tokens.json or ' + RESOLVER_FILE + ' at requested subdir')
    assets, digest, notes = _merge_file_payload(
        raw['ds.json'], raw['tokens.json'], declaration['id'], raw[RESOLVER_FILE],
        lambda relative: show(_safe_relative(relative, 'Token file path').as_posix()))
    declared = _declared_categories(raw['ds.json'], raw['tokens.json'], raw[RESOLVER_FILE], assets)
    return assets, digest, revision, notes, _coverage(assets, declared)


_FIGMA_KEY = re.compile(r'^[A-Za-z0-9_-]+$')
_CAPTURE_ORIGINS = {'figma-plugin': 'plugin-capture', 'figma-mcp': 'mcp-capture'}
_MCP_SCOPE_LIMITATION = ('Figma MCP output covers only the selected nodes; it is not a complete '
                         'library inventory.')
_MCP_VARIABLE_LIMITATION = ('Figma MCP variable definitions give names and values resolved for the '
                            'selection only: no native variable IDs, collections or modes.')
_XML_CONTROL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
_MCP_COMPONENT_TAGS = {'symbol': 'components', 'component': 'components',
                       'componentset': 'componentSets'}


def _figma_file_key(url):
    """Return the file key of a Figma design/file URL; branch URLs yield the branch key."""
    parts = [part for part in urlsplit(url).path.split('/') if part]
    if len(parts) < 2 or parts[0] not in ('design', 'file') or not _FIGMA_KEY.fullmatch(parts[1]):
        raise ValueError('Figma location must be a design/file URL with a file key')
    if len(parts) >= 3 and parts[2] == 'branch':
        if len(parts) < 4 or not _FIGMA_KEY.fullmatch(parts[3]):
            raise ValueError('Figma branch URL must include a branch key')
        return parts[3]
    return parts[1]


def _rows(value, label):
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, list):
        return value
    raise ValueError(label + ' must be an array or an object')


def _figma_variables(meta, source_id, label):
    """Normalize Figma variable metadata into mode and token assets with strict type checks."""
    if not isinstance(meta, dict):
        raise ValueError(label + ' variable metadata must be an object')
    modes, tokens = [], []
    seen_modes, seen_tokens = set(), set()
    for collection in _rows(meta.get('variableCollections', {}), label + ' variableCollections'):
        if not isinstance(collection, dict):
            raise ValueError(label + ' variable collections must be objects')
        collection_id = collection.get('id')
        if not isinstance(collection_id, str) or not collection_id:
            raise ValueError(label + ' variable collection requires a string id')
        collection_modes = collection.get('modes', [])
        if not isinstance(collection_modes, list):
            raise ValueError(label + ' variable collection modes must be an array: ' + collection_id)
        for mode in collection_modes:
            if not isinstance(mode, dict):
                raise ValueError(label + ' variable modes must be objects: ' + collection_id)
            mode_id = mode.get('modeId') or mode.get('id')
            if not isinstance(mode_id, str) or not mode_id:
                raise ValueError(label + ' variable mode requires a string modeId: ' + collection_id)
            identity = collection_id + '/' + mode_id
            if identity in seen_modes:
                raise ValueError(label + ' duplicate variable mode id: ' + identity)
            seen_modes.add(identity)
            modes.append(_asset('modes', identity, mode.get('name'), source_id,
                                {'collectionId': collection_id, 'modeId': mode_id}))
    for variable in _rows(meta.get('variables', {}), label + ' variables'):
        if not isinstance(variable, dict):
            raise ValueError(label + ' variables must be objects')
        identity = variable.get('id')
        if not isinstance(identity, str) or not identity:
            raise ValueError(label + ' variable requires a string id')
        if identity in seen_tokens:
            raise ValueError(label + ' duplicate variable id: ' + identity)
        seen_tokens.add(identity)
        if 'valuesByMode' in variable and not isinstance(variable['valuesByMode'], dict):
            raise ValueError(label + ' variable valuesByMode must be an object: ' + identity)
        tokens.append(_asset('tokens', identity, variable.get('name'), source_id,
                             {key: variable[key] for key in (
                                 'key', 'variableCollectionId', 'resolvedType', 'valuesByMode', 'scopes',
                                 'resolvedValue')
                              if key in variable}))
    return modes, tokens


def _figma_capture(declaration, base):
    root = Path(base).resolve()
    relative = _safe_relative(declaration.get('capture'), 'Figma capture path')
    path = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Figma capture path contains a symlink')
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError('Figma capture file is unavailable inside config directory')
    if path.stat().st_size > _MAX_RESPONSE:
        raise ValueError('Figma capture exceeds 10 MiB limit')
    raw = path.read_bytes()
    try:
        capture = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid Figma capture JSON: ' + str(exc)) from exc
    if not isinstance(capture, dict) or capture.get('schemaVersion') != '1.0.0' or capture.get('kind') != 'figma-capture':
        raise ValueError('Capture must have schemaVersion 1.0.0 and kind figma-capture')
    if capture.get('fileKey') != _figma_file_key(declaration['location']):
        raise ValueError('Figma capture fileKey does not match the declared source')
    origin = capture.get('origin', 'figma-plugin')
    if origin not in _CAPTURE_ORIGINS:
        raise ValueError('Figma capture origin must be figma-plugin or figma-mcp')
    assets = {key: [] for key in CATEGORIES}
    def native_rows(key, category, id_keys):
        rows = capture.get(key, [])
        if not isinstance(rows, list):
            raise ValueError('Figma capture ' + key + ' must be an array')
        seen = {row['id'] for row in assets[category]}
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Figma capture ' + key + ' records must be objects')
            identity = next((row.get(field) for field in id_keys
                             if isinstance(row.get(field), str) and row[field]), None)
            name = row.get('name')
            if identity is None or not isinstance(name, str) or not name:
                raise ValueError('Figma capture ' + key + ' record requires its native id and name')
            if identity in seen:
                raise ValueError('Figma capture duplicate ' + key + ' id: ' + identity)
            seen.add(identity)
            allowed = ('key', 'node_id', 'nodeId', 'id', 'name', 'description', 'component_set_id',
                       'componentSetId', 'containing_frame', 'containingFrame', 'containing_page',
                       'containingPage', 'style_type', 'styleType', 'file_key', 'fileKey',
                       'componentPropertyDefinitions', 'variantProperties', 'componentProperties',
                       'paints', 'textStyle', 'effects', 'grids')
            safe_data = {field: row[field] for field in allowed if field in row}
            assets[category].append(_asset(category, identity, name, declaration['id'], safe_data))

    native_rows('components', 'components', ('node_id', 'nodeId', 'id', 'key'))
    native_rows('componentSets', 'variants', ('node_id', 'nodeId', 'id', 'key'))
    native_rows('styles', 'styles', ('key', 'node_id', 'nodeId', 'id'))
    def capture_nodes(node):
        if not isinstance(node, dict):
            raise ValueError('Figma capture document nodes must be objects')
        category = {'COMPONENT': 'components', 'COMPONENT_SET': 'variants'}.get(node.get('type'))
        if category:
            identity = node.get('id')
            if not identity or not node.get('name'):
                raise ValueError('Figma capture component requires native id and name')
            data = {key: node[key] for key in (
                'type', 'componentPropertyDefinitions', 'variantProperties', 'componentProperties')
                if key in node}
            _safe_data(data)
            existing = next((row for row in assets[category] if row['id'] == identity), None)
            if existing:
                existing['data'].update(data)
            else:
                assets[category].append(_asset(category, identity, node['name'], declaration['id'], data))
        for child in node.get('children', []):
            capture_nodes(child)

    capture_nodes(capture.get('document', {}))
    variables = capture.get('variables')
    limitations = capture.get('limitations', [])
    if not isinstance(limitations, list):
        raise ValueError('Figma capture limitations must be an array')
    limitations = list(limitations)
    if any(not isinstance(value, str) for value in limitations):
        raise ValueError('Figma capture limitations must be strings')
    coverage_tokens = None
    if variables is None:
        limitations.append('Variables unavailable in supplied Figma capture.')
    else:
        if not isinstance(variables, dict):
            raise ValueError('Figma capture variables must be an object')
        assets['modes'], assets['tokens'] = _figma_variables(
            variables.get('meta', variables), declaration['id'], 'Figma capture')
    counts = capture.get('captureCounts', {})
    if not isinstance(counts, dict):
        raise ValueError('Figma capture captureCounts must be an object')
    categories = {'styles': counts.get('styles'), 'tokens': counts.get('variables')}
    partial_styles = False
    for category, count in categories.items():
        if isinstance(count, dict) and isinstance(count.get('total'), int) and isinstance(count.get('returned'), int):
            if count['returned'] < count['total']:
                if category == 'tokens':
                    coverage_tokens = 'partial'
                else:
                    partial_styles = True
                limitations.append('Figma capture contains a partial ' + category + ' inventory.')
    missing_nodes = capture.get('missingNodeIds', [])
    if missing_nodes:
        if not isinstance(missing_nodes, list):
            raise ValueError('Figma capture missingNodeIds must be an array')
        limitations.append('Some requested Figma nodes were unavailable in the capture.')
    unavailable = capture.get('unavailableProperties', [])
    if unavailable:
        limitations.append('Some Figma properties were unavailable in the capture.')
    revision = capture.get('version')
    limitations.extend([] if revision else ['Figma capture has no version; content hash is the available revision evidence.'])
    declared = {category for category in ('components', 'styles') if category in capture}
    if 'componentSets' in capture:
        declared.add('variants')
    if variables is not None:
        declared.update(('tokens', 'modes'))
    coverage = _coverage(assets, declared)
    if variables is None:
        coverage['tokens'] = coverage['modes'] = 'unavailable'
    elif coverage_tokens == 'partial':
        coverage['tokens'] = 'partial'
    if partial_styles:
        coverage['styles'] = 'partial'
    truncated = capture.get('truncatedValues', 0)
    if not isinstance(truncated, int) or truncated < 0:
        raise ValueError('Figma capture truncatedValues must be a boolean or non-negative integer count')
    if truncated:
        limitations.append('Figma capture omitted values exceeding its serialization budget.')
    if any('subtree' in value.lower() for value in limitations):
        coverage['components'] = coverage['variants'] = 'partial'
    if coverage_tokens == 'partial' and variables is not None:
        coverage['modes'] = 'partial'
    if missing_nodes:
        coverage['components'] = 'partial'
    if unavailable or truncated:
        for category in CATEGORIES:
            if assets[category] and coverage[category] == 'available':
                coverage[category] = 'partial'
    if origin == 'figma-mcp':
        # MCP output covers only the selection: never a complete library inventory.
        limitations.append(_MCP_SCOPE_LIMITATION)
        for category in ('tokens', 'components', 'variants'):
            if coverage[category] in ('available', 'empty'):
                coverage[category] = 'partial'
        if variables is not None:
            coverage['modes'] = 'unavailable'
            limitations.append(_MCP_VARIABLE_LIMITATION)
    return (assets, _hash(raw), str(revision) if revision else 'unknown', limitations, coverage,
            _CAPTURE_ORIGINS[origin])


def _figma(declaration, base):
    if declaration.get('capture') is not None:
        return _figma_capture(declaration, base)
    return _figma_source(declaration) + ('rest',)

def _figma_source(declaration):
    file_key = _figma_file_key(declaration['location'])
    token = os.environ.get('FIGMA_ACCESS_TOKEN')
    if not token:
        raise ValueError('FIGMA_ACCESS_TOKEN is required to read Figma sources')
    node_ids = declaration.get('nodeIds')
    if node_ids is not None and (
            not isinstance(node_ids, list) or not node_ids or
            any(not isinstance(item, str) or not item for item in node_ids)):
        raise ValueError('nodeIds must be a non-empty array of native node IDs')
    headers = {'X-Figma-Token': token, 'Accept': 'application/json'}

    def get(endpoint):
        request = Request('https://api.figma.com/v1/' + endpoint, headers=headers)
        try:
            with urlopen(request, timeout=_TIMEOUT) as response:
                raw = response.read(_MAX_RESPONSE + 1)
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise ValueError('Figma API request failed: ' + exc.__class__.__name__) from exc
        if len(raw) > _MAX_RESPONSE:
            raise ValueError('Figma API response exceeds 10 MiB limit')
        try:
            document = json.loads(raw.decode('utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError('Figma API returned invalid JSON') from exc
        if not isinstance(document, dict) or document.get('error'):
            raise ValueError('Figma API returned an unsuccessful document')
        return document, raw

    endpoint = 'files/' + file_key
    if node_ids:
        endpoint += '?' + urlencode({'ids': ','.join(node_ids)})
    file_doc, file_raw = get(endpoint)
    assets = {key: [] for key in CATEGORIES}
    document = file_doc.get('document')
    if not isinstance(document, dict):
        raise ValueError('Figma API file response lacks a document')
    for native_name, category in (('components', 'components'), ('componentSets', 'variants'),
                                  ('styles', 'styles')):
        rows = file_doc.get(native_name, {})
        if not isinstance(rows, dict):
            raise ValueError('Figma API ' + native_name + ' must be a native metadata map')
        for identity, row in rows.items():
            if not isinstance(row, dict):
                raise ValueError('Figma API metadata records must be objects')
            safe = {key: row[key] for key in (
                'key', 'name', 'description', 'remote', 'componentSetId', 'styleType')
                if key in row}
            assets[category].append(_asset(category, identity, row.get('name'), declaration['id'], safe))

    def visit(node):
        if not isinstance(node, dict):
            raise ValueError('Figma document nodes must be objects')
        category = {'COMPONENT': 'components', 'COMPONENT_SET': 'variants'}.get(node.get('type'))
        if category:
            data = {key: node[key] for key in (
                'type', 'description', 'componentPropertyDefinitions',
                'variantProperties', 'componentProperties') if key in node}
            _safe_data(data)
            existing = next((row for row in assets[category] if row['id'] == node.get('id')), None)
            if existing:
                existing['data'].update(data)
            else:
                assets[category].append(_asset(
                    category, node.get('id'), node.get('name'), declaration['id'], data))
        for child in node.get('children', []):
            visit(child)

    visit(document)
    limitations = [
        'File metadata and observed document subtrees are not an exhaustive published library inventory.',
        'Styles are native metadata; resolved style definitions and live imports/renders were not verified.']
    if node_ids:
        limitations.append('Document capture is limited to requested nodes and API-provided ancestors/dependencies.')
    try:
        variables_doc, variables_raw = get('files/' + file_key + '/variables/local')
    except ValueError as exc:
        limitations.append('Variables unavailable: ' + str(exc))
        variables_raw = b''
        variables_doc = {}
    if variables_raw:
        assets['modes'], assets['tokens'] = _figma_variables(
            variables_doc.get('meta'), declaration['id'], 'Figma API')
    content_hash = hashlib.sha256(file_raw + b'\0' + variables_raw).hexdigest()
    revision = file_doc.get('version') or 'unknown'
    coverage = _coverage(assets)
    for category in ('components', 'variants', 'styles'):
        coverage[category] = 'partial'
    if not variables_raw:
        coverage['tokens'] = coverage['modes'] = 'unavailable'
    return assets, content_hash, str(revision), limitations, coverage


def _validate_declaration(declaration, index):
    if not isinstance(declaration, dict):
        raise ValueError('Source declaration ' + str(index) + ' must be an object')
    source_id = declaration.get('id')
    if not isinstance(source_id, str) or not _SLUG.fullmatch(source_id):
        raise ValueError('Source id must be a lowercase slug')
    provider = declaration.get('provider')
    if provider not in ('local', 'git', 'figma'):
        raise ValueError('Unsupported source provider for ' + source_id)
    location = declaration.get('location')
    if not isinstance(location, str) or not location:
        raise ValueError('Source location must be a non-empty string for ' + source_id)
    if provider == 'figma':
        parsed = urlsplit(location)
        parts = [part for part in parsed.path.split('/') if part]
        try:
            _figma_file_key(location)
            port_ok = parsed.port in (None, 443)
        except ValueError:
            port_ok = False
        if (not port_ok or parsed.scheme != 'https' or parsed.hostname != 'www.figma.com' or
                parsed.username or parsed.password or
                any(_SECRET_KEY.fullmatch(key) for key, _ in parse_qsl(parsed.query)) or
                len(parts) < 2):
            raise ValueError('Figma location must be a credential-free HTTPS design/file URL')
        if 'capture' in declaration:
            _safe_relative(declaration['capture'], 'Figma capture path')
    return source_id, provider


def scan_sources(config, base):
    """Scan declared sources in order; later source identities override earlier ones."""
    if not isinstance(config, dict) or not isinstance(config.get('sources'), list):
        raise ValueError('Source config must contain a sources array')
    if not config['sources']:
        raise ValueError('Source config must declare at least one source')
    snapshots = []
    merged = {key: [] for key in CATEGORIES}
    positions = {key: {} for key in CATEGORIES}
    overrides = []
    seen_source_ids = set()
    for index, declaration in enumerate(config['sources']):
        source_id, provider = _validate_declaration(declaration, index)
        if source_id in seen_source_ids:
            raise ValueError('Duplicate source id: ' + source_id)
        seen_source_ids.add(source_id)
        if provider == 'local':
            assets, content_hash, revision, limitations, coverage = _local_source(declaration, base)
        elif provider == 'git':
            assets, content_hash, revision, limitations, coverage = _git_source(declaration, base)
        else:
            assets, content_hash, revision, limitations, coverage, transport = _figma(declaration, base)
        location = declaration['location']
        if provider == 'figma' and urlsplit(location).scheme:
            parsed = urlsplit(location)
            location = parsed.scheme + '://' + parsed.netloc + parsed.path
        snapshot = {'id': source_id, 'provider': provider, 'location': location,
                    'revision': revision, 'contentHash': content_hash,
                    'capturedAt': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
                    'coverage': coverage, 'limitations': limitations, 'assets': assets}
        if provider == 'git':
            snapshot['selection'] = {'subdir': declaration.get('subdir', '.')}
        elif provider == 'figma':
            snapshot['transport'] = transport
            if declaration.get('nodeIds') is not None:
                node_ids = declaration['nodeIds']
                if (not isinstance(node_ids, list) or not node_ids or
                        any(not isinstance(value, str) or not value for value in node_ids)):
                    raise ValueError('nodeIds must be a non-empty array of native node IDs')
                snapshot['selection'] = {'nodeIds': sorted(set(node_ids))}
        snapshots.append(snapshot)
        for category in CATEGORIES:
            for asset in assets[category]:
                identity = asset['id']
                if identity in positions[category]:
                    old = merged[category][positions[category][identity]]
                    overrides.append({'category': category, 'id': identity,
                                      'fromSourceId': old['sourceId'], 'toSourceId': source_id})
                    merged[category][positions[category][identity]] = asset
                else:
                    positions[category][identity] = len(merged[category])
                    merged[category].append(asset)
    return {'schemaVersion': '1.0.0', 'kind': 'source-registry', 'sources': snapshots,
            'assets': merged, 'precedence': 'later-source-wins', 'overrides': overrides}


def validate_registry(registry):
    """Return integrity diagnostics, including ordered merge and provenance checks."""
    errors = []
    if not isinstance(registry, dict) or registry.get('schemaVersion') != '1.0.0' or registry.get('kind') != 'source-registry':
        return ['Registry must have schemaVersion 1.0.0 and kind source-registry']
    sources = registry.get('sources')
    assets = registry.get('assets')
    if not isinstance(sources, list) or not sources:
        errors.append('Registry sources must be a non-empty array')
        sources = []
    if not isinstance(assets, dict):
        return errors + ['Registry assets must be an object']
    source_ids = set()
    positions = {category: {} for category in CATEGORIES}
    expected_assets = {category: [] for category in CATEGORIES}
    expected_overrides = []
    allowed_coverage = {'available', 'empty', 'partial', 'unavailable', 'undeclared'}
    for source in sources:
        if not isinstance(source, dict):
            errors.append('Every source snapshot must be an object')
            continue
        source_id = source.get('id')
        if not isinstance(source_id, str) or not _SLUG.fullmatch(source_id):
            errors.append('Every source requires a valid slug id')
            continue
        if source_id in source_ids:
            errors.append('Duplicate source id: ' + source_id)
        source_ids.add(source_id)
        provider = source.get('provider')
        if provider not in ('local', 'git', 'figma'):
            errors.append('Unsupported provider for source ' + source_id)
        if not isinstance(source.get('location'), str) or not source['location']:
            errors.append('Invalid location for source ' + source_id)
        if not isinstance(source.get('revision'), str) or not source['revision']:
            errors.append('Invalid revision for source ' + source_id)
        if not isinstance(source.get('contentHash'), str) or not _SHA256.fullmatch(source['contentHash']):
            errors.append('Invalid contentHash for source ' + source_id)
        captured_at = source.get('capturedAt')
        if not isinstance(captured_at, str):
            errors.append('Invalid capturedAt for source ' + source_id)
        else:
            try:
                parsed_time = datetime.fromisoformat(captured_at.replace('Z', '+00:00'))
                if parsed_time.tzinfo is None or parsed_time.utcoffset() != timezone.utc.utcoffset(parsed_time):
                    errors.append('Invalid capturedAt for source ' + source_id)
            except ValueError:
                errors.append('Invalid capturedAt for source ' + source_id)
        if not isinstance(source.get('limitations'), list) or any(not isinstance(item, str) for item in source.get('limitations', [])):
            errors.append('Invalid limitations for source ' + source_id)
        coverage = source.get('coverage')
        if not isinstance(coverage, dict) or any(coverage.get(cat) not in allowed_coverage for cat in CATEGORIES):
            errors.append('Incomplete or invalid coverage for source ' + source_id)
            coverage = {}
        source_assets = source.get('assets')
        if not isinstance(source_assets, dict):
            errors.append('Invalid source assets for ' + source_id)
            continue
        for category in CATEGORIES:
            rows = source_assets.get(category)
            if not isinstance(rows, list):
                errors.append('Source assets.' + category + ' must be an array for ' + source_id)
                continue
            status = coverage.get(category)
            if status in ('empty', 'undeclared', 'unavailable') and rows:
                errors.append('Coverage conflicts with source assets for ' + category + ' in ' + source_id)
            if status == 'available' and not rows:
                errors.append('Available coverage has no source assets for ' + category + ' in ' + source_id)
            if status in ('partial', 'unavailable') and not source.get('limitations'):
                errors.append('Incomplete coverage lacks a limitation for ' + category + ' in ' + source_id)
            seen = set()
            for row in rows:
                if not isinstance(row, dict):
                    errors.append('Invalid source asset in ' + category + ' for ' + source_id)
                    continue
                identity = row.get('id')
                if not isinstance(identity, str) or not identity:
                    errors.append('Invalid source asset id in ' + category + ' for ' + source_id)
                    continue
                if identity in seen:
                    errors.append('Duplicate source asset id in ' + category + ': ' + identity)
                seen.add(identity)
                if row.get('sourceId') != source_id:
                    errors.append('Source asset ownership mismatch for ' + category + ' asset ' + identity)
                if not isinstance(row.get('name'), str) or not row['name'] or not isinstance(row.get('data'), dict):
                    errors.append('Invalid normalized source asset in ' + category + ': ' + identity)
                    continue
                try:
                    _safe_data(row['data'])
                except ValueError as exc:
                    errors.append(str(exc))
                if identity in positions[category]:
                    old = expected_assets[category][positions[category][identity]]
                    expected_overrides.append({'category': category, 'id': identity,
                                               'fromSourceId': old['sourceId'], 'toSourceId': source_id})
                    expected_assets[category][positions[category][identity]] = row
                else:
                    positions[category][identity] = len(expected_assets[category])
                    expected_assets[category].append(row)
    for category in CATEGORIES:
        rows = assets.get(category)
        if not isinstance(rows, list):
            errors.append('Registry assets.' + category + ' must be an array')
            continue
        ids = set()
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row.get('id'):
                errors.append('Invalid asset id in ' + category)
                continue
            if row['id'] in ids:
                errors.append('Duplicate asset id in ' + category + ': ' + row['id'])
            ids.add(row['id'])
            if row.get('sourceId') not in source_ids:
                errors.append('Unknown sourceId for ' + category + ' asset ' + row['id'])
            if not isinstance(row.get('name'), str) or not row['name'] or not isinstance(row.get('data'), dict):
                errors.append('Invalid normalized asset in ' + category + ': ' + row['id'])
                continue
            try:
                _safe_data(row['data'])
            except ValueError as exc:
                errors.append(str(exc))
        if rows != expected_assets[category]:
            errors.append('Merged assets.' + category + ' do not match ordered source snapshots')
    if registry.get('precedence') != 'later-source-wins':
        errors.append('Invalid precedence')
    if registry.get('overrides') != expected_overrides:
        errors.append('Overrides do not match ordered source snapshots')
    return errors


def _mcp_variables(text):
    try:
        defs = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError('Invalid get_variable_defs JSON: ' + str(exc)) from exc
    if not isinstance(defs, dict):
        raise ValueError('get_variable_defs output must be a JSON object of name to value')
    rows = []
    for name, value in defs.items():
        if not name or isinstance(value, (dict, list)) or value is None:
            raise ValueError('get_variable_defs entries must map a name to a scalar value')
        rows.append({'id': name, 'name': name, 'resolvedValue': value})
    _safe_data(rows, 'variables')
    return rows


def _variant_properties(name):
    """Parse a Figma variant name such as 'Size=Large, State=Hover'; None if it is not one."""
    pairs = [part.split('=', 1) for part in name.split(', ')]
    if any(len(pair) != 2 or not pair[0].strip() for pair in pairs):
        return None
    properties = {key.strip(): value.strip() for key, value in pairs}
    return properties if len(properties) == len(pairs) else None


def _mcp_metadata(text):
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)', text, re.I):
        raise ValueError('get_metadata output must not contain DOCTYPE or ENTITY declarations')
    # Figma layer names may hold control characters that XML 1.0 forbids.
    body, removed = _XML_CONTROL.subn('', re.sub(r'^\s*<\?xml[^>]*\?>', '', text))
    try:
        root = ElementTree.fromstring('<kkdesign-mcp-root>' + body + '</kkdesign-mcp-root>')
    except ElementTree.ParseError as exc:
        raise ValueError('Invalid get_metadata XML: ' + str(exc)) from exc
    found = {'components': [], 'componentSets': []}
    seen = set()
    notes = []
    inferred_sets = 0

    def kind(element):
        return _MCP_COMPONENT_TAGS.get(element.tag.lower().replace('-', '').replace('_', ''))

    def visit(element, set_id):
        nonlocal inferred_sets
        key = kind(element)
        children = list(element)
        # get_metadata has no component-set tag: a set is a frame whose children are all
        # variant-named components.
        if key is None and element.tag == 'frame' and children and all(
                kind(child) == 'components' and _variant_properties(child.get('name') or '')
                for child in children):
            key = 'componentSets'
            inferred_sets += 1
        identity, name = element.get('id'), element.get('name')
        if key:
            if not identity or not name:
                raise ValueError('get_metadata component requires native id and name attributes')
            if identity in seen:
                raise ValueError('get_metadata duplicate node id: ' + identity)
            seen.add(identity)
            row = {'id': identity, 'name': name}
            if key == 'components' and set_id:
                row['componentSetId'] = set_id
                properties = _variant_properties(name)
                if properties:
                    row['variantProperties'] = properties
            found[key].append(row)
            set_id = identity if key == 'componentSets' else None
        for child in children:
            visit(child, set_id)

    visit(root, None)
    if inferred_sets:
        notes.append(str(inferred_sets) + ' component sets were inferred from frames whose children are all '
                     'variant-named components; get_metadata has no component-set tag.')
    if removed:
        notes.append(str(removed) + ' control characters were removed from get_metadata layer names.')
    return found, notes


def capture_from_mcp(location, variables_text=None, metadata_text=None):
    """Build a figma-capture document from saved Figma MCP get_variable_defs/get_metadata output."""
    if variables_text is None and metadata_text is None:
        raise ValueError('Provide get_variable_defs and/or get_metadata output')
    _validate_declaration({'id': 'mcp', 'provider': 'figma', 'location': location}, 0)
    capture = {'schemaVersion': '1.0.0', 'kind': 'figma-capture', 'origin': 'figma-mcp',
               'fileKey': _figma_file_key(location), 'limitations': []}
    if metadata_text is not None:
        found, notes = _mcp_metadata(metadata_text)
        capture.update(found)
        capture['limitations'].append('Components come from a get_metadata selection subtree.')
        capture['limitations'].extend(notes)
    if variables_text is not None:
        capture['variables'] = {'variables': _mcp_variables(variables_text)}
    return capture


def _read_mcp_output(path, label):
    if path is None:
        return None
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(label + ' file is unavailable or a symlink')
    if path.stat().st_size > _MAX_RESPONSE:
        raise ValueError(label + ' exceeds 10 MiB limit')
    return path.read_bytes().decode('utf-8-sig')


def _load_json(path, label):
    path = Path(path)
    if path.is_symlink():
        raise ValueError(label + ' must not be a symlink')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise ValueError('Invalid ' + label + ' JSON: ' + str(exc)) from exc


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    scan = sub.add_parser('scan', help='Scan declared sources and print the source registry JSON')
    scan.add_argument('--config', required=True, help='source configuration JSON with a sources array')
    scan.add_argument('--base', help='directory that source locations resolve against (default: config directory)')
    validate = sub.add_parser('validate', help='Check a source registry and print pass/fail diagnostics')
    validate.add_argument('--registry', required=True, help='source registry JSON')
    mcp = sub.add_parser('capture-from-mcp',
                         help='Write a figma-capture file from saved Figma MCP tool output')
    mcp.add_argument('--location', required=True, help='canonical Figma design/file URL')
    mcp.add_argument('--variables', help='saved get_variable_defs output (JSON)')
    mcp.add_argument('--metadata', help='saved get_metadata output (XML)')
    mcp.add_argument('--out', required=True, help='new capture file to write; never overwritten')
    export = sub.add_parser('export-dtcg', help='Write registry tokens as DTCG 2025.10 tokens.json '
                                                  '(plus tokens.resolver.json for modifier modes)')
    export.add_argument('--registry', required=True, help='source registry JSON, such as design/sources.json')
    export.add_argument('--out', required=True, help='directory for the files; existing files are never overwritten')
    figma = sub.add_parser('figma-to-dtcg', help='Convert the Figma variables of a registry to DTCG 2025.10 '
                                                  'tokens.json, tokens.resolver.json and contexts/')
    figma.add_argument('--registry', required=True, help='registry JSON holding Figma variables (kit data or '
                                                         'data.records[].snapshot)')
    figma.add_argument('--out', required=True, help='directory for the files; existing files are never overwritten')
    args = parser.parse_args(argv)
    try:
        if args.command == 'figma-to-dtcg':
            tokens, resolver, contexts, skipped = figma_to_dtcg(_load_json(args.registry, 'registry'))
            documents = [('tokens.json', tokens)] + ([(RESOLVER_FILE, resolver)] if resolver else []) + \
                sorted(contexts.items())
            written = _write_new(Path(args.out), documents)
            print(json.dumps({'status': 'written', 'files': written,
                              'tokens': sum(1 for _ in _leaf_tokens(tokens)), 'skipped': skipped,
                              'next': 'Declare ' + args.out + ' as a local source (tokens.resolver.json) in '
                                      'design/sources.json, then scan.'},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == 'export-dtcg':
            tokens, resolver, skipped = export_dtcg(_load_json(args.registry, 'source registry'))
            out = Path(args.out)
            out.mkdir(parents=True, exist_ok=True)
            documents = [('tokens.json', tokens)] + ([(RESOLVER_FILE, resolver)] if resolver else [])
            for name, _ in documents:
                if (out / name).exists() or (out / name).is_symlink():
                    raise ValueError('Refusing to overwrite ' + name + ' in the output directory')
            written = []
            for name, document in documents:
                with (out / name).open('x', encoding='utf-8') as handle:
                    handle.write(json.dumps(document, ensure_ascii=False, indent=2) + '\n')
                written.append(name)
            print(json.dumps({'status': 'written', 'files': written, 'skipped': skipped}, ensure_ascii=False, indent=2))
            return 0
        if args.command == 'capture-from-mcp':
            capture = capture_from_mcp(args.location, _read_mcp_output(args.variables, 'Variables'),
                                       _read_mcp_output(args.metadata, 'Metadata'))
            out = Path(args.out)
            with out.open('x', encoding='utf-8') as handle:
                handle.write(json.dumps(capture, ensure_ascii=False, indent=2) + '\n')
            counts = {'components': len(capture.get('components', [])),
                      'componentSets': len(capture.get('componentSets', [])),
                      'variables': len(capture.get('variables', {}).get('variables', []))}
            notes = []
            if 'components' in capture and not counts['components'] + counts['componentSets']:
                notes.append('get_metadata output has no component definitions (only instances or frames); '
                             'read the page or frame that holds the library components.')
            print(json.dumps({'status': 'written', 'capture': str(out), **counts, 'notes': notes},
                             ensure_ascii=False, indent=2))
            return 0
        if args.command == 'scan':
            config_path = Path(args.config).absolute()
            base = Path(args.base) if args.base else config_path.parent
            if not base.is_dir():
                raise ValueError('Base directory is unavailable: ' + str(base))
            result = scan_sources(_load_json(config_path, 'source config'), base)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        errors = validate_registry(_load_json(args.registry, 'source registry'))
        print(json.dumps({'status': 'fail' if errors else 'pass', 'errors': errors},
                         ensure_ascii=False, indent=2))
        return int(bool(errors))
    except (ValueError, OSError, UnicodeError, subprocess.SubprocessError) as exc:
        print(json.dumps({'status': 'fail', 'errors': [str(exc)]}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
