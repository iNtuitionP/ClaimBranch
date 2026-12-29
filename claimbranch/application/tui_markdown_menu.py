"""Local syntax insertion only; never a graph command or provider request."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Block:
    title: str
    search: str
    text: str
    cursor: int


BLOCKS = (
    Block('Heading 1', 'h1 heading title 제목', '# ', 2),
    Block('Heading 2', 'h2 heading subtitle 소제목', '## ', 3),
    Block('Bulleted list', 'bullet list 목록', '- ', 2),
    Block('Numbered list', 'number ordered 목록', '1. ', 3),
    Block('Checklist', 'todo task check 체크', '- [ ] ', 6),
    Block('Quote', 'quote 인용', '> ', 2),
    Block('Code block', 'code 코드', '```\n\n```', 4),
    Block('Table', 'table 표', '| Column 1 | Column 2 |\n| --- | --- |\n|  |  |', 2),
    Block('Divider', 'divider rule 구분선', '---\n', 4),
    Block('Bold', 'bold 강조 굵게', '****', 2),
    Block('Italic', 'italic 기울임', '**', 1),
)

TEMPLATES = {
    'claim': ('Statement', 'Scope', 'What would change my mind?'),
    'interpretation': ('Reading', 'Basis', 'Alternative explanation'),
    'experiment-plan': ('Question', 'Conditions', 'Measurement', 'What would disconfirm it?'),
    'experiment-record': ('Question', 'Procedure', 'Limitations'),
    'observation': ('What was measured', 'Source', 'Uncertainty'),
    'scientific-edge': ('Connection', 'Reason', 'Limits'),
    'manuscript-anchor': ('Passage', 'Claims to check', 'Open wording'),
    'critique-question': ('Question', 'Why it matters', 'Next check'),
}


def blank_line(buffer):
    before, after = buffer.text[:buffer.cursor], buffer.text[buffer.cursor:]
    return (len(buffer.text) < 12000 and not before.rsplit('\n', 1)[-1].strip()
            and not after.split('\n', 1)[0].strip())


class MarkdownMenu:
    def __init__(self, buffer, *, kind=None):
        self.buffer = buffer
        self.start = buffer.cursor
        headings = TEMPLATES.get(kind)
        template = ''.join(f'## {heading}\n\n' for heading in headings) if headings else ''
        self.blocks = (*BLOCKS, Block('Note template', 'template outline headings', template,
                                     len(headings[0]) + 4)) if headings else BLOCKS
        buffer.insert('/')
        self.index = 0

    def options(self):
        query = self.buffer.text[self.start + 1:self.buffer.cursor].casefold()
        return [item for item in self.blocks if query in item.search.casefold()]

    def key(self, event):
        """Return True while open; closing never interprets the key elsewhere."""
        b = self.buffer
        if event == 'escape' or event in ('tab', 'backtab', 'shift-tab'):
            return False  # Keep the literal slash/query until an explicit choice.
        if isinstance(event, tuple):
            if event[0] == 'paste': b.insert(event[1])
            return False
        options = self.options()
        if event in ('up', 'down', 'page-up', 'page-down', 'home', 'end'):
            delta = {'up': -1, 'down': 1, 'page-up': -5, 'page-down': 5}.get(event, 0)
            self.index = 0 if event == 'home' else max(0, len(options) - 1) if event == 'end' else max(0, min(max(0, len(options) - 1), self.index + delta))
        elif event == 'enter':
            if not options: return True
            item = options[min(self.index, len(options) - 1)]
            if len(b.text) - (b.cursor - self.start) + len(item.text) > 12000:
                b.notice = 'Character limit reached; formatting was not inserted.'
                return False
            b.checkpoint()
            b.text = b.text[:self.start] + item.text + b.text[b.cursor:]
            b.cursor = self.start + item.cursor
            return False
        elif event == 'backspace':
            b.key(event, 72); self.index = 0
            if b.cursor <= self.start: return False
        elif isinstance(event, str) and len(event) == 1 and event.isprintable():
            b.insert(event); self.index = 0
            if event in ('/', ' '): return False
        else:
            return False
        return True

    def draw(self, frame):
        options = self.options()
        width = min(48, frame.width - 4)
        room = min(8, max(1, frame.height - 9))
        height = min(room, max(1, len(options))) + 4
        cy, cx = frame.cursor or (4, 3)
        x = max(1, min(cx, frame.width - width - 1))
        y = cy + 1 if cy + height + 1 < frame.height else max(1, cy - height)
        frame.box(x, y, width, height, '/ Format', True)
        start = max(0, self.index - room + 1)
        for row, item in enumerate(options[start:start + room], start):
            frame.put(y + 2 + row - start, x + 2, ('› ' if row == self.index else '  ') + item.title,
                      'selected' if row == self.index else 'body', width - 4)
        if not options: frame.put(y + 2, x + 2, 'No matching formats.', 'muted', width - 4)
        frame.put(y + height - 2, x + 2, '↑↓ Choose · Enter Insert · Esc Close', 'muted', width - 4)
        frame.cursor = None
