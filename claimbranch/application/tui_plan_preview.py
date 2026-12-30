"""Paint proposed tests without adding proposals to navigation or saved state."""

from copy import copy

from .tui_graph import graph_scene, paint_scene
from .tui_model import excerpt


def _card(frame, card, x, y, width, height):
    for row in range(y, y + height):
        frame.fill(row, x, width, 'body')
        frame.put(row, x, '┆', 'warning')
        frame.put(row, x + width - 1, '┆', 'warning')
    frame.put(y, x, '┌' + '┄' * (width - 2) + '┐', 'warning')
    frame.put(y, x + 2, card.heading, 'warning', width - 4)
    frame.put(y + height - 1, x, '└' + '┄' * (width - 2) + '┘', 'warning')
    lines = excerpt(' '.join(card.title.split()) or 'Untitled plan', width - 4, height - 2)
    for i, text in enumerate(lines, 1):
        frame.put(y + i, x + 2, text, 'body', width - 4)
    frame.proposal_hits[card.id] = x, y, width, height


def _layout(ui, app, card):
    # A bounded drawing copy only. Never give it to the tree, CLI or controller.
    key = app.graph_revision, card.id, card.anchor
    if getattr(ui, '_plan_layout_key', None) != key:
        g = copy(app)
        body = {'objective': card.title, 'claim_id': card.anchor, 'status': 'planned'}
        node = {'id': card.id, 'kind': 'experiment-plan', 'content': body, 'draft': True}
        edge = {
            'source_id': card.id,
            'target_id': card.anchor,
            'key': card.id,
            'type': card.relation,
            'scientific': False,
            'draft': True,
            'rationale': None,
            'record_id': None,
        }
        g.view = {
            **app.view,
            'nodes': [*app.view['nodes'], node],
            'relations': [*app.view['relations'], edge],
        }
        g.nodes = {**app.nodes, card.id: node}
        g.native_plan_targets = ()
        g._label_overrides = {k: app.node_label(k) for k in app.nodes}
        g._build_outline()
        g.selected_id, g.selected_path = card.id, g._paths[card.id]
        g.reading_relation = False
        ui._plan_layout_key, ui._plan_layout = key, g
    g = ui._plan_layout
    g.graph_size, g.density, g.graph_spacing = app.graph_size, app.density, app.graph_spacing
    g.nodes[card.id]['content']['objective'] = card.title or 'Untitled plan'
    return g, graph_scene(g)


def paint_prediction(ui, frame, app, cards, left, top, width, height):
    """Use the post-add layout when all cards fit and no navigation would be lost."""
    if (
        len(cards) != 1
        or not cards[0].plan
        or cards[0].anchor != app.selected_id
        or cards[0].id in app.nodes
        or not ui.follow
        or app.collapsed
        or app.search
        or app.reading_relation
        or width < 56
        or len(app.nodes) > 32
    ):
        ui._plan_layout_key = ui._plan_layout = None
        return False
    card = cards[0]
    layout, scene = _layout(ui, app, card)
    if scene.width > width or scene.height > height:
        return False
    paint_scene(frame, layout, scene, left, top, width, height, 0, 0, proposal=card.id)
    box = scene.boxes[card.id]
    frame.graph_hits.pop(card.id, None)
    _card(frame, card, left + box.x, top + box.y, box.width, box.height)
    return True


def stack_plans(frame, cards, left, top, width, height):
    """Only occupy a clear vertical corridor. Never infer an endpoint from a fold."""
    occupied = list(frame.graph_hits.values())
    for card in cards:
        if not card.plan or card.anchor not in frame.graph_hits:
            continue
        ax, ay, aw, ah = frame.graph_hits[card.anchor]
        siblings = [c for c in cards if c.plan and c.anchor == card.anchor]
        pair = len(siblings) > 1 and width >= 50 and aw >= 26
        w = min(40, width - 1, min(aw - 4, (width - 2) // 2) if pair else width)
        if w < 23 or aw < 5:
            continue
        x = min(ax, left + width - w)
        if pair:
            x = min(ax, left + width - 2 * w - 1) + (w + 1) * (siblings.index(card) % 2)
        for below in (True, False):
            room = top + height - ay - ah if below else ay - top
            if room < 5:
                continue
            gap = min(3, max(2, room - 4))
            h = min(4, room - gap)
            y = ay + ah + gap if below else ay - gap - h
            first = ay + ah if below else y
            if any(
                x < ox + ow and x + w > ox and first < oy + oh and first + h + gap > oy
                for ox, oy, ow, oh in occupied
            ):
                continue
            if any(
                ch != ' ' for row in frame.cells[first : first + h + gap] for ch, _ in row[x : x + w]
            ):
                continue
            mid = max(x + 1, min(ax + aw // 2, x + w - 9))
            if mid <= ax or mid >= ax + aw - 1:
                continue
            start = ay + ah if below else ay - 1
            step = 1 if below else -1
            frame.put(start, mid, '▲' if below else '▼', 'warning')
            for i in range(1, gap):
                frame.put(start + i * step, mid, '┆', 'warning')
            frame.put(start + step, mid + 2, card.relation, 'warning')
            _card(frame, card, x, y, w, h)
            occupied.append((x, first, w, gap + h))
            break
