---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-07
---

# ADR 0036: Preserve a removed reasoning card's writing and history

## Context

A researcher can revise a paper by taking a claim or interpretation out
of one branch, then reconnecting an existing observation elsewhere. The
removed card may own notes, judgments and unfinished forms.

## Decision drivers

Keep branch changes replayable, preserve existing node identities and
retain the context of prior writing. Make the removal and its consequences
visible in the same review.

## Options considered

A display filter could hide a card while its links still affect the paper.
Removing a branch record and retaining its exact earlier state lets the
researcher compare both versions of the argument.

## Decision

Record the removal of a claim, interpretation or unrun plan in the active
branch. Record removed incident edges and affected status judgments with
the card. The earlier record and its owned writing appear in Removed nodes.
Its identifier remains reserved. Shared observations and completed runs
remain in the evidence ledger.

Dependent claims and plans with mandatory targets can be reassigned before
the removal. Treat registered protocols and co-reported readings as
research dependencies that require their own review. Branch views omit
manuscript and critique links to a removed claim. The earlier associations
remain inspectable from history.

The researcher can create a new scientific edge by reviewing its endpoints,
type and reason. The edge has a fresh identity. Both endpoint identities
carry forward.

## Consequences

Archived writing remains tied to its earlier owner upon reopen and backup
restore. Selecting a surviving node uses an active judgment context.
The recorded reason belongs to the branch change and remains subject to
the product's separate understanding and manuscript review.

## Validation

Remove a claim with a shared observation, a manuscript link and Korean
notes in a personal paper. Compare the earlier replay, current graph and
canonical exports. Reopen the private checkpoint and inspect retained
writing, then connect the same observation to a surviving claim. Repeat
the removal in an alternative and verify main's argument is unchanged.

## Supersession

Extends [ADR 0035](0035-retain-disconnected-argument-history.md) with
recorded reasoning-card removal and creation of a new reviewed connection.
