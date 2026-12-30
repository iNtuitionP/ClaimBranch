"""Versioned, explicit personal graph revisions. Old commands remain immutable."""
from copy import deepcopy
from .canonical import ContractError


NATIVE_REVISION_ACTIONS = ('edit_node', 'edit_edge')
NATIVE_CHANGE_TRAILS = ('argument_connections', 'argument_disconnections',
                        'argument_retirements', 'argument_revisions')


def native_revision_fields():
    from .research_schema import paper_payloads, TEXT
    variants = paper_payloads(4)['record-interpretation']['properties']['changes']['items']['oneOf']
    fields = {v['properties']['kind']['const']: v['properties']['body']['properties'] for v in variants
              if v['properties']['kind']['const'] != 'claim-status'}
    fields['experiment-plan'].pop('status')
    fields['thesis'] = {'statement': TEXT}
    fields['observation'] = {}
    fields['experiment-record'] = {}
    return fields


def revision_title_schema():
    return {'type': 'string', 'minLength': 1, 'maxLength': 240, 'pattern': r'^[^\r\n]+$'}


def disconnect_schema():
    from .research_schema import ID, TEXT, obj
    return obj(ref={'enum': ['main', 'alternative']}, edge_id=ID, rationale=TEXT)


def retire_node_schema():
    from .research_schema import ID, TEXT, obj
    return obj(ref={'enum': ['main', 'alternative']}, node_id=ID, rationale=TEXT)


def connect_schema():
    from .graph_vocabulary import SCIENTIFIC_EDGE_TYPES
    from .research_schema import ID, TEXT, obj
    return obj(ref={'enum': ['main', 'alternative']}, edge_id=ID,
               body=obj(source_id=ID, target_id=ID, edge_type={'enum': list(SCIENTIFIC_EDGE_TYPES)}, rationale=TEXT))


def native_topology_schema():
    from .research_schema import ID, obj
    variants = []
    for action, shape in (('create_edge', connect_schema()), ('delete_edge', disconnect_schema()),
                          ('delete_node', retire_node_schema())):
        fields = {key: field for key, field in shape['properties'].items() if key != 'ref'}
        if action == 'create_edge':
            del fields['edge_id']
        variants.append(obj(action={'const': action}, **fields))
    fields = native_revision_fields()
    for action, identity, allowed in (
            ('edit_node', 'node_id', {key: value for kind, values in fields.items()
                                     if kind != 'scientific-edge' for key, value in values.items()}),
            ('edit_edge', 'edge_id', fields['scientific-edge'])):
        patch = obj(title=revision_title_schema(), **allowed)
        patch['required'] = []
        variants.append(obj(action={'const': action}, patch=patch, **{identity: ID}))
    return {'oneOf': variants}


def native_topology_command_schema():
    from .paper_changes import NATIVE_AUTHORS, native_citation_schema
    from .research_schema import HASH, ID, TEXT, obj
    source = obj(proposal_id=ID, client={'enum': list(NATIVE_AUTHORS)}, citation=native_citation_schema(),
        source_commands={'type': 'integer', 'minimum': 0, 'maximum': 2048}, citation_digest=HASH,
        request=native_topology_schema(), request_digest=HASH)
    return obj(source=source, reviewed=native_topology_schema(), review_reason=TEXT)


def apply_native_topology(state, command):
    from .canonical import digest
    from .paper_proposals import _controls
    payload = command['payload']
    source, reviewed = payload['source'], payload['reviewed']
    citation, initial = source['citation'], source['request']
    action, ref, anchor = reviewed['action'], citation['ref'], citation['id']
    if source['proposal_id'] in state.get('recorded_native_proposals', ()):
        raise ContractError('This native proposal was already recorded.')
    if (not payload['review_reason'].strip() or _controls(payload['review_reason'])
            or _controls(initial) or _controls(reviewed)):
        raise ContractError('Recording requires a human reason and graph text without unsupported control characters.')
    if (initial['action'] != action or digest(initial) != source['request_digest']
            or digest(citation) != source['citation_digest'] or citation['project_id'] != command['project_id']
            or citation['episode_id'] != command['episode_id'] or source['source_commands'] > state['operation_positions'][command['id']]):
        raise ContractError('The native proposal source or reviewed operation no longer matches.')
    branch = state['branches'].get(ref)
    if branch is None:
        raise ContractError('The cited branch is unavailable.')
    if action == 'create_edge':
        if any(anchor not in (request['body']['source_id'], request['body']['target_id'])
               for request in (initial, reviewed)):
            raise ContractError('An added link must include the cited card.')
        effect = dict(ref=ref, edge_id=source['proposal_id'], body=reviewed['body'])
        apply = connect_argument
    elif action == 'delete_edge':
        edge = branch['changes'].get(reviewed['edge_id'])
        if (reviewed['edge_id'] != initial['edge_id'] or edge is None or edge['kind'] != 'scientific-edge'
                or anchor not in (edge['body']['source_id'], edge['body']['target_id'])):
            raise ContractError('The removed link must still be incident to the cited card.')
        effect = dict(ref=ref, edge_id=edge['id'], rationale=reviewed['rationale'])
        apply = disconnect_argument
    elif action == 'delete_node':
        if reviewed['node_id'] != initial['node_id'] or reviewed['node_id'] != anchor:
            raise ContractError('The retired card must be the cited card.')
        effect = dict(ref=ref, node_id=anchor, rationale=reviewed['rationale'])
        apply = retire_argument_node
    else:
        identity = 'node_id' if action == 'edit_node' else 'edge_id'
        if initial[identity] != reviewed[identity]:
            raise ContractError('Keep the original record identity while editing the proposal.')
        effect = dict(ref=ref, anchor=anchor, request=reviewed, rationale=payload['review_reason'])
        apply = revise_argument
    row = apply(state, {**command, 'payload': effect})
    row['native_source'] = deepcopy(payload)
    state.setdefault('recorded_native_proposals', set()).add(source['proposal_id'])


def native_revision(view, anchor, request):
    """Resolve a bounded patch against a single active record in a raw branch view."""
    from .graph_vocabulary import relation_label
    action, patch = request['action'], request['patch']
    key = request['edge_id' if action == 'edit_edge' else 'node_id']
    change = next((item for item in view['changes'] if item['id'] == key), None)
    root = view['claim']['id']
    if action == 'edit_edge':
        if not change or change['kind'] != 'scientific-edge' or anchor not in (
                change['body']['source_id'], change['body']['target_id']):
            raise ContractError('Choose a recorded scientific connection incident to the cited card.')
        kind, body = change['kind'], change['body']
    else:
        if key != anchor:
            raise ContractError('Edit the cited card.')
        if key == root:
            kind, body = 'thesis', {'statement': view['claim']['statement']}
        elif change and change['kind'] in ('claim', 'interpretation', 'experiment-plan'):
            kind, body = change['kind'], change['body']
        elif any(item['id'] == key for item in view['evidence']):
            kind, body = 'observation', {}
        elif any(item['id'] == key for item in view['experiments']):
            kind, body = 'experiment-record', {}
        else:
            raise ContractError('The cited card is unavailable for revision.')
    if not patch or set(patch) - {'title', *native_revision_fields()[kind]}:
        raise ContractError('Choose editable fields for the cited record. Observation and completed experiment revisions are title-only here.')
    default_title = relation_label(body['edge_type']) + ' connection' if kind == 'scientific-edge' else kind
    if kind in ('observation', 'experiment-record'):
        rows = view['evidence'] if kind == 'observation' else view['experiments']
        source = next(item for item in rows if item['id'] == key)
        default_title = source.get('statement') or source.get('question') or default_title
    recorded_title = view.get('titles', {}).get(key)

    def title(fields):
        fallback = relation_label(fields['edge_type']) + ' connection' if kind == 'scientific-edge' else default_title
        value = recorded_title or fields.get('statement') or fields.get('objective') or fallback
        return value.replace('\n', ' ').replace('\r', ' ')[:240]

    before = dict(id=key, kind=kind, title=title(body),
                  body=deepcopy(body), replaces=None)
    updated = {**before['body'], **deepcopy({name: value for name, value in patch.items() if name != 'title'})}
    after = {**before, 'title': patch.get('title', title(updated)), 'body': updated}
    if 'title' in patch and not after['title'].strip():
        raise ContractError('Write a title for this card or connection.')
    claim_ids = {row['id'] for row in view['claims']}
    evidence_ids = {row['id'] for row in view['evidence']}
    if kind == 'scientific-edge':
        sources = claim_ids | evidence_ids | {row['id'] for row in view['interpretations']}
        source, target = updated['source_id'], updated['target_id']
        if anchor not in (source, target) or source == target or source not in sources or target not in claim_ids:
            raise ContractError('Keep the connection incident to the cited card and choose valid endpoints.')
    if (not set(updated.get('parent_ids', ())) <= claim_ids
            or not set(updated.get('observation_ids', ())) <= evidence_ids
            or ('claim_id' in updated and updated['claim_id'] not in claim_ids)):
        raise ContractError('Choose referenced cards recorded on the cited branch.')
    return before, after


def revise_argument(state, command):
    from .research_history import _paper_changes, _view
    payload = command['payload']
    ref, request = payload['ref'], payload['request']
    branch = state['branches'][ref]
    if state['active_episode'] is None:
        raise ContractError('Choose the active research episode before revising a record.')
    before, after = native_revision(_view(state, ref), payload['anchor'], request)
    if before == after:
        raise ContractError('The proposed revision matches the current record.')
    key, kind = after['id'], after['kind']
    if before['body'] != after['body']:
        if any(key in decision['candidate_ids'] + decision['candidate_edge_ids']
               for decision in state.get('co_reports', {}).values()):
            raise ContractError('Review this co-reported reading together with its companion.')
        if kind == 'interpretation' and state['interpretation_owners'].get(key) != state['active_episode']:
            raise ContractError('Keep the earlier interpretation. Create an explicitly reviewed replacement.')
        if kind == 'experiment-plan' and any(p.get('plan_id') == key for p in state.get('protocols', {}).values()):
            raise ContractError('Keep the registered protocol intact. Propose a new plan or review a protocol amendment.')
        if kind == 'thesis':
            branch['thesis_statement'] = after['body']['statement']
        else:
            body = after['body']
            if kind == 'scientific-edge' and any(item['id'] != key and item['kind'] == kind
                    and all(item['body'][field] == body[field] for field in ('source_id', 'target_id', 'edge_type'))
                    for item in branch['changes'].values()):
                raise ContractError('These cards already share this connection type.')
            changes = {**branch['changes'], key: {'id': key, 'kind': kind, 'body': body}}
            _paper_changes({**branch, 'changes': changes}, state)
            branch['changes'] = changes
    if 'title' in request['patch']:
        branch.setdefault('titles', {})[key] = after['title']
    subjects = {key}
    for body in (before['body'], after['body']):
        subjects.update(body[name] for name in ('source_id', 'target_id', 'claim_id') if name in body)
        subjects.update(body.get('parent_ids', ()))
        subjects.update(body.get('observation_ids', ()))
    row = dict(operation_id=command['id'], episode_id=command['episode_id'], ref=ref,
               edits=[after], previous=[before], review_subject_ids=sorted(subjects),
               rationale=payload['rationale'], origin='mixed', proposal_source=None,
               recorded_at=command['created_at'], review_required=True)
    branch.setdefault('argument_revisions', []).append(row)
    branch['head'] = command['id']
    branch['graph_review_required'] = True
    return row


def inherit_native_revisions(source, target, selected):
    """Carry private provenance for changed records actually selected at merge."""
    if not source.get('argument_revisions') and not source.get('argument_connections'):
        return
    adopted = {key for key in selected if key in source['changes']
               and target['changes'].get(key) != source['changes'][key]}
    for name, records in (('argument_revisions', 'edits'), ('argument_connections', 'records')):
        existing = {row['operation_id'] for row in target.get(name, ())}
        for row in source.get(name, ()):
            key = row[records][0]['id']
            if key not in adopted or not row.get('native_source') or row['operation_id'] in existing:
                continue
            target.setdefault(name, []).append(deepcopy(row))
            target['graph_review_required'] = True
            if (name == 'argument_revisions' and 'title' in row['native_source']['reviewed']['patch']
                    and key in source.get('titles', {})):
                target.setdefault('titles', {})[key] = source['titles'][key]


def add_native_plan(state, command):
    from .canonical import canonical_bytes
    from .paper_changes import AmendmentLineage, NATIVE_CITATION_FIELDS
    from .research_history import _paper_changes, _record_ids, _view
    episode = command['episode_id']
    if state['active_episode'] != episode or ('alternative' in state['branches'] and
            not any(m['episode_id'] == episode for m in state['merges'])):
        raise ContractError('Return to active main and finish the open alternative before adding a plan.')
    value = command['payload']['lineage']
    origin = AmendmentLineage.restore(canonical_bytes(value))
    source = value['revisions'][0]['native_origin']
    citation = source['citation']
    key = source['proposal_id']
    if (value['project_id'] != command['project_id'] or value['episode_id'] != episode
            or citation['ref'] != 'main' or citation['kind'] != 'claim'
            or source['source_commands'] > state['operation_positions'][command['id']]):
        raise ContractError('Use a saved plan from the active main claim.')
    if key in _record_ids(state):
        raise ContractError('This plan identity has already been used.')
    for revision in value['revisions']:
        item = revision['amendment']
        if (item['id'] != key or item['kind'] != 'experiment-plan'
                or item['body']['claim_id'] != citation['id'] or revision['sources']):
            raise ContractError('A saved plan must keep its original target and identity.')
    view = _view(state, 'main')
    claim = next((c for c in view['claims'] if c['id'] == citation['id']), None)
    if claim and claim['id'] in view.get('titles', {}):
        claim['title'] = view['titles'][claim['id']]
    if not claim or citation['fields'] != {k: claim[k] for k in NATIVE_CITATION_FIELDS['claim']
                                           if isinstance(claim.get(k), str)}:
        raise ContractError('The cited claim changed. Review the current claim before proposing a new plan.')
    branch = state['branches']['main']
    changes = {**branch['changes'], key: origin.amendment}
    _paper_changes({**branch, 'changes': changes}, state)
    branch.update(changes=changes, head=command['id'])


def connect_argument(state, command):
    from .research_history import _paper_changes, _record_ids
    payload = command['payload']
    ref, key, body = payload['ref'], payload['edge_id'], payload['body']
    branch = state['branches'].get(ref)
    if state['active_episode'] is None or branch is None:
        raise ContractError('Choose an active reasoning branch before connecting its cards.')
    if key in _record_ids(state):
        raise ContractError('Use a new connection identity. Original recorded links remain in history.')
    if any(row['kind'] == 'scientific-edge' and
           all(row['body'][field] == body[field] for field in ('source_id', 'target_id', 'edge_type'))
           for row in branch['changes'].values()):
        raise ContractError('These cards already share this connection type. Edit the existing connection.')
    record = {'id': key, 'kind': 'scientific-edge', 'body': deepcopy(body)}
    changes = {**branch['changes'], key: record}
    _paper_changes({**branch, 'changes': changes}, state)
    branch['changes'] = changes
    branch['head'] = command['id']
    branch['graph_review_required'] = True
    row = {
        'operation_id': command['id'], 'ref': ref, 'episode_id': command['episode_id'],
        'recorded_at': command['created_at'], 'records': [deepcopy(record)],
    }
    branch.setdefault('argument_connections', []).append(row)
    return row


def _retire_argument_records(state, branch, removed):
    from .research_history import _paper_changes
    ids = {record['id'] for record in removed}
    changes = {key: record for key, record in branch['changes'].items() if key not in ids}
    _paper_changes({**branch, 'changes': changes}, state)
    branch['changes'] = changes
    state.setdefault('removed_argument_ids', set()).update(ids)


def retire_argument_node(state, command):
    """Remove a reasoning card and its incident scientific uses in one branch."""
    payload = command['payload']
    ref, key = payload['ref'], payload['node_id']
    branch = state['branches'].get(ref)
    node = branch['changes'].get(key) if branch else None
    if (state['active_episode'] is None or node is None or key == state['seed']['claim_id']
            or node['kind'] not in ('claim', 'interpretation', 'experiment-plan')):
        raise ContractError('Choose a recorded claim, interpretation or unrun plan in the active branch.')
    changes = branch['changes'].values()
    edges = [item for item in changes if item['kind'] == 'scientific-edge'
             and key in (item['body']['source_id'], item['body']['target_id'])]
    edge_ids = {edge['id'] for edge in edges}
    if any(key in row['candidate_ids'] or edge_ids.intersection(row['candidate_edge_ids'])
           for row in state.get('co_reports', {}).values()):
        raise ContractError('This card or connection belongs to a co-reported reading. Review the reading together.')
    required = sorted(item['id'] for item in changes
                      if (item['kind'] == 'claim' and key in item['body']['parent_ids'])
                      or (item['kind'] == 'experiment-plan' and key == item['body']['claim_id']))
    if required:
        raise ContractError('Connect these dependent cards to a surviving claim first: ' + ', '.join(required))
    if any(key == protocol.get('plan_id') for protocol in state.get('protocols', {}).values()):
        raise ContractError('This plan is the source of a registered protocol. Its record remains available with the protocol.')
    if any(dep['status'] == 'active' and key in (dep['target_id'], dep['companion_id'])
           for dep in state.get('companion_dependencies', {}).values()):
        raise ContractError('Review the active reporting-companion relationship before removing this card.')
    statuses = [item for item in changes if item['kind'] == 'claim-status'
                and (item['body']['claim_id'] == key or (edge_ids | {key}).intersection(item['body']['basis_ids']))]
    removed = [node, *sorted(edges + statuses, key=lambda item: item['id'])]
    _retire_argument_records(state, branch, removed)
    row = {
        'operation_id': command['id'], 'ref': ref, 'episode_id': command['episode_id'],
        'rationale': payload['rationale'], 'recorded_at': command['created_at'],
        'title': branch.get('titles', {}).get(key), 'records': deepcopy(removed),
    }
    branch.setdefault('argument_retirements', []).append(row)
    branch['head'] = command['id']
    branch['graph_review_required'] = True
    return row


def disconnect_argument(state, command):
    """Retire an independent reasoning link in its branch and retain its exact source."""
    payload = command['payload']
    ref, key = payload['ref'], payload['edge_id']
    branch = state['branches'].get(ref)
    edge = branch['changes'].get(key) if branch else None
    if state['active_episode'] is None or edge is None or edge['kind'] != 'scientific-edge':
        raise ContractError('Choose an independently recorded scientific connection in the active branch.')
    if any(key in decision['candidate_edge_ids'] for decision in state.get('co_reports', {}).values()):
        raise ContractError('This connection belongs to a co-reported reading. Review the reading together.')
    dependent = [record for record in branch['changes'].values()
                 if record['kind'] == 'claim-status' and key in record['body']['basis_ids']]
    removed = [edge, *sorted(dependent, key=lambda item: item['id'])]
    _retire_argument_records(state, branch, removed)
    row = {
        'operation_id': command['id'], 'ref': ref, 'episode_id': command['episode_id'],
        'rationale': payload['rationale'], 'recorded_at': command['created_at'], 'records': deepcopy(removed),
    }
    branch.setdefault('argument_disconnections', []).append(row)
    branch['head'] = command['id']
    branch['graph_review_required'] = True
    return row


def payload_schema():
    from .research_schema import obj,array,ID,TEXT,nullable,paper_payloads,EXPERIMENT,ANCHOR
    bodies=paper_payloads(4)['record-interpretation']['properties']['changes']['items']['oneOf']
    variants=[v for v in bodies if v['properties']['kind']['const']!='claim-status']
    variants=deepcopy(variants)
    extras={'experiment-record':{k:v for k,v in EXPERIMENT['properties'].items() if k!='id'},
        'observation':dict(statement=TEXT,value=nullable(TEXT)),
        'manuscript-anchor':{k:v for k,v in ANCHOR['properties'].items() if k not in ('id','source','block','block_digest')},
        'thesis':dict(statement=TEXT), 'critique-question':dict(question=TEXT)}
    for kind,fields in extras.items(): variants.append(obj(id=ID,kind={'const':kind},body=obj(**fields)))
    for v in variants:
        v['properties'].update(title=revision_title_schema(), replaces=nullable(ID))
        v['required']+=['title','replaces']
    from .paper_proposals import ITEM
    from .research_schema import HASH
    source=nullable(obj(request_id=ID,response_sha256=HASH,item_id=ID,original_item=ITEM))
    return obj(proposal_source=source,edits=array({'oneOf':variants},32,1),rationale=TEXT,origin={'enum':['human','ai','mixed','unknown']})


def apply_edits(state,cmd):
    from .research_history import _record_ids,_paper_changes,_evidence,_append_evidence,_register_anchor
    if state['seed']['schema_version'] not in (4, 5, 14, 18):raise ContractError('Graph editing requires a personal paper profile')
    if state['active_episode'] is None:raise ContractError('Choose the active episode before editing')
    merged=any(m.get('episode_id')==state['active_episode'] for m in state['merges']) or any(d['episode_id']==state['active_episode'] for d in state.get('co_reports',{}).values())
    if 'alternative' in state['branches'] and not merged:raise ContractError('Finish the current alternative before revising main; your input is retained')
    branch=state['branches']['main'];root=state['seed']['claim_id'];seen=set();edits=cmd['payload']['edits']
    original_ids=_record_ids(state)
    replaceable={root,*state['experiments'],*state.get('manuscript_anchors',{}),*state.get('critiques',{}),*(e['target_id'] for e in state['events']),*(k for k,r in branch['changes'].items() if r['kind'] in ('claim','interpretation','experiment-plan'))}
    revisions=state.setdefault('graph_revisions',[])
    titles=branch.setdefault('titles',{})
    review_subjects={e['id'] for e in edits}
    for edit in edits:
        old=branch['changes'].get(edit['id'],{}).get('body',{})
        for body in (old,edit['body']):
            for field in ('source_id','target_id','claim_id'):
                if field in body:review_subjects.add(body[field])
            review_subjects.update(body.get('parent_ids',[]))
        anchor=state.get('manuscript_anchors',{}).get(edit['id'],{})
        review_subjects.update(anchor.get('expresses',[]))
    for edit in edits:
        key,kind,body=edit['id'],edit['kind'],deepcopy(edit['body'])
        if key in seen:raise ContractError('Select each record once per revision')
        seen.add(key)
        old=branch['changes'].get(key)
        replacing=edit['replaces']
        if replacing is not None:
            if replacing not in replaceable or key in original_ids or key==replacing:
                raise ContractError('Replacement requires an existing original and a distinct fresh identity')
            if kind not in ('claim','interpretation','experiment-plan'):
                raise ContractError('Kind replacement creates reasoning only; use result confirmation for evidence or completed experiments')
        elif kind in ('claim','interpretation','experiment-plan','scientific-edge'):
            if old is None or old['kind']!=kind:raise ContractError('Keep identity kind; choose explicit replacement for a different kind')
        if kind in ('claim','interpretation','experiment-plan','scientific-edge'):
            if any(key in d['candidate_ids']+d['candidate_edge_ids'] for d in state.get('co_reports',{}).values()):
                raise ContractError('Co-reported readings are immutable; create an explicit replacement')
            if kind=='interpretation':
                owner=state['interpretation_owners'].get(key,state['active_episode'])
                if owner!=state['active_episode']:raise ContractError('Earlier interpretation needs an explicit replacement')
                state['interpretation_owners'][key]=state['active_episode']
            branch['changes'][key]=dict(id=key,kind=kind,body=body)
        elif kind=='thesis':
            if key!=root:raise ContractError('Thesis identity is fixed')
            branch['thesis_statement']=body['statement']
        elif kind=='experiment-record':
            if key not in state['experiments']:raise ContractError('Revision requires an existing experiment')
            # Units/metric/conditions govern already measured values. Reinterpretation
            # requires another run/result, never silently reunit existing numbers.
            oldrun=state['experiments'][key]
            if any(e['run_id']==key for e in state['events']) and any(body[f]!=oldrun[f] for f in ('conditions','metric')):
                raise ContractError('Recorded observations bind metric and conditions; create a separate run/result for changed measurement context')
            state['experiments'][key]={**oldrun,**body}
        elif kind=='observation':
            obs=next((r for r in _evidence(state['events']) if r['id']==key),None)
            if obs is None:raise ContractError('Correction needs an existing observation')
            if obs['statement']==body['statement'] and obs.get('value')==body['value']:
                titles[key]=edit['title'];continue
            if body['value'] is None:raise ContractError('A scientific correction requires a measured value; title-only revision leaves evidence unchanged')
            _append_evidence(state,dict(event_id=cmd['id']+'-e'+str(len(seen)),target_id=key,run_id=obs['run_id'],action='correct',
                statement=body['statement'],value=body['value'],rationale=cmd['payload']['rationale'],supersedes_id=obs['history'][-1]['event_id']))
        elif kind=='manuscript-anchor':
            anchor=state.get('manuscript_anchors',{}).get(key)
            if not anchor:raise ContractError('Register the marked source block before editing its associations')
            _register_anchor(state,{**anchor,**body}) # Retains exact source/block; no filesystem writes.
        elif kind=='critique-question':
            record=state.get('critiques',{}).get(key)
            if record is None:raise ContractError('Unknown critique question')
            if record['question']==body['question']:
                titles[key]=edit['title'];continue
            # Reuse the existing revision path including original/source provenance.
            from .critiques import apply_critique
            apply_critique(state,{**cmd,'operation_type':'revise-critique-question','payload':dict(critique_id=key,expected_revision_id=record['revision_id'],question=body['question'],question_origin=cmd['payload']['origin'],rationale=cmd['payload']['rationale'])})
        titles[key]=edit['title']
    _paper_changes(branch,state)
    current=[i for i in branch['changes'].values() if i['kind']=='interpretation' and state['interpretation_owners'].get(i['id'])==state['active_episode']]
    if len(current)>1:raise ContractError('One current interpretation per episode; co-report using the existing reviewed path')
    revisions.append(dict(operation_id=cmd['id'],episode_id=cmd['episode_id'],edits=deepcopy(edits),review_subject_ids=sorted(review_subjects),rationale=cmd['payload']['rationale'],origin=cmd['payload']['origin'],proposal_source=deepcopy(cmd['payload']['proposal_source']),recorded_at=cmd['created_at'],review_required=True))
    # Never reuse a reviewed judgment/consent for changed wording (including titles).
    branch['head']=cmd['id']
    branch['graph_review_required']=True
    origins=state.setdefault('metadata_origins',{})
    origins[cmd['id']]=dict(operation_id=cmd['id'],operation_type='revise-graph',origin=cmd['payload']['origin'],subject_ids=[e['id'] for e in edits],recorded_at=cmd['created_at'],confirming_actor='human-personal-confirmation',confirming_actor_verified=False,source_fidelity_verified=False)
    if len(origins)>2048:raise ContractError('capacity metadata-origins: 2049 / 2048')
    branch['metadata_origin_uncertain']=any(r['origin']=='unknown' for r in origins.values())
