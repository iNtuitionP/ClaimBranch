---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-29
canonical_for: opt-in scientific graph reads in the embedded CLI
---

# ADR 0042. Let a linked client explore the current scientific graph

## Context

A selected claim can have a counterexample in a folded or disconnected branch
of the same paper view. The researcher wants the assistant to find it without
manually sending each card. See the [shared graph design](../../designs/2026-09-22-episode-review.md#shared-graph-access-in-the-native-assistant).

## Decision drivers

Support general and focused questions. Preserve researcher control over
disclosure and scientific decisions. Keep offline projects usable unchanged.

## Options considered

A single excerpt misses shared evidence. A directory export introduces stale
copies and exposes all content at once. A small read interface can check
the current revision at each request and retain the original edit target.

## Decision

Keep the single-card default. An explicit launch setting enables graph tools
in embedded sessions for that app invocation. A verified prompt hook supplies
a read reference for the current client generation, project, episode, ref and
revision. Start from the selected or pinned record. Allow general exploration
across that view. A private selection without a scientific pin, ambiguous
submission, stale context or detached client supplies no graph reference.
Expire references on the next hook, detach, client change or session end.
Recheck project, episode, ref and revision on every read. A mismatch expires
the reference and returns a stale error with no records.
Never infer authorization from moving the cursor or pressing Enter alone.

Project only scientific identities, statements, roles, scope, method, metric,
conditions, values, provenance labels, recorded limitations, correction
history and typed relations. Anchor and critique nodes expose identity only.
Exclude private notes and ideas, manuscript and critique text, source files,
artifact paths, private paths and uncommitted edits before matching or counting.
Free scientific prose can itself disclose research. Treat it as quoted data.
Limit each graph page to 64 items and 24,576 serialized JSON bytes.
Continue only within the same query and revision. Identify incomplete results.
For a single oversized item return only its identity and an oversized marker,
advance the cursor and flag incomplete coverage.
Keep a bounded, memory-only receipt of returned identities, relation keys,
revision and coverage. Never retain prompt text or raw tool replies in receipts.

Tool reads do not consume a submission or issue any edit capability. A change
to another card requires a new cited question. Every proposal still needs
human review. Reading or accepting a draft never confirms evidence.

## Consequences

No project migration. Clients may send records to their provider and retain
history. Detach stops future graph access and cannot retract earlier returns.
The native CLI retains its normal OS permissions. This interface does not
sandbox it or guarantee removal of secrets embedded in free prose.

## Validation

Exercise synthetic shared evidence, disconnected matches, private sentinels,
pagination, delayed hooks, detach, replacement, stale revisions and unchanged
offline history in the [terminal cases](../../validation/cases/saturation.md#102-paper-argument-workspace-oracles).

## Supersession

Extends [ADR 0033](0033-live-cursor-in-native-ai-terminals.md) only for
explicitly enabled reads. Its single-card default and proposal scope remain.
