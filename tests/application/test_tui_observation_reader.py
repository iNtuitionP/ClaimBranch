import unittest
from copy import deepcopy
from types import SimpleNamespace

from claimbranch.application.tui import Terminal, compose, panes
from claimbranch.application.tui_input import PrimaryButton, PrimaryClick
from claimbranch.application.tui_model import TerminalWorkspace
from claimbranch.application.tui_reading import reader
from claimbranch.fixtures import replay_example


class ObservationReaderTests(unittest.TestCase):
    def setUp(self):
        self.history = replay_example('manual', paper=True)
        self.app = TerminalWorkspace(self.history, ai_off=True)
        self.app.select('obs-1')
        content = self.app.nodes['obs-1']['content']
        content['title'] = 'A recorded score change'
        content['statement'] = '## Measurement\n\n- **One fixed mask**\n- Other masks were unmeasured.'
        for key in ('claim-comparison', 'claim-pruning-detail'):
            self.app.nodes[key]['content']['title'] = 'Same title'
        uses = [edge for edge in self.app.view['relations'] if edge['source_id'] == 'obs-1'
                and edge['type'] == 'supports']
        for edge in uses:
            edge['rationale'] = 'A shared recorded reason.'
        self.app.view['relations'].append(dict(uses[0], key='separate-qualification',
                                              type='qualifies', rationale='A distinct recorded qualification.'))
        self.app.keep_note('Private draft note')
        self.app.open_view()
        self.terminal = Terminal.__new__(Terminal)
        self.terminal.app, self.terminal.modal = self.app, None

    def test_reading_preserves_literal_content_and_exact_edges(self):
        manifest, notes, view = self.history.manifest(), deepcopy(self.app.notes), deepcopy(self.app.view)
        doc = reader(self.app, 44)
        doc.ensure()
        body = '\n'.join(text for text, _ in doc.rows)
        self.assertLess(body.index('0.4 percentage points'), body.index('Connected claims'))
        self.assertLess(body.index('Other masks were unmeasured.'), body.index('Connected claims'))
        self.assertEqual(1, body.count('A shared recorded reason.'))
        self.assertEqual(1, body.count('A distinct recorded qualification.'))
        self.assertEqual(1, body.count('A recorded score change'))
        self.assertTrue(any(('One fixed mask', 'md_bold') in getattr(text, 'runs', ()) for text, _ in doc.rows))
        self.assertEqual({link.key for link in self.app.links()}, set(doc.connection_rows()))
        self.assertIn('produced by', body)
        self.assertEqual((manifest, notes, view), (self.history.manifest(), self.app.notes, self.app.view))

    def test_keyboard_and_pointer_follow_and_restore_reader(self):
        self.app.scroll = 2
        self.terminal.key('right')
        selected = self.app.reader_edge_key
        link = next(link for link in self.app.links() if link.key == selected)
        origin = self.app._navigation()
        self.terminal.key('enter')
        self.assertEqual((link.target_id, 'detail'), (self.app.selected_id, self.app.focus))
        self.terminal.key('escape')
        self.assertEqual(origin['scroll'], self.app.scroll)
        self.assertEqual(origin['reader_edge_key'], self.app.reader_edge_key)
        self.assertEqual(('obs-1', 'detail'), (self.app.selected_id, self.app.focus))

        class Screen:
            def getmaxyx(self):
                return 30, 84

        self.terminal.screen = Screen()
        self.app.scroll = 0
        frame = compose(self.app, 84, 30)
        self.terminal._paint_layout = (84, 30, tuple(panes(self.app, 84, 30)), None)
        self.terminal._paint_reader = self.terminal.reader_click_context(), frame.reader_hits, frame.reader_edit_hit
        y, (key, left, _) = next(iter(frame.reader_hits.items()))
        target = next(link.target_id for link in self.app.links() if link.key == key)
        before = self.app._navigation()
        self.terminal.key(PrimaryButton(left, y, True))
        self.terminal.key(PrimaryButton(left, y, False))
        self.assertEqual(target, self.app.selected_id)
        self.terminal.key('escape')
        self.assertEqual(before, self.app._navigation())

    def test_exact_inspector_uses_the_selected_edge_instead_of_the_observation_document(self):
        self.terminal.key('right')
        key = self.app.reader_edge_key
        link = next(link for link in self.app.links() if link.key == key)
        self.terminal.key('r')
        document = reader(self.app, 76)
        document.ensure()
        text = '\n'.join(row for row, _ in document.rows)
        self.assertTrue(self.app.reading_relation)
        self.assertIn('RATIONALE', text)
        self.assertIn(link.rationale, text)
        self.assertNotIn('Connected claims', text)

    def test_combined_click_follows_once_and_requires_a_current_reader_target(self):
        terminal, app = self.terminal, self.app
        width, height = 120, 38
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (height, width))
        frame = compose(app, width, height)
        terminal._paint_layout = width, height, tuple(panes(app, width, height)), None
        terminal._paint_reader = terminal.reader_click_context(), frame.reader_hits, frame.reader_edit_hit
        row, (key, left, _) = next(iter(frame.reader_hits.items()))
        click = PrimaryClick(left, row)
        before = app._navigation()

        terminal.key(PrimaryClick(0, 0))
        self.assertEqual(before, app._navigation())
        terminal.modal = 'note'
        terminal.key(click)
        self.assertEqual(before, app._navigation())
        self.assertEqual('note', terminal.modal)
        terminal.modal = None
        app.scroll += 1
        terminal.key(click)
        self.assertEqual('obs-1', app.selected_id)
        self.assertEqual(before['scroll'] + 1, app.scroll)
        app.scroll = before['scroll']

        target = next(link.target_id for link in app.links() if link.key == key)
        trail_length = len(app.trail)
        manifest = self.history.manifest()
        terminal.key(click)
        self.assertEqual(target, app.selected_id)
        self.assertEqual(trail_length + 1, len(app.trail))
        self.assertEqual(manifest, self.history.manifest())
        terminal.key('escape')
        self.assertEqual('obs-1', app.selected_id)
        self.assertEqual(before['scroll'], app.scroll)

    def test_split_keeps_reader_links_on_the_graph_side_and_rejects_a_stale_click(self):
        def child(frame, x, y, width, height, **_):
            frame.put(y, x, 'Native terminal fixture')

        self.app.embedded_terminal = SimpleNamespace(focused=False, draw=child)
        width, height = 200, 59
        self.terminal.screen = SimpleNamespace(getmaxyx=lambda: (height, width))
        layout = panes(self.app, width, height)
        terminal_x = next(x for kind, x, *_ in layout if kind == 'embedded')
        frame = compose(self.app, width, height)
        self.assertIn('Connected claims', frame.plain())
        self.assertIn('Native terminal fixture', frame.plain())
        self.assertIn('Enter Follow', frame.plain())
        y, (_, left, right) = next(iter(frame.reader_hits.items()))
        self.assertLess(right, terminal_x)
        self.terminal._paint_layout = width, height, tuple(layout), None
        self.terminal._paint_reader = self.terminal.reader_click_context(), frame.reader_hits, frame.reader_edit_hit
        self.terminal.key(PrimaryButton(left, y, True))
        self.app.scroll += 1
        self.terminal.key(PrimaryButton(left, y, False))
        self.assertEqual('obs-1', self.app.selected_id)



if __name__ == '__main__':
    unittest.main()
