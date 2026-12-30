"""Detached exact graph comparison; personal confirmation is owned by the TUI."""
from datetime import datetime,timezone
import hashlib
import secrets
from copy import deepcopy
from functools import lru_cache
from claimbranch.core.canonical import ContractError
from claimbranch.core.paper_capacity import decode
from .paper_service import PaperService
from .paper_work_store import PaperWork
from .manuscript_anchors import source_statuses


def editable_record(project,key):
    return editable_history_record(project.work.history, key)


def editable_history_record(history, key, *, episode_id=None):
    view=history.view('main',episode_id=episode_id);root=decode(history.seed,purpose='history')['claim_id']
    title=view.get('titles',{}).get(key)
    if key==root:kind,body='thesis',{'statement':view['claim']['statement']}
    else:
        change=next((r for r in view['changes'] if r['id']==key),None)
        run=next((r for r in view['experiments'] if r['id']==key),None)
        obs=next((r for r in view['evidence'] if r['id']==key),None)
        anchor=view.get('manuscript_anchors',{}).get(key)
        critique=view.get('critiques',{}).get(key)
        if change:kind,body=change['kind'],deepcopy(change['body'])
        elif run:kind,body='experiment-record',{k:v for k,v in run.items() if k not in ('id','imported_source')}
        elif obs:kind,body='observation',dict(statement=obs['statement'],value=obs.get('value'))
        elif anchor:kind,body='manuscript-anchor',{k:deepcopy(anchor[k]) for k in ('kind','expresses','plots','parents','rationale')}
        elif critique:kind,body='critique-question',dict(question=critique['question'])
        else:raise ContractError('Choose a recorded node or scientific connection; register manuscript blocks before editing')
    from claimbranch.core.graph_vocabulary import relation_label
    fallback=('Registered '+body['kind']+' block') if kind=='manuscript-anchor' else (relation_label(body['edge_type'])+' connection') if kind=='scientific-edge' else kind
    title=title or body.get('statement') or body.get('objective') or body.get('question') or fallback
    return dict(id=key,kind=kind,body=body,title=title.replace('\n',' ').replace('\r',' ')[:240],replaces=None)


def card_draft_record(history, row):
    from claimbranch.core.research_history import ResearchHistory
    commands = row['source_commands']
    if commands > len(history.commands):
        raise ContractError('Saved card writing is outside the retained history.')
    source = ResearchHistory.replay(history.seed, history.commands[:commands])
    if hashlib.sha256(source.manifest()).hexdigest() != row['history_digest']:
        raise ContractError('Saved card writing differs from its original history.')
    return editable_history_record(source, row['id'], episode_id=row['episode_id'])


def prepare_edits(project,edits,rationale,origin='human',proposal_source=None,*,clear_card_draft=None):
    history=project.work.history
    if history.schema_version not in (4, 5, 14, 18):raise ContractError('Use a saved personal paper profile for direct editing')
    command=dict(schema_version=13,id='graph-'+secrets.token_hex(12),project_id=project.project_id,
        episode_id=history.view('main')['episode_id'],created_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        operation_type='revise-graph',expected_heads=dict(history.heads),evidence_watermark=history.watermark,
        payload=dict(edits=deepcopy(edits),rationale=rationale,origin=origin,proposal_source=deepcopy(proposal_source)))
    candidate=history.append(command)
    workspace=decode(project.work.payload,purpose='project').get('workspace')
    if workspace is not None:
        from .tui_project import project_workspace
        from .personal_research import _install
        from .tui_work_recovery import snapshot_value
        app=project_workspace(project)
        if clear_card_draft:
            app.card_edits.pop(clear_card_draft, None)
        _install(app,candidate,app.episode_id,app.ref,app.selected_id);workspace=snapshot_value(app)
    result=project.with_work(PaperWork.create(candidate,workspace=workspace))
    roots={e['id'] for e in edits}|{e['replaces'] for e in edits if e['replaces']}
    service=PaperService(candidate)
    return result,dict(project_digest=hashlib.sha256(project.payload).hexdigest(),operation=command,
        before=PaperService(history).query('main'),after=service.query('main'),impact=service.anchor_impact(sorted(roots),at_operation=decode(history.commands[-1],purpose='history')['id']) if history.commands else service.anchor_impact(sorted(roots)),
        freshness=source_statuses(history),authority='Explicit personal revision. Prior records/origins retained; manuscript read-only.',
        review_required=True,writes=False)


def recheck_edits(project,review):
    if hashlib.sha256(project.payload).hexdigest()!=review['project_digest'] or source_statuses(project.work.history)!=review['freshness']:
        raise ContractError('Project or manuscript changed; retain input and prepare a fresh comparison')


def prepare_disconnect(project, *, episode, ref, edge_id, rationale):
    before = PaperService(project.work.history).query(ref, episode_id=episode)
    removed = next((edge for edge in before['relations'] if edge['scientific'] and edge['record_id'] == edge_id), None)
    if removed is None:
        raise ContractError('This link follows its underlying record. Edit that record to change the relationship.')
    return _prepare_topology(project, before, operation='disconnect-argument',
        payload=dict(ref=ref, edge_id=edge_id, rationale=rationale), trail='argument_disconnections')


def prepare_retirement(project, *, episode, ref, node_id, rationale):
    before = PaperService(project.work.history).query(ref, episode_id=episode)
    result, review = _prepare_topology(project, before, operation='retire-argument-node',
        payload=dict(ref=ref, node_id=node_id, rationale=rationale), trail='argument_retirements')
    return result, review


def consume_connection_draft(app, owner, key):
    work = app.review.candidate_works.get(owner)
    if work and key in work.origins:
        raise ContractError('Review this AI draft through its original proposal before recording.')
    if work and key in work.records:
        work.remove(key)
    app.review.candidate_inputs.get(owner, {}).pop(key, None)
    if work:
        work.discard_identity(key)


def prepare_connection(project, *, episode, ref, record, owner):
    if record['kind'] != 'scientific-edge':
        raise ContractError('Choose a draft scientific connection.')
    before = PaperService(project.work.history).query(ref, episode_id=episode)
    result, review = _prepare_topology(project, before, operation='connect-argument',
        payload=dict(ref=ref, edge_id=record['id'], body=record['body']), trail='argument_connections',
        consume=(owner, record['id']))
    added = next((edge for edge in review['after']['relations'] if edge['record_id'] == record['id']), None)
    if added is None:
        raise ContractError('The connection is unavailable in the reviewed branch.')
    return result, {**review, 'added': added}


def prepare_native_topology(project, proposal, reviewed, review_reason):
    from .native_graph_proposals import check_topology_source
    from claimbranch.core.paper_proposals import _controls
    if _controls(reviewed) or not review_reason.strip() or _controls(review_reason):
        raise ContractError('Write your reason for recording this change and remove unsupported control characters.')
    source = proposal.source()
    history = project.work.history
    check_topology_source(history, source)
    episode, ref, target = proposal.owner
    before = PaperService(history).query(ref, episode_id=episode)
    if target not in {node['id'] for node in before['nodes']}:
        raise ContractError('The cited card is no longer available in the current branch.')
    action = reviewed['action']
    trail = {'create_edge': 'argument_connections', 'delete_edge': 'argument_disconnections',
             'delete_node': 'argument_retirements', 'edit_node': 'argument_revisions',
             'edit_edge': 'argument_revisions'}[action]
    result, review = _prepare_topology(project, before, operation='apply-native-argument-change',
        payload=dict(source=source, reviewed=reviewed, review_reason=review_reason), trail=trail)
    if action == 'create_edge':
        edge = next((edge for edge in review['after']['relations'] if edge['record_id'] == proposal.id), None)
        if edge is None:
            raise ContractError('The connection is unavailable in the reviewed branch.')
        review['added'] = edge
    if trail == 'argument_revisions':
        from .paper_service import _anchor_reach
        previous, updated = review['record']['previous'][0], review['record']['edits'][0]
        roots = {updated['id']}
        if updated['kind'] == 'scientific-edge':
            for item in (previous, updated):
                roots.update((item['body']['source_id'], item['body']['target_id']))
        witnesses = _anchor_reach(before, roots, 'before') + _anchor_reach(review['after'], roots, 'after')
        review['affected_anchors'] = sorted({row['anchor_id'] for row in witnesses})
    return result, review


@lru_cache(maxsize=4)
def verify_native_graph_history(history):
    from .native_graph_proposals import check_topology_source
    from .paper_proposal_work import _origin_check
    from claimbranch.core.paper_changes import AmendmentLineage
    from claimbranch.core.canonical import canonical_bytes
    for lineage in history.native_plans.values():
        _origin_check(history, AmendmentLineage.restore(canonical_bytes(lineage)), {})
    for raw in history.commands:
        if b'"apply-native-argument-change"' in raw:
            command = decode(raw, purpose='history')
            if command['operation_type'] == 'apply-native-argument-change':
                check_topology_source(history, command['payload']['source'])


def _prepare_topology(project, before, *, operation, payload, trail, consume=None):
    history = project.work.history
    if history.schema_version not in (4, 5, 14, 18):
        raise ContractError('Use a saved paper profile to review an argument change.')
    episode, ref = before['episode_id'], before['ref']
    command = dict(schema_version=21, id='argument-' + secrets.token_hex(12),
        project_id=project.project_id, episode_id=episode,
        created_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        operation_type=operation, expected_heads=dict(history.heads),
        evidence_watermark=history.watermark, payload=payload)
    candidate = history.append(command)
    after = PaperService(candidate).query(ref, episode_id=episode)
    workspace = decode(project.work.payload, purpose='project').get('workspace')
    if workspace is not None:
        from .personal_research import _install
        from .tui_project import project_workspace
        from .tui_work_recovery import snapshot_value
        app = project_workspace(project)
        if consume:
            consume_connection_draft(app, *consume)
        _install(app, candidate, app.episode_id, app.ref, app.selected_id)
        workspace = snapshot_value(app)
    result = project.with_work(PaperWork.create(candidate, workspace=workspace))
    return result, dict(before=before, after=after,
        record=after[trail][-1],
        project_digest=hashlib.sha256(project.payload).hexdigest(), freshness=source_statuses(history))


def proposal_edit(project,entry,item_id):
    """Adapt one retained typed edit, never natural-language advice or create items.

    The owning response controller checks freshness before this adapter is used.
    Scope-local item dependencies continue through the existing selective stage.
    """
    from claimbranch.core.research_schema import normalize
    from claimbranch.core.paper_proposals import ITEM
    from claimbranch.core.canonical import canonical_bytes
    result=entry.get('result')
    if not isinstance(result,dict) or result.get('status')!='ok':raise ContractError('Choose an available checked typed response')
    selected=next((r for r in result.get('items',[]) if r.get('id')==item_id),None)
    if selected is None:raise ContractError('Choose an existing response item')
    selected=normalize(selected,ITEM)
    if selected['action']!='edit' or selected['target_id'] is None:raise ContractError('Create items use the existing selected draft staging path; this editor revises a recorded identity')
    record=editable_record(project,selected['target_id'])
    if selected['kind']!=record['kind']:raise ContractError('AI cannot retag an existing identity; use explicit manual replacement')
    body=deepcopy(selected['body'])
    def reference(r):
        if r['domain']!='context':raise ContractError('Item-local dependencies require selected staging together')
        return r['id']
    for key in ('source_id','target_id','claim_id'):
        if key in body:body[key]=reference(body[key])
    for key in ('parent_ids','observation_ids'):
        if key in body:body[key]=[reference(r) for r in body[key]]
    record['body']=body
    record['title']=(body.get('statement') or body.get('objective') or record['title']).replace('\n',' ')[:240]
    source=dict(request_id=entry['request_id'],response_sha256=hashlib.sha256(canonical_bytes(result)).hexdigest(),
        item_id=item_id,original_item=deepcopy(selected))
    return record,source
