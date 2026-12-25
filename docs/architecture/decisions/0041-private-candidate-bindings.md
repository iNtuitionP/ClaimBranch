---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-24
canonical_for: retained private source and candidate identity on explicit promotion
---

# ADR 0041. Bind private sources to claim candidates

## Context

A personal idea may be edited or removed after it inspires a candidate.
A retry after interrupted acknowledgement needs to distinguish an existing
candidate from a second request to record the same thought.

## Decision drivers

Preserve the private source, retain known attribution, keep explicit scientific
choices separate and support exact offline recovery.

## Options considered

A session map loses retry identity on restart. A content-derived candidate ID
alone cannot preserve the original source or detect deletion of the candidate.
A private receipt beside the source and candidate survives both changes.

## Decision

Project work v31 wraps a supported personal base project with Playground v2.
Use the existing private frame family. Keep older projects in their original
format until the first promotion. Add a bounded append-only list of bindings
with the draft identity, original text and typed links, context, chosen owner,
history digest, candidate identities and comparison digests. Save these
together with ordinary omitted candidates. A retry resolves the same unchanged
mapping or reports a conflict. Removing a card keeps its prior binding.

The researcher explicitly writes or confirms the claim sentence and scope.
Linking an observation requires a separate choice of relation and rationale.
A private link conveys no scientific decision. A private note has unverified
authorship. Native AI proposals retain their existing lineage and separate
review. Imported and recorded sources keep their existing influence checks.

## Consequences

The binding is private and is excluded from scientific sharing. Backups
preserve it. A changed input needs a new review. Private undo cannot withdraw
a scientific decision or erase a prior binding. A previous reader refuses
the new schema.

## Validation

Compare a v30 project before preview with the unchanged project after cancel.
Reopen after saving, retry, edit either side, and check exact private restore.
Verify that neither candidate is automatically selected.

## Supersession

Extends [ADR 0040](0040-private-playground-templates.md). The native proposal
contract in [ADR 0038](0038-native-reasoning-card-drafts.md) remains in force.
