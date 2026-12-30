---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-30
canonical_for: combining review and private checkpointing for inline plan addition
---

# ADR 0044. Review and add a plan in its graph card

## Context

A researcher reviewing one proposed test already has its editable fields
and its claim in view. Navigating to a list of selected drafts to schedule
that test makes the scope of the action ambiguous.

## Decision drivers

The researcher must see what will be connected and retain control over
what becomes recorded. A private draft can survive a failed addition.

## Options considered

Keeping separate screens obscures the selected plan. Appending a pending
proposal directly would bypass the saved lineage check. One explicit
action can instead coordinate both existing operations.

## Decision

For a personal native experiment plan, the editable card can serve as
the comparison. Show the proposed tests link, actual target, content,
changes from the AI original and the effect before enabling addition.
Bind activation to that proposal and comparison. Only explicit **Add to
graph** authorizes saving those values privately and then recording that
same saved plan. Verify the checkpointed lineage before recording. Saving
a draft by itself never authorizes the second step.

## Consequences

The two writes can fail independently. Keep edits on definite private
save failure. Report a saved draft if recording was refused. Block further
writes after an uncertain outcome until reopening establishes which
state survived. No automatic retry. Drawing a proposal never grants the
CLI access to it as a recorded node.

## Validation

Exercise changed citations, reflow, double activation, sibling drafts and
both write failures. Verify offline recovery in the
[inline plan checks](../../plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#inline-assistant-plan-and-proposed-tests-arrow).

## Supersession

Extends [ADR 0034](0034-native-terminal-graph-proposals.md) and
[ADR 0043](0043-add-one-plan.md). The saved-plan command and its
scientific authority are unchanged.
