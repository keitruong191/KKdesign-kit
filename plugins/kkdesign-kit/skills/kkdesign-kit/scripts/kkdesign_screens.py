#!/usr/bin/env python3
"""Index the screens and flows of a design file so agents find reference screens fast.

The index lives in ``design/screens.json``. It is built from design-tool metadata that the
agent saved in the project (today: Figma MCP ``get_metadata`` XML of one or more pages). A
section is a flow; a frame placed directly on a page or directly in a section is a screen.

``index`` compares a new scan with the stored index, keeps screens on pages that were not
scanned, relinks screens whose node id changed when the match is unique, marks screens that
are gone as ``missing`` and reports anything it cannot decide. It writes only with
``--write``. ``find`` searches the index by words or by flow and suggests where a new screen
of a flow can go; ``gaps`` lists the states each screen of a flow still lacks.
"""

import argparse
from datetime import date
import json
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import quote
from xml.etree import ElementTree

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from kkdesign_core import atomic_write_bytes, json_bytes  # noqa: E402

INDEX_PATH = 'design/screens.json'
SCHEMA_VERSION = '1.0.0'
_MAX_INPUT = 10 * 1024 * 1024
_XML_CONTROL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
_SEPARATORS = re.compile(r'\s+[·•|/–—-]\s+')
# Words in a screen name that say which state it shows. The kind groups them so a later
# coverage check can compare them with the design state checklist.
STATE_WORDS = {
    'loading': 'loading', 'skeleton': 'loading', 'refreshing': 'loading', 'deleting': 'loading',
    'sending': 'loading', 'uploading': 'loading', 'progress': 'loading',
    'empty': 'empty', 'no results': 'empty', 'no data': 'empty', 'first use': 'empty',
    'error': 'error', 'failed': 'error', 'failure': 'error', 'offline': 'error',
    'invalid': 'error', 'denied': 'error', 'warning': 'error',
    'success': 'success', 'done': 'success', 'completed': 'success', 'confirmed': 'success',
    'disabled': 'disabled', 'locked': 'disabled', 'inactive': 'disabled',
    'default': 'default', 'idle': 'default', 'initial': 'default',
    'checked': 'selection', 'unchecked': 'selection', 'selected': 'selection',
    'unselected': 'selection', 'expanded': 'selection', 'collapsed': 'selection',
    'filled': 'input', 'focused': 'input', 'typing': 'input',
    'dark': 'mode', 'light': 'mode', 'rtl': 'rtl',
}


def _today():
    return date.today().isoformat()


def _fold(text):
    """Lowercase, accent-free text for matching names typed in any language."""
    decomposed = unicodedata.normalize('NFKD', text or '')
    plain = ''.join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r'\s+', ' ', plain.replace('đ', 'd').replace('Đ', 'D')).strip().lower()


def screen_state(name):
    """Return {label, kind} when the last part of a screen name names a state, else None."""
    parts = [part.strip() for part in _SEPARATORS.split(name or '') if part.strip()]
    if len(parts) < 2:
        return None
    label = parts[-1]
    folded = _fold(label)
    for word in sorted(STATE_WORDS, key=len, reverse=True):
        if re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', folded):
            return {'label': label, 'kind': STATE_WORDS[word]}
    return None


# States checked by default: the per-screen states of the design state checklist. Color modes,
# long text and right-to-left are decided per task and rarely get their own frame.
DEFAULT_REQUIRED = ('loading', 'empty', 'error')


def state_kind(text):
    """Kind of a state written in words ('Error (offline)' -> 'error'); unknown words stay as typed."""
    folded = _fold(text)
    for word in sorted(STATE_WORDS, key=len, reverse=True):
        if re.search(r'(?<![a-z])' + re.escape(word) + r'(?![a-z])', folded):
            return STATE_WORDS[word]
    return folded


def base_name(name):
    """Screen name without its state part: 'Login · Error' -> 'Login'."""
    if not screen_state(name):
        return name
    parts = [part.strip() for part in _SEPARATORS.split(name) if part.strip()]
    return ' · '.join(parts[:-1])


def _number(element, key):
    try:
        value = float(element.get(key, '0'))
    except ValueError:
        return 0
    return int(value) if value.is_integer() else value


def _tag(element):
    return element.tag.lower().replace('-', '').replace('_', '')


def figma_file_key(location):
    from kkdesign_sources import _figma_file_key
    return _figma_file_key(location)


def figma_link(location, node_id):
    base = location.split('?', 1)[0].split('#', 1)[0]
    return base + '?node-id=' + quote(node_id.replace(':', '-'), safe='-;')


def parse_figma_metadata(text, location):
    """Read one saved get_metadata output into scopes, flows and screens.

    A ``canvas`` root is a page and its id is the scope. Output taken on a section or a frame
    has no page: the root node's id is the scope and the page stays unknown.
    """
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)', text, re.I):
        raise ValueError('get_metadata output must not contain DOCTYPE or ENTITY declarations')
    body = _XML_CONTROL.sub('', re.sub(r'^\s*<\?xml[^>]*\?>', '', text))
    try:
        root = ElementTree.fromstring('<kkdesign-screens-root>' + body + '</kkdesign-screens-root>')
    except ElementTree.ParseError as exc:
        raise ValueError('Invalid get_metadata XML: ' + str(exc)) from exc
    file_key = figma_file_key(location)
    result = {'scopes': [], 'flows': [], 'screens': []}
    seen = set()

    def ident(element):
        node_id, name = element.get('id'), element.get('name')
        if not node_id or name is None:
            raise ValueError('get_metadata ' + element.tag + ' requires id and name attributes')
        if node_id in seen:
            raise ValueError('get_metadata duplicate node id: ' + node_id)
        seen.add(node_id)
        return node_id, name

    def add_screen(element, page, scope, flow_id, path):
        node_id, name = ident(element)
        result['screens'].append({
            'tool': 'figma', 'fileKey': file_key, 'id': node_id, 'name': name, 'page': page,
            'flowId': flow_id, 'sectionPath': [part['name'] for part in path],
            'x': _number(element, 'x'), 'y': _number(element, 'y'),
            'width': _number(element, 'width'), 'height': _number(element, 'height'),
            'empty': len(list(element)) == 0, 'state': screen_state(name),
            'link': figma_link(location, node_id), 'scope': scope})

    def add_flow(element, page, scope, path, origin):
        node_id, name = ident(element)
        ox, oy = origin
        x, y = ox + _number(element, 'x'), oy + _number(element, 'y')
        result['flows'].append({
            'tool': 'figma', 'fileKey': file_key, 'id': node_id, 'name': name, 'page': page,
            'parentFlowId': path[-1]['id'] if path else None,
            'sectionPath': [part['name'] for part in path] + [name],
            'x': x, 'y': y, 'width': _number(element, 'width'), 'height': _number(element, 'height'),
            'link': figma_link(location, node_id), 'scope': scope})
        visit(element, page, scope, path + [{'id': node_id, 'name': name}], (x, y))

    def visit(container, page, scope, path, origin):
        for child in container:
            kind = _tag(child)
            if kind == 'section':
                add_flow(child, page, scope, path, origin)
            elif kind == 'frame':
                add_screen(child, page, scope, path[-1]['id'] if path else None, path)

    for element in root:
        kind = _tag(element)
        if kind in ('canvas', 'page'):
            node_id, name = ident(element)
            page = {'id': node_id, 'name': name}
            result['scopes'].append({'id': node_id, 'kind': 'page', 'name': name})
            visit(element, page, node_id, [], (0, 0))
        elif kind == 'section':
            result['scopes'].append({'id': element.get('id'), 'kind': 'section', 'name': element.get('name')})
            add_flow(element, None, element.get('id'), [], (0, 0))
        elif kind == 'frame':
            result['scopes'].append({'id': element.get('id'), 'kind': 'frame', 'name': element.get('name')})
            add_screen(element, None, element.get('id'), None, [])
    if not result['scopes']:
        raise ValueError('get_metadata output has no page, section or frame; '
                         'call get_metadata with the page id of a screens page')
    return result


def empty_index():
    return {'$schema': 'schemas/screen-index.schema.json', 'kind': 'screen-index',
            'schemaVersion': SCHEMA_VERSION, 'sources': [], 'flows': [], 'screens': []}


def load_index(project):
    path = Path(project) / INDEX_PATH
    if path.is_symlink():
        raise ValueError(INDEX_PATH + ' must not be a symlink')
    if not path.exists():
        return empty_index()
    try:
        index = json.loads(path.read_text(encoding='utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid ' + INDEX_PATH + ': ' + str(exc)) from exc
    errors = validate_index(index)
    if errors:
        raise ValueError(INDEX_PATH + ' is invalid: ' + '; '.join(errors))
    return index


def validate_index(index):
    """Checks beyond the JSON schema: unique ids and flow references."""
    if not isinstance(index, dict) or index.get('kind') != 'screen-index':
        return ['screen index must be an object with kind screen-index']
    errors = []
    for key in ('sources', 'flows', 'screens'):
        if not isinstance(index.get(key), list):
            errors.append(key + ' must be an array')
    if errors:
        return errors
    for key in ('flows', 'screens'):
        seen = set()
        for row in index[key]:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str):
                errors.append(key + ' entries need a string id')
                continue
            identity = (row.get('tool'), row.get('fileKey'), row['id'])
            if identity in seen:
                errors.append('duplicate ' + key[:-1] + ' id ' + row['id'])
            seen.add(identity)
    flows = {(row.get('tool'), row.get('fileKey'), row.get('id')) for row in index['flows'] if isinstance(row, dict)}
    for row in index['screens']:
        if isinstance(row, dict) and row.get('flowId') is not None and \
                (row.get('tool'), row.get('fileKey'), row['flowId']) not in flows:
            errors.append('screen ' + str(row.get('id')) + ' points to unknown flow ' + str(row['flowId']))
    return errors


def _summary(row):
    out = {'id': row['id'], 'name': row['name'], 'sectionPath': row.get('sectionPath', [])}
    if row.get('page'):
        out['page'] = row['page']['name']
    return out


def _unique_pairs(old_rows, new_rows, key):
    """Pair rows whose key is unique on both sides; return pairs and ambiguous groups."""
    old_by, new_by = {}, {}
    for row in old_rows:
        old_by.setdefault(key(row), []).append(row)
    for row in new_rows:
        new_by.setdefault(key(row), []).append(row)
    pairs, ambiguous = [], []
    for value, olds in old_by.items():
        news = new_by.get(value, [])
        if len(olds) == 1 and len(news) == 1:
            pairs.append((olds[0], news[0]))
        elif olds and news:
            ambiguous.append((olds, news))
    return pairs, ambiguous


def _page_id(row):
    return row['page']['id'] if row.get('page') else None


def _merge(old_rows, new_rows, in_scope, links, report, label, today, prune):
    """Merge one kind of row (flows or screens) of one file; returns the merged list."""
    new_by_id = {row['id']: row for row in new_rows}
    old_by_id = {row['id']: row for row in old_rows}
    merged = {}
    matched_old = set()

    def carry(old, new, reason=None):
        row = dict(new)
        row['status'] = 'present'
        row['firstSeen'] = old.get('firstSeen', today)
        row['lastSeen'] = today
        previous = list(old.get('previousIds', []))
        if old['id'] != new['id']:
            previous.append(old['id'])
            report['relinked'].append({'kind': label, 'from': old['id'], 'to': new['id'],
                                       'name': new['name'], 'reason': reason})
        else:
            changes = {}
            if old.get('name') != new['name']:
                changes['name'] = {'before': old.get('name'), 'after': new['name']}
            if old.get('sectionPath') != new['sectionPath']:
                changes['sectionPath'] = {'before': old.get('sectionPath'), 'after': new['sectionPath']}
            if old.get('status') == 'missing':
                changes['status'] = {'before': 'missing', 'after': 'present'}
            if changes:
                report['changed'].append({'kind': label, 'id': new['id'], 'changes': changes})
        row['previousIds'] = previous
        merged[new['id']] = row
        matched_old.add(old['id'])

    for old in old_rows:
        if old['id'] in new_by_id:
            carry(old, new_by_id[old['id']])
    for old_id, new_id in links:
        if old_id not in old_by_id:
            continue
        if old_id in matched_old or new_id not in new_by_id or new_id in merged:
            raise ValueError('--link ' + old_id + '=' + new_id + ' does not pair an unmatched '
                             + label + ' from the index with an unmatched one from this scan')
        carry(old_by_id[old_id], new_by_id[new_id], 'confirmed by user')

    scoped = [row for row in old_rows if row['id'] not in matched_old and in_scope(row, label)]
    fresh = [row for row in new_rows if row['id'] not in merged]
    rules = [('same name and section', lambda r: (r['name'], tuple(r['sectionPath']), _page_id(r)))]
    if label == 'screen':
        rules.append(('same section, position and size', lambda r: (
            tuple(r['sectionPath']), _page_id(r), r['x'], r['y'], r['width'], r['height'])))
    confirm = []
    for reason, key in rules:
        pairs, ambiguous = _unique_pairs(scoped, fresh, key)
        for old, new in pairs:
            carry(old, new, reason)
        scoped = [row for row in scoped if row['id'] not in matched_old]
        fresh = [row for row in fresh if row['id'] not in merged]
        for olds, news in ambiguous:
            confirm.extend((old, news, reason) for old in olds)
    # Same name in another section is a guess: names repeat across sections, so ask.
    for old in scoped:
        candidates = [row for row in fresh if row['name'] == old['name'] and _page_id(row) == _page_id(old)]
        if candidates:
            confirm.append((old, candidates, 'same name in another section'))
    reported = set()
    for old, candidates, reason in confirm:
        if old['id'] in matched_old or old['id'] in reported:
            continue
        candidates = [row for row in candidates if row['id'] not in merged]
        if candidates:
            reported.add(old['id'])
            report['needsConfirmation'].append({'kind': label, 'old': _summary(old), 'reason': reason,
                                                'candidates': [_summary(row) for row in candidates]})
    for old in scoped:
        if prune and old.get('status') == 'missing':
            report['pruned'].append({'kind': label, **_summary(old)})
            continue
        row = dict(old)
        if row.get('status') != 'missing':
            row['status'] = 'missing'
            row['missingSince'] = today
            report['missing'].append({'kind': label, **_summary(old)})
        merged[row['id']] = row
    for new in fresh:
        row = dict(new, status='present', firstSeen=today, lastSeen=today, previousIds=[])
        merged[new['id']] = row
        report['added'].append({'kind': label, **_summary(new)})
    for old in old_rows:
        if old['id'] not in matched_old and old['id'] not in merged and not in_scope(old, label):
            if prune and old.get('status') == 'missing':
                report['pruned'].append({'kind': label, **_summary(old)})
                continue
            merged[old['id']] = old
    for row in merged.values():
        if row.get('status') == 'present':
            row.pop('missingSince', None)
    return list(merged.values())


def build_index(index, location, scans, links=(), prune=False, today=None):
    """Merge parsed scans of one design file into index; return (new index, report)."""
    today = today or _today()
    file_key = figma_file_key(location)
    scopes, flows, screens = {}, [], []
    for scan in scans:
        for scope in scan['scopes']:
            if scope['id'] in scopes:
                raise ValueError('The same page, section or frame was given twice: ' + scope['id'])
            scopes[scope['id']] = scope
        flows.extend(scan['flows'])
        screens.extend(scan['screens'])
    ids = [row['id'] for row in flows + screens]
    if len(ids) != len(set(ids)):
        raise ValueError('The metadata files overlap: a node appears in more than one scan')
    report = {key: [] for key in ('added', 'relinked', 'changed', 'missing', 'needsConfirmation', 'pruned')}
    own = lambda row: row.get('tool') == 'figma' and row.get('fileKey') == file_key
    old_flows = {row['id']: row for row in index['flows'] if own(row)}
    # A scan of one known section (say, a flow just extended) is placed back where that section
    # sits: its page, its parent sections and its coordinates on the page.
    covered = set()
    flow_ids = {row['id'] for row in flows}
    for scope in scopes.values():
        anchor = old_flows.get(scope['id']) if scope['kind'] == 'section' else None
        if anchor is None:
            continue
        root = next(row for row in flows if row['id'] == scope['id'])
        dx, dy = anchor['x'] - root['x'], anchor['y'] - root['y']
        prefix = anchor['sectionPath'][:-1]
        for row in flows + screens:
            if row['scope'] != scope['id']:
                continue
            row['sectionPath'] = prefix + row['sectionPath']
            row['page'] = row['page'] or anchor.get('page')
            row['scope'] = anchor['scope']
            if row['id'] in flow_ids:
                row['x'], row['y'] = row['x'] + dx, row['y'] + dy
        root['parentFlowId'] = anchor.get('parentFlowId')
        covered.add(scope['id'])
        grew = True
        while grew:
            grew = False
            for row in old_flows.values():
                if row.get('parentFlowId') in covered and row['id'] not in covered:
                    covered.add(row['id']); grew = True
    pages = {scope_id for scope_id, scope in scopes.items() if scope['kind'] == 'page'}
    def in_scope(row, label):
        if row.get('scope') in scopes or _page_id(row) in pages:
            return True
        return (row['id'] if label == 'flow' else row.get('flowId')) in covered
    merged_flows = _merge([r for r in index['flows'] if own(r)], flows, in_scope, links, report,
                          'flow', today, prune)
    flow_map = {}
    for row in merged_flows:
        for previous in row.get('previousIds', []):
            flow_map[previous] = row['id']
    merged_screens = _merge([r for r in index['screens'] if own(r)], screens, in_scope, links, report,
                            'screen', today, prune)
    known_flows = {row['id'] for row in merged_flows}
    for row in merged_screens:
        if row.get('flowId') in flow_map:
            row['flowId'] = flow_map[row['flowId']]
        if row.get('flowId') is not None and row['flowId'] not in known_flows:
            row['flowId'] = None
    linked = {old for old, _ in links}
    seen_old = {item['from'] for item in report['relinked']}
    unused = sorted(linked - seen_old)
    if unused:
        raise ValueError('--link names ids that are not in the index for this file: ' + ', '.join(unused))
    sources = [row for row in index['sources'] if not (row.get('tool') == 'figma' and row.get('fileKey') == file_key)]
    previous = next((row for row in index['sources'] if row.get('tool') == 'figma' and row.get('fileKey') == file_key), None)
    scans_by_scope = {row['scope']: row for row in (previous or {}).get('scans', [])}
    for scope in scopes.values():
        scans_by_scope[scope['id']] = {'scope': scope['id'], 'kind': scope['kind'], 'name': scope['name'],
                                       'scannedAt': today}
    sources.append({'tool': 'figma', 'fileKey': file_key, 'location': location.split('?', 1)[0],
                    'scans': sorted(scans_by_scope.values(), key=lambda row: row['scope'])})
    result = empty_index()
    result['sources'] = sorted(sources, key=lambda row: (row['tool'], row['fileKey']))
    other = lambda rows: [r for r in rows if not own(r)]
    order = lambda row: (row.get('tool'), row.get('fileKey'), _page_id(row) or '', row.get('sectionPath', []),
                         row.get('y', 0), row.get('x', 0), row['id'])
    result['flows'] = sorted(other(index['flows']) + merged_flows, key=order)
    result['screens'] = sorted(other(index['screens']) + merged_screens, key=order)
    counts = {'flows': len([r for r in merged_flows if r['status'] == 'present']),
              'screens': len([r for r in merged_screens if r['status'] == 'present']),
              'missing': len([r for r in merged_flows + merged_screens if r['status'] == 'missing'])}
    return result, {'fileKey': file_key, 'scopes': list(scopes.values()), 'counts': counts, **report}


def _flow_members(index, flow_id):
    members, grew = {flow_id}, True
    while grew:
        grew = False
        for row in index['flows']:
            if row.get('parentFlowId') in members and row['id'] not in members:
                members.add(row['id']); grew = True
    return members


def _matching_flows(index, words, page, include_missing):
    words = _fold(words).split()
    return [row for row in index['flows']
            if (include_missing or row.get('status') != 'missing')
            and (page is None or (row.get('page') and _fold(page) in _fold(row['page']['name'])))
            and all(word in _fold(' '.join(row['sectionPath'])) for word in words)]


def placement(index, flow):
    """Where the next screen of a flow can go: right of its last screen, in section coordinates."""
    own = [row for row in index['screens'] if row.get('flowId') == flow['id'] and row.get('status') != 'missing'
           and row.get('fileKey') == flow.get('fileKey')]
    if not own:
        return {'relativeTo': flow['id'], 'x': 80, 'y': 80, 'width': None, 'height': None, 'gap': 80,
                'fitsInSection': True, 'note': 'The flow has no screens yet; size the frame from the platform profile.'}
    top = min(row['y'] for row in own)
    row_screens = sorted((row for row in own if abs(row['y'] - top) < 1), key=lambda row: row['x'])
    gaps = sorted(b['x'] - (a['x'] + a['width']) for a, b in zip(row_screens, row_screens[1:])
                  if b['x'] - (a['x'] + a['width']) > 0)
    gap = gaps[len(gaps) // 2] if gaps else 80
    sizes = {}
    for row in own:
        sizes[(row['width'], row['height'])] = sizes.get((row['width'], row['height']), 0) + 1
    width, height = max(sizes, key=lambda size: (sizes[size], size))
    x = max(row['x'] + row['width'] for row in own) + gap
    return {'relativeTo': flow['id'], 'x': x, 'y': top, 'width': width, 'height': height, 'gap': gap,
            'fitsInSection': x + width <= flow['width']}


def _compact(row):
    out = {key: row[key] for key in ('id', 'name', 'sectionPath', 'width', 'height', 'link', 'status')
           if key in row}
    if row.get('page'):
        out['page'] = row['page']['name']
    if row.get('state'):
        out['state'] = row['state']
    if row.get('empty'):
        out['empty'] = True
    return out


def find(index, query=None, flow=None, page=None, include_missing=False, limit=20):
    """Search screens by words, or return the flows whose name matches and their screens."""
    visible = lambda row: include_missing or row.get('status') != 'missing'
    on_page = lambda row: page is None or (row.get('page') and _fold(page) in _fold(row['page']['name']))
    if flow is not None:
        flows = _matching_flows(index, flow, page, include_missing)
        results = []
        for row in flows[:limit]:
            members = _flow_members(index, row['id'])
            screens = [_compact(s) for s in index['screens'] if s.get('flowId') in members and visible(s)]
            states = sorted({s['state']['kind'] for s in screens if s.get('state')})
            results.append({**{k: row[k] for k in ('id', 'name', 'sectionPath', 'x', 'y', 'width', 'height', 'link', 'status')},
                            'page': row['page']['name'] if row.get('page') else None,
                            'screens': screens, 'stateKinds': states, 'nextScreen': placement(index, row)})
        return {'flows': results, 'more': max(0, len(flows) - limit)}
    words = _fold(query or '').split()
    def score(row):
        name, path = _fold(row['name']), _fold(' '.join(row.get('sectionPath', [])))
        page_name = _fold(row['page']['name']) if row.get('page') else ''
        if not all(word in name + ' ' + path + ' ' + page_name for word in words):
            return None
        return sum(2 if word in name else 1 for word in words)
    hits = []
    for row in index['screens']:
        if visible(row) and on_page(row):
            value = score(row)
            if value is not None:
                hits.append((value, row))
    hits.sort(key=lambda item: -item[0])
    return {'screens': [_compact(row) for _, row in hits[:limit]], 'more': max(0, len(hits) - limit)}


def _kinds(values):
    kinds = []
    for value in values or []:
        text = value if isinstance(value, str) else next(
            (value[key] for key in ('state', 'name', 'id', 'label') if isinstance(value, dict) and isinstance(value.get(key), str)), None)
        if text and state_kind(text) not in kinds:
            kinds.append(state_kind(text))
    return kinds


def task_states(project, task_id):
    """Required and not-applicable state kinds recorded in a task."""
    path = Path(project) / 'design/tasks' / task_id / 'task.json'
    if not re.fullmatch(r'[A-Za-z0-9._-]+', task_id) or path.is_symlink() or not path.is_file():
        raise ValueError('Task is unavailable: ' + task_id)
    task = json.loads(path.read_text(encoding='utf-8'))
    states = task.get('states') if isinstance(task, dict) else None
    if not isinstance(states, dict):
        raise ValueError('Task ' + task_id + ' has no states block')
    return _kinds(states.get('required')), _kinds(states.get('notApplicable'))


def gaps(index, flow, page=None, required=None, not_applicable=(), source='default'):
    """For each screen of the matching flows, the required state kinds it has no frame for."""
    required = list(required) if required else list(DEFAULT_REQUIRED)
    required = [kind for kind in required if kind not in not_applicable]
    results = []
    for row in _matching_flows(index, flow, page, False):
        members = _flow_members(index, row['id'])
        groups = {}
        for screen in index['screens']:
            if screen.get('flowId') in members and screen.get('status') != 'missing':
                groups.setdefault(base_name(screen['name']), []).append(screen)
        screens = []
        for base, members_rows in groups.items():
            kinds = {s['state']['kind'] if s.get('state') else 'default' for s in members_rows}
            screens.append({
                'screen': base,
                'states': [{'id': s['id'], 'name': s['name'], 'kind': s['state']['kind'] if s.get('state') else 'default',
                            **({'empty': True} if s.get('empty') else {})} for s in members_rows],
                'missing': [kind for kind in required if kind not in kinds]})
        results.append({'id': row['id'], 'name': row['name'], 'sectionPath': row['sectionPath'], 'link': row['link'],
                        'screens': screens,
                        'placeholders': [s['name'] for group in groups.values() for s in group if s.get('empty')],
                        'nextScreen': placement(index, row)})
    return {'required': required, 'requiredFrom': source, 'notApplicable': list(not_applicable), 'flows': results,
            'notes': ['A missing state is a question, not a verdict: confirm with the task or the user which states '
                      'this flow needs before designing them.',
                      'States are read from screen names; a state drawn inside a frame without its own name is not seen.']}


def _read_input(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Metadata file is unavailable or a symlink: ' + str(path))
    if path.stat().st_size > _MAX_INPUT:
        raise ValueError('Metadata file exceeds 10 MiB limit: ' + str(path))
    return path.read_bytes().decode('utf-8-sig')


def _link_pairs(values):
    pairs = []
    for value in values or []:
        old, sep, new = value.partition('=')
        if not sep or not old or not new:
            raise ValueError('--link takes OLD_ID=NEW_ID')
        pairs.append((old.strip(), new.strip()))
    return pairs


def main(argv=None):
    # Screen names are often not ASCII; a Windows console code page cannot print them.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    index = sub.add_parser('index', help='Compare saved get_metadata output with design/screens.json')
    index.add_argument('--project', required=True)
    index.add_argument('--location', required=True, help='Figma design URL of the file the metadata came from')
    index.add_argument('--metadata', required=True, action='append',
                       help='saved get_metadata XML of a screens page; repeat for more pages')
    index.add_argument('--link', action='append', help='OLD_ID=NEW_ID: pair a screen or flow the user confirmed')
    index.add_argument('--prune', action='store_true', help='drop entries that were already missing and still are')
    index.add_argument('--write', action='store_true', help='write design/screens.json (default: report only)')
    find_cmd = sub.add_parser('find', help='Search indexed screens by words, or list a flow and its screens')
    find_cmd.add_argument('--project', required=True)
    group = find_cmd.add_mutually_exclusive_group(required=True)
    group.add_argument('--query', help='words in the screen name, section or page')
    group.add_argument('--flow', help='words in the flow (section) name')
    find_cmd.add_argument('--page', help='only this page (part of its name)')
    find_cmd.add_argument('--include-missing', action='store_true')
    find_cmd.add_argument('--limit', type=int, default=20)
    gaps_cmd = sub.add_parser('gaps', help='List the states each screen of a flow still lacks')
    gaps_cmd.add_argument('--project', required=True)
    gaps_cmd.add_argument('--flow', required=True, help='words in the flow (section) name')
    gaps_cmd.add_argument('--page', help='only this page (part of its name)')
    source = gaps_cmd.add_mutually_exclusive_group()
    source.add_argument('--task', help='take required and not-applicable states from this task')
    source.add_argument('--require', help='comma-separated states, e.g. loading,empty,error,success')
    validate = sub.add_parser('validate', help='Check design/screens.json')
    validate.add_argument('--project', required=True)
    args = parser.parse_args(argv)
    try:
        project = Path(args.project).absolute()
        if not (project / 'design').is_dir() or (project / 'design').is_symlink():
            raise ValueError('Project has no design directory; run init first')
        if args.command == 'validate':
            from kkdesign_project import validate_screen_index
            errors = validate_screen_index(project)
            print(json.dumps({'status': 'fail' if errors else 'pass', 'errors': errors}, ensure_ascii=False, indent=2))
            return int(bool(errors))
        current = load_index(project)
        if args.command == 'find':
            print(json.dumps(find(current, args.query, args.flow, args.page, args.include_missing,
                                  max(1, args.limit)), ensure_ascii=False, indent=2))
            return 0
        if args.command == 'gaps':
            if args.task:
                required, skipped = task_states(project, args.task)
                source = 'task ' + args.task if required else 'default (task ' + args.task + ' lists no required states)'
                result = gaps(current, args.flow, args.page, required, skipped, source)
            elif args.require:
                result = gaps(current, args.flow, args.page, _kinds(args.require.split(',')), (), 'option')
            else:
                result = gaps(current, args.flow, args.page)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        scans = [parse_figma_metadata(_read_input(path), args.location) for path in args.metadata]
        result, report = build_index(current, args.location, scans, _link_pairs(args.link), args.prune)
        if args.write:
            atomic_write_bytes(project / INDEX_PATH, json_bytes(result))
        print(json.dumps({'status': 'written' if args.write else 'preview', 'index': INDEX_PATH, **report},
                         ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, UnicodeError) as exc:
        print(json.dumps({'status': 'fail', 'errors': [str(exc)]}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
