---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-08
canonical_for: native record revision scope, comparison and private writing recovery
---

# ADR 0039. Revise the cited record through graph review

## Context

A linked CLI can suggest how to revise a claim or its use of a measurement.
The researcher needs to see the prior version, choose the change and retain
enough history to explain that decision after returning to the project.

## Decision drivers

- Preserve record identity, scientific meaning and evidence ownership.
- Bind a proposal to the original graph and keep its review on that branch.
- Make ordinary unfinished card writing recoverable without restoring approval.

## Options considered

- Replace an entire graph record from model output. This asks the model to
  reproduce fields it may never have seen and risks losing existing context.
- Send a typed field patch for one existing identity. The graph provides
  the current values and prepares the comparison for the researcher.

## Decision

The CLI can suggest a typed patch for the cited node or one independently
recorded scientific connection incident to it. Node edits preserve kind.
Connection edits preserve identity and continue to include the cited card.
Changes to observations and completed experiments on this path are display
titles only. Measured values and experiment history use their existing
procedures. Protected co-reported reasoning and registered protocols retain
their own amendment procedures.

Compare before and after on the cited branch, including registered manuscript
references reached by the change. Record the reviewed patch and a separate
human reason only after exact typed confirmation. Store the original request,
citation and previous version in private history. Check the original citation
and patch against their source when reopening a checkpoint. When a later
scientific merge selects a changed record, carry its retained revision and
connection provenance. Standalone titles and removals stay on their original
branch because they are outside the scientific merge selection.

Save ordinary same-identity manual editor fields against their original
history prefix in the private checkpoint. Reopen in the editor. Require a
fresh comparison and confirmation before recording. A successful write
consumes those editor fields in the same checkpoint as the revision.

## Consequences

AI influence remains visible after the researcher changes the suggested text
and on later reviews of affected reasoning. Sharing includes contribution
labels through the selected projection. Raw native requests and private
editor buffers stay in the personal workspace. Graph authoring continues
with AI off.

## Validation

From a synthetic paper, revise a cited claim and a connection on an
alternative while browsing main. Reopen, inspect both versions and verify
that shared evidence and the manuscript are unchanged. Start a manual card
edit, quit, reopen and compare it before recording. Check private backup
and merged selection provenance.

## Supersession

Extends [ADR 0037](0037-native-proposals-for-recorded-connections-and-removals.md)
with typed revisions of existing records.
