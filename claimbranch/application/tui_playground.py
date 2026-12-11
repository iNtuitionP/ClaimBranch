"""Project-local template library and an exploratory branch graph."""

from copy import deepcopy

from claimbranch.core.canonical import ContractError
from . import playground
from .tui_model import TerminalWorkspace, wrap
from .tui_retention import personal


def available(app):
    return personal(app) and app.paper.history.schema_version in (4, 5, 14, 18)


class PlaygroundUI:
    def __init__(self, terminal):
        self.terminal = terminal
        self._project = None
        self.template_edits = {}

    @property
    def app(self):
        return self.terminal.app

    @property
    def state(self):
        project = self.app.recovery.project
        if self._project is not project:
            self._state = project.playground or playground.empty_playground()
            self._project = project
        return self._state

    def open(self, *, branch=False, title=''):
        if not available(self.app):
            raise ContractError('Open a saved personal paper to use templates.')
        self.origin = self.terminal.modal
        self.parent_buffers = self.terminal.buffers
        self.subject = self.app.episode_id, self.app.ref, self.app.selected_id
        self.title = title
        self.page = 'branches' if branch else 'templates'
        self.anchor = playground.record_reference(self.subject[2]) if branch else None
        self.card_key = None
        self.connect_key = None
        self.notice = ''
        self.index = 0
        self.terminal.modal = 'playground-library'

    def save(self, state):
        recovery = self.app.recovery
        recovery.save(self.app)
        expected = recovery.project
        candidate = expected.with_playground(state)
        recovery.store.verify_unchanged()
        recovery._write_checkpoint(candidate)
        self.notice = 'Saved in this project.'

    def choices(self):
        return self.state[self.page]

    def use(self, item):
        if self.page == 'types':
            self.name_form('Rename type', item['name'], item['id'])
        elif self.page == 'branches':
            self.branch = item
            self.scroll = 0
            if self.anchor is None:
                self.anchor = playground.record_reference(self.subject[2])
            self.terminal.modal = 'playground-branch'
        else:
            self.card_form(title=self.title or item['title'], markdown=item['markdown'], type_id=item['type_id'])

    def name_form(self, operation, current='', key=None):
        from .tui import Buffer
        self.operation = operation
        self.existing = key
        self.terminal.buffers = [Buffer(current)]
        self.terminal.modal = 'playground-name'

    def card_form(self, *, title='', markdown='', type_id=None, key=None):
        from .tui import Buffer
        self.card_key = key
        self.type_id = type_id
        self.field = 0 if not title else 1
        self.terminal.buffers = [Buffer(title), Buffer(markdown)]
        self.terminal.modal = 'playground-card'

    def build_graph(self, selected):
        state = self.state
        episode, ref, _ = self.subject
        base = self.app.paper.service.query(ref, episode_id=episode)
        graph = TerminalWorkspace(self.app.paper.history, ai_off=True)
        graph.switch_context(episode, ref)
        graph.view = deepcopy(base)
        cards = [item for item in state['cards'] if (item['episode'], item['ref']) == (episode, ref)]
        types = {row['id']: row['name'] for row in state['types']}
        graph._kind_overrides = {card['id']: types.get(card['type_id'], 'Card') for card in cards}
        graph.view['nodes'] += [dict(id=card['id'], kind='interpretation', draft=True,
                                     content=dict(title=card['title'], statement=card['markdown'] or card['title']))
                                for card in cards]
        graph.nodes = {node['id']: node for node in graph.view['nodes']}
        for index, link in enumerate(state['links']):
            a, b = link['source']['id'], link['target']['id']
            if (link['episode'], link['ref']) == (episode, ref) and a in graph.nodes and b in graph.nodes:
                graph.view['relations'].append(dict(key=f'playground-link-{index}', source_id=a, target_id=b,
                                                    type='related-to', scientific=False, draft=True, rationale=''))
        graph.projection_only = True
        graph.collapsed.clear()
        graph._build_outline()
        graph.select(selected, remember=False)
        self.graph = graph
        self.terminal.modal = 'playground-graph'

    def keep_card(self):
        t = self.terminal
        title, markdown = (buffer.text for buffer in t.buffers)
        if self.card_key:
            key = self.card_key
            saved = playground.change_card(self.state, key, title=title, markdown=markdown, type_id=self.type_id)
        else:
            episode, ref, _ = self.subject
            saved, key = playground.add_card(self.state, episode=episode, ref=ref, title=title,
                                             markdown=markdown, type_id=self.type_id)
            if self.anchor:
                saved = playground.attach_card(saved, key, self.anchor, record_ids=self.app.nodes, attachment=True)
        self.save(saved)
        if self.origin == 'candidate-quick-card':
            from .tui_candidates_ui import candidates_ui
            editor = candidates_ui(t)
            editor.quick_buffers.pop(editor.quick_owner, None)
            editor.quick_title = None
            self.origin = None
            self.parent_buffers = []
        self.build_graph(key)

    def dispatch(self, event):
        try:
            self.key(event)
        except (ContractError, OSError, ValueError) as error:
            self.notice = str(error)

    def key(self, event):
        t, mode = self.terminal, self.terminal.modal
        if event == 'escape':
            if mode == 'playground-graph' and self.connect_key:
                self.connect_key = None
            elif mode == 'playground-library':
                t.modal = self.origin
                t.buffers = self.parent_buffers
            elif mode == 'playground-template':
                self.template_edits[self.template_id] = (self.type_id, tuple(t.buffers))
                t.modal = 'playground-library'
            elif mode == 'playground-card' and self.card_key:
                self.build_graph(self.card_key)
            else:
                t.modal = 'playground-library'
            self.notice = ''
            return
        if mode == 'playground-library':
            choices = self.choices()
            if event in ('1', '2', '3'):
                self.page = {'1': 'templates', '2': 'branches', '3': 'types'}[event]
                self.index = 0
            elif event in ('up', 'down'):
                self.index = max(0, min(len(choices) - 1, self.index + (-1 if event == 'up' else 1)))
            elif isinstance(event, str) and event.startswith('template:'):
                key = event.split(':', 1)[1]
                item = next((item for item in choices if item['id'] == key), None)
                if item:
                    self.use(item)
            elif event == 'enter' and choices:
                self.use(choices[self.index])
            elif event == 'e' and self.page == 'templates' and choices:
                from .tui import Buffer
                item = choices[self.index]
                self.template_id = item['id']
                saved = self.template_edits.get(self.template_id)
                self.type_id, t.buffers = (saved if saved is not None else
                                           (item['type_id'], [Buffer(item['name']), Buffer(item['title']),
                                                              Buffer(item['markdown'])]))
                self.field = 0
                t.modal = 'playground-template'
            elif event == 'e' and self.page == 'branches' and choices:
                item = choices[self.index]
                self.name_form('Rename branch template', item['name'], item['id'])
            elif event == 'n' and self.page == 'types':
                self.name_form('New type')
            elif event == 'n':
                self.card_form(title=self.title)
            elif event == 'g' and self.state['cards']:
                self.build_graph(self.subject[2])
            return
        if mode == 'playground-name':
            if event in ('enter', 'keep'):
                name = t.buffers[0].text
                if self.operation in ('New type', 'Rename type'):
                    state = playground.remember_type(self.state, name, type_id=self.existing)
                elif self.operation == 'Save branch template':
                    state = playground.remember_branch(self.state, name, root=self.card_key)
                elif self.operation == 'Rename branch template':
                    state = playground.rename_branch(self.state, self.existing, name)
                else:
                    card = next(row for row in self.state['cards'] if row['id'] == self.card_key)
                    state = playground.remember_template(self.state, name, title=card['title'],
                                                         markdown=card['markdown'], type_id=card['type_id'])
                self.save(state)
                t.modal = 'playground-library'
            else:
                t.buffers[0].key(event, 66)
            return
        if mode in ('playground-card', 'playground-template'):
            template = mode == 'playground-template'
            if event == 'tab':
                self.field = (self.field + 1) % len(t.buffers)
            elif event == '\x14':
                types = [None, *(item['id'] for item in self.state['types'])]
                self.type_id = types[(types.index(self.type_id) + 1) % len(types)]
            elif event == 'keep' and template:
                name, title, markdown = (buffer.text for buffer in t.buffers)
                self.save(playground.remember_template(self.state, name, title=title, markdown=markdown,
                                                       type_id=self.type_id, template_id=self.template_id))
                self.template_edits.pop(self.template_id, None)
                t.modal = 'playground-library'
            elif not template and (event == 'keep' or event == 'enter' and self.field == 0):
                self.keep_card()
            elif self.field == len(t.buffers) - 1 or (
                    event != 'enter' and not (isinstance(event, tuple) and '\n' in event[1])):
                t.buffers[self.field].key(event, 68)
            return
        if mode == 'playground-branch' and event in ('up', 'down', 'page-up', 'page-down'):
            self.scroll = max(0, self.scroll + {'up': -1, 'down': 1, 'page-up': -8, 'page-down': 8}[event])
            return
        if mode == 'playground-branch' and event in ('enter', 'keep'):
            episode, ref, _ = self.subject
            saved, root = playground.instantiate_branch(self.state, self.branch['id'], episode=episode, ref=ref,
                                                         anchor=self.anchor, record_ids=set(self.app.nodes))
            self.save(saved)
            self.build_graph(root)
        if mode == 'playground-graph':
            from .tui_graph import move_graph
            if event in ('left', 'right', 'up', 'down'):
                move_graph(self.graph, event)
            chosen = isinstance(event, str) and event.startswith('card:')
            if chosen:
                self.graph.select(event.split(':', 1)[1])
            card = next((item for item in self.state['cards'] if item['id'] == self.graph.selected_id), None)
            if self.connect_key and (event == 'enter' or chosen):
                peer = (dict(kind='card', id=card['id']) if card else
                        playground.record_reference(self.graph.selected_id))
                source = self.connect_key
                self.save(playground.attach_card(self.state, source, peer, record_ids=self.app.nodes))
                self.connect_key = None
                self.build_graph(source)
            elif event == 'c' and card:
                self.connect_key = card['id']
            elif event in ('e', 'enter') and card:
                self.card_form(title=card['title'], markdown=card['markdown'], type_id=card['type_id'], key=card['id'])
            elif event in ('t', 'b') and card:
                self.card_key = card['id']
                self.name_form('Save card template' if event == 't' else 'Save branch template')
            elif event == 'n':
                self.anchor = (dict(kind='card', id=card['id']) if card else
                               playground.record_reference(self.graph.selected_id))
                self.card_form()

    def draw(self, frame):
        from .tui import Frame, compose
        t, mode = self.terminal, self.terminal.modal
        w, h = frame.width, frame.height
        if w < 48 or h < 18:
            out = Frame(w, h)
            out.put(1, 2, 'Resize to continue. Esc returns.', 'muted', w - 4)
            return out
        if mode == 'playground-graph':
            out = compose(self.graph, w, h)
            out.fill(h - 3, 0, w, 'canvas')
            out.put(h - 3, 2, 'Choose a card · Enter connect · Esc cancel' if self.connect_key else
                    'Playground drafts · E edit · N add branch · C connect · T/B save template · Esc library',
                    'top_accent', w - 4)
            for key, (x, y, width, height) in out.graph_hits.items():
                for row in range(y, y + height):
                    out.card_actions.append((row, x, x + width, 'card:' + key))
        else:
            out = Frame(w, h)
            measure = min(w - 8, 84)
            if mode == 'playground-library':
                x = 4
                for key, label in (('1', '[Card templates]'), ('2', '[Branch templates]'), ('3', '[Types]')):
                    right = x + len(label)
                    if right < w:
                        out.put(2, x, label, 'top_accent', len(label))
                        out.card_actions.append((2, x, right, key))
                    x = right + 2
                choices = self.choices()
                start = max(0, self.index - max(1, h - 12))
                for index, item in enumerate(choices[start:start + h - 9], start):
                    y = 5 + index - start
                    out.put(y, 4, item['name'], 'selected' if index == self.index else 'body', measure)
                    out.card_actions.append((y, 4, 4 + measure, 'template:' + item['id']))
                out.put(h - 3, 4, '1–3 switch · Enter use · E edit · N new · G draft graph · Esc back', 'top_accent', measure)
            elif mode == 'playground-branch':
                out.put(2, 4, 'Add branch · ' + self.branch['name'], 'brand', measure)
                anchor = self.anchor['id']
                out.put(4, 4, 'Attach to ' + (self.app.title(anchor) if anchor in self.app.nodes else anchor), 'heading', measure)
                titles = {card['id']: card['title'] for card in self.branch['cards']}
                lines = [line for card in self.branch['cards'] for line in wrap(card['title'], measure)]
                lines.append('')
                for edge in self.branch['edges']:
                    key = edge['target']['id']
                    title = (self.app.title(key) if edge['target']['kind'] == 'record' and key in self.app.nodes
                             else titles.get(key, key))
                    lines.extend(wrap(titles[edge['source']['id']] + ' · related to · ' + title, measure))
                shown = max(1, h - 11)
                self.scroll = min(self.scroll, max(0, len(lines) - shown))
                for index, line in enumerate(lines[self.scroll:self.scroll + shown]):
                    out.put(6 + index, 4, line, 'body', measure)
                out.put(h - 3, 4, '↑↓ Read · Enter Add draft cards and links · Esc Back', 'top_accent', measure)
            else:
                template = mode == 'playground-template'
                title = (self.operation if mode == 'playground-name' else 'Edit template' if template
                         else 'Edit draft card' if self.card_key else 'Add draft card')
                out.put(2, 4, title, 'brand', measure)
                if mode == 'playground-name' and self.operation == 'Save branch template':
                    out.put(4, 4, 'Saves titles, Markdown headings and recorded references.', 'muted', measure)
                if mode in ('playground-card', 'playground-template'):
                    type_name = next((item['name'] for item in self.state['types'] if item['id'] == self.type_id), 'Card')
                    out.put(4, 4, 'Type · ' + type_name + '   Ctrl+T choose', 'heading', measure)
                field = self.field if mode in ('playground-card', 'playground-template') else 0
                labels = ('Name', 'Title', 'Markdown') if template else ('Name',) if mode == 'playground-name' else ('Title', 'Markdown')
                for i, buffer in enumerate(t.buffers):
                    y = 6 + 3 * i
                    out.put(y, 4, labels[i], 'heading', measure)
                    lines, cursor_y, cursor_x = buffer.position(measure)
                    available = max(1, h - y - 5) if labels[i] == 'Markdown' else 1
                    start = max(0, cursor_y - available + 1)
                    for row, (line, *_rest) in enumerate(lines[start:start + available]):
                        out.put(y + 1 + row, 4, line, 'selected' if field == i else 'body', measure)
                    if field == i and y+1+cursor_y-start < h-3:
                        out.cursor = y + 1 + cursor_y - start, 4 + min(cursor_x, measure - 1)
                out.put(h - 3, 4, 'Ctrl+S Keep · Tab choose field · Esc Back', 'top_accent', measure)
        out.put(h - 1, 2, self.notice, 'top_warning', w - 4)
        return out


def playground_ui(terminal):
    if not hasattr(terminal, '_playground_ui'):
        terminal._playground_ui = PlaygroundUI(terminal)
    return terminal._playground_ui
