"""Application-owned section labels; authored headings never change field identity."""

LABELS = {
    'description': 'Description', 'manuscript_draft': 'Manuscript draft',
    'markdown': 'Body', 'title': 'Title', 'scope': 'Scope', 'question': 'Question', 'objective': 'Objective',
    'method': 'Method', 'conditions': 'Conditions', 'value': 'Observed value',
    'source_ref': 'Source reference', 'metric.name': 'Metric', 'metric.definition': 'Metric definition',
    'metric.unit': 'Unit', 'metric.comparison': 'Comparison', 'reason': 'Reason for change',
    'rationale': 'Rationale', 'status': 'Status', 'role': 'Claim role', 'parent_ids': 'Parent claims',
    'claim_id': 'Claim', 'observation_ids': 'Observations', 'edge_type': 'Connection type',
    'source_id': 'From', 'target_id': 'To', 'kind': 'Anchor kind', 'expresses': 'Expresses',
    'plots': 'Plots', 'parents': 'Parent anchors',
}
PROSE_FIELDS = frozenset(('description', 'manuscript_draft', 'markdown', 'statement', 'scope', 'question', 'objective', 'method',
                         'conditions', 'metric.definition', 'metric.comparison', 'reason', 'rationale'))


def field_label(kind, name):
    if name == 'statement':
        return {'thesis': 'Thesis', 'observation': 'Observation', 'interpretation': 'Interpretation'}.get(kind, 'Statement')
    return LABELS.get(name, name.replace('_', ' ').replace('.', ' / ').capitalize())


def document_label(kind, name):
    return field_label(kind, name)
