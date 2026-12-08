---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-12-07
---

# ADR 0034: Review native CLI edit proposals in the graph

## Context

The researcher uses a linked Claude Code or Codex terminal to discuss a
paper. A request to create an experiment should reach the graph as a draft
proposal associated with the claim cited when the question was sent.

## Decision drivers

Preserve the question target across navigation, retain provenance and make
the researcher's review the only path to saved graph changes. Use the
personal workspace's existing checkpoint and let authors work with AI off.

## Options considered

A private file inbox could retain proposals independently of when the
graph reads them. The session socket already has an owner and a bounded
lifetime. It lets a CLI ask the active graph for a receipt immediately.

## Decision

Extend the existing session socket to receive bounded typed proposals.
The graph binds a turn to the verified claim citation and the active native
client generation. The picker preview reads context. A turn may propose
an unrun experiment referencing its bound claim. The graph derives the
claim link and displays the proposed result with its original target.
The linked CLI and its tools run under the same local account as the hook.
The turn identifies the citation obtained by the hook. Save authority begins
with the researcher's review in the graph.

The proposal endpoint queues items for review. The researcher edits,
saves or dismisses them from the graph. Save records the original proposal,
cited revision, human edits and stable proposal identity in the same
personal checkpoint as the draft. Accepted evidence and its authority
remain governed by [ADR 0001](0001-evidence-and-reasoning.md) and
[ADR 0003](0003-ai-proposals.md).

## Consequences

The native CLI retains ownership of model choice, account, tool access and
conversation. ClaimBranch installs session skill instructions and uses a
lightweight local helper. Revoking a client generation stops new proposal
requests from the prior client. The responsible graph session retains
received proposals for their original owner until it closes. Saved drafts
can be opened through personal recovery.

## Validation

In the native terminal, ask about claim A, select B and compare the proposal
at A. Reopen after an uncertain save and inspect one draft, its link and
its source. Exercise a partial frame and a replaced client with the graph
still open. Follow the
[linked-terminal plan](../../plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#architecture-sketch-for-the-linked-terminal)
for current implementation evidence.

## Supersession

Extends [ADR 0033](0033-live-cursor-in-native-ai-terminals.md) with scoped
proposal intake for the graph. ADR 0033 continues to govern the citation
projection and outbound boundary.
