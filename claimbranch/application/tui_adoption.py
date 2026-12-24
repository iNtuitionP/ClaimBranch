"""Private-to-claim form. No text is converted by mere selection."""

from .private_adoption import prepare, keep
from .tui_model import wrap


class Adoption:
    labels = (
        "Parent claim",
        "Claim sentence",
        "Scope",
        "Observation (optional)",
        "Relationship",
        "Reason for link",
    )

    def __init__(self, t, key):
        from .tui import Buffer

        self.t, self.key = t, key
        self.source = next(v for v in t.app.recovery.project.playground["cards"] if v["id"] == key)
        self.context = (t.app.recovery, t.app.episode_id, t.app.ref, t.app.graph_revision)
        self.buffers = [Buffer("") for _ in self.labels]
        self.options = {
            0: [None] + [k for k, v in t.app.nodes.items() if v["kind"] == "claim"],
            3: [None] + [k for k, v in t.app.nodes.items() if v["kind"] == "observation"],
            4: [None, "supports", "challenges", "qualifies"],
        }
        self.field = self.top = 0
        self.plan = None
        self.end = False

    def value(self, i):
        return self.buffers[i].text or None

    def dispatch(self, event):
        t = self.t
        app = t.app
        if event == "escape":
            if self.plan:
                self.plan = None
                self.top = 0
            else:
                t.modal = None
            return
        from claimbranch.core.canonical import ContractError

        if self.context != (app.recovery, app.episode_id, app.ref, app.graph_revision):
            raise ContractError("The selected project or source changed. Reopen this form.")
        if self.plan:
            if event in ("down", "up", "page-up", "page-down", "home", "end"):
                self.top = max(
                    0,
                    self.top
                    + {
                        "down": 1,
                        "up": -1,
                        "page-up": -8,
                        "page-down": 8,
                        "home": -1000000,
                        "end": 1000000,
                    }[event],
                )
                self.end = False
            elif event == "k" and self.end:
                claim = keep(app, self.plan)
                app.argument.overlay.choose(None)
                from .tui_candidates_ui import candidates_ui

                editor = candidates_ui(t)
                editor.owner_key = self.plan.owner
                editor.open("list")
                editor.index = list(editor.items()).index(claim)
                app.message = "Private source retained. Claim draft kept outside selection."
            return
        if event in ("tab", "backtab"):
            self.field = (self.field + (1 if event == "tab" else -1)) % len(self.labels)
        elif event == "keep":
            self.plan = prepare(
                app,
                self.key,
                parent=self.value(0),
                statement=self.value(1) or "",
                scope=self.value(2) or "",
                observation=self.value(3),
                relation=self.value(4),
                reason=self.value(5) or "",
            )
            self.top = 0
            self.end = False
        elif self.field in self.options:
            if event in ("left", "right", "enter", "up", "down"):
                options = self.options[self.field]
                i = options.index(self.value(self.field))
                self.buffers[self.field].text = (
                    options[(i + (-1 if event in ("left", "up") else 1)) % len(options)] or ""
                )
        else:
            self.buffers[self.field].key(event, min(86, t.screen.getmaxyx()[1] - 10))

    def draw(self, f, notice):
        w, h = f.width, f.height
        measure = min(86, w - 10)
        f.put(
            1, 3, "Compare private source" if self.plan else "Draft a claim from this idea", "brand"
        )
        if self.plan:
            rows = wrap(self.plan.preview, measure)
            count = h - 7
            self.top = min(self.top, max(0, len(rows) - count))
            for i, line in enumerate(rows[self.top : self.top + count]):
                f.put(3 + i, 4, line, "body", measure)
            self.end = self.top + count >= len(rows)
            hints = "k Keep outside selection" if self.end else "PgDn Review to end"
        else:
            f.put(3, 4, self.source["title"], "heading", measure)
            f.put(4, 4, self.source["markdown"], "muted", measure)
            f.put(
                5,
                4,
                "Write your own claim. Keep AI proposals in their original review.",
                "warning",
                measure,
            )
            for i, label in enumerate(self.labels):
                f.put(7 + i, 4, label, "accent" if i == self.field else "muted", min(24, w // 3))
                v = self.value(i)
                text = (
                    self.t.app.title(v)
                    if i in (0, 3) and v
                    else v or ("← Choose →" if i in self.options else "…")
                )
                f.put(
                    7 + i,
                    5 + min(24, w // 3),
                    text,
                    "selected" if i == self.field else "body",
                    w - min(24, w // 3) - 8,
                )
            if self.field not in self.options:
                lines, row, col = self.buffers[self.field].position(measure)
                f.put(h - 4, 4, lines[row][0], "body", measure)
                f.cursor = h - 4, 4 + min(col, measure - 1)
            hints = "Tab Field   ←→ Choose   Ctrl+S Compare"
        f.put(h - 2, 3, hints + "   Esc Back", "accent", w - 6)
        f.put(h - 1, 3, notice, "warning", w - 6)
        return f
