"""Compact maps retain scientific paths while the selected card reveals source."""
import unittest
from types import SimpleNamespace

from claimbranch.application.tui import compose, Terminal
from claimbranch.application.tui_graph import graph_scene, card_lines
from claimbranch.application.tui_input import Wheel
from claimbranch.application.tui_model import TerminalWorkspace, cell_width
from claimbranch.fixtures import replay_example


class FocusCardTests(unittest.TestCase):
    def setUp(self):
        self.history = replay_example('manual', paper=True)
        self.original = self.history.manifest()
        self.app = TerminalWorkspace(self.history)
        self.app.collapsed.clear()

    def scene(self, selected, width=220, height=52):
        self.app.select(selected)
        compose(self.app, width, height)
        return graph_scene(self.app)

    def test_only_focus_grows_and_return_restores_the_map(self):
        first = self.scene('obs-1')
        second = self.scene('obs-2')
        self.assertGreater(first.boxes['obs-1'].width, second.boxes['obs-1'].width)
        self.assertGreater(first.boxes['obs-1'].height, second.boxes['obs-1'].height)
        for key in first.boxes.keys() - {'obs-1', 'obs-2'}:
            a, b = first.boxes[key], second.boxes[key]
            self.assertEqual((a.width, a.height), (b.width, b.height))
            if a.x != first.boxes['obs-1'].x:
                self.assertEqual(a, b, 'Unrelated columns must not move on focus')
        self.assertEqual(first, self.scene('obs-1'))
        self.assertEqual(self.original, self.history.manifest())

    def test_focus_reads_source_and_short_cards_keep_meaning(self):
        scene = self.scene('obs-1')
        focused = ' '.join(card_lines(self.app, 'obs-1', scene.boxes['obs-1'].width))
        self.assertIn('mask seed 42', focused)
        self.assertIn('0.4', focused)
        self.assertIn('8-bit', ' '.join(card_lines(self.app, 'obs-2', scene.boxes['obs-2'].width)))
        source = '조건이 달라진 경우에도 관찰의 원문과 부호 −0.004는 그대로 남아야 한다.'
        self.app.nodes['obs-1']['content']['statement'] = source
        self.app.nodes['obs-1']['content']['title'] = '조건별 정확도 변화'
        scene = self.scene('obs-1')
        lines = card_lines(self.app, 'obs-1', scene.boxes['obs-1'].width)
        self.assertIn('조건별 정확도 변화', lines[0])
        self.assertIn('조건이 달라진', ' '.join(lines))
        self.assertEqual(source, self.app.nodes['obs-1']['content']['statement'])

    def test_each_focus_keeps_routes_clear_and_directions_in_both_entries(self):
        for lens in ('argument', 'evidence'):
            self.app.switch_lens(lens)
            self.app.collapsed.clear()
            for selected in tuple(graph_scene(self.app).boxes):
                for width, height in ((80, 24), (144, 42), (220, 52)):
                    with self.subTest(lens=lens, selected=selected, width=width):
                        scene = self.scene(selected, width, height)
                        boxes = list(scene.boxes.values())
                        for i, a in enumerate(boxes):
                            for b in boxes[i + 1:]:
                                self.assertFalse(a.x < b.x + b.width and b.x < a.x + a.width
                                                 and a.y < b.y + b.height and b.y < a.y + a.height)
                        for route in scene.routes:
                            self.assertTrue(scene.boxes[route.edge['source_id']].beside(*route.points[0]))
                            self.assertTrue(scene.boxes[route.edge['target_id']].beside(*route.points[-1]))
                            for a, b in zip(route.points, route.points[1:]):
                                self.assertTrue(a[0] == b[0] or a[1] == b[1])
                                for x in range(min(a[0], b[0]), max(a[0], b[0]) + 1):
                                    for y in range(min(a[1], b[1]), max(a[1], b[1]) + 1):
                                        self.assertFalse(any(box.x <= x < box.x + box.width
                                                             and box.y <= y < box.y + box.height for box in boxes))
                        text = compose(self.app, width, height).plain()
                        self.assertTrue(all(cell_width(line) <= width for line in text.splitlines()))
        self.assertEqual(self.original, self.history.manifest())

    def test_navigation_targets_folds_and_wheel_are_independent_of_enlargement(self):
        first = self.scene('obs-1')
        neighbors = {(key, direction): first.neighbor(key, direction)
                     for key in first.boxes for direction in ('left', 'right', 'up', 'down')}
        second = self.scene('obs-2')
        self.assertEqual(neighbors, {(key, direction): second.neighbor(key, direction)
                                   for key in second.boxes for direction in ('left', 'right', 'up', 'down')})
        self.app.collapsed.add('claim-pruning')
        self.scene('thesis')
        folds = self.app.collapsed.copy()
        term = Terminal.__new__(Terminal)
        term.app, term.modal = self.app, None
        term.screen = SimpleNamespace(getmaxyx=lambda: (52, 220))
        self.app.mouse_scroll = True
        for _ in range(20):
            term.key(Wheel(20, 10, dy=1))
        self.assertEqual('thesis', self.app.selected_id)
        self.assertEqual(folds, self.app.collapsed)

    def test_focus_preserves_a_map_when_the_compact_card_fits(self):
        for width, height in ((48, 18), (80, 24)):
            self.app.select('obs-1')
            text = compose(self.app, width, height).plain()
            self.assertIn('╭', text)
            self.assertNotIn('Map needs more room', text)
            scene = graph_scene(self.app)
            box = scene.boxes['obs-1']
            self.assertLessEqual(box.height, self.app.graph_size[1])
            self.assertLessEqual(len(card_lines(self.app, 'obs-1', box.width)), box.height - 2)

    def test_long_alias_does_not_replace_a_fitting_map_with_the_reader(self):
        from claimbranch.application.tui_graph import node_heading
        self.app.nodes['replication']['draft'] = True
        self.app._label_overrides = {'replication': 'long-plan-alias-' * 8}
        for density in ('compact', 'comfortable'):
            self.app.density = density
            for selected in ('obs-1', 'replication'):
                self.app.select(selected)
                text = compose(self.app, 48, 18).plain()
                self.assertNotIn('Map needs more room', text)
                self.assertIn('╭', text)
                self.assertIn('DRAFT UNRUN PLAN', node_heading(self.app, 'replication'))

    def test_parallel_draft_relation_is_identified_on_the_card_itself(self):
        from claimbranch.application.tui import Frame
        from claimbranch.application.tui_graph import graph
        accepted = next(e for e in self.app.view['relations'] if e['source_id']=='obs-1' and e['target_id']=='claim-comparison')
        self.app.view['relations'].append(dict(accepted, key='zz-draft', type='qualifies', draft=True))
        self.app._build_outline()
        self.app.collapsed.clear()
        self.app.select('obs-1')
        for density, folded, search in (('compact', False, ''), ('comfortable', False, ''),
                                        ('compact', True, ''), ('compact', True, 'prun')):
            self.app.density = density
            self.app.search = search
            self.app.notes['claim-comparison'] = 'A retained note'
            if folded:
                self.app.collapsed.add('claim-comparison')
            frame = Frame(220, 52)
            graph(frame, self.app, 0, 0, 220, 52)
            scene = graph_scene(self.app)
            box = scene.boxes['claim-comparison']
            # Wide/tall panels pad by +2,+1; graph content adds +2,+2.
            px, py = self.app.graph_pan
            row = frame.plain().splitlines()[3 + box.y + box.height - 1 - py]
            cue = row[4 + box.x - px:4 + box.x - px + box.width]
            self.assertIn('DRAFT', cue, (density, folded, search, cue))
            if not folded or search:
                self.assertIn('qualifies', cue)

    def test_density_change_invalidates_spacing_even_when_content_heights_match(self):
        for node in self.app.nodes.values():
            node['content'].update(title='Short', statement='Short', question='Short', objective='Short', conditions='')
        compact = self.scene('obs-1')
        self.app.density = 'comfortable'
        source = self.scene('obs-1')
        self.assertEqual({k:b.height for k,b in compact.navigation_boxes.items()},
                         {k:b.height for k,b in source.navigation_boxes.items()})
        self.assertNotEqual(compact.navigation_boxes, source.navigation_boxes)

    def test_draft_edge_and_long_alias_never_hide_unaccepted_or_unrun_state(self):
        edge = next(e for e in self.app.view['relations'] if e['source_id']=='obs-1' and e['target_id']=='claim-comparison')
        edge['draft'] = True
        self.scene('obs-1')
        text = compose(self.app, 220, 52).plain()
        self.assertIn('DRAFT supports', text)
        self.assertTrue('┄' in text or '┆' in text)
        from claimbranch.application.tui_graph import node_heading
        self.app.nodes['replication']['draft'] = True
        self.app._label_overrides = {'replication': 'long-plan-alias-' * 8}
        heading = node_heading(self.app, 'replication')
        self.assertIn('DRAFT UNRUN PLAN', heading)
        self.assertLessEqual(cell_width(heading), 45)
        self.assertEqual(self.original, self.history.manifest())

    def test_same_column_reciprocal_trunks_do_not_touch_next_column_ports(self):
        template = next(e for e in self.app.view['relations'] if e['scientific'])
        for source, target in (('claim-pruning', 'claim-comparison'), ('claim-comparison', 'claim-pruning')):
            self.app.view['relations'].append(dict(template, key='reciprocal-'+source, source_id=source, target_id=target))
        self.app._build_outline()
        self.app.collapsed.clear()
        for selected in ('claim-pruning', 'claim-comparison'):
            scene = self.scene(selected, 144, 42)
            for route in scene.routes:
                if not route.edge['key'].startswith('reciprocal-'):
                    continue
                owner = scene.boxes[route.edge['source_id']]
                next_x = min(b.x for b in scene.boxes.values() if b.x > owner.x)
                self.assertLessEqual(max(x for x,y in route.points), next_x - 3)

    def test_unchanged_large_map_does_not_thrash_the_source_wrap_cache(self):
        from copy import deepcopy
        from unittest.mock import patch
        original = deepcopy(self.app.view)
        for index in range(1, 15):
            ids = {n['id']: f'copy{index}-{n["id"]}' for n in original['nodes']}
            for source in original['nodes']:
                node = deepcopy(source)
                node['id'] = ids[node['id']]
                node['content']['title'] = node['id'] + ' - ' + (node['content'].get('statement') or 'Synthetic record')
                if node['content'].get('role') == 'thesis':
                    node['content']['role'] = 'main'
                self.app.view['nodes'].append(node)
            self.app.view['relations'].extend(dict(e, key=f'copy{index}-{e["key"]}',
                source_id=ids[e['source_id']], target_id=ids[e['target_id']]) for e in original['relations'])
        self.app.nodes = {n['id']: n for n in self.app.view['nodes']}
        self.app._build_outline()
        self.app.collapsed.clear()
        compose(self.app, 180, 46)
        with patch('claimbranch.application.tui_graph.wrap', side_effect=AssertionError('unchanged source rewrapped')):
            compose(self.app, 180, 46)


if __name__ == '__main__':
    unittest.main()
