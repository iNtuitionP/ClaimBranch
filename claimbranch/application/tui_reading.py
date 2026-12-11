"""One disposable, lazily wrapped reader per workspace; never saved science."""
from collections import defaultdict
from claimbranch.core.graph_vocabulary import relation_label
from .tui_model import wrap, clip


class ConnectionText(str):
    def __new__(cls, text, key):
        value = super().__new__(cls, text)
        value.key = key
        return value


def observation_document(app, width):
    from .tui_presenters import metadata

    node_id = app.selected_id
    node = app.nodes[node_id]
    content = node['content']
    yield app.evidence_label(node_id) + ' / Observation', 'heading'
    title = content.get('title')
    statement = content.get('statement')
    if title:
        yield title, 'lead'
    metric = content.get('metric') or {}
    if content.get('value') is not None:
        value = content['value']
        if metric.get('name') and metric.get('unit'):
            yield f"{value} {metric['unit']} · {metric['name']}", 'accent'
        else:
            yield f'{value} · metric name or unit not recorded', 'accent'
    if content.get('status'):
        label = 'Source-reported status: ' if content.get('imported_source') else 'Status: '
        yield label + content['status'], 'warning'
    if node.get('draft'):
        yield 'Draft / not accepted', 'warning'
    yield '', 'body'
    if statement and statement != title:
        yield statement, 'markdown'
    if content.get('conditions'):
        yield '', 'body'
        yield 'Conditions', 'heading'
        yield content['conditions'], 'markdown'
    if app.note().strip():
        yield '', 'body'
        yield 'My note · Ctrl+N to edit', 'heading'
        yield app.note(), 'markdown'

    groups = defaultdict(list)
    for link in app.links():
        peer = app.nodes[link.target_id]['kind']
        section = {'claim': 'Connected claims', 'experiment-record': 'Experiments'}.get(peer, 'Other connections')
        groups[section].append(link)
    for section in ('Connected claims', 'Other connections', 'Experiments'):
        if section not in groups:
            continue
        yield '', 'body'
        links_in_section = groups[section]
        common = links_in_section[0].rationale
        shared = len(links_in_section) > 1 and common and all(link.rationale == common for link in links_in_section)
        if shared:
            yield 'Why this matters' if section == 'Connected claims' else 'Shared reason', 'heading'
            yield common, 'body'
            yield '', 'body'
        yield section, 'heading'
        by_reason = defaultdict(list)
        for link in groups[section]:
            by_reason[link.rationale].append(link)
        for reason, links in by_reason.items():
            for link in links:
                title = app.title(link.target_id)
                label = relation_label(link.kind, link.outgoing)
                arrow = ' → ' if link.outgoing else ' ← '
                text = label + arrow + app.node_label(link.target_id) + ' · ' + title
                if link.draft:
                    text += ' / Draft'
                yield ConnectionText(text, link.key), 'accent'
            if reason and not shared:
                yield ('Shared reason · ' if len(links) > 1 else 'Reason · ') + reason, 'body'
    details = (
        ('Original label', content.get('display_label')),
        ('Missing source fields', ', '.join(content.get('not_recorded') or ())),
        ('Metric name', metric.get('name')),
        ('Unit', metric.get('unit')),
        ('Metric definition', metric.get('definition')),
        ('Comparison', metric.get('comparison')),
        ('Source reference (declared)', content.get('source_ref')),
    )
    yield '', 'body'
    for label, text in details:
        if text:
            yield label, 'heading'
            yield text, 'body'
    yield 'Record ID', 'heading'
    yield node_id, 'muted'
    yield from metadata(app, width)


def active_observation(app):
    return (app.focus == 'detail' and app.mode == 'detail' and not app.reading_relation
            and app.nodes[app.selected_id]['kind'] == 'observation')


def choose_connection(app, step):
    width, visible = getattr(app, '_reader_size', (66, 15))
    document = reader(app, width)
    locations = document.connection_rows()
    if not locations:
        return
    keys = list(locations)
    current = app.reader_edge_key
    index = keys.index(current) if current in locations else (-1 if step > 0 else len(keys))
    key = keys[max(0, min(len(keys) - 1, index + step))]
    app.reader_edge_key = key
    row = locations[key]
    if row < app.scroll or row >= app.scroll + visible:
        app.scroll = document.clamp(row, visible)


def follow_connection(app, key):
    if not active_observation(app) or key is None:
        return False
    link = next((link for link in app.links() if link.key == key), None)
    if link:
        app.reader_edge_key = key
        app.follow(link)
    return link is not None


class Reading:
    def __init__(self, content, width, *, relation=False):
        self.rows = []
        self.done = False
        self.pending = self._rows(content, width, relation)

    @staticmethod
    def _rows(content, width, relation):
        for index, (text, style) in enumerate(content):
            if style == 'markdown':
                from .tui_markdown import render
                yield from render(text, width)
                continue
            if index == 1 and style == 'body':
                style = 'lead'
            kinds = ('supports', 'challenges', 'qualifies', 'inconclusive')
            if (not relation and style in kinds and not isinstance(text, ConnectionText)
                    and any(text.startswith(kind + ' → ') for kind in kinds)):
                yield clip(text, width), style
                continue
            if style == 'table':
                from .tui_model import clean
                yield clean(text), 'body'
                continue
            for paragraph in text.split('\n'):
                for line in wrap(paragraph, width):
                    yield (ConnectionText(line, text.key) if isinstance(text, ConnectionText) else line), style

    def ensure(self, count=None):
        while not self.done and (count is None or len(self.rows) < count):
            try:
                self.rows.append(next(self.pending))
            except StopIteration:
                self.done = True

    def connection_rows(self):
        self.ensure()
        rows = {}
        for i, (text, _) in enumerate(self.rows):
            if isinstance(text, ConnectionText):
                rows.setdefault(text.key, i)
        return rows

    def clamp(self, offset, visible):
        self.ensure(max(0, offset) + visible + 1)
        return max(0, min(offset, max(0, len(self.rows) - visible)))


def reader(app, width):
    relation = app.reading_relation and app.mode == 'detail'
    node = app.nodes[app.selected_id]
    # Queries replace the projection at each scientific revision. Local notes
    # are separate; manuscript freshness and volatile review views are uncached.
    key = (app.graph_revision, app.episode_id, app.selected_id,
           app.ref, app.mode, app.reading_relation, app.link_index, app.link_scope, width,
           app.note(), bool(app.recovery), getattr(app.recovery, 'personal_project', False))
    cached = getattr(app, '_reading', None)
    cacheable = app.mode in ('detail', 'raw') and node['kind'] != 'manuscript-anchor'
    if cacheable and cached and cached[0] == key:
        return cached[1]
    content = app.relationship_detail() if relation else app.detail(include_links=False, width=width)
    result = Reading(content, width, relation=relation)
    app._reading = (key if cacheable else None, result)
    app._reading_context = (app.episode_id, app.ref, app.selected_id, app.mode, relation, app.link_index, width)
    return result


def scroll(app, amount=0, *, end=False, home=False):
    width, visible = getattr(app, '_reader_size', (66, 15))
    # Volatile/freshness views are rebuilt at paint, not once per queued wheel.
    cached = getattr(app, '_reading', None)
    context = (app.episode_id, app.ref, app.selected_id, app.mode, app.reading_relation and app.mode == 'detail', app.link_index, width)
    document = cached[1] if cached and cached[0] is None and getattr(app, '_reading_context', None) == context else reader(app, width)
    before = app.scroll
    if end:
        document.ensure()
        app.scroll = max(0, len(document.rows) - visible)
    else:
        app.scroll = document.clamp(0 if home else app.scroll + amount, visible)
    return before != app.scroll
