"""Human-readable projection of an exact prepared revision; no new authority."""
from .tui_sections import document_label
from .tui_presenters import fields, source_signals


def differences(before, after, path=''):
    if isinstance(before,dict) and isinstance(after,dict):
        for key in dict.fromkeys([*before,*after]):
            yield from differences(before.get(key),after.get(key),path+'.'+key if path else key)
    elif before!=after:
        yield path,before,after


def review_content(review, originals):
    payload=review['operation']['payload']
    yield 'Review changes','heading'
    yield 'Not recorded · manuscript read-only','warning'
    for edit in payload['edits']:
        before=originals[edit['id']]
        yield edit['title']+' · '+edit['id'],'heading'
        key=edit['replaces'] or edit['id']
        node=next((n for n in review['before']['nodes'] if n['id']==key),None)
        content=node['content'] if node else next((r for r in review['before']['relations'] if r.get('record_id')==key),{})
        yield from source_signals(content)
        if edit['replaces']:
            yield 'New '+edit['kind']+' replaces '+edit['replaces']+'; the original remains.','warning'
        for key,old,new in differences(before,edit):
            if key=='replaces' and new is None:continue
            name=key.removeprefix('body.')
            yield document_label(edit['kind'],name),'heading'
            yield 'Before','muted'
            yield from fields(old)
            yield 'After','accent'
            yield from fields(new)
        yield '','body'
    yield 'Reason for change','heading'
    yield payload['rationale'],'body'
    yield 'New input origin','heading'
    yield payload['origin']+' · Earlier origins above remain in history.','warning'
    if payload['proposal_source']:
        yield 'Original AI suggestion','heading'
        yield from fields(payload['proposal_source'])
    yield 'Manuscript reach','heading'
    yield from fields(review['impact'])
    yield 'Source freshness','heading'
    yield from fields(review['freshness'])
    yield 'Recording this revision does not resolve understanding or manuscript obligations.','warning'
    yield 'End of comparison · r to confirm · a for exact audit','heading'
