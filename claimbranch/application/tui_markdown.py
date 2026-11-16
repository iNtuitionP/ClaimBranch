"""Finite, offline Markdown presentation; stored source is never rewritten.

Unsupported/ambiguous constructs stay literal. This is not a CommonMark parser.
RenderedLine remains a string for existing readers; runs are disposable styles.
"""
import re

from .tui_model import char_width, cell_width, clean


class RenderedLine(str):
    def __new__(cls, runs):
        runs = tuple(runs)
        result = super().__new__(cls, ''.join(text for text, _ in runs))
        result.runs = runs
        return result


def inline(text, style='body', depth=0):
    """Keep scientific identifiers and unmatched delimiters literal."""
    if depth >= 4:
        return [(text, style)]
    runs, plain, i = [], [], 0
    def flush():
        if plain:
            runs.append((''.join(plain), style)); plain.clear()
    def closing(delimiter, start):
        at = text.find(delimiter, start)
        while at >= 0:
            escaped = 0; before = at - 1
            while before >= 0 and text[before] == '\\':
                escaped += 1; before -= 1
            if escaped % 2 == 0:
                return at
            at = text.find(delimiter, at + len(delimiter))
        return -1
    while i < len(text):
        if text.startswith(('\\[', '\\('), i):
            close = '\\]' if text[i + 1] == '[' else '\\)'
            end = text.find(close, i + 2)
            if end >= 0:
                plain.append(text[i:end + 2]); i = end + 2; continue
        if text[i] == '$':
            delimiter = '$$' if text.startswith('$$', i) else '$'
            end = text.find(delimiter, i + len(delimiter))
            if end >= 0:
                plain.append(text[i:end + len(delimiter)]); i = end + len(delimiter); continue
        if text[i] == '\\' and i + 1 < len(text) and text[i + 1] in '`*':
            plain.append(text[i + 1]); i += 2; continue
        if text[i] == '[':
            end = closing(']', i + 1)
            if end >= 0 and (not text.startswith('](', end) or '[' in text[i + 1:end]):
                end = -1
            close = text.find(')', end + 2) if end >= 0 else -1
            if end >= 0 and close >= 0 and '(' not in text[end + 2:close]:
                flush(); runs.extend(inline(text[i + 1:end], 'md_link', depth + 1))
                runs.append((' (' + text[end + 2:close] + ')', 'md_link'))
                i = close + 1; continue
        # Match a whole backtick run, so embedded ticks/emphasis stay code.
        if text[i] == '`':
            count = len(text[i:]) - len(text[i:].lstrip('`'))
            end = i + count
            match = None
            for candidate in re.finditer(r'`+', text[end:]):
                if len(candidate[0]) == count:
                    match = end + candidate.start(); break
            if match is not None:
                flush(); runs.append((text[end:match], 'md_code'))
                i = match + count; continue
            plain.append(text[i:end]); i = end; continue
        delimiter = next((d for d in ('**', '__', '*', '_') if text.startswith(d, i)), None)
        if delimiter and i + len(delimiter) < len(text) and not text[i + len(delimiter)].isspace():
            # Underscores inside scientific names are never emphasis.
            if i and (text[i - 1].isalnum() or text[i - 1] in '^\\'):
                delimiter = None
            if delimiter:
                end = closing(delimiter, i + len(delimiter))
                if (end > i + len(delimiter) and not text[end - 1].isspace()
                        and not text.startswith(delimiter[0], end + len(delimiter))
                        and not (delimiter.startswith('_') and end + len(delimiter) < len(text)
                                 and text[end + len(delimiter)].isalnum())):
                    flush()
                    kind = 'md_bold' if len(delimiter) == 2 else 'md_em'
                    value = text[i + len(delimiter):end]
                    runs.extend([(value, kind)] if kind == 'md_code' else inline(value, kind, depth + 1))
                    i = end + len(delimiter); continue
        plain.append(text[i]); i += 1
    flush()
    return runs


def _line(chars):
    runs = []
    for char, style in chars:
        if runs and runs[-1][1] == style:
            runs[-1] = (runs[-1][0] + char, style)
        else:
            runs.append((char, style))
    return RenderedLine(runs)


def wrapped(runs, width, *, prefix='', continuation='', literal=False):
    width = max(2, width)
    chars = [(c, style) for text, style in runs for c in text]
    first = True; start = 0
    while start < len(chars):
        lead = prefix if first else continuation
        if cell_width(lead) > width - 2:
            lead = ''
        budget = width - cell_width(lead)
        end, used = start, 0
        while end < len(chars) and used + char_width(chars[end][0]) <= budget:
            used += char_width(chars[end][0]); end += 1
        cut = end
        if not literal and end < len(chars):
            spaces = [i for i in range(start, end) if chars[i][0] == ' ' and chars[i][1] != 'md_code']
            if spaces and spaces[-1] > start:
                cut = spaces[-1]
        yield _line([(c, 'muted') for c in lead] + chars[start:cut]), 'body'
        start = cut
        if not literal:
            while start < len(chars) and chars[start][0] == ' ' and chars[start][1] != 'md_code':
                start += 1
        first = False
    if first:
        yield RenderedLine([(prefix, 'muted')]), 'body'


def _cells(line):
    text = line.strip()
    if text.startswith('|'):text = text[1:]
    if text.endswith('|') and not text.endswith(r'\|'):text = text[:-1]
    return [part.strip().replace(r'\|', '|') for part in re.split(r'(?<!\\)\|', text)]


def _table(lines, width):
    headers = _cells(lines[0]); rows = [_cells(line) for line in lines[2:]]
    # Ambiguous/irregular tables retain all original text, including extra cells.
    if not rows or any(len(row) != len(headers) for row in rows):
        for line in lines:
            yield from wrapped([(line, 'body')], width, literal=True)
        return
    sizes = [max(cell_width(row[i]) for row in [headers] + rows) for i in range(len(headers))]
    if sum(sizes) + 3 * (len(sizes) - 1) <= width:
        for index, row in enumerate([headers] + rows):
            line = ' │ '.join(cell + ' ' * (sizes[i] - cell_width(cell)) for i, cell in enumerate(row))
            yield RenderedLine([(line, 'md_bold' if index == 0 else 'body')]), 'body'
    else:
        for index, row in enumerate(rows, 1):
            yield RenderedLine([(f'Row {index}', 'md_heading')]), 'body'
            for header, value in zip(headers, row):
                yield from wrapped([(header + ': ', 'md_bold'), (value, 'body')], width)


def render(source, width):
    """Render common authored blocks, with no file/network/HTML execution."""
    lines = clean(source).splitlines(); i = 0; fence = None
    while i < len(lines):
        line = lines[i]; i += 1
        if fence:
            if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(len(fence)) + r',}\s*', line):
                fence = None
            else:
                yield from wrapped([(line, 'md_code')], width, continuation='↪ ', literal=True)
            continue
        opening = re.fullmatch(r' {0,3}(`{3,}|~{3,})([^`\n]*)', line)
        if opening:
            fence = opening[1]
            yield from wrapped([('Code' + (' · ' + opening[2].strip() if opening[2].strip() else ''), 'muted')], width)
            continue
        if ('|' in line and i < len(lines) and len(_cells(line)) == len(_cells(lines[i]))
                and all(re.fullmatch(r':?-{3,}:?', c) for c in _cells(lines[i]))):
            table = [line, lines[i]]; i += 1
            while i < len(lines) and '|' in lines[i] and lines[i].strip():
                table.append(lines[i]); i += 1
            yield from _table(table, width); continue
        heading = re.fullmatch(r' {0,3}(#{1,6})\s+(.+)', line)
        if heading:
            value = re.sub(r'\s+#+\s*$', '', heading[2])
            yield from wrapped(inline(value, 'md_heading'), width, prefix='§ ', continuation='  '); continue
        if re.fullmatch(r' {0,3}(?:\*\s*){3,}| {0,3}(?:-\s*){3,}| {0,3}(?:_\s*){3,}', line):
            yield RenderedLine([('─' * min(32, max(2, width)), 'border')]), 'body'; continue
        quote = re.match(r'^\s*>\s?(.*)$', line)
        if quote:
            yield from wrapped(inline(quote[1]), width, prefix='│ ', continuation='│ '); continue
        item = re.match(r'^( *)([-+*]|\d+[.)])\s+(.*)$', line)
        if item:
            indent = ' ' * min(len(item[1]), max(0, width // 3))
            prefix = indent + ('• ' if item[2] in '-+*' else item[2] + ' ')
            yield from wrapped(inline(item[3]), width, prefix=prefix, continuation=' ' * cell_width(prefix)); continue
        yield from wrapped(inline(line), width)


def paint(frame, y, x, text, style, width):
    """Paint disposable inline styles; all other reader rows stay unchanged."""
    if not isinstance(text, RenderedLine):
        frame.put(y, x, text, style, width); return
    used = 0
    for value, kind in text.runs:
        if used >= width:
            break
        frame.put(y, x + used, value, kind, width - used)
        used += cell_width(value)
