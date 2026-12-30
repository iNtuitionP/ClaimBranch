# ClaimBranch

<p align="center">
  <img src="docs/assets/claimbranch-banner.svg" alt="Structure your research. Build it with AI." width="100%">
</p>

<p align="center">
  <a href="https://github.com/iNtuitionP/ClaimBranch/actions/workflows/docs.yml"><img src="https://img.shields.io/github/actions/workflow/status/iNtuitionP/ClaimBranch/docs.yml?branch=main&style=flat-square&label=checks" alt="GitHub checks"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square" alt="Python 3.13"></a>
  <a href="https://github.com/iNtuitionP/ClaimBranch/releases"><img src="https://img.shields.io/badge/status-experimental%20alpha-8754CD?style=flat-square" alt="Experimental alpha"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-10B981?style=flat-square" alt="MIT license"></a>
</p>

<p align="center">
  <a href="https://intuitionp.github.io/ClaimBranch/#create"><strong>▶ Watch the 27s demo</strong></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#your-own-paper">Your own paper</a> ·
  <a href="#ai-status">Work with AI</a> ·
  <a href="docs/README.md">Docs</a>
</p>

**ClaimBranch is a terminal workspace for building a research argument with AI.**
Map your paper’s claims, connect each one to the evidence and trace a result
back to the experiment that produced it. Ask your AI assistant to propose a
change right on the graph. You decide what to keep and why.

[![A terminal graph showing two claims, a shared observation and the experiments behind them. Watch a subclaim take shape with Claude Code.](docs/assets/argument-workspace.png)](https://intuitionp.github.io/ClaimBranch/#create)

## The score went up. Did the writing get better?

In this synthetic study, adding filler raised the rubric score from **7.2 to 8.1**.
In a blind comparison, the longer essays won just **35%** of the votes.

The same vote does two jobs. It **supports** the claim that readers preferred
concise essays and **qualifies** what you can infer from the higher score.
Keep both links. When you revisit the paper, you can see exactly why you
narrowed the claim.

| Work with Claude Code | Explore the argument |
| --- | --- |
| [Ask what the evidence supports · 25s](https://intuitionp.github.io/ClaimBranch/#claude) | [Follow one result to two claims · 15s](https://intuitionp.github.io/ClaimBranch/#trace) |
| [Review a proposed subclaim · 27s](https://intuitionp.github.io/ClaimBranch/#create) | [Add a question beside a claim · 13s](https://intuitionp.github.io/ClaimBranch/#draft) |
| [Compare a revision and record your reason · 35s](https://intuitionp.github.io/ClaimBranch/#revision) | [Edit the scope of a claim · 12s](https://intuitionp.github.io/ClaimBranch/#edit) |

## Quick start

Use **Python 3.13** with `curses`, Git at `/usr/bin/git` and a macOS or Linux
terminal. The offline demo runs with the Python standard library.

```sh
git clone --depth 1 --single-branch --branch main https://github.com/iNtuitionP/ClaimBranch.git
cd ClaimBranch
python3.13 -m claimbranch doctor
python3.13 -m claimbranch demo tui --navigation graph --ai-off
```

Use the arrow keys to select a claim and press **Enter** to open its card. Press **?** for shortcuts and **q** to quit the graph.
The bundled example uses a different synthetic paper. It lasts for one session.

[Python setup and troubleshooting](docs/development/workflow.md#personal-terminal-alpha-source)

Prefer a ZIP? Get the [latest experimental build](https://github.com/iNtuitionP/ClaimBranch/releases).
Use alpha.8 or newer for the focused cards and optional graph reads.

## Your own paper

Start with a local Git repository containing a UTF-8 LaTeX manuscript.
Replace the paper path, filename and existing section label in this example.
Run these commands from the ClaimBranch directory. Choose a new work
directory **outside every Git repository**.

```sh
mkdir -m 700 "$HOME/claimbranch-work"
python3.13 -m claimbranch project init --profile paper \
  --directory "$HOME/claimbranch-work" --paper-root /path/to/your-paper \
  --manuscript paper.tex --anchor argument --label sec:argument
```

Enter your title, working thesis and first open question. Check the manuscript
and save location. Type `details` for the full preview, `create` to save,
or press Enter to cancel. Use **Add node** to sketch an idea or **Connect** to link
two recorded cards. After quitting, resume from the ClaimBranch directory.

```sh
python3.13 -m claimbranch project open --directory "$HOME/claimbranch-work"
```

ClaimBranch reads your manuscript without writing to it. Your project and
backups are **unencrypted local files**. Keep them private. You can revisit
a judgment, see where AI contributed and inspect earlier evidence after a correction.

[Supported LaTeX labels](docs/development/workflow.md#existing-latex-labels-without-manuscript-edits) ·
[Import prior research](docs/development/workflow.md#original-ledger-text-preview-v2) ·
[Paper limits](docs/development/workflow.md#personal-paper-lifecycle-capacity) ·
[Save, back up and restore](docs/development/workflow.md#personal-project-writing-in-the-terminal)

## AI status

You can build and save a paper entirely offline. To run **Claude Code, Codex
or Gemini CLI** beside the graph, install and sign in to your preferred CLI.
From the ClaimBranch directory, add the optional terminal emulator and reopen
your project.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install pyte==0.8.2
.venv/bin/python -m claimbranch project open --directory "$HOME/claimbranch-work"
```

1. Select a claim. Press **;** then **t**. Type the number next to your CLI
   and press **Enter**. If the list is empty, [check your PATH](docs/development/workflow.md#linked-ai-terminal).
   Use **F6** to switch
   between Assistant and Argument. Check the folder and hooks before you trust
   them. In Claude Code, the default **No, exit** can return you to the picker.
2. Check the **@id** above the CLI. With the hook enabled, submitting your question can
   send the selected record’s excerpt to the provider. Moving the cursor sends
   nothing. The CLI uses its own account, tools, permissions and history.
3. In Claude Code, try *“Use graph-authoring to propose a subclaim under the
   selected claim. Limit it to the conditions we actually tested.”*
4. Return to the graph and open **Proposals**. Check the wording and parent.
   Choose **Save draft** or **Dismiss**. Recording a scientific change requires
   a separate review. An AI suggestion cannot confirm evidence.

For an experiment proposal, follow the dashed **tests** arrow to the claim.
Edit the plan in its card. **Add to graph** schedules that one test as
unrun. **Ctrl+S** saves a private draft for later.
If you may return to alpha.9, [back up your project](docs/development/workflow.md#personal-project-writing-in-the-terminal)
before adding your first plan. Older versions cannot open the new record.

To explore shared evidence beyond the selected card, [enable graph reads for one run](docs/development/workflow.md#linked-ai-terminal).
The CLI and its provider may receive scientific records from the current graph.
A green **●** in **All** briefly marks records returned to the CLI.
A proposal still goes back to the card you cited.

The videos show Claude Code. See the [linked terminal guide](docs/development/workflow.md#linked-ai-terminal)
and the separate [Codex connection release candidate](docs/development/workflow.md#mac-codex-connection-release-candidate).

## Help shape ClaimBranch

Where did you lose the thread of an argument?
[Open an issue](https://github.com/iNtuitionP/ClaimBranch/issues/new) with a
small synthetic example, the action you tried and what you expected to see.
Keep private papers, transcripts and credentials out of public reports.

[Research principles](docs/product/product-spec.md#4-product-principles) ·
[Feedback tasks](docs/validation/cases/saturation.md#personal-alpha-feedback-tasks) ·
[Contributor checks](docs/development/workflow.md) · [MIT license](LICENSE)
