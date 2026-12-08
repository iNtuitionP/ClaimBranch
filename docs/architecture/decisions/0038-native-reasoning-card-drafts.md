---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-07
canonical_for: native claim and interpretation draft intake and retention
---

# ADR 0038. Keep native reasoning-card proposals as drafts

## Context

A researcher discussing an observation or claim in the linked terminal can
ask for one reasoning card. The card can represent a new line of thought
before the researcher chooses where it fits in the paper.

## Decision drivers

- Let exploratory writing begin without a fabricated scientific relationship.
- Make the original proposal and the researcher's revisions visible after return.
- Keep the personal archive, replay and manual editor usable with AI off.

## Options considered

- Record the proposed card immediately. This would combine exploratory
  writing with the decision to adopt it into the paper.
- Keep an editable claim or interpretation in the existing argument draft
  workspace. Saving the draft preserves the prior scientific state.

## Decision

Accept a typed claim or interpretation proposal from one cited native turn.
Check typed links against the cited branch and revision. A card may be unlinked.
The graph shows the exact statement, claim level and scope where present, and
typed relationships before the researcher edits, keeps or dismisses it.
Save on the original work owner. Keep source and all revisions in the same
private checkpoint as the draft. The researcher can connect the unlinked
card later while retaining its ID and original source.

Use native amendment lineage v5 for claims and interpretations. The existing
v4 experiment lineage still binds its original tests relationship to the
cited claim. Restore checks the citation and original links by replay.

## Consequences

The researcher can keep several proposed lines of thought before reviewing
science. A kept draft retains AI influence when the researcher rewrites it.
Scientific selection, judgment and impact review still use the existing
personal workflow. Evidence and manuscript storage are read-only on this path.

## Validation

Save a Korean claim draft after editing its text, reopen the project and
connect the draft to the thesis. Save an interpretation of an existing
observation from another cited turn and inspect its `interprets` link.
Check source readback, refusal for an unknown link, repeat delivery and
private backup. See the [active plan](../../plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#implementation-goals).

## Supersession

Extends [ADR 0034](0034-native-terminal-graph-proposals.md) to claim and
interpretation drafts.
