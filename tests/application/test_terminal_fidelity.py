"""Terminal boundary regressions with disposable sessions and synthetic text."""
from collections import deque
import curses
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from claimbranch.application.tui import Frame, Terminal, compose, panes
from claimbranch.application.tui_embedded_terminal import (
    EmbeddedTerminal, MAX_INPUT_BYTES, ScreenPair, TerminalContext, TerminalStream, emulator,
)
from claimbranch.application.tui_llm_terminal import LiveTerminal
from claimbranch.application.tui_model import TerminalWorkspace
from claimbranch.fixtures import replay_example


@unittest.skipUnless(importlib.util.find_spec('pyte'), 'optional embedded terminal')
class TerminalFidelityTests(unittest.TestCase):
    def setUp(self):
        self.app = TerminalWorkspace(replay_example('manual', paper=True), navigation='graph', ai_off=True)
        screen = Mock()
        screen.getmaxyx.return_value = (38, 120)
        with patch.object(Terminal, 'setup_styles'):
            self.term = Terminal(screen, self.app, curses)
        self.live = self.term.live_terminal = LiveTerminal(self.term)
        self.addCleanup(self.live.close)
        pane = self.app.embedded_terminal = self.live.embedded = EmbeddedTerminal.__new__(EmbeddedTerminal)
        self.pane = pane
        pane.fd = None
        pane.focused, pane.notice = True, ''
        pane.send = Mock()
        pane.screens = ScreenPair(emulator(), 56, 14, lambda data: None)
        pane.stream = TerminalStream(emulator(), pane.screens)
        self.live.focus()

    def enter(self, text):
        self.term.screen.get_wch = iter(text).__next__
        self.term.key(self.term.read())

    def test_hook_identifies_a_typed_question_after_a_menu_on_another_card(self):
        import io, json, sys
        from contextlib import redirect_stdout
        from claimbranch.application import llm_terminal_client as client
        live = self.live
        live.graph_enabled = True
        self.pane.send.return_value = True
        key = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']
        self.term.key('left')  # Menu navigation is not a question.
        self.term.key('enter')  # Folder trust, no submission callback.
        self.app.switch_lens('evidence', evidence_id='run-accuracy')
        text = '이 실험의 조건은?'
        self.term.key(('paste', text))
        self.term.key('enter')
        def request(endpoint, data):
            self.assertNotIn(text.encode(), data)
            return json.loads(live.read_message(data.rstrip()))
        report = io.StringIO()
        payload = io.BytesIO(json.dumps({'prompt': text}).encode())
        with patch.dict('os.environ', {client.CLIENT_KEY_ENV:key}), patch.object(sys, 'stdin', SimpleNamespace(buffer=payload)), \
                patch.object(client, 'request_citation', request), redirect_stdout(report):
            client.hook('test', 'UserPromptSubmit')
        label = json.loads(report.getvalue())['systemMessage']
        self.assertIn('@run-accuracy', label)
        self.assertIsNotNone(live.read_grant)
        self.assertFalse(live.pending_targets)
        self.assertIsNone(live.client_request(dict(action='cite', key=key)))

    def test_ctrl_s_belongs_to_the_focused_cli_without_submitting_or_saving(self):
        self.pane.send.return_value = True
        self.enter('\x13')
        self.pane.send.assert_called_once_with(b'\x13')
        self.assertIsNone(self.term.modal)
        self.assertFalse(self.live.pending_targets)

    def test_drag_copies_only_visible_cli_text_after_explicit_copy(self):
        from claimbranch.application.tui_input import PrimaryButton, PrimaryDrag
        layout = tuple(panes(self.app, 120, 38))
        self.term._paint_layout = (120, 38, layout, None)
        _, x, y, w, h = next(p for p in layout if p[0] == 'embedded')
        self.pane.stream.feed('X한글 first\r\n  second Z'.encode())
        self.pane.draw(Frame(120,38), x,y,w,h)
        px, py = self.pane.viewport[:2]
        self.term.key(PrimaryButton(px+1,py,True))
        self.term.key(PrimaryDrag(px+7,py+1))
        self.term.key(PrimaryButton(px+7,py+1,False))
        with patch('claimbranch.application.tui_embedded_terminal.copy_text') as copy:
            self.pane.stream.feed(b'\x1b[2Jchanged')
            f = Frame(120,38)
            self.pane.draw(f, x,y,w,h)
            self.assertIn('Ctrl+C', f.plain())
            copy.assert_not_called()
            self.term.key('interrupt')
            copy.assert_called_once_with('한글 first\n  second')
        self.pane.send.assert_not_called()
        self.term.key('interrupt')
        self.pane.send.assert_called_once_with(b'\x03')

    def test_claude_startup_retires_trust_but_never_a_later_recall(self):
        live = self.live
        self.pane.send.return_value = True
        key = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']
        self.term.key('up')
        self.term.key('enter')
        live.client_request(dict(action='startup', key='wrong'))
        self.assertTrue(live.pending_targets)
        self.assertIsNone(live.client_request(dict(action='startup', key=key)))
        self.assertFalse(live.pending_targets)
        self.assertFalse(live.hook_seen)
        self.assertIsNone(live.read_grant)
        self.app.switch_lens('evidence', evidence_id='run-accuracy')
        self.term.key('up')
        self.term.key('enter')
        live.client_request(dict(action='startup', key=key))
        self.assertEqual('run-accuracy', live.client_request(dict(action='cite', key=key))['id'])

    def test_exact_tag_does_not_authorize_a_changed_target_or_skip_another_question(self):
        from claimbranch.application.llm_terminal_client import prompt_tag
        live = self.live
        self.pane.send.return_value = True
        for scenario in ('changed', 'repeated', 'mismatch', 'detached'):
            self.app.switch_lens('argument')
            self.app.select('thesis')
            key = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']
            if scenario == 'repeated':
                self.term.key('z')
            self.term.key('enter')
            if scenario == 'detached':
                live.toggle_detach()
                live.toggle_detach()
            self.app.switch_lens('evidence', evidence_id='run-accuracy')
            self.term.key('z')
            self.term.key('enter')
            if scenario == 'changed':
                self.app.switch_lens('argument')
                self.app.select('thesis')
            tag = prompt_tag(key)
            tag.update(b'x' if scenario == 'mismatch' else b'z')
            self.assertIsNone(live.client_request(dict(action='cite', key=key, prompt_tag=tag.hexdigest())), scenario)
            self.assertIsNone(live.turn)
            self.assertIsNone(live.read_grant)

    def test_copy_button_and_cancel_are_local_and_require_an_intact_selection(self):
        from claimbranch.application.tui_input import PrimaryButton, PrimaryDrag, sgr_mouse
        layout = tuple(panes(self.app, 120, 38))
        self.term._paint_layout = (120, 38, layout, None)
        _, *bounds = next(p for p in layout if p[0] == 'embedded')
        self.pane.stream.feed('X한글 word'.encode())
        self.pane.draw(Frame(120, 38), *bounds)
        x, y = self.pane.viewport[:2]
        self.term._focus_press = 'existing click'
        self.term.key(PrimaryDrag(1, 1))
        self.assertEqual('existing click', self.term._focus_press)
        def select():
            self.term.key(PrimaryButton(x+4, y, True))
            self.term.key(sgr_mouse(f'[<32;{x+3};{y+1}M', drag=True))
            self.term.key(PrimaryButton(x+2, y, False))
            self.pane.draw(Frame(120, 38), *bounds)
        with patch('claimbranch.application.tui_embedded_terminal.copy_text') as copy:
            select()
            self.term.key('escape')
            self.assertIsNone(self.pane.selection)
            select()
            self.pane.draw(Frame(120, 38), *bounds[:2], bounds[2]-1, bounds[3])
            self.assertIsNone(self.pane.selection)
            self.pane.draw(Frame(120, 38), *bounds)
            select()
            bx, by = self.pane.copy_button
            self.term.key(PrimaryButton(bx, by, True))
            copy.assert_not_called()
            self.term.key(PrimaryButton(bx, by, False))
            copy.assert_called_once_with('한글')
            select()
            copy.side_effect = OSError()
            self.term.key('interrupt')
            self.assertIn('unavailable', self.pane.notice)
        self.pane.send.assert_not_called()

    def test_input_preserves_linefeed_alt_and_application_arrows(self):
        self.enter('\n')
        self.enter('\r')
        self.enter('\x1b\r')
        self.enter('\x1b\x7f')
        self.pane.stream.feed(b'\x1b[?1h')
        self.enter('\x1bOD')
        self.pane.stream.feed(b'\x1b[?1l')
        self.enter('\x1b[D')
        self.assertEqual([b'\n', b'\r', b'\x1b\r', b'\x1b\x7f', b'\x1bOD', b'\x1b[D'],
                         [c.args[0] for c in self.pane.send.call_args_list])

    def test_paste_is_atomic_for_large_multibyte_and_overflow(self):
        self.pane.stream.feed(b'\x1b[?2004h')
        del self.pane.send
        self.pane.flush = Mock()
        self.pane.pending = deque()
        self.pane.queued = 0
        with patch.object(self.pane, 'fd', 123):
            for data in ['가'*22500, 'x'*24100]:
                content = '\x1b[200~' + data + '\nEND\x1b[201~'
                self.enter(content)
                self.assertEqual(content.encode(), self.pane.pending[-1])
            for data in ('한'*90000, 'x'*(MAX_INPUT_BYTES+1)):
                self.enter('\x1b[200~'+data+'\x1b[201~')
                self.assertIn('Nothing pasted', self.pane.notice)
                self.assertEqual(2, len(self.pane.pending))

    def test_pointer_down_owns_enter_even_before_release_and_all_returns_to_argument(self):
        from claimbranch.application.tui_argument import Argument
        from claimbranch.application.tui_input import PrimaryButton, Wheel
        ui = self.app.argument = Argument()
        ui.switch(self.app, True)
        t = self.term
        def paint():
            frame = compose(self.app, 120, 38)
            t._paint_layout = (120, 38, tuple(panes(self.app, 120, 38)), None)
            t._paint_graph_context = t.graph_click_context()
            t._argument_hits = frame.argument_hits
            return frame
        paint()
        t.key(PrimaryButton(1, 3, True))
        self.assertFalse(self.pane.focused)
        t.key(PrimaryButton(1, 3, False))
        for row in (3, 12):
            paint()
            t.key(PrimaryButton(95, row, True))
            self.assertTrue(self.pane.focused)
            t.key('enter')
            t.key(PrimaryButton(95, row, False))
            self.pane.send.assert_called_once_with(b'\r')
            self.pane.send.reset_mock()
            self.assertTrue(ui.assistant)
            self.assertIsNone(t.modal)
            paint()
            t.key(PrimaryButton(2, 3, True))
            t.key(PrimaryButton(2, 3, False))
            self.assertFalse(self.pane.focused)
            self.app.mouse_scroll = True
            t.key(Wheel(95, 12, dy=-1))
            self.assertFalse(self.pane.focused)
        t.key('enter')
        self.assertFalse(ui.assistant)
        self.assertEqual('outline', self.app.focus)
        self.assertIsNone(t.modal)
        self.pane.send.assert_not_called()

    def test_coalesced_resize_rewrites_unchanged_terminal_rows(self):
        from claimbranch.application.tui_argument import Argument
        self.app.argument = Argument()
        self.app.argument.switch(self.app, True)
        t = self.term
        t.curses, t.styles, t.terminal_palette = Mock(), {}, Mock()
        self.pane.stream.feed(b'unchanged')
        with patch('os.get_terminal_size', side_effect=OSError):
            t.paint()
            t.screen.addstr.reset_mock()
            t.paint()
            t.screen.addstr.assert_not_called()
            for width in (100, 120):
                t.screen.getmaxyx.return_value = 38, width
                t.key('resize')
            t.paint()
            self.assertTrue(any('unchanged' in call.args[2] for call in t.screen.addstr.call_args_list))

    def test_only_changed_cli_lines_are_rendered_and_erased_cells_disappear(self):
        from claimbranch.application import tui_embedded_terminal as cli
        pane = self.pane
        pane.stream.feed(b'first row\r\nsecond row\r\nthird row')
        pane.draw(Frame(120, 38), 36, 3, 84, 32)
        with patch.object(cli, 'cell_style', wraps=cli.cell_style) as style:
            pane.stream.feed(b'\r\x1b[2K!')
            f = Frame(120, 38)
            pane.draw(f, 36, 3, 84, 32)
            self.assertIn('first row', f.plain())
            self.assertNotIn('third row', f.plain())
            self.assertIn('!', f.plain())
            self.assertLessEqual(style.call_count, pane.viewport[2])  # one erased line at most
            style.reset_mock()
            pane.draw(Frame(120, 38), 36, 3, 84, 32)
            style.assert_not_called()
        pane.stream.feed(b'\x1b[2J')
        f = Frame(120, 38)
        pane.draw(f, 36, 3, 84, 32)
        self.assertNotIn('first row', f.plain())

    def test_split_click_survives_resize_and_small_warning_blocks_input(self):
        from claimbranch.application.tui_input import PrimaryClick
        t = self.term
        t.key('terminal-focus')
        def paint(w, h):
            t.screen.getmaxyx.return_value = h, w
            t._paint_layout = (w, h, tuple(panes(self.app, w, h)), None)
            t._paint_graph_context = t.graph_click_context()
            return compose(self.app, w, h)
        paint(120, 23)
        t.key(PrimaryClick(90, 10))
        self.assertFalse(self.pane.focused)
        t.key('terminal-focus')
        self.assertTrue(self.pane.focused)
        self.assertTrue(paint(120, 24).terminal_focused)
        self.assertIn('Enlarge', paint(46, 17).plain())
        t.key('y')
        t.key('enter')
        self.pane.send.assert_not_called()
        paint(120, 24)
        t.key('y')
        self.pane.send.assert_called_once_with(b'y')

    def test_normal_disconnect_discards_queued_graph_quit(self):
        t = self.term
        def eof():
            self.pane.fd = None
            return True
        def next_key():
            if t.live_terminal is None:
                t.stopping = 77
                return None
            return 'q'
        self.pane.fd = 123
        self.pane.output_error = False
        self.pane.poll = eof
        t.next_event = next_key
        t.curses = Mock()
        t.checkpoint = t.paint = Mock()
        with patch('claimbranch.application.tui.Mouse'), patch('sys.stdout'):
            self.assertEqual(77, t.loop())
        t.curses.flushinp.assert_called_once()

    def test_color_pairs_are_separate_and_monochrome_keeps_attributes(self):
        from claimbranch.application.tui_terminal_colors import TerminalPalette, color_index
        self.pane.stream.feed(b'\x1b[38;2;215;95;0;48;5;22;1;4mA\x1b[0;34mB')
        frame = Frame(60, 19)
        self.pane.draw(frame, 0, 0, 60, 19)
        first, second = (cell[1] for cell in frame.cells[self.pane.viewport[1]][2:4])
        self.assertEqual(166, color_index(first.fg, 256, -1))
        self.assertEqual(22, color_index(first.bg, 256, -1))
        driver = Mock(wraps=curses, COLORS=256, COLOR_PAIRS=34, A_BOLD=1, A_UNDERLINE=2)
        driver.init_pair.return_value = None
        driver.has_colors.return_value = True
        driver.color_pair.side_effect = lambda pair: pair << 8
        with patch.dict('os.environ', NO_COLOR=''):
            palette = TerminalPalette(driver, 0)
            self.assertEqual((32 << 8) | 3, palette.attr(first))
            self.assertEqual(33 << 8, palette.attr(second))
            self.assertEqual(0, palette.attr(second._replace(fg='red')))
            self.assertEqual(2, driver.init_pair.call_count)
        with patch.dict('os.environ', NO_COLOR='1'):
            self.assertEqual(3, TerminalPalette(driver, 0).attr(first))

    def test_sync_atomic_until_release_or_timeout(self):
        def row():
            frame = Frame(60, 19)
            self.pane.draw(frame, 0, 0, 60, 19)
            return frame.plain().splitlines()[self.pane.viewport[1]].strip()
        self.pane.stream.feed(b'first\x1b[?2026h\rsecond')
        self.assertEqual('first', row())
        self.pane.stream.feed(b'\x1b[?2026l')
        self.assertEqual('second', row())
        self.pane.stream.feed(b'\x1b[?2026h\rthird!')
        self.pane.screens.deadline = 0
        with patch('os.read', side_effect=BlockingIOError):
            self.pane.flush = Mock()
            self.assertTrue(self.pane.poll())
        self.assertEqual('third!', row())

    def test_title_wrap_resize_and_split_sequences_keep_visible_prompt(self):
        sizes = []
        self.pane.resize = lambda *size: sizes.append(size)
        self.pane.stream.feed('한글\ufe0fDONE\u200b!\x1b'.encode())
        for chunk in (b'[<1', b'u\x1b[<u', b'\r\n>'):
            self.pane.stream.feed(chunk)
        for title in ('Short', 'Long ' * 18):
            frame = Frame(60, 20)
            self.pane.draw(frame, 0, 0, 60, 20, context=TerminalContext('a', title, False, True))
            self.assertEqual('한글DONE!', frame.plain().splitlines()[3].strip())
            self.assertEqual((4, 3), frame.cursor)
        self.assertEqual([(56, 16)] * 2, sizes)
        self.pane.screens.resize(50, 8)
        self.assertIn('DONE!', self.pane.screens.screen.display[0])
        self.pane.stream.feed(b'\x1b[8;1Hquestion')
        self.pane.screens.resize(50, 4)
        self.assertEqual(3, self.pane.screens.screen.cursor.y)
        self.assertIn('question', self.pane.screens.screen.display[3])

    def test_wheel_is_local_unless_active_cli_requests_mouse_reports(self):
        from claimbranch.application.tui_input import Wheel
        self.app.mouse_scroll = True
        layout = tuple(panes(self.app, 120, 38))
        self.term._paint_layout = (120, 38, layout, None)
        _, x, y, w, h = next(p for p in layout if p[0] == 'embedded')
        self.pane.stream.feed(b'first\r\n' + b'line\r\n' * 315)
        frame = Frame(120, 38)
        self.pane.draw(frame, x, y, w, h)
        px, py = self.pane.viewport[:2]
        wheel = Wheel(px, py, dy=-1)
        before = self.app.selected_id
        self.term.key(wheel)
        self.assertEqual(before, self.app.selected_id)
        self.assertEqual(300, len(self.pane.screens.primary.history))
        self.assertEqual(3, self.pane.screens.primary.offset)
        self.pane.send.assert_not_called()
        frame = Frame(120, 38)
        self.pane.draw(frame, x, y, w, h)
        self.assertIsNone(frame.cursor)
        self.assertIn('3 lines back', frame.plain())
        self.term.key('a')
        self.assertEqual(0, self.pane.screens.primary.offset)
        self.pane.stream.feed(b'\x1b[3J\x1b[?1000h\x1b[?1006h\x1b[?1049h')
        self.assertFalse(self.pane.screens.primary.history)
        self.term.key(wheel)
        self.pane.send.assert_called_with(b'\x1b[<64;1;1M')
        self.term.key(Wheel(px+2, py+4, dy=1))
        self.pane.send.assert_called_with(b'\x1b[<65;3;5M')
        self.pane.send.reset_mock()
        self.term.key(Wheel(px, py-1, dy=-1))
        self.pane.stream.feed(b'\x1b[?1000l')
        self.term.key(wheel)
        self.pane.send.assert_not_called()

    def test_delayed_hooks_do_not_retarget_earlier_enters(self):
        for mode in ('pin', 'detached'):
            app, live = self.app, self.live
            app.switch_lens('argument')
            app.select('thesis')
            key = live.client_request(dict(action='begin', key=live.picker_key, client='Codex'))['key']
            toggle = live.toggle_pin if mode == 'pin' else live.toggle_detach
            toggle()
            app.switch_lens('evidence', evidence_id='run-accuracy')
            self.pane.send.return_value = True
            self.term.key('enter')
            toggle()
            self.term.key('enter')
            self.assertEqual(2, len(live.pending_targets))
            live.read_message(b'P')
            self.assertIsNone(live.client_request(dict(action='cite', key='wrong')))
            self.assertIsNone(live.client_request(dict(action='cite', key=key)))
            self.assertIsNone(live.turn)
            self.assertIn('Citation withheld', app.message)
            self.assertIsNone(live.client_request(dict(action='cite', key=key)))
            self.term.key('z')
            self.term.key('enter')
            record = live.client_request(dict(action='cite', key=key))
            self.assertEqual('run-accuracy', record['id'])
            self.assertNotIn('Citation withheld', app.message)
            self.assertIn('edit_turn', record)

    def test_only_accepted_enter_counts_and_client_handover_drops_old_targets(self):
        live = self.live
        key = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']
        self.pane.send.return_value = None
        self.term.key('enter')
        self.pane.send.return_value = True
        self.term.key('\n')
        self.assertFalse(live.pending_targets)
        self.term.key('enter')
        self.assertEqual(1, len(live.pending_targets))
        other = live.client_request(dict(action='begin', key=live.picker_key, client='Gemini CLI'))['key']
        self.assertFalse(live.pending_targets)
        self.assertIsNone(live.client_request(dict(action='cite', key=key)))
        self.term.key('enter')
        self.assertNotIn('edit_turn', live.client_request(dict(action='cite', key=other)))
        self.assertIsNone(live.turn)
        self.assertFalse(live.pending_targets)

    def test_cleanup_only_unchanged_generated_sessions(self):
        from tempfile import TemporaryDirectory
        from claimbranch.application.llm_terminal_client import CLIENTS, configure
        from claimbranch.application.tui_llm_terminal import SessionFiles
        for case in ('exit', 'added', 'modified', 'symlink', 'replace', 'swap-folder'):
            with self.subTest(case=case), TemporaryDirectory() as root:
                folder = Path(root) / 'session'
                folder.mkdir()
                files = {}
                for client in CLIENTS:
                    files.update(configure(folder, 'socket', client))
                session = SessionFiles(folder, files)
                target = folder / '.claude/settings.json'
                other = Path(root) / 'mine'
                other.write_bytes(target.read_bytes())
                if case == 'added':
                    (folder / 'notes').write_text('keep')
                elif case == 'modified':
                    target.write_text('keep')
                elif case == 'symlink':
                    target.unlink()
                    target.symlink_to(other)
                elif case == 'replace':
                    target.rename(folder.parent / 'old')
                    target.write_bytes(other.read_bytes())
                elif case == 'swap-folder':
                    folder.rename(folder.parent / 'old')
                    folder.mkdir()
                session.cleanup()
                self.assertTrue(other.exists())
                self.assertEqual(case != 'exit', folder.exists())
                if case not in ('exit', 'swap-folder'):
                    self.assertTrue(all(path.exists() for path in files))
                if case == 'added':
                    self.assertEqual('keep', (folder / 'notes').read_text())

    def test_menu_enter_does_not_exhaust_citations_and_typed_turns_stay_separate(self):
        live = self.live
        key = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']
        def cite():
            return live.client_request(dict(action='cite', key=key))
        self.pane.send.return_value = True
        for _ in range(70):
            self.term.key('enter')
        self.assertEqual(1, len(live.pending_targets))
        self.term.key('q')
        self.term.key('enter')
        self.assertIsNotNone(cite())
        self.assertFalse(live.pending_targets)
        for question in 'xy':
            self.term.key(question)
            self.term.key('enter')
        self.app.switch_lens('evidence', evidence_id='run-accuracy')
        self.term.key('z')
        self.term.key('enter')
        self.assertIsNone(cite())
        self.assertIsNone(cite())
        self.assertIsNone(cite())
        self.term.key('x')
        self.term.key('enter')
        self.assertEqual('run-accuracy', cite()['id'])

    def test_multiline_graph_paste_and_late_terminal_paste_tail(self):
        term = self.term
        self.pane.focused = False
        term.screen.get_wch = iter('\x1b[200~a\rb\r\nc\x1b[201~').__next__
        self.assertEqual(('paste', 'a\nb\nc'), term.read())
        self.pane.focused = True
        term.screen.get_wch = iter('\x1b[200~').__next__
        # Start the timeout after reading the complete introducer.
        with patch('claimbranch.application.tui.time.monotonic', side_effect=[0.] * 12 + [6.]):
            self.assertEqual('paste-error', term.read()[0])
        term.screen.get_wch = Mock(side_effect=['x','\r','\x1b','[',curses.error()])
        self.assertIsNone(term.read())
        term.screen.get_wch = iter('201~y').__next__
        self.assertEqual('paste-error', term.read()[0])
        self.assertEqual('y', term.read())
        self.pane.send.assert_not_called()

    def test_history_includes_lines_above_fixed_composer_and_on_shrink(self):
        s = self.pane.screens
        self.pane.stream.feed(b'first\r\nsecond\x1b[1;10r\x1b[10;1H\n')
        self.assertEqual('f', s.primary.history[0][0].data)
        self.pane.stream.feed(b'\x1b[r\x1b[14;1H')
        s.resize(50, 12)
        self.assertEqual('s', s.primary.history[1][0].data)
        self.assertEqual(3, len(s.primary.history))

    def test_hidden_tab_stays_hidden_during_resize(self):
        self.pane.stream.feed(b'CLI_MARKER')
        self.term.key('terminal-focus')
        for height in (24, 23, 24):
            frame = compose(self.app, 120, height, cli_context=self.live.caption())
            self.assertNotIn('CLI_MARKER', frame.plain())
        self.term.key('terminal-focus')
        self.assertIn('CLI_MARKER', compose(self.app, 120, 24).plain())

    def test_resize_preserves_synchronized_frame(self):
        self.pane.stream.feed(b'COMPLETE\x1b[?2026h\r\x1b[2KPART')
        self.pane.screens.resize(57, 13)
        frame = Frame(61, 18)
        self.pane.draw(frame, 0, 0, 61, 18)
        self.assertIn('COMPLETE', frame.plain())
        self.pane.stream.feed(b'IAL_DONE\x1b[?2026l')
        frame = Frame(61, 18)
        self.pane.draw(frame, 0, 0, 61, 18)
        self.assertIn('PARTIAL_DONE', frame.plain())

    def test_wait_includes_graph_socket_and_incomplete_peer(self):
        import socket
        t, live = self.term, self.live
        client = socket.socket(socket.AF_UNIX)
        self.addCleanup(client.close)
        client.connect(str(live.endpoint))
        client.sendall(b'J{')
        live.poll()
        conn, = live.peers
        self.pane.pending = []
        with patch.object(self.pane, 'fd', 100), patch.object(t, 'read', return_value=None), \
                patch('select.select', return_value=([], [], [])) as wait:
            t.next_event()
            readers = wait.call_args.args[0]
            self.assertIn(live.sock, readers)
            self.assertIn(conn, readers)
            live.peers[conn].outgoing = b'data'
            self.pane.screens.frozen = object()
            self.pane.screens.deadline = 0
            t.next_event()
            self.assertIn(conn, wait.call_args.args[1])
            self.assertNotIn(conn, wait.call_args.args[0])
            self.assertEqual(0, wait.call_args.args[-1])

    def test_overlapping_distinct_targets_withhold_both_orders_and_recover(self):
        live = self.live
        self.pane.send.return_value = True
        for first in ('x', 'up', 'tab', 'right'):
            self.app.switch_lens('argument')
            self.app.select('thesis')
            key = live.client_request(dict(action='begin', key=live.picker_key, client='Codex'))['key']
            def cite():
                return live.client_request(dict(action='cite', key=key))
            self.term.key(first)
            self.term.key('enter')
            self.app.switch_lens('evidence', evidence_id='run-accuracy')
            self.term.key('y')
            self.term.key('enter')
            # No native request IDs distinguish these two callbacks.
            for _ in range(2):
                self.assertIsNone(cite())
                self.assertIsNone(live.turn)
            self.term.key('z')
            self.term.key('enter')
            self.assertEqual('run-accuracy', cite()['id'])
            self.assertIsNone(cite())  # No new submission.

    def test_modal_owns_detach_letter(self):
        self.term.modal = 'note'
        self.term.modal_key = Mock()
        self.term.key('D')
        self.term.modal_key.assert_called_once_with('D')
        self.pane.send.assert_not_called()
        self.assertFalse(self.live.detached)

    def test_menu_does_not_revoke_turn_and_fresh_client_clears_orphan(self):
        live = self.live
        self.pane.send.return_value = True
        def begin():
            return live.client_request(dict(action='begin', key=live.picker_key, client='Codex'))['key']
        def ask(key):
            self.term.key('x')
            self.term.key('enter')
            return live.client_request(dict(action='cite', key=key))
        key = begin()
        first = ask(key)
        self.term.key('enter')
        self.assertEqual(first['edit_turn'], live.turn.identity)
        self.app.switch_lens('evidence', evidence_id='run-accuracy')
        self.assertIsNone(ask(key))
        self.assertIsNone(live.turn)
        self.assertEqual('run-accuracy', ask(begin())['id'])

    def test_synchronized_resize_clips_color_and_restores_screen(self):
        pane = self.pane
        pane.stream.feed(b'\x1b[31mREADY\x1b[?2026h\x1b[?1049hPART')
        old = pane.screens.frozen.buffer[0][0].fg
        pane.screens.resize(36, 9)
        self.assertEqual('red', old)
        self.assertEqual(old, pane.screens.frozen.buffer[0][0].fg)
        pane.stream.feed('한'.encode())
        pane.screens.deadline = 0
        self.assertTrue(pane.screens.thaw_if_timed_out())
        self.assertIn('PART한', pane.screens.screen.display[0])
        pane.stream.feed(b'\x1b[?1049l')
        self.assertIn('READY', pane.screens.screen.display[0])

    def test_tool_approval_then_new_focus_does_not_poison_submissions(self):
        live = self.live
        live.graph_enabled = True
        self.pane.send.return_value = True
        key = live.client_request(dict(action='begin', key=live.picker_key, client='Codex'))['key']
        self.term.key('x')
        self.term.key('enter')
        hook = live.client_request(dict(action='cite', key=key))
        self.term.key('enter')
        result = live.client_request(dict(action='read', tool='open_nodes', key=key,
                                          context_id=hook['context_id'], arguments=dict(names=['obs-1'])))
        self.assertTrue(result['entities'])
        self.assertEqual(1, len(live.pending_targets))
        self.assertEqual(hook['edit_turn'], live.turn.identity)
        self.app.switch_lens('evidence', evidence_id='run-accuracy')
        # A second permission menu can open after browsing to a new card.
        self.term.key('enter')
        self.assertTrue(live.client_request(dict(action='read', tool='open_nodes', key=key,
                                                 context_id=hook['context_id'], arguments=dict(names=['obs-2']))))
        self.term.key(('paste', 'new question'))
        self.term.key('enter')
        self.assertEqual('run-accuracy', live.client_request(dict(action='cite', key=key))['id'])
        self.assertIsNone(live.client_request(dict(action='cite', key=key)))
