---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-07
canonical_for: review and private retention of native link and removal proposals
---

# ADR 0037. Review native proposals for recorded connections and removals

## Context

Researchers can ask a linked CLI to suggest a different use of a result or
remove a redundant connection or interpretation. Recording those changes
affects the current argument, whereas keeping a proposed experiment creates
an unrun draft under [ADR 0034](0034-native-terminal-graph-proposals.md).

## Decision drivers

- Preserve the researcher's control over the recorded argument.
- Keep review tied to the original cited branch after navigation.
- Reuse the checked personal operations and retain original reasoning.

## Options considered

- Save each proposal as a draft. Removal requests would still need a
  separate impact review and a new draft representation.
- Compare a typed change in the graph using its existing recording path.
  This provides impact review and separate human confirmation.

## Decision

Accept one typed link or removal proposal per cited turn. A proposed link
must include the cited card. A proposed removal must name the cited reasoning
card or a scientific connection incident to it. At intake validate the original
request against the graph at the cited revision. The researcher can edit the
proposal, write a separate reason and compare the impact on the original
branch. Record a change only after typed `record` confirmation of a current
comparison. Use the retained-history operations in
[ADR 0036](0036-recorded-node-removal-and-reconnection.md).

Keep the original citation, typed request, native client label, reviewed change
and human reason in the private argument history. On reopen, check the
citation against the original history prefix. A selected sharing projection
reports AI and human contribution to an added link. The private citation and
native request stay in the private history.

## Consequences

The graph owns confirmation and remains available with AI disabled. After a
removal, original reasoning can be inspected beside the current graph. Shared
observations and the read-only manuscript retain their identities and content.
A CLI label records the connected session source within the personal workspace.
It carries the same personal authority as the rest of the checkpoint.

## Validation

Exercise a synthetic cited observation, an added link with edited rationale,
link removal, and reasoning-node removal. Compare the saved citation to the
original revision. Check alternate targeting, shared evidence, selected
sharing and restored private history.

## Supersession

Extends the proposal channel in
[ADR 0034](0034-native-terminal-graph-proposals.md) to these recorded changes.
