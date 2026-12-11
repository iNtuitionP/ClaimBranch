import json
import socket
import unittest
from unittest.mock import Mock, call, patch
from types import SimpleNamespace

from claimbranch.application.tui import Terminal, compose, panes
from claimbranch.application.tui_model import TerminalWorkspace
from claimbranch.fixtures import replay_example
from claimbranch.application.tui_input import Mouse, PrimaryButton, PrimaryClick, Wheel, sgr_mouse
from claimbranch.application.tui_graph import graph_scene


class ResponsiveReadingTests(unittest.TestCase):
    def setUp(self):
        self.app = TerminalWorkspace(replay_example('manual', paper=True))
        self.app.select('obs-1')
        self.app.open_view()
        self.terminal = Terminal.__new__(Terminal)
        self.terminal.app, self.terminal.modal = self.app, None

    def test_reader_reuses_projection_and_clamps_before_paint(self):
        with patch.object(self.app, 'detail', wraps=self.app.detail) as detail:
            compose(self.app, 144, 42)
            for _ in range(12):
                self.terminal.key('down')
                compose(self.app, 144, 42)
            self.assertEqual(1, detail.call_count)
            self.terminal.key('end')
            bottom = self.app.scroll
            self.assertGreater(bottom, 0)
            for _ in range(30):
                self.terminal.key('down')
            self.assertEqual(bottom, self.app.scroll)
            self.terminal.key('up')
            self.assertEqual(bottom - 1, self.app.scroll)
            self.terminal.key('home')
            self.assertEqual(0, self.app.scroll)

    def test_note_change_invalidates_reader(self):
        compose(self.app, 144, 42)
        self.app.keep_note('새로 기록한 메모')
        self.terminal.key('end')
        compose(self.app, 144, 42)
        self.assertTrue(any('새로 기록한 메모' in text for text, _ in self.app._reading[1].rows))

    def test_wheel_reversal_at_bottom_and_modal_capture(self):
        self.app.mouse_scroll = True
        self.terminal.screen = SimpleNamespace(getmaxyx=lambda: (24, 80))
        compose(self.app, 80, 24)
        self.terminal.key('end')
        bottom = self.app.scroll
        for _ in range(200): self.terminal.key(Wheel(30, 10, dy=1))
        self.assertEqual(bottom, self.app.scroll)
        self.terminal.key(Wheel(30, 10, dy=-1))
        self.assertEqual(max(0, bottom - 3), self.app.scroll)
        self.terminal.modal = 'note'
        before = self.app._navigation()
        self.terminal.key(Wheel(30, 10, dy=-1))
        self.assertEqual(before, self.app._navigation())

    def test_sgr_reports_distinguish_clicks_from_scroll_and_other_buttons(self):
        self.assertEqual(Wheel(9, 19, dy=1), sgr_mouse('[<65;10;20M'))
        self.assertEqual(Wheel(9, 19, dx=-1), sgr_mouse('[<66;10;20M'))
        self.assertEqual(PrimaryButton(9, 19, True), sgr_mouse('[<0;10;20M'))
        self.assertEqual(PrimaryButton(9, 19, False), sgr_mouse('[<0;10;20m'))
        for report in ('[<1;10;20M', '[<4;10;20M', '[<32;10;20M',
                       '[<65;10;20m', '[<65;0;20M', '[<65;999999;1M'):
            self.assertIsNone(sgr_mouse(report))

    def test_curses_mouse_reports_release_separately(self):
        import curses
        with (patch.object(curses, 'tigetstr', return_value=b'\x1b[<'),
              patch.object(curses, 'BUTTON5_PRESSED', 1 << 30, create=True),
              patch.object(curses, 'mousemask') as mask,
              patch.object(curses, 'mouseinterval') as interval,
              patch('sys.stdout'),
              patch.object(curses, 'getmouse') as event):
            driver_calls = Mock()
            driver_calls.attach_mock(mask, 'mask')
            driver_calls.attach_mock(interval, 'interval')
            mouse = Mouse(curses)
            mouse.set(True)
            for state, expected in (
                    (curses.BUTTON1_PRESSED, PrimaryButton(9, 19, True)),
                    (curses.BUTTON1_RELEASED, PrimaryButton(9, 19, False)),
                    (curses.BUTTON1_CLICKED, PrimaryClick(9, 19)),
                    (curses.BUTTON1_CLICKED | curses.BUTTON_SHIFT, None),
                    (curses.BUTTON1_PRESSED | curses.BUTTON_SHIFT, None),
                    (curses.BUTTON4_PRESSED, Wheel(9, 19, dy=-1))):
                event.return_value = (0, 9, 19, 0, state)
                self.assertEqual(expected, mouse.read())
            mouse.set(False)
            self.assertIsNone(mouse.read())
            self.assertEqual([call.mask(curses.ALL_MOUSE_EVENTS), call.interval(1), call.mask(0)],
                             driver_calls.mock_calls)

    def test_clicking_visible_split_moves_focus_without_forwarding_or_selecting(self):
        app, terminal = self.app, self.terminal
        app.navigation, app.focus = 'graph', 'outline'
        embedded = app.embedded_terminal = SimpleNamespace(focused=False, key=Mock())
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (38, 156))
        layout = tuple(panes(app, 156, 38))
        terminal._paint_layout = (156, 38, layout, None)
        before = app.selected_id
        (_, x, y, _, _), (_, rx, ry, _, _) = layout
        terminal.key(PrimaryButton(rx, ry, False))
        self.assertFalse(embedded.focused)
        terminal.key(PrimaryButton(rx, ry, True))
        terminal.key(PrimaryButton(rx + 1, ry, False))
        self.assertFalse(embedded.focused)
        terminal.key(PrimaryButton(rx, ry, True))
        terminal.key(PrimaryButton(rx, ry, False))
        self.assertTrue(embedded.focused)
        embedded.key.assert_not_called()
        terminal.key('q')
        embedded.key.assert_called_once_with('q')

        terminal.key(PrimaryButton(x, y, True))
        terminal.modal = 'help'
        terminal.key(PrimaryButton(x, y, False))
        self.assertTrue(embedded.focused)
        terminal.modal = None
        terminal.key(PrimaryButton(x, y, True))
        terminal.screen.getmaxyx = lambda: (38, 150)
        terminal.key(PrimaryButton(x, y, False))
        self.assertTrue(embedded.focused)
        terminal.screen.getmaxyx = lambda: (38, 156)
        terminal.key(PrimaryButton(x, y, True))
        terminal.key(PrimaryButton(x, y, False))
        self.assertFalse(embedded.focused)
        self.assertEqual(before, app.selected_id)

    def test_graph_click_updates_the_next_hook_citation_in_both_entries(self):
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        terminal = self.terminal
        app = terminal.app = TerminalWorkspace(replay_example('manual', paper=True),
                                                navigation='graph', ai_off=True)
        embedded = app.embedded_terminal = SimpleNamespace(focused=True, draw=Mock(), key=Mock())
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (42, 176))
        live = LiveTerminal(terminal)
        self.addCleanup(live.close)
        for lens in ('argument', 'evidence'):
            with self.subTest(lens=lens):
                if lens == 'evidence':
                    app.switch_lens('evidence', evidence_id='run-accuracy')
                pinned = None
                if lens == 'evidence':
                    pinned = app.selected_id
                    live.toggle_pin()
                embedded.focused = True
                frame = compose(app, 176, 42, cli_context=live.caption())
                terminal._paint_layout = (176, 42, tuple(panes(app, 176, 42)), None)
                terminal._paint_graph_hits = frame.graph_hits
                terminal._paint_graph_context = terminal.graph_click_context()
                target, (x, y, _, _) = next((key, bounds) for key, bounds in frame.graph_hits.items()
                                             if key != app.selected_id and app.nodes[key]['kind'] in
                                             ('claim', 'observation', 'experiment-record'))
                terminal.key(PrimaryButton(x, y, True))
                terminal.key(PrimaryButton(x, y, False))
                self.assertFalse(embedded.focused)
                self.assertEqual(target, app.selected_id)
                citation = pinned or target
                self.assertEqual(citation, live.caption().node_id)
                self.assertEqual(app.title(citation), live.caption().title)
                self.assertEqual(pinned is not None, live.caption().pinned)
                with socket.socket(socket.AF_UNIX) as peer:
                    peer.settimeout(2)
                    peer.connect(str(live.endpoint))
                    peer.sendall(b'H')
                    self.assertTrue(live.poll())
                    with peer.makefile('rb') as response:
                        self.assertEqual(citation, json.loads(response.readline())['id'])
                self.assertIn(f'@{citation}', live.citation_details()[0][0])
        embedded.key.assert_not_called()

    def test_clipped_graph_targets_remain_clickable_and_pan_invalidates_press(self):
        terminal = self.terminal
        app = terminal.app = TerminalWorkspace(replay_example('manual', paper=True),
                                                navigation='graph', ai_off=True)
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (27, 88))
        terminal._paint_layout = (88, 27, tuple(panes(app, 88, 27)), None)
        frame = compose(app, 88, 27)
        scene = graph_scene(app)
        target, (x, y, width, height) = next(
            (key, bounds) for key, bounds in frame.graph_hits.items()
            if key != app.selected_id and (bounds[2], bounds[3]) != (scene.boxes[key].width, scene.boxes[key].height))
        self.assertGreater(width * height, 0)
        terminal._paint_graph_hits = frame.graph_hits
        terminal._paint_graph_context = terminal.graph_click_context()
        self.assertTrue(all(row + height <= 27 - 2 for _, row, _, height in frame.graph_hits.values()))
        terminal.key(PrimaryButton(x, y, True))
        before = app.selected_id
        terminal.modal = 'help'
        terminal.key(PrimaryButton(x, y, False))
        self.assertEqual(before, app.selected_id)
        terminal.modal = None
        terminal.key(PrimaryButton(x, y, True))
        px, py = app.graph_pan
        app.graph_pan = (px + 1, py)
        terminal.key(PrimaryButton(x, y, False))
        self.assertEqual(before, app.selected_id)
        app.graph_pan = (px, py)
        terminal.key(PrimaryButton(x, y, True))
        terminal.key(PrimaryButton(x, y, False))
        self.assertEqual(target, app.selected_id)

    def test_fragmented_mouse_suffix_cannot_become_commands(self):
        from collections import deque
        from unittest.mock import Mock
        names = ('KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_HOME KEY_END KEY_BACKSPACE '
                 'KEY_DC KEY_NPAGE KEY_PPAGE KEY_BTAB KEY_ENTER KEY_RESIZE').split()
        self.terminal.curses = SimpleNamespace(error=TimeoutError,
            **{name: i + 1000 for i, name in enumerate(names)})
        self.terminal.pending, self.terminal.discard_sequence = deque(), False
        self.terminal.mouse = SimpleNamespace(enabled=True, owner='sgr')
        self.terminal.screen = SimpleNamespace(timeout=Mock(), get_wch=Mock(side_effect=[
            '\x1b', '[', '<', '6', TimeoutError(), '5', ';', '1', ';', '2', 'M', '\x13']))
        self.assertIsNone(self.terminal.read(0))
        self.terminal.screen.timeout.assert_called_with(0)
        for _ in range(6): self.assertIsNone(self.terminal.read(0))
        self.assertEqual('keep', self.terminal.read(0))

    def test_split_paste_introducer_retains_the_body_as_text(self):
        from collections import deque
        from unittest.mock import Mock
        names = ('KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_HOME KEY_END KEY_BACKSPACE '
                 'KEY_DC KEY_NPAGE KEY_PPAGE KEY_BTAB KEY_ENTER KEY_RESIZE').split()
        self.terminal.curses = SimpleNamespace(error=TimeoutError,
            **{name: i + 1000 for i, name in enumerate(names)})
        self.terminal.pending, self.terminal.discard_sequence = deque(), False
        self.terminal.screen = SimpleNamespace(timeout=Mock(), get_wch=Mock(side_effect=[
            '\x1b', '[', '2', '0', '0', TimeoutError(), '~', *'qM;12', *'\x1b[201~']))
        self.assertIsNone(self.terminal.read(0))
        self.assertEqual(('paste', 'qM;12'), self.terminal.read(0))
        self.terminal.screen.timeout.assert_called_with(0)

    def test_idle_paste_prefix_preserves_controls_and_late_paste_safety(self):
        from collections import deque
        from unittest.mock import Mock
        names = ('KEY_UP KEY_DOWN KEY_LEFT KEY_RIGHT KEY_HOME KEY_END KEY_BACKSPACE '
                 'KEY_DC KEY_NPAGE KEY_PPAGE KEY_BTAB KEY_ENTER KEY_RESIZE').split()
        self.terminal.curses = SimpleNamespace(error=TimeoutError,
            **{name: i + 1000 for i, name in enumerate(names)})
        for control, expected in (('\x03', 'interrupt'), ('\n', 'enter'), ('\x13', 'keep'),
                                  (self.terminal.curses.KEY_LEFT, 'left')):
            self.terminal.pending, self.terminal.discard_sequence = deque(), False
            self.terminal._paste_prefix = '[2'
            self.terminal.screen = SimpleNamespace(timeout=Mock(), get_wch=Mock(side_effect=[TimeoutError(), control]))
            self.assertIsNone(self.terminal.read(0))
            self.assertEqual(expected, self.terminal.read(0))
            self.assertEqual('', self.terminal._paste_prefix)
            self.terminal.screen.timeout.assert_called_with(0)
        self.terminal._paste_prefix = '[2'
        self.terminal.screen.get_wch = Mock(side_effect=['1', '~', 'q'])
        self.assertIsNone(self.terminal.read(0))
        self.assertEqual('q', self.terminal.read(0))
        for sequence, expected in (('\x1b[200~qs\x1b[201~', ('paste', 'qs')),
                                   ('\x1b[<65;10;20M', Wheel(9, 19, dy=1)),
                                   ('\x1b[A', 'up')):
            self.terminal._paste_prefix = '[2'
            self.terminal.mouse = SimpleNamespace(enabled=True, owner='sgr')
            self.terminal.screen.get_wch = Mock(side_effect=list(sequence))
            self.assertEqual(expected, self.terminal.read(0))
        self.terminal._paste_prefix = '[2'
        self.terminal.screen.get_wch = Mock(side_effect=['\x1b', TimeoutError(), 'q'])
        self.assertEqual('escape', self.terminal.read(0))
        self.assertEqual('q', self.terminal.read(0))
        self.terminal.curses.KEY_MOUSE = 2000
        self.terminal.mouse.read = Mock(return_value=Wheel(4, 5, dy=-1))
        self.terminal._paste_prefix = '['
        self.terminal.screen.get_wch = Mock(side_effect=[2000])
        self.assertEqual(Wheel(4, 5, dy=-1), self.terminal.read(0))
        self.assertEqual('[', self.terminal._paste_prefix)
        self.terminal._paste_prefix = '[200'
        self.terminal.screen.get_wch = Mock(side_effect=[self.terminal.curses.KEY_RESIZE,
            '~', *'qM;12', *'\x1b[201~'])
        self.assertEqual('resize', self.terminal.read(0))
        self.assertEqual('[200', self.terminal._paste_prefix)
        self.assertEqual(('paste', 'qM;12'), self.terminal.read(0))
        for control in ('\r', '\t', '\x13', '\x7f'):
            self.terminal.screen.get_wch = Mock(side_effect=['\x1b', control])
            self.assertIsNone(self.terminal.read(0), 'Alt+control must not become an unmodified command')


class ResponsiveGraphTests(unittest.TestCase):
    def test_width_grows_spacing_and_focus_keeps_the_base_map(self):
        app = TerminalWorkspace(replay_example('manual', paper=True))
        app.collapsed.clear()
        compose(app, 144, 42); normal = graph_scene(app)
        compose(app, 280, 52); wide = graph_scene(app)
        self.assertGreater(wide.boxes['thesis'].width, normal.boxes['thesis'].width)
        self.assertGreater(wide.width, normal.width)
        self.assertTrue(all(box.relation_rows == 0 for box in wide.boxes.values()))
        app.select('obs-1'); compose(app, 280, 52)
        self.assertEqual(wide.navigation_boxes, graph_scene(app).navigation_boxes)
        self.assertGreater(graph_scene(app).boxes['obs-1'].width, wide.boxes['obs-1'].width)

    def test_source_conditions_and_missing_metrics_are_not_rewritten(self):
        app = TerminalWorkspace(replay_example('manual', paper=True))
        source = 'With noise seed 43, 정확도 차이는 0.004이다.'
        app.nodes['obs-1']['content'].update(statement=source, metric=None)
        app.collapsed.clear(); app.select('obs-1')
        self.assertEqual(source, app.caption('obs-1'))
        text = compose(app, 220, 52).plain()
        self.assertIn('With noise seed 43', text)

    def test_oversized_card_keeps_the_visible_source_on_the_map(self):
        from claimbranch.application.tui import Frame
        from claimbranch.application.tui_graph import graph
        app = TerminalWorkspace(replay_example('manual', paper=True))
        frame = Frame(24, 18)
        graph(frame, app, 0, 0, 24, 18)
        text = frame.plain()
        self.assertIn('╭› T THESIS', text)
        self.assertIn('│ On a fixed synthet', text)


class ReadableDetailsTests(unittest.TestCase):
    def setUp(self):
        self.app = TerminalWorkspace(replay_example('manual', paper=True))
        self.app.select('obs-1')
        self.table = dict(id='table', estimand='Accuracy change', conditions=[dict(key='seed', value='s1')],
            columns=[dict(id='change', name='Change', type='decimal', raw_unit='fraction', display_unit='percent label')],
            rows=[dict(id='r1', conditions=[], cells=[dict(id='cell-one', column_id='change', value=dict(type='decimal', value='-0.010800'))]),
                  dict(id='r2', conditions=[], cells=[dict(id='cell-two', column_id='change', value=dict(type='missing', reason='artifact not available'))])],
            artifact_refs=[dict(id='artifact', path='owned.json', sha256='a'*64, json_pointer='', commit=None, tool_sha256=None)])
        self.app.nodes['obs-1']['content'].update(measurement=self.table, measurement_revision='revision')

    def test_exact_table_and_missing_reason_in_wide_and_narrow_reading(self):
        for width in (30, 72, 180):
            text = '\n'.join(t for t, _ in self.app.detail(include_links=False, width=width))
            for value in ('-0.010800', 'fraction', 'seed=s1', 'artifact not available', 'owned.json', 'a'*64):
                self.assertIn(value, text)
            self.assertNotIn('"column_id":', text)
            self.assertNotIn('"measurement":', text)
        narrow = '\n'.join(t for t, _ in self.app.detail(width=30))
        self.assertIn('cell-one', narrow)
        self.assertNotIn('artifact not available fraction', narrow)

    def test_table_alignment_survives_reader_wrapping_and_text_cells_are_explicit(self):
        from claimbranch.application.tui_presenters import measurement
        from claimbranch.application.tui_reading import Reading
        reading = Reading(measurement(self.table, 180), 180)
        reading.ensure()
        rows = [text for text, _ in reading.rows if ' │ ' in text]
        self.assertEqual(3, len(rows))
        self.assertEqual(1, len({row.index('│') for row in rows}))
        self.assertIn('[change; fraction]', rows[0])
        self.table['columns'][0]['raw_unit'] = 'fraction\nper trial'
        self.assertNotIn('table', [style for _, style in measurement(self.table, 180)])
        self.table['columns'][0]['raw_unit'] = 'fraction'
        self.table['columns'][0]['type'] = 'text'
        self.table['rows'][0]['cells'][0]['value'] = dict(type='text', value='Missing: quoted text\nsecond line')
        text = '\n'.join(t for t, _ in measurement(self.table, 180))
        self.assertIn('Text: Missing: quoted text', text)
        self.assertNotIn('│', text)

    def test_retained_original_is_requested_only_in_audit_and_unknown_metadata_remains_readable(self):
        c = self.app.nodes['obs-1']['content']
        c['imported_source'] = dict(contributor='mixed', recorded_at=None,
            original_body={'measurement': self.table}, unresolved_pointer_pages=[['/unknown']],
            origin_flags={'human': True, 'ai': True, 'unknown': True})
        c['future_qualification'] = {'reason': 'Must accompany every use'}
        with patch.object(self.app, 'imported_original_source', create=True, return_value='retained original') as original:
            text = '\n'.join(t for t, _ in self.app.detail())
            original.assert_not_called()
            self.assertIn('Imported (not verified)', text)
            self.assertIn('1 unresolved', text)
            self.assertIn('AI', text);self.assertIn('Author unknown', text)
            from claimbranch.application.tui_presenters import metadata
            self.assertIn('/unknown',str(list(metadata(self.app,72,detailed=True))))
            self.assertIn('Must accompany every use', text)
            audit = '\n'.join(t for t, _ in self.app.detail(mode='raw'))
            original.assert_called_once_with('obs-1')
            self.assertIn('retained original', audit)
            self.assertIn('"column_id":', audit)

    def test_raw_connection_reader_retains_each_revision(self):
        edge = next(e for e in self.app.view['relations'] if e['scientific'] and e['source_id'] == 'obs-1')
        edge['graph_revisions'] = [{'rationale': 'Exact earlier connection reason'}]
        edge['imported_source'] = dict(contributor='unknown', recorded_at=None, original_body={},
            unresolved_pointer_pages=[], origin_flags={'human': True, 'ai': False, 'unknown': True})
        self.app.reading_relation = True
        self.app.link_index = next(i for i, link in enumerate(self.app.display_links()) if link.key == edge['key'])
        with patch.object(self.app, 'imported_original_source', create=True, return_value='Original edge ledger') as original:
            self.assertIn('HUMAN, UNKNOWN', str(self.app.relationship_detail()))
            original.assert_not_called()
            audit = '\n'.join(t for t, _ in self.app.detail(mode='raw'))
            self.assertIn('Exact earlier connection reason', audit)
            self.assertIn('Original edge ledger', audit)
            original.assert_called_once_with(edge['record_id'])


class ConciseHelpTests(unittest.TestCase):
    def test_keys_fit_small_terminal_topics_are_opt_in_and_return_preserves_context(self):
        from claimbranch.application.tui import Frame
        app = TerminalWorkspace(replay_example('manual', paper=True))
        app.select('obs-1'); app.keep_note('보존할 메모')
        term = Terminal.__new__(Terminal); term.app, term.modal = app, None
        before = app._navigation()
        term.key('?')
        frame = term.draw_modal(Frame(80, 24)).plain()
        for value in ('Shortcuts', 'Enter', 'Thesis / experiment views', 'Edit card title, content and properties', 'Tab Topics'):
            self.assertIn(value, frame)
        self.assertNotIn('Help topics', frame)
        term.key(';'); term.key('?'); self.assertEqual('actions', term.modal)
        term.key('escape'); term.key('?')
        term.key('tab'); self.assertIn('Help topics', term.draw_modal(Frame(80, 24)).plain())
        term.key('enter'); term.draw_modal(Frame(80, 24))
        term.key('escape'); term.key('escape'); term.key('escape')
        self.assertIsNone(term.modal)
        self.assertEqual(before, app._navigation())
        self.assertEqual('보존할 메모', app.note())

    def test_relation_text_is_never_clipped_like_a_graph_preview(self):
        from claimbranch.application.tui_reading import Reading
        text = 'supports → ' + 'full source rationale ' * 20
        reading = Reading([(text, 'body')], 30, relation=True)
        reading.ensure()
        self.assertNotIn('…', ''.join(t for t, _ in reading.rows))
        self.assertIn('rationale', reading.rows[-1][0])


if __name__ == '__main__':
    unittest.main()
