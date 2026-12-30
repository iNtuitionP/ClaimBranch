---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-29
canonical_for: personal recording of one saved native experiment plan
---

# ADR 0043. Add one reviewed plan without deciding the episode

## Context

A researcher can want to test a claim before forming an interpretation.
Requiring a conclusion to schedule a test invites invented reasoning.

## Decision drivers

Preserve one reasoning decision per episode, distinguish a plan from a
result, and let the researcher inspect the original citation after restart.

## Options considered

Keeping only the episode review path ties scheduling to judgment. A second
private graph would fragment history. A dedicated operation lets the same
graph show planned work while keeping evidence and judgments separate.

## Decision

Extend [native proposal review](0034-native-terminal-graph-proposals.md).
Only a researcher reviewing a saved native plan on active main can choose
**Add plan**. A v22 command carries one v4 lineage, including the original
citation and saved revisions. Validate its source against the cited history
prefix, require the same current claim and preserve the proposal ID. Derive
one `tests` relation from the plan. The command has no evidence, decision,
explanation or manuscript authority. [AI proposal limits](0003-ai-proposals.md)
continue to apply when the researcher later uses this plan in reasoning.

## Consequences

The personal checkpoint records the addition and consumes that draft
together. Earlier histories remain readable. Older readers must refuse
the new command. Projects with a recorded plan use paper work v34 and
project work v33, retaining optional private writing and playground data
in that project envelope. A failed or ambiguous save must be resolved against
durable state before attempting another addition.

## Validation

Replay a plan before and after a judgment, check the unchanged decision
allowance and inspect the original suggestion offline. Reject duplicates,
changed targets and incomplete reviews. See the
[acceptance cases](../../validation/cases/saturation.md).

## Supersession

Extends [ADR 0034](0034-native-terminal-graph-proposals.md). Private save
and the existing selected episode review remain available.
