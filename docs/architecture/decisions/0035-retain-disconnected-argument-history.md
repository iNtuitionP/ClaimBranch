---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-07
---

# ADR 0035: Retain disconnected argument history

## Context

Researchers need to remove a relationship from a reasoning branch while
continuing to use its endpoint records. In particular, an observation can
lose one use and remain available to every other claim and branch.

## Decision drivers

Preserve shared evidence, stable record identity, explicit researcher
review and replay of both argument revisions.

## Options considered

A view filter could hide a connection temporarily, with the original
reasoning still active. A branch operation can change active reasoning
and preserve the earlier connection in the project history.

## Decision

Record a branch-scoped disconnection after review of the exact scientific
edge and its rationale. The branch retains the original edge and any claim
status whose basis included it. The status returns to an open question if
its explicit basis is removed. Endpoint records remain available.
Other branches and the evidence ledger keep their previous state.
Original identifiers remain reserved. A new scientific edge can reuse
either endpoint as a reference.

The first operation covers independently recorded scientific edges.
Projected relationships follow their owner. For example, editing an unrun
plan's required claim changes its `tests` link. Co-reported readings keep
their existing joint review.

## Consequences

Current scientific exports follow the active graph. The earlier operation
prefix still produces the earlier graph. The private history shows the
original link, the reason for discontinuing it and the affected status.
The operation uses the [versioned command](../../../schemas/research-command-v21.json).

## Validation

Remove one observation-to-claim edge in an alternative. Compare main,
alternative and the earlier history prefix. Reopen from the personal
checkpoint and compare the shared observation and both export scopes.
Verify that a stale or cancelled comparison leaves the prior graph.

## Supersession

Extends the graph workflow in [ADR 0011](0011-paper-argument-graph-workspace.md).
The evidence and reasoning boundary in [ADR 0001](0001-evidence-and-reasoning.md)
continues to apply.
