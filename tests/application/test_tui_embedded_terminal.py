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
    def test_long_citation_fits_one_row_above_client_input(self):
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
        self.assertIn('@claim-a · Rubric scores improved', shown[2])
        self.assertTrue(shown[2].rstrip().endswith('…'))
        self.assertEqual('>', shown[3][2])
        self.assertEqual((3, 3), frame.cursor)
        self.assertEqual([(48, 16)], sizes)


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
        terminal.live_terminal = SimpleNamespace(focus=lambda: setattr(pane, 'focused', True), note_enter=lambda: None)
        initial = app.selected_id
        terminal.key('q')
        terminal.key(('paste', ' research\nquestion'))
        self.assertIn('Nothing pasted', pane.notice)
        terminal.key(('paste', ' research question'))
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

    def test_cli_private_cursor_query_after_switching_to_alternate_screen(self):
        pane = EmbeddedTerminal(emulator(), '.', [sys.executable, '-c', 'input()'], 48, 18)
        self.addCleanup(pane.close)
        with patch.object(pane, 'flush'):
            # Claude Code asks for DECXCPR after folder review. PTY reads can
            # split the query and include subsequent prompt text in the reply.
            pane.stream.feed(b'\x1b[3;5H\x1b[?1049h\x1b[4;8H\x1b[?')
            pane.stream.feed(b'6nReady\x1b[?996n\x1b[?1;2c')
            self.assertIn('Ready', ''.join(pane.screens.screen.display))
            pane.stream.feed(b'\x1b[3;9r\x1b[?6h\x1b[2;4H\x1b[?6n')
            pane.stream.feed(b'\x1b[?1049l\x1b[?6n\x1b[5n')
            self.assertEqual([b'\x1b[?4;8R', b'\x1b[?2;4R', b'\x1b[?3;5R', b'\x1b[0n'],
                             list(pane.pending))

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
        self.assertIn('@thesis · On a fixed', start)
        self.assertNotIn('Hook pending', start)
        self.assertIn('Keyboard: LLM terminal', start)
        self.assertIsNotNone(frame.cursor)

        pane.focused = False
        app.switch_lens('evidence', evidence_id='run-accuracy')
        live.toggle_pin()
        live.hook_seen = True
        frame = compose(app, 152, 35, cli_context=live.caption())
        end = frame.plain()
        self.assertIn('Pinned · @run-accuracy', end)
        self.assertNotIn('@thesis', end)
        self.assertNotIn('Hook active', end)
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

    def test_picker_echo_does_not_wait_for_the_next_key_or_idle_tick(self):
        self.resize(120, 32)
        self.launch(navigation='graph', ai_off=True, monochrome=True)
        self.expect('ARGUMENT GRAPH')
        self.send(';t', 'Choose a CLI (q to close)')
        # Wait for each local echo before sending another character. A burst
        # would wake a keyboard-only wait and hide the extra 100 ms per key.
        samples = []
        for key in '가나다라마바사':
            start = time.monotonic()
            self.send(key, key)
            samples.append(time.monotonic() - start)
        # A multibyte key may arrive in more than one read.
        time.sleep(.03)
        after = len(self.output)
        key = '한'.encode()
        os.write(self.master, key[:1])
        time.sleep(.003)
        os.write(self.master, key[1:])
        self.expect('한', after=after)
        self.send('\x15q\r', 'LLM terminal disconnected')
        self.send('q')
        self.assert_restored(0)
        self.assertLess(sorted(samples)[3], .085, samples)

    def test_enter_before_mouse_release_reaches_only_the_pressed_pane(self):
        self.resize(120, 38)
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory) / 'claude'
            program.write_text(f'#!{sys.executable}\n' +
                               "print('LOCAL_READY', flush=True)\n"
                               "assert input() == '한글'\n"
                               "print('ONE_SUBMIT', flush=True)\ninput()\n")
            program.chmod(0o700)
            with patch.dict(os.environ, PATH=directory):
                self.launch(navigation='graph', ai_off=True, monochrome=True)
            self.expect('ARGUMENT GRAPH')
            self.send(';t', 'Choose a CLI (q to close)')
            self.send('1\r', 'LOCAL_READY')
            self.send('\x1b[<0;15;6M\x1b[<0;15;6m', 'Enter for Argument')
            self.send('\x1b[<0;90;14M한글\r\x1b[<0;90;14m', 'ONE_SUBMIT')
            self.send('\x1b[<0;15;6M\x1b[<0;15;6m\r', 'ARGUMENT GRAPH')
            self.send(';t', 'ONE_SUBMIT')
            self.send('\r', 'Choose a CLI (q to close)')
            self.send('q\r', 'LLM terminal disconnected')
            self.send('q')
            self.assert_restored(0)

    def test_bad_cli_output_keeps_graph_and_allows_another_picker(self):
        self.resize(120, 32)
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory) / 'claude'
            program.write_text(f'#!{sys.executable}\n' +
                               "import os, time\nos.write(1, b'\\x1b[1;2;3H')\ntime.sleep(10)\n")
            program.chmod(0o700)
            with patch.dict(os.environ, PATH=directory + os.pathsep + os.environ['PATH']):
                self.launch(navigation='graph', ai_off=True, monochrome=True)
            self.expect('ARGUMENT GRAPH')
            self.send(';t', 'Choose a CLI (q to close)')
            self.send('1\r', 'Cannot display CLI output')
            self.send(';t', 'Choose a CLI (q to close)')
            self.send('q\r', 'LLM terminal disconnected')
            self.send('q')
            self.assert_restored(0)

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
n = 0
def question():
    global n
    n += 1
    print('QUESTION_' + str(n), flush=True)
    input()
command = settings['hooks']['UserPromptSubmit'][0]['hooks'][0]['command']
question()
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
    question()
    reply = subprocess.run(shlex.split(command), input=b'{}', capture_output=True, check=True)
    turn = json.loads(json.loads(reply.stdout)['hookSpecificOutput']['additionalContext'].splitlines()[-1])['edit_turn']
    receipt = subprocess.run(helper + ['propose-topology', turn], input=json.dumps(revision).encode(),
                             capture_output=True, check=True)
    assert json.loads(receipt.stdout)['status'] == 'queued'
question()
reply = subprocess.run(shlex.split(command), input=b'{}', capture_output=True, check=True)
turn = json.loads(json.loads(reply.stdout)['hookSpecificOutput']['additionalContext'].splitlines()[-1])['edit_turn']
change = {'action': 'create_edge', 'body': {'source_id': 'claim-pruning', 'target_id': 'thesis',
                                          'edge_type': 'qualifies', 'rationale': 'Limit the claim.'}}
receipt = subprocess.run(helper + ['propose-topology', turn], input=json.dumps(change).encode(),
                         capture_output=True, check=True)
assert json.loads(receipt.stdout)['status'] == 'queued'
question()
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
            self.send('1\r', 'QUESTION_1')
            for n in range(2, 6):
                self.send('q\r', 'QUESTION_' + str(n))
            self.send('q\r', 'Claude Code exited (code 1).')
            self.expect('proposal for @thesis · Open Actions to review.')
            self.expect('ClaimBranch · @thesis')
            self.send('\x1c2\x0c', 'EVIDENCE GRAPH')
            self.send('\x1cq\r', 'LLM terminal disconnected')
            self.send('q', 'Pending LLM proposals')
            self.send('y')
            self.assert_restored(0)

    def test_all_detach_then_cli_literal_d_without_citation(self):
        self.resize(120, 38)
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory) / 'codex'
            program.write_text(f'#!{sys.executable}\n' + r"""
import json, os, subprocess, sys
print('LOCAL_READY', flush=True)
assert input() == 'D한'
cmd = [sys.executable, '-I', os.environ['CLAIMBRANCH_GRAPH_HELPER'], 'hook',
       os.environ['CLAIMBRANCH_GRAPH_ENDPOINT'], 'UserPromptSubmit']
data = json.loads(subprocess.check_output(cmd, input=b'{}'))
print('NO_REFERENCE' if data['hookSpecificOutput']['additionalContext'] ==
      'No graph node is cited for this turn.' else 'UNEXPECTED_REFERENCE', flush=True)
input()
""")
            program.chmod(0o700)
            with patch.dict(os.environ, PATH=directory):
                self.launch(navigation='graph', ai_off=True, monochrome=True)
            self.expect('ARGUMENT GRAPH')
            self.send(';t', 'Choose a CLI (q to close)')
            self.send('1\r', 'LOCAL_READY')
            self.send('\x1b[<0;15;6M\x1b[<0;15;6m')
            self.send('D', 'Detached')
            self.send(';t')
            self.send('D한\r', 'NO_REFERENCE')
            self.send('\r', 'Choose a CLI (q to close)')
            self.send('q\r', 'LLM terminal disconnected')
            self.send('q')
            self.assert_restored(0)

    def test_opt_in_graph_picker_uses_session_settings_and_resizes(self):
        with tempfile.TemporaryDirectory() as directory:
            program = Path(directory) / 'codex'
            program.write_text(f'#!{sys.executable}\n' + r"""
import json, os, subprocess, sys
assert 'CLAIMBRANCH_PICKER_KEY' not in os.environ
assert 'mcp_servers.claimbranch.command=' in str(sys.argv)
assert os.environ['CLAIMBRANCH_GRAPH_CLIENT_KEY'] not in str(sys.argv)
cmd = [sys.executable, '-I', os.environ['CLAIMBRANCH_GRAPH_HELPER']]
print('TEST_READY', flush=True)
for index in range(3):
    assert input() == 'read'
    raw = subprocess.check_output(cmd + ['hook', os.environ['CLAIMBRANCH_GRAPH_ENDPOINT'],
                                         'UserPromptSubmit'], input=b'{}')
    context = json.loads(raw)['hookSpecificOutput']['additionalContext']
    hook = json.loads(context.splitlines()[-1])
    args = {'context_id':hook['context_id'], 'names':['obs-1']}
    reply = json.loads(subprocess.check_output(cmd + ['read','open_nodes'], input=json.dumps(args).encode()))
    assert {'claim-comparison', 'claim-pruning-detail'} <= {e['to'] for e in reply['relations']}
    print('FOUND_' + str(index), flush=True)
input()
""")
            program.chmod(0o700)
            self.resize(80, 24)
            with patch.dict(os.environ, PATH=directory, CLAIMBRANCH_GRAPH_READ='1'):
                self.launch(navigation='graph', ai_off=True)
            self.expect('ARGUMENT GRAPH')
            self.send(';t', 'Choose a CLI (q to close)')
            self.send('1\r', 'TEST_READY')
            self.send('read\r', 'FOUND_0')
            for index, size in enumerate(((120,38), (180,46)), 1):
                after = len(self.output)
                self.resize(*size)
                self.expect('LLM TERMINAL', after=after)
                self.send('read\r', 'FOUND_' + str(index))
            self.send('\r', 'Choose a CLI (q to close)')
            self.send('q\r', 'LLM terminal disconnected')
            self.send('q')
            self.assert_restored(0)
