"""Private exploratory cards and template definitions with no scientific authority."""

from copy import deepcopy
import re
from uuid import uuid4

from claimbranch.core.canonical import ContractError
from claimbranch.core.research_schema import HASH, ID, TEXT, array, normalize, nullable, obj


VERSION = 'claimbranch.playground/v1'
TITLE = {**TEXT, 'maxLength': 240}
MARKDOWN = {**TEXT, 'minLength': 0, 'maxLength': 12000}
BRANCH = {'enum': ['main', 'alternative']}
DRAFT_FIELDS = {'title': TITLE, 'type_id': nullable(ID), 'markdown': MARKDOWN}
MEMBER = obj(id=ID, **DRAFT_FIELDS)
ENDPOINT = obj(kind={'enum': ['card', 'record']}, id=ID)
EDGE = obj(source=ENDPOINT, target=ENDPOINT, role={'enum': ['related', 'attachment']})
SCHEMA = obj(
    schema={'const': VERSION},
    types=array(obj(id=ID, name=TITLE), 64),
    templates=array(obj(id=ID, name=TITLE, **DRAFT_FIELDS), 64),
    branches=array(obj(id=ID, name=TITLE, anchor_id=ID, cards=array(MEMBER, 32, 1),
                       edges=array(EDGE, 128)), 32),
    cards=array(obj(id=ID, episode=ID, ref=BRANCH, **DRAFT_FIELDS), 256),
    links=array(obj(episode=ID, ref=BRANCH, **EDGE['properties']), 512),
)


BOUND_VERSION = 'claimbranch.playground/v2'
BINDING = obj(private_origin={"const":"unknown"}, draft_id=ID, episode=ID, ref=BRANCH, owner=ID, parent=ID,
              original=MEMBER, links=array(EDGE,512), history=HASH, mapping=HASH,
              claim=ID, connection=nullable(ID), candidates=HASH)
BOUND_SCHEMA = obj(**{**SCHEMA['properties'], 'schema':{'const':BOUND_VERSION}},
                   bindings=array(BINDING,256,1))


def empty_playground():
    return dict(schema=VERSION, types=[], templates=[], branches=[], cards=[], links=[])


def _index(items, *, names=False):
    index = {item['id']: item for item in items}
    if len(items) != len(index):
        raise ContractError('Duplicate playground identity.')
    if names and len({item['name'].casefold() for item in items}) != len(items):
        raise ContractError('Use a distinct playground name in this project.')
    return index


def validate_playground(value):
    bound=isinstance(value,dict) and value.get('schema')==BOUND_VERSION
    checked = normalize(value, BOUND_SCHEMA if bound else SCHEMA, profile='paper')
    seen_drafts,seen_candidates=set(),set()
    for binding in checked.get('bindings',()):
        key=binding['draft_id']
        if key in seen_drafts or key!=binding['original']['id'] or any(
                link['source']!=_card_reference(key) for link in binding['links']):
            raise ContractError('Private source identity changed or was mapped twice.')
        seen_drafts.add(key)
        for candidate in (binding['claim'],binding['connection']):
            if candidate is not None:
                if candidate in seen_candidates:
                    raise ContractError('Candidate belongs to another private binding.')
                seen_candidates.add(candidate)
    types = _index(checked['types'], names=True)
    _index(checked['templates'], names=True)
    _index(checked['branches'], names=True)
    cards = _index(checked['cards'])
    typed_items = [*checked['templates'], *cards.values()]
    groups = []
    for branch in checked['branches']:
        members = _index(branch['cards'])
        if branch['anchor_id'] not in members:
            raise ContractError('The template attachment must be one of its cards.')
        typed_items.extend(members.values())
        groups.append((branch['edges'], members, None))
    groups.append((checked['links'], cards, ('episode', 'ref')))
    if any(item['type_id'] is not None and item['type_id'] not in types for item in typed_items):
        raise ContractError('A playground card or template uses a missing type.')
    for links, members, scope in groups:
        seen = set()
        for link in links:
            source, target = link['source'], link['target']
            identity = tuple(link[field] for field in (scope or ())) + (
                source['kind'], source['id'], target['kind'], target['id'])
            if source == target or identity in seen or source['kind'] != 'card':
                raise ContractError('A playground link needs distinct endpoints and a draft source.')
            seen.add(identity)
            if target['kind'] == 'record' and target['id'] in members:
                raise ContractError('A draft identity cannot be used as a recorded reference.')
            for endpoint in (source, target):
                if endpoint['kind'] != 'card':
                    continue
                card = members.get(endpoint['id'])
                if card is None or (scope and any(card[field] != link[field] for field in scope)):
                    raise ContractError('A playground link refers to a missing draft in its graph.')
    return checked


def record_reference(node_id):
    return {'kind': 'record', 'id': node_id}


def _card_reference(node_id):
    return {'kind': 'card', 'id': node_id}


def _new_id(prefix):
    return prefix + '-' + uuid4().hex


def remember_type(value, name, *, type_id=None):
    draft = deepcopy(value)
    if type_id is None:
        draft['types'].append({'id': _new_id('type'), 'name': name.strip()})
    else:
        types = _index(draft['types'])
        if type_id not in types:
            raise ContractError('Choose an existing playground type.')
        types[type_id]['name'] = name.strip()
    return validate_playground(draft)


def remember_template(value, name, *, title, markdown, type_id=None, template_id=None):
    draft = deepcopy(value)
    templates = _index(draft['templates'])
    if template_id is not None and template_id not in templates:
        raise ContractError('Choose an existing Markdown template.')
    record = dict(id=template_id or _new_id('template'), name=name.strip(),
                  title=title.strip(), markdown=markdown, type_id=type_id)
    draft['templates'] = [item for item in templates.values() if item['id'] != template_id]
    draft['templates'].append(record)
    return validate_playground(draft)


def add_card(value, *, episode, ref, title, markdown='', type_id=None):
    draft = deepcopy(value)
    key = _new_id('card')
    draft['cards'].append(dict(id=key, episode=episode, ref=ref, title=title.strip(),
                               markdown=markdown, type_id=type_id))
    return validate_playground(draft), key


def instantiate_branch(value, branch_id, *, episode, ref, anchor, record_ids):
    """Return one complete candidate; the caller owns a single durable save."""
    draft = deepcopy(value)
    branch = _index(draft['branches']).get(branch_id)
    if not branch:
        raise ContractError('Choose an existing branch template.')
    cards = _index(draft['cards'])
    if anchor['kind'] == 'record':
        if anchor['id'] not in record_ids:
            raise ContractError('The attachment record is unavailable in this graph.')
    elif anchor['id'] not in cards or (cards[anchor['id']]['episode'], cards[anchor['id']]['ref']) != (episode, ref):
        raise ContractError('The attachment draft is unavailable in this graph.')
    remap = {card['id']: _new_id('card') for card in branch['cards']}
    for card in branch['cards']:
        draft['cards'].append({**card, 'id': remap[card['id']], 'episode': episode, 'ref': ref})
    for edge in branch['edges']:
        target = edge['target']
        if target['kind'] == 'record':
            if target['id'] not in record_ids:
                raise ContractError('A referenced record is unavailable in this graph.')
        else:
            target = _card_reference(remap[target['id']])
        draft['links'].append(dict(episode=episode, ref=ref,
                                  source=_card_reference(remap[edge['source']['id']]), target=target, role=edge['role']))
    root = remap[branch['anchor_id']]
    attachment = dict(episode=episode, ref=ref, source=_card_reference(root), target=anchor, role='attachment')
    if not any(link['source'] == attachment['source'] and link['target'] == anchor for link in draft['links']):
        draft['links'].append(attachment)
    return validate_playground(draft), root


def remember_branch(value, name, *, root):
    draft = deepcopy(value)
    cards = _index(draft['cards'])
    if root not in cards:
        raise ContractError('Select a draft card to save a branch template.')
    links = draft['links']
    members = [root]
    seen = {root}
    for parent in members:
        for link in links:
            child = link['source']['id']
            if link['target'] == _card_reference(parent) and child not in seen:
                members.append(child)
                seen.add(child)
    branch_cards = [
        dict(id=key, title=cards[key]['title'], type_id=cards[key]['type_id'],
             markdown='\n\n'.join(line for line in cards[key]['markdown'].splitlines() if re.match(r'^#{1,6} ', line)))
        for key in members
    ]
    # The template holds references to existing records. It contains no result copies.
    branch_links = [
        {field: link[field] for field in ('source', 'target', 'role')} for link in links
        if link['source']['id'] in seen and (link['target']['id'] in seen or link['target']['kind'] == 'record')
        and not (link['role'] == 'attachment' and link['source']['id'] == root)
    ]
    draft['branches'].append(dict(id=_new_id('branch'), name=name.strip(), anchor_id=root,
                                  cards=branch_cards, edges=branch_links))
    return validate_playground(draft)


def change_card(value, key, *, title, markdown, type_id):
    draft = deepcopy(value)
    card = _index(draft['cards']).get(key)
    if card is None:
        raise ContractError('Choose an existing draft card.')
    card.update(title=title.strip(), markdown=markdown, type_id=type_id)
    return validate_playground(draft)


def attach_card(value, key, target, *, record_ids=(), attachment=False):
    if target['kind'] == 'record' and target['id'] not in record_ids:
        raise ContractError('Choose a recorded card from this graph.')
    draft = deepcopy(value)
    card = _index(draft['cards']).get(key)
    if card is None:
        raise ContractError('Choose an existing draft card.')
    draft['links'].append(dict(episode=card['episode'], ref=card['ref'],
                               source=_card_reference(key), target=target, role='attachment' if attachment else 'related'))
    return validate_playground(draft)


def rename_branch(value, key, name):
    draft = deepcopy(value)
    branch = _index(draft['branches']).get(key)
    if branch is None:
        raise ContractError('Choose an existing branch template.')
    branch['name'] = name.strip()
    return validate_playground(draft)


def link_key(project_id, link):
    return (project_id, link['episode'], link['ref'],
            link['source']['kind'],link['source']['id'],link['target']['kind'],link['target']['id'])


def detach(value, key, *, project_id, replacement=None, record_ids=()):
    draft = deepcopy(value)
    row = next((r for r in draft['links'] if link_key(project_id,r)==key),None)
    if row is None:
        raise ContractError('The selected link changed. Choose it again.')
    if replacement:
        if replacement['kind']=='record' and replacement['id'] not in record_ids:
            raise ContractError('Choose an available record.')
        row['target']=deepcopy(replacement)
    else:
        draft['links'].remove(row)
    return validate_playground(draft)


def remove_card(value, key, *, episode, ref):
    draft=deepcopy(value)
    card=_index(draft['cards']).get(key)
    if not card or (card['episode'],card['ref']) != (episode,ref):
        raise ContractError('Choose a private card in this graph.')
    draft['cards'].remove(card)
    draft['links']=[link for link in draft['links'] if _card_reference(key) not in
                    (link['source'],link['target'])]
    return validate_playground(draft)
