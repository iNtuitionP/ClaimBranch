"""A cell-based graph canvas over the existing read-only paper projection."""
from dataclasses import dataclass
import re

from .tui_model import cell_width, char_width, clip, excerpt, wrap
from .tui_cards import overview_copy


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    width: int
    height: int
    relation_rows: int = 0

    @property
    def center(self):
        return self.x + self.width // 2, self.y + self.height // 2

    def beside(self, x, y):
        return ((x in (self.x - 1, self.x + self.width) and self.y < y < self.y + self.height - 1)
                or (y in (self.y - 1, self.y + self.height) and self.x < x < self.x + self.width - 1))

    def outward(self, point):
        x, y = point
        return ((-1, 0) if x < self.x else (1, 0) if x >= self.x + self.width else
                (0, -1) if y < self.y else (0, 1))


@dataclass(frozen=True)
class Route:
    edge: dict
    points: tuple
    label_x: int
    label_width: int


def relation_phrase(edge, node_id, other_label):
    """Read the recorded edge from the card owner's perspective."""
    from claimbranch.core.graph_vocabulary import relation_label
    active = relation_label(edge['type'], node_id == edge['source_id'])
    return f"{active} {other_label}" + (' · draft' if edge.get('draft') else '')


def node_heading(app, key, budget=27):
    label = app.evidence_label(key) if app.nodes[key]['kind'] == 'observation' else app.node_label(key) + ' ' + app.kind(key)
    if app.nodes[key]['kind'] == 'experiment-plan':
        label = app.node_label(key) + ' UNRUN PLAN'
    needs_draft_label = app.nodes[key].get('draft') and not app.kind(key).startswith('DRAFT · ')
    if needs_draft_label:
        label = app.node_label(key) + ' DRAFT ' + ('UNRUN PLAN' if app.nodes[key]['kind'] == 'experiment-plan' else app.kind(key))
    if app._row_by_path[app._paths[key]].unlinked:
        label = ('! ' if app.density == 'compact' else 'UNLINKED / ') + label
    fold = '▸ ' if key in app.collapsed and app.children(key) and not app.search else ''
    if key in getattr(app, 'native_plan_targets', ()):
        fold += '+ '
    heading = ' ' + app.marker(key) + fold + label
    if cell_width(heading) > budget:
        # Long aliases cannot push scientific kind/draft/unrun state off-card.
        state = (('! ' if app.density == 'compact' else 'UNLINKED / ')
                 if app._row_by_path[app._paths[key]].unlinked else '')
        state += 'DRAFT ' if needs_draft_label else ''
        state += 'UNRUN PLAN' if app.nodes[key]['kind'] == 'experiment-plan' else app.kind(key)
        if app.nodes[key]['kind'] == 'observation':
            state += ' · ' + app.evidence_label(key).split(' · ', 1)[1]
        prefix = ' ' + app.marker(key) + fold + state + ' '
        heading = prefix + clip(app.node_label(key), max(1, budget - cell_width(prefix)))
    return heading


def header_relations(heading, phrases, width):
    """Keep whole phrases beside the title, or in its reserved continuation band."""
    placements, row = [], 0
    for index, (text, style) in enumerate(phrases):
        if index == 0 and cell_width(heading + ' · ' + text) <= width:
            placements.append((cell_width(heading), 0, ' · ' + text, style))
        else:
            for line in wrap(text, width):
                row += 1
                placements.append((0, row, line, style))
    return placements


def relation_lines(app, scene, node_id, focused_edges):
    """Preserve full phrases and each recorded parallel relation."""
    if node_id == app.selected_id:
        return []
    lines = []
    for route in scene.routes:
        edge = route.edge
        if edge['key'] not in focused_edges or node_id not in (edge['source_id'], edge['target_id']):
            continue
        other = edge['target_id'] if node_id == edge['source_id'] else edge['source_id']
        style = edge['type'] if edge['scientific'] else 'accent'
        lines.append((relation_phrase(edge, node_id, app.node_label(other)), style))
    return lines


def shared_stubs(scene, bounds):
    """Only a common recorded port's first leg can form a visible fork."""
    px, py, width, height = bounds
    groups = {}
    for route in scene.routes:
        for key, points in ((route.edge['source_id'], route.points),
                            (route.edge['target_id'], tuple(reversed(route.points)))):
            groups.setdefault((key, points[0]), []).append((route.edge['key'], points))
    shared = {}
    for members in groups.values():
        if len(members) < 2:
            continue
        cells = {}
        for key, points in members:
            a = points[0]
            b = next((point for point in points if point != a), a)
            for x in range(max(px, min(a[0], b[0])), min(px + width - 1, max(a[0], b[0])) + 1):
                for y in range(max(py, min(a[1], b[1])), min(py + height - 1, max(a[1], b[1])) + 1):
                    cells.setdefault((x, y), set()).add(key)
        for point, keys in cells.items():
            if len(keys) > 1:
                shared.setdefault(point, []).append(frozenset(keys))
    return shared


@dataclass(frozen=True)
class Scene:
    boxes: dict
    routes: tuple
    width: int
    height: int
    navigation_boxes: dict | None = None

    def endpoint_counts(self):
        counts = {}
        for route in self.routes:
            for key, point in ((route.edge['source_id'], route.points[0]),
                               (route.edge['target_id'], route.points[-1])):
                counts[(key, point)] = counts.get((key, point), 0) + 1
        return counts

    def focus(self, node_id, edge_key=None):
        """Only recorded, direct connections brighten; no transitive inference."""
        nodes, edges = {node_id}, set()
        for route in self.routes:
            edge = route.edge
            if (edge["key"] == edge_key if edge_key is not None else
                    node_id in (edge["source_id"], edge["target_id"])):
                nodes.update((edge["source_id"], edge["target_id"]))
                edges.add(edge["key"])
        return nodes, edges

    def map_neighbor(self, node_id, direction):
        """Move within a column or to the closest row in the adjacent column."""
        boxes = self.navigation_boxes if self.navigation_boxes is not None else self.boxes
        origin = boxes[node_id]
        x, y = origin.center
        candidates = []
        for key, box in boxes.items():
            dx, dy = box.center[0] - x, box.center[1] - y
            if direction in ("left", "right"):
                if (direction == "left" and dx < 0) or (direction == "right" and dx > 0):
                    candidates.append((abs(dx), abs(dy), key))
            else:
                # Side-by-side cards can differ by a row without being stacked.
                if direction == "up" and box.y + box.height > origin.y:
                    continue
                if direction == "down" and box.y < origin.y + origin.height:
                    continue
                candidates.append((dx != 0, dx * dx + 4 * dy * dy, key))
        return min(candidates)[-1] if candidates else node_id

    def neighbor(self, node_id, direction):
        boxes = self.navigation_boxes if self.navigation_boxes is not None else self.boxes
        x, y = boxes[node_id].center
        vx, vy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[direction]
        candidates = []
        for key, box in boxes.items():
            dx, dy = box.center[0] - x, box.center[1] - y
            if dx * vx + dy * vy > 0:
                candidates.append(((dx / 2) ** 2 + dy ** 2, key))
        return min(candidates)[1] if candidates else node_id


def _track_overlap(index,cache,fixed,low,high):
    """Sum inclusive overlap lengths with earlier tracks on this one axis.

    Piecewise coverage integration preserves the prior routing score without
    rescanning every unrelated route for each candidate bend.
    """
    from bisect import bisect_right
    intervals=index.get(fixed,())
    if not intervals:return 0
    cached=cache.get(fixed)
    if cached is None or cached[0]!=len(intervals):
        events={}
        for start,end in intervals:
            events[start]=events.get(start,0)+1;events[end+1]=events.get(end+1,0)-1
        positions=sorted(events);areas=[];levels=[];area=level=0;last=positions[0]
        for pos in positions:
            area+=(pos-last)*level;areas.append(area);level+=events[pos];levels.append(level);last=pos
        cached=(len(intervals),positions,areas,levels);cache[fixed]=cached
    _,positions,areas,levels=cached
    def integral(point):
        i=bisect_right(positions,point)-1
        return 0 if i<0 else areas[i]+levels[i]*(point-positions[i])
    return integral(high+1)-integral(low)


def _card_wrap(app, text, width):
    """Bounded source/width cache; focus and wheel reads never rewrap old text."""
    cache = getattr(app, '_card_wrap_cache', None)
    if cache is None:
        cache = app._card_wrap_cache = {}
    key = (text, width)
    if key not in cache:
        if len(cache) >= max(128, 4 * len(app.nodes)):
            cache.pop(next(iter(cache)))
        cache[key] = tuple(wrap(text, width))
    return list(cache[key])


def measurement_match(content, text):
    value = content.get('value')
    unit = (content.get('metric') or {}).get('unit')
    if value is not None and unit:
        literal = re.escape(f'{value} {unit}')
        return re.search(r'(?<!\d[ ,])(?<![\w.+−-])' + literal + r'(?![\w/])', text)


def card_lines(app, key, width, *, expanded=None):
    if expanded is None:
        expanded = key == app.selected_id
    compact = app.density == 'compact'
    copy = overview_copy(app, key) if compact and not expanded else None
    content = app.nodes[key]['content']
    lines = list(copy) if copy else _card_wrap(app, app.caption(key), width - 4)
    if app.nodes[key]['kind'] == 'manuscript-anchor' and app.graph_title(key) != app.title(key):
        lines = _card_wrap(app, app.graph_title(key), width - 4)
    elif expanded and content.get('title'):
        original = content.get('statement') or content.get('objective') or content.get('question')
        if original and original != content['title']:
            lines = [clip(content['title'], width - 4)] + _card_wrap(app, original, width - 4)
    note_rows = int(bool(app.note(key).strip() and not compact))
    source_rows = (max(2, app.graph_size[1] - 2 - note_rows) if expanded
                   else (2 if compact else 4) - note_rows)
    if expanded and app.graph_root:
        # The local lens reserves space for the other endpoints.
        source_rows = min(source_rows, 6 - note_rows)
    extra = None
    if not copy:
        metric = content.get('metric') or {}
        if app.nodes[key]['kind'] == 'observation' and content.get('value') is not None:
            extra = str(content['value']) + (' ' + metric['unit'] if metric.get('unit') else ' · unit not recorded')
            # Suppress only an exact, visible measurement. A rounded, signed
            # or corrected value must not disappear behind a similar number.
            if expanded:
                visible = lines if len(lines) <= source_rows else lines[:source_rows - 1]
                if measurement_match(content, ' '.join(visible)):
                    extra = None
        elif content.get('measurement'):
            table = content['measurement']
            extra = f"{len(table.get('rows', []))} rows × {len(table.get('columns', []))} columns · d read"
        elif content.get('conditions') and len(lines) < source_rows:
            extra = content['conditions']
    # A compact observation keeps its subject before optional detail. Exact
    # values remain in focused source and the full reader, never fabricated.
    if not expanded and len(lines) >= source_rows:
        extra = None
    limit = source_rows - bool(extra)
    if len(lines) > limit:
        lines[limit - 1] = clip(lines[limit - 1], width - 5, ellipsis=False).rstrip() + "…"
    lines = lines[:limit]
    if extra: lines.append(clip(extra, width - 4))
    return lines


def graph_scene(app):
    rows = app.graph_rows()
    allowed = app.graph_ids()
    ranks = {}
    records = {}
    for row in rows:
        if row.node_id not in allowed:
            continue
        ranks[row.node_id] = min(ranks.get(row.node_id, row.depth), row.depth)
    # Display ownership cannot suppress a cross-link between visible endpoints.
    records = {edge['key']: edge for edge in app.view['relations']
               if edge['source_id'] in ranks and edge['target_id'] in ranks}
    levels = {rank: index for index, rank in enumerate(sorted(set(ranks.values())))}
    ranks = {key: levels[rank] for key, rank in ranks.items()}
    columns = {}
    for key, rank in ranks.items():
        columns.setdefault(rank, []).append(key)
    available_w, available_h = app.graph_size
    extra_gap = 2 if app.graph_spacing == 'spacious' else 0
    minimum_vertical_gap = 3 + extra_gap
    count = max(1, len(columns))
    # Compact base geometry is independent of focus. Spare lane width lets the
    # selected card grow without moving other argument columns.
    card_w = max(24, min(30, (available_w - (count - 1) * 8 - 6) // count))
    gap_x = (max(8, min(16, (available_w - count * card_w - 6) // (count - 1)))
             if count > 1 else 8)
    if getattr(app, 'argument', None) and available_h < 12:
        # A short viewport needs wider lines. Reserve the corridor before
        # selection so navigation never moves an unrelated column.
        gap_x = 16
    labels = {key: app.node_label(key) for key in ranks}
    headings = {key: node_heading(app, key, card_w - 3) for key in ranks}
    # Canonical type/draft labels are never clipped to force a nominal fit.
    # The readability floor depends on content, never on selected/focused state.
    card_w = max(card_w, min(48, max((cell_width(text) + 3 for text in headings.values()), default=0)))
    heights = {key: max(4, 2 + len(card_lines(app, key, card_w, expanded=False)) +
                           bool(app.note(key).strip() and app.density != 'compact')) for key in ranks}
    # Leave a routing corridor as well as the next column's arrow/port cells.
    focus_width = min(card_w + min(10, gap_x - 6), max(card_w, available_w))
    focus_height = (max(heights[app.selected_id], 2 + len(card_lines(app, app.selected_id, focus_width)) +
                        bool(app.note(app.selected_id).strip() and app.density != 'compact'))
                    if app.selected_id in ranks else 0)
    scene_key = (tuple(heights.items()), tuple(ranks.items()), card_w, gap_x, available_h, app.graph_spacing, app.density, app.lens, tuple(labels.items()), tuple(headings.items()),
                 app.selected_id, focus_width, focus_height,
                 tuple((key, id(edge), edge['source_id'], edge['target_id'], edge['type'], edge['scientific'])
                       for key, edge in records.items()))
    if getattr(app, '_scene_key', None) == scene_key:
        return app._scene
    reserved = dict.fromkeys(ranks, 0)
    stacked_pairs = {frozenset((edge['source_id'], edge['target_id'])) for edge in records.values()
                     if edge['source_id'] != edge['target_id'] and ranks[edge['source_id']] == ranks[edge['target_id']]}
    def between(first, second, gap):
        return max(gap, minimum_vertical_gap) if frozenset((first, second)) in stacked_pairs else gap
    def group_height(keys, gap, *, bound=False):
        base = sum(heights[key] for key in keys)
        if bound:
            # Alignment may reorder a column; reserve enough room before its
            # neighbors are placed, without changing geometry on selection.
            count = min(len(keys) - 1, sum(pair <= set(keys) for pair in stacked_pairs))
            return base + (len(keys) - 1) * gap + count * max(0, minimum_vertical_gap - gap)
        return base + sum(between(a, b, gap) for a, b in zip(keys, keys[1:]))
    gap_y = ((2 if max((group_height(keys, 2, bound=True) for keys in columns.values()), default=0) + 2 <= available_h
              else 1) if app.density == 'compact' else 4) + extra_gap
    area_h = max((group_height(keys, gap_y, bound=True) for keys in columns.values()), default=0)
    boxes = {}
    for rank, keys in sorted(columns.items()):
        def alignment(key):
            adjacent = [boxes[other].center[1] for edge in records.values()
                        if key in (edge["source_id"], edge["target_id"])
                        for other in (edge["source_id"], edge["target_id"])
                        if other != key and other in boxes]
            return sum(adjacent) / len(adjacent) if adjacent else area_h / 2
        keys.sort(key=alignment)
        group_h = group_height(keys, gap_y)
        next_y = (1 if area_h + 2 <= available_h else 0) + (area_h - group_h) // 2
        for index, key in enumerate(keys):
            node_h = heights[key]
            boxes[key] = Box(1 + rank * (card_w + gap_x), next_y, card_w, node_h, reserved[key])
            next_y += node_h + (between(key, keys[index + 1], gap_y) if index + 1 < len(keys) else 0)

    navigation_boxes = boxes.copy()
    if app.selected_id in boxes:
        chosen = boxes[app.selected_id]
        extra_height = focus_height - chosen.height
        boxes[app.selected_id] = Box(chosen.x, chosen.y, focus_width, focus_height)
        for key, box in navigation_boxes.items():
            if box.x == chosen.x and box.y > chosen.y:
                boxes[key] = Box(box.x, box.y + extra_height, box.width, box.height)
        area_h = max(box.y + box.height for box in boxes.values())

    # Match the vertical order of the opposite endpoints before allocating
    # ports. Parallel types still get individual routes/identities.
    ports, groups, vertical = {}, {}, set()
    directions = {(edge['source_id'], edge['target_id']) for edge in records.values()}
    for edge in records.values():
        source, target = boxes[edge['source_id']], boxes[edge['target_id']]
        if (source.x == target.x and (edge['target_id'], edge['source_id']) not in directions and not any(
                box.x == source.x and min(source.y, target.y) < box.y < max(source.y, target.y)
                for box in boxes.values())):
            vertical.add(edge['key'])
        for key, other in ((edge["source_id"], edge["target_id"]), (edge["target_id"], edge["source_id"])):
            if edge['key'] in vertical:
                side = 'bottom' if boxes[key].y < boxes[other].y else 'top'
            else:
                side = 'right' if boxes[key].x <= boxes[other].x else 'left'
            groups.setdefault((key, side), []).append((boxes[other].center[1], edge['key'], key == edge['target_id']))
    for (key, side), edges in groups.items():
        # Top/bottom ports retain their base-column alignment on enlargement.
        extent = card_w if side in ('top', 'bottom') else boxes[key].height
        positions = list(range(1, extent - 1))
        if side in ('top', 'bottom'):
            size = min(len(positions), max(1, 2 * len(edges) - 1))
            start = (len(positions) - size) // 2
            positions = positions[start:start + size]
        # A shared port may combine parallel routes, but never opposing
        # directions: its target arrow must not hide an outgoing connection.
        incoming = [edge for edge in edges if edge[2]]
        outgoing = [edge for edge in edges if not edge[2]]
        batches = [(edges, positions)]
        if incoming and outgoing:
            halves = sorted((incoming, outgoing), key=lambda items: sum(e[0] for e in items) / len(items))
            split = len(positions) // 2
            batches = [(halves[0], positions[:split]), (halves[1], positions[split:])]
        for batch, slots in batches:
            for index, (_, edge_key, _) in enumerate(sorted(batch)):
                offset = slots[index * (len(slots) - 1) // max(1, len(batch) - 1)]
                box = boxes[key]
                ports[(key, edge_key)] = {
                    'left': (box.x - 1, box.y + offset), 'right': (box.x + box.width, box.y + offset),
                    'top': (box.x + offset, box.y - 1), 'bottom': (box.x + offset, box.y + box.height),
                }[side]
    pairs, routes = {}, []
    column_right = {rank: max(boxes[key].x + boxes[key].width for key in keys)
                    for rank, keys in columns.items()}
    horizontal_tracks,vertical_tracks,h_cache,v_cache={},{},{},{}
    def congestion(candidate, middle):
        horizontal = vertical_overlap = 0
        for first, last in zip(candidate, candidate[1:]):
            if first == last:
                continue
            if first[1] == last[1]:
                low, high = sorted((first[0], last[0]))
                horizontal += _track_overlap(horizontal_tracks, h_cache, first[1], low, high)
            else:
                low, high = sorted((first[1], last[1]))
                vertical_overlap += _track_overlap(vertical_tracks, v_cache, first[0], low, high)
        return horizontal + vertical_overlap, horizontal, len(candidate), sum(abs(x - middle) for x, _ in candidate[1:-1])

    def right_lanes(rank):
        low = column_right[rank] + 1
        high = boxes[columns[rank + 1][0]].x - 2 if rank + 1 in columns else low + 4
        lanes = list(range(low, high))
        return (sorted({lanes[round(i * (len(lanes) - 1) / 7)] for i in range(8)})
                if len(lanes) > 8 else lanes)

    def outer_lanes(key, port):
        rank = ranks[key]
        if port[0] > boxes[key].x:
            return right_lanes(rank)
        return right_lanes(rank - 1) if rank else [boxes[key].x - 3]

    for edge in sorted(records.values(), key=lambda edge: (not edge["scientific"], edge["key"])):
        source, target = boxes[edge["source_id"]], boxes[edge["target_id"]]
        pair = tuple(sorted((edge["source_id"], edge["target_id"])))
        lane = pairs.get(pair, 0)
        pairs[pair] = lane + 1
        points = []
        for key, box, other in ((edge["source_id"], source, target), (edge["target_id"], target, source)):
            points.append(ports[(key, edge['key'])])
        start, end = points
        if edge['key'] in vertical:
            mid_y = (start[1] + end[1]) // 2
            path = (start, end) if start[0] == end[0] else (start, (start[0], mid_y), (end[0], mid_y), end)
            label_x, label_width = min(start[0], end[0]) + 2, card_w // 2
        elif source.x == target.x:
            trunk = column_right[ranks[edge['source_id']]] + 2 + lane % 2
            choices = [(start, (x, start[1]), (x, end[1]), end)
                       for x in right_lanes(ranks[edge['source_id']])]
            path = min(choices, key=lambda candidate: congestion(candidate, trunk))
            label_x, label_width = source.x + source.width + 1, gap_x - 2
        elif abs(ranks[edge["source_id"]] - ranks[edge["target_id"]]) == 1:
            # Every route uses the lane outside the widest card in the column,
            # including an enlarged third node between its two endpoints.
            left_rank = min(ranks[edge['source_id']], ranks[edge['target_id']])
            low = column_right[left_rank]
            high = max(source.x, target.x) - 1
            middle = (low + high) // 2
            lanes = right_lanes(left_rank)
            choices = [(start, (column, start[1]), (column, end[1]), end)
                       for column in lanes]
            path = min(choices, key=lambda candidate: congestion(candidate, middle))
            if congestion(path, middle)[0] and abs(start[1] - end[1]) > 1:
                middle_y = (start[1] + end[1]) // 2
                detours = [(start, (sx, start[1]), (sx, middle_y), (tx, middle_y), (tx, end[1]), end)
                           for sx in lanes for tx in lanes if sx != tx]
                path = min([path, *detours], key=lambda candidate: congestion(candidate, middle))
            label_x = low + 1
            label_width = max(1, high - low - 2)
        else:
            # Long connections travel outside the node rows, never through an
            # intermediate box. The endpoints and direction remain recorded.
            lower = area_h + 3 + len(routes) % 4
            choices = [(start, (sx, start[1]), (sx, lower), (tx, lower), (tx, end[1]), end)
                       for sx in outer_lanes(edge['source_id'], start)
                       for tx in outer_lanes(edge['target_id'], end)]
            path = min(choices, key=lambda candidate: congestion(candidate, (start[0] + end[0]) // 2))
            sx, tx = path[1][0], path[-2][0]
            label_x, label_width = min(sx, tx), max(2, abs(tx - sx))
        routes.append(Route(edge, path, label_x, label_width))
        for a,b in zip(path,path[1:]):
            if a==b:continue
            horizontal=a[1]==b[1];index=horizontal_tracks if horizontal else vertical_tracks
            fixed=a[1] if horizontal else a[0];start,end=sorted((a[0],b[0]) if horizontal else (a[1],b[1]))
            index.setdefault(fixed,[]).append((start,end))
    width = max([box.x + box.width + 1 for box in boxes.values()] +
                [x + 2 for route in routes for x, _ in route.points], default=1)
    height = max([box.y + box.height + 1 for box in boxes.values()] +
                 [y + 2 for route in routes for _, y in route.points], default=1)
    app._scene_key = scene_key
    app._scene = Scene(boxes, tuple(routes), width, height, navigation_boxes)
    return app._scene


def move_graph(app, direction):
    scene = graph_scene(app)
    if app.selected_id in scene.boxes:
        app.select(scene.neighbor(app.selected_id, direction))


def stroke_glyph(bits):
    return {1: "│", 4: "│", 5: "│", 2: "─", 8: "─", 10: "─",
            3: "└", 6: "┌", 9: "┘", 12: "┐", 7: "├", 11: "┴", 13: "┤", 14: "┬", 15: "┼"}.get(bits, "·")


def visible_stroke(contributions, focused_edges, selected_edge, shared=()):
    """One real route passes over others; independent turns never form a junction."""
    key = max(contributions, key=lambda key: (key == selected_edge, key in focused_edges,
              contributions[key] in (2, 8, 10), key))
    active = set(contributions) & focused_edges or set(contributions)
    if selected_edge not in contributions and len(active) > 1 and any(active <= group for group in shared):
        bits = 0
        for member in active:
            bits |= contributions[member]
        return key, stroke_glyph(bits)
    return key, stroke_glyph(contributions[key])


def draw_authoring_controls(frame, app, x, y, width):
    from .tui_actions import graph_authoring_actions
    buttons = [(action.key, action.title, action.unavailable) for action in graph_authoring_actions(app)]
    pending = getattr(app, 'native_plan_count', 0)
    if pending:
        buttons.append(('llm-review', f'Proposals {pending}', ''))
    row, col = y, x
    frame.fill(row, x, width, 'body')
    for action, title, unavailable in buttons:
        label = f'[{title}]'
        if col + len(label) > x + width:
            row, col = row + 1, x
            frame.fill(row, x, width, 'body')
        frame.put(row, col, label, 'muted' if unavailable else 'warning' if action == 'llm-review' else 'accent')
        frame.graph_control_hits.append((action, label, col, row, len(label)))
        col += len(label) + 1
    return row - y


def draw_proposal_cards(frame, app, x, y, width, height, cards=None):
    """Only paint in empty graph cells. The annotation never enters the graph scene."""
    occupied = [*frame.graph_hits.values(), *frame.proposal_hits.values()]
    overflow = {}
    for card in (getattr(app, 'native_proposal_cards', ()) if cards is None else cards):
        if card.id in frame.proposal_hits:
            continue
        anchor = frame.graph_hits.get(card.anchor)
        if anchor is None:
            continue
        ax, ay, aw, ah = anchor
        card_width = 26
        card_height = 5
        choices = ((ax + aw + 4, ay), (ax - card_width - 4, ay),
                   (ax, ay + ah + 1), (ax, ay - card_height - 1))
        for left, top in choices:
            right, bottom = left + card_width, top + card_height
            if left < x or right > x + width or top < y or bottom > y + height:
                continue
            if any(left < ox + ow and right > ox and top < oy + oh and bottom > oy
                   for ox, oy, ow, oh in occupied):
                continue
            if any(char != ' ' for row in frame.cells[top:bottom] for char, _ in row[left:right]):
                continue
            label = clip(card.heading, card_width - 4)
            title = ' '.join(card.title.split())
            lines = excerpt(title, card_width - 4, 2)
            citation = app.node_label(card.anchor)
            info = ('Citation · ' + citation if not card.relation else
                    citation + ' → ' + card.relation if card.from_anchor else
                    card.relation + ' → ' + citation)
            frame.put(top, left, '┌' + '┄' * (card_width - 2) + '┐', 'warning')
            frame.put(top, left + 2, label, 'warning', card_width - 4)
            for offset, line in enumerate([*lines, *([''] * (2 - len(lines))), info], 1):
                frame.put(top + offset, left, '┆', 'warning')
                frame.put(top + offset, right - 1, '┆', 'warning')
                frame.put(top + offset, left + 2, line, 'body' if offset < 3 else 'warning', card_width - 4)
            frame.put(bottom - 1, left, '└' + '┄' * (card_width - 2) + '┘', 'warning')
            frame.proposal_hits[card.id] = left, top, card_width, card_height
            occupied.append((left, top, card_width, card_height))
            break
        else:
            overflow.setdefault(card.anchor, []).append(card)
    for anchor, cards in overflow.items():
        # A dense map can keep an action on the cited card's border.
        # Preserve its heading, fold summary and any routed edges.
        ax, ay, aw, _ = frame.graph_hits[anchor]
        card = cards[0]
        if len(cards) > 1:
            label = f'AI {len(cards)} proposals'
        elif not card.relation:
            label = 'AI proposal'
        else:
            label = 'AI → ' + card.relation if card.from_anchor else 'AI ' + card.relation + ' →'
        edge = ax + aw - 1
        left = edge - cell_width(label) - 1
        if (left > ax and frame.cells[ay][edge][0] == '╮'
                and all(char == '─' for char, _ in frame.cells[ay][left:edge])):
            frame.put(ay, left, ' ' + label, 'warning')
            frame.proposal_hits[card.id] = left, ay, edge - left, 1


def graph(frame, app, x, y, width, height, *, authoring=False):
    title = ("EVIDENCE" if app.lens == "evidence" else "ARGUMENT") + " GRAPH"
    title += f' · Local {app.node_label(app.graph_root)} ({app.graph_depth})' if app.graph_root else ' · All'
    x, y, width, height = frame.panel(x, y, width, height, title, app.focus == "outline" and not getattr(getattr(app, "graph_chat", None), "focus", None))
    extra_rows = draw_authoring_controls(frame, app, x + 2, y + 1, width - 4) if authoring else 0
    left, top, visible_w, visible_h = x + 2, y + 2 + extra_rows, width - 4, height - 5 - extra_rows
    app.graph_size = (visible_w, visible_h)
    scene = graph_scene(app)
    if app.selected_id not in scene.boxes:
        frame.put(top, left, 'No matching records in this scope. Esc returns; / changes search.', 'muted', width - 4)
        return
    chosen = scene.boxes[app.selected_id]
    px, py = app.graph_pan
    if app.graph_follow:
        gutter = min(6, max(0, (visible_w - chosen.width) // 2))
        px = (chosen.x if chosen.width > visible_w else
              max(chosen.x + chosen.width + gutter - visible_w, min(px, chosen.x - gutter)))
        py = (chosen.y if chosen.height > visible_h else
              max(chosen.y + chosen.height - visible_h, min(py, chosen.y - 1)))
    px = max(0, min(px, max(0, scene.width - visible_w)))
    py = max(0, min(py, max(0, scene.height - visible_h)))
    app.graph_pan = (px, py)

    visible, clipped, hidden, outside, selected_edge, focused_edges = paint_scene(
        frame, app, scene, left, top, visible_w, visible_h, px, py)
    # Keep selected source and typed destinations beside the map without a
    # permanent document pane. Personal writing never substitutes for source.
    context = app.node_label(app.selected_id) + ' / ' + app.kind(app.selected_id) + ' · ' + app.title(app.selected_id)
    if app.selected_row().unlinked:
        context = 'UNLINKED · ' + context
    draw_proposal_cards(frame, app, left, top, visible_w, visible_h)
    frame.put(y + height - 3, x + 2, clip(context, width - 4), 'body', width - 4)
    grouped = {}
    for link in app.links():
        grouped.setdefault((link.kind, link.outgoing, link.draft), []).append(app.node_label(link.target_id))
    summary = " · ".join(f"{'DRAFT ' if draft else ''}{kind} {'→' if outgoing else '←'} {','.join(targets)}"
                         for (kind, outgoing, draft), targets in grouped.items())
    if app.selected_id in app.collapsed and not app.search:
        inventory = app.fold_inventory()
        hidden_types = ' · '.join(f'{kind} {direction} {count}'
                                  for (kind, direction), count in inventory['boundary'].items())
        summary = 'Owned boundary / ' + hidden_types + ' | Direct / ' + summary
    frame.put(y + height - 2, x + 2, ("Connection outside this view · r follows" if selected_edge and not focused_edges else summary) or "No recorded connections.", "muted", width - 4)
    more = (" ←" if px else "") + (" →" if px + visible_w < scene.width else "") + (
        " ↑" if py else "") + (" ↓" if py + visible_h < scene.height else "")
    all_ids = set(app._paths)
    all_edges = {edge['key'] for edge in app.view['relations']
                 if edge['source_id'] in all_ids and edge['target_id'] in all_ids}
    folded_count = len(all_ids - {row.node_id for row in app.graph_rows()})
    lens_count = len(app.nodes) - len(all_ids)
    scope = f'Local {app.node_label(app.graph_root)} / {app.graph_depth} hop' if app.graph_root else 'All'
    hidden_count = len({row.node_id for row in app.graph_rows()}) - len(scene.boxes)
    visibility = f'{len(visible)}/{len(scene.boxes)} visible'
    if clipped:
        visibility += f' ({clipped} clipped)'
    counts = visibility
    if hidden_count:
        counts += f' · {hidden_count} hidden by scope / {len(all_edges) - len(scene.routes)} edges'
    else:
        counts += f' · {len(scene.routes)} edges'
    footer = f'{counts} · {scope}{more}'
    if hidden or outside:
        unavailable = ('Offscreen: ' + ' '.join(app.node_label(key) for key in hidden) if hidden else '')
        if outside:
            unavailable += (' · ' if unavailable else '') + 'Outside scope: ' + ' '.join(app.node_label(key) for key in sorted(outside))
        scope_count = f' · {hidden_count} hidden by scope' if hidden_count else ''
        footer = visibility + more + scope_count + ' · r follows · ' + unavailable
    footer = f"{folded_count} {'filtered' if app.search else 'folded'} · " + footer
    if lens_count:
        footer += f' · {lens_count} outside lens'
    frame.put(y + height - 1, x + 2, footer, 'muted', width - 4)


def paint_scene(frame, app, scene, left, top, visible_w, visible_h, px, py, *, proposal=None):
    """Paint only the intersection of each route and card with the viewport."""
    # Anchor the map at the top-left. Re-centering after every card expansion
    # would move all otherwise stationary branches under the user's eyes.
    def put(wx, wy, text, style):
        row = wy - py
        if not 0 <= row < visible_h:
            return
        column = wx - px
        base_column, glyph = column, ''
        for char in text:
            size = char_width(char)
            if not size:
                if glyph:
                    glyph += char
                continue
            if glyph:
                frame.put(top + row, left + base_column, glyph, style)
            # A wide glyph and its combining marks need both cells.
            base_column = column
            glyph = char if 0 <= column and column + size <= visible_w else ''
            column += size
        if glyph:
            frame.put(top + row, left + base_column, glyph, style)

    links = app.display_links()
    selected_edge = (links[app.link_index].key if app.reading_relation and
                     0 <= app.link_index < len(links) else None)
    focused_nodes, focused_edges = scene.focus(app.selected_id, selected_edge)
    right, bottom = px + visible_w, py + visible_h
    visible = {key: box for key, box in scene.boxes.items()
               if box.x < right and px < box.x + box.width and box.y < bottom and py < box.y + box.height}
    clipped = sum(box.x < px or box.y < py or box.x + box.width > right or box.y + box.height > bottom
                  for box in visible.values())
    hidden = sorted(focused_nodes - visible.keys())
    outside = {link.target_id for link in app.links()} - scene.boxes.keys()
    def edge_style(route):
        edge = route.edge
        if proposal and edge['source_id'] == proposal:
            return 'warning'
        emphasized = edge["key"] in focused_edges
        return (edge["type"] if edge["scientific"] else "accent") if emphasized else "border"

    # Rasterize only the visible cells. Distant parts of a large graph allocate
    # no off-screen frame, and line crossings never create domain junctions.
    strokes = {}
    for route in scene.routes:
        for a, b in zip(route.points, route.points[1:]):
            horizontal = a[1] == b[1]
            start, end = sorted((a[0], b[0]) if horizontal else (a[1], b[1]))
            if start == end:
                continue
            fixed = a[1] if horizontal else a[0]
            if not (py <= fixed < py + visible_h if horizontal else px <= fixed < px + visible_w):
                continue
            low, high = (px, px + visible_w - 1) if horizontal else (py, py + visible_h - 1)
            for value in range(max(start, low), min(end, high) + 1):
                point = (value, fixed) if horizontal else (fixed, value)
                bits = ((8 if value > start else 0) | (2 if value < end else 0)) if horizontal else (
                    (1 if value > start else 0) | (4 if value < end else 0))
                contributions = strokes.setdefault(point, {})
                key = route.edge['key']
                contributions[key] = contributions.get(key, 0) | bits
    routes = {route.edge['key']: route for route in scene.routes}
    stubs = shared_stubs(scene, (px, py, visible_w, visible_h))
    for (wx, wy), contributions in strokes.items():
        key, glyph = visible_stroke(contributions, focused_edges, selected_edge, stubs.get((wx, wy), ()))
        # A mixed shared shaft makes no draft-only assertion. Selecting one
        # exact edge exposes its own state; card cues retain mixed draft uses.
        draft = (routes[selected_edge].edge.get('draft') if selected_edge in contributions else
                 all(routes[member].edge.get('draft') for member in contributions))
        if draft:
            glyph = {'│': '┆', '─': '┄'}.get(glyph, glyph)
        put(wx, wy, glyph, edge_style(routes[key]))

    matches = app.matching_ids() if app.search else set()
    for key, box in visible.items():
        selected = key == app.selected_id
        style = "selected_meta" if selected else "warning" if key in matches or app.marker(key) == "~ " else {
            "claim": "claim", "observation": "evidence", "experiment-record": "run", "experiment-plan": "plan",
            "interpretation": "interpretation", "manuscript-anchor": "writing","critique-question":"interpretation"}[app.nodes[key]["kind"]]
        body = "selected" if selected else "body"
        if key not in focused_nodes:
            style, body = "graph_dim_border", "graph_dim"
        body_left = max(px, box.x)
        body_width = min(right, box.x + box.width) - body_left
        body_top, body_bottom = max(py, box.y), min(bottom, box.y + box.height)
        frame.graph_hits[key] = (left + body_left - px, top + body_top - py,
                                 body_width, body_bottom - body_top)
        for row in range(body_top, body_bottom):
            frame.fill(top + row - py, left + body_left - px, body_width, body)
        put(box.x, box.y, "╭" + "─" * (box.width - 2) + "╮", style)
        put(box.x, box.y + box.height - 1, "╰" + "─" * (box.width - 2) + "╯", style)
        for dy in range(1, box.height - 1):
            put(box.x, box.y + dy, "│", style)
            put(box.x + box.width - 1, box.y + dy, "│", style)
        note = app.note(key).strip()
        compact = app.density == 'compact'
        heading = node_heading(app, key, box.width - 3)
        header = '›' + heading if selected else heading
        put(box.x + 1, box.y, clip(header + (' ' if cell_width(header) < box.width - 2 else ''), box.width - 2), style)
        connected = [r.edge for r in scene.routes if r.edge['key'] in focused_edges
                     and key in (r.edge['source_id'], r.edge['target_id'])]
        has_draft_connection = any(edge.get('draft') for edge in connected)
        if key in app.collapsed and app.children(key) and not app.search:
            inventory = app.fold_inventory(key)
            flags = []
            for kind in ('challenges', 'qualifies', 'must-co-report'):
                count = sum(count for group in ('internal', 'boundary')
                            for (edge_type, _), count in inventory[group].items() if edge_type == kind)
                if count:
                    flags.append(kind + ' ' + str(count))
            statuses = ' · '.join(status + ' ' + str(len(keys)) for status, keys in inventory['statuses'].items())
            if app.scenario:
                reached = set(inventory['records']) & set(app.scenario['potentially_affected_claim_ids'])
                if reached:
                    statuses = '~' + str(len(reached)) + ' hypothetical reach' + (' · ' + statuses if statuses else '')
            parts = [('DRAFT link / ' if has_draft_connection else '') + '▸ ' + str(len(inventory['records']))]
            parts += flags + ([statuses] if statuses else [])
            if inventory['reference_positions']:
                parts.append(str(inventory['reference_positions']) + ' refs')
            if not flags and not statuses and not inventory['reference_positions']:
                parts.append('records')
            badge_width = box.width - 2 - (2 if compact and note else 0)
            badge = parts[0]
            for index, part in enumerate(parts[1:], 1):
                candidate = badge + ' / ' + part
                reserve = 2 if index < len(parts) - 1 else 0
                if cell_width(candidate) + reserve > badge_width:
                    badge += ' …'
                    break
                badge = candidate
            put(box.x + 1, box.y + box.height - 1, badge, 'warning' if flags or statuses else style)
        if compact and note:
            put(box.x + box.width - 3, box.y + box.height - 1, '✎', style)
        lines = card_lines(app, key, box.width)
        match = measurement_match(app.nodes[key]['content'], ' '.join(lines)) if selected else None
        start = 0
        for dy, line in enumerate(lines, 1):
            text = clip(line, box.width - 4)
            put(box.x + 2, box.y + dy, text, body)
            if match and start < match.end() and start + len(text) > match.start():
                left_index = max(0, match.start() - start)
                put(box.x + 2 + cell_width(text[:left_index]), box.y + dy,
                    text[left_index:match.end() - start], 'selected_meta')
            start += len(line) + 1
        if note and not compact:
            note_style = "selected_meta" if selected else "accent" if key in focused_nodes else "graph_dim"
            put(box.x + 2, box.y + box.height - 2, clip("✎ " + note, box.width - 4), note_style)

        if key != app.selected_id and not (key in app.collapsed and app.children(key) and not app.search):
            if connected:
                edge = next((edge for edge in connected if edge.get('draft')), connected[0])
                cue = ('→ ' if edge['source_id'] == key else '← ') + ('DRAFT ' if edge.get('draft') else '') + edge['type']
                if len(connected) > 1: cue += ' +' + str(len(connected) - 1)
                put(box.x + 1, box.y + box.height - 1, clip(cue, box.width - 2 - (2 if compact and note else 0)),
                    'relation_' + (edge['type'] if edge['scientific'] else 'accent'))

    # Arrowheads remain on recorded targets; full types stay in the relation reader.
    for route in sorted(scene.routes, key=lambda route: (route.edge['key'] in focused_edges,
                                                        route.edge['key'] == selected_edge)):
        edge = route.edge
        if edge['target_id'] in visible:
            target = visible[edge['target_id']]
            end = route.points[-1]
            glyph = {(-1, 0): '▶', (1, 0): '◀', (0, -1): '▼', (0, 1): '▲'}[target.outward(end)]
            put(*end, glyph, edge_style(route))
            if proposal and edge['source_id'] == proposal:
                sx, sy = route.points[0]
                if (sx - route.points[1][0] >= 6 and sy > py
                        and all((x, sy - 1) not in strokes for x in range(sx - 5, sx))):
                    put(sx - 5, sy - 1, edge['type'], 'warning')
    return visible, clipped, hidden, outside, selected_edge, focused_edges
