# ClaimBranch documentation map

This is the required starting point for repository knowledge. It maps a
question to its canonical source and makes draft, current, historical, and
in-progress material visibly different.

## Fast reading paths

- Product or UX work: [product map](product/README.md) ->
  [product specification](product/product-spec.md) -> relevant
  [validation case](validation/README.md); use the
  [UI/UX harness](development/uiux-harness.md) for design exploration and review.
- Current scope and sequencing: [active execution plans](plans/active/README.md)
  -> [integrated terminal, graph and UX plan](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#integrated-terminal-graph-and-ux-plan)
  within [G7 first-use feedback and repair](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#g7-first-use-feedback-and-repair).
  Current UI feedback is scoped by the
  [responsive terminal reading plan](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#responsive-terminal-reading-implementation-plan):
  Herdr trackpad input, available-width graphs, content-bearing cards, readable
  structured details and concise contextual help; local implementation and remaining
  host observations are recorded separately.
  The owner-requested UX/authoring implementation is recorded in the
  [foldable two-entry graph plan](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#foldable-two-entry-graph-implementation-plan):
  thesis and experiment/result entry, content-first titles and direct TUI edits.
  The [per-issue paper migration plan](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#real-paper-migration-implementation-plan)
  owns the 2026-10-13 next-version import/capacity/revision planning and confirmed
  personal import/sharing choices under ADR 0023.
  The [original-ledger implementation plan](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#original-ledger-migration-implementation-plan)
  defines five next outcomes for original text sources, one-pass table import,
  proportional origin review/retention and label-based manuscript connections.
  The [Markdown migration follow-up assessment](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#markdown-migration-follow-up-assessment)
  checks the later A–D source/origin/table/LaTeX reports, including corrected
  assumptions and dependencies; the actual private import remains unrun.
  The [actual-paper import usability plan](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#actual-paper-import-usability-implementation-plan)
  tracks six follow-up outcomes, starting with usable exact registration;
  [precise source comparison](development/workflow.md#precise-source-comparison-and-markdown-sections)
  documents opt-in numeric/line normalization and Markdown sections;
  [partial historical records](development/workflow.md#low-burden-historical-records-v4)
  covers checked bookkeeping defaults, honest missing fields and original identities;
  [completed-work history](development/workflow.md#completed-experiments-and-explicit-replacement-history)
  connects historical protocols and explicit result replacements;
  observation status changes stay separate;
  [iteration and metadata review](development/workflow.md#iterating-preparation-and-metadata-review)
  covers overwrite/save-as/cancel, summary/details, same-batch critique links and
  exact lexical-warning acknowledgements.
  The [alpha.5 actual dry-run assessment](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#alpha5-actual-dry-run-feedback-assessment)
  tracks A–G/#18–#24, including the blocking registration-review burden;
  reported seed validation is distinct from registration and source fidelity.
  For the requested next LLM capability, read the
  [optional AI follow-up proposal](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#optional-ai-follow-up-implementation-plan);
  it preserves the completed manual alpha and separates portable preparation
  from live scope/deployment decisions.
  The [current L04 contextual assistance order](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#l04-contextual-assistance-implementation-order)
  plans readable discussion, small explicit graph edits and connected return
  inside that same remaining outcome.
  The [GitHub manual own-project release order](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#github-manual-release-implementation-order)
  retains the completed first-alpha implementation sequence.
  The [selected key-free personal-workspace boundary](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#key-free-personal-workspace-alternative)
  prioritizes implementation, early feedback and correction before the protected
  product's native work.
  The [paper-graph amendment](plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#paper-graph-and-usable-delivery-amendment)
  retains the broader product direction.
- Domain or architecture work: [target architecture](../ARCHITECTURE.md) ->
  [architecture status](architecture/README.md) ->
  [draft domain design](designs/2026-08-03-domain-model.md) -> relevant ADR.
- Substantial unresolved change: [design proposal rules](designs/README.md) ->
  [active execution plans](plans/active/README.md) after a direction is chosen.
- Contributor workflow: [development map](development/README.md) ->
  [repository checks](development/workflow.md).
- Documentation work: [documentation policy](_meta/documentation-policy.md) ->
  [templates](_meta/templates/README.md) -> [ExecPlan policy](PLANS.md) when
  applicable.

## Canonical catalog

| Area | Source | Owns |
|---|---|---|
| Product | [Product map](product/README.md) | Product contracts and candidate release scopes |
| Product | [Product specification](product/product-spec.md) | Intended behavior and boundaries |
| Architecture | [Target architecture](../ARCHITECTURE.md) | Draft pre-implementation boundaries and quality constraints |
| Architecture | [Architecture documents](architecture/README.md) | Accepted constraints and decision history |
| Validation | [Validation map](validation/README.md) | End-to-end observable acceptance |
| Designs | [Design proposal index](designs/README.md) | Substantial approaches that are not current truth |
| Plans | [Execution plan index](plans/README.md) | Multi-session execution state and history |
| Development | [Development map](development/README.md) | Contributor procedures and their canonical sources |
| Development | [Repository checks](development/workflow.md) | Durable repository commands and enforcement limits |
| Governance | [Documentation policy](_meta/documentation-policy.md) | Document authority, lifecycle, and update rules |
| Governance | [ExecPlan policy](PLANS.md) | When and how durable plans are maintained |
| Evidence | [Reference index](references/README.md) | External research and its applicability |

The linked document's front matter is the status source of truth. Status words
are scoped by document kind: `draft` or `proposed` is not
implemented truth; `accepted` on an ADR records a decision; `active` on a plan
means work is still in progress. The full lifecycle is defined in the
[documentation policy](_meta/documentation-policy.md).

## Repository status

See the [root README](../README.md) for implementation status. Add generated
reference, user documentation, a changelog, or runbooks when the first real
artifact needs them, not to complete a preconceived folder tree.

The root README uses a [repository banner](assets/claimbranch-banner.svg) and
a [frame from the argument walkthrough](assets/argument-workspace.png).
The [six demos](https://intuitionp.github.io/ClaimBranch/) use a synthetic paper
in the personal workspace. The bundled offline example is a different paper.

## Rules that keep the map trustworthy

- One fact has one canonical home; other documents summarize and link.
- Living truth is updated in place; Git preserves its old revisions.
- Decisions use ADRs, unresolved substantial approaches use design documents,
  and execution progress uses ExecPlans.
- Every state-bearing document declares its kind, status, owners, and review
  date in front matter.
- Every document is linked from its nearest index and transitively from this
  map.
- `python scripts/check_docs.py` must pass before documentation work is complete.

Codex reads the root `AGENTS.md`; Claude Code imports the same source through
`CLAUDE.md`. Documentation-scoped rules live in `docs/AGENTS.md` and are also
imported by `docs/CLAUDE.md` when Claude enters this tree.
