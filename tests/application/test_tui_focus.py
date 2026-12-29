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

    def test_command_prefix_routes_terminal_and_does_not_intercept_cli_input(self):
        from unittest.mock import patch
        terminal = Terminal.__new__(Terminal)
        terminal.app, terminal.modal = self.app, None
        with patch('claimbranch.application.tui_llm_terminal.open_terminal') as open_terminal:
            terminal.key(';')
            terminal.key('t')
            open_terminal.assert_called_once_with(terminal)
            terminal.key(';')
            terminal.key('escape')
            terminal.key('t')
            open_terminal.assert_called_once()
            forwarded = []
            self.app.embedded_terminal = SimpleNamespace(focused=True, key=forwarded.append)
            terminal.key('\x02')
            terminal.key('?')
            self.assertEqual(['\x02', '?'], forwarded)
            self.assertIsNone(terminal.modal)

    def test_chat_keeps_one_owner_per_question_and_parks_branch_drafts(self):
        from claimbranch.application.tui_chat import graph_chat
        from unittest.mock import patch
        for history in (self.history, replay_example('recorded', series=True)):
            app = TerminalWorkspace(history, ai_off=True)
            chat = graph_chat(app)
            first = app.selected_id
            with patch.object(app.service, 'compile_context', side_effect=AssertionError('outbound context')):
                chat.cite()
                draft = chat.current
                chat.key(('paste', 'A가 맞나?'))
                chat.key('left')
                chat.key('escape')
                app.select('run-accuracy')
                chat.cite()
                chat.cite()
                self.assertIs(draft, chat.current)
                self.assertEqual([first, 'run-accuracy'], list(draft.citations))
                self.assertEqual(len('A가 맞나?') - 1, draft.buffer.cursor)
                chat.cite(use_selected_owner=True)
                self.assertIsNot(chat.current, draft)
                chat.key('escape')
                app.select(first)
                chat.cite(use_selected_owner=True)
                self.assertIs(chat.current, draft)
                chat.key('escape')
                original_ref = app.ref
                app.switch_context(app.episode_id, 'alternative')
                self.assertIsNone(chat.current)
                chat.cite()
                self.assertIsNot(chat.current, draft)
                app.switch_context(app.episode_id, original_ref)
                self.assertIs(chat.current, draft)

    def test_chat_yields_graph_panes_and_ignores_missing_subjects(self):
        from unittest.mock import patch
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_actions import actions_ui
        with patch.object(Terminal, 'setup_styles'):
            terminal = Terminal(SimpleNamespace(getmaxyx=lambda: (42, 160)), self.app, None)
        terminal.key('o')
        terminal.key('A')
        self.assertFalse(hasattr(self.app, 'graph_chat'))
        terminal.key('o')
        terminal.key(';'); terminal.key('?')
        terminal.key('A')
        chat = self.app.graph_chat
        terminal.key('escape')
        self.assertEqual(['outline', 'chat'], [p[0] for p in panes(self.app, 160, 42)])
        menu = actions_ui(terminal)
        menu.open()
        menu.index = next(i for i, item in enumerate(menu.items()) if item.key == 'chat-pane')
        terminal.key('enter')
        for _ in range(4):
            terminal.key('tab')
        self.assertEqual('links', self.app.focus)
        self.app.focus = 'outline'
        terminal.key(';'); terminal.key('?')
        terminal.key('A')
        terminal.key('tab')
        terminal.key('delete')
        terminal.key('escape')
        self.assertIsNone(chat.current)
        self.assertFalse(chat.has_drafts())
        self.app.selected_id = 'missing-selection'
        chat.cite()
        self.assertFalse(chat.has_drafts())
        self.assertIn('unavailable', self.app.message)

    def test_claude_action_previews_only_selected_science_before_copy(self):
        import json
        from unittest.mock import patch
        from claimbranch.application.tui import Frame
        from claimbranch.application.tui_actions import actions_ui
        from claimbranch.application.tui_claude_terminal import claude_terminal
        size = (24, 80)
        with patch.object(Terminal, 'setup_styles'):
            terminal = Terminal(SimpleNamespace(getmaxyx=lambda: size), self.app, None)
        original_id = self.app.selected_id
        terminal.key(';'); terminal.key('?')
        terminal.key('A')
        terminal.key(('paste', '근거가  충분한가?'))
        terminal.key('escape')
        self.app.select('run-accuracy')
        terminal.key(';'); terminal.key('?')
        terminal.key('A')
        terminal.key('escape')
        terminal.key(';'); terminal.key('?')
        menu = actions_ui(terminal)
        with patch('sys.platform', 'darwin'):
            menu.index = next(i for i, item in enumerate(menu.items()) if item.key == 'claude-terminal')
            terminal.key('enter')
        ui = claude_terminal(terminal)
        q = self.app.graph_chat.current
        q.previous_requests.add('private-earlier-answer')
        with patch('subprocess.run') as runner:
            terminal.key('p')
            view = terminal.draw_modal(Frame(80, 24)).plain()
            self.assertIn('근거가  충분한가?', view)
            payload = json.loads(ui.preview)
            self.assertEqual([original_id, 'run-accuracy'], [r['id'] for r in payload['graph_context']['records']])
            self.assertNotIn('private-earlier-answer', ui.preview)
            terminal.key('c')
            runner.assert_not_called()
            terminal.key('end')
            terminal.draw_modal(Frame(80, 24))
            text = ui.preview
            terminal.key('c')
            self.assertEqual(text.encode(), runner.call_args.kwargs['input'])
            self.assertEqual(['/usr/bin/pbcopy'], runner.call_args.args[0])
            self.assertIsNone(ui.preview)
            terminal.key('p')
            terminal.draw_modal(Frame(80, 24))
            terminal.key('end')
            terminal.draw_modal(Frame(80, 24))
            q.buffer.text = 'A different question'
            terminal.key('c')
            self.assertEqual(1, runner.call_count)
            self.assertIsNone(ui.preview)
            with patch('claimbranch.application.tui_claude_terminal.launch', return_value='opened') as launch:
                terminal.key('enter')
                launch.assert_called_once_with(ui.folder, ui.claude)
        self.assertIsNone(terminal.modal)
        self.assertEqual('A different question', q.buffer.text)
        self.assertEqual(self.original, self.history.manifest())

    def test_claude_excerpt_can_refresh_revision_and_refuses_private_paths(self):
        from dataclasses import replace
        from unittest.mock import patch
        from claimbranch.application.tui_chat import graph_chat
        from claimbranch.application.tui_claude_terminal import excerpt
        from claimbranch.core.canonical import ContractError
        with patch.object(Terminal, 'setup_styles'):
            terminal = Terminal(SimpleNamespace(getmaxyx=lambda: (24, 80)), self.app, None)
        with self.assertRaisesRegex(ContractError, 'Cite'):
            excerpt(terminal)
        chat = graph_chat(self.app)
        chat.cite()
        question = chat.current
        key = self.app.selected_id
        question.citations[key] = replace(question.citations[key], view_digest='0'*64)
        with self.assertRaisesRegex(ContractError, 'revision'):
            excerpt(terminal)
        chat.cite()
        self.assertIn(key, excerpt(terminal))
        question.buffer.text = 'Check /Users/example/private'
        with self.assertRaisesRegex(ContractError, 'absolute'):
            excerpt(terminal)

    def test_official_terminal_targets_only_the_new_pane_or_mac_window(self):
        import os
        import tempfile
        import shlex
        from pathlib import Path
        from unittest.mock import patch
        from claimbranch.application import tui_claude_terminal as cli
        from claimbranch.core.canonical import ContractError
        with tempfile.TemporaryDirectory() as directory, patch('sys.platform', 'darwin'), patch.object(
                cli.shutil, 'which', side_effect=lambda name: '/usr/local/bin/' + name), patch(
                'subprocess.run') as runner, patch.dict(os.environ, HOME=directory, HERDR_PANE_ID='wE:p1'):
            cache = Path(directory)/'Library'/'Caches'
            cache.mkdir(parents=True, mode=0o700)
            runner.return_value.stdout = b'{"result":{"pane":{"pane_id":"wE:pA"}}}'
            cli.launch(cache/'first', '/usr/local/bin/claude')
            self.assertEqual(0o700, (cache/'first').stat().st_mode & 0o777)
            with self.assertRaisesRegex(ContractError, 'fresh'):
                cli.launch(cache/'first', '/usr/local/bin/claude')
            self.assertIn('wE:p1', runner.call_args_list[0].args[0])
            command = runner.call_args.args[0]
            self.assertEqual(['pane', 'run', 'wE:pA'], command[1:4])
            self.assertTrue(command[4].endswith(' /usr/local/bin/claude'))
            runner.reset_mock()
            runner.return_value.stdout = b'{"result":{"pane":{"pane_id":"wE:p1"}}}'
            with self.assertRaises(ContractError):
                cli.launch(cache/'second', '/usr/local/bin/claude')
            self.assertEqual(1, runner.call_count)
            runner.reset_mock()
            del os.environ['HERDR_PANE_ID']
            cli.launch(cache/'third', '/usr/local/bin/claude')
            args = runner.call_args.args[0]
            self.assertEqual(['/usr/bin/osascript', '-'], args[:2])
            self.assertEqual(['/bin/sh', '-c', 'cd "$1" && shift && exec "$@"', 'sh',
                              str(cache/'third'), '/usr/local/bin/claude'], shlex.split(args[2]))

            cache.chmod(0o777)
            with self.assertRaisesRegex(ContractError, 'writable'):
                cli.launch(cache/'shared', '/usr/local/bin/claude')
            self.assertFalse((cache/'shared').exists())

    def test_open_terminal_once_and_cite_selection_or_pin_in_the_same_conversation(self):
        import json
        import select
        import shlex
        import subprocess
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from claimbranch.application import llm_terminal_client as client
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        with patch.object(Terminal, 'setup_styles'):
            terminal = Terminal(SimpleNamespace(getmaxyx=lambda: (24, 80)), self.app, None)
        with patch.object(LiveTerminal, 'launch', autospec=True) as launch:
            terminal.key('A')
            launch.assert_not_called()
            for _ in range(2):
                terminal.key(';'); terminal.key('?')
                terminal.key('t')
            self.assertEqual(1, launch.call_count)
        live = terminal.live_terminal
        self.addCleanup(live.close)
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for name, (_, event, location) in client.CLIENTS.items():
                client.configure(folder, str(live.endpoint), name)
                config = json.loads((folder/location).read_text())
                command = shlex.split(config['hooks'][event][0]['hooks'][0]['command'])
                for selection, pin_key, expected in (
                        ('obs-1', False, 'obs-1'), ('obs-1', True, 'obs-1'),
                        ('run-accuracy', False, 'obs-1'), ('run-accuracy', True, 'run-accuracy')):
                    self.app.select(selection)
                    if pin_key:
                        terminal.key('A')
                    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as tool:
                        self.assertTrue(select.select([live.sock], [], [], 4)[0])
                        live.poll()
                        result = json.loads(tool.communicate(timeout=4)[0])['hookSpecificOutput']
                    self.assertEqual(event, result['hookEventName'])
                    record = json.loads(result['additionalContext'].split('\n', 1)[1])
                    self.assertEqual(expected, record['id'])
                    self.assertIn('@' + expected, result['additionalContext'].splitlines()[0])
                    self.assertEqual(self.app.view['digest'], record['revision'])
                    self.assertNotIn('source_ref', record['fields'])
        self.assertEqual(self.original, self.history.manifest())

    def test_returning_to_session_tolerates_a_changed_herdr_layout(self):
        from unittest.mock import patch
        from claimbranch.application import tui_llm_terminal as cli
        terminal = SimpleNamespace(app=self.app)
        live = cli.LiveTerminal(terminal)
        self.addCleanup(live.close)
        terminal.live_terminal = live
        live.pane = 'w1:p2'
        with patch.dict(cli.os.environ, {'HERDR_PANE_ID': 'w1:p1'}), patch.object(cli.subprocess, 'run') as host:
            for response in (b'{"result":{"neighbor":null}}', b'{}'):
                host.return_value.stdout = response
                cli.open_terminal(terminal)
                self.assertIs(live, terminal.live_terminal)
            self.assertIn('Could not locate', self.app.message)
            self.assertEqual(['neighbor', 'neighbor'], [call.args[0][2] for call in host.call_args_list])

    def test_submit_hook_refuses_a_stale_or_sensitive_card_without_reusing_previous(self):
        import json
        import socket
        from unittest.mock import patch
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        with patch.object(Terminal, 'setup_styles'):
            terminal = Terminal(SimpleNamespace(getmaxyx=lambda: (24, 80)), self.app, None)
        live = LiveTerminal(terminal)
        self.addCleanup(live.close)

        def fetch():
            with socket.socket(socket.AF_UNIX) as peer:
                peer.connect(str(live.endpoint))
                peer.sendall(b'H')
                self.assertTrue(live.poll())
                return json.loads(peer.recv(20000))

        self.assertEqual(self.app.selected_id, fetch()['id'])
        self.assertTrue(live.hook_seen)
        with socket.socket(socket.AF_UNIX) as picker:
            picker.connect(str(live.endpoint))
            picker.sendall(b'P')
            self.assertTrue(live.poll())
            self.assertTrue(live.hook_seen)  # The picker preview does not reset the active hook.
        with patch.object(self.app.service, 'query', side_effect=OSError('record unavailable')):
            self.assertIsNone(fetch())
            self.assertIsNone(live.citation())
        self.assertEqual(self.app.selected_id, fetch()['id'])
        live.toggle_pin()
        self.app.select('run-accuracy')
        with patch.dict(self.app.view, {'ref': 'another-branch'}):
            self.assertIsNone(fetch())
        live.toggle_pin()
        with patch.object(self.app.service, 'query', return_value={**self.app.view, 'digest': 'stale'}):
            self.assertIsNone(fetch())
        self.app.select('obs-1')
        self.app.nodes['obs-1']['content']['statement'] = '/Users/researcher/private'
        self.assertIsNone(live.citation())
        self.assertIn('sensitive', live.notice)
        with patch.object(self.app.service, 'query', return_value=self.app.view):
            self.assertIsNone(fetch())

    def test_pending_socket_peer_does_not_block_a_ready_citation(self):
        import json
        import socket
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        terminal = SimpleNamespace(app=self.app)
        with socket.socket(socket.AF_UNIX) as waiting, socket.socket(socket.AF_UNIX) as ready:
            live = LiveTerminal(terminal)
            self.addCleanup(live.close)
            waiting.settimeout(2)
            ready.settimeout(2)
            waiting.connect(str(live.endpoint))
            self.assertFalse(live.poll())
            ready.connect(str(live.endpoint))
            ready.sendall(b'H')
            self.assertTrue(live.poll())
            self.assertEqual(self.app.selected_id, json.loads(ready.recv(20_000))['id'])
            waiting.sendall(b'P')
            self.assertTrue(live.poll())
            self.assertEqual(self.app.selected_id, json.loads(waiting.recv(20_000))['id'])

    def test_native_turn_keeps_its_citation_until_the_client_submits_again(self):
        import json
        import socket
        from claimbranch.application.tui import Frame
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        from claimbranch.core.canonical import ContractError, canonical_bytes, decode
        from claimbranch.core.paper_changes import AmendmentLineage
        terminal = Terminal.__new__(Terminal)
        terminal.app = self.app
        live = LiveTerminal(terminal)
        self.addCleanup(live.close)

        def send(request):
            with socket.socket(socket.AF_UNIX) as peer:
                peer.settimeout(2)
                peer.connect(str(live.endpoint))
                payload = b'J' + json.dumps(request).encode()
                peer.sendall(payload)
                self.assertFalse(live.poll())
                peer.sendall(b'\n')
                self.assertTrue(live.poll())
                return json.loads(peer.recv(20_000))

        self.app.select('claim-pruning')
        first = send({'action': 'begin', 'key': live.picker_key, 'client': 'Claude Code'})['key']
        self.assertIsNone(live.turn)
        self.assertEqual(b'null\n', live.read_message(b'H'))
        citation = send({'action': 'cite', 'key': first})
        self.assertEqual('claim-pruning', citation['id'])
        first_turn = live.turn
        terminal.modal = 'llm-review'
        terminal.native_plan_id = None
        terminal.save_scroll = 0
        manifest = self.app.paper.history.manifest()
        plan = {'objective': '블라인드 비교', 'conditions': 'Hold sample and rubric fixed',
                'metric': {'name': 'Preference', 'unit': 'fraction', 'definition': 'Blind vote',
                           'comparison': 'Rubric model versus baseline'}}
        request = {'action': 'propose-plan', 'key': first, 'schema': 'claimbranch.native-plan/v1',
                   'turn_id': citation['edit_turn'], 'plan': plan}
        self.app.select('claim-comparison')
        self.assertEqual('claim-pruning', json.loads(first_turn.excerpt)['id'])
        self.assertIs(first_turn, live.turn)
        self.assertIsNone(send({**request, 'schema': 'claimbranch.native-plan/v2'}))
        self.assertEqual('refused', send({**request, 'plan': {**plan, 'claim_id': 'claim-comparison'}})['status'])
        self.assertEqual('refused', send({**request, 'plan': {**plan, 'objective': 'bad\x1b[2J'}})['status'])
        receipt = send(request)
        self.assertEqual(('queued', 'claim-pruning'), (receipt['status'], receipt['claim_id']))
        self.assertEqual(receipt, send(request))
        proposal = live.terminal.native_plans[receipt['proposal_id']]
        from claimbranch.application.native_graph_proposals import proposal_cards
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryButton
        self.app.native_proposal_cards = proposal_cards(terminal, [proposal])
        self.assertEqual([(proposal.id, 'claim-pruning')],
                         [(card.id, card.anchor) for card in self.app.native_proposal_cards])
        self.app.navigation = 'graph'
        wide = compose(self.app, 240, 55)
        self.assertNotIn(proposal.id, wide.graph_hits)
        self.assertIn(proposal.id, wide.proposal_hits)
        px, py, pw, ph = wide.proposal_hits[proposal.id]
        annotation = '\n'.join(line[px:px + pw] for line in wide.plain().splitlines()[py:py + ph])
        self.assertIn('tests', annotation)
        self.assertIn('AI', annotation)
        self.assertEqual(wide.graph_hits['claim-pruning'][1], py)
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (55, 240))
        terminal._paint_proposal_hits = wide.proposal_hits
        terminal._paint_graph_context = terminal.graph_click_context()
        terminal._paint_layout = (240, 55, tuple(panes(self.app, 240, 55)), None)
        terminal.modal = None
        terminal.key(PrimaryButton(px, py, True))
        terminal.key(PrimaryButton(px, py, False))
        self.assertEqual(('llm-review', proposal.id), (terminal.modal, terminal.native_plan_id))
        self.assertEqual('claim-comparison', self.app.selected_id)
        self.assertEqual(manifest, self.app.paper.history.manifest())
        from dataclasses import replace
        first_card = self.app.native_proposal_cards[0]
        self.app.native_proposal_cards += (replace(first_card, id='another-pending'),)
        dense = compose(self.app, 240, 55)
        self.assertIn('AI 2 proposals', dense.plain())
        self.assertIn(proposal.id, dense.proposal_hits)
        self.app.native_proposal_cards = (first_card,)
        self.app.navigation, self.app.native_plan_count = 'graph', 1
        self.app.select('thesis')
        self.app.collapsed.add('thesis')
        terminal.modal = None
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (24, 48))
        terminal._paint_proposal_hits = {}
        painted = compose(self.app, 48, 24)
        self.assertNotIn('claim-pruning', painted.graph_hits)
        self.assertEqual({}, painted.proposal_hits)
        terminal._paint_graph_controls = painted.graph_control_hits
        terminal._paint_graph_context = terminal.graph_click_context()
        terminal._paint_layout = (48, 24, tuple(panes(self.app, 48, 24)), None)
        _, label, x, y, _ = next(hit for hit in painted.graph_control_hits if hit[0] == 'llm-review')
        self.assertEqual('[Proposals 1]', label)
        self.assertIn(label, painted.plain())
        terminal.key(PrimaryButton(x, y, True))
        terminal.key(PrimaryButton(x + 1, y, False))
        self.assertIsNone(terminal.modal)
        terminal.key(PrimaryButton(x, y, True))
        terminal.key(PrimaryButton(x, y, False))
        self.assertEqual('llm-review', terminal.modal)
        self.assertEqual(receipt['proposal_id'], terminal.native_plan_id)
        self.assertEqual('Claude Code', proposal.client)
        self.assertEqual('planned', proposal.amendment['body']['status'])
        self.assertEqual('블라인드 비교', proposal.amendment['body']['objective'])
        origin = proposal.lineage()
        edited = proposal.amendment
        edited['body']['conditions'] = 'Include a human-only baseline'
        restored = AmendmentLineage.restore(origin.revise(edited).payload)
        self.assertTrue(restored.ai_influenced)
        self.assertEqual(edited, restored.amendment)
        origin_record = decode(restored.payload)
        retained = origin_record['revisions'][0]['native_origin']
        self.assertEqual(citation['revision'], retained['citation']['revision'])
        self.assertEqual('claim-pruning', retained['citation']['id'])
        self.assertEqual(plan['conditions'], origin_record['revisions'][0]['amendment']['body']['conditions'])
        with self.assertRaisesRegex(ContractError, 'managed typed adoption'):
            restored.revise(edited, proposal_origin={})
        retained['citation']['revision'] = '0' * 64
        with self.assertRaisesRegex(ContractError, 'original claim citation changed'):
            AmendmentLineage.restore(canonical_bytes(origin_record))
        self.assertEqual('refused', send({**request, 'plan': {**plan, 'objective': 'Other experiment'}})['status'])
        self.app.switch_ref()
        branch_review = terminal.draw_modal(Frame(100, 32)).plain()
        self.assertEqual('alternative', self.app.ref)
        self.assertIn('@claim-pruning', branch_review)
        self.assertEqual('main', proposal.owner[1])
        self.app.switch_ref()
        self.app.select('claim-comparison')
        split = Frame(140, 38)
        split.put(15, 91, 'CLI still visible')
        rendered = terminal.draw_modal(split, review_width=86).plain()
        self.assertIn('CLI still visible', rendered)
        self.assertIn('Proposed link · tests', rendered)
        self.assertIn('@claim-pruning', rendered)
        self.assertIn('블라인드 비교', rendered)
        self.assertNotIn('@claim-comparison', rendered)
        terminal.modal_key('d')
        self.assertEqual('previously-delivered', send(request)['status'])
        self.assertEqual({}, live.terminal.native_plans)
        self.assertEqual(manifest, self.app.paper.history.manifest())
        self.assertIsNone(send({'action': 'cite', 'key': '한글'}))
        self.assertIsNone(send({'action': 'begin', 'key': None, 'client': 'Codex'}))
        self.assertEqual('claim-comparison', send({'action': 'cite', 'key': first})['id'])
        self.assertNotEqual(first_turn.identity, live.turn.identity)
        self.assertEqual('refused', send(request)['status'])
        second = send({'action': 'begin', 'key': live.picker_key, 'client': 'Codex'})['key']
        self.assertIsNone(live.turn)
        self.assertIsNone(send({'action': 'cite', 'key': first}))
        self.assertIsNone(send(request))
        self.assertEqual('claim-comparison', send({'action': 'cite', 'key': second})['id'])
        send({'action': 'end', 'key': live.picker_key})
        self.assertIsNone(send({'action': 'cite', 'key': second}))
        self.assertIsNone(live.turn)

    def test_cursor_excerpt_withholds_private_text_and_retains_imported_influence(self):
        from copy import deepcopy
        from claimbranch.application.tui_llm_terminal import selected_record
        from claimbranch.core.canonical import ContractError
        self.app.select('obs-1')
        node = deepcopy(self.app.nodes['obs-1'])
        node['content'].update(imported_source={'contributor': 'mixed', 'private_source': 'secret ledger'},
                               note='private note', artifact_refs=['private artifact'])
        self.app.view['nodes'] = [node if item['id'] == 'obs-1' else item for item in self.app.view['nodes']]
        record = selected_record(self.app)
        self.assertIn('AI-assisted', ' '.join(record['provenance']))
        self.assertNotIn('secret ledger', str(record))
        self.assertNotIn('private note', str(record))
        self.assertNotIn('private artifact', str(record))
        node['content']['statement'] = 'at /Users/researcher/private.csv'
        with self.assertRaises(ContractError):
            selected_record(self.app)
        node['kind'] = 'critique-question'
        reference = selected_record(self.app)
        self.assertEqual('critique-question', reference['kind'])
        self.assertEqual({}, reference['fields'])
        self.assertNotIn('private.csv', str(reference))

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

    def test_label_index_refreshes_on_same_size_projection_change(self):
        app = self.app
        edge = next(edge for edge in app.view['relations'] if edge['scientific']
                    and app.nodes[edge['source_id']]['kind'] == 'observation'
                    and app.nodes[edge['target_id']]['kind'] == 'claim')
        node = edge['source_id']
        number, _ = app.evidence_label(node).split(' · ')
        edge['scientific'] = False
        app._build_outline()
        count = len({link.target_id for link in app.claim_uses(node)})
        self.assertEqual(f"{number} · {count} claim{'s' if count != 1 else ''}", app.evidence_label(node))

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



class ArgumentWorkspaceTests(unittest.TestCase):
    def setUp(self):
        from claimbranch.application.tui_argument import Argument
        self.app = TerminalWorkspace(replay_example('manual', paper=True), ai_off=True)
        self.app.collapsed.clear()
        self.app.argument = Argument()
        self.t = Terminal.__new__(Terminal)
        self.t.app, self.t.modal = self.app, None
        self.t.screen = SimpleNamespace(getmaxyx=lambda: (38, 120))
        self.app.mouse_scroll = True

    def test_selected_source_keeps_comparison_and_shows_the_measurement_once(self):
        app = self.app
        for size in ((80, 24), (120, 38), (180, 46)):
            for key in app.nodes:
                app.select(key)
                frame = compose(app, *size)
                box = graph_scene(app).boxes[key]
                self.assertEqual((box.width, box.height), frame.graph_hits[key][2:])
                text = " ".join(card_lines(app, key, box.width))
                self.assertIn(app.title(key), text, (size, key))
                if key == 'obs-1':
                    self.assertEqual(text.count("0.4 percentage points"), 1)
        app.select("obs-1")
        content = app.nodes["obs-1"]["content"]
        content.update(statement="A comparison against 10.4 percentage points.", title="Mask")
        self.assertEqual("0.4 percentage points", card_lines(app, "obs-1", 30)[-1])
        content.update(statement="An unexpectedly long result. " * 90)
        lines = card_lines(app, "obs-1", 30)
        self.assertTrue(lines[-2].endswith("…"))
        self.assertEqual("0.4 percentage points", lines[-1])
        content["statement"] = "0.4 percentage points gain. " + "Long detail. " * 90
        text = " ".join(card_lines(app, "obs-1", 30))
        self.assertEqual(1, text.count("0.4 percentage points"))
        content.update(value="500", metric={"unit": "ms"}, statement="Baseline was 1,500 ms.")
        self.assertEqual("500 ms", card_lines(app, "obs-1", 30)[-1])

    def test_map_click_uses_the_visible_shared_occurrence(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryClick
        app, t = self.app, self.t
        app.select("claim-pruning")
        t.key(" ")
        t.screen.getmaxyx = lambda: (52, 187)
        frame = compose(app, 187, 52)
        t._paint_layout = (187, 52, tuple(panes(app, 187, 52)), None)
        t._paint_graph_context = t.graph_click_context()
        t._argument_hits = frame.argument_hits
        x, y, *_ = frame.graph_hits["obs-1"]
        t.key(PrimaryClick(x, y))
        self.assertEqual({"claim-pruning"}, app.collapsed)
        self.assertEqual(("thesis", "claim-comparison", "obs-1"), app.selected_path)
        self.assertIn("obs-2", [r.node_id for r in app.siblings()])

    def test_wheel_at_limit_does_not_lose_selection_on_resize(self):
        self.app.select("obs-1")
        self.t.screen.getmaxyx = lambda: (52, 220)
        before = compose(self.app, 220, 52)
        self.t.key(Wheel(99, 13, dy=1))
        self.assertEqual(before.graph_hits, compose(self.app, 220, 52).graph_hits)
        self.assertIn("obs-1", compose(self.app, 80, 24).graph_hits)

    def test_assistant_tabs_are_presentation_only_and_bound_to_mouse_focus(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryClick
        app,t=self.app,self.t
        before=app.paper.history.manifest()
        t.key('g')
        t.key('terminal-focus')
        self.assertEqual(['all','assistant'], [p[0] for p in panes(app,120,38)])
        self.assertFalse(getattr(t,'live_terminal',None))
        self.assertIn('Choose a CLI',compose(app,120,38).plain())
        for event in ('tab', 'backtab'):
            t.key(event)
            self.assertIsNone(getattr(t, '_graph_control', None))
            self.assertTrue(app.argument.assistant)
            self.assertEqual('outline',app.focus)
        sent=[]
        pane=app.embedded_terminal=SimpleNamespace(focused=False,key=sent.append,draw=lambda *a,**kw:None)
        for tab in (True,False,True):
            frame=compose(app,120,38)
            t._paint_layout=(120,38,tuple(panes(app,120,38)),None)
            t._paint_graph_context=t.graph_click_context()
            t._argument_hits=frame.argument_hits
            x,y,*_=next(hit for hit in frame.argument_hits if hit[-1]==('tab',tab))
            t.key(PrimaryClick(x,y))
            self.assertEqual(tab,pane.focused)
            if tab:
                t.key(';')
                t.key('t')
        self.assertEqual([';','t']*2,sent)
        t.key('terminal-focus')
        self.assertIn('ARGUMENT GRAPH',compose(app,120,38).plain())
        self.assertIs(pane,app.embedded_terminal)
        self.assertTrue(app.argument.tree_focus)
        t.key('enter')
        self.assertEqual('detail',app.focus)
        t.key('terminal-focus')
        self.assertEqual(['all','embedded'], [p[0] for p in panes(app,120,38)])
        self.assertEqual(before,app.paper.history.manifest())

    def test_private_selection_clears_the_actual_hook_except_a_deliberate_pin(self):
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        live=self.t.live_terminal=LiveTerminal(self.t)
        self.addCleanup(live.close)
        self.app.select('obs-1')
        key=live.client_request(dict(action='begin',client='Claude Code',key=live.picker_key))['key']
        def cite():
            return live.client_request(dict(action='cite',key=key))
        self.assertIn('edit_turn',cite())
        self.app.argument.overlay.choose('private')
        self.assertIsNone(live.caption().node_id)
        self.assertIsNone(cite())
        self.assertIsNone(live.turn)
        self.app.argument.overlay.choose(None)
        self.t.key('A')
        self.app.argument.overlay.choose('private')
        self.assertEqual('obs-1',cite()['id'])
        self.t.key('D')
        self.app.argument.overlay.choose(None)
        self.assertIsNone(cite())
        self.assertIsNone(live.turn)
        self.t.key('D')
        self.assertEqual('obs-1',cite()['id'])

    def test_box_press_routes_arrows_immediately_and_highlights_only_the_owner(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryButton, PrimaryClick
        app, t = self.app, self.t
        app.select('replication')
        x = app.argument.layout(120, 38).tree

        def paint():
            f = compose(app, 120, 38)
            t._paint_layout = (120, 38, tuple(panes(app, 120, 38)), None)
            t._paint_graph_context = t.graph_click_context()
            t._argument_hits = f.argument_hits
            return f

        paint()
        t.key(PrimaryButton(0, 3, True))
        f = paint()
        self.assertIn('▸ All', f.plain())
        self.assertEqual(('accent', 'border'), (f.cells[3][0][1], f.cells[3][x][1]))
        t.key('down')
        t.key(PrimaryButton(0, 3, False))
        self.assertEqual('replication', app.selected_id)
        paint()
        t.key(PrimaryButton(x + 1, 4, True))
        f = paint()
        self.assertIn('▸ ARGUMENT GRAPH', f.plain())
        self.assertEqual(('border', 'accent'), (f.cells[3][0][1], f.cells[3][x][1]))
        self.assertEqual('replication', app.selected_id)
        t.key('down')
        t.key(PrimaryButton(x + 1, 4, False))
        self.assertEqual('run-accuracy', app.selected_id)
        for col, row, tree in ((2, 4, True), (119, 3, False), (0, 9, True), (x + 5, 3, False)):
            paint()
            t.key(PrimaryClick(col, row))
            self.assertEqual(tree, app.argument.tree_focus)
            self.assertEqual('run-accuracy', app.selected_id)

    def test_argument_arrows_follow_the_map_across_parents_and_unlinked_neighbors(self):
        app = self.app
        before = app.paper.history.manifest()
        for width, height in ((80, 24), (120, 38), (190, 56)):
            self.t.screen.getmaxyx = lambda: (height, width)
            app.select('replication')
            for direction, target in (
                ('down', 'run-accuracy'), ('up', 'replication'),
                ('down', 'run-accuracy'), ('left', 'obs-1'),
                ('down', 'obs-2'), ('left', 'anchor'), ('down', 'anchor'), ('right', 'obs-2'),
                ('right', 'interpretation'), ('right', 'interpretation'),
            ):
                compose(app, width, height)
                self.t.key(direction)
                self.assertEqual(target, app.selected_id, (width, direction))
                self.assertFalse(app.argument.tree_focus)
        self.assertEqual(before, app.paper.history.manifest())

    def test_argument_arrows_respect_all_folds_and_use_the_open_shared_path(self):
        app = self.app
        app.select('claim-pruning')
        for event in ('g', 'left', 'escape'):
            self.t.key(event)
        self.assertFalse(app.argument.tree_focus)
        compose(app, 120, 38)
        self.assertNotIn('replication', graph_scene(app).boxes)
        app.select('claim-comparison')
        self.t.key('right')
        self.assertEqual(('thesis', 'claim-comparison', 'obs-1'), app.selected_path)
        self.assertEqual({'claim-pruning'}, app.collapsed)
        self.assertNotIn('claim-pruning-detail', graph_scene(app).boxes)

    def test_siblings_stay_under_the_displayed_parent(self):
        app = self.app
        path = ('thesis','claim-comparison','obs-1')
        app.select('obs-1', path=path)
        before = app.paper.history.manifest()
        for key in ('g','right','up'):
            self.t.key(key)
            self.assertEqual(path, app.selected_path)
        self.t.key('down')
        self.assertEqual(path[:-1]+('obs-2',), app.selected_path)
        self.t.key('down')
        self.assertEqual('obs-2', app.selected_id)
        self.t.key('up')
        self.t.key('left')
        self.assertEqual(path[:-1], app.selected_path)
        self.assertEqual(before, app.paper.history.manifest())

    def test_occurrence_and_typed_edges_in_all_and_nearby(self):
        app = self.app
        app.select('claim-comparison')
        for w,h in [(80,24),(120,38),(187,52)]:
            f = compose(app,w,h)
            for name in (' All ', 'ARGUMENT GRAPH',' Nearby ','↗','+ supports','! challenges','~ qualifies'):
                self.assertIn(name, f.plain())
            self.assertNotIn('2 Experiments', f.plain())
            self.assertEqual([w]*h,[cell_width(row) for row in f.plain().splitlines()])
        self.assertIn('C1 qualifies T', f.plain())
        self.assertIn('C1 part of T', f.plain())
        self.assertIn('E1 supports C1', f.plain())
        self.assertTrue(any(hit[-1]==('tree',('thesis','claim-comparison','obs-1')) for hit in f.argument_hits))

    def test_wheel_and_fold_preserve_selection(self):
        app = self.app
        app.select('claim-comparison')
        self.t.key(' ')
        text = compose(app,120,38).plain()
        self.assertIn('▶',text)
        path = app.selected_path
        for direction in (500,-500):
            self.t.wheel(Wheel(4,10,dy=direction))
            compose(app,120,38)
            self.assertEqual(path, app.selected_path)

    def test_exact_badges_folds_and_back_from_shared_use(self):
        app = self.app
        for e in app.view['relations']:
            if e['source_id']=='obs-1' and e['type']=='supports':
                e['type']='challenges' if e['target_id']=='claim-comparison' else 'qualifies'
        app._build_outline()
        path=('thesis','claim-comparison','obs-1')
        app.select('obs-1',path=path)
        f=compose(app,187,52)
        self.assertIn('E1 challenges C1',f.plain())
        self.assertIn('E1 qualifies C3',f.plain())
        self.assertEqual(2,sum(1 for *_,(k,v) in f.argument_hits if k=='tree' and v[-1]=='obs-1'))
        for x,y,w,h,(kind,target) in f.argument_hits:
            if kind=='tree' and target[-1]=='obs-1':
                self.assertEqual('!' if path==target else '~',f.plain().splitlines()[y].split('E1')[1].strip()[0])
        for key in ('g','g'):
            self.t.key(key)
        self.assertEqual(app._paths['obs-1'],app.selected_path)
        self.t.key('escape')
        self.assertEqual(path,app.selected_path)
        self.t.key('left')
        self.t.key(' ')
        f=compose(app,187,52)
        self.assertIn('Folded  ! 1  ~ 0',f.plain())
        # Only the folded occurrence disappears. The shared observation is
        # still drawn via its other, open owner.
        self.assertNotIn(path, [r.path for r in app.rows()])
        self.assertIn('obs-1', f.graph_hits)
        self.assertIn(app._paths['obs-1'],[r.path for r in app.rows()])

    def test_card_crops_the_same_unfolded_map_and_keeps_siblings(self):
        app = self.app
        app.select('claim-comparison')
        full = compose(app, 187, 52)
        scene = graph_scene(app)
        self.assertEqual(set(app.nodes), set(full.graph_hits))
        self.assertIn('claim-pruning', full.graph_hits)
        self.t.screen = SimpleNamespace(getmaxyx=lambda: (52, 187))
        self.t.key('enter')
        card = compose(app, 187, 52)
        self.assertIs(scene, graph_scene(app))
        self.assertIn('claim-pruning', card.graph_hits)
        self.assertIn('claim-comparison', card.graph_hits)
        original = app.argument.pan
        app.argument.wheel(app, Wheel(178, 10, dy=5), 187, 52)
        self.assertFalse(app.argument.key(app, 'L'))
        self.assertEqual(original, app.argument.pan)
        self.assertLess(len(card.graph_hits), len(full.graph_hits))
        self.assertTrue(all(x + w < app.argument.layout(187, 52, True).end
                            for x, y, w, h in card.graph_hits.values()))
        self.t.key('escape')
        self.assertEqual(full.graph_hits, compose(app, 187, 52).graph_hits)

    def test_pan_clips_hits_and_clicks_unrelated_claim_without_changing_evidence(self):
        app = self.app
        app.select('claim-comparison')
        path = app.selected_path
        f = compose(app, 120, 38)
        scene = graph_scene(app)
        for key in ('L', 'J', ']', 'page-down'):
            self.t.key(key)
        shifted = compose(app, 120, 38)
        self.assertNotEqual(f.graph_hits, shifted.graph_hits)
        self.assertEqual(path, app.selected_path)
        self.assertIs(scene, graph_scene(app))
        self.t.key('escape')
        self.assertEqual(f.graph_hits, compose(app, 120, 38).graph_hits)
        compose(app, 80, 24)
        scene = graph_scene(app)
        box = scene.boxes['claim-pruning']
        app.argument.follow = False
        app.argument.pan = box.x + 2, box.y + 1
        clipped = compose(app, 80, 24)
        rect = clipped.graph_hits['claim-pruning']
        self.assertEqual((box.width - 2, box.height - 1), rect[2:])
        self.assertIn((*rect, ('node', 'claim-pruning')), clipped.argument_hits)
        app.argument.act(app, ('node', 'claim-pruning'))
        self.assertEqual('claim-pruning', app.selected_id)
        self.assertTrue(app.argument.follow)

    def test_drag_or_resize_after_press_does_not_activate_a_row(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryButton, PrimaryDrag
        app, t = self.app, self.t
        f = compose(app, 120, 38)
        t._paint_layout = (120, 38, tuple(panes(app, 120, 38)), None)
        t._paint_graph_context = t.graph_click_context()
        t._argument_hits = f.argument_hits
        x, y, *_ = next(hit for hit in f.argument_hits if hit[-1] == ('tree', ('thesis', 'anchor')))
        t.key(PrimaryButton(x, y, True))
        t.key(PrimaryDrag(x + 3, y + 1))
        t.key(PrimaryButton(x, y, False))
        self.assertTrue(app.argument.tree_focus)
        self.assertEqual('thesis', app.selected_id)
        t.key(PrimaryButton(x, y, True))
        t.screen.getmaxyx = lambda: (23, 79)
        t.key(PrimaryButton(x, y, False))
        self.assertEqual('thesis', app.selected_id)
        self.assertNotIn('▸ All', compose(app, 79, 23).plain())
        self.assertIn('▸ All', compose(app, 120, 38).plain())

    def test_mouse_binds_the_painted_occurrence_and_ignores_stale_release(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryButton, PrimaryClick
        app,t=self.app,self.t
        path=('thesis','claim-comparison','obs-1')
        f=compose(app,120,38)
        t._paint_layout=(120,38,tuple(panes(app,120,38)),None)
        t._paint_graph_context=t.graph_click_context()
        t._argument_hits=f.argument_hits
        x,y,*_=next(hit for hit in f.argument_hits if hit[-1]==('tree',path))
        t.key(PrimaryButton(x,y,True))
        app.collapsed.add('claim-comparison')
        t.key(PrimaryButton(x,y,False))
        self.assertEqual(('thesis',),app.selected_path)
        app.collapsed.clear()
        t.key(PrimaryClick(x,y))
        self.assertEqual(path,app.selected_path)
        self.assertTrue(app.argument.tree_focus)
        t.key('right')
        self.assertEqual(path,app.selected_path)

    def test_select_parent_and_toggle_only_at_disclosure(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryClick
        app,t=self.app,self.t
        path=('thesis','claim-comparison')
        for action in ('tree','fold'):
            f=compose(app,120,38)
            t._paint_layout=(120,38,tuple(panes(app,120,38)),None)
            t._paint_graph_context=t.graph_click_context()
            t._argument_hits=f.argument_hits
            x,y,*_=next(hit for hit in f.argument_hits if hit[-1]==(action,path))
            t.key(PrimaryClick(x,y))
            self.assertEqual(path,app.selected_path)
            self.assertEqual(action=='fold',app.selected_id in app.collapsed)

    def test_proposal_click_has_priority_and_keeps_owner(self):
        from unittest.mock import patch
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryClick
        app,t=self.app,self.t
        card=SimpleNamespace(anchor='thesis',id='idea',heading='Draft',title='Check this',relation=None)
        app.native_proposal_cards=[card]
        t.screen=SimpleNamespace(getmaxyx=lambda:(52,187))
        f=compose(app,187,52)
        t._paint_layout=(187,52,tuple(panes(app,187,52)),None)
        t._paint_graph_context=t.graph_click_context()
        t._argument_hits=f.argument_hits
        t._paint_proposal_hits=f.proposal_hits
        x,y,*_=f.proposal_hits['idea']
        with patch('claimbranch.application.native_graph_proposals.pending_plans', return_value=[card]):
            t.key(PrimaryClick(x,y))
        self.assertEqual('llm-review',t.modal)
        self.assertEqual(('thesis',),app.selected_path)

    def test_disconnected_and_identical_titles_use_ids(self):
        app=self.app
        app.view['relations']=[e for e in app.view['relations'] if 'anchor' not in (e['source_id'],e['target_id'])]
        app.nodes['anchor']['content']['title']=app.title('thesis')
        app._build_outline()
        app.select('anchor')
        self.assertIn('Unlinked',compose(app,120,38).plain())
        self.t.key('up')
        self.assertEqual('thesis',app.selected_id)
        self.t.key('down')
        self.assertEqual(('anchor',),app.selected_path)


if __name__ == '__main__':
    unittest.main()
