"""Unaccepted graph proposals owned by the graph process, independent of a CLI child."""

from dataclasses import dataclass
import json

from claimbranch.core.canonical import ContractError, canonical_bytes, decode, digest
from claimbranch.core.context import SENSITIVE
from claimbranch.core.graph_edits import NATIVE_CHANGE_TRAILS, NATIVE_REVISION_ACTIONS, native_revision
from claimbranch.core.paper_changes import AmendmentLineage, NATIVE_CITATION_FIELDS, native_node_schema
from claimbranch.core.paper_proposals import _controls
from claimbranch.core.research_schema import METRIC, TEXT, normalize, obj
from .tui_presenters import source_signals


PLAN = obj(objective=TEXT, conditions=TEXT, metric=METRIC)


def citation_record(view, target):
    node = next((node for node in view['nodes'] if node['id'] == target), None)
    if not node:
        return None
    # The external CLI gets one card excerpt. Never serialize a whole content dictionary.
    keys = NATIVE_CITATION_FIELDS.get(node['kind'])
    if keys is None and node['kind'] not in ('manuscript-anchor', 'critique-question'):
        return None
    content = node['content']
    fields = {key: content[key] for key in keys or () if isinstance(content.get(key), str)}
    result = {key: view[key] for key in ('project_id', 'episode_id', 'ref')}
    result.update(revision=view['digest'], id=node['id'], kind=node['kind'], fields=fields,
                  provenance=([text for text, _ in source_signals(content)] if keys
                              else ['Identity only; manuscript and private critique text withheld.']),
                  authority='Selected card excerpt; evidence validity and wording limits require review in the graph.')
    raw = json.dumps(result, ensure_ascii=False)
    if SENSITIVE.search(raw) or len(json.dumps(result)) > 7_500:
        raise ContractError('This card excerpt contains a sensitive reference or exceeds the citation size limit.')
    return result


@dataclass(frozen=True)
class NativeProposal:
    id: str
    client: str
    citation: bytes
    payload: bytes
    source_commands: int

    @property
    def target(self):
        return decode(self.citation)

    @property
    def owner(self):
        target = self.target
        return target['episode_id'], target['ref'], target['id']

    def current_target(self, app):
        episode, ref, key = self.owner
        target = self.target
        view = app.paper.service.query(ref, episode_id=episode)
        node = next((node for node in view['nodes'] if node['id'] == key and node['kind'] == target['kind']), None)
        if node is None or view['project_id'] != target['project_id']:
            raise ContractError('The original card is unavailable. Dismiss the proposal or keep it for comparison.')
        return view['digest'], node['content']

    def draft_origin(self, *, version):
        target, amendment = self.target, self.amendment
        return AmendmentLineage.start(target['project_id'], target['episode_id'], amendment,
            native_origin={'client': self.client, 'citation': target, 'citation_digest': digest(target),
                           'proposal_id': self.id, 'initial_amendment_digest': digest(amendment),
                           'source_commands': self.source_commands}, version=version)


class NativePlan(NativeProposal):
    @classmethod
    def from_request(cls, turn, client, body):
        if _controls(body):
            raise ContractError('Plan text contains unsupported control characters.')
        plan = normalize(body, PLAN)
        payload = canonical_bytes(plan)
        if len(payload) > 12_000:
            raise ContractError('Plan exceeds the 12,000-byte review limit.')
        return cls('draft-' + digest(turn.identity)[:32], client, turn.excerpt, payload,
                   turn.source_commands)

    @property
    def amendment(self):
        return {'id': self.id, 'kind': 'experiment-plan',
                'body': {**decode(self.payload), 'claim_id': self.target['id'], 'status': 'planned'}}

    def receipt(self, pending):
        return {'status': 'queued' if pending else 'previously-delivered',
                'proposal_id': self.id, 'claim_id': self.target['id']}

    def lineage(self):
        return self.draft_origin(version=4)

    def check_review(self, view, record):
        if record['body']['claim_id'] != self.owner[2]:
            raise ContractError('Keep the original claim as the plan target.')

    def details(self, record=None):
        target = self.target
        plan = record['body'] if record else decode(self.payload)
        label = target['fields'].get('title') or target['fields'].get('statement') or target['id']
        original = [(f'Original claim {field}', target['fields'][field])
                    for field in ('statement', 'scope') if target['fields'].get(field) not in ('', None, label)]
        return [
            ('Proposed unrun experiment', plan['objective']),
            ('Proposed link · tests', f"@{target['id']} · {label}"),
            ('Original citation', f"{target['episode_id']} / {target['ref']} · {target['revision']}"),
            *original,
            ('Conditions', plan['conditions']),
            *((f'Metric {name}', plan['metric'][name]) for name in ('name', 'definition', 'unit', 'comparison')),
            ('Source', f'{self.client} · {self.id}'),
        ]


class NativeNodeDraft(NativeProposal):
    @classmethod
    def from_request(cls, turn, client, body, history):
        if _controls(body):
            raise ContractError('Draft text contains unsupported control characters.')
        payload = canonical_bytes(normalize(body, native_node_schema()))
        if len(payload) > 12_000:
            raise ContractError('Draft exceeds the 12,000-byte review limit.')
        proposal = cls('draft-' + digest(turn.identity)[:32], client, turn.excerpt, payload, turn.source_commands)
        proposal.check_review(quoted_view(history, proposal.target, turn.source_commands), proposal.amendment)
        proposal.lineage()
        return proposal

    @property
    def amendment(self):
        return {'id': self.id, **decode(self.payload)}

    def receipt(self, pending):
        return {'status': 'queued' if pending else 'previously-delivered',
                'proposal_id': self.id, 'node_id': self.id, 'cited_id': self.target['id']}

    def lineage(self):
        return self.draft_origin(version=5)

    @staticmethod
    def check_review(view, record):
        check_node_links(view, normalize(record, native_node_schema(with_id=True)))

    def details(self, record=None, *, view=None):
        target = self.target
        record = record or self.amendment
        kind, body = record['kind'], record['body']
        details = [(f'Proposed {kind} draft', body['statement'])]
        if kind == 'claim':
            links = body['parent_ids']
            if body['scope']:
                details.append(('Scope', body['scope']))
            if body['role']:
                details.append(('Claim level', 'Main claim' if body['role'] == 'main' else 'Subclaim'))
            relation = 'part-of'
        else:
            links, relation = body['observation_ids'], 'interprets'
        label = target['fields'].get('title') or target['fields'].get('statement') or target['id']
        if links:
            nodes = {node['id']: node['content'] for node in view['nodes']} if view else {}
            for key in links:
                content = nodes.get(key, {})
                text = content.get('title') or content.get('statement')
                details.append((f'Proposed link · {relation}', f'{text} (@{key})' if text else '@' + key))
        else:
            details.append(('Connections', 'Unlinked draft. Choose connections now or after keeping it.'))
        return [*details, ('Cited card', f"@{target['id']} · {label}"),
                ('Original revision', f"{target['episode_id']} / {target['ref']} · {target['revision']}"),
                ('AI source', f'{self.client} · {self.id}')]


def check_node_links(view, record):
    body = record['body']
    if not body['statement'].strip():
        raise ContractError('Write a statement for the draft.')
    if record['kind'] == 'interpretation':
        ids, kind = body['observation_ids'], 'observation'
    else:
        ids, kind = body['parent_ids'], 'claim'
        if ids and (not body['role'] or not body['scope'].strip()):
            raise ContractError('Choose a claim level and write its scope before attaching this branch.')
        if ids and (body['role'] == 'main') != (ids == [view['thesis_id']]):
            raise ContractError('Use the thesis as the sole parent of a main claim. Subclaims use other claims.')
        if len(ids) > 1 and view['thesis_id'] in ids:
            raise ContractError('Choose other claims as the parents of a subclaim.')
    if not set(ids) <= {node['id'] for node in view['nodes'] if node['kind'] == kind}:
        raise ContractError(f'Choose recorded {kind} cards in the cited branch.')


class NativeTopology(NativeProposal):
    @classmethod
    def from_request(cls, turn, client, request, history):
        from claimbranch.core.graph_edits import native_topology_schema, native_topology_command_schema
        if _controls(request):
            raise ContractError('Proposal text contains unsupported control characters.')
        request = normalize(request, native_topology_schema())
        payload = canonical_bytes(request)
        if len(payload) > 12_000:
            raise ContractError('Proposal exceeds the 12,000-byte review limit.')
        result = cls('draft-' + digest(turn.identity)[:32], client, turn.excerpt, payload, turn.source_commands)
        normalized = normalize(result.source(), native_topology_command_schema()['properties']['source'])
        check_topology_source(history, normalized)
        return result

    @property
    def amendment(self):
        return decode(self.payload)

    def source(self):
        request = self.amendment
        target = self.target
        return {'proposal_id': self.id, 'client': self.client, 'citation': target, 'citation_digest': digest(target),
                'source_commands': self.source_commands, 'request': request, 'request_digest': digest(request)}

    def receipt(self, pending):
        return {'status': 'queued' if pending else 'previously-delivered',
                'proposal_id': self.id, 'node_id': self.target['id']}

    def details(self, record=None):
        target = self.target
        request = record or self.amendment
        action = request['action']
        if action == 'create_edge':
            body = request['body']
            effect = ('Proposed connection', f"@{body['source_id']} → {body['edge_type']} → @{body['target_id']}")
            changes = [('Proposed reason', body['rationale'])]
        elif action in NATIVE_REVISION_ACTIONS:
            from .tui_graph_edit import flatten
            from .tui_sections import field_label
            node = action == 'edit_node'
            key = request['node_id' if node else 'edge_id']
            kind = target['kind'] if node else 'scientific-edge'
            effect = ('Proposed node edit' if node else 'Proposed connection edit', '@' + key)
            changes = [(field_label(kind, name), value) for name, value in flatten(request['patch'])]
        else:
            effect = ('Proposed removal', '@' + request['edge_id' if action == 'delete_edge' else 'node_id'])
            changes = [('Proposed reason', request['rationale'])]
        title = target['fields'].get('title') or target['fields'].get('statement') or target['id']
        return [effect, *changes, ('Cited card', f"@{target['id']} · {title}"),
                ('Original revision', f"{target['episode_id']} / {target['ref']} · {target['revision']}"),
                ('AI source', f'{self.client} · {self.id}')]


def quoted_context(history, citation, source_commands):
    from .paper_proposal_work import _prefix, _imported_source_service
    ref, episode, anchor = citation['ref'], citation['episode_id'], citation['id']
    original = _prefix(history, {'commands': source_commands, 'digest': citation['revision']},
                       (episode, ref, anchor))
    view = _imported_source_service(original).query(ref, episode_id=episode)
    if citation_record(view, anchor) != citation:
        raise ContractError('The quoted card differs from its original graph revision.')
    return original, view


def quoted_view(history, citation, source_commands):
    return quoted_context(history, citation, source_commands)[1]


def check_topology_source(history, source):
    citation = source['citation']
    original, view = quoted_context(history, citation, source['source_commands'])
    anchor = citation['id']
    request = source['request']
    action = request['action']
    if action in NATIVE_REVISION_ACTIONS:
        raw = original.view(citation['ref'], episode_id=citation['episode_id'])
        native_revision(raw, anchor, request)
    elif action == 'create_edge':
        body = request['body']
        endpoints = {body['source_id'], body['target_id']}
        if anchor not in endpoints or len(endpoints) != 2 or not endpoints <= {node['id'] for node in view['nodes']}:
            raise ContractError('Choose two distinct recorded endpoints including the cited card.')
    elif action == 'delete_edge':
        if not any(edge['record_id'] == request['edge_id'] and edge['scientific']
                   and anchor in (edge['source_id'], edge['target_id']) for edge in view['relations']):
            raise ContractError('Choose an independently recorded connection to the cited card.')
    elif (request['node_id'] != anchor or citation['kind'] not in ('claim', 'interpretation', 'experiment-plan')
          or anchor == view['thesis_id']):
        raise ContractError('Choose the cited claim, interpretation or plan. Shared evidence stays available.')


def topology_history(view):
    entries = [row for name in NATIVE_CHANGE_TRAILS for row in view.get(name, ()) if row.get('native_source')]
    entries.sort(key=lambda row: row['recorded_at'])
    sections = []
    for row in entries:
        entry = row['native_source']
        source = entry['source']
        request = source['request']
        proposal = NativeTopology(source['proposal_id'], source['client'], canonical_bytes(source['citation']),
                                  canonical_bytes(request), source['source_commands'])
        sections += proposal.details()
        if entry['reviewed'] != request:
            sections += [('Reviewed change', 'The researcher edited the proposal before recording it.')]
            sections += proposal.details(entry['reviewed'])[:-3]
        sections.append(('Researcher’s review reason', entry['review_reason']))
    return sections


def saved_native_details(origin, history):
    revisions = decode(origin.payload)['revisions']
    first = revisions[0]['native_origin']
    before, after = revisions[0]['amendment'], revisions[-1]['amendment']
    if before['kind'] != 'experiment-plan':
        proposal = NativeNodeDraft(first['proposal_id'], first['client'], canonical_bytes(first['citation']),
            canonical_bytes({key: before[key] for key in ('kind', 'body')}), first['source_commands'])
        citation = first['citation']
        original = quoted_view(history, citation, first['source_commands'])
        details = proposal.details(view=original)
        if before != after:
            from .paper_service import PaperService
            current = PaperService(history).query(citation['ref'], episode_id=citation['episode_id'])
            details.append(('Researcher edits', 'The saved draft includes your changes.'))
            details.extend(proposal.details(after, view=current)[:-3])
        return details
    proposal = NativePlan(first['proposal_id'], first['client'], canonical_bytes(first['citation']),
        canonical_bytes({key: before['body'][key] for key in ('objective', 'conditions', 'metric')}),
        first['source_commands'])
    details = proposal.details()
    if before != after:
        labels = {'objective': 'Objective', 'conditions': 'Conditions', 'claim_id': 'Target claim'}
        details.append(('Researcher edits', 'The saved draft retains the original proposal and subsequent edits.'))
        for key, label in labels.items():
            if before['body'][key] != after['body'][key]:
                details.append((label, after['body'][key]))
        for key, value in after['body']['metric'].items():
            if before['body']['metric'][key] != value:
                details.append((f'Metric {key}', value))
    return details


def pending_plans(terminal):
    """Filter by project so an open terminal can never retarget its inbox."""
    project = terminal.app.view['project_id']
    return [proposal for proposal in getattr(terminal, 'native_plans', {}).values()
            if proposal.target['project_id'] == project]


def open_proposal_review(terminal, proposal_id=None):
    """The menu and a clicked proposal share one session and a fresh comparison."""
    plans = pending_plans(terminal)
    if proposal_id is not None and not any(plan.id == proposal_id for plan in plans):
        return False  # stale click must not fall through to a different proposal
    if not hasattr(terminal, 'native_plan_edits'):
        terminal.native_plan_edits = {}
    terminal.native_plan_id = proposal_id if proposal_id is not None else (plans[0].id if plans else None)
    terminal.native_plan_basis = None
    terminal.native_plan_notice = ''
    terminal.save_scroll = 0
    terminal.modal = 'llm-review'
    from .tui_candidates_ui import candidates_ui
    from .tui_retention import personal
    current = next((item for item in plans if item.id == terminal.native_plan_id), None)
    if isinstance(current, (NativePlan, NativeNodeDraft)) and personal(terminal.app):
        candidates_ui(terminal).edit_native(current, plan_record(terminal, current), direct=True)
    return True


@dataclass(frozen=True)
class ProposalCard:
    id: str
    anchor: str
    heading: str
    title: str
    relation: str
    from_anchor: bool = False
    plan: bool = False


def proposal_cards(terminal, proposals):
    app = terminal.app
    result = []
    for proposal in proposals:
        episode, ref, anchor = proposal.owner
        if (episode, ref) != (app.episode_id, app.ref) or anchor not in app.nodes:
            continue
        item = plan_record(terminal, proposal)
        document = getattr(terminal, 'document', None)
        if isinstance(proposal, NativePlan) and getattr(getattr(document, 'owner', None), 'native_edit', None) == proposal:
            item = document.record
        body = item.get('body', {})
        from_anchor = False
        if isinstance(proposal, NativePlan):
            heading, title, relation = 'Proposed unrun plan', body['objective'], 'tests'
        elif isinstance(proposal, NativeNodeDraft):
            heading = 'Proposed ' + item['kind'].replace('-', ' ')
            title = body.get('statement') or body.get('objective') or body.get('question') or 'Draft'
            if anchor in body.get('parent_ids', ()):
                relation = 'part-of'
            elif anchor in body.get('observation_ids', ()):
                relation = 'interprets'
            else:
                relation = ''
        else:
            action = item['action']
            heading = {'create_edge': 'Proposed connection', 'edit_edge': 'Proposed link edit',
                       'delete_edge': 'Proposed link removal', 'edit_node': 'Proposed edit',
                       'delete_node': 'Proposed removal'}[action]
            title = (item.get('patch') or {}).get('title') or app.title(anchor)
            relation = body.get('edge_type', '')
            from_anchor = body.get('source_id') == anchor
        result.append(ProposalCard(proposal.id, anchor, heading, title, relation, from_anchor, isinstance(proposal, NativePlan)))
    return tuple(result)


def plan_record(terminal, proposal):
    return getattr(terminal, 'native_plan_edits', {}).get(proposal.id, proposal.amendment)


def review_plan(terminal):
    plans = pending_plans(terminal)
    terminal.native_plan_basis = None
    active = next((plan for plan in plans if plan.id == terminal.native_plan_id), None)
    if active is None and plans:
        active = plans[0]
        terminal.native_plan_id, terminal.save_scroll = active.id, 0
    if active is None:
        return 'LLM PROPOSALS', [('Incoming proposals', 'Ask a linked CLI for a draft or a graph change from a cited card.')]
    record = plan_record(terminal, active)
    details = active.details(record)
    try:
        revision, current = active.current_target(terminal.app)
        if isinstance(active, NativeNodeDraft):
            episode, ref, _ = active.owner
            view = terminal.app.paper.service.query(ref, episode_id=episode)
            details = active.details(record, view=view)
        if revision != active.target['revision']:
            details.insert(2, ('Graph updated since submission · current citation',
                               current.get('statement') or current.get('title') or active.target['id']))
        if isinstance(active, NativeTopology) and record['action'] in NATIVE_REVISION_ACTIONS:
            episode, ref, anchor = active.owner
            raw = terminal.app.paper.history.view(ref, episode_id=episode)
            before, after = native_revision(raw, anchor, record)
            from .tui_graph_edit import flatten
            from .tui_sections import field_label
            old_values = dict(flatten({'title': before['title'], **before['body']}))
            new_values = dict(flatten({'title': after['title'], **after['body']}))
            for field in dict.fromkeys((*old_values, *new_values)):
                prior, value = old_values.get(field, ''), new_values.get(field, '')
                if prior != value:
                    label = field_label(after['kind'], field)
                    details.insert(-3, (f'{label} · before → after', f'{prior or "(empty)"} → {value or "(empty)"}'))
        terminal.native_plan_basis = (active.id, revision, digest(record))
    except ContractError as error:
        details.insert(0, ('Target unavailable', str(error)))
    if isinstance(active, (NativePlan, NativeNodeDraft)) and record != active.amendment:
        from .tui_graph_edit import flatten
        from .tui_sections import field_label
        current_values = dict(flatten(record['body']))
        changes = []
        for field, before in flatten(active.amendment['body']):
            after = current_values[field]
            if before != after:
                label = field_label(record['kind'], field)
                changes.extend(((f'AI original · {label}', before or '(empty)'),
                                (f'Your edit · {label}', after or '(empty)')))
        details[1:1] = changes
    if getattr(terminal, 'native_plan_notice', ''):
        details.insert(0, ('Review status', terminal.native_plan_notice))
    return f'LLM PROPOSALS · {len(plans)} pending', details


def checkpoint_native_draft(terminal, proposal, record, basis):
    """Keep exactly the reviewed values. Navigation belongs to the caller."""
    from .tui_retention import personal
    app = terminal.app
    if not personal(app):
        raise ContractError('Open a personal project to save a draft.')
    with app.paper._lock:
        current, _ = proposal.current_target(app)
        if (terminal.native_plans.get(proposal.id) != proposal
                or basis != (proposal.id, current, digest(record))):
            raise ContractError('The target or draft changed. Compare the current preview and try again.')
        if _controls(record['body']):
            raise ContractError('Remove unsupported control characters before saving the draft.')
        proposal.check_review(app.paper.service.query(proposal.owner[1], episode_id=proposal.owner[0]), record)
        origin = proposal.lineage().revise(record)
        work = app.paper.candidates(*proposal.owner)
        key = proposal.owner if app.series else proposal.owner[1:]
        unfinished = app.review.candidate_inputs.get(key, {})
        if proposal.id not in work.records and len(work.records.keys() | unfinished.keys()) >= 64:
            raise ContractError('This work has 64 kept or unfinished drafts. Keep or remove an existing draft first.')
        work.save_new_native_draft(origin, lambda: app.recovery.save(app))
        app.review.candidate_works[key] = work
    terminal.native_plans.pop(proposal.id, None)
    terminal.native_plan_edits.pop(proposal.id, None)
    terminal.native_plan_notice = ''
    return key


def save_native_draft(terminal, proposal):
    from .tui_candidates_ui import candidates_ui
    app = terminal.app
    key = checkpoint_native_draft(terminal, proposal, plan_record(terminal, proposal), terminal.native_plan_basis)
    ui = candidates_ui(terminal)
    ui.owner_key = key
    ui.open('list')
    ui.index = next((i for i, key in enumerate(ui.items()) if key == proposal.id), 0)
    ui.notice = ('Draft saved privately · Review & add to record on main · h original'
                 if proposal.id in ui.work.selected else 'Draft saved privately · Space selects it for review · h original')
    if isinstance(proposal, NativePlan) and proposal.id in ui.work.selected:
        ui.notice = 'Saved privately · Add plan records this plan only · h original'
    app.message = ('Experiment draft saved.' if isinstance(proposal, NativePlan) else 'Argument draft saved.') + ' Open Drafts to review & add.'
