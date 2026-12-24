"""One reviewed private source maps to omitted manual candidates, never to evidence."""

from dataclasses import dataclass
from hashlib import sha256


from claimbranch.core.canonical import ContractError, bounded_text
from .paper_storage_codec import encode
from .paper_candidates import PaperCandidates
from .playground import BOUND_VERSION
from .tui_project import project_workspace
from .tui_work_recovery import snapshot


def digest(value):
    return sha256(encode({"schema": BOUND_VERSION, "value": value})).hexdigest()


@dataclass(frozen=True)
class Plan:
    key: str
    arguments: tuple
    owner: tuple
    mapping: str
    base: str
    preview: str


def prepare(app, key, *, parent, statement, scope, observation=None, relation=None, reason=""):
    project = app.recovery.project
    state = project.playground
    if not state or app.view["episode"]["status"] != "active":
        raise ContractError("Open an active paper with a private card.")
    episode, ref = app.episode_id, app.ref
    card = next(
        (
            v
            for v in state["cards"]
            if v["id"] == key and (v["episode"], v["ref"]) == (episode, ref)
        ),
        None,
    )
    owner = app.paper.work_owner(episode, ref, parent)
    if not card or app.nodes.get(parent, {}).get("kind") != "claim" or owner[2] not in app.nodes:
        raise ContractError("Select a current parent claim for this draft.")
    bounded_text(statement, "Claim sentence")
    bounded_text(scope, "Claim scope")
    if observation is not None:
        if app.nodes.get(observation, {}).get("kind") != "observation" or relation not in (
            "supports",
            "challenges",
            "qualifies",
        ):
            raise ContractError("Choose an existing observation and a scientific relationship.")
        bounded_text(reason, "Connection rationale")
    elif relation or reason:
        raise ContractError("Choose an observation before describing a connection.")
    links = [e for e in state["links"] if e["source"]["id"] == key]
    arguments = (parent, statement, scope, observation, relation, reason)
    mapping = digest([project.project_id, card, links, list(owner), list(arguments)])
    preview = [
        "Private source · authorship unknown",
        card["title"],
        card["markdown"],
        "Related links · no scientific role",
    ]
    preview.extend(e["target"]["kind"] + " · " + e["target"]["id"] for e in links)
    preview.extend(
        [
            "Work owner · " + owner[2],
            "Parent · " + parent + " · " + app.title(parent),
            "New claim · " + statement,
            "Scope · " + scope,
        ]
    )
    if observation:
        preview.extend(
            [
                observation + " · " + app.title(observation),
                observation + " → " + relation + " → new claim",
                reason,
            ]
        )
    from .tui_presenters import source_signals

    for node in dict.fromkeys((parent, owner[2], observation)):
        if node:
            preview.extend(text for text, _ in source_signals(app.nodes[node]["content"]))
    preview.append("Keep outside selection. No evidence, judgment or manuscript changes.")
    base = sha256(project.with_work(snapshot(app)).payload).hexdigest()
    return Plan(key, arguments, owner, mapping, base, "\n".join(preview))


def _add(work, records):
    work.require_current()
    for row in records:
        if row["id"] in work.records:
            raise ContractError("Candidate identity already used.")
        work.put(row, select_new=False)


def keep(app, plan):
    parent, statement, scope, observation, relation, reason = plan.arguments
    recovery = app.recovery
    project = recovery.project
    state = project.playground
    recovery.store.verify_unchanged()
    before = next((b for b in (state or {}).get("bindings", ()) if b["draft_id"] == plan.key), None)
    if not state:
        raise ContractError("The original private source is unavailable.")
    removed = before and not any(card["id"] == plan.key for card in state["cards"])
    current = (
        plan
        if removed
        else prepare(
            app,
            plan.key,
            parent=parent,
            statement=statement,
            scope=scope,
            observation=observation,
            relation=relation,
            reason=reason,
        )
    )
    if before:
        work = app.paper._candidates.get(plan.owner)
        keys = [key for key in (before["claim"], before["connection"]) if key]
        if (
            not work
            or (app.episode_id, app.ref) != (before["episode"], before["ref"])
            or plan.owner != (before["episode"], before["ref"], before["owner"])
            or plan.owner[2] not in app.nodes
            or before["mapping"] != current.mapping
            or current.mapping != plan.mapping
            or before["history"] != app.history_digest
            or digest([work.records.get(k) for k in keys]) != before["candidates"]
            or any(k in app.review.candidate_inputs.get(plan.owner, {}) for k in keys)
        ):
            raise ContractError(
                "This source already has a different or changed candidate. Review the original work."
            )
        return before["claim"]
    if current != plan:
        raise ContractError("The source or project changed. Compare the draft again.")
    # Construct and validate the whole checkpoint off the live project.
    shadow = project_workspace(project.with_work(snapshot(app)))
    shadow.open_work_key(plan.owner)
    if shadow.review.key != plan.owner:
        raise ContractError("The recorded work owner changed.")
    claim = PaperCandidates.allocate_id()
    role = "main" if parent == app.view["thesis_id"] else "subclaim"
    records = [
        dict(
            id=claim,
            kind="claim",
            body=dict(role=role, parent_ids=[parent], statement=statement, scope=scope),
        )
    ]
    if observation:
        records.append(
            dict(
                id=PaperCandidates.allocate_id(),
                kind="scientific-edge",
                body=dict(
                    source_id=observation, target_id=claim, edge_type=relation, rationale=reason
                ),
            )
        )
    _add(shadow.review.candidates(), records)
    card = next(v for v in state["cards"] if v["id"] == plan.key)
    binding = dict(
        private_origin="unknown",
        draft_id=plan.key,
        episode=app.episode_id,
        ref=app.ref,
        owner=plan.owner[2],
        parent=parent,
        original={k: card[k] for k in ("id", "title", "markdown", "type_id")},
        links=[
            {k: e[k] for k in ("source", "target", "role")}
            for e in state["links"]
            if e["source"]["id"] == plan.key
        ],
        history=app.history_digest,
        mapping=plan.mapping,
        claim=claim,
        connection=records[1]["id"] if observation else None,
        candidates=digest(records),
    )
    state = dict(state, schema=BOUND_VERSION, bindings=[*state.get("bindings", []), binding])
    updated = project.with_work(snapshot(shadow)).with_playground(state)
    recovery._write_checkpoint(updated)
    recovery.previous_input = None
    # Only a successful private write can move focus or expose the candidates.
    app.open_work_key(plan.owner)
    _add(app.review.candidates(), records)
    return claim


def private_origins(app):
    project = getattr(app.recovery, "project", None)
    if project is None:
        return {}
    state = getattr(project, "playground", None) or {}
    return {
        key: b["private_origin"]
        for b in state.get("bindings", ())
        for key in (b["claim"], b["connection"])
        if key
    }
