"""Session-local questions and recorded graph citations. No provider or storage."""
from dataclasses import dataclass, field

from claimbranch.core.canonical import ContractError, canonical_bytes, decode
from claimbranch.core.paper_context import EDGE_LIMIT, FIELDS, NODE_LIMIT
from .paper_service import projected_node_fields
from .tui import Buffer


@dataclass(frozen=True)
class Citation:
    record_id: str
    kind: str
    title: str
    values: bytes
    view_digest: str


def node_citation(node, view):
    kind, content = node['kind'], node['content']
    names = [name for name in FIELDS[kind] if name in content or name in ('scope', 'episode_id')
             or (name == 'source' and 'source_ref' in content)]
    values = projected_node_fields(node, view['episode_id'], names)
    title = next((content[k] for k in ('title', 'statement', 'objective', 'question', 'display_label')
                  if content.get(k)), node['id'])
    return Citation(node['id'], kind, title, canonical_bytes(values), view['digest'])


def review_catalog(view):
    catalog = {node['id']: node_citation(node, view) for node in view['nodes'] if node['kind'] in FIELDS}
    for edge in view['relations']:
        if edge['scientific']:
            fields = {name: edge['type' if name == 'edge_type' else name] for name in FIELDS['scientific-relation']}
            title = f"{edge['source_id']} {edge['type']} {edge['target_id']}"
            catalog[edge['record_id']] = Citation(edge['record_id'], 'scientific-relation', title,
                                                   canonical_bytes(fields), view['digest'])
    return catalog


@dataclass
class Question:
    owner: tuple[str, str, str, str]
    buffer: Buffer = field(default_factory=Buffer)
    citations: dict[str, Citation] = field(default_factory=dict)
    previous_requests: set[str] = field(default_factory=set)
    index: int = 0
    scroll: int = 0
    pane_open: bool = True
    latest_request: str | None = None
    reply_status: str = ''

    def selection(self):
        return (self.owner, self.buffer.text, tuple(self.citations.items()), frozenset(self.previous_requests))

    def include(self, records):
        selected = dict(self.citations)
        selected.update((c.record_id, c) for c in records)
        edges = sum(c.kind == 'scientific-relation' for c in selected.values())
        if edges > EDGE_LIMIT or len(selected) - edges > NODE_LIMIT:
            raise ContractError(f'Chat holds {NODE_LIMIT} nodes and {EDGE_LIMIT} relations. Remove a citation first.')
        self.citations = selected

    def remove(self, key):
        del self.citations[key]
        self.index = max(0, min(self.index, len(self.citations) - 1))


class GraphChat:
    def __init__(self, app):
        self.app = app
        self.questions = {}
        self.active_owners = {}
        self.focus = None
        self.measure = 40

    @property
    def branch(self):
        return self.app.view['project_id'], self.app.episode_id, self.app.ref

    @property
    def current(self):
        return self.questions.get(self.active_owners.get(self.branch))

    def has_drafts(self):
        return any(q.buffer.text or q.citations or q.previous_requests for q in self.questions.values())

    def cite(self, *, use_selected_owner=False):
        app = self.app
        record_id = app.selected_id
        node = app.nodes.get(record_id)
        if not node or node['kind'] not in FIELDS:
            app.message = 'This kind of record is unavailable for Chat citations.'
            return
        question = self.current
        if question is None or use_selected_owner:
            owner = (self.branch[0], *app.full_context(app.work_key()))
            question = self.questions.setdefault(owner, Question(owner))
            self.active_owners[self.branch] = owner
        previous = question.citations.get(record_id)
        citation = node_citation(node, app.view)
        if previous and (previous.kind != citation.kind or previous.values != citation.values):
            app.message = 'Citation changed. Remove the earlier citation before adding this version.'
        else:
            if previous is None:
                try:
                    question.include([citation])
                except ContractError as error:
                    app.message = str(error)
                    return
            else:
                # An explicit re-citation of unchanged fields refreshes the inspected revision.
                question.citations[record_id] = citation
            app.message = 'Local draft · session only'
        question.index = list(question.citations).index(record_id)
        question.pane_open = True
        self.focus = 'question'

    def submitted(self, question, request_id):
        next_question = Question(question.owner, latest_request=request_id, reply_status='Waiting for reply')
        self.questions[question.owner] = next_question
        self.focus = None
        return next_question

    def toggle_pane(self):
        self.current.pane_open = not self.current.pane_open
        self.focus = 'question' if self.current.pane_open else None

    def key(self, event):
        question = self.current
        if question is None:
            self.focus = None
            return
        if event == 'escape':
            self.focus = None
            if not (question.buffer.text or question.citations or question.previous_requests or question.latest_request):
                del self.questions[question.owner]
                del self.active_owners[self.branch]
                self.app.message = 'Empty Chat closed.'
            else:
                self.app.message = ';A cites the selected record · Tab resumes Chat'
        elif event in ('tab', 'backtab'):
            self.focus = 'citations' if self.focus == 'question' and question.citations else 'question'
        elif self.focus == 'citations':
            if event in ('up', 'down'):
                question.index = max(0, min(len(question.citations) - 1, question.index + (1 if event == 'down' else -1)))
            elif event in ('delete', 'backspace'):
                key = list(question.citations)[question.index]
                question.remove(key)
                if not question.citations:
                    self.focus = 'question'
        else:
            question.buffer.key(event, self.measure)
            self.app.message = question.buffer.notice or 'Local draft · session only'

    def draw(self, frame, x, y, width, height):
        q = self.current
        x, y, width, height = frame.panel(x, y, width, height, 'Chat · local draft', bool(self.focus))
        left = x + 2
        self.measure = width - 4
        owner_id = q.owner[-1]
        owner_title = self.app.title(owner_id) if owner_id in self.app.nodes else owner_id
        frame.put(y + 2, left, 'Judgment · ' + owner_title, 'heading', self.measure)
        frame.put(y + 3, left, (q.reply_status + ' · ' if q.reply_status else '') + 'Ctrl+R replies', 'accent', self.measure)
        frame.put(y + 4, left, f'Citations ({len(q.citations)})', 'heading', self.measure)
        count = min(len(q.citations), max(1, (height - 8) // 2))
        start = max(0, q.index - count + 1)
        for i, cite in enumerate(list(q.citations.values())[start:start + count], start):
            selected = self.focus == 'citations' and i == q.index
            frame.put(y + 5 + i - start, left, ('› ' if selected else '  ') + cite.kind + ' · ' + cite.title,
                      'selected' if selected else 'body', self.measure)
        top = y + 6 + count
        frame.put(top, left, 'Question', 'accent' if self.focus == 'question' else 'heading', self.measure)
        lines, row, col = q.buffer.position(self.measure)
        slots = max(1, y + height - top - 2)
        q.scroll = max(0, min(q.scroll, row), row - slots + 1)
        for i, (line, _, _) in enumerate(lines[q.scroll:q.scroll + slots]):
            frame.put(top + 1 + i, left, line, 'body', self.measure)
        if self.focus == 'question':
            frame.cursor = (top + 1 + row - q.scroll, left + min(self.measure - 1, col))


def graph_chat(app):
    if not hasattr(app, 'graph_chat'):
        app.graph_chat = GraphChat(app)
    return app.graph_chat
