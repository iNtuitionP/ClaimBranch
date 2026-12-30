"""Manual reasoning construction, bound to an explicit existing-node work."""
from .tui_markdown_menu import blank_line
from .tui_retention import personal, recovery_copy
from copy import deepcopy

from .tui_work_recovery import enabled as encrypted_writing
from claimbranch.core.graph_edits import NATIVE_REVISION_ACTIONS, native_revision, native_revision_fields
from claimbranch.core.graph_vocabulary import EDGE_KINDS, scientific_choices
from claimbranch.core.canonical import ContractError
from .tui_model import TerminalWorkspace, wrap
from .tui_review import EDIT_FIELDS, FIELD_LABELS as LABELS
from .tui_sections import PROSE_FIELDS


def draft_groups(app):
    if not personal(app):
        return {}
    groups = {}
    for key, work in app.review.candidate_works.items():
        if work.owner[:2] == (app.episode_id, app.ref):
            ids = work.pending_ids(app.nodes) | app.review.candidate_inputs.get(key, {}).keys()
            if ids:
                groups[key] = len(ids)
    return groups


FORM_FIELDS = {'claim': ('role', 'parent_ids', 'statement', 'scope'),
               'scientific-edge': ('source_id', 'target_id', 'edge_type', 'rationale'),
               'interpretation': ('statement', 'observation_ids'),
               'experiment-plan': ('claim_id', 'objective', 'conditions', 'metric.name',
                                   'metric.definition', 'metric.unit', 'metric.comparison')}

NEW_NODES = (
    ('claim', 'Claim', 'A statement you want to examine.'),
    ('interpretation', 'Interpretation', 'A possible explanation of observations.'),
    ('experiment-plan', 'Unrun experiment', 'A test you want to run and what it would measure.'),
    ('result', 'Result draft', 'Record a measurement and its source for later review.'),
)


def field_value(body, field):
    """Address a form field without flattening the canonical metric record."""
    for part in field.split('.'):
        body = body[part]
    return body


def set_field(body, field, value):
    parts = field.split('.')
    for part in parts[:-1]:
        body = body[part]
    body[parts[-1]] = value


class CandidatesUI:
    def __init__(self, terminal):
        self.terminal = terminal
        self.index = 0
        self.notice = ''
        self.owner_key = None
        self.native_edit = None
        self.markdown = None
        self.quick_title = None
        self.quick_buffers = {}
        self.plan_page = 0
        self.plan_paint = None

    @property
    def app(self):
        return self.terminal.app

    @property
    def work(self):
        return self.app.review.candidate_works[self.owner_key]

    @property
    def inputs(self):
        return self.app.review.candidate_inputs.setdefault(self.owner_key, {})

    def open(self, mode):
        self.index, self.notice = 0, ''
        self.plan_page, self.plan_paint = 0, None
        self.terminal.modal = 'candidate-' + mode

    def enter(self, action, *, peer=None, inline=True):
        self.native_edit = None
        if action == 'new-kind':
            self.quick_title = None
            if personal(self.app) and self.app.paper.history.schema_version in (4, 5, 14, 18):
                from .tui import Buffer
                self.quick_owner = self.app.review.key
                self.terminal.buffers = [self.quick_buffers.setdefault(self.quick_owner, Buffer(''))]
                self.open('quick-card')
            else:
                self.open('new-kind')
            return
        if action == 'drafts':
            self.owners = list(draft_groups(self.app))
            self.open('owners')
            if len(self.owners) == 1:
                self.dispatch('enter')
            return
        if action == 'owners':
            self.owners = [key for key, work in self.app.review.candidate_works.items()
                           if work.records or self.app.review.candidate_inputs.get(key)]
            self.open('owners')
            return
        self.owner_key = self.app.review.key
        self.app.review.candidates()
        if action == 'branch':
            node = self.app.nodes[self.app.selected_id]
            if node['kind'] != 'claim':
                raise ContractError('Choose a claim to own the branch.')
            self.new('claim')
            self.record['body'].update(role='main' if node['content']['role'] == 'thesis' else 'subclaim',
                                       parent_ids=[node['id']])
            self.initial_record = deepcopy(self.record)
            self.index = self.fields.index('statement')
        elif action == 'connect':
            node = self.app.nodes[self.app.selected_id]
            endpoint = 'target_id' if node['kind'] == 'claim' else 'source_id'
            if peer is not None and scientific_choices(node['kind'], self.app.nodes[peer]['kind']):
                endpoint = 'source_id'
            if endpoint == 'source_id' and node['kind'] not in EDGE_KINDS['supports'].sources:
                raise ContractError('Choose a claim, observation or interpretation to start this connection.')
            self.new('scientific-edge')
            self.record['body'][endpoint] = node['id']
            other = 'source_id' if endpoint == 'target_id' else 'target_id'
            if peer is not None:
                self.record['body'][other] = peer
            self.initial_record = deepcopy(self.record)
            self.index = self.fields.index('edge_type' if peer is not None else other)
        elif action in ('claim', 'scientific-edge', 'experiment-plan', 'interpretation'):
            self.new(action)
        else:
            self.open('list')

        if inline and action in ('claim', 'branch', 'interpretation', 'experiment-plan'):
            self.document()

    def document(self, back=None):
        if personal(self.app):
            from .tui_card_document import DraftDocument
            DraftDocument(self, back=back)

    def edit_native(self, proposal, record, *, direct=False):
        from .native_graph_proposals import NativeTopology
        if isinstance(proposal, NativeTopology):
            if record['action'] in NATIVE_REVISION_ACTIONS:
                episode, ref, anchor = proposal.owner
                base = self.app.paper.history.view(ref, episode_id=episode)
                before, after = native_revision(base, anchor, record)
                kind = after['kind']
                allowed = {name: after['body'][name] for name in native_revision_fields()[kind] if name in after['body']}
                self.native_before = {'title': before['title'],
                                      **{key: before['body'].get(key) for key in allowed}}
                title = record['patch'].get('title', before['title'])
                self.record = {'id': after['id'], 'kind': kind, 'body': {'title': title, **allowed}}
                self.fields = ('title', *(field for field in FORM_FIELDS.get(kind, tuple(allowed))
                                          if field.split('.')[0] in allowed))
            else:
                body = record['body'] if record['action'] == 'create_edge' else {'rationale': record['rationale']}
                self.record = {'id': proposal.id, 'kind': 'scientific-edge', 'body': deepcopy(body)}
                self.fields = tuple(body) if len(body) == 1 else FORM_FIELDS['scientific-edge']
        else:
            self.record = deepcopy(record)
            self.fields = tuple(field for field in FORM_FIELDS[record['kind']] if field != 'claim_id')
        self.native_edit = proposal
        self.open('form')
        if not isinstance(proposal, NativeTopology):
            self.document(None if direct else 'llm-review')

    def return_native(self, *, back=False):
        t = self.terminal
        from .native_graph_proposals import NativeTopology
        if isinstance(self.native_edit, NativeTopology):
            initial = self.native_edit.amendment
            body = self.record['body']
            if initial['action'] in NATIVE_REVISION_ACTIONS:
                patch = {key: value for key, value in body.items() if value != self.native_before[key]}
                if not patch:
                    if back:
                        return self.resume_comparison('No changes to the recorded item. Previous proposal restored.')
                    raise ContractError('Change at least one field or press Esc to return to the previous proposal.')
                replace = {'patch': patch}
            else:
                replace = {'body': body} if initial['action'] == 'create_edge' else body
            t.native_plan_edits[self.native_edit.id] = deepcopy({**initial, **replace})
        else:
            t.native_plan_edits[self.native_edit.id] = deepcopy(self.record)
        self.resume_comparison()

    def resume_comparison(self, notice=''):
        t = self.terminal
        t.native_plan_basis = None
        t.native_plan_notice = notice
        t.save_scroll, t.modal = 0, 'llm-review'
        self.native_edit = None

    def owner_text(self, key=None):
        if self.native_edit:
            episode, ref, claim = self.native_edit.owner
            return f'{episode} / {ref} / @{claim}'
        owner = self.app.review.candidate_works[key or self.owner_key].owner
        if (self.app.episode_id, self.app.ref) == owner[:2]:
            node = self.app.nodes.get(owner[2])
        else:
            view = self.app.paper.service.query(owner[1], episode_id=owner[0])
            node = next((item for item in view['nodes'] if item['id'] == owner[2]), None)
        if node is None:
            return f'{owner[0]} / {owner[1]} / @{owner[2]} · Removed node'
        content = node['content']
        return owner[0] + ' / ' + owner[1] + ' / ' + (content.get('statement') or content.get('objective') or content.get('question') or owner[2])

    def new(self, kind):
        if len(set(self.inputs) | set(self.work.records)) >= 64:
            raise ContractError('Work holds at most 64 candidates/unfinished forms; remove one before adding.')
        if kind == 'interpretation':
            from .paper_candidates import interpretation_unavailable
            reason = interpretation_unavailable(self.app.paper, self.work.owner,
                [*self.work.records.values(), *self.inputs.values()])
            if reason:
                raise ContractError(reason)
        body = {'claim': {'role': '', 'parent_ids': [], 'statement': '', 'scope': ''},
                'interpretation': {'statement': '', 'observation_ids': []},
                'scientific-edge': {'source_id': '', 'target_id': '', 'edge_type': '', 'rationale': ''},
                'experiment-plan': {'claim_id': '', 'objective': '', 'status': 'planned', 'conditions': '',
                                    'metric': {'name': '', 'definition': '', 'unit': '', 'comparison': ''}}}[kind]
        self.record = {'id': self.work.allocate_id(), 'kind': kind, 'body': body}
        self.initial_record = deepcopy(self.record)
        self.fields = FORM_FIELDS[kind]
        self.open('form')

    def retain(self):
        if self.native_edit:
            return
        # Browsing a pristine form creates no pending text.
        if self.record == getattr(self, 'initial_record', None) and self.record['id'] not in self.items():
            return
        prior = self.work.records.get(self.record['id'])
        blank = all(not field_value(self.record['body'], field) for field in FORM_FIELDS[self.record['kind']])
        if self.record == prior:
            self.inputs.pop(self.record['id'], None)
        elif prior is not None or not blank or self.record['id'] in self.inputs:
            self.inputs[self.record['id']] = deepcopy(self.record)

    def items(self):
        return {**self.work.records, **self.inputs}

    def nodes(self):
        if self.native_edit:
            episode, ref, _ = self.native_edit.owner
            return {node['id']: node for node in self.app.paper.service.query(ref, episode_id=episode)['nodes']}
        binding = (self.work, self.app.paper.history, self.work.revision)
        if getattr(self, '_nodes_binding', None) == binding:
            return self._nodes_cache
        episode, ref, _ = self.work.owner
        source = self.app.paper.service.query(ref, episode_id=episode)['nodes']
        nodes = {node['id']: node for node in source}
        for record in self.work.records.values():
            if record['kind'] in ('claim', 'experiment-plan', 'interpretation'):
                nodes[record['id']] = {'id': record['id'], 'kind': record['kind'], 'content': record['body'], 'draft': True}
        self._nodes_binding, self._nodes_cache = binding, nodes
        return nodes

    def node_text(self, key):
        node = self.nodes().get(key)
        if not node:
            return 'Choose a record' if not key else 'Missing endpoint / repair this choice'
        text = node['content'].get('statement') or node['content'].get('objective') or node['content'].get('question') or key
        alias = (self.app.node_label(key) if key in self.app.nodes else
                 '@' + key if self.native_edit else self.work.alias(key)) + ' '
        return alias + ('DRAFT / ' if node.get('draft') else '') + text

    def record_text(self, record):
        body = record['body']
        if record['kind'] == 'scientific-edge':
            return self.node_text(body['source_id']) + ' ' + (body['edge_type'] or '?') + ' → ' + self.node_text(body['target_id'])
        if record['kind'] == 'experiment-plan':
            target = body['claim_id']
            endpoint = (self.app.node_label(target) if target in self.app.nodes else self.work.alias(target)) if target in self.nodes() else self.node_text(target)
            return 'Tests ' + endpoint + ' · ' + (body['objective'] or 'Unfinished plan')
        return body.get('statement') or ('Unfinished interpretation' if record['kind'] == 'interpretation' else 'Unfinished claim')

    def field_text(self, field):
        value = field_value(self.record['body'], field)
        if field == 'observation_ids':
            return ' / '.join(self.node_text(key) for key in value) or 'No observations linked. Choose explicitly; this is not confirmed evidence.'
        if field == 'parent_ids':
            return ' / '.join(self.node_text(key) for key in value) or 'Choose a parent; this is hierarchy, not support.'
        if field in ('source_id', 'target_id', 'claim_id'):
            return self.node_text(value)
        return value or 'Not written yet'

    def field_label(self, field):
        if field == 'title':
            return 'Title'
        if field == 'statement' and self.record['kind'] == 'interpretation':
            return 'Interpretation statement'
        return LABELS.get(field, field)

    def dependencies(self, key):
        # Include both kept and unfinished references; neither version vanishes.
        return self.work.dependent_ids(list(self.work.records.values()) + list(self.inputs.values()), key)

    def picking_multiple(self):
        return self.editing == 'observation_ids' or (self.editing == 'parent_ids' and self.native_edit is not None
            and self.native_edit.amendment.get('action') == 'edit_node')

    def edit_field(self):
        from .tui import Buffer
        self.editing = self.fields[self.index]
        self.form_index = self.index
        body, field = self.record['body'], self.editing
        nodes = self.nodes()
        if field == 'role':
            self.choices = [('main', 'Main claim under the thesis'), ('subclaim', 'Subclaim under another claim')]
        elif field == 'edge_type':
            self.choices = [(value, EDGE_KINDS[value].label + ' / ' + EDGE_KINDS[value].definition)
                            for value in scientific_choices(
                                nodes.get(body.get('source_id'), {}).get('kind'),
                                nodes.get(body.get('target_id'), {}).get('kind'))]
        elif field == 'observation_ids':
            self.choices = [(key, self.node_text(key) + ' / ' + node['content']['status'])
                            for key, node in nodes.items() if node['kind'] == 'observation']
        elif field in ('parent_ids', 'source_id', 'target_id', 'claim_id'):
            excluded = {self.record['id']}
            if field == 'parent_ids' and not self.native_edit:
                excluded.update(self.work.dependents(self.record['id']))
            def eligible(node):
                if node['id'] in excluded:
                    return False
                if field == 'parent_ids':
                    return node['kind'] == 'claim' and (not body['role'] or
                        ((node['content']['role'] == 'thesis') == (body['role'] == 'main')))
                if field == 'source_id':
                    return node['kind'] in EDGE_KINDS['supports'].sources and node['id'] != body.get('target_id')
                return node['kind'] == 'claim' and node['id'] != body.get('source_id')
            self.choices = [(key, self.node_text(key)) for key, node in nodes.items() if eligible(node)]
        else:
            self.terminal.buffers, self.terminal.field = [Buffer(field_value(body, field) or '')], 0
            self.open('text')
            return
        self.open('pick')
        current = field_value(body, field)
        if self.picking_multiple():
            self.picked = set(current)
        if field == 'parent_ids':
            current = current[0] if current else None
        self.index = next((i for i, choice in enumerate(self.choices) if choice[0] == current), 0)

    def graph_open(self):
        self.work.require_current()
        records = self.work.records
        from .paper_candidates import is_detached_draft
        detached = {key for key, record in records.items() if is_detached_draft(record)}
        waiting = set(detached)
        for key in detached:
            waiting.update(self.work.dependent_ids(records.values(), key))
        episode, ref, node = self.work.owner
        projection = self.project(keep_out=waiting)
        self.source_ai = projection['source_ai_influenced']
        self.source_ai |= any(origin.ai_influenced for origin in self.work.origins.values())
        base = self.app.paper.service.query(ref, episode_id=episode)
        graph = TerminalWorkspace(self.app.paper.history, ai_off=not self.app.paper.ai_available)
        graph.ref, graph.view = ref, {**base, **projection['graph']}
        placeholders = [{'id': key, 'kind': item['kind'], 'draft': True,
                         'content': {**item['body'], **({'status': 'proposed'} if item['kind'] == 'claim' else {})}}
                        for key, item in records.items() if key in waiting and item['kind'] != 'scientific-edge']
        graph.view['nodes'] = graph.view['nodes'] + placeholders
        graph.nodes = {item['id']: item for item in graph.view['nodes']}
        graph.projection_only = True
        # Original aliases must not change merely because draft IDs sort earlier.
        graph._label_overrides = {key: self.app.node_label(key) for key in self.app.nodes if key in graph.nodes}
        for key, item in self.work.records.items():
            if key not in graph._label_overrides and key in graph.nodes:
                graph._label_overrides[key] = self.work.alias(key)
        graph.graph_spacing, graph.density = self.app.graph_spacing, self.app.density
        graph._build_outline()
        # Opening an authored draft graph reveals that candidate's actual path,
        # while the source workspace keeps its independent folds and writing.
        items = list(self.items().values())
        chosen = items[min(self.index, len(items) - 1)] if items else None
        target = (chosen['id'] if chosen and chosen['id'] in graph.nodes else
                  chosen['body'].get('source_id', node) if chosen else node)
        graph.select(target if target in graph.nodes else node, remember=False)
        self.graph = graph
        self.waiting_links = sum(records[key]['kind'] == 'scientific-edge' for key in waiting)
        self.open('graph')

    def project(self, *, keep_out=()):
        records = []
        for key, record in self.work.records.items():
            if key in keep_out:
                continue
            missing = [('Interpretation statement' if field == 'statement' and record['kind'] == 'interpretation' else LABELS[field]) for field in FORM_FIELDS[record['kind']]
                       if field != 'observation_ids' and (not field_value(record['body'], field) or
                       (isinstance(field_value(record['body'], field), str) and not field_value(record['body'], field).strip()))]
            if missing:
                raise ContractError(self.app.review.label(key) + ' needs: ' + ', '.join(missing) + '. Enter edits; d removes the draft.')
            records.append(record)
        episode, ref, _ = self.work.owner
        self.work.require_current()
        return self.app.paper.service.project_draft(ref, records, episode_id=episode)

    def dispatch(self, event):
        mode = self.terminal.modal
        try:
            self.key(event)
            if mode == 'candidate-list' and self.terminal.modal == 'candidate-form' and event in ('n','p','i','l'):
                self.document(mode)
        except (ContractError, ValueError) as error:
            self.notice = str(error)
            self.app.message = str(error)

    def observation_lines(self):
        node = self.observation
        content, metric = node['content'], node['content'].get('metric', {})
        return [self.app.node_label(node['id']) + ' / ' + content['statement'],
                'Status: ' + content['status'],
                'Value: ' + str(content.get('value', 'Not supplied')) + ' ' + metric.get('unit', ''),
                'Conditions: ' + content.get('conditions', 'Not supplied'),
                'Measurement: ' + metric.get('name', 'Not supplied'),
                'Definition: ' + metric.get('definition', 'Not supplied'),
                'Comparison: ' + metric.get('comparison', 'Not supplied'),
                'Source reference (not opened): ' + content.get('source_ref', 'Not supplied')]

    @staticmethod
    def require_reusable(record, draft):
        for label, text in (('interpretation', record['body']['statement']), ('reason', draft['rationale'])):
            if len(text) > 12000 or len(text.encode('utf-8')) > 16384:
                raise ContractError('Shorten the ' + label + ' to 12,000 characters / 16,384 UTF-8 bytes before reuse. Existing judgment retained.')

    def key(self, event):
        t, mode = self.terminal, self.terminal.modal.removeprefix('candidate-')
        if mode == 'text' and self.markdown:
            if not self.markdown.key(event):
                self.markdown = None
            return
        if event == 'escape':
            if mode == 'new-kind' and getattr(self, 'quick_title', None) is not None:
                t.buffers = [self.quick_title]
                self.open('quick-card')
            elif mode == 'observation':
                self.open('pick')
                self.index = self.observation_index
            elif mode == 'text':
                if t.buffers[0].text != t.buffers[0].initial:
                    set_field(self.record['body'], self.editing, t.buffers[0].text)
                self.retain()
                self.open('form')
                self.index = self.form_index
            elif mode == 'pick':
                self.open('form')
                self.index = self.form_index
            elif mode == 'form':
                if self.native_edit:
                    self.return_native(back=True)
                else:
                    self.retain()
                    self.open('list')
            elif mode in ('graph', 'remove', 'source', 'judgment'):
                if mode == 'graph' and self.graph.focus != 'outline':
                    self.graph.focus, self.graph.scroll = 'outline', 0
                    self.graph.reading_relation = False
                else:
                    self.open('list')
                    if mode == 'judgment':
                        self.index = self.return_index
            else:
                t.modal = None
            return
        height, width = t.screen.getmaxyx()
        if width < 48 or height < 18:
            return
        if mode == 'quick-card':
            buffer = t.buffers[0]
            if event == 'source':
                from .tui_playground import playground_ui
                playground_ui(t).open(title=buffer.text)
            elif event == '\x14':
                self.quick_title = buffer
                self.open('new-kind')
            elif event in ('enter', 'keep'):
                title = buffer.text.strip()
                if not title:
                    self.notice = 'Write a title to keep a card.'
                    return
                self.owner_key = self.app.review.key
                self.app.review.candidates()
                self.new('claim')
                self.record['body']['statement'] = title
                self.work.put(self.record)
                self.work.toggle(self.record['id'])
                self.quick_buffers.pop(self.quick_owner, None)
                self.quick_title = None
                self.open('list')
                self.index = list(self.items()).index(self.record['id'])
                self.graph_open()
            elif isinstance(event, tuple) and event[0] == 'paste' and ('\n' in event[1] or '\r' in event[1]):
                self.notice = 'The title is one line.'
            else:
                buffer.key(event, width - 12)
            return
        if mode == 'text':
            if event == 'keep':
                self.key('escape')
            elif (event == '/' and self.editing in PROSE_FIELDS
                  and blank_line(t.buffers[0])):
                from .tui_markdown_menu import MarkdownMenu
                self.markdown = MarkdownMenu(t.buffers[0], kind=self.record['kind'])
            else:
                t.buffers[0].key(event, width - 8)
            return
        if mode == 'graph':
            return self.graph_key(event)
        if mode in ('remove', 'source', 'judgment', 'observation') and event in ('up', 'down', 'page-up', 'page-down'):
            self.index = max(0, self.index + (-1 if event == 'up' else 1 if event == 'down' else -8 if event == 'page-up' else 8))
            return
        if mode == 'observation':
            return
        if mode == 'judgment':
            if event == 'enter':
                self.work.require_current()
                if (self.reuse_record != self.work.records.get(self.reuse_record['id'])
                        or self.app.review.key != self.owner_key
                        or self.reuse_draft != self.app.draft()
                        or self.reuse_revision != self.work.session.state()['revision']):
                    raise ContractError('Work changed. Cancel and inspect the interpretation and judgment again.')
                self.require_reusable(self.reuse_record, self.reuse_draft)
                self.app.keep_draft(self.reuse_record['body']['statement'], self.reuse_draft['rationale'])
                self.open('list')
                self.index = self.return_index
                self.notice = 'Interpretation reused as this work\'s judgment. Reason retained; review again.'
            return
        length = (len(NEW_NODES) if mode == 'new-kind' else len(self.owners) if mode == 'owners' else len(self.fields) if mode == 'form' else
                  len(self.choices) if mode == 'pick' else len(self.items()))
        if mode in ('owners', 'list') and isinstance(event, tuple) and event[0] == 'draft-row':
            if not 0 <= event[1] < length:
                return
            self.index = event[1]
            self.notice = ''
            if mode == 'list':
                return
            event = 'enter'
        if event in ('up', 'k', 'down', 'j', 'home', 'end', 'page-up', 'page-down'):
            self.index = (0 if event == 'home' else max(0, length - 1) if event == 'end' else
                          max(0, min(length - 1, self.index + {'up': -1, 'k': -1, 'down': 1, 'j': 1, 'page-up': -5, 'page-down': 5}[event])))
            self.notice = ''
            return
        if mode == 'new-kind' and event == 'enter':
            kind = NEW_NODES[self.index][0]
            title_buffer = getattr(self, 'quick_title', None)
            if kind == 'result':
                from .tui_intake_ui import intake_ui
                ui = intake_ui(t)
                ui.enter('new')
                if title_buffer and title_buffer.text.strip():
                    ui.service.retain(ui.entry_id, 'observation', title_buffer.text.strip())
            else:
                self.enter(kind, inline=False)
                first = {'claim': 'statement', 'interpretation': 'statement', 'experiment-plan': 'objective'}[kind]
                if title_buffer:
                    self.record['body'][first] = title_buffer.text.strip()
                    self.retain()
                self.index = self.fields.index(first)
            if title_buffer:
                self.quick_buffers.pop(self.quick_owner, None)
            self.quick_title = None
            if t.modal == 'candidate-form':
                self.document('candidate-list')
        elif mode == 'owners' and event == 'enter' and self.owners:
            self.owner_key = self.owners[self.index]
            self.app.open_work_key(self.owner_key)
            self.open('list')
        elif mode == 'form':
            if event == 'enter':
                self.edit_field()
            elif event == 'r' and self.can_record_connection():
                from .tui_graph_edit import disconnect_ui
                self.retain()
                disconnect_ui(t).open_connection(self.record, self.owner_key)
            elif event == 'keep':
                if self.native_edit:
                    self.return_native()
                    return
                self.work.put(self.record)
                self.inputs.pop(self.record['id'], None)
                self.open('list')
                self.index = list(self.items()).index(self.record['id'])
                try:
                    self.project()
                    self.notice = (recovery_copy(self.app, 'Draft kept; included in encrypted checkpoints. g shows the graph.') if encrypted_writing(self.app) else 'Draft kept for this session. g shows the draft graph.')
                except ContractError as error:
                    self.notice = 'Draft kept. Graph unavailable: ' + str(error)
        elif mode == 'pick':
            if self.editing == 'observation_ids' and event == 'r' and self.choices:
                self.observation_index = self.index
                self.observation = deepcopy(self.nodes()[self.choices[self.index][0]])
                self.open('observation')
            elif self.picking_multiple() and event == ' ' and self.choices:
                value = self.choices[self.index][0]
                self.picked.symmetric_difference_update({value})
            elif event == 'enter' and (self.choices or self.picking_multiple()):
                multiple = self.picking_multiple()
                if multiple:
                    value = sorted(self.picked)
                else:
                    value = self.choices[self.index][0]
                if self.editing == 'parent_ids' and not multiple and not self.record['body']['role']:
                    role = self.nodes()[value]['content'].get('role')
                    self.record['body']['role'] = 'main' if role == 'thesis' else 'subclaim'
                self.record['body'][self.editing] = [value] if self.editing == 'parent_ids' and not multiple else value
                self.retain()
                self.open('form')
                self.index = self.form_index
        elif mode == 'remove':
            if event in ('1', '2'):
                ids = {self.remove_id, *(self.dependencies(self.remove_id) if event == '2' else [])}
                for key in ids:
                    if key in self.work.records:
                        self.work.remove(key)
                    self.inputs.pop(key, None)
                    self.work.discard_identity(key)
                self.open('list')
                self.notice = 'Removed from this work. Any retained dependent draft needs repair.'
        elif mode == 'source' and event == 'enter':
            self.work.refresh_source(expected_changes=self.refresh_changes, unfinished=list(self.inputs.values()))
            self.open('list')
            self.notice = 'Source refreshed. Retained draft values may replace newer source values; inspect final review.'
        elif mode == 'list':
            records = self.items()
            self.index = min(self.index, max(0, len(records) - 1))
            key = list(records)[self.index] if records else None
            if event in ('+', 'left', 'right') or isinstance(event, tuple) and event[0] in ('+', 'left', 'right'):
                self.plan_action(key, event)
            elif event == 'n':
                self.new('claim')
            elif event == 'l':
                self.new('scientific-edge')
            elif event == 'p':
                self.new('experiment-plan')
            elif event == 'i':
                self.new('interpretation')
            elif key and event == 'J':
                record = self.work.records.get(key)
                if not record and records[key]['kind'] == 'interpretation':
                    raise ContractError('Keep this interpretation first: Enter edits the form; Ctrl+S keeps it.')
                if not record or record['kind'] != 'interpretation' or key in self.app.review.records():
                    raise ContractError('Choose a kept new interpretation. Existing source text keeps its own provenance; edit your judgment in Work.')
                if self.inputs.get(key):
                    raise ContractError('Keep or discard the unfinished interpretation edits before reusing its wording.')
                if not record['body']['statement'].strip():
                    raise ContractError('Write the interpretation before reusing it as a judgment.')
                self.work.require_current()
                if self.app.review.key != self.owner_key:
                    raise ContractError('Return to this owning work before reusing its interpretation.')
                self.return_index = self.index
                self.reuse_record, self.reuse_draft = record, self.app.draft()
                self.require_reusable(record, self.reuse_draft)
                self.reuse_revision = self.work.session.state()['revision']
                self.open('judgment')
            elif event == 'g':
                self.graph_open()
            elif event == 'b':
                self.app.open_work_key(self.owner_key)
                t.modal = None
                t.key('w')
            elif event == 's':
                self.refresh_changes = self.work.source_changes(list(self.inputs.values()))
                if self.refresh_changes:
                    self.open('source')
                else:
                    self.work.refresh_source()
                    self.notice = 'Source binding refreshed. Drafts retained; validate graph and review again.'
            elif personal(self.app) and (event in ('a', 'A') or event == 'R' and self.work.origins):
                from .tui_personal import personal_ui
                personal_ui(t).start_draft_review(self, key)
            elif event == 'R':
                self.app.open_work_key(self.owner_key)
                self.app.review.prepare_changes()
                t.modal = None
                t.key('w')
            elif key and event == 'enter':
                self.record = deepcopy(records[key])
                self.fields = (EDIT_FIELDS if key in self.app.review.records() else FORM_FIELDS)[self.record['kind']]
                self.open('form')
                if key not in self.app.review.records():
                    self.document('candidate-list')
            elif key and event == 'h':
                origin = self.work.origins.get(key)
                from claimbranch.core.canonical import decode
                if origin and decode(origin.payload)['schema'].endswith(('/v4', '/v5')):
                    from .native_graph_proposals import saved_native_details
                    t.native_origin_details = saved_native_details(origin, self.app.paper.history)
                    t.save_scroll, t.modal = 0, 'llm-origin'
            elif key and event == 'u':
                if key in self.work.records:
                    kept = self.work.unkeep(key)
                    self.inputs.setdefault(key, kept)
                self.notice = 'Retained as unfinished text; excluded from graph/review. Dependent kept drafts may need repair.'
            elif key and event == ' ':
                self.work.toggle(key)
            elif key and event == 'd':
                self.remove_id = key
                self.open('remove')

    def can_record_connection(self):
        return (self.record['kind'] == 'scientific-edge' and personal(self.app)
                and self.app.paper.history.schema_version in (4, 5, 14, 18)
                and self.app.view['episode']['status'] == 'active'
                and not self.native_edit and not self.work.origins.get(self.record['id']))

    def graph_key(self, event):
        from .tui_graph import move_graph
        graph = self.graph
        self.work.require_current()
        key = graph.selected_id
        edit = event == 'enter' and graph.focus == 'outline' and personal(self.app)
        if (edit or event in ('c', 'e', 'd')) and key in self.work.records:
            record = self.work.records[key]
            if event == 'd':
                self.remove_id = key
                self.open('remove')
                return
            self.record = deepcopy(self.items()[key])
            self.fields = FORM_FIELDS[record['kind']]
            self.open('form')
            if event == 'c':
                relation = {'claim': 'parent_ids', 'experiment-plan': 'claim_id',
                            'interpretation': 'observation_ids'}[record['kind']]
                self.index = self.fields.index(relation)
                self.edit_field()
            else:
                self.document('candidate-graph')
            return
        if event == 'enter':
            if graph.focus == 'links' and graph.links():
                graph.select(graph.links()[graph.link_index].target_id)
            graph.open_view(mode='detail')
        elif event == 'tab' and graph.focus == 'links':
            graph.reading_relation = True
            graph.open_view(mode='detail')
        elif event == 'r':
            graph.focus, graph.link_index = 'links', 0
            graph.reading_relation = False
        elif event == 'f':
            graph.fit_graph()
        elif event in ('up', 'down', 'left', 'right', 'j', 'k'):
            if graph.focus == 'links':
                graph.link_index = max(0, min(len(graph.links()) - 1, graph.link_index + (-1 if event in ('up', 'k') else 1)))
            elif graph.focus == 'detail':
                graph.scroll = max(0, graph.scroll + (-1 if event in ('up', 'k') else 1))
            else:
                move_graph(graph, {'j': 'down', 'k': 'up'}.get(event, event))
        elif event in ('page-up', 'page-down'):
            graph.scroll = max(0, graph.scroll + (-8 if event == 'page-up' else 8))
        elif event in ('H', 'J', 'K', 'L'):
            dx, dy = {'H': (-8, 0), 'J': (0, 4), 'K': (0, -4), 'L': (8, 0)}[event]
            graph.graph_pan = graph.graph_pan[0] + dx, graph.graph_pan[1] + dy
            graph.graph_follow = False

    def plan_basis(self, key):
        from claimbranch.core.canonical import decode
        if (not key or key not in self.work.selected or key in self.inputs
                or key in self.app.nodes or not personal(self.app)):
            return None
        origin = self.work.origins.get(key)
        if not origin or not decode(origin.payload)['schema'].endswith('/v4'):
            return None
        return (key, origin.digest, self.owner_key, self.work.revision, self.app.paper.history)

    def plan_action(self, key, event):
        painted = self.plan_paint
        if not painted or not key:
            return
        basis, size, page, last = painted
        if (self.plan_basis(key) != basis or page != self.plan_page
                or size != self.terminal.screen.getmaxyx()
                or isinstance(event, tuple) and event[1] != painted):
            self.plan_paint = None
            raise ContractError('Draft or view changed. Check the highlighted plan again.')
        if isinstance(event, tuple):
            event = event[0]
        if event in ('left', 'right'):
            self.plan_page = max(0, min(last, page + (1 if event == 'right' else -1)))
            return
        if page != last:
            self.notice = 'Read the remaining plan details with → before adding.'
            return
        from .personal_research import PersonalResearch
        service = PersonalResearch(self.app)
        self.plan_paint = None
        preview = service.prepare('plan', item_id=key)
        try:
            service.commit(preview)
        except OSError as error:
            raise ContractError('Plan save failed. Check storage and return to Drafts.') from error
        if getattr(self.app, 'argument', None):
            self.app.argument.tree_focus = False
        self.terminal.modal = None
        self.app.message = 'Plan added to main · unrun · episode decision unchanged.'

    def draw_plan(self, frame, x, measure, selected):
        """Keep a single highlighted plan and its effect above the list footer."""
        from .tui import Buffer
        from .tui_model import clean
        from .personal_research import saved_native_plan
        basis = self.plan_basis(selected['id'])
        if not basis:
            self.plan_paint = None
            return 0
        key = selected['id']
        try:
            _, _, target = saved_native_plan(self.app, key)
            body = selected['body']
        except ContractError as error:
            self.plan_paint = None
            frame.put(frame.height - 7, x, str(error), 'top_warning', measure)
            return 1
        metric = body['metric']
        lines = []
        for label, text in (
                (f'{self.work.alias(key)} · Plan', body['objective']),
                ('Tests @' + body['claim_id'], target['fields']['statement']),
                ('Conditions', body['conditions']),
                ('Metric', f"{metric['name']} ({metric['unit']}) · {metric['definition']}"),
                ('Comparison', metric['comparison'])):
            lines.extend(line for line, _, _ in Buffer(clean(f'{label}  {text}')).segments(measure))
        size = frame.height, frame.width
        count = min(len(lines), frame.height - 16)
        last = (len(lines) - 1) // count
        if not self.plan_paint or self.plan_paint[:2] != (basis, size):
            self.plan_page = 0
        page = self.plan_page
        self.plan_paint = basis, size, page, last
        start = min(frame.height - 7 - count, 6 + len(self.items()) * 3)
        action_row = start + count
        for i, text in enumerate(lines[page * count:(page + 1) * count]):
            frame.put(start + i, x, text, 'body', measure)
        col = x
        for label, action in ([('[←]', 'left')] if page else []) + (
                [('[Add plan · +]', '+')] if page == last else [(f'[More → {page+1}/{last+1}]', 'right')]):
            frame.put(action_row, col, label, 'top_accent')
            frame.card_actions.append((action_row, col, col + len(label), (action, self.plan_paint)))
            col += len(label) + 1
        effect = '1 unrun plan · decision unchanged' if x + measure - col >= 33 else '1 unrun · no decision'
        frame.put(action_row, col, effect, 'heading', x + measure - col)
        return count + 1

    def draw(self, frame):
        from .tui import Frame, compose
        t, mode = self.terminal, self.terminal.modal.removeprefix('candidate-')
        w, h = frame.width, frame.height
        frame = Frame(w, h)
        if w < 48 or h < 18:
            self.plan_paint = None
            frame.put(1, 1, 'Authoring paused', 'top_warning', w - 2)
            frame.put(3, 1, 'Enlarge to 48 x 18. Esc retains text.', 'top_muted', w - 2)
            return frame
        if mode == 'graph':
            try:
                self.work.require_current()
            except ContractError as error:
                frame.put(2, 2, str(error), 'warning', w - 4)
                frame.put(h - 2, 2, 'Esc to work, then s refreshes source.', 'accent', w - 4)
                return frame
            frame = compose(self.graph, w, h)
            frame.fill(1, 0, w, 'canvas')
            frame.put(1, 2, (recovery_copy(self.app, 'DRAFT GRAPH / encrypted draft recovery') if encrypted_writing(self.app) else 'DRAFT GRAPH / all kept candidates · session only'), 'top_warning', w - 4)
            frame.fill(2, 0, w, 'canvas')
            episode, ref, node = self.work.owner
            waiting = f' · {self.waiting_links} connections awaiting endpoints' if self.waiting_links else ''
            frame.put(2, 2, 'Owner ' + self.graph.node_label(node) + ' / ' + episode + ' / ' + ref + waiting, 'top_muted', w - 4)
            if h >= 36:
                frame.fill(3, 0, w, 'canvas')
                frame.put(3, 2, 'Kept reasoning drafts · unkept forms excluded · plans are unrun', 'top_muted', w - 4)
            for y in range(h - 3, h):
                frame.fill(y, 0, w, 'canvas')
            commands = ('Arrows · Enter read · c Connect · e Edit · d Remove' if self.graph.selected_id in self.work.records
                        else 'Arrows · Enter read/follow · r links · Tab reason')
            if personal(self.app) and self.graph.selected_id in self.work.records and self.graph.focus == 'outline':
                commands = 'Arrows · Enter edit · c Connect · d Remove · r Links'
            frame.put(h - 3, 2, commands, 'top_accent', w - 4)
            frame.put(h - 2, 2, 'Esc ' + ('map' if self.graph.focus != 'outline' else 'owning work'), 'top_muted', w - 4)
            frame.put(h - 1, 2, 'Not accepted · f fit · HJKL pan' + (' · source AI influence retained' if self.source_ai else ''), 'top_warning', w - 4)
            return frame
        x, measure = (3, w - 6) if w < 100 else ((w - 96) // 2, 96)
        kind = getattr(self, 'record', {}).get('kind')
        titles = {'quick-card': 'ADD NODE', 'new-kind': 'ADD NODE / CHOOSE TYPE', 'owners': 'RETURN TO AUTHORED WORK', 'list': 'YOUR ARGUMENT DRAFTS',
                  'form': {'claim': 'WRITE A CLAIM', 'interpretation': 'WRITE AN INTERPRETATION', 'experiment-plan': 'PLAN A FOLLOW-UP / UNRUN'}.get(kind, 'WRITE A SCIENTIFIC CHANGE'),
                  'pick': self.field_label(getattr(self, 'editing', 'CHOOSE')).upper() if hasattr(self, 'record') else 'CHOOSE',
                  'text': self.field_label(getattr(self, 'editing', 'WRITE')).upper() if hasattr(self, 'record') else 'WRITE', 'remove': 'REMOVE CANDIDATE?',
                  'source': 'SOURCE CHANGED / COMPARE RETAINED DRAFTS',
                  'observation': 'READ OBSERVATION / READ ONLY',
                  'judgment': 'USE INTERPRETATION AS JUDGMENT?'}
        revision = self.native_edit and self.native_edit.amendment.get('action') in NATIVE_REVISION_ACTIONS
        title = 'EDIT EXISTING RECORD PROPOSAL' if revision and mode == 'form' else titles[mode]
        frame.put(0, x, title, 'brand', measure)
        frame.put(1, x, (getattr(self.app, 'recovery_error', None) or recovery_copy(self.app, 'DRAFT / encrypted recovery · NOT ACCEPTED')) if encrypted_writing(self.app) else 'DRAFT / SESSION ONLY · NOT ACCEPTED', 'top_warning', measure)
        origin = ((self.work.origins.get(self.record['id']) or self.app.paper.origin_for(self.record['id'])) if mode in ('form','text') and not self.native_edit else None)
        if origin and origin.ai_influenced:
            frame.put(1,x,'AI ITEM ORIGIN RETAINED / human edits do not erase its source','top_warning',measure)
        if mode == 'quick-card':
            buffer = t.buffers[0]
            frame.box(x, 3, measure, 5, 'Title', True)
            rows, row, column = buffer.position(measure - 6)
            frame.put(5, x + 2, rows[row][0], 'body', measure - 5)
            frame.cursor = 5, min(x + measure - 3, x + 2 + column)
            y, column = 9, x
            for label, command in (
                ('[Keep draft]', 'keep'),
                ('[Built-in types]', '\x14'),
                ('[Templates]', 'source'),
            ):
                right = column + len(label)
                if right < w:
                    frame.put(y, column, label, 'top_accent', len(label))
                    frame.card_actions.append((y, column, right, command))
                column = right + 2
            frame.put(h - 3, x, 'Enter Keep draft · Ctrl+T Built-in types · Ctrl+O Templates · Esc Back', 'top_accent', measure)
            frame.put(h - 2, x, self.notice or buffer.notice or 'Give it a type when you are ready.', 'top_muted', measure)
            return frame
        if mode not in ('owners', 'new-kind'):
            for row, text in enumerate(wrap('Owning work: ' + self.owner_text(), measure)[:2]):
                frame.put(2 + row, x, text, 'top_muted', measure)
        if kind == 'experiment-plan' and mode in ('form', 'text', 'pick'):
            frame.put(4, x, 'UNRUN PLAN · no measured result', 'top_warning', measure)
        if mode == 'text':
            buffer = t.buffers[0]
            frame.box(x, 5, measure, h - 9, self.field_label(self.editing), True)
            rows, row, column = buffer.position(measure - 6)
            offset = max(0, row - (h - 12))
            for number, (text, _, _) in enumerate(rows[offset:offset + h - 11]):
                frame.put(6 + number, x + 2, text, 'body', measure - 6)
            frame.cursor = 6 + row - offset, min(w - 4, x + 2 + column)
            formatting = '/ Format · ' if self.editing in PROSE_FIELDS else ''
            footer = formatting + 'Enter new line · Esc or Ctrl+S returns to form'
            detail = buffer.notice or f'{len(buffer.text)}/12000 chars · {len(buffer.text.encode("utf-8"))}/16384 UTF-8 bytes'
        elif mode == 'observation':
            wrapped = [line for text in self.observation_lines() for line in wrap(text, measure)]
            self.index = min(self.index, max(0, len(wrapped) - h + 12))
            for row, line in enumerate(wrapped[self.index:self.index + h - 12]):
                frame.put(5 + row, x, line, 'body', measure)
            footer, detail = '↑↓ / PgUp/PgDn read · Esc observations', 'Reading changes no choices or evidence.'
        elif mode == 'judgment':
            lines = ['Kept interpretation: ' + self.reuse_record['body']['statement'],
                     'Current judgment: ' + (self.reuse_draft['text'] or 'Not written yet'),
                     'Reason retained: ' + (self.reuse_draft['rationale'] or 'Not written yet'),
                     'Your earlier AI contributions remain. This edit invalidates review and any pending AI reply.',
                     'No accepted science changes. Other judgments and unfinished writing remain separate.']
            wrapped = [line for text in lines for line in wrap(text, measure)]
            self.index = min(self.index, max(0, len(wrapped) - h + 12))
            for row, line in enumerate(wrapped[self.index:self.index + h - 12]):
                frame.put(5 + row, x, line, 'body', measure)
            footer, detail = '↑↓ / PgUp/PgDn read · Enter reuse · Esc cancel', 'Replace only this work\'s judgment text. Keep its reason.'
        elif mode == 'source':
            lines = ['The source changed after this writing began. Retaining these draft values can propose reversing newer source values.',
                     'Enter keeps your draft values against this source. Esc leaves the old binding and text intact.']
            for change in self.refresh_changes:
                lines.append(self.app.review.label(change['id']) + ' / ' + change['layer'])
                current = change['current'] or {}
                for field in sorted(set(change['previous']) | set(current)):
                    if change['previous'].get(field) != current.get(field):
                        lines += [LABELS.get(field, field), 'Previous source: ' + str(change['previous'].get(field)),
                                  'Current source: ' + str(current.get(field)), 'Your draft: ' + str(change['candidate'].get(field))]
            wrapped = [line for text in lines for line in wrap(text, measure)]
            self.index = min(self.index, max(0, len(wrapped) - h + 12))
            for row, line in enumerate(wrapped[self.index:self.index + h - 12]):
                frame.put(5 + row, x, line, 'body', measure)
            footer, detail = '↑↓ / PgUp/PgDn read · Enter retain drafts · Esc cancel', 'Refresh grants no acceptance. Review must be prepared again.'
        elif mode == 'remove':
            deps = self.dependencies(self.remove_id)
            lines = ['Remove: ' + self.record_text(self.items()[self.remove_id]),
                     'This removes draft text, not an accepted record.',
                     '1 Remove only this draft; keep dependents for repair.',
                     '2 Remove this draft and the listed dependent drafts.']
            lines += ['Dependent: ' + self.record_text(self.items()[key]) for key in deps]
            # Full dependent inventory is scrollable before an explicit choice.
            wrapped = [line for text in lines for line in wrap(text, measure)]
            self.index = min(self.index, max(0, len(wrapped) - h + 12))
            for row, line in enumerate(wrapped[self.index:self.index + h - 12]):
                frame.put(5 + row, x, line, 'body', measure)
            footer, detail = '1 remove only · 2 remove listed · Esc cancel', f'{len(deps)} dependent drafts · ↑↓ read'
        else:
            if mode == 'new-kind':
                items = [(title, idea) for _, title, idea in NEW_NODES]
                footer, detail = '↑↓ choose · Enter draft · Esc graph', 'Choose a kind, then start with your own words.'
            elif mode == 'owners':
                items = [('Work / ' + str(i + 1), self.owner_text(key)) for i, key in enumerate(self.owners)]
                footer, detail = '↑↓ choose · Enter return to work · Esc map', 'Candidate fields stay with their original work.'
            elif mode == 'form':
                items = [(self.field_label(field), self.field_text(field)) for field in self.fields]
                footer, detail = f'{self.index + 1}/{len(self.fields)} · ↑↓ field · Enter edit · Ctrl+S keep · Esc retain', 'Incomplete writing is allowed; graph/review require valid fields.'
                if self.can_record_connection():
                    detail = 'r Review link between recorded cards · Ctrl+S Keep draft'
                if self.native_edit:
                    footer = '↑↓ field · Enter edit · Ctrl+S or Esc compare'
                    detail = 'Edits stay in this session until you review the proposal.'
            elif mode == 'pick':
                multiple = self.picking_multiple()
                picked_mark = lambda key: '[x] ' if key in self.picked else '[ ] '
                if self.editing == 'observation_ids':
                    nodes = self.nodes()
                    items = [((picked_mark(key) + (self.app.node_label(key) if key in self.app.nodes else '@' + key)
                               + ' / ' + nodes[key]['content']['status']), nodes[key]['content']['statement'])
                             for key, _ in self.choices]
                    detail = f'{len(self.picked)} observations linked · A reading may be unlinked.'
                else:
                    items = [((picked_mark(key) if multiple else '') + text, '') for key, text in self.choices]
                    detail = f'{len(self.picked)} parent claims selected.' if multiple else 'Choose explicitly. No scientific connection is inferred.'
                footer = '↑↓ choose · Enter use · Esc form'
                if multiple:
                    footer = '↑↓ choose · Space toggle · Enter use · Esc cancel'
                    if self.editing == 'observation_ids':
                        footer += ' · r read'
            else:
                items = []
                from .private_adoption import private_origins
                private=private_origins(self.app)
                for key, record in self.items().items():
                    status = ('SELECTED' if key in self.work.selected else 'OMITTED') if key in self.work.records else 'UNKEPT FORM'
                    if key in self.work.origins and self.work.origins[key].ai_influenced:
                        status += ' · AI draft'
                    if key in self.inputs and key in self.work.records:
                        status += ' · UNKEPT EDITS'
                    kind_label = 'UNRUN PLAN' if record['kind'] == 'experiment-plan' else record['kind'].upper()
                    if key in private:
                        status+=' · Private source · Author unknown'
                    items.append((status + ' / ' + kind_label, self.record_text(record)))
                footer = 'Enter edit · n claim · i interpretation · l link · p plan · g graph · Esc map'
                selected = list(self.items().values())[min(self.index, len(items) - 1)] if items else None
                if selected and selected['kind'] == 'interpretation':
                    footer = 'Enter edit · J reuse as judgment · g graph · Esc map'
                if selected and selected['id'] in self.work.origins:
                    footer = 'Enter edit · h source · g graph · Esc map'
                detail = 'Space select · d remove · u unkeep\nb judgment · R reviews kept · s refresh'
                if personal(self.app) and selected:
                    chosen = self.work.selected
                    included = selected['id'] in chosen
                    button = '[Omit · Space]' if included else '[Select · Space]'
                    actions = [(button, ' ')] if selected['id'] in self.work.record_ids else [('[Edit · Enter]', 'enter')]
                    if chosen:
                        actions.insert(0, (f'[Review & add {len(chosen)} · A]', 'a'))
                    actions.append(('[Preview graph · g]', 'g'))
                    col = x
                    for label, command in actions:
                        if col + len(label) <= x + measure:
                            frame.put(4, col, label, 'top_accent')
                            frame.card_actions.append((4, col, col + len(label), command))
                            col += len(label) + 1
                    detail = ('Only selected drafts and required changes enter review.' if chosen else
                              'Select a kept draft first. No changes recorded.') + '\nd remove · u unkeep · b judgment · s refresh'
            reserved = self.draw_plan(frame, x, measure, selected) if mode == 'list' and selected else 0
            if reserved and self.plan_paint:
                detail = '+ adds this plan only · A reviews the selection for an episode decision.\nd remove · u unkeep · b judgment · s refresh'
            visible = max(1, (h - 11 - reserved) // 3) if reserved else max(1, (h - 12) // 3)
            offset = max(0, self.index - visible + 1)
            for row, (label, text) in enumerate(items[offset:offset + visible]):
                active, y = row + offset == self.index, 5 + row * 3
                frame.fill(y, x, measure, 'selected' if active else 'body')
                frame.put(y, x, ('› ' if active else '  ') + label, 'selected_meta' if active else 'heading', measure)
                if mode in ('owners', 'list') and personal(self.app):
                    for line in range(y, min(y + 3, h - 6)):
                        frame.card_actions.append((line, x, x + measure, ('draft-row', row + offset)))
                preview = wrap(text, measure - 3)
                for line, value in enumerate(preview[:2]):
                    frame.put(y + 1 + line, x + 3, value, 'body', measure - 3)
            if not items:
                frame.put(5, x, 'No drafts yet. n claim; i interpretation; l link; p plan.' if mode == 'list' else 'No available choices.', 'body', measure)
        if self.notice:
            # Errors remain readable on narrow terminals, with field text intact.
            for row, line in enumerate(wrap(self.notice, measure)[:2]):
                frame.fill(h - 6 + row, x, measure, 'canvas')
                frame.put(h - 6 + row, x, line, 'top_warning', measure)
        for row, line in enumerate(wrap(footer, measure)[:2]):
            frame.put(h - 4 + row, x, line, 'top_accent', measure)
        for row, line in enumerate(wrap(detail, measure)[:2]):
            frame.put(h - 2 + row, x, line, 'top_muted', measure)
        if mode == 'text' and self.markdown:
            self.markdown.draw(frame)
        return frame


def candidates_ui(terminal):
    if not hasattr(terminal, '_candidates_ui'):
        terminal._candidates_ui = CandidatesUI(terminal)
    return terminal._candidates_ui
