"""A read-only comparison for one pending native experiment plan."""

from dataclasses import dataclass

from claimbranch.core.canonical import ContractError, canonical_bytes

from .native_graph_proposals import NativePlan, citation_record
from .tui_retention import personal


@dataclass(frozen=True)
class PlanInspection:
    proposal: NativePlan
    record: bytes
    statement: str
    link: tuple[str, str, str]
    revision: str
    heads: tuple
    watermark: int


def inspect_plan(app, proposal, record):
    """Check the cited claim, independently of selection and episode review."""
    if not personal(app) or not isinstance(proposal, NativePlan):
        raise ContractError('A personal Assistant plan is required.')
    episode, ref, target = proposal.owner
    history = app.paper.history
    if (
        episode != app.episode_id
        or ref != 'main'
        or app.ref != ref
        or app.view['episode']['status'] != 'active'
    ):
        raise ContractError('Return to the original active episode on main.')
    if (
        'alternative' in dict(history.heads)
        or proposal.id in app.nodes
        or proposal.id in history.native_plans
    ):
        raise ContractError('Check branches and recorded plans before adding.')
    view = app.paper.service.query(ref, episode_id=episode)
    citation = proposal.target
    current = citation_record(view, target)
    if (
        not current
        or current['kind'] != 'claim'
        or {**current, 'revision': citation['revision']} != citation
    ):
        raise ContractError('The cited claim changed or is unavailable. Request a fresh plan.')
    if (
        record['id'] != proposal.id
        or record['kind'] != 'experiment-plan'
        or record['body'].get('status') != 'planned'
    ):
        raise ContractError('Only the proposed unrun plan can be added.')
    proposal.check_review(view, record)
    projection = app.paper.service.project_draft(ref, [record], episode_id=episode)
    links = [
        (r['source_id'], r['type'], r['target_id'])
        for r in projection['graph']['relations']
        if r['draft']
    ]
    if links != [(proposal.id, 'tests', target)]:
        raise ContractError('The proposed connection changed. Check the cited claim.')
    return PlanInspection(
        proposal,
        canonical_bytes(record),
        current['fields']['statement'],
        links[0],
        view['digest'],
        tuple(history.heads),
        history.watermark,
    )


def finish_plan(terminal, inspection, record, *, add):
    """Recheck the displayed values before writing, and the saved lineage before recording."""
    from claimbranch.core.canonical import decode, digest

    from .native_graph_proposals import checkpoint_native_draft
    from .personal_research import PersonalResearch

    app = terminal.app
    proposal = inspection.proposal
    with app.paper._lock:
        if inspect_plan(app, proposal, record) != inspection:
            raise ContractError('The plan or claim changed. Review the current proposal again.')
        basis = proposal.id, inspection.revision, digest(record)
        checkpoint_native_draft(terminal, proposal, record, basis)
        if add:
            service = PersonalResearch(app)
            preview = service.prepare('plan', item_id=proposal.id)
            if preview.display['plan'] != decode(inspection.record) or preview.history.native_plans[
                proposal.id
            ] != decode(proposal.lineage().revise(record).payload):
                raise ContractError('Saved values changed. Inspect the private draft.')
            service.commit(preview)
