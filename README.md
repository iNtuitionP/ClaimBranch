# ClaimBranch

<p align="center">
  <img src="docs/assets/claimbranch-banner.svg" alt="ClaimBranch — Evidence stays. Claims branch. The researcher remains the author." width="100%">
</p>

<p align="center">
  <strong>A research workspace for the argument behind your paper.</strong><br>
  Follow claims to evidence. Keep your reason. Pick up where you left off.
</p>

<p align="center">
  <a href="https://github.com/iNtuitionP/ClaimBranch/actions/workflows/docs.yml"><img src="https://img.shields.io/github/actions/workflow/status/iNtuitionP/ClaimBranch/docs.yml?branch=main&style=flat-square&label=checks" alt="GitHub checks"></a>
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.13">
  <img src="https://img.shields.io/badge/status-experimental%20alpha-10B981?style=flat-square" alt="Experimental alpha">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-10B981?style=flat-square" alt="MIT License"></a>
  <a href="https://github.com/iNtuitionP/ClaimBranch/stargazers"><img src="https://img.shields.io/github/stars/iNtuitionP/ClaimBranch?style=flat-square" alt="GitHub stars"></a>
</p>

<p align="center">
  <a href="https://github.com/iNtuitionP/ClaimBranch/releases/tag/v0.1.0-alpha.7">Download alpha</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#your-own-paper">Your own paper</a> ·
  <a href="#what-works-today">Features</a> ·
  <a href="#ai-status">AI status</a> ·
  <a href="docs/README.md">Docs</a> ·
  <a href="https://github.com/iNtuitionP/ClaimBranch/issues">Feedback</a>
</p>

Git remembers which files changed. Experiment trackers remember which run won.
**ClaimBranch helps you remember why you changed your mind.**

Build the paper's argument from its thesis to claims, observations and experiments.
Form your judgment in that context, record your reason once, and return to the
same evidence and unfinished work later.

> **New in alpha.7** — Open a claim with Enter, edit it beside its evidence
> or sketch an idea in the graph. Use F6 for Assistant and press ; then t
> to start a CLI. Review proposed changes in the graph. The manuscript stays
> read-only. You can work offline, save, reopen and restore a backup.

> **Paper migration in alpha.6:** review a summary, inspect records or originals
> on demand, then explicitly register. Keep partial historical records without
> inventing methods, measurements or dates. [Import guide](docs/development/workflow.md#original-ledger-text-preview-v2).
>
> Large-paper operations pass locally at 30–34s against the unchanged 60s target.
> Hosted CI and actual private-paper fidelity are separate checks; see the
> [qualification record](docs/plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#im06-backup-performance-correction-and-qualification).
> The [alpha.5 hosted failure](https://github.com/iNtuitionP/ClaimBranch/releases/tag/v0.1.0-alpha.5) remains recorded.

<p align="center">
  <img src="docs/assets/terminal-preview.svg" alt="Actual synthetic terminal snapshot: thesis, main claims, shared evidence, a run and an unrun experiment plan. AI is off." width="100%">
</p>
<p align="center"><sub>Bundled synthetic example, captured from <code>demo tui --snapshot --ai-off</code>. No real research data.</sub></p>

## Why ClaimBranch?

- **Read the argument.** Follow the thesis through claims to shared evidence and
  experiments, with typed connections and their rationale.
- **Make the judgment once.** Write while interpreting the result; reuse that
  judgment and reason when recording the consequence.
- **Keep inconvenient evidence.** Corrections append history. Another
  interpretation does not make an earlier result disappear.
- **Return without losing the thread.** Notes, judgments, unfinished writing and
  saved history survive a fresh process or a local backup restore.
- **Keep authorship visible.** The AI design preserves proposal origins through
  human edits. A suggestion never becomes evidence or a decision automatically.

**Evidence stays. Claims branch. The researcher remains the author.**

## Quick start

Requires **Python 3.13**, Python's `curses`, working Git at `/usr/bin/git` and a Unix terminal.
The personal workflow uses the Python standard library: no Python packages,
API key, browser, native approval key or model server is needed.

```sh
git clone https://github.com/iNtuitionP/ClaimBranch.git
cd ClaimBranch
python3.13 -m claimbranch doctor
python3.13 -m claimbranch demo tui --ai-off
```

If Python 3.13 is missing, `python3 -m claimbranch doctor` (Mac Python 3.9.6 verified; 3.8 grammar checked)
shows setup guidance before loading the app. On Macs without Command Line Tools,
`/usr/bin/python3` itself may open Apple’s installer prompt; use an installed
Python instead. [Conda/uv setup and prerequisite fixes →](docs/development/workflow.md#personal-terminal-alpha-source)

The demo opens a synthetic paper and keeps work only for the running session.
To see plain output without an interactive terminal:

```sh
python3.13 -m claimbranch demo tui --snapshot --ai-off
```

**macOS is locally verified.** Ubuntu/macOS CI is configured for portable checks.
SSH/tmux, physical IME, unfamiliar-user usability and Windows product support
remain unverified. [Setup and support details →](docs/development/workflow.md#personal-terminal-alpha-source)

## Your own paper

Use an existing local Git paper with a UTF-8 `.tex` source. In the current
checkout, a paper profile can connect through an existing label such as
`\label{sec:argument}` without editing the manuscript:

```sh
python3.13 -m claimbranch project init --profile paper \
  --directory "$HOME/claimbranch-work" --paper-root /path/to/your-paper \
  --manuscript paper.tex --anchor argument --label sec:argument
```

Create the private directory as described below before running init.
[Supported label forms and limits →](docs/development/workflow.md#existing-latex-labels-without-manuscript-edits)
The existing episode profile uses a marked block you add yourself in your editor:

```tex
% claimbranch:start id=anchor
Your paper wording goes here.
% claimbranch:end id=anchor
```

Create a new private work directory **outside every Git repository**:

```sh
mkdir -m 700 "$HOME/claimbranch-work"
python3.13 -m claimbranch project init \
  --directory "$HOME/claimbranch-work" \
  --paper-root /path/to/your-paper \
  --manuscript paper.tex
```

Replace the paper path and filename with your own. Init asks for the title,
working thesis and first unresolved question. Read the preview, then type
`create`. Your project starts with your writing and no fabricated observations.
To resume after quitting:

```sh
python3.13 -m claimbranch project open --directory "$HOME/claimbranch-work"
```

| In the terminal | What it does |
|---|---|
| Arrow keys / `Enter` | Navigate / open a card for editing where available |
| `g` / `d` | Move to All / open the reader |
| `H J K L` / `Esc` in Argument | Pan the map / return to the selected card |
| `,` | Adjust All and card widths |
| `F6` | Switch between Argument and Assistant |
| `p` on a private idea | Prepare a claim candidate for review |
| `r` | Follow a recorded relationship |
| `;t` | Open or return to the LLM terminal. Select a node in either graph, then ask in the same conversation. The enabled hook attaches its `@id` and excerpt on submission. |
| `A` / `D` in a connected graph | Pin / detach the next citation. Press again to follow selection. |
| `; ?` / `?` | Open Actions / show help |
| `Tab` / click | Focus or open Add node, Add branch and Connect |
| `n` / `e` | Edit a saved paper card / write your judgment and reason |
| `Ctrl+N` / `h` | Write a separate note / read origin and revision history |
| `Ctrl+S` / `Esc` in an editor | Review card changes or keep other writing / retain unfinished input |
| `q` | Save personal work and quit |

Start with **Draft a result and source**, then explicitly confirm what you
observed. Add claims and typed relationships with your reason. **Record selected
reasoning personally** reviews the consequence in the same context.
Source references are not opened or scientifically verified automatically.

[Full authoring guide →](docs/development/workflow.md#personal-project-writing-in-the-terminal)
 · [Six tasks to try →](docs/validation/cases/saturation.md#personal-alpha-feedback-tasks)

## Save, back up, return

Close the TUI. Create a new private backup directory outside Git:

```sh
mkdir -m 700 "$HOME/claimbranch-backup"
python3.13 -m claimbranch project backup \
  --directory "$HOME/claimbranch-work" \
  --archive-directory "$HOME/claimbranch-backup"
```

Restore into another new private directory:

```sh
mkdir -m 700 "$HOME/claimbranch-restored"
python3.13 -m claimbranch project restore \
  --directory "$HOME/claimbranch-restored" \
  --archive-directory "$HOME/claimbranch-backup"
python3.13 -m claimbranch project open --directory "$HOME/claimbranch-restored"
```

Backups contain **saved** project history and kept/unfinished writing. They exclude
unsaved input, manuscript files and external experiment artifacts. Personal files
and backups are **unencrypted**; private permissions do not stop another
unrestricted process running as the same user.

[Backup, export and recovery details →](docs/development/workflow.md#personal-project-writing-in-the-terminal)

> **Paper migration:** register prior arguments, review extended records together
> from the graph, and preserve declared AI/unknown origins through save and backup.
> [Formats and limits](docs/development/workflow.md#extended-metadata-registration)

## What works today

| Capability | Current availability |
|---|---|
| Thesis, main/subclaims, shared evidence and typed relationships | Manual personal workspace |
| Foldable thesis/experiment views and validated view return | Included in alpha.4 |
| Direct node titles/content and typed edge editing | Personal paper profile; exact reviewed revisions |
| Result capture, explicit confirmation and append-only correction | Available |
| Exact value tables, condition queries and cell corrections | Opt-in personal paper profile |
| Original Markdown/text ledgers | Current checkout: [preparation, reviewed import and private return](docs/development/workflow.md#original-ledger-text-preview-v2) |
| Original predictions, gate failures and reviewed rule amendments | Opt-in personal paper profile |
| Private critiques, neutral questions and research references | Opt-in personal paper profile; private originals retained |
| Scoped co-reported readings and reporting companions | Opt-in personal paper profile |
| Judgment, reason, notes and unfinished writing | Save and resume |
| Local backup/export and fresh-directory restore | Available |
| Selected canonical Git sharing and private-revision verification | Opt-in paper profile; [explicit preview](docs/development/workflow.md#selected-canonical-git-sharing) |
| Hypothetical impact and graph comparison | Available; creates no evidence |
| AI proposal selection, editing and retained origin | Retained responses and explicitly labeled external imports |
| Provider configuration and exact unsent context preview | Available; sends nothing |
| Live AI requests | Mac Codex release candidate; final live validation pending |
| Automatic manuscript editing, protected acceptance and debt closure | Deferred |

This is a finite experimental alpha, not a validated research product. The default
episode profile retains 8 episodes/runs and 16 observations. An opt-in manual
`project init --profile paper` supports 64 claims, 256 observations/experiments,
512 scientific edges and 32 episodes. Explicit scoped co-report decisions can
retain several readings together; legacy alternative operations keep their bounds.
[Capacity, headroom and conversion →](docs/development/workflow.md#personal-paper-lifecycle-capacity)
The larger profile’s public AI connection remains unavailable.
The current original-ledger checkout has a known combined-workload limit:
430 prior records plus30 anchors fit initial storage, but preparing their first
new reasoning comparison in the original flat format exceeds the8MiB audit-manifest
limit and safely refuses. An [explicit shared-audit repair](docs/development/workflow.md#opt-in-shared-audit-representation)
is available in this checkout. The full synthetic430-record/5,400-cell workload,
30 anchors,40 partial comparisons and one new personal judgment now pass independent
source-runtime save/open/backup/restore within60s per operation on the named local Mac. Actual private-paper
migration, source fidelity and user benefit remain unverified.
[Measured qualification and remaining work →](docs/plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#i05-isolated-connected-qualification)
[Prior-argument import](docs/development/workflow.md#prior-argument-mapping-preview)
now registers an exact-reviewed selection in a fresh project and preserves source
origins/unresolved fields through return. New personally reviewed reasoning keeps
its imported dependencies, known AI influence and unknown authorship through edits
and saved return; foreign sources are not fabricated local AI contributions.
Paper-profile projects can now register several read-only text, figure, table and
caption blocks and inspect their declared claim/result uses. Changing a claim or
result shows affected locations, with source freshness and uncovered passages
explicit. [Register and inspect manuscript locations →](docs/development/workflow.md#registered-manuscript-locations)
[Typed measurements and condition queries →](docs/development/workflow.md#structured-measurements-and-condition-queries)
[Registered protocols and gate amendments →](docs/development/workflow.md#registered-protocols-outcomes-and-gate-amendments)
[Private critiques and questions →](docs/development/workflow.md#private-critiques-and-sourced-questions)
[Scope and limits →](docs/product/releases/validation-prototype.md#55-source-delivery-readiness)

## AI status

**Native terminal.** In the [linked terminal](#in-the-linked-terminal), Claude
Code returned a proposed blind experiment for a cited synthetic claim. We
dismissed it and verified that the saved project was byte-for-byte unchanged.
This check used Claude Code 2.1.356 with Opus 5.5 on macOS.

**Managed requests.** Inspect the request, compare suggestions and record
**your** judgment. AI stays optional and proposal-only.

Alpha.4 includes an experimental **Mac + Codex CLI 0.158.0 + gpt-6-sol**
connection through exact-request review, with AI off by default. Complete live
connected-use qualification remains pending. Other API/model profiles are preview-only.
An actual public-route discussion now returns readable advice and retains it
after reopening. Direct edit and complete connected-use/release checks remain
pending; this is not yet a qualified AI release. The earlier typed-response
failure remains recorded in the execution plan.

Use your existing Codex ChatGPT login, with no API key or copied token:

```sh
mkdir -m 700 "$HOME/claimbranch-provider"
python3.13 -m claimbranch provider configure-codex \
  --directory "$HOME/claimbranch-provider" --model gpt-6-sol
python3.13 -m claimbranch project open \
  --directory "$HOME/claimbranch-work" \
  --provider-directory "$HOME/claimbranch-provider"
```

For a managed request, choose **Cite in local Chat** from `; ?` (or press `; ? A`). Esc returns to the graph. Repeat on another node to add it, or Tab to resume writing.
With the supported personal Codex profile, press **Ctrl+S** in Chat to review
the question and its citations. Enter opens the complete HTTP preview. Read
through End and press Enter to send once. Esc keeps the question. After sending,
continue browsing or writing. **Ctrl+R** in Chat opens this judgment’s replies
with their original citations. Pick a passage to draft a claim, plan or connection. For typed
proposals, choose **Ask AI about this context** from `; ?`. Requests may use your account allowance; service retention is not verified.
The response is a proposal: choose items, compare, edit and record your own reason.
Without a provider profile, manual work and saved AI origins remain available.
There is no automatic retry, fallback, background request or manuscript write.

### In the linked terminal

With optional `pyte==0.8.2` installed in the
Python environment running ClaimBranch, press **;** then **t** for the CLI
beside **All**. **F6** switches between Argument and Assistant. Click All to
navigate while the CLI stays visible. Choose an installed **Claude Code**,
**Codex** or **Gemini CLI** and use its usual login or API credentials. Review
the session hook when prompted (`/hooks` in Codex). Move
from a claim to an experiment on the left: your next submitted question on
the right cites that experiment when the hook is active. Press **A** in All to
pin or release a record, **D** to detach or resume following. Following a
private draft supplies no citation.
[Terminal workflow](docs/development/workflow.md#personal-project-writing-in-the-terminal)

The current checkout also offers **Discuss this argument with AI** in `; ?` actions:
write a question, choose context and inspect the exact request. This candidate
path reads plain-text advice without converting the answer into graph items.
Its answer reader offers explicit passage-to-claim/plan/connection drafts; a
separate **Prepare a small edit with AI** action takes a bounded instruction.
Selected candidates can be recorded with your original reason; their AI source,
human edits and unfinished explanation survive local restart and backup restore.
Owned terminal/save/return checks and one actual discussion reply pass. Actual
service validation of direct edit requests and complete connected-use validation
remain pending.

[Supported setup and current verification →](docs/development/workflow.md#mac-codex-connection-release-candidate)
[Discussion controls and limits →](docs/development/workflow.md#contextual-discussion-candidate)
[Review or import an existing AI response →](docs/development/workflow.md#importing-an-external-typed-ai-response)

## Help shape it

Try the [feedback tasks](docs/validation/cases/saturation.md#personal-alpha-feedback-tasks)
with disposable work, then [open an issue](https://github.com/iNtuitionP/ClaimBranch/issues).
Tell us your task, what happened, and where you lost the argument, your reason
or your writing. Include your OS, Python version and visible error.
Keep research files, backups and credentials private.

If preserving the reasoning behind a paper matters to you, star the repository
and follow its development. Concrete feedback improves the next version.

For contributors:

```sh
python3.13 scripts/verify.py --scope alpha --scope harness --temp-root /private/tmp
```

On Linux, use an existing temporary directory outside Git such as `/tmp`.
Read [the contributor workflow](docs/development/workflow.md) and
[AGENTS.md](AGENTS.md) before changing behavior.

## Documentation

| Path | Contents |
| --- | --- |
| `claimbranch/` | Application and domain code, bundled runtime resources |
| `tests/` | Automated checks and synthetic fixtures |
| `schemas/` | Versioned contracts and checked generated schemas |
| `scripts/` | Validation, schema generation and source packaging tools |
| `docs/` | Product philosophy, ADRs, designs, validation and execution plans |
| `.github/` | CI workflows |
| `.agents/`, `.codex/` | Shared contributor skills and hooks |

Local build output and machine-specific settings stay outside source control.
See [repository layout and local artifacts](docs/development/workflow.md#repository-layout-and-local-artifacts)
for placement and ignore rules.

- [Documentation map](docs/README.md) — canonical sources and reading paths.
- [Product philosophy](docs/product/product-spec.md#1-product-definition) — the
  researcher outcome behind graphs, provenance and understanding.
- [Product contracts](docs/product/product-spec.md) — intended behavior beyond this alpha.
- [Architecture decisions](docs/architecture/decisions/README.md) — boundaries and rationale.
- [Implementation plan](docs/plans/active/2026-08-04-claimbranch-v1-and-gpu-systems.md#alpha-feedback-and-publication-sequence)
  — verified progress and remaining work.

## License

Released under the [MIT License](LICENSE).
