#!/usr/bin/env python3
"""Which web component uses which: JSX reading for the code index, and the component tree.

``read_file`` lists what each exported component of one JSX/TSX file renders, ``link``
turns those names into component ids, and the rest answers ``kkdesign_code tree`` from an
index: what a component is made of, and where it is used. Reading is static and uses
patterns, not a compiler. Relations say which component uses which, not how elements nest
or in what order they show on screen.
"""

import difflib
from pathlib import PurePosixPath
import re

from kkdesign_conform import IMPORT, JSX_ELEMENT, _glob, _js_scan
import kkdesign_native as native

DEFAULT_DEPTH = 4
OVERVIEW_LIMIT = 20
FILE_SUFFIXES = ('.jsx', '.tsx')
LIMITATION = ('Component relations come from JSX tags in .jsx/.tsx files; components passed as props '
              '(icon={Star}), loaded with lazy() or dynamic(), or chosen at run time (<Comp>) are not read')

_TOP_LEVEL = re.compile(r'(?m)^(?:export|import|(?:async\s+)?function|const|let|var|class|type|interface|enum)\b')
_DECLARATION = re.compile(r'(?:export\s+(?:default\s+)?)?(?:(?:async\s+)?function\s*\*?\s*|(?:const|let|var|class)\s+)'
                          r'([A-Za-z_$][\w$]*)')
_ANONYMOUS_DEFAULT = re.compile(r'export\s+default\s+(?:async\s+)?(?:function\s*\(|class\s*(?:extends\b|\{)|\(|'
                                r'[a-z_$][\w$]*\s*=>|[\w$.]+\s*(?:<[^()]*>)?\(\s*(?:async\s+)?(?:function\b|\())')
_DEFAULT_NAME = re.compile(r'(?m)^\s*export\s+default\s+(?:(?:async\s+)?function\s*\*?\s*|class\s+|(?:[\w.]+\(\s*)*)'
                           r'([A-Z]\w*)')
_DEFAULT_IN_LIST = re.compile(r'([A-Z]\w*)\s+as\s+default\b')
_MEMBER = re.compile(r'\.([A-Z][\w$]*)')
_IDENTIFIER = re.compile(r'(?<![\w$.])[A-Za-z_$][\w$]*(?![\w$])')
_JSX_TEXT = re.compile(r'(?<!=)>([^<>{}()=;]*)<(?=[/A-Za-z>])')
_LOCAL_MODULE = ('.', '/', '~/', '@/', '#')


class RelationError(ValueError):
    """A component that the index does not hold, or a name that fits several."""


# ---------------------------------------------------------------- reading one file

def _imports(clean):
    """Local name -> (module, imported name); ``default`` and ``*`` stand for those import forms."""
    result = {}
    for match in IMPORT.finditer(clean):
        clause, module = match.group(1), match.group(3)
        default, _, rest = clause.partition('{')
        for part in default.split(','):
            part = part.strip()
            if part.startswith('* as '):
                result[part[5:].strip()] = (module, '*')
            elif part:
                result[part] = (module, 'default')
        for part in rest.partition('}')[0].split(','):
            part = part.strip()
            if part and not part.startswith('type '):
                names = re.split(r'\s+as\s+', part)
                result[names[-1].strip()] = (module, names[0].strip())
    return result


def _without_strings(clean, strings):
    """The text with string bodies blanked, same length, so ``"use <Carousel />"`` is no element.

    An apostrophe in JSX text (``don't``) looks like a quote to the scanner. Such a quote
    follows a letter or a tag, so its "body" is kept: it may hold real elements.
    """
    chars = list(clean)
    for quote, start, body in strings:
        before = clean[max(0, start - 40):start - 1].rstrip()
        if quote == '`':
            literal = '${' not in body
        else:
            literal = not (clean[start - 2:start - 1].isalnum() or (before.endswith('>') and not before.endswith('=>')))
        if literal:
            chars[start:start + len(body)] = [char if char == '\n' else ' ' for char in body]
    return ''.join(chars)


def _page_name(rel):
    path = PurePosixPath(rel)
    stem = path.parent.name if path.stem == 'index' and path.parent.name else path.stem
    words = [word for word in re.split(r'[^A-Za-z0-9]+', stem) if word]
    return ''.join(word[:1].upper() + word[1:] for word in words) or 'Page'


def read_file(text, rel, name_default=False):
    """Exported components of one file with what they render.

    Returns ``{'components': [{name, offset, uses}], 'default': name or None}``; ``uses``
    holds ``('local', name)`` and ``('import', module, name)``. What a private helper of the
    file renders counts for the exported component that refers to it. ``name_default`` also
    names an anonymous default export after its file.
    """
    clean, strings = _js_scan(text)
    code = _without_strings(clean, strings)
    words = _JSX_TEXT.sub(lambda match: '>' + ' ' * len(match.group(1)) + '<', code)
    imports = _imports(clean)
    exported = {}
    for name, offset in native.components(clean, 'js'):
        exported.setdefault(offset, name)
    starts = [match.start() for match in _TOP_LEVEL.finditer(clean)]
    segments, rows, default = {}, [], None
    for start, end in zip(starts, starts[1:] + [len(clean)]):
        match = _DECLARATION.match(clean, start)
        body = {'tags': set(), 'start': start, 'end': end}
        for tag in JSX_ELEMENT.finditer(code, start, end):
            member = _MEMBER.match(clean, tag.end(1))
            body['tags'].add((tag.group(1), member.group(1) if member else None))
        if match and match.group(1) not in ('function', 'class', 'extends'):
            segments.setdefault(match.group(1), body)
            name = exported.get(match.start(1))
            if name:
                rows.append({'name': name, 'local': match.group(1), 'offset': match.start(1)})
        elif name_default and _ANONYMOUS_DEFAULT.match(clean, start) and (
                body['tags'] or re.search(r'(?<![\w$.)\]])<[a-z>]', clean[start:end])):
            default = _page_name(rel)
            segments.setdefault(None, body)
            rows.append({'name': default, 'local': None, 'offset': start})
    if default is None:
        names = [match.group(1) for match in _DEFAULT_NAME.finditer(clean)] + _DEFAULT_IN_LIST.findall(clean)
        by_local = {row['local']: row['name'] for row in rows}
        default = next((by_local[name] for name in names if name in by_local), None)
    public = {row['local']: row['name'] for row in rows}

    def collect(local, seen):
        body, uses = segments[local], set()
        for name, member in body['tags']:
            if name in public:
                uses.add(('local', public[name]))
            elif name in imports:
                module, original = imports[name]
                if original == '*':
                    if member:
                        uses.add(('import', module, member))
                else:
                    uses.add(('import', module, original, name))
        for match in _IDENTIFIER.finditer(words, body['start'], body['end']):
            helper = match.group(0)
            if helper in segments and helper not in public and helper not in seen:
                seen.add(helper)
                uses |= collect(helper, seen)
        return uses

    for row in rows:
        row['uses'] = collect(row['local'], {row['local']}) - {('local', row['name'])}
    return {'components': rows, 'default': default}


# ---------------------------------------------------------------- linking names to ids

def _module_files(module, rel, files, by_stem):
    """Indexed files an import may mean; alias imports (@/x) match on the end of the path."""
    if module.startswith('.'):
        parts = list(PurePosixPath(rel).parent.parts)
        for part in module.split('/'):
            if part == '..':
                if not parts:
                    return []
                parts.pop()
            elif part not in ('.', ''):
                parts.append(part)
        wanted, exact = '/'.join(parts), True
    else:
        wanted, exact = module.lstrip('~@#').lstrip('/'), False
    endings = [wanted] + [wanted + suffix for suffix in FILE_SUFFIXES] + [
        wanted + '/index' + suffix for suffix in FILE_SUFFIXES]
    if exact:
        return [name for name in endings if name in files]
    near = by_stem.get(PurePosixPath(wanted).name, []) + by_stem.get(PurePosixPath(wanted).stem, [])
    found = [name for name in dict.fromkeys(near) if any(name == ending or name.endswith('/' + ending) for ending in endings)]
    shortest = min((name.count('/') for name in found), default=0)  # @/x is src/x before src/app/home/x
    return [name for name in found if name.count('/') == shortest]


def link(files, modules=()):
    """Resolve the uses of every file; returns ``{(file, name): (ids, packages)}`` and how many had no match.

    ``files`` maps a file to its ``read_file`` result, whose components carry an ``id`` when
    they are in the index. An import whose file does not declare the name (a barrel file)
    falls back to the only indexed component of that name.
    """
    ids, by_name = {}, {}
    for rel, data in files.items():
        for row in data['components']:
            if row.get('id'):
                ids[(rel, row['name'])] = row['id']
                by_name.setdefault(row['name'], []).append(row['id'])
    by_stem = {}
    for rel in files:
        path = PurePosixPath(rel)
        for word in {path.stem} | ({path.parent.name} if path.stem == 'index' else set()):
            by_stem.setdefault(word, []).append(rel)
    result, missed = {}, 0

    def target(rel, use):
        if use[0] == 'local':
            return ids.get((rel, use[1]))
        module, name = use[1], use[2]
        found = set()
        for candidate in _module_files(module, rel, files, by_stem):
            wanted = files[candidate]['default'] if name == 'default' else name
            if (candidate, wanted) in ids:
                found.add(ids[(candidate, wanted)])
        if not found:
            found = set(by_name.get(use[3] if name == 'default' else name, []))
        return found.pop() if len(found) == 1 else None

    for rel, data in files.items():
        for row in data['components']:
            uses, packages = set(), set()
            for use in row['uses']:
                near = use[0] == 'local' or use[1].startswith(_LOCAL_MODULE)
                identifier = target(rel, use) if near else None
                if identifier:
                    uses.add(identifier)
                elif use[0] == 'import' and any(_glob(use[1], pattern) for pattern in modules):
                    packages.add(use[1] + '#' + (use[3] if use[2] == 'default' else use[2]))
                elif near:
                    missed += 1
            uses.discard(row.get('id'))
            result[(rel, row['name'])] = (sorted(uses), sorted(packages))
    return result, missed


# ---------------------------------------------------------------- the tree

class Graph:
    """Relations of an index, both ways. Package components appear as ``module#Name``."""

    def __init__(self, index):
        self.rows = {row['id']: row for row in index.get('components') or []}
        self.known = [identifier for identifier, row in self.rows.items() if 'uses' in row]
        self.uses = {identifier: list(row.get('uses') or []) + list(row.get('packageUses') or [])
                     for identifier, row in self.rows.items()}
        self.used_by = {}
        for identifier, targets in self.uses.items():
            for item in targets:
                self.used_by.setdefault(item, []).append(identifier)
        for table in (self.uses, self.used_by):
            for identifier in table:
                table[identifier].sort(key=lambda item: (self.name(item), item))

    def name(self, identifier):
        return self.rows[identifier]['name'] if identifier in self.rows else identifier.rpartition('#')[2]

    def is_page(self, identifier):
        return self.rows.get(identifier, {}).get('role') == 'page'

    def find(self, query):
        """The one id a name, id or file path means."""
        everything = list(self.rows) + [item for item in self.used_by if item not in self.rows]
        if query in everything:
            return query
        for same in (lambda item: self.name(item) == query,
                     lambda item: self.rows.get(item, {}).get('file') == query,
                     lambda item: self.name(item).lower() == query.lower()):
            found = sorted(item for item in everything if same(item))
            if len(found) == 1:
                return found[0]
            if found:
                raise RelationError('%s fits several components; use one of these ids: %s'
                                    % (query, ', '.join(found[:20])))
        close = difflib.get_close_matches(query, sorted({self.name(item) for item in everything}), 5)
        raise RelationError('%s is not in the code index%s' % (query, '; did you mean ' + ', '.join(close) + '?'
                                                               if close else ''))

    def node(self, identifier):
        row = self.rows.get(identifier)
        if row is None:
            return {'id': identifier, 'name': self.name(identifier), 'package': identifier.rpartition('#')[0]}
        result = {key: row[key] for key in ('id', 'name', 'file', 'line', 'role') if key in row}
        if 'uses' not in row:
            result['notRead'] = True
        return result

    def tree(self, identifier, reverse=False, depth=DEFAULT_DEPTH):
        """Nested nodes; a branch shown before is marked ``repeated``, one cut by depth ``more``."""
        table, shown = (self.used_by if reverse else self.uses), set()

        def build(item, level):
            node, children = self.node(item), table.get(item, [])
            if not children:
                return node
            if item in shown:
                node['repeated'] = True
            elif level >= depth:
                node['more'] = len(children)
            else:
                shown.add(item)
                node['children'] = [build(child, level + 1) for child in children]
            return node

        return build(identifier, 0)

    def reach(self, identifier):
        """Every component that uses this one, directly or through others."""
        seen, queue = set(), [identifier]
        while queue:
            for item in self.used_by.get(queue.pop(), []):
                if item not in seen and item != identifier:
                    seen.add(item)
                    queue.append(item)
        return seen

    def overview(self):
        tops = [item for item in self.known if self.uses[item] and not self.used_by.get(item)]
        tops.sort(key=lambda item: (self.name(item), item))
        shared = sorted(self.used_by, key=lambda item: (-len(self.used_by[item]), self.name(item), item))
        pages = [item for item in tops if self.is_page(item)]
        others = [item for item in tops if not self.is_page(item)]
        return {'pages': [dict(self.node(item), uses=len(self.uses[item])) for item in pages],
                'notUsed': [dict(self.node(item), uses=len(self.uses[item])) for item in others[:OVERVIEW_LIMIT]],
                'notUsedCount': len(others),
                'mostUsed': [dict(self.node(item), usedBy=len(self.used_by[item]))
                             for item in shared[:OVERVIEW_LIMIT]]}


def query(index, component=None, used_by=None, depth=DEFAULT_DEPTH):
    """The answer of ``kkdesign_code tree`` as data."""
    if component and used_by:
        raise RelationError('Give --component or --used-by, not both')
    if depth < 1:
        raise RelationError('--depth must be 1 or more')
    graph = Graph(index)
    if not graph.known:
        raise RelationError('The code index has no component relations: they are read from web roots only, by '
                            'kkdesign_code index --write from this version on')
    if used_by:
        identifier = graph.find(used_by)
        reached = graph.reach(identifier)
        return {'view': 'usedBy', 'direct': len(graph.used_by.get(identifier, [])), 'total': len(reached),
                'pages': sorted(item for item in reached if graph.is_page(item)),
                'tree': graph.tree(identifier, True, depth)}
    if component:
        return {'view': 'uses', 'tree': graph.tree(graph.find(component), False, depth)}
    return {'view': 'overview', **graph.overview()}


def _label(node, place=False):
    text = node['name']
    if node.get('package'):
        text += '  (%s)' % node['package']
    elif place or node.get('role'):
        text += '  %s:%s' % (node.get('file'), node.get('line'))
    if node.get('repeated'):
        text += ' (*)'
    if node.get('more'):
        text += ' (+%d)' % node['more']
    return text


def _branches(node, prefix=''):
    children = node.get('children', [])
    for number, child in enumerate(children, 1):
        last = number == len(children)
        yield prefix + ('└─ ' if last else '├─ ') + _label(child)
        yield from _branches(child, prefix + ('   ' if last else '│  '))


def _marks(node):
    found = {key for key in ('repeated', 'more') if node.get(key)}
    for child in node.get('children', []):
        found |= _marks(child)
    return found


def text(result):
    """The answer as text, with the tree drawn in box characters."""
    if result['view'] == 'overview':
        lines = ['Pages and other components outside the component folders, not used by another one:']
        lines += ['  %s  uses %d' % (_label(node, True), node['uses']) for node in result['pages']] or ['  none']
        lines += ['', 'Component-folder components with parts, not seen in use (%d):' % result['notUsedCount']]
        lines += ['  %s  uses %d' % (_label(node, True), node['uses']) for node in result['notUsed']] or ['  none']
        if result['notUsedCount'] > len(result['notUsed']):
            lines.append('  ... %d more' % (result['notUsedCount'] - len(result['notUsed'])))
        lines += ['', 'Used in the most places:']
        lines += ['  %s  used by %d' % (_label(node, True), node['usedBy']) for node in result['mostUsed']] or ['  none']
        return '\n'.join(lines) + '\n'
    tree, lines = result['tree'], []
    if result['view'] == 'usedBy':
        lines += ['%s is used directly by %d and in total by %d component(s), %d of them outside the component folders.'
                  % (tree['name'], result['direct'], result['total'], len(result['pages'])), '']
    lines.append(_label(tree, True))
    lines.extend(_branches(tree))
    if tree.get('notRead'):
        lines += ['', 'What this component uses was not read (only .jsx/.tsx files are).']
    elif not tree.get('children') and result['view'] == 'uses':
        lines.append('No indexed component inside.')
    marks = _marks(tree)
    if marks:
        lines.append('')
    if 'repeated' in marks:
        lines.append('(*) shown above')
    if 'more' in marks:
        lines.append('(+N) N more below; raise --depth')
    return '\n'.join(lines) + '\n'
