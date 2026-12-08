---
kind: adr
status: accepted
owners: maintainers
last_reviewed: 2026-11-23
---

# ADR 0033: Cite the graph cursor in a user-operated AI terminal

## Context

The owner clarified that A should open a native terminal beside the graph and
that the current cursor should supply context there. Researchers bring their
own CLI account and may use API or subscription credentials.

## Decision drivers

A researcher can compare successive records in one conversation, see which
node is selected and retain control of submission. Accepted evidence, academic
judgment and account credentials have distinct owners.

## Options considered

The managed multi-citation composer offers an exact outbound review. A
clipboard excerpt works with many programs but needs a manual transfer. Sending
keystrokes on navigation could type research text into an authentication dialog
or unrelated shell. Native per-prompt hooks bind context at submission.

## Decision

Use a fresh local working directory, a private session socket and a right-hand
terminal when the host supports splitting. Only the operator starts a CLI. Each
enabled native prompt hook asks the originating graph for its current recorded
node at the user's submission. The external card excerpt has an explicit field
allowlist for claims, observations, runs, plans and interpretations. It includes
project, episode, ref, revision, node identity, scientific text and available
source signals. Ordinary imported scientific cards retain their provenance.
Manuscript anchors and critique nodes supply their ID and kind only.
Private critique text, manuscript passages, notes, raw ledgers, artifact references
and unrecorded editor buffers are outside this projection. Sensitive or oversized
excerpts are withheld. No cursor movement submits a model request.

## Consequences

A native client controls its account, model, tools, usage and history. Its user
may need to trust the working directory and session hook. The graph distinguishes
a pending hook from an observed request. Earlier submitted citations may remain
in the CLI conversation. The separate managed provider retains its exact HTTP
review under [ADR 0019](0019-reviewed-codex-http-relay.md). The external terminal
has no ClaimBranch write or adoption operation.

## Validation

Exercise two selected nodes in one conversation. Verify the later turn carries
the new identity and revision, ordinary navigation makes no submission, a
missing or withheld selection has no earlier fallback, and closing the graph
disconnects its socket. Exercise installed native hook discovery separately
from CLI doubles and paid service use. Provider hook contracts: [Claude Code](https://code.claude.com/docs/en/hooks#userpromptsubmit), [Codex](https://developers.openai.com/codex/hooks) and [Gemini CLI](https://geminicli.com/docs/hooks/reference/).

## Supersession

None.
