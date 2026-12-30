"""Interactive argument workspace. Navigation is occurrence-based, records are shared."""

from collections import defaultdict
from dataclasses import dataclass

from claimbranch.core.graph_vocabulary import relation_label
from .tui_graph import draw_authoring_controls, draw_proposal_cards, graph_scene, paint_scene
from .tui_private_graph import Overlay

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
    return getattr(app, "_draft_document_open", False) or (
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
    return active_workspace(app) if width >= 80 and height >= 24 else None


def active_workspace(app):
    """Tab ownership survives a temporary fallback to the compact layout."""
    ui = getattr(app, "argument", None)
    chat = getattr(app, "graph_chat", None)
    if (
        ui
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
        self.top = 0
        self.pan = (0, 0)
        self.pan_limit = None
        self.follow = True
        self.tree_scroll = False
        self.previous = None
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
        # Keyboard focus can change on mouse-down without moving any hit
        # target. Selection, layout and folds still invalidate stale releases.
        return (
            app.selected_path,
            app.graph_revision,
            app.ref,
            app.episode_id,
            frozenset(app.collapsed),
            self.top,
            self.pan,
            self.follow,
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
            self.follow = True
            self.tree_scroll = False
        visible = len({r.node_id for r in rows})
        count = f"{visible}/{len(app.nodes)} visible · {len(app.view['relations'])} edges"
        assistant = self.assistant and not split_card(app)
        for x, label, tab in ((2, "[ Argument ]", False), (16, "[ Assistant ]", True)):
            frame.put(2, x, label, "top_accent" if assistant == tab else "top_muted")
            frame.argument_hits.append((x, 2, len(label), 1, ("tab", tab)))
        title_x = 31
        if not split_card(recorded):
            from .tui_candidates_ui import draft_groups
            groups = draft_groups(recorded)
            if groups:
                label = f"[Drafts {sum(groups.values())}]"
                frame.put(2, title_x, label, "top_accent")
                frame.argument_hits.append((title_x, 2, len(label), 1, ("drafts", tuple(groups))))
                title_x += len(label) + 2
        if title_x + len(count) + 2 <= frame.width:
            frame.put(2, title_x, app.view["title"], "top_muted", max(0, frame.width - len(count) - title_x - 4))
            frame.put(2, frame.width - len(count) - 2, count, "top_muted")
        returned = cli_context.returned if assistant and cli_context and getattr(recorded, 'embedded_terminal', None) else ()
        self.draw_tree(frame, app, layout, rows, returned, editing=split_card(recorded))
        if assistant:
            self.draw_assistant(frame, recorded, layout, cli_context)
            return
        self.draw_graph(frame, app, layout, recorded)
        self.draw_nearby(frame, app, layout, rows)
        hints = (
            "↑↓ Siblings   ← Parent   → Child   Space Fold   Esc Graph"
            if self.tree_focus
            else "↑↓←→ Move on map   Enter Open   g All   Space Fold   / Find"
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
            action = "Enter to CLI   Drag to copy" if pane.focused else "Enter for Argument   Click terminal to type"
            hints = f"Keyboard: {focus}   {action}   F6 Argument"
            detail = "All · A Pin / follow   D Detach / follow   ; t Return to CLI"
        else:
            f.box(x, 3, w, h, "Assistant", False)
            f.put(6, x + 3, "Choose a CLI · Press ; then t", "accent", w - 6)
            f.put(7, x + 3, "Type its number and press Enter.", "body", w - 6)
            f.put(9, x + 3, "Your CLI manages sign-in, tools and history.", "body", w - 6)
            f.put(10, x + 3, "The enabled hook cites on submit.", "muted", w - 6)
            hints = "F6 Argument   ; t LLM terminal   ↑↓ Siblings"
            detail = "Switching tabs sends nothing."
        f.put(layout.bottom, 2, hints, "top_accent", f.width - 4)
        f.put(layout.bottom + 1, 2, detail, "top_muted", f.width - 4)
        f.put(layout.bottom + 2, 2, app.message, "top_muted", f.width - 4)

    def draw_tree(self, f, app, layout, rows, returned=(), *, editing=False):
        w = layout.tree
        focused = self.tree_focus and not (f.terminal_focused or editing)
        f.box(0, 3, w, layout.bottom - 3, "▸ All" if focused else "  All", focused)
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
            received = not selected and k in returned
            if selected:
                f.fill(y, 1, w - 2, "selected")
            elif received:
                f.fill(y, 1, w - 2, "returned")
                f.put(y, 1, "●", "returned")
            label = ("↗ " if row.reference else "") + app.node_label(k)
            end = w - len(label) - 4
            x = max(2, min(2 + row.depth * 2, end - 10))
            if not row.reference and app.children(k):
                f.put(y, x, "▶" if k in app.collapsed else "▼", "accent")
            icon = "📌" if k == app.view["thesis_id"] else ICONS.get(app.nodes[k]["kind"], "📝")
            if app.nodes[k].get("draft"):
                icon = "📝"
            f.put(y, x + 2, icon)
            f.put(y, x + 5, app.graph_title(k), "selected" if selected else "returned" if received else "body", end - x - 6)
            f.put(y, end, label, "selected_meta" if selected else "returned" if received else "muted")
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
            f.put(line, x + 9, app.graph_title(row.node_id), "body", w - 11)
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

    def draw_graph(self, f, app, layout, recorded):
        x = layout.tree
        w = layout.end - x
        end = layout.bottom - layout.nearby
        editing = split_card(recorded)
        focused = not (self.tree_focus or editing)
        f.box(x, 3, w, end - 3, "▸ ARGUMENT GRAPH" if focused else "  ARGUMENT GRAPH", focused)
        # Register the background first. Reversed hit testing prefers cards.
        f.argument_hits.append((x, 3, w, end - 3, ("graph", None)))
        top = 4
        legend = 4 if end < 21 else 5
        if not editing:
            at = x + 2
            for kind, mark in MARKS.items():
                f.put(legend, at, mark + " " + kind, kind)
                at += len(kind) + 5
            if w >= 69:
                f.put(legend, at, "↗ Shared reference", "muted")
            top = legend + 2 + draw_authoring_controls(f, recorded, x + 2, legend + 1, w - 4)

        # The editor crops the same scene. Do not rank, wrap or route again
        # using only the selected neighbors or the narrower editor width.
        width, height = w - 2, end - top - 2
        full_width = f.width - x - 2
        app.graph_size = full_width, end - legend - 4 if editing else height
        scene = graph_scene(app)
        chosen = scene.boxes.get(app.selected_id)
        if not chosen:
            f.put(top, x + 1, "No visible selection", "muted", width)
            return
        px, py = self.pan
        if self.follow or editing:
            cx, cy = chosen.center
            px, py = cx - width // 2, cy - height // 2
            if chosen.width > width:
                px = chosen.x
        px = max(0, min(px, scene.width - width))
        py = max(0, min(py, scene.height - height))
        if not editing:
            self.pan = px, py
            self.pan_limit = max(0, scene.width - width), max(0, scene.height - height)
        left = x + 1
        from .tui_plan_preview import paint_prediction, stack_plans
        cards = getattr(recorded, 'native_proposal_cards', ())
        if editing:
            cards = tuple(c for c in cards if getattr(c, 'plan', False) and c.id == getattr(recorded, 'editing_proposal', None))
        plans = [c for c in cards if getattr(c, 'plan', False)]
        if not paint_prediction(self, f, app, plans, left, top, width, height):
            if plans and (editing or self.follow):
                target_id = plans[0].anchor if editing else app.selected_id
                target = scene.boxes.get(target_id)
                if target and any(c.anchor == target_id for c in plans):
                    if editing:
                        px = max(0, target.x - 1)
                    if editing or height - target.height <= 5:
                        py = target.y
            paint_scene(f, app, scene, left, top, width, height, px, py)
            stack_plans(f, plans, left, top, width, height)
        for key, rect in f.graph_hits.items():
            f.argument_hits.append((*rect, ("node", key)))
        if cards:
            draw_proposal_cards(f, app, left, top, width, height, cards)

        groups, hidden = self.groups(app)
        labels = [relation(app, edge) for group in groups for edges in group.values() for edge in edges]
        if app.selected_id in app.collapsed and not app.selected_row().reference and app.children(app.selected_id):
            totals = [sum(e["type"] == kind for e in hidden.values())
                      for kind in ("challenges", "qualifies")]
            labels.insert(0, f"Folded  ! {totals[0]}  ~ {totals[1]}")
        directions = "".join(mark for mark, active in (
            ("←", px), ("→", px + width < scene.width),
            ("↑", py), ("↓", py + height < scene.height),
        ) if active)
        if directions:
            f.put(3, x + w - len(directions) - 3, " " + directions + " ", "accent")
        if app.selected_id not in f.graph_hits:
            labels = ["Offscreen · " + app.node_label(app.selected_id) + " · Esc returns"]
        f.put(end - 2, x + 2, " · ".join(labels) or "No connections", "muted", w - 4)

    def pan_by(self, dx, dy):
        x, y = self.pan
        nx, ny = max(0, x + dx), max(0, y + dy)
        if self.pan_limit is not None:
            nx, ny = min(nx, self.pan_limit[0]), min(ny, self.pan_limit[1])
        if (nx, ny) != self.pan:
            self.follow = False
            self.pan = nx, ny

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
        if any(key in app.collapsed for key in path[:-1]):
            path = next((r.path for r in app.rows() if r.node_id == peer), path)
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

    def focus_surface(self, kind):
        self.tree_focus = kind in ("tree", "all", "fold")

    def _act(self, app, action):
        kind, value = action
        self.tree_scroll = False
        self.focus_surface(kind)
        if kind in ("tree", "peer", "node", "fold"):
            self.follow = True
        if kind == "node":
            self.go(app, value)
        elif kind in ("tree", "peer", "fold"):
            app.select(value[-1], path=value)
            if kind == "fold":
                app.toggle_collapsed()

    def key(self, app, event):
        if split_card(app):
            return False
        graph = self.overlay.view(app)
        result = self._key(graph, event)
        if result:
            self.overlay.sync(app, graph)
        return result

    def _key(self, app, event):
        if event in (" ", "*", "f"):
            self.follow = True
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
        elif not self.assistant and event == "escape" and not self.follow:
            self.follow = True
        elif not self.assistant and event in ("H", "J", "K", "L"):
            self.pan_by(*{"H": (-8, 0), "J": (0, 4), "K": (0, -4), "L": (8, 0)}[event])
        elif not self.tree_focus and event in ("up", "down", "left", "right"):
            # Use the same unfolded map as painting. Resolve shared occurrences
            # like a graph click so a move cannot reopen a folded parent.
            scene = graph_scene(app)
            if app.selected_id in scene.boxes:
                self.go(app, scene.map_neighbor(app.selected_id, event))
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
        elif event == "left":
            app.left()
        elif event == "right":
            if not app.selected_row().reference:
                app.right()
            else:
                app.message = "Shared reference · Enter opens here · g for original"
        elif event in ("page-up", "page-down") and not self.tree_focus:
            self.pan_by(0, 5 if event == "page-down" else -5)
        elif event in ("[", "]"):
            self.pan_by(12 if event == "]" else -12, 0)
        else:
            return False
        self.tree_scroll = False
        return True

    def wheel(self, app, event, width, height):
        editing = split_card(app)
        layout = self.layout(width, height, editing)
        app = self.overlay.view(app)
        if event.x < layout.tree:
            self.tree_scroll = True
            self.top = max(0, min(self.top + event.dy, max(0, len(app.rows()) - layout.bottom + 8)))
        elif not editing and not self.assistant and 3 <= event.y < layout.bottom - layout.nearby:
            self.pan_by(4 * event.dx, event.dy)
