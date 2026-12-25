"""Private navigation overlays. The recorded workspace never acquires a draft node."""

from collections import deque
from copy import copy
from dataclasses import dataclass

from claimbranch.core.canonical import ContractError
from .playground import link_key

PREFIX = "@draft/"


@dataclass(frozen=True)
class Patch:
    owner: tuple
    # For each changed row keep both values and positions, so undo restores
    # the exact ordering without copying the entire private project.
    changes: tuple

    @staticmethod
    def rows(owner, name, items):
        return {
            (link_key(owner[0], row) if name == "links" else row["id"]): (i, row)
            for i, row in enumerate(items)
        }

    @classmethod
    def between(cls, owner, before, after):
        changes = []
        for name in ("types", "templates", "branches", "cards", "links"):
            a, b = (cls.rows(owner, name, s[name]) for s in (before, after))
            for k in a.keys() | b.keys():
                if k not in a or k not in b or a[k][1] != b[k][1]:
                    changes.append((name, k, a.get(k), b.get(k)))
        return cls(owner, tuple(changes))

    def apply(self, owner, state, redo):
        if owner != self.owner:
            raise ContractError("That action belongs to a different project or graph.")
        result = dict(state)
        insertions = {}
        for name, k, before, after in self.changes:
            actual = self.rows(owner, name, state[name]).get(k)
            expected, target = (before, after) if redo else (after, before)
            if (actual and actual[1]) != (expected and expected[1]):
                raise ContractError("Private work changed. Reopen this card before editing it.")
            if name not in insertions:
                result[name] = list(state[name])
                insertions[name] = []
            if actual:
                result[name].remove(actual[1])
            if target:
                insertions[name].append(target)
        for name, additions in insertions.items():
            for i, row in sorted(additions, key=lambda v: v[0]):
                result[name].insert(i, row)
        from .playground import validate_playground

        return validate_playground(result)


class History:
    def __init__(self):
        self.past = deque(maxlen=32)
        self.future = deque(maxlen=32)

    def remember(self, patch):
        if patch.changes:
            self.past.append(patch)
            self.future.clear()

    def move(self, owner, state, save, redo):
        source, target = (self.future, self.past) if redo else (self.past, self.future)
        if not source:
            raise ContractError("Nothing to redo." if redo else "Nothing to undo.")
        patch = source[-1]
        updated = patch.apply(owner, state, redo)
        save(updated)
        target.append(source.pop())


class Overlay:
    def __init__(self):
        self.owner = None
        self.basis = None
        self.selection = None
        self.folded = set()
        self.graph = None

    def choose(self, key):
        self.selection = (PREFIX + key,) if key else None

    def current(self, app):
        recovery = getattr(app, "recovery", None)
        if not getattr(recovery, "personal_project", False):
            return None
        return recovery, app.episode_id, app.ref

    def selected(self, app):
        if self.owner == self.current(app) and self.selection:
            return self.selection[-1].removeprefix(PREFIX)
        return None

    def view(self, app):
        owner = self.current(app)
        if owner != self.owner:
            self.__init__()
            self.owner = owner
        if not owner:
            return app
        project = app.recovery.project
        if self.basis != (project, app.graph_revision):
            self.basis = project, app.graph_revision
            self.graph = self.build(app, project.playground)
        graph = self.graph
        if graph is None:
            self.selection = None
            return app
        graph.collapsed = app.collapsed | self.folded
        graph.message = app.message
        graph.viewport_height = getattr(app, "viewport_height", 24)
        graph.native_proposal_cards = getattr(app, "native_proposal_cards", ())
        graph.native_plan_count = getattr(app, "native_plan_count", 0)
        if self.selection and self.selection[-1] not in graph.nodes:
            self.selection = None
        if self.selection:
            self.selection = (
                self.selection
                if self.selection in graph._row_by_path
                else graph._paths[self.selection[-1]]
            )
            graph.collapsed.difference_update(self.selection[:-1])
        graph.selected_path = self.selection or app.selected_path
        graph.selected_id = graph.selected_path[-1]
        return graph

    def sync(self, app, graph):
        if graph is app:
            return
        app.message = graph.message
        app.collapsed = graph.collapsed.intersection(app.nodes)
        self.folded = graph.collapsed - app.collapsed
        if graph.selected_id.startswith(PREFIX):
            self.selection = graph.selected_path
        else:
            self.selection = None
            if graph.selected_path != app.selected_path:
                path = (
                    graph.selected_path
                    if graph.selected_path in app._row_by_path
                    else app._paths[graph.selected_id]
                )
                app.select(graph.selected_id, path=path)

    def build(self, app, state):
        if not state:
            return None
        owner = app.episode_id, app.ref
        cards = [v for v in state["cards"] if (v["episode"], v["ref"]) == owner]
        if not cards:
            return None
        graph = copy(app)
        graph.trail = []
        graph._children = {}
        graph._label_overrides = {k: app.node_label(k) for k in app.nodes}
        graph._kind_overrides = {}
        graph.view = {
            **app.view,
            "nodes": list(app.view["nodes"]),
            "relations": list(app.view["relations"]),
        }
        types = {v["id"]: v["name"] for v in state["types"]}
        missing = {}
        for row in state["links"]:
            if (row["episode"], row["ref"]) != owner:
                continue
            target = row["target"]
            if target["kind"] == "record" and target["id"] not in app.nodes:
                missing.setdefault(row["source"]["id"], []).append(target["id"])
                continue
            peer = target["id"] if target["kind"] == "record" else PREFIX + target["id"]
            graph.view["relations"].append(
                dict(
                    key=repr(link_key(app.view["project_id"], row)),
                    source_id=PREFIX + row["source"]["id"],
                    target_id=peer,
                    type="related-to",
                    scientific=False,
                    draft=True,
                    rationale="",
                )
            )
        for i, card in enumerate(cards, 1):
            key = PREFIX + card["id"]
            graph._label_overrides[key] = f"D{i}"
            graph._kind_overrides[key] = "DRAFT · " + types.get(card["type_id"], "Idea")
            text = card["markdown"] or card["title"]
            if card["id"] in missing:
                text = "Missing record · " + ", ".join(missing[card["id"]]) + " · r Repair\n" + text
            graph.view["nodes"].append(
                dict(
                    id=key,
                    kind="interpretation",
                    draft=True,
                    content=dict(title=card["title"], statement=text),
                )
            )
        graph.nodes = {n["id"]: n for n in graph.view["nodes"]}
        graph._build_outline()
        return graph
