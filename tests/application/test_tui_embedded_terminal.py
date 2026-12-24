"""Exercise the optional native terminal with a local child and synthetic graph."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from claimbranch.application.tui import Frame, Terminal, compose, panes
from claimbranch.application.tui_embedded_terminal import EmbeddedTerminal, TerminalContext, emulator
from claimbranch.application.tui_llm_terminal import LiveTerminal
from claimbranch.application.tui_model import TerminalWorkspace
from claimbranch.fixtures import replay_example
from tests.application import test_tui_terminal as helper


class EmbeddedCitationLayoutTests(unittest.TestCase):
    def test_wrapped_title_leaves_client_input_and_cursor_on_its_own_row(self):
        pane = EmbeddedTerminal.__new__(EmbeddedTerminal)
        pane.focused, pane.notice = True, ''
        pane.screens = SimpleNamespace(screen=SimpleNamespace(
            buffer={0: {0: SimpleNamespace(data='>', reverse=False, bold=False)}},
            cursor=SimpleNamespace(x=1, y=0, hidden=False)))
        sizes = []
        pane.resize = lambda columns, rows: sizes.append((columns, rows))
        frame = Frame(52, 20)
        pane.draw(frame, 0, 0, 52, 20, context=TerminalContext(
            'claim-a', 'Rubric scores improved while independent writing quality remained unmeasured.',
            False, True))
        shown = frame.plain().splitlines()
        self.assertIn('Rubric scores improved while independent', shown[3])
        self.assertIn('quality remained unmeasured.', shown[4])
        self.assertEqual('>', shown[5][2])
        self.assertEqual((5, 3), frame.cursor)
        self.assertEqual([(48, 14)], sizes)


@unittest.skipUnless(importlib.util.find_spec('pyte'), 'optional embedded terminal emulator')
class EmbeddedTerminalTests(unittest.TestCase):
    def test_line_input_without_a_multiplexer_and_focus_separation(self):
        program = 'print("CLI ready", flush=True); print("received: " + input(), flush=True); input()'
        pane = EmbeddedTerminal(emulator(), '.', [sys.executable, '-c', program], 48, 18)
        self.addCleanup(pane.close)
        app = TerminalWorkspace(replay_example('manual', paper=True), ai_off=True)
        app.embedded_terminal = pane
        terminal = Terminal.__new__(Terminal)
        terminal.app, terminal.modal = app, None
        terminal.live_terminal = SimpleNamespace(focus=lambda: setattr(pane, 'focused', True))
        initial = app.selected_id
        terminal.key('q')
        terminal.key(('paste', ' research\nquestion'))
        terminal.key('enter')
        until = time.monotonic() + 4
        while time.monotonic() < until:
            pane.poll()
            if any('received: q research question' in line for line in pane.screens.screen.display):
                break
            time.sleep(.02)
        else:
            self.fail('The child did not receive the terminal input.')
        self.assertEqual(initial, app.selected_id)
        frame = compose(app, 152, 35).plain()
        self.assertIn('ARGUMENT GRAPH', frame)
        self.assertIn('received: q research question', frame)
        terminal.key('terminal-focus')
        self.assertFalse(pane.focused)
        self.assertNotIn('LLM TERMINAL', compose(app, 80, 24).plain())
        terminal.key('terminal-focus')
        self.assertIn('LLM TERMINAL', compose(app, 80, 24).plain())

    def test_alternate_screen_and_query_replies(self):
        pane = EmbeddedTerminal(emulator(), '.', [sys.executable, '-c', 'input()'], 48, 18)
        self.addCleanup(pane.close)
        with patch.object(pane, 'flush'):
            pane.stream.feed(b'original\x1b[?1049h\x1b[2;3Hactive\x1b[6n')
            self.assertNotIn('original', ''.join(pane.screens.screen.display))
            self.assertIn('active', ''.join(pane.screens.screen.display))
            self.assertEqual([b'\x1b[2;9R'], list(pane.pending))
            pane.stream.feed(b'\x1b[?1049l')
            self.assertIn('original', ''.join(pane.screens.screen.display))

    def test_split_marks_keyboard_focus_and_updates_citation_in_place(self):
        pane = EmbeddedTerminal(emulator(), '.', [sys.executable, '-c', 'input()'], 48, 18)
        self.addCleanup(pane.close)
        app = TerminalWorkspace(replay_example('manual', paper=True), ai_off=True)
        live = LiveTerminal(SimpleNamespace(app=app))
        self.addCleanup(live.close)
        app.embedded_terminal = pane
        self.assertEqual(['outline', 'embedded'], [kind for kind, *_ in panes(app, 112, 30)])
        self.assertEqual(3, panes(app, 112, 30)[0][1])
        app.graph_chat = SimpleNamespace(current=SimpleNamespace(pane_open=True), focus='question')
        self.assertEqual(['outline', 'embedded'], [kind for kind, *_ in panes(app, 152, 35)])
        del app.graph_chat
        frame = compose(app, 152, 35, cli_context=live.caption())
        start = frame.plain()
        self.assertIn('▸ LLM TERMINAL', start)
        self.assertNotIn('▸ ARGUMENT GRAPH', start)
        self.assertIn('@thesis · Following', start)
        self.assertIn('Hook pending', start)
        self.assertIn('Keyboard: LLM terminal', start)
        self.assertIsNotNone(frame.cursor)

        pane.focused = False
        app.switch_lens('evidence', evidence_id='run-accuracy')
        live.toggle_pin()
        live.hook_seen = True
        frame = compose(app, 152, 35, cli_context=live.caption())
        end = frame.plain()
        self.assertIn('@run-accuracy · Pinned', end)
        self.assertNotIn('@thesis', end)
        self.assertIn('Hook active', end)
        self.assertIn('▸ EVIDENCE GRAPH', end)
        self.assertIn('Keyboard: Graph', end)
        self.assertIsNone(frame.cursor)


@unittest.skipUnless(helper.SUPPORTED and importlib.util.find_spec('pyte'),
                     'requires a Unix PTY and the optional emulator')
class EmbeddedClickTerminalTests(unittest.TestCase):
    setUp = helper.TerminalProcessTests.setUp
    tearDown = helper.TerminalProcessTests.tearDown
    launch = helper.TerminalProcessTests.launch
    resize = helper.TerminalProcessTests.resize
    send = helper.TerminalProcessTests.send
    expect = helper.TerminalProcessTests.expect
    assert_restored = helper.TerminalProcessTests.assert_restored

    def test_clicking_add_node_opens_the_type_chooser(self):
        self.resize(120, 38)
        self.launch(navigation='graph', ai_off=True, monochrome=True)
        self.expect('ARGUMENT GRAPH')
        self.send(';?', 'Add node')
        self.send('\x1b[<0;25;7M\x1b[<0;25;7m', 'ADD NODE')
        self.expect('Unrun experiment')
        self.send('\x1b', 'ARGUMENT GRAPH')
        self.send(';?', 'Add branch')
        self.send('\x1b[<0;25;8M\x1b[<0;25;8m', 'WRITE A CLAIM')
        self.send('\x1b', 'YOUR ARGUMENT DRAFTS')
        self.send('\x1b', 'ARGUMENT GRAPH')
        self.send('q')
        self.assert_restored(0)

    def test_mouse_click_routes_the_next_key_to_the_clicked_surface(self):
        def click(column, row):
            return f'\x1b[<0;{column};{row}M\x1b[<0;{column};{row}m'

        self.resize(160, 42)
        with patch.dict(os.environ, PYTHONDONTWRITEBYTECODE='1'):
            for name in ('HERDR_PANE_ID', 'TMUX', 'TMUX_PANE'):
                os.environ.pop(name, None)
            self.launch(navigation='graph', ai_off=True, monochrome=True)
        self.expect('ARGUMENT GRAPH')
        self.send(';t', 'Choose a CLI (q to close)')
        graph = TerminalWorkspace(replay_example('manual', paper=True), layout='three',
                                  navigation='graph', ai_off=True)
        from claimbranch.application.tui_argument import Argument
        graph.argument = Argument()
        graph.embedded_terminal = SimpleNamespace(focused=True, draw=lambda *_args, **_kwargs: None)
        graph.argument.switch(graph, True)
        x, y, width, *_ = next(hit for hit in compose(graph, 160, 42).argument_hits
                        if hit[-1][0] == 'tree' and hit[-1][1][-1] == 'claim-pruning')
        x += width // 2
        self.send(click(x + 1, y + 1) + '\x0c', '@claim-pruning')
        self.send(click(20, 12) + '2\x0c', '@run-accuracy')
        self.expect('EVIDENCE GRAPH')
        self.send(click(140, 12) + 'q\r', 'LLM terminal disconnected')
        self.send('q')
        self.assert_restored(0)

    def test_client_exit_keeps_graph_and_picker_available(self):
        self.resize(160, 42)
        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / 'claude'
            executable.write_text(f'#!{sys.executable}\n' + """import json, os, shlex, subprocess
from pathlib import Path
settings = json.loads(Path('.claude/settings.json').read_text())
command = settings['hooks']['UserPromptSubmit'][0]['hooks'][0]['command']
reply = subprocess.run(shlex.split(command), input=b'{}', capture_output=True, check=True)
citation = json.loads(reply.stdout)
print(citation['systemMessage'], flush=True)
turn = json.loads(citation['hookSpecificOutput']['additionalContext'].splitlines()[-1])['edit_turn']
assert 'graph-authoring' in Path('.claude/skills/graph-authoring/SKILL.md').read_text()
assert 'graph-authoring' in Path('.agents/skills/graph-authoring/SKILL.md').read_text()
helper = [os.environ['CLAIMBRANCH_GRAPH_PYTHON'], '-I', os.environ['CLAIMBRANCH_GRAPH_HELPER']]
draft = {'kind': 'claim', 'body': {'statement': 'Rubric results need another reading.', 'scope': '',
                                   'role': '', 'parent_ids': []}}
receipt = subprocess.run(helper + ['propose-node', turn], input=json.dumps(draft).encode(),
                         capture_output=True, check=True)
assert json.loads(receipt.stdout)['status'] == 'queued'
for revision in (
    {'action': 'edit_node', 'node_id': 'thesis', 'patch': {'title': 'Measured differences'}},
    {'action': 'edit_edge', 'edge_id': 'edge-thesis', 'patch': {'rationale': 'Limit to this model.'}},
):
    reply = subprocess.run(shlex.split(command), input=b'{}', capture_output=True, check=True)
    turn = json.loads(json.loads(reply.stdout)['hookSpecificOutput']['additionalContext'].splitlines()[-1])['edit_turn']
    receipt = subprocess.run(helper + ['propose-topology', turn], input=json.dumps(revision).encode(),
                             capture_output=True, check=True)
    assert json.loads(receipt.stdout)['status'] == 'queued'
reply = subprocess.run(shlex.split(command), input=b'{}', capture_output=True, check=True)
turn = json.loads(json.loads(reply.stdout)['hookSpecificOutput']['additionalContext'].splitlines()[-1])['edit_turn']
change = {'action': 'create_edge', 'body': {'source_id': 'claim-pruning', 'target_id': 'thesis',
                                          'edge_type': 'qualifies', 'rationale': 'Limit the claim.'}}
receipt = subprocess.run(helper + ['propose-topology', turn], input=json.dumps(change).encode(),
                         capture_output=True, check=True)
assert json.loads(receipt.stdout)['status'] == 'queued'
reply = subprocess.run(shlex.split(command), input=b'{}', capture_output=True, check=True)
turn = json.loads(json.loads(reply.stdout)['hookSpecificOutput']['additionalContext'].splitlines()[-1])['edit_turn']
plan = {'objective': 'Blind comparison', 'conditions': 'Same model family',
        'metric': {'name': 'Preference', 'unit': 'fraction', 'definition': 'Blind vote',
                   'comparison': 'Against baseline'}}
submission = helper + ['propose-plan', turn]
receipt = subprocess.run(submission, input=json.dumps(plan).encode(), capture_output=True, check=True)
assert json.loads(receipt.stdout)['status'] == 'queued'
raise SystemExit(1)
""", encoding='utf-8')
            executable.chmod(0o700)
            with patch.dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH']):
                self.launch(navigation='graph', ai_off=True, monochrome=True)
            self.expect('ARGUMENT GRAPH')
            self.send(';t', 'Choose a CLI (q to close)')
            self.expect('Review the prompt, then select Yes to continue.')
            self.send('1\r', 'Claude Code exited (code 1).')
            self.expect('proposal for @thesis · Open Actions to review.')
            self.expect('ClaimBranch · @thesis')
            self.send('\x1c2\x0c', 'EVIDENCE GRAPH')
            self.send('\x1cq\r', 'LLM terminal disconnected')
            self.send('q', 'Pending LLM proposals')
            self.send('y')
            self.assert_restored(0)
