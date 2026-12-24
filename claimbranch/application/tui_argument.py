"""Interactive argument workspace. Navigation is occurrence-based, records are shared."""

from collections import defaultdict
from dataclasses import dataclass

from claimbranch.core.graph_vocabulary import relation_label
from .tui_graph import draw_authoring_controls, draw_proposal_cards
from .tui_private_graph import Overlay
from .tui_model import excerpt, wrap

ICONS = {
    "claim": "💡",
    "experiment-record": "🧪",
    "experiment-plan": "📋",
    "observation": "📊",
    "interpretation": "💬",
    "manuscript-anchor": "📄",
}
MARKS = {"supports": "+", "challenges": "!", "qualifies": "~"}


@dataclass(frozen=True)
class Layout:
    tree: int
    end: int
    bottom: int
    nearby: int


def split_card(app):
    return (
        app.focus == "detail"
        and app.mode == "detail"
        and not app.reading_relation
        and (
            getattr(app, "_card_edit_navigation", {}).get("focus") == "outline"
            or getattr(app, "_argument_reader", None)
            == (app.episode_id, app.ref, app.selected_path)
        )
    )


def workspace(app, width, height):
    ui = getattr(app, "argument", None)
    chat = getattr(app, "graph_chat", None)
    if (
        ui
        and width >= 80
        and height >= 24
        and app.navigation == "graph"
        and app.lens == "argument"
        and (app.focus == "outline" or split_card(app))
        and not (
            app.graph_root
            or app.graph_fullscreen
            or app.graph_pinned
            or app.scenario
            or app.search
            or (chat and chat.current and chat.current.pane_open)
        )
    ):
        return ui
    return None


def relation(app, edge):
    return " ".join(
        (
            app.node_label(edge["source_id"]),
            relation_label(edge["type"]),
            app.node_label(edge["target_id"]),
        )
    )


def badge(edges):
    kinds = {edge["type"] for edge in edges if edge["scientific"]}
    if len(kinds) == 1:
        kind = next(iter(kinds))
        return MARKS.get(kind, ""), kind
    return ("±", "warning") if kinds else ("", "muted")


class Argument:
    def __init__(self):
        self.assistant = False
        self.return_tree_focus = False
        self.tree_adjust = self.card_adjust = 0
        self.saved_widths = None
        self.tree_focus = False
        self.overlay = Overlay()
        self.top = self.page = self.line = 0
        self.tree_scroll = False
        self.previous = None
        self.page_count = 1
        self.jump = None

    def layout(self, width, height, card=False):
        if width < 80 or height < 24:
            return Layout(0, width, max(0, height - 3), 0)
        preferred = min(47, round(width * 0.232)) + self.tree_adjust
        tree = max(22, min(width - 58, preferred))
        right = min(width - tree - 29, max(29, (width - tree) // 2 + self.card_adjust))
        end = width - right if card else width
        return Layout(tree, end, height - 3, 8 if height >= 39 else 6 if height >= 33 else 4)

    def panes(self, app, width, height):
        layout = self.layout(width, height, split_card(app))
        result = [
            ("all", 0, 3, layout.tree, layout.bottom - 3),
            ("outline", layout.tree, 3, layout.end - layout.tree, layout.bottom - 3),
        ]
        if self.assistant and not split_card(app):
            kind = "embedded" if getattr(app, "embedded_terminal", None) else "assistant"
            result[1] = (kind, *result[1][1:])
        if layout.end < width:
            result.append(("detail", layout.end, 3, width - layout.end, layout.bottom - 3))
        return result

    def context(self, app):
        return (
            app.selected_path,
            app.graph_revision,
            app.ref,
            app.episode_id,
            frozenset(app.collapsed),
            self.top,
            self.page,
            self.line,
            self.tree_focus,
            self.assistant,
            self.tree_adjust, self.card_adjust,
            self.overlay.selection,
            frozenset(self.overlay.folded),
            id(getattr(getattr(app, "recovery", None), "project", None)),
        )

    def switch(self, app, assistant):
        pane = getattr(app, "embedded_terminal", None)
        if assistant and split_card(app):
            if getattr(app, "_card_edit_navigation", None):
                if pane:
                    pane.focused = False
                return
            app.back()
        if assistant != self.assistant:
            if assistant:
                self.return_tree_focus = self.tree_focus
            self.tree_focus = True if assistant else self.return_tree_focus
            self.assistant = assistant
        if pane:
            pane.focused = assistant

    def draw(self, frame, app, cli_context=None):
        layout = self.layout(frame.width, frame.height, split_card(app))
        recorded = app
        app = self.overlay.view(app)
        rows = app.rows()
        current = (app.selected_path, app.graph_revision, app.ref, app.episode_id)
        if self.previous and current[1:] != self.previous[1:]:
            self.top = 0
            self.jump = None
            self.tree_focus = False
        if current != self.previous:
            self.previous = current
            self.page = self.line = 0
            self.tree_scroll = False
        visible = len({r.node_id for r in rows})
        count = f"{visible}/{len(app.nodes)} visible · {len(app.view['relations'])} edges"
        assistant = self.assistant and not split_card(app)
        for x, label, tab in ((2, "[ Argument ]", False), (16, "[ Assistant ]", True)):
            frame.put(2, x, label, "top_accent" if assistant == tab else "top_muted")
            frame.argument_hits.append((x, 2, len(label), 1, ("tab", tab)))
        frame.put(2, 31, app.view["title"], "top_muted", max(0, frame.width - len(count) - 35))
        frame.put(2, frame.width - len(count) - 2, count, "top_muted")
        self.draw_tree(frame, app, layout, rows)
        if assistant:
            self.draw_assistant(frame, recorded, layout, cli_context)
            return
        self.draw_graph(frame, app, layout, recorded)
        self.draw_nearby(frame, app, layout, rows)
        hints = (
            "↑↓ Siblings   ← Parent   → Child   Space Fold   Esc Graph"
            if self.tree_focus
            else "↑↓ Nearby   ←→ Follow   Enter Open   g All   Space Fold   / Find"
        )
        if self.overlay.selected(recorded):
            hints = "Draft · Enter Edit  p Claim  c Link  r Links  t/b Template  Del Remove  Esc"
        frame.put(layout.bottom, 2, hints, "top_accent", frame.width - 4)
        frame.put(
            layout.bottom + 1,
            2,
            "F6 Assistant   ; t CLI   Tab Controls   r Connections   ? Help   q Quit",
            "top_muted",
            frame.width - 4,
        )
        frame.put(
            layout.bottom + 2,
            2,
            app.message,
            "top_warning" if getattr(app, "recovery_error", None) else "top_muted",
            frame.width - 4,
        )

    def draw_assistant(self, f, app, layout, context):
        pane = getattr(app, "embedded_terminal", None)
        x, w, h = layout.tree, f.width - layout.tree, layout.bottom - 3
        if pane:
            pane.draw(f, x, 3, w, h, context=context)
            f.argument_hits.append((x, 3, w, h, ("tab", True)))
            focus = "LLM terminal" if pane.focused else "All"
            hints = f"Keyboard: {focus}   F6 Argument   Click All to navigate"
            detail = "All · A Pin / follow   D Detach / follow   ; t Return to CLI"
        else:
            f.box(x, 3, w, h, "Assistant", False)
            f.put(6, x + 3, "Choose a CLI with ; t", "accent", w - 6)
            f.put(8, x + 3, "Your CLI manages sign-in, tools and history.", "body", w - 6)
            f.put(9, x + 3, "The enabled hook cites on submit.", "body", w - 6)
            f.put(11, x + 3, "App chat is separate. Find it in ; ? actions.", "muted", w - 6)
            hints = "F6 Argument   ; t LLM terminal   ↑↓ Siblings"
            detail = "Switching tabs sends nothing."
        f.put(layout.bottom, 2, hints, "top_accent", f.width - 4)
        f.put(layout.bottom + 1, 2, detail, "top_muted", f.width - 4)
        f.put(layout.bottom + 2, 2, app.message, "top_muted", f.width - 4)

    def draw_tree(self, f, app, layout, rows):
        w = layout.tree
        f.box(0, 3, w, layout.bottom - 3, "All", self.tree_focus and not f.terminal_focused)
        if app.collapsed:
            f.put(4, 2, f"{len(app.collapsed)} folded · * All", "muted", w - 4)
        f.put(3, w - 5, " g ", "muted")
        f.argument_hits.append((0, 3, w, layout.bottom - 3, ("all", None)))
        cap = layout.bottom - 8
        pos = next((i for i, row in enumerate(rows) if row.path == app.selected_path), 0)
        if not self.tree_scroll:
            self.top = min(pos, max(self.top, pos - cap + 1))
        self.top = min(max(0, self.top), max(0, len(rows) - cap))
        for y, row in enumerate(rows[self.top : self.top + cap], 5):
            k = row.node_id
            selected = row.path == app.selected_path
            if selected:
                f.fill(y, 1, w - 2, "selected")
            label = ("↗ " if row.reference else "") + app.node_label(k)
            end = w - len(label) - 4
            x = max(1, min(2 + row.depth * 2, end - 10))
            if not row.reference and app.children(k):
                f.put(y, x, "▶" if k in app.collapsed else "▼", "accent")
            icon = "📌" if k == app.view["thesis_id"] else ICONS.get(app.nodes[k]["kind"], "📝")
            if app.nodes[k].get("draft"):
                icon = "📝"
            f.put(y, x + 2, icon)
            f.put(y, x + 5, app.title(k), "selected" if selected else "body", end - x - 6)
            f.put(y, end, label, "selected_meta" if selected else "muted")
            mark, style = badge(row.edges)
            f.put(y, w - 2, mark, style)
            f.argument_hits.append((1, y, w - 2, 1, ("tree", row.path)))
            if not row.reference and app.children(k):
                f.argument_hits.append((x, y, 2, 1, ("fold", row.path)))
        row = app.selected_row()
        msg = " · ".join(relation(app, e) for e in row.edges) or (
            "Unlinked" if row.unlinked else "Thesis"
        )
        if row.reference and self.tree_focus:
            msg = "g Original · " + msg
        if self.tree_scroll:
            msg = f"{self.top + 1}–{min(self.top + cap, len(rows))} / {len(rows)}"
        f.put(layout.bottom - 2, 2, msg, "accent", w - 4)

    def draw_nearby(self, f, app, layout, rows):
        x, y = layout.tree, layout.bottom - layout.nearby
        w = layout.end - x
        f.box(x, y, w, layout.nearby, "Nearby")
        peers = app.siblings(rows)
        index = next((i for i, r in enumerate(peers) if r.path == app.selected_path), 0)
        count = (layout.nearby - 2) // 2
        if len(peers) <= 1:
            f.put(y + 1, x + 2, "No other siblings", "muted", w - 4)
            return
        start = min(index, max(0, len(peers) - 1 - count))
        others = [r for r in peers if r.path != app.selected_path]
        for j, row in enumerate(others[start : start + count]):
            line = y + 1 + j * 2
            f.put(line, x + 2, app.node_label(row.node_id), "accent", 6)
            f.put(line, x + 9, app.title(row.node_id), "body", w - 11)
            f.argument_hits.append((x + 1, line, w - 2, 1, ("peer", row.path)))

    def groups(self, app):
        k = app.selected_id
        folded = k in app.collapsed and not app.selected_row().reference
        hidden = app.hidden_relations() if folded else {}
        groups = [defaultdict(list), defaultdict(list)]
        for edge in app.view["relations"]:
            if edge["key"] in hidden or k not in (edge["source_id"], edge["target_id"]):
                continue
            incoming = edge["target_id"] == k
            peer = edge["source_id"] if incoming else edge["target_id"]
            groups[incoming][peer].append(edge)
        return groups, hidden

    def draw_compact(self, f, app, x, w, end):
        groups, hidden = self.groups(app)
        for group, y in zip(groups, (4, end - 2)):
            if group:
                peer, edges = next(iter(group.items()))
                text = relation(app, edges[0])
                total = sum(map(len, group.values()))
                if total > 1:
                    text += f" +{total - 1}"
                f.put(y, x + 2, text, "accent", w - 4)
                f.argument_hits.append((x + 1, y, w - 2, 1, ("node", peer)))
        self.center(
            f,
            app,
            x + 2,
            (end + 3) // 2,
            w - 4,
            end - 7,
            sum(len(v) for group in groups for v in group.values()),
            hidden,
        )

    def draw_graph(self, f, app, layout, recorded):
        x = layout.tree
        w = layout.end - x
        end = layout.bottom - layout.nearby
        f.box(x, 3, w, end - 3, "ARGUMENT GRAPH", not self.tree_focus)
        if split_card(app):
            self.draw_compact(f, app, x, w, end)
            return
        at = x + 2
        for kind, mark in MARKS.items():
            f.put(5, at, mark + " " + kind, kind)
            at += len(kind) + 5
        if w >= 69:
            f.put(5, at, "↗ Shared reference", "muted")
        top = 7 + draw_authoring_controls(f, recorded, x + 2, 6, w - 4)
        k = app.selected_id
        groups, hidden = self.groups(app)
        narrow = w < 74 or end - top < 11
        limit = 1 if narrow else max(1, min(4, (end - top - 2) // 7))
        self.limit = limit
        self.page_count = max(1, (max(map(len, groups)) + limit - 1) // limit)
        self.page = min(self.page, self.page_count - 1)
        if self.page_count > 1:
            text = f"{self.page + 1}/{self.page_count}   ] Next"
            f.put(end - 2, x + 2, text, "accent")
            f.argument_hits.append((x + 2, end - 2, len(text), 1, ("page", None)))
            end -= 1
        mid = (top + end - 1) // 2
        side = min(38, (w - 12) * 3 // 10)
        width = w - 4 if narrow else min(58, w - 2 * side - 12)
        cx = x + (w - width) // 2
        for incoming, group in enumerate(groups):
            offset = min(self.page, (len(group) - 1) // limit) * limit
            items = list(group.items())[offset : offset + limit]
            for i, (peer, links) in enumerate(items):
                if narrow:
                    y = end - 2 if incoming else top
                    f.put(
                        y,
                        x + 2,
                        relation(app, links[0])
                        + (f" +{len(links) - 1} · r" if len(links) > 1 else "")
                        + "   "
                        + app.title(peer),
                        "accent",
                        w - 4,
                    )
                    f.argument_hits.append((x + 2, y, w - 4, 1, ("node", peer)))
                    continue
                y = top + int((i + 0.5) * (end - top - 1) / len(items))
                px = x + w - side - 2 if incoming else x + 2
                left, right = (cx + width, px) if incoming else (px + side, cx)
                joint = (left + right) // 2
                a, b = (mid, y) if incoming else (y, mid)
                for line in range(min(a, b), max(a, b) + 1):
                    f.put(line, joint, "│", "border")
                f.put(a, left, "◀" + "─" * (joint - left - 1), "muted")
                f.put(b, joint, "─" * (right - joint), "border")
                if a != b:
                    f.put(a, joint, "┐" if a < b else "┘", "border")
                    f.put(b, joint, "└" if a < b else "┌", "border")
                self.neighbor(f, app, peer, links, px, y - 3, side)
        self.center(
            f,
            app,
            cx,
            mid,
            width,
            end - top - (3 if narrow else 1),
            sum(len(v) for group in groups for v in group.values()),
            hidden,
        )
        draw_proposal_cards(f, app, x + 1, top, w - 2, end - top - 1)

    def neighbor(self, f, app, peer, edges, x, y, width):
        f.box(x, y, width, 7, app.node_label(peer))
        f.put(y + 1, x + 2, app.kind(peer), "muted", width - 4)
        for i, text in enumerate(excerpt(app.title(peer), width - 4, 2)):
            f.put(y + 2 + i, x + 2, text, "lead", width - 4)
        for i, edge in enumerate(edges[:2]):
            kind = edge["type"]
            mark = MARKS.get(kind, "")
            text = relation(app, edge)
            if len(text) > width - 4:
                text = relation_label(kind)
            if mark and len(text) + 2 <= width - 4:
                text = mark + " " + text
            if i == 1 and len(edges) > 2:
                text = f"+{len(edges) - 1} links · r"
            f.put(y + 4 + i, x + 2, text, kind if mark else "muted", width - 4)
        f.graph_hits[peer] = (x, y, width, 7)
        f.argument_hits.append((x, y, width, 7, ("node", peer)))

    def center(self, f, app, x, mid, width, cap, count, hidden):
        k = app.selected_id
        body = app.nodes[k]["content"]
        title = app.title(k)
        statement = body.get("statement") or body.get("objective") or body.get("question")
        lines = wrap(title, width - 4)
        heading = len(lines)
        if statement and statement != title:
            lines += [""] + wrap(statement, width - 4)
        room = max(1, cap - 4)
        self.line = min(max(0, self.line), max(0, len(lines) - room))
        visible = lines[self.line : self.line + room]
        height = len(visible) + 4
        y = mid - height // 2
        f.box(x, y, width, height, app.node_label(k) + " / " + app.kind(k), True)
        for i, text in enumerate(visible):
            f.fill(y + i + 2, x + 1, width - 2, "selected")
            f.put(
                y + i + 2,
                x + 2,
                text,
                "selected" if self.line + i < heading else "selected_meta",
                width - 4,
            )
        footer = f"{count} connections"
        if k in app.collapsed and app.children(k) and not app.selected_row().reference:
            totals = {
                kind: sum(e["type"] == kind for e in hidden.values())
                for kind in ("challenges", "qualifies")
            }
            footer = f"Folded  ! {totals['challenges']}  ~ {totals['qualifies']}"
        if len(lines) > room:
            footer = f"↕ {self.line + 1}–{self.line + len(visible)}/{len(lines)}  " + footer
        f.put(y + height - 2, x + 2, footer, "muted", width - 4)
        f.graph_hits[k] = (x, y, width, height)
        f.argument_hits.append((x, y, width, height, ("node", k)))

    def go(self, app, peer):
        row = app.selected_row()
        if peer == app.selected_id:
            return
        if row.parent_id == peer:
            path = row.path[:-1]
        elif row.path + (peer,) in app._row_by_path:
            path = row.path + (peer,)
        else:
            occurrence = next(
                (
                    r
                    for r in app._outline_rows
                    if r.node_id == app.selected_id and r.parent_id == peer
                ),
                None,
            )
            path = occurrence.path[:-1] if occurrence else app._paths[peer]
        app.select(peer, path=path)

    def act(self, app, action):
        if action[0] == "tab":
            self.switch(app, action[1])
            return
        if self.assistant and getattr(app, "embedded_terminal", None):
            app.embedded_terminal.focused = False
        graph = self.overlay.view(app)
        self._act(graph, action)
        self.overlay.sync(app, graph)

    def _act(self, app, action):
        kind, value = action
        self.tree_scroll = False
        self.tree_focus = kind in ("tree", "all", "fold")
        if kind == "page":
            self.page = (self.page + 1) % self.page_count
        elif kind == "node":
            self.go(app, value)
        elif kind in ("tree", "peer", "fold"):
            app.select(value[-1], path=value)
            if kind == "fold":
                app.toggle_collapsed()

    def key(self, app, event):
        graph = self.overlay.view(app)
        result = self._key(graph, event)
        if result:
            self.overlay.sync(app, graph)
        return result

    def _key(self, app, event):
        if self.assistant and event in ("escape", "g"):
            self.switch(app, False)
        elif event == "g" and self.tree_focus and app.selected_row().reference:
            app.jump_to_original()
            self.jump = app.trail[-1] if app.trail else None
        elif event == "g":
            self.tree_focus = not self.tree_focus
        elif event == "escape" and self.tree_focus:
            if self.jump is not None and app.trail and app.trail[-1] is self.jump:
                app.back()
                self.jump = None
            else:
                self.tree_focus = False
        elif event in ("up", "down", "j", "k", "home", "end") or (
            self.tree_focus and event in ("page-up", "page-down")
        ):
            rows = app.siblings()
            if not rows:
                return True
            index = next((i for i, r in enumerate(rows) if r.path == app.selected_path), 0)
            step = len(rows) if event in ("home", "end") else 1
            if event.startswith("page-"):
                step = max(1, app.viewport_height - 8)
            offset = step if event in ("down", "j", "end", "page-down") else -step
            target = rows[max(0, min(len(rows) - 1, index + offset))]
            if target.path != app.selected_path:
                app.select(target.node_id, path=target.path, remember=False)
        elif event in ("left", "right"):
            if self.tree_focus:
                if event == "left":
                    app.left()
                elif not app.selected_row().reference:
                    app.right()
                else:
                    app.message = "Shared reference · Enter opens here · g for original"
            else:
                groups, _ = self.groups(app)
                peers = list(groups[event == "right"])
                if peers:
                    step = getattr(self, "limit", 1)
                    page = (
                        self.page if self.previous and self.previous[0] == app.selected_path else 0
                    )
                    self.go(app, peers[min(page, (len(peers) - 1) // step) * step])
                elif event == "right" and app.selected_id in app.collapsed:
                    app.toggle_collapsed()
        elif event in ("page-up", "page-down") and not self.tree_focus:
            self.line = max(0, self.line + (3 if event == "page-down" else -3))
        elif event in ("[", "]"):
            self.page = (self.page + (1 if event == "]" else -1)) % self.page_count
        else:
            return False
        self.tree_scroll = False
        return True

    def wheel(self, app, event, width, height):
        app = self.overlay.view(app)
        layout = self.layout(width, height)
        if event.x < layout.tree:
            self.tree_scroll = True
            self.top = max(0, min(self.top + event.dy, max(0, len(app.rows()) - layout.bottom + 8)))
        else:
            self.line = max(0, self.line + event.dy)
