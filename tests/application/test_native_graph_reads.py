"""Synthetic scientific reads with no provider or paper I/O."""
import json
import unittest
from unittest.mock import patch

from claimbranch.application.native_graph_reads import Graph, scope
from claimbranch.application.tui_model import TerminalWorkspace
from claimbranch.fixtures import replay_example


class GraphReadTests(unittest.TestCase):
    def setUp(self):
        self.app = TerminalWorkspace(replay_example('manual', paper=True), navigation='graph', ai_off=True)
        self.graph = Graph.verified(self.app, scope(self.app.view))

    def test_project_before_matching(self):
        view = self.app.view
        for n in view['nodes']:
            n['content'].update(note='SECRET', source_ref='SECRET', artifact_refs=['SECRET'])
        view['nodes'][0]['content']['statement'] = 'SECRET'
        view['relations'][0]['rationale'] = 'SECRET'
        view['nodes'].append(dict(kind='critique-question', id='Q', content=dict(statement='SECRET')))
        view['nodes'].append(dict(kind='idea', id='SECRET', content={}))
        view['nodes'][1]['content']['statement'] = 'Read /private/tmp/SECRET'
        graph = Graph.project(view)
        self.assertNotIn('SECRET', json.dumps(vars(graph)))
        self.assertEqual([], graph.entities['Q']['observations'])
        self.assertIn('statement', graph.entities['claim-comparison']['withheld'])

    def test_verified_view_does_not_read_buffers(self):
        self.app.view['nodes'][1]['content']['statement'] = 'UNSAVED'
        self.assertNotIn('UNSAVED', str(Graph.verified(self.app, self.graph.scope)))
        self.app.view['digest'] = 'old'
        with self.assertRaises(ValueError):
            Graph.verified(self.app, self.graph.scope)

    def test_memory_interface(self):
        overview = self.graph.read('read_graph', {'observationLimit': 0})
        self.assertEqual((10, 15), (len(overview['entities']), len(overview['relations'])))
        self.assertEqual(12, len({(e['from'], e['to']) for e in overview['relations']}))
        self.assertFalse(any(n['observations'] for n in overview['entities']))
        self.assertTrue(any(n['observationCount'] for n in overview['entities']))
        data = self.graph.read('open_nodes', {'names': ['obs-1', 'run-accuracy']})
        for item in data['entities']:
            for field in ('metric.unit:', 'metric.comparison:', 'conditions:'):
                self.assertIn(field, str(item))
        self.assertIn('claim-comparison', str(data['relations']))
        self.assertEqual(0, self.graph.read('search_nodes', {'query': 'no-such-term'})['matched'])
        self.assertEqual(2, self.graph.read('read_graph', {'entityTypes': ['observation']})['matched'])
        self.assertEqual([], self.graph.read('open_nodes', {'names': ['private']})['entities'])
        for args in ({'limit': True, 'query': 'test'}, {'query': ''}, {'query': 'ok', 'extra': 0}):
            with self.assertRaises(ValueError):
                self.graph.read('search_nodes', args)

    def test_oversized_and_stale(self):
        self.graph.entities['obs-1']['observations'] = ['한' * 30000]
        data = self.graph.read('open_nodes', {'names': ['obs-1']})
        self.assertTrue(data['entities'][0]['oversized'])
        self.assertFalse(data['complete'])
        result = self.graph.read('search_nodes', {'query':'claim', 'limit':1})
        self.assertEqual(1, len(result['entities']))
        self.assertGreater(result['matched'], 1)
        self.assertFalse(result['complete'])
        self.assertTrue(result['relations'])
        self.assertTrue(all(result['entities'][0]['name'] in (e['from'],e['to']) for e in result['relations']))
        self.graph.entities['thesis']['observations'] = ['a' * 20000]
        args = {'names':['thesis','obs-1']}
        c = self.graph.read('open_nodes', args)['nextCursor']
        self.assertTrue(c)
        with self.assertRaises(ValueError):
            self.graph.read('read_graph', {'cursor': c})
        from dataclasses import replace
        with self.assertRaises(ValueError):
            replace(self.graph, scope=('changed',)).read('open_nodes', dict(args,cursor=c))

    def test_capacity_walk(self):
        from application.paper_capacity_fixture import combined
        from claimbranch.core.research_history import ResearchHistory
        from claimbranch.application.paper_service import PaperService
        from claimbranch.application.native_graph_reads import encode
        graph = Graph.project(PaperService(ResearchHistory(*combined())).query())
        args = dict(observationLimit=128)
        names, keys = [], []
        while True:
            result = graph.read('read_graph', args)
            self.assertLessEqual(len(encode(result)), 24576)
            self.assertLessEqual(len(result['entities']) + len(result['relations']), 64)
            names.extend(n['name'] for n in result['entities'])
            keys.extend(e['key'] for e in result['relations'])
            if not result['nextCursor']:
                break
            self.assertNotEqual(args.get('cursor'), result['nextCursor'])
            args['cursor'] = result['nextCursor']
        self.assertGreater(len(names), 512)
        self.assertEqual(list(graph.entities), names)
        self.assertEqual([e['key'] for e in graph.relations], keys)

    def test_private_text_excluded_before_counting(self):
        from claimbranch.application.native_graph_reads import safe
        self.assertTrue(safe('정확도/재현율'))
        for text in ('경로/workspace/SECRET', '경로/Library/SECRET', '경로/custom/SECRET.txt',
                     '경로/mnt/alice/SECRET', '경로/Users/alice/SECRET', '경로~alice/SECRET', 'Read `/private/tmp/SECRET`', 'log=/Users/a/SECRET', 'in ~alice/SECRET',
                     'see [/tmp/SECRET]'):
            self.app.view['nodes'][1]['content']['statement'] = text
            plain = Graph.project(self.app.view)
            self.assertIn('statement', plain.entities['claim-comparison']['withheld'])
            self.assertEqual(0, plain.read('search_nodes', dict(query='SECRET'))['matched'])
            with patch('claimbranch.application.native_graph_reads.source_signals',
                       return_value=[('/private/tmp/SECRET', None)]):
                graph = Graph.project(self.app.view)
            self.assertEqual(0, graph.read('search_nodes', dict(query='SECRET'))['matched'])


class LinkedReadTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        self.app = TerminalWorkspace(replay_example('manual', paper=True), navigation='graph', ai_off=True)
        with patch.dict('os.environ', CLAIMBRANCH_GRAPH_READ='1'):
            self.live = LiveTerminal(SimpleNamespace(app=self.app))
        self.live.embedded = SimpleNamespace(close=lambda: None)
        self.addCleanup(self.live.close)
        self.begin()

    def begin(self):
        self.key = self.live.client_request(dict(action='begin', key=self.live.picker_key, client='Codex'))['key']

    def submit(self):
        self.live.note_enter()
        return self.live.client_request(dict(action='cite', key=self.key))

    def read(self, hook, **args):
        return self.live.client_request(dict(action='read', key=self.key, context_id=hook['context_id'],
                                             tool='open_nodes', arguments=args))

    def test_shared_result_without_navigation_or_edit(self):
        self.app.select('claim-pruning-detail')
        hook = self.submit()
        initial = self.live.turn
        self.assertEqual('claim-pruning-detail', hook['id'])
        for node, related in [('claim-pruning-detail', 'obs-1'), ('obs-1', 'run-accuracy'),
                              ('obs-1', 'claim-comparison'), ('run-accuracy', 'obs-1')]:
            page = self.read(hook, names=[node])
            self.assertIn(related, str(page['relations']))
            self.assertEqual((node,), self.live.returned[-1]['entities'])
        self.assertEqual(hook['id'], self.app.selected_id)
        self.assertIs(initial, self.live.turn)
        self.assertNotIn('percentage', str(self.live.returned))
        self.app.select('thesis')
        self.assertIn('entities', self.read(hook, names=['obs-2']))
        second = self.submit()
        self.assertIn('error', self.read(hook, names=['obs-2']))
        self.live.toggle_detach()
        self.assertIn('error', self.read(second, names=['obs-2']))
        self.assertIsNone(self.live.turn)
        self.live.toggle_detach()
        self.assertIn('error', self.read(second, names=['obs-2']))

    def test_read_does_not_authorize_another_target(self):
        self.app.select('claim-pruning')
        hook = self.submit()
        self.read(hook, names=['thesis'])
        request = dict(action='propose-topology', key=self.key, schema='claimbranch.native-topology/v1',
                       turn_id=hook['edit_turn'], change=dict(action='edit_node', node_id='thesis',
                                                             patch={'title': 'A different subject'}))
        self.assertEqual('refused', self.live.client_request(request)['status'])
        request['change']['node_id'] = hook['id']
        current = self.submit()
        self.assertEqual('refused', self.live.client_request(request)['status'])
        self.assertFalse(self.live.terminal.native_plans)
        request['turn_id'] = current['edit_turn']
        self.assertEqual('queued', self.live.client_request(request)['status'])

    def test_revocation_and_default(self):
        hook = self.submit()
        self.begin()
        self.assertFalse(self.live.returned)
        self.assertIn('error', self.read(hook, names=['obs-1']))
        self.live.graph_enabled = False
        self.assertNotIn('context_id', self.submit())
        self.live.graph_enabled = True
        hook = self.submit()
        saved = self.app.view['digest']
        self.app.view['digest'] = 'stale'
        self.assertIn('error', self.read(hook, names=['obs-1']))
        self.app.view['digest'] = saved
        self.assertIn('error', self.read(hook, names=['obs-1']))

    def test_incomplete_write_has_no_receipt(self):
        from claimbranch.application.tui_llm_terminal import TerminalPeer
        hook = self.submit()
        peer = TerminalPeer(deadline=1)
        request = dict(action='read', key=self.key, context_id=hook['context_id'],
                       tool='read_graph', arguments={})
        self.live.read_message(b'J'+json.dumps(request).encode(), peer=peer)
        self.assertTrue(peer.receipt)
        self.assertFalse(self.live.returned)
        self.assertEqual({'revision','complete','entities','relations'},set(peer.receipt))

    def test_partial_page_expires_with_its_question_and_only_delivery_redraws(self):
        import socket
        import time
        from unittest.mock import Mock
        from claimbranch.application.tui_llm_terminal import TerminalPeer
        for action in ('new-hook', 'revision', 'success', 'detach'):
            with self.subTest(action=action):
                hook = self.submit()
                before = self.live.read_count
                server, client = socket.socketpair()
                with server, client:
                    client.settimeout(1)
                    connection = Mock(wraps=server)
                    connection.send.side_effect = lambda data: server.send(data[:1])
                    self.live.peers[connection] = TerminalPeer(time.monotonic() + 1)
                    request = dict(action='read', key=self.key, context_id=hook['context_id'],
                                   tool='open_nodes', arguments=dict(names=['obs-1']))
                    client.sendall(b'J' + json.dumps(request).encode() + b'\n')
                    self.live.poll()
                    self.assertEqual(b'{', client.recv(1))
                    self.assertFalse(self.live.caption().returned)
                    old = self.app.view['digest']
                    if action == 'detach':
                        self.live.toggle_detach()
                    elif action == 'revision':
                        self.app.view['digest'] = 'changed'
                    elif action == 'new-hook':
                        self.submit()
                    connection.send.side_effect = server.send
                    changed = self.live.poll()
                    self.app.view['digest'] = old
                    if action == 'success':
                        self.assertTrue(changed)
                        self.assertEqual({'obs-1'}, self.live.caption().returned)
                        self.assertEqual(before + 1, self.live.read_count)
                    else:
                        self.assertEqual(b'', client.recv(1))
                        self.assertEqual(before, self.live.read_count)
                        self.assertFalse(self.live.caption().returned)

    def test_read_highlights_only_delivered_nodes_and_expires_without_input(self):
        from claimbranch.application.tui import compose
        from claimbranch.application.tui_argument import Argument
        from types import SimpleNamespace
        app = self.app
        app.argument = Argument()
        app.embedded_terminal = SimpleNamespace(focused=True, draw=lambda *a, **kw: None)
        app.collapsed.clear()
        app.select('obs-1')
        app.argument.switch(app, True)
        with patch('claimbranch.application.tui_llm_terminal.time.monotonic', return_value=100) as now:
            hook = self.submit()
            self.read(hook, names=['claim-comparison', 'obs-1'])
            self.read(hook, names=['obs-2'])
            path = app.selected_path
            context = self.live.caption()
            self.assertEqual({'claim-comparison', 'obs-1', 'obs-2'}, context.returned)
            f = compose(app, 120, 38, cli_context=context)
            for x, y, w, _, (kind, target) in f.argument_hits:
                if kind == 'tree':
                    marked = target[-1] in context.returned and target != path
                    self.assertEqual(marked, '●' in f.plain().splitlines()[y][:w])
            self.assertEqual(path, app.selected_path)
            app.argument.overlay.choose('private')
            self.assertIsNone(self.live.caption().node_id)
            self.assertEqual(context.returned, self.live.caption().returned)
            now.return_value += 10
            self.assertTrue(self.live.poll())
            self.assertFalse(self.live.caption().returned)
            self.assertFalse(self.live.poll())
            self.assertEqual(2, len(self.live.returned))

    def test_stdio_tools_and_helper(self):
        import os, select, subprocess, sys
        from claimbranch.application import llm_terminal_client as cli
        hook = self.submit()
        self.assertIn('error', self.read(hook, names=['\ud800']))
        args = dict(context_id=hook['context_id'], names=['obs-1'])
        env = {**os.environ, cli.CLIENT_KEY_ENV:self.key, cli.ENDPOINT_ENV:str(self.live.endpoint)}
        cmd = [sys.executable, '-I', cli.__file__]
        def poll():
            self.assertTrue(select.select([self.live.sock], [], [], 4)[0])
            self.live.poll()
        with subprocess.Popen(cmd + ['mcp'], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            def send(method, **params):
                raw = dict(jsonrpc='2.0', id=1, method=method, params=params)
                proc.stdin.write(json.dumps(raw).encode()+b'\n')
                proc.stdin.flush()
                if method == 'tools/call':
                    poll()
                self.assertTrue(select.select([proc.stdout], [], [], 4)[0])
                return json.loads(proc.stdout.readline())['result']
            try:
                self.assertIn('tools', send('initialize')['capabilities'])
                self.assertEqual(['read_graph', 'search_nodes', 'open_nodes'],
                                 [t['name'] for t in send('tools/list')['tools']])
                result = send('tools/call', name='open_nodes', arguments=args)
                self.assertEqual(result['structuredContent'], json.loads(result['content'][0]['text']))
                self.assertIn('claim-comparison', str(result))
                self.live.toggle_detach()
                self.assertTrue(send('tools/call', name='open_nodes', arguments=args)['isError'])
            finally:
                proc.stdin.close()
                proc.wait(4)
        self.live.toggle_detach()
        args['context_id'] = self.submit()['context_id']
        with subprocess.Popen(cmd + ['read','open_nodes'], env=env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as proc:
            proc.stdin.write(json.dumps(args).encode())
            proc.stdin.close()
            poll()
            self.assertEqual(result['structuredContent'], json.load(proc.stdout))
            self.assertEqual(0, proc.wait(4))

    def test_configuration_scope_and_cleanup(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from claimbranch.application import llm_terminal_client as cli
        from claimbranch.application.tui_llm_terminal import SessionFiles
        with TemporaryDirectory() as root:
            folder = Path(root) / 'cli'
            folder.mkdir()
            files = {}
            for name in cli.CLIENTS:
                files.update(cli.configure(folder, str(self.live.endpoint), name, graph=True))
                self.assertNotIn(self.key, str(cli.native_args(name)))
            self.assertNotIn(self.key, str(files))
            gemini = json.loads(files[folder / '.gemini/settings.json'])
            env = gemini['mcpServers']['claimbranch']['env']
            self.assertEqual('${CLAIMBRANCH_GRAPH_CLIENT_KEY}', env[cli.CLIENT_KEY_ENV])
            self.assertIn('--mcp-config', cli.native_args('Claude Code'))
            self.assertIn('mcp_servers.claimbranch.env_vars', str(cli.native_args('Codex')))
            SessionFiles(folder, files).cleanup()
            self.assertFalse(folder.exists())


class ImpactTests(unittest.TestCase):
    def test_impact_direction_history_and_limits(self):
        app = TerminalWorkspace(replay_example('manual', paper=True), navigation='graph', ai_off=True)
        view = app.view
        edge = next(e for e in view['relations'] if e['record_id']=='edge-pruning')
        edge['type'] = 'challenges'
        obs = next(n['content'] for n in view['nodes'] if n['id']=='obs-1')
        obs['history'].append(dict(action='correct', value='0.5', supersedes_id='event-1'))
        obs['value'] = '0.5'
        graph = Graph.project(view)
        def paths(node, hops):
            return graph.read('open_nodes', dict(names=[node], impactDepth=hops))['relations']
        exposed = graph.read('open_nodes', dict(names=['obs-1']))
        self.assertIn('history[1].supersedes_id: event-1', str(exposed))
        self.assertEqual([], paths('replication', 3))
        self.assertIn('interprets', {e['relationType'] for e in paths('obs-2', 1)})
        self.assertEqual({'supports', 'challenges', 'interprets'}, {e['relationType'] for e in paths('obs-1', 1)})
        indirect = paths('obs-1', 3)
        self.assertIn('qualifies', {e['relationType'] for e in indirect})
        self.assertNotIn('part-of', {e['relationType'] for e in indirect})
        self.assertIn(['obs-1', 'claim-comparison', 'thesis', 'anchor'], [e['reviewPath'] for e in indirect])
        self.assertEqual('expresses', paths('thesis', 1)[0]['relationType'])
        with self.assertRaises(ValueError):
            paths('obs-1', 4)

    def test_cycle_keeps_all_review_edges(self):
        nodes = {name: dict(entityType='claim') for name in 'STXN'}
        edges = [{'from': pair[0], 'to': pair[1], 'relationType': 'supports', 'key': pair}
                 for pair in ['ST', 'SX', 'TN', 'XN', 'NT']]
        for order in (edges, edges[::-1]):
            graph = Graph((), nodes, order)
            self.assertEqual({e['key'] for e in edges}, {e['key'] for e in graph.impact(['S'], 3)})


class ExtendedProjectionTests(unittest.TestCase):
    def test_typed_values_and_limits_do_not_disclose_artifacts(self):
        app = TerminalWorkspace(replay_example('manual', paper=True), navigation='graph', ai_off=True)
        obs = next(n['content'] for n in app.view['nodes'] if n['id'] == 'obs-1')
        obs['measurement'] = {
            'estimand':'Loss', 'conditions':[{'key':'model', 'value':'A'}],
            'columns':[dict(id='accuracy', name='loss', type='decimal', raw_unit='pp', display_unit='pp')],
            'rows':[dict(id='r', conditions=[dict(key='seed', value='42')], cells=[
                dict(id='cell', column_id='accuracy', value=dict(type='decimal',value='0.4000'))])],
            'artifact_refs':[dict(path='SECRET', sha256='SECRET')],
        }
        claim = next(n['content'] for n in app.view['nodes'] if n['id']=='claim-pruning')
        claim['wording_policy'] = dict(grade='direction only', required_caveats=['One split only'])
        graph = Graph.project(app.view)
        page = graph.read('open_nodes', {'names':['obs-1', 'claim-pruning']})
        self.assertNotIn('SECRET', str(page))
        for text in ('0.4000','raw_unit: pp', 'condition.value: 42', 'direction only', 'One split only'):
            self.assertIn(text, str(page))

    def test_unconnected_record_is_searchable_and_unsafe_edge_is_withheld(self):
        app = TerminalWorkspace(replay_example('manual', paper=True), navigation='graph', ai_off=True)
        app.view['nodes'].append(dict(id='aside',kind='claim',content=dict(statement='Contradictory reading')))
        app.view['relations'][0]['record_id'] = '/tmp/SECRET'
        graph = Graph.project(app.view)
        page = graph.read('search_nodes', {'query':'contradictory'})
        self.assertEqual(['aside'], [item['name'] for item in page['entities']])
        self.assertEqual([], page['relations'])
        self.assertFalse(page['complete'])
        self.assertNotIn('SECRET', str(graph))
