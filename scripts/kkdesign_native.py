#!/usr/bin/env python3
"""Static readers for Swift, Kotlin and JS/TS source, shared by kkdesign_code and kkdesign_conform.

Nothing is executed, imported or built: the text is scanned with small hand-written lexers
and regular expressions. Results are heuristic, so callers mark what they read from here as
such and list what is left out. Only the Python standard library is used.
"""

import re

LANGUAGES = ('swift', 'kotlin')
NUMBER = r'(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?'
DIMENSION_WORDS = frozenset((
    'space', 'spaces', 'spacing', 'spacings', 'spacer', 'spacers', 'padding', 'paddings', 'inset', 'insets',
    'margin', 'margins', 'gap', 'gaps', 'gutter', 'gutters', 'radius', 'radii', 'corner', 'corners', 'layout',
    'metrics', 'metric', 'size', 'sizes', 'dimension', 'dimensions', 'dimens', 'grid'))
# Words that mark a number as app logic, not a UI length: pageSize, displayLimit, maxPixelSize,
# streamingBatchSize. A dimension word in the same name does not save it.
NON_UI_WORDS = frozenset((
    'page', 'pages', 'paging', 'pagination', 'limit', 'limits', 'count', 'counts', 'batch', 'batches', 'buffer',
    'cache', 'capacity', 'retry', 'retries', 'timeout', 'interval', 'duration', 'delay', 'threshold', 'pixel',
    'pixels', 'byte', 'bytes', 'chunk', 'chunks', 'queue', 'pool', 'results', 'fetch', 'prefetch',
    'stream', 'streaming', 'upload', 'download', 'file', 'memory', 'disk'))
SCHEME_CALLS = {'lightColorScheme': 'default', 'darkColorScheme': 'dark', 'lightColors': 'default',
                'darkColors': 'dark'}

_CONTAINER = re.compile(r'(?<![\w.])(enum|struct|class|extension|object|interface|protocol)\b\s*([A-Za-z_][\w.]*)?')
_BLOCK_KEYWORD = re.compile(r'(?<![\w.])(?:enum|struct|class|extension|object|interface|protocol|func|fun|init|var|'
                            r'let|val|get|set|willSet|didSet|if|else|for|while|switch|when|do|catch|guard|return|'
                            r'try|in|defer)\b|=')
_SWIFT_DECLARATION = re.compile(
    r'(?m)(?:^|(?<=[{;]))[ \t]*(?:@[\w.]+(?:\([^)\n]*\))?\s+)*(?:(?:public|private|fileprivate|internal|open|static|class|final|'
    r'nonisolated|lazy)(?:\([^)\n]*\))?\s+)*(let|var)\s+([A-Za-z_]\w*)\s*(?::\s*([\w.<>?\[\] ]+?))?\s*=(?!=)\s*')
_KOTLIN_DECLARATION = re.compile(
    r'(?m)(?:^|(?<=[{;]))[ \t]*(?:@[\w.:]+(?:\([^)\n]*\))?\s+)*(?:(?:public|private|internal|protected|const|override|inline|'
    r'actual|expect)\s+)*(val|var)\s+([A-Za-z_]\w*)\s*(?::\s*([\w.<>?]+))?\s*=(?!=)\s*')
_SWIFT_COLOR_CALL = re.compile(r'(?<![\w.])(?:SwiftUI\.|UIKit\.|AppKit\.)?(Color|UIColor|NSColor)(?:\.init)?\s*\(|'
                               r'(#colorLiteral)\s*\(')
_KOTLIN_COLOR_CALL = re.compile(r'(?<![\w.])(?:androidx\.compose\.ui\.graphics\.)?(Color)\s*\(|'
                                r'(?<![\w.])(colorResource)\s*\(')
_IDENTIFIER_PATH = re.compile(r'^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*$')
_KOTLIN_CHAR = re.compile(r"'(?:\\.|\\u[0-9a-fA-F]{4}|[^'\\\n])'")


# ---------------------------------------------------------------- lexing

def _skip_string(text, index):
    """Index just after the string literal that starts at index (", \"\"\" or a Kotlin char)."""
    size = len(text)
    if text.startswith('"""', index):
        end = text.find('"""', index + 3)
        return size if end < 0 else end + 3
    if text[index] == "'":
        match = _KOTLIN_CHAR.match(text, index)
        return match.end() if match else index + 1
    position = index + 1
    while position < size and text[position] not in '"\n':
        position += 2 if text[position] == '\\' else 1
    return position + 1


def blank_comments(text):
    """Same-length copy of Swift/Kotlin source with comments blanked; newlines and strings kept.

    Block comments nest in both languages.
    """
    chars, index, size = list(text), 0, len(text)

    def blank(low, high):
        for position in range(low, min(high, size)):
            if chars[position] != '\n':
                chars[position] = ' '

    while index < size:
        char = text[index]
        if char in '"\'':
            index = _skip_string(text, index)
        elif text.startswith('//', index):
            end = text.find('\n', index)
            end = size if end < 0 else end
            blank(index, end)
            index = end
        elif text.startswith('/*', index):
            depth, position = 1, index + 2
            while position < size and depth:
                if text.startswith('/*', position):
                    depth, position = depth + 1, position + 2
                elif text.startswith('*/', position):
                    depth, position = depth - 1, position + 2
                else:
                    position += 1
            blank(index, position)
            index = position
        else:
            index += 1
    return ''.join(chars)


def matching(text, open_index):
    """Index just after the bracket that closes the one at open_index, or None."""
    depth, index, size = 0, open_index, len(text)
    while index < size:
        char = text[index]
        if char in '"\'':
            index = _skip_string(text, index)
            continue
        if char in '([{':
            depth += 1
        elif char in ')]}':
            depth -= 1
            if depth == 0:
                return index + 1
        index += 1
    return None


def split_args(text, offset=0):
    """Top-level arguments of a call: (label or None, value text, absolute value offset).

    Swift labels are ``label: value``; Kotlin named arguments are ``name = value``.
    """
    parts, depth, start, index, size = [], 0, 0, 0, len(text)
    while index <= size:
        char = text[index] if index < size else ','
        if index < size and char in '"\'':
            index = _skip_string(text, index)
            continue
        if char in '([{':
            depth += 1
        elif char in ')]}':
            depth -= 1
        elif char == ',' and depth == 0:
            raw = text[start:index]
            if raw.strip():
                lead = len(raw) - len(raw.lstrip())
                body = raw.strip()
                label = None
                match = re.match(r'([A-Za-z_]\w*)\s*(?::(?!:)|=(?!=))\s*', body)
                if match:
                    label, body_offset = match.group(1), match.end()
                else:
                    body_offset = 0
                parts.append((label, body[body_offset:], offset + start + lead + body_offset))
            start = index + 1
        index += 1
    return parts


def number_value(text):
    """A plain number, ``0x24``, ``36/255`` or ``0.5f``; None for anything else."""
    text = text.strip()
    if re.fullmatch(r'0[xX][0-9a-fA-F]+', text):
        return float(int(text, 16))
    match = re.fullmatch(r'(' + NUMBER + r')[fFdD]?\s*(?:/\s*(' + NUMBER + r')[fFdD]?)?', text)
    if not match:
        return None
    value = float(match.group(1))
    if match.group(2):
        divisor = float(match.group(2))
        if not divisor:
            return None
        value /= divisor
    return value


def _is_float(text):
    return bool(re.search(r'[.eEfF/]', text.strip()))


def hex_color(red, green, blue, alpha=1.0):
    """#rrggbb or #rrggbbaa from 0-255 channels and a 0-1 alpha."""
    def channel(value):
        return '%02x' % max(0, min(255, int(round(value))))
    text = '#' + channel(red) + channel(green) + channel(blue)
    if alpha < 0.999:
        text += channel(alpha * 255)
    return text


def _hex_digits(digits, argb=False):
    digits = digits.lower()
    if len(digits) == 3:
        digits = ''.join(char * 2 for char in digits)
    if len(digits) == 8 and argb:
        digits = digits[2:] + digits[:2]
    if len(digits) not in (6, 8):
        return None
    if len(digits) == 8 and digits.endswith('ff'):
        digits = digits[:6]
    return '#' + digits


def _string(text):
    match = re.fullmatch(r'"([^"\\\n]*)"', text.strip())
    return match.group(1) if match else None


# ---------------------------------------------------------------- colors

def swift_color(callee, args):
    """('color', hex) or ('alias', asset name) for a Swift color call, else None."""
    parts = split_args(args)
    labels = {label: value for label, value, _ in parts if label}
    positional = [value for label, value, _ in parts if not label]
    if callee == '#colorLiteral' or {'red', 'green', 'blue'} <= set(labels):
        if positional and positional[0].strip() not in ('.sRGB', '.displayP3', '.sRGBLinear'):
            return None
        if positional and positional[0].strip() == '.sRGBLinear':
            return None
        channels = [number_value(labels.get(key, '')) for key in ('red', 'green', 'blue')]
        alpha = number_value(labels.get('opacity', labels.get('alpha', '1')))
        if None in channels or alpha is None or any(value > 1 for value in channels) or alpha > 1:
            return None
        return 'color', hex_color(*(value * 255 for value in channels), alpha=alpha)
    if set(labels) <= {'white', 'opacity', 'alpha'} and 'white' in labels:
        white = number_value(labels['white'])
        alpha = number_value(labels.get('opacity', labels.get('alpha', '1')))
        if white is None or alpha is None or white > 1 or alpha > 1:
            return None
        return 'color', hex_color(white * 255, white * 255, white * 255, alpha)
    for key in ('hex', 'hexString', 'rgb'):
        if key in labels and set(labels) <= {key, 'alpha', 'opacity'}:
            raw = labels[key].strip()
            alpha = number_value(labels.get('opacity', labels.get('alpha', '1')))
            text = _string(raw)
            if text is not None:
                match = re.fullmatch(r'#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})', text.strip())
            else:
                match = re.fullmatch(r'0x([0-9a-fA-F]{6})', raw)
            if not match or alpha is None or alpha > 1:
                return None  # 8-digit hex is ARGB in some helpers and RGBA in others: not guessed
            color = _hex_digits(match.group(1))
            return 'color', color if alpha >= 0.999 else color + '%02x' % int(round(alpha * 255))
    name = labels.get('named') if callee in ('UIColor', 'NSColor') else (positional[0] if positional else None)
    if name is not None and (callee in ('UIColor', 'NSColor') or set(labels) <= {'bundle'}):
        text = _string(name)
        if text:
            return 'alias', text
    return None


def kotlin_color(callee, args):
    """('color', hex) or ('alias', '@color/name') for a Kotlin color call, else None."""
    parts = split_args(args)
    if callee == 'colorResource':
        if len(parts) == 1 and parts[0][0] in (None, 'id'):
            match = re.fullmatch(r'(?:[\w.]+\.)?R\.color\.(\w+)', parts[0][1].strip())
            if match:
                return 'alias', '@color/' + match.group(1)
        return None
    if len(parts) == 1 and parts[0][0] in (None, 'color', 'value'):
        raw = parts[0][1].strip()
        match = re.fullmatch(r'0[xX]([0-9a-fA-F]{1,8})(?:[uU]?[lL]?)', raw)
        if match:
            digits = match.group(1).rjust(8, '0')  # Color(Int) and Color(Long) are 0xAARRGGBB
            return 'color', _hex_digits(digits, argb=True)
        match = re.fullmatch(r'(?:android\.graphics\.)?Color\.parseColor\(\s*"#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})"\s*\)|'
                             r'"#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})"\.toColorInt\(\)', raw)
        if match:
            return 'color', _hex_digits(match.group(1) or match.group(2), argb=True)
        return None
    labels = {label: value for label, value, _ in parts if label}
    positional = [value for label, value, _ in parts if not label]
    if labels and positional:
        return None
    if labels:
        if not {'red', 'green', 'blue'} <= set(labels) or not set(labels) <= {'red', 'green', 'blue', 'alpha'}:
            return None
        raw = [labels['red'], labels['green'], labels['blue']] + ([labels['alpha']] if 'alpha' in labels else [])
    elif len(positional) in (3, 4):
        raw = positional
    else:
        return None
    values = [number_value(text) for text in raw]
    if None in values:
        return None
    floats = [_is_float(text) for text in raw]
    if all(floats[:3]):
        if any(value > 1 for value in values):
            return None
        channels = [value * 255 for value in values[:3]]
    elif not any(floats[:3]):
        if any(value > 255 for value in values[:3]):
            return None
        channels = values[:3]
    else:
        return None
    alpha = 1.0
    if len(values) == 4:
        alpha = values[3] if floats[3] else values[3] / 255
        if alpha > 1:
            return None
    return 'color', hex_color(*channels, alpha=alpha)


def color_calls(clean, lang):
    """(start, end, kind, value) for every color call in comment-free source.

    kind is 'color' (value a hex), 'alias' (an asset or resource name) or None (unread).
    """
    pattern = _SWIFT_COLOR_CALL if lang == 'swift' else _KOTLIN_COLOR_CALL
    for match in pattern.finditer(clean):
        open_index = match.end() - 1
        end = matching(clean, open_index)
        if end is None:
            continue
        callee = match.group(1) or match.group(2)
        args = clean[open_index + 1:end - 1]
        parsed = swift_color(callee, args) if lang == 'swift' else kotlin_color(callee, args)
        yield match.start(), end, (parsed or (None, None))[0], (parsed or (None, None))[1]


# ---------------------------------------------------------------- declarations

def _blocks(clean):
    """(offset, kind, name) brace events; kind is 'open-container', 'open-code' or 'close'."""
    events, index, size, boundary = [], 0, len(clean), 0
    while index < size:
        char = clean[index]
        if char in '"\'':
            index = _skip_string(clean, index)
            continue
        if char == '{':
            header = clean[boundary:index]
            keywords = list(_BLOCK_KEYWORD.finditer(header))
            last = keywords[-1] if keywords else None
            container = last is not None and _CONTAINER.match(header, last.start())
            if container and re.search(r':[^{]*(?<![\w.])View\b', header[last.start():]):
                events.append((index, 'open-view', container.group(2)))  # SwiftUI view: not a token holder
            elif container:
                events.append((index, 'open-container', container.group(2)))
            else:
                events.append((index, 'open-code', None))
            boundary = index + 1
        elif char == '}':
            events.append((index, 'close', None))
            boundary = index + 1
        elif char == ';':
            boundary = index + 1
        index += 1
    return events


def _expression_end(clean, start):
    """End of the expression starting at start: the line end at bracket depth 0, or ';'."""
    index, size = start, len(clean)
    while index < size:
        char = clean[index]
        if char in '"\'':
            index = _skip_string(clean, index)
            continue
        if char in '([{':
            end = matching(clean, index)
            if end is None:
                return size
            index = end
            continue
        if char in '\n;)]}':
            # A trailing operator or a leading '.' on the next line continues the expression.
            if char == '\n':
                rest = clean[index + 1:]
                if re.match(r'\s*\.', rest) or re.search(r'[+\-*/=,(]\s*$', clean[start:index]):
                    index += 1
                    continue
            return index
        index += 1
    return size


def declarations(clean, lang):
    """Stored constants at file or type level: dicts with path, name, type, value, start, end, offset.

    path is the list of enclosing type names (enum, struct, extension, object ...). Declarations
    inside functions, computed properties or closures are left out.
    """
    pattern = _SWIFT_DECLARATION if lang == 'swift' else _KOTLIN_DECLARATION
    events = _blocks(clean)
    stack, position = [], 0
    for match in pattern.finditer(clean):
        while position < len(events) and events[position][0] < match.start():
            offset, kind, name = events[position]
            if kind == 'close':
                if stack:
                    stack.pop()
            else:
                stack.append((kind, name))
            position += 1
        if any(kind != 'open-container' for kind, _ in stack):
            continue
        start = match.end()
        end = _expression_end(clean, start)
        value = clean[start:end].strip()
        if not value:
            continue
        yield {'path': [name for _, name in stack if name], 'name': match.group(2),
               'type': (match.group(3) or '').strip() or None, 'value': value, 'start': start, 'end': end,
               'offset': match.start(2), 'keyword': match.group(1)}


def _words(*names):
    words = []
    for name in names:
        text = re.sub(r'([a-z0-9])([A-Z])', r'\1 \2', name or '')
        words.extend(word for word in re.split(r'[^a-z0-9]+', text.lower()) if word)
    return words


def _call_at_start(clean_value, lang):
    """(kind, value) when the whole expression is one color call, else None."""
    for start, end, kind, value in color_calls(clean_value, lang):
        if start == 0 and not clean_value[end:].strip():
            return (kind, value) if kind else None
        break
    return None


def token_rows(clean, lang):
    """Reader rows (name, kind, value, mode, offset, soft) for the token declarations of one file.

    kind is color, dimension or alias. Soft aliases (``= otherConstant``) are dropped later
    when they point at nothing indexed, since most constants are not tokens.
    """
    rows, notes = [], set()
    for item in declarations(clean, lang):
        name = '.'.join(item['path'] + [item['name']])
        value = item['value']
        found = _call_at_start(value, lang)
        if found:
            rows.append({'name': name, 'kind': found[0], 'value': found[1], 'mode': 'default',
                         'offset': item['offset']})
            continue
        if re.match(r'(?:SwiftUI\.)?(?:Color|UIColor|NSColor)\s*\{|UIColor\s*\(\s*dynamicProvider', value) or \
                re.match(r'(?:Color|UIColor)\s*\(\s*light\s*:', value):
            notes.add('Dynamic colors (UIColor { traits in ... }, Color(light:dark:) and similar helpers) are not read')
            continue
        if lang == 'kotlin':
            match = re.fullmatch(r'(' + NUMBER + r')\s*\.\s*(dp|sp)', value)
            if match:
                rows.append({'name': name, 'kind': 'dimension', 'value': '%g%s' % (float(match.group(1)), match.group(2)),
                             'mode': 'default', 'offset': item['offset']})
                continue
        else:
            number = re.fullmatch(r'(-?' + NUMBER + r')', value)
            numeric_type = item['type'] in (None, 'CGFloat', 'Double', 'Float', 'Int')
            words = set(_words(*(item['path'] + [item['name']])))
            if number and numeric_type and DIMENSION_WORDS & words:
                if NON_UI_WORDS & words:
                    notes.add('Numbers named like app logic (page, limit, count, batch, pixel ...) are not read '
                              'as dimensions')
                    continue
                rows.append({'name': name, 'kind': 'dimension', 'value': '%gpt' % float(number.group(1)),
                             'mode': 'default', 'offset': item['offset']})
                continue
        if _IDENTIFIER_PATH.match(value) and value not in ('true', 'false', 'nil', 'null'):
            target = value if '.' in value or not item['path'] else '.'.join(item['path'] + [value])
            rows.append({'name': name, 'kind': 'alias', 'value': target, 'mode': 'default',
                         'offset': item['offset'], 'soft': True})
            if '.' not in value and item['path']:
                rows[-1]['alternatives'] = [value]
    if lang == 'kotlin':
        rows.extend(scheme_rows(clean))
    return rows, notes


def scheme_rows(clean):
    """Rows for Material color schemes: lightColorScheme(primary = ...) gives colorScheme.primary."""
    rows = []
    for match in re.finditer(r'(?<![\w.])(' + '|'.join(SCHEME_CALLS) + r')\s*\(', clean):
        end = matching(clean, match.end() - 1)
        if end is None:
            continue
        mode = SCHEME_CALLS[match.group(1)]
        for label, value, offset in split_args(clean[match.end():end - 1], match.end()):
            if not label:
                continue
            name = 'colorScheme.' + label
            found = _call_at_start(value.strip(), 'kotlin')
            if found:
                rows.append({'name': name, 'kind': found[0], 'value': found[1], 'mode': mode, 'offset': offset})
            elif _IDENTIFIER_PATH.match(value.strip()):
                rows.append({'name': name, 'kind': 'alias', 'value': value.strip(), 'mode': mode, 'offset': offset,
                             'soft': True})
    return rows


def scheme_spans(clean):
    spans = []
    for match in re.finditer(r'(?<![\w.])(' + '|'.join(SCHEME_CALLS) + r')\s*\(', clean):
        end = matching(clean, match.end() - 1)
        if end is not None:
            spans.append((match.start(), end))
    return spans


def definition_spans(clean, lang):
    """Spans of token definitions (type- or file-level constants, Material schemes) that conform skips."""
    spans = [(item['start'], item['end']) for item in declarations(clean, lang)]
    if lang == 'kotlin':
        spans.extend(scheme_spans(clean))
    return spans


# ---------------------------------------------------------------- spacing in views

_SWIFT_STACKS = re.compile(r'(?<![\w.])(VStack|HStack|ZStack|LazyVStack|LazyHStack|LazyVGrid|LazyHGrid|Grid)\s*\(')
_SWIFT_PADDING = re.compile(r'\.padding\s*\(')
_KOTLIN_PADDING = re.compile(r'(?<![\w])(padding|PaddingValues)\s*\(')
_KOTLIN_SPACED = re.compile(r'(?<![\w])Arrangement\s*\.\s*spacedBy\s*\(')
_SIDES = frozenset(('top', 'leading', 'bottom', 'trailing', 'horizontal', 'vertical', 'all', 'start', 'end',
                    'left', 'right', 'length'))


def spacing_values(clean, lang):
    """(offset, number text, property) for literal spacing in view code."""
    if lang == 'swift':
        for match in _SWIFT_PADDING.finditer(clean):
            end = matching(clean, match.end() - 1)
            if end is None:
                continue
            for label, value, offset in split_args(clean[match.end():end - 1], match.end()):
                stripped = value.strip()
                if label in (None,) + tuple(_SIDES) and re.fullmatch(NUMBER, stripped):
                    yield offset, stripped, 'padding'
                elif re.match(r'EdgeInsets\s*\(', stripped):
                    inner = offset + stripped.index('(') + 1
                    close = matching(clean, inner - 1)
                    if close is None:
                        continue
                    for side, side_value, side_offset in split_args(clean[inner:close - 1], inner):
                        if side in _SIDES and re.fullmatch(NUMBER, side_value.strip()):
                            yield side_offset, side_value.strip(), 'padding-' + side
        for match in _SWIFT_STACKS.finditer(clean):
            end = matching(clean, match.end() - 1)
            if end is None:
                continue
            for label, value, offset in split_args(clean[match.end():end - 1], match.end()):
                if label in ('spacing', 'horizontalSpacing', 'verticalSpacing') and re.fullmatch(NUMBER, value.strip()):
                    yield offset, value.strip(), 'spacing'
        return
    for pattern, prop in ((_KOTLIN_PADDING, 'padding'), (_KOTLIN_SPACED, 'spacedBy')):
        for match in pattern.finditer(clean):
            end = matching(clean, match.end() - 1)
            if end is None:
                continue
            for label, value, offset in split_args(clean[match.end():end - 1], match.end()):
                literal = re.fullmatch(r'(' + NUMBER + r')\s*\.\s*dp', value.strip())
                if literal and (label is None or label in _SIDES or label == 'space'):
                    yield offset, literal.group(1), prop


# ---------------------------------------------------------------- components

_SWIFT_VIEW = re.compile(r'(?<![\w.])struct\s+([A-Z]\w*)\s*(?:<[^>{]*>)?\s*:\s*([^{]*)\{')
_KOTLIN_COMPOSABLE = re.compile(r'((?:@[\w.]+(?:\([^)]*\))?\s+)+)((?:(?:public|internal|private|inline|override|'
                                r'actual|expect)\s+)*)fun\s+(?:<[^>]*>\s*)?([A-Z]\w*)\s*\(')
_JS_COMPONENT = re.compile(r'(?m)^\s*export\s+(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Z]\w*)|'
                           r'^\s*export\s+(?:const|let)\s+([A-Z]\w*)\s*(?::[^=\n]+)?=|'
                           r'^\s*export\s+(?:default\s+)?class\s+([A-Z]\w*)')
_PASCAL = re.compile(r'^[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*$')


def components(clean, lang):
    """(name, offset) of UI components declared in one comment-free file."""
    found = []
    if lang == 'swift':
        for match in _SWIFT_VIEW.finditer(clean):
            conformances = re.split(r'[\s,&]+', match.group(2))
            name = match.group(1)
            if 'View' in conformances and not re.search(r'_?Previews?$', name):
                found.append((name, match.start(1)))
    elif lang == 'kotlin':
        for match in _KOTLIN_COMPOSABLE.finditer(clean):
            annotations, modifiers, name = match.group(1), match.group(2), match.group(3)
            if not re.search(r'@(?:[\w.]+\.)?Composable\b', annotations) or re.search(r'@\w*Preview', annotations):
                continue
            if 'private' in modifiers or name.endswith('Preview'):
                continue
            found.append((name, match.start(3)))
    else:
        for match in _JS_COMPONENT.finditer(clean):
            name = match.group(1) or match.group(2) or match.group(3)
            offset = match.start(1) if match.group(1) else (match.start(2) if match.group(2) else match.start(3))
            if _PASCAL.match(name):
                found.append((name, offset))
    seen, unique = set(), []
    for name, offset in found:
        if name not in seen:
            seen.add(name)
            unique.append((name, offset))
    return unique


def pascal_from_stem(stem):
    """PrimaryButton from PrimaryButton, primary-button or primary_button; None if it cannot be one."""
    if _PASCAL.match(stem):
        return stem
    parts = [part for part in re.split(r'[-_.]+', stem) if part]
    if not parts or not all(re.fullmatch(r'[a-z][a-z0-9]*', part) for part in parts) or len(parts) < 2:
        return None
    return ''.join(part[:1].upper() + part[1:] for part in parts)


# ---------------------------------------------------------------- JS/TS theme objects

_JS_TOKEN = re.compile(r'\s+|//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`|'
                       r'(' + NUMBER + r')|([A-Za-z_$][\w$]*)|(\.\.\.|=>|[{}\[\](),:;=.?!<>+\-*/%&|^~@#])', re.S)


def _js_tokens(text):
    tokens, index, size = [], 0, len(text)
    while index < size:
        match = _JS_TOKEN.match(text, index)
        if not match:
            index += 1
            continue
        raw = match.group(0)
        if raw[0] in ' \t\r\n' or raw.startswith('//') or raw.startswith('/*'):
            pass
        elif raw[0] in '"\'':
            body = raw[1:-1]
            tokens.append(('str', re.sub(r'\\(.)', r'\1', body), index))
        elif raw[0] == '`':
            tokens.append(('str', raw[1:-1], index) if '${' not in raw else ('tpl', None, index))
        elif match.group(1):
            tokens.append(('num', raw, index))
        elif match.group(2):
            tokens.append(('id', raw, index))
        else:
            tokens.append(('punct', raw, index))
        index = match.end()
    return tokens


def _skip_value(tokens, index):
    """Index of the ',' or closing bracket that ends the value starting at index."""
    depth = 0
    while index < len(tokens):
        kind, value, _ = tokens[index]
        if kind == 'punct' and value in '([{':
            depth += 1
        elif kind == 'punct' and value in ')]}':
            if depth == 0:
                return index
            depth -= 1
        elif kind == 'punct' and value == ',' and depth == 0:
            return index
        index += 1
    return index


def _parse_object(tokens, index, path, leaves, stats):
    """Parse the object literal whose '{' is at index; return the index after its '}'."""
    index += 1
    while index < len(tokens):
        kind, value, offset = tokens[index]
        if kind == 'punct' and value == '}':
            return index + 1
        if kind == 'punct' and value == ',':
            index += 1
            continue
        if kind == 'punct' and value == '...':
            stats['skipped'] += 1
            index = _skip_value(tokens, index + 1)
            continue
        if kind in ('id', 'str', 'num') and index + 1 < len(tokens) and tokens[index + 1][:2] == ('punct', ':'):
            key = value
            index += 2
            if index >= len(tokens):
                break
            vkind, vvalue, voffset = tokens[index]
            negative = False
            if vkind == 'punct' and vvalue == '-' and index + 1 < len(tokens) and tokens[index + 1][0] == 'num':
                negative, index = True, index + 1
                vkind, vvalue, voffset = tokens[index]
            if vkind == 'punct' and vvalue == '{':
                index = _parse_object(tokens, index, path + [key], leaves, stats)
                continue
            following = tokens[index + 1] if index + 1 < len(tokens) else ('punct', '}', 0)
            plain = following[0] == 'punct' and following[1] in (',', '}')
            if vkind in ('str', 'num') and plain:
                leaves.append((path + [key], vkind, ('-' if negative else '') + vvalue, offset))
                index += 1
            else:
                stats['skipped'] += 1
                index = _skip_value(tokens, index)
            continue
        stats['skipped'] += 1  # shorthand, method, computed key
        index = _skip_value(tokens, index)
        if index < len(tokens) and tokens[index][:2] == ('punct', '{'):
            index += 1
    return index


def theme_leaves(text):
    """Literal leaves of the top-level object literals of a JS/TS theme file.

    Returns ([(key path, 'str'|'num', value, offset)], skipped count). Objects assigned with
    ``=`` or ``export default {`` at the top level are read; variables, calls, spreads and
    template strings are skipped and counted.
    """
    tokens = _js_tokens(text)
    leaves, stats, depth, index = [], {'skipped': 0}, 0, 0
    while index < len(tokens):
        kind, value, _ = tokens[index]
        if kind == 'punct' and value == '{' and depth == 0 and index > 0:
            before = tokens[index - 1]
            starts = before[:2] == ('punct', '=') or before[:2] == ('id', 'default') or before[:2] == ('punct', '(')
            if starts:
                index = _parse_object(tokens, index, [], leaves, stats)
                continue
        if kind == 'punct' and value in '([{':
            depth += 1
        elif kind == 'punct' and value in ')]}':
            depth = max(0, depth - 1)
        index += 1
    return leaves, stats['skipped']
