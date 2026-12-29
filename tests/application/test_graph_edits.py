"""Owned graph revisions: originals, atomic refusal, explicit kinds and return."""
import unittest
from copy import deepcopy
from application import test_manuscript_anchors as prior
from claimbranch.application.graph_edits import editable_record,prepare_edits,recheck_edits
from claimbranch.application.personal_archive import personal_backup,split_personal_backup
from claimbranch.application.personal_project import PersonalProjectStore,EDIT_PERSONAL_MAGIC
from claimbranch.application.tui_project import project_workspace
from claimbranch.core.canonical import ContractError
from claimbranch.core.paper_capacity import decode


class GraphEditTests(unittest.TestCase):
    setUp=prior.ManuscriptAnchorTests.setUp
    register=prior.ManuscriptAnchorTests.register

    def cite_then_explore(self, live, key):
        from types import SimpleNamespace
        live.embedded = SimpleNamespace(close=lambda: None)
        live.graph_enabled = True
        live.note_enter()
        citation = live.client_request(dict(action='cite', key=key))
        target = citation['id']
        other = 'T' if target != 'T' else 'C'
        turn = live.turn
        page = live.client_request(dict(action='read', key=key, context_id=citation['context_id'],
                                        tool='open_nodes', arguments={'names':[other]}))
        self.assertEqual([other], [n['name'] for n in page['entities']])
        self.assertEqual(target, live.terminal.app.selected_id)
        self.assertIs(turn, live.turn)
        return citation

    def test_reviewed_native_revisions_keep_node_and_edge_identity_on_the_cited_branch(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from claimbranch.application.canonical_share import SELECTION_SCHEMA, prepare_share, verify_share
        from claimbranch.application.native_graph_proposals import topology_history
        from claimbranch.application.paper_work_store import PaperWork
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Frame, Terminal
        from claimbranch.application.tui_candidates_ui import candidates_ui
        from claimbranch.application.tui_graph_edit import disconnect_ui
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        from claimbranch.core.graph_edits import inherit_native_revisions, native_revision
        from claimbranch.core.research_history import _reduce

        original = self.project.work.history
        history = original.append(dict(schema_version=original.schema_version, id='revision-alt',
            project_id=self.project.project_id, episode_id=original.episodes()[-1]['id'],
            created_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            operation_type='create-imported-reasoning-branch', expected_heads=dict(original.heads),
            evidence_watermark=original.watermark, payload={}))
        edge = next(item for item in history.view('alternative')['changes'] if item['kind'] == 'scientific-edge')
        _, derived = native_revision(history.view('alternative'), 'C',
            dict(action='edit_node', node_id='C', patch={'statement': 'A new statement without an explicit title.'}))
        self.assertEqual(derived['body']['statement'], derived['title'])
        with PersonalProjectStore.create(self.work, project_id=self.project.project_id) as store:
            store.save(self.project, preview=self.preview)
            project = self.project.with_work(PaperWork.create(history))
            store.save(project)
            app = project_workspace(project)
            app.recovery = PersonalProjectRecovery(store, app, project)
            terminal = Terminal.__new__(Terminal)
            terminal.app, terminal.screen = app, SimpleNamespace(getmaxyx=lambda: (36, 118))
            terminal.native_plan_id, terminal.save_scroll, terminal.native_plan_edits = None, 0, {}
            live = LiveTerminal(terminal)
            self.addCleanup(live.close)
            key = live.client_request(dict(action='begin', key=live.picker_key, client='Codex'))['key']
            frame = Frame(118, 36)

            def propose(node_id, change):
                app.select(node_id)
                citation = self.cite_then_explore(live, key)
                request = dict(action='propose-topology', key=key, schema='claimbranch.native-topology/v1',
                               turn_id=citation['edit_turn'], change=change)
                return live.client_request(request)

            def show_review(receipt):
                self.assertEqual('queued', receipt['status'], receipt)
                terminal.native_plan_id = receipt['proposal_id']
                terminal.modal = 'llm-review'
                return terminal.draw_modal(frame).plain()

            def record(*expected):
                visible_review = terminal.draw_modal(frame).plain()
                self.assertIsNotNone(terminal.native_plan_basis, visible_review)
                terminal.modal_key('r')
                self.assertEqual('disconnect-argument', terminal.modal)
                ui = disconnect_ui(terminal)
                ui.key(('paste', 'Keep the original observation and explain the narrower claim.'))
                ui.key('keep')
                self.assertEqual('preview', ui.phase, ui.notice)
                rendered = ui.draw(frame).plain()
                for fragment in expected:
                    self.assertIn(fragment, rendered)
                ui.key('end')
                ui.draw(frame)
                ui.key('r')
                ui.draw(frame)
                ui.key(('paste', 'record'))
                ui.key('enter')
                self.assertIsNone(terminal.modal, ui.notice)
                return store.load()

            app.switch_ref()
            self.assertEqual('alternative', app.ref)
            self.assertEqual('refused', propose('O', dict(action='edit_node', node_id='O',
                                                        patch={'statement': 'Rewrite shared evidence.'}))['status'])
            self.assertEqual('refused', propose('C', dict(action='edit_node', node_id='T',
                                                        patch={'title': 'Unrelated title'}))['status'])
            change = dict(action='edit_node', node_id='C', patch={'statement': 'Proposal narrows the claim.'})
            receipt = propose('C', change)
            app.switch_ref()
            summary = show_review(receipt)
            self.assertIn('Proposed node edit', summary)
            self.assertIn('before → after', summary)
            terminal.modal_key('e')
            editor = candidates_ui(terminal)
            editor.record['body']['statement'] = editor.native_before['statement']
            editor.dispatch('keep')
            self.assertEqual('candidate-form', terminal.modal)
            editor.dispatch('escape')
            self.assertEqual('llm-review', terminal.modal)
            self.assertNotIn(receipt['proposal_id'], terminal.native_plan_edits)
            terminal.modal_key('e')
            self.assertEqual(change['patch']['statement'], editor.record['body']['statement'])
            editor.index = editor.fields.index('parent_ids')
            editor.key('enter')
            self.assertIn('parent claims selected', editor.draw(frame).plain())
            editor.key('enter')
            editor.index = editor.fields.index('title')
            editor.key('enter')
            editor.key(('paste', ' · 연구자 수정'))
            editor.key('keep')
            editor.key('keep')
            self.assertEqual(history, store.load().work.history)
            first = record('on alternative', 'Proposal narrows the claim.', '연구자 수정')
            self.assertEqual('alternative', app.ref)
            updated = first.work.history.view('alternative')
            revision = updated['argument_revisions'][0]
            self.assertEqual(change, revision['native_source']['source']['request'])
            self.assertEqual('C', revision['previous'][0]['id'])
            self.assertIn('연구자 수정', updated['titles']['C'])
            self.assertEqual(history.view('main'), first.work.history.view('main'))

            change = dict(action='edit_edge', edge_id=edge['id'], patch={'edge_type': 'qualifies'})
            receipt = propose('O', change)
            self.assertIn('Proposed connection edit', show_review(receipt))
            terminal.modal_key('e')
            editor.record['body']['rationale'] = '대상 표본에서 관찰한 결과로만 해석합니다.'
            editor.key('keep')
            second = record('Connection before', 'Connection after', 'qualifies')
            branch = second.work.history.view('alternative')
            updated_edge = next(row for row in branch['changes'] if row['id'] == edge['id'])
            self.assertEqual('qualifies', updated_edge['body']['edge_type'])
            self.assertIn('대상 표본', updated_edge['body']['rationale'])
            self.assertEqual(edge['body'], branch['argument_revisions'][-1]['previous'][0]['body'])
            self.assertEqual(history.view('main'), second.work.history.view('main'))
            self.assertEqual(history.view('main')['evidence'], branch['evidence'])
            self.assertEqual(second.payload, split_personal_backup(store.backup()).payload)
            branches = _reduce(second.work.history.seed, second.work.history.commands)['branches']
            target = deepcopy(branches['main'])
            inherit_native_revisions(branches['alternative'], target, [edge['id']])
            self.assertEqual([edge['id']], [row['edits'][0]['id'] for row in target['argument_revisions']])
            self.assertNotIn('C', target.get('titles', {}))

            app.switch_ref()
            receipt = propose('O', dict(action='edit_node', node_id='O', patch={'title': 'Measured result'}))
            show_review(receipt)
            third = record('on main', 'Measured result')
            self.assertEqual(original.view('main')['evidence'], third.work.history.view('main')['evidence'])
            reopened = project_workspace(third)
            self.assertEqual('Measured result', reopened.title('O'))
            retained = topology_history(reopened.view)
            self.assertIn(('Proposed node edit', '@O'), retained)
            selection = dict(schema=SELECTION_SCHEMA, record_ids=['O'], reason_ids=[])
            shared = prepare_share(third, selection)
            self.assertTrue(verify_share(third, shared))
            self.assertNotIn(b'Codex', shared)
            exported = next(row for row in decode(shared, purpose='project')['records'] if row['kind'] == 'observation')
            self.assertTrue({'ai', 'human'} <= set(exported['content']['origins']))
        self.assertEqual(self.manuscript, (self.paper / 'paper.tex').read_bytes())

    def test_native_node_drafts_keep_exact_original_links_and_can_attach_after_restart(self):
        from types import SimpleNamespace
        from claimbranch.application.paper_work_store import PaperWork
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Frame, Terminal
        from claimbranch.application.tui_candidates_ui import candidates_ui
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        from claimbranch.core.canonical import digest

        with PersonalProjectStore.create(self.work, project_id=self.project.project_id) as store:
            store.save(self.project, preview=self.preview)
            app = project_workspace(self.project)
            app.recovery = PersonalProjectRecovery(store, app, self.project)
            terminal = Terminal.__new__(Terminal)
            terminal.app, terminal.screen = app, SimpleNamespace(getmaxyx=lambda: (38, 112))
            terminal.native_plan_id, terminal.save_scroll, terminal.native_plan_edits = None, 0, {}
            live = LiveTerminal(terminal)
            self.addCleanup(live.close)
            key = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']

            def request(cited, node):
                terminal.app.select(cited)
                citation = self.cite_then_explore(live, key)
                terminal.app.select('T')
                return dict(action='propose-node', key=key, schema='claimbranch.native-node/v1',
                            turn_id=citation['edit_turn'], node=node)

            def review():
                terminal.modal = 'llm-review'
                return terminal.draw_modal(Frame(112, 38)).plain()

            before = self.project.work.history
            unknown = request('C', dict(kind='claim', body=dict(statement='Unresolved claim', scope='One sample',
                                                                role='subclaim', parent_ids=['absent'])))
            self.assertEqual('refused', live.client_request(unknown)['status'])
            claim = request('C', dict(kind='claim', body=dict(statement='원본 주장 후보', scope='', role='', parent_ids=[])))
            receipt = live.client_request(claim)
            self.assertEqual('queued', receipt['status'], receipt)
            self.assertEqual((receipt['proposal_id'], 'C'), (receipt['node_id'], receipt['cited_id']))
            self.assertEqual(receipt, live.client_request(claim))
            different = deepcopy(claim)
            different['node']['body']['statement'] = 'A second draft from the same turn.'
            self.assertEqual('refused', live.client_request(different)['status'])
            self.assertIn('Unlinked draft', review())
            terminal.modal_key('e')
            editor = candidates_ui(terminal)
            terminal.modal_key('backtab')
            terminal.modal_key('enter')
            self.assertIn('T', {value for value, _ in editor.choices})
            terminal.modal_key('escape')
            self.assertEqual('draft-document', terminal.modal)
            terminal.modal_key('tab')
            for _ in '원본 주장 후보':
                terminal.modal_key('backspace')
            terminal.modal_key(('paste', '연구자가 편집한 주장'))
            terminal.modal_key('tab')
            terminal.modal_key(('paste', '현재 표본 한정'))
            terminal.modal_key('keep')
            self.assertEqual(before, store.load().work.history)
            self.assertIn('연구자가 편집한 주장', review())
            terminal.modal_key('s')
            self.assertEqual('candidate-list', terminal.modal, getattr(terminal, 'native_plan_notice', ''))
            self.assertEqual('previously-delivered', live.client_request(claim)['status'])
            claim_id = receipt['proposal_id']
            editor.key('g')
            self.assertTrue(editor.graph.selected_row().unlinked)

            interpretation = request('O', dict(kind='interpretation', body=dict(statement='Different explanations fit this reading.',
                                                                                 observation_ids=['O'])))
            receipt = live.client_request(interpretation)
            self.assertEqual('queued', receipt['status'], receipt)
            comparison = review()
            self.assertIn('Proposed link · interprets', comparison)
            label = app.nodes['O']['content']['statement']
            self.assertIn(label, comparison)
            terminal.modal_key('s')
            self.assertEqual('candidate-list', terminal.modal, getattr(terminal, 'native_plan_notice', ''))
            interpretation_id = receipt['proposal_id']
            saved = store.load()
            self.assertEqual(before, saved.work.history)
            self.assertEqual(saved.payload, split_personal_backup(store.backup()).payload)
            snapshot = decode(saved.work.payload, purpose='project')['workspace']
            origin = next(lineage for row in snapshot['proposals']['origins'] for lineage in row['lineages']
                          if lineage['revisions'][0]['amendment']['id'] == interpretation_id)
            revision = origin['revisions'][0]
            revision['amendment']['body']['observation_ids'] = ['unavailable']
            revision['native_origin']['initial_amendment_digest'] = digest(revision['amendment'])
            candidate = next(record for work in snapshot['authoring']['candidates'] for record in work['records']
                             if record['id'] == interpretation_id)
            candidate['body']['observation_ids'] = ['unavailable']
            with self.assertRaisesRegex(ContractError, 'Choose recorded observation cards'):
                PaperWork.create(saved.work.history, workspace=snapshot)

            reopened = project_workspace(saved)
            reopened.recovery = PersonalProjectRecovery(store, reopened, saved)
            terminal.app = reopened
            episode = reopened.episode_id
            claim_work = reopened.paper.candidates(episode, 'main', 'C')
            reading_work = reopened.paper.candidates(episode, 'main', 'O')
            self.assertNotIn(claim_id, claim_work.selected)
            self.assertNotIn(interpretation_id, reading_work.selected)
            self.assertTrue(claim_work.origins[claim_id].ai_influenced)
            self.assertEqual('연구자가 편집한 주장', claim_work.records[claim_id]['body']['statement'])
            self.assertTrue(any(row['type'] == 'interprets' and row['source_id'] == interpretation_id and row['target_id'] == 'O'
                                for row in reading_work.project()['graph']['relations']))
            editor.owner_key = (episode, 'main', 'C')
            editor.open('list')
            editor.key('h')
            source = terminal.draw_modal(Frame(112, 38)).plain()
            self.assertIn('원본 주장 후보', source)
            self.assertIn('연구자가 편집한 주장', source)
            editor.open('list')
            editor.key('g')
            editor.key('c')
            editor.index = next(i for i, choice in enumerate(editor.choices) if choice[0] == 'T')
            editor.key('enter')
            editor.key('keep')
            reopened.recovery.save(reopened)
            persisted = project_workspace(store.load()).paper.candidates(episode, 'main', 'C')
            self.assertEqual(['T'], persisted.records[claim_id]['body']['parent_ids'])
            self.assertNotIn(claim_id, persisted.selected)
            self.assertTrue(persisted.origins[claim_id].ai_influenced)
            self.assertTrue(any(row['type'] == 'part-of' and row['source_id'] == claim_id
                                for row in persisted.project()['graph']['relations']))

            competing = request('O', dict(kind='interpretation', body=dict(statement='A second linked interpretation.',
                                                                           observation_ids=['O'])))
            self.assertEqual('queued', live.client_request(competing)['status'])
            review()
            terminal.modal_key('s')
            self.assertEqual('llm-review', terminal.modal)
            self.assertIn('already has an interpretation draft', terminal.native_plan_notice)
            terminal.modal_key('d')
            unlinked = request('O', dict(kind='interpretation', body=dict(statement='An interpretation with no links yet.',
                                                                          observation_ids=[])))
            # Reopen has its own graph and work handles. This receipt still belongs to the same live linked session.
            receipt = live.client_request(unlinked)
            self.assertEqual('queued', receipt['status'], receipt)
            review()
            terminal.modal_key('s')
            self.assertEqual('candidate-list', terminal.modal, getattr(terminal, 'native_plan_notice', ''))
            editor.key('g')
            self.assertTrue(editor.graph.selected_row().unlinked)

    def test_native_topology_reviews_keep_the_citation_original_and_human_changes(self):
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import patch
        from claimbranch.application.canonical_share import SELECTION_SCHEMA, prepare_share
        from claimbranch.application.native_graph_proposals import topology_history
        from claimbranch.application.paper_work_store import PaperWork
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Frame, Terminal
        from claimbranch.application.tui_candidates_ui import candidates_ui
        from claimbranch.application.tui_graph_edit import disconnect_ui
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        from claimbranch.core.canonical import digest

        history = self.project.work.history
        initial = history.append(dict(schema_version=history.schema_version, id='native-review-branch',
            project_id=self.project.project_id, episode_id=history.episodes()[-1]['id'],
            created_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            operation_type='create-imported-reasoning-branch', expected_heads=dict(history.heads),
            evidence_watermark=history.watermark, payload={}))
        with PersonalProjectStore.create(self.work, project_id=self.project.project_id) as store:
            store.save(self.project, preview=self.preview)
            project = self.project.with_work(PaperWork.create(initial))
            store.save(project)
            app = project_workspace(project)
            app.recovery = PersonalProjectRecovery(store, app, project)
            terminal = Terminal.__new__(Terminal)
            terminal.app = app
            terminal.screen = SimpleNamespace(getmaxyx=lambda: (34, 110))
            terminal.native_plan_id, terminal.save_scroll = None, 0
            terminal.native_plan_edits = {}
            live = LiveTerminal(terminal)
            self.addCleanup(live.close)
            key = live.client_request(dict(action='begin', key=live.picker_key, client='Codex'))['key']
            frame = Frame(110, 34)

            def propose(node, change):
                app.select(node)
                citation = self.cite_then_explore(live, key)
                request = dict(action='propose-topology', key=key, schema='claimbranch.native-topology/v1',
                               turn_id=citation['edit_turn'], change=change)
                app.select('T')
                receipt = live.client_request(request)
                return citation, request, receipt

            def record(reason, *, fail_once=False):
                terminal.modal = 'llm-review'
                terminal.draw_modal(frame)
                for shortcut in ('s', 'keep'):
                    terminal.modal_key(shortcut)
                    self.assertEqual('llm-review', terminal.modal)
                terminal.modal_key('r')
                self.assertEqual('disconnect-argument', terminal.modal)
                ui = disconnect_ui(terminal)
                ui.key(('paste', reason))
                ui.key('keep')
                self.assertEqual('preview', ui.phase, ui.notice)
                ui.key('end')
                ui.draw(frame)
                ui.key('r')
                ui.draw(frame)
                ui.key(('paste', 'record'))
                if fail_once:
                    prior = store.load().work.history
                    save = store.save

                    def fail_new_history(work):
                        if work.work.history != prior:
                            raise OSError('Simulated interruption before replacement')
                        return save(work)

                    with patch.object(store, 'save', side_effect=fail_new_history):
                        ui.key('enter')
                    self.assertEqual(prior, store.load().work.history)
                    self.assertIn(terminal.native_plan_id, terminal.native_plans)
                    self.assertIn('interruption', ui.notice)
                ui.key('enter')
                self.assertIsNone(terminal.modal, ui.notice)
                return store.load()

            initial = store.load().work.history
            _, _, refused = propose('O', dict(action='create_edge', body=dict(source_id='C', target_id='T',
                edge_type='qualifies', rationale='Unrelated proposal.')))
            self.assertEqual('refused', refused['status'])
            change = dict(action='create_edge', body=dict(source_id='O', target_id='T', edge_type='qualifies',
                                                          rationale='This applies only to the original sample.'))
            citation, request, receipt = propose('O', change)
            self.assertEqual('queued', receipt['status'], receipt)
            from claimbranch.application.native_graph_proposals import pending_plans, proposal_cards
            annotation, = proposal_cards(terminal, pending_plans(terminal))
            self.assertEqual(('O', 'qualifies', True),
                             (annotation.anchor, annotation.relation, annotation.from_anchor))
            self.assertEqual(receipt, live.client_request(request))
            self.assertEqual(initial, store.load().work.history)
            edge = receipt['proposal_id']
            terminal.modal = 'llm-review'
            terminal.draw_modal(frame)
            terminal.modal_key('e')
            editor = candidates_ui(terminal)
            editor.record['body']['rationale'] = '원본 표본의 측정 조건에서만 해석합니다.'
            editor.key('keep')
            updated = record('표본 밖으로 일반화하기에는 근거가 부족합니다.', fail_once=True)
            history = updated.work.history
            self.assertEqual('previously-delivered', live.client_request(request)['status'])
            source = history.view('main')['argument_connections'][-1]['native_source']
            self.assertEqual({k: v for k, v in citation.items() if k not in ('edit_turn', 'context_id')}, source['source']['citation'])
            self.assertEqual(change, source['source']['request'])
            self.assertEqual('원본 표본의 측정 조건에서만 해석합니다.', source['reviewed']['body']['rationale'])
            self.assertIn(('AI source', f'Codex · {edge}'), topology_history(project_workspace(updated).view))
            shared = prepare_share(updated, dict(schema=SELECTION_SCHEMA, record_ids=[edge, 'O', 'T'], reason_ids=[]))
            exported = next(row for row in decode(shared, purpose='project')['records'] if row['kind'] == 'scientific-edge')
            self.assertEqual(['ai', 'human'], exported['content']['origins'])
            self.assertNotIn(b'Codex', shared)

            command = decode(history.commands[-1], purpose='history')
            dangling = deepcopy(command)
            dangling['payload']['reviewed']['body']['target_id'] = 'unknown-card'
            with self.assertRaisesRegex(ContractError, 'unknown or invalid endpoint'):
                initial.append(dangling)
            forged = deepcopy(command)
            altered = forged['payload']['source']
            altered['citation']['fields']['statement'] = 'A different result.'
            altered['citation_digest'] = digest(altered['citation'])
            with self.assertRaisesRegex(ContractError, 'quoted card differs'):
                PaperWork.create(initial.append(forged))

            _, _, receipt = propose('O', dict(action='delete_edge', edge_id=edge,
                                               rationale='Drop the redundant qualification.'))
            self.assertEqual('queued', receipt['status'], receipt)
            removed = record('Use the narrower claim to cite this measurement instead.')
            self.assertEqual(edge, removed.work.history.view('main')['argument_disconnections'][-1]['records'][0]['id'])
            removed_history = removed.work.history
            retry = decode(removed_history.commands[-1], purpose='history')
            retry.update(id='replayed-native-removal', expected_heads=dict(removed_history.heads))
            with self.assertRaisesRegex(ContractError, 'already recorded'):
                removed_history.append(retry)
            _, _, refused = propose('O', dict(action='delete_node', node_id='O', rationale='Remove the observation.'))
            self.assertEqual('refused', refused['status'])
            app.switch_ref()
            _, _, receipt = propose('C', dict(action='delete_node', node_id='C', rationale='Drop the narrower claim.'))
            self.assertEqual('queued', receipt['status'], receipt)
            app.switch_ref()
            retired = record('This interpretation lacks a comparison at the same setting.')
            self.assertEqual('alternative', app.ref)
            self.assertEqual('C', retired.work.history.view('alternative')['argument_retirements'][-1]['records'][0]['id'])
            self.assertEqual(removed.work.history.view('main'), retired.work.history.view('main'))
            self.assertEqual(initial.view('main')['evidence'], retired.work.history.view('main')['evidence'])
            self.assertEqual(retired.payload, split_personal_backup(store.backup()).payload)
        self.assertEqual(self.manuscript, (self.paper / 'paper.tex').read_bytes())

    def test_disconnect_review_preserves_the_shared_result_and_original_export(self):
        from types import SimpleNamespace
        from claimbranch.application.canonical_share import SELECTION_SCHEMA, prepare_share, verify_share
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Frame, Terminal
        from claimbranch.application.tui_graph_edit import disconnect_ui
        from claimbranch.application.paper_service import PaperService

        with PersonalProjectStore.create(self.work, project_id=self.project.project_id) as store:
            store.save(self.project, preview=self.preview)
            app = project_workspace(self.project)
            app.recovery = PersonalProjectRecovery(store, app, self.project)
            app.select('O')
            terminal = Terminal.__new__(Terminal)
            terminal.app = app
            terminal.screen = SimpleNamespace(getmaxyx=lambda: (34, 110))
            ui = disconnect_ui(terminal)
            ui.open()
            edge = ui.edges[0]['record_id']
            scope = dict(schema=SELECTION_SCHEMA, record_ids=[edge], reason_ids=[])
            original_share = prepare_share(self.project, scope)
            original_graph = self.project.work.history.view('main')
            ui.key('enter')
            ui.key(('paste', 'Leave the measured result available for a different claim.'))
            ui.key('keep')
            self.assertEqual('preview', ui.phase)
            self.assertEqual(original_graph, store.load().work.history.view('main'))
            preview = ui.draw(Frame(110, 34)).plain()
            self.assertIn('Both endpoint cards remain', preview)
            ui.key('r')
            ui.draw(Frame(110, 34))
            ui.key(('paste', 'record'))
            ui.key('enter')
            updated = store.load()
            self.assertIsNone(terminal.modal)
            self.assertEqual(original_graph['evidence'], updated.work.history.view('main')['evidence'])
            self.assertNotIn(edge, {record['id'] for record in updated.work.history.view('main')['changes']})
            self.assertEqual(original_graph, updated.work.history.view('main',
                at_operation=decode(self.project.work.history.commands[-1], purpose='history')['id']))
            query = PaperService(updated.work.history).query('main')
            self.assertIn('O', {record['id'] for record in query['nodes']})
            reopened = project_workspace(updated)
            reopened.select('O')
            self.assertTrue(reopened.selected_row().unlinked)
            self.assertEqual(edge, query['argument_disconnections'][0]['records'][0]['id'])
            self.assertEqual(updated.payload, split_personal_backup(store.backup()).payload)
            with self.assertRaisesRegex(ContractError, 'Unavailable selected scientific record'):
                prepare_share(updated, scope)
            self.assertTrue(verify_share(self.project, original_share))
            self.assertTrue(verify_share(updated, prepare_share(updated, {**scope, 'record_ids': ['O']})))
            from claimbranch.application.tui_candidates_ui import candidates_ui
            app.select('O')
            editor = candidates_ui(terminal)
            editor.enter('connect')
            editor.record['body'].update(target_id='T', edge_type='qualifies',
                                         rationale='Use the same result in the thesis at a narrower scope.')
            editor.key('r')
            self.assertEqual('disconnect-argument', terminal.modal, editor.notice)
            ui.draw(Frame(110, 34))
            ui.key('escape')
            self.assertEqual('candidate-form', terminal.modal)
            self.assertEqual(updated.work.history, store.load().work.history)
            editor.key('r')
            ui.draw(Frame(110, 34))
            ui.key('r')
            ui.draw(Frame(110, 34))
            ui.key(('paste', 'record'))
            ui.key('enter')
            reconnected = project_workspace(store.load())
            self.assertIsNone(terminal.modal, ui.notice)
            self.assertEqual(updated.work.history.view('main')['evidence'], reconnected.paper.history.view('main')['evidence'])
            self.assertTrue(any(row['source_id'] == 'O' and row['target_id'] == 'T' and row['type'] == 'qualifies'
                                for row in reconnected.view['relations']))
            self.assertEqual(edge, reconnected.view['argument_disconnections'][0]['records'][0]['id'])
        self.assertEqual(self.manuscript, (self.paper / 'paper.tex').read_bytes())

    def test_disconnect_is_scoped_to_the_selected_reasoning_branch(self):
        from claimbranch.application.graph_edits import prepare_disconnect, prepare_retirement
        from claimbranch.application.paper_work_store import PaperWork
        from datetime import datetime, timezone
        history = self.project.work.history
        active = history.episodes()[-1]['id']
        branched = history.append(dict(schema_version=history.schema_version, id='disconnect-test-fork',
            project_id=self.project.project_id, episode_id=active,
            created_at=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            operation_type='create-imported-reasoning-branch', expected_heads=dict(history.heads),
            evidence_watermark=history.watermark, payload={}))
        before = self.project.with_work(PaperWork.create(branched))
        edge = next(row['id'] for row in branched.view('main')['changes'] if row['kind'] == 'scientific-edge')
        detached, review = prepare_disconnect(before, episode=active, ref='alternative', edge_id=edge,
                                                 rationale='Compare the interpretation with this link removed.')
        self.assertEqual('alternative', review['record']['ref'])
        self.assertEqual(branched.view('main'), detached.work.history.view('main'))
        self.assertNotIn(edge, {row['id'] for row in detached.work.history.view('alternative')['changes']})
        retired, change = prepare_retirement(detached, episode=active, ref='alternative', node_id='C',
                                            rationale='Keep the claim only on main.')
        self.assertEqual('C', change['record']['records'][0]['id'])
        self.assertEqual(branched.view('main'), retired.work.history.view('main'))
        self.assertNotIn('C', {row['id'] for row in retired.work.history.view('alternative')['claims']})
        self.assertEqual(branched.view('main')['evidence'], retired.work.history.view('alternative')['evidence'])

    def test_remove_recorded_card_keeps_its_writing_evidence_and_historical_view(self):
        from types import SimpleNamespace
        from claimbranch.application.canonical_share import SELECTION_SCHEMA, prepare_share
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Frame, Terminal
        from claimbranch.application.tui_graph_edit import disconnect_ui
        from claimbranch.application.paper_service import PaperService

        project, _ = self.register('abstract', expresses=('C',))
        history = project.work.history
        before_graph = PaperService(history).query('main')
        scope = dict(schema=SELECTION_SCHEMA, record_ids=['C'], reason_ids=[])
        self.assertTrue(prepare_share(project, scope))
        with PersonalProjectStore.create(self.work, project_id=project.project_id) as store:
            store.save(project, preview=self.preview)
            app = project_workspace(project)
            app.recovery = PersonalProjectRecovery(store, app, project)
            app.select('C')
            owner = app.context_key()
            app.keep_note('판단을 시작할 때의 메모')
            app.keep_draft('다른 가설도 가능하다.', '표본을 다시 대조한다.')
            app.review.candidates().put({'id': 'parked-plan', 'kind': 'experiment-plan',
                'body': {'claim_id': 'C', 'objective': '나중에 검토할 실험', 'status': 'planned',
                         'conditions': '', 'metric': {'name': '', 'definition': '', 'comparison': '', 'unit': ''}}})
            terminal = Terminal.__new__(Terminal)
            terminal.app = app
            terminal.screen = SimpleNamespace(getmaxyx=lambda: (34, 110))
            ui = disconnect_ui(terminal)
            ui.open(retire=True)
            ui.key(('paste', 'Drop the claim from the current revision.'))
            ui.key('keep')
            self.assertEqual('preview', ui.phase, ui.notice)
            self.assertIn('Remove link', ui.draw(Frame(110, 34)).plain())
            self.assertEqual(before_graph, PaperService(store.load().work.history).query('main'))
            ui.key('end')
            ui.draw(Frame(110, 34))
            ui.key('r')
            ui.draw(Frame(110, 34))
            ui.key(('paste', 'record'))
            ui.key('enter')
            self.assertIsNone(terminal.modal, ui.notice)
            updated = store.load()
            self.assertEqual(history.commands, updated.work.history.commands[:-1])
            reopened = project_workspace(updated)
            self.assertNotIn('C', reopened.nodes)
            self.assertIn('O', reopened.nodes)
            self.assertEqual('판단을 시작할 때의 메모', reopened.notes[owner])
            self.assertEqual('다른 가설도 가능하다.', reopened.drafts[owner]['text'])
            self.assertIn('parked-plan', reopened.review.candidate_works[owner].records)
            with self.assertRaisesRegex(ContractError, 'owning card is unavailable'):
                reopened.review.candidate_works[owner].project()
            self.assertEqual(history.view('main')['evidence'], updated.work.history.view('main')['evidence'])
            self.assertEqual([], updated.work.history.view('main')['manuscript_anchors']['abstract']['expresses'])
            self.assertTrue(prepare_share(updated, {**scope, 'record_ids': ['abstract', 'O']}))
            with self.assertRaisesRegex(ContractError, 'Unavailable selected scientific record'):
                prepare_share(updated, scope)
            terminal.app = reopened
            ui.open(retire=True, history=True)
            archive = '\n'.join(ui.lines(110))
            self.assertIn('판단을 시작할 때의 메모', archive)
            self.assertIn('나중에 검토할 실험', archive)
            self.assertEqual(updated.payload, split_personal_backup(store.backup()).payload)
        self.assertEqual(self.manuscript, (self.paper / 'paper.tex').read_bytes())

    def edit(self,key='C',project=None,**body):
        p=project or self.project;r=editable_record(p,key);r['title']='Rubric improvement does not establish writing quality';r['body'].update(body)
        return prepare_edits(p,[r],'Retain the scientific limitation.')

    def test_title_and_content_keep_originals_and_backup_and_query(self):
        p,review=self.edit(statement='Rubric improvement alone is insufficient.')
        self.assertEqual(self.project.work.history.commands,p.work.history.commands[:-1]);self.assertEqual(self.project.work.history.seed,p.work.history.seed)
        restored=split_personal_backup(personal_backup(p));self.assertEqual(p.payload,restored.payload)
        app=project_workspace(restored);app.select('C');self.assertEqual('Rubric improvement does not establish writing quality',app.title('C'))
        self.assertIn('Rubric improvement alone is insufficient.',str(app.detail()));self.assertTrue(review['review_required'])
        with PersonalProjectStore.create(self.work,project_id=p.project_id) as store:store.save(p,preview=self.preview)
        self.assertTrue((self.work/'personal.cbp').read_bytes().startswith(EDIT_PERSONAL_MAGIC))
        with PersonalProjectStore(self.work) as store:self.assertEqual(p.payload,store.load().payload)

    def test_observation_append_only_and_context_reinterpretation_refused(self):
        old=self.project.work.history.view('main')['evidence'][0]
        p,_=self.edit('O',statement='Corrected result.',value='2')
        new=p.work.history.view('main')['evidence'][0]
        self.assertEqual(old['history'],new['history'][:-1]);self.assertEqual('correct',new['history'][-1]['action'])
        run=old['run_id']
        with self.assertRaisesRegex(ContractError,'metric and conditions'):self.edit(run,conditions='Changed measurement setting')
        changed,_=self.edit(run,method='Revised description with original conditions.')
        self.assertEqual(self.project.work.history.commands,changed.work.history.commands[:-1])

    def test_invalid_edge_or_kind_refuses_entire_revision(self):
        edge=next(r for r in self.project.work.history.view('main')['changes'] if r['kind']=='scientific-edge')['id']
        for body in (dict(target_id='missing'),dict(source_id='C',target_id='C'),dict(edge_type='proves')):
            with self.assertRaises(ContractError):self.edit(edge,**body)
        r=editable_record(self.project,'O');r.update(kind='claim',body=editable_record(self.project,'C')['body'])
        with self.assertRaisesRegex(ContractError,'Keep identity'):prepare_edits(self.project,[r],'Cannot retag evidence.')

    def test_replacement_keeps_original_edges_and_explicit_relinks_validate(self):
        r=editable_record(self.project,'C');r.update(id='replacement',replaces='O',title='A separately identified reading')
        p,_=prepare_edits(self.project,[r],'Keep original; no silent re-links.')
        self.assertEqual(self.project.work.history.view('main')['evidence'],p.work.history.view('main')['evidence'])
        oldedges=[e for e in self.project.work.history.view('main')['changes'] if e['kind']=='scientific-edge']
        self.assertEqual(oldedges,[e for e in p.work.history.view('main')['changes'] if e['kind']=='scientific-edge'])
        edge=editable_record(self.project,oldedges[0]['id']);edge['body']['source_id']='replacement'
        linked,_=prepare_edits(self.project,[r,edge],'Explicitly move this edge; retain other relationships.')
        self.assertEqual('replacement',next(e for e in linked.work.history.view('main')['changes'] if e['id']==edge['id'])['body']['source_id'])
        self.assertIn('C',{c['id'] for c in linked.work.history.view('main')['claims']})

    def test_stale_project_or_manuscript_refuses(self):
        p,preview=self.edit();recheck_edits(self.project,preview)
        with self.assertRaisesRegex(ContractError,'changed'):recheck_edits(p,preview)
        original=self.project.payload
        with self.assertRaises(ContractError):self.edit(parent_ids=['C'])
        self.assertEqual(original,self.project.payload)

    def test_anchor_metadata_retains_exact_file_and_source(self):
        p,_=self.register('abstract');path=self.paper/'abstract.tex';original=path.read_bytes()
        p,review=self.edit('abstract',p,expresses=['T'])
        self.assertEqual(original,path.read_bytes());self.assertEqual(['T'],p.work.history.view('main')['manuscript_anchors']['abstract']['expresses'])

    def test_ai_origin_survives_later_human_title_edit(self):
        r=editable_record(self.project,'C');r['title']='AI suggested title'
        p,_=prepare_edits(self.project,[r],'Explicitly selected proposal.','ai')
        p,_=self.edit(project=p)
        origins={r['origin'] for r in p.work.history.view('main')['graph_revisions']}
        self.assertEqual({'human','ai'},origins)

    def test_tui_closed_choice_retains_cancelled_input_and_preview_requires_reading(self):
        from types import SimpleNamespace
        from claimbranch.application.tui_graph_edit import GraphEditUI
        from claimbranch.application.tui_project_source import exact_path_buffer
        term=SimpleNamespace(modal='graph-edit-fields',app=SimpleNamespace(),screen=SimpleNamespace(getmaxyx=lambda:(24,80)))
        ui=GraphEditUI(term);ui.key=('ep','C');ui.record=editable_record(self.project,'C');ui.origin='human';ui.relinks=[];ui.base_history='synthetic';ui.proposed=None;ui.proposal_source=None;ui._fields()
        ui.fields[0]=('title',exact_path_buffer('Unfinished title'))
        ui.key_event('escape');self.assertEqual('Unfinished title',ui.sessions[ui.key][1][0][1].text)
        term.modal='graph-edit-preview';ui.seen_end=False;ui.key_event('r');self.assertEqual('graph-edit-preview',term.modal)

    def test_every_chooser_draws_without_mutating_history(self):
        from types import SimpleNamespace
        from claimbranch.application.tui_graph_edit import GraphEditUI
        from claimbranch.application.tui import Frame
        app=project_workspace(self.project)
        term=SimpleNamespace(app=app,modal='graph-edit-kind')
        ui=GraphEditUI(term);ui.record=editable_record(self.project,'C');ui.options=['claim','experiment-plan'];ui.option=0
        for mode in ('graph-edit-kind','graph-edit-choice','graph-edit-relinks'):
            term.modal=mode;ui.relinks=[]
            for w,h in ((144,42),(120,32),(80,24)):
                self.assertIsNotNone(ui.draw(Frame(w,h)))

    def test_observation_title_alone_does_not_append_a_correction(self):
        old=self.project.work.history.view('main')['evidence']
        p,_=self.edit('O')
        self.assertEqual(old,p.work.history.view('main')['evidence'])
        self.assertEqual(self.project.work.history.watermark,p.work.history.watermark)

    def test_imported_run_origin_remains_available_after_revision(self):
        key=self.project.work.history.view('main')['experiments'][0]['id']
        p,_=self.edit(key,method='A clearer description of the original procedure.')
        before=self.project.work.history.view('main')['experiments'][0]['imported_source']
        self.assertEqual(before,p.work.history.view('main')['experiments'][0]['imported_source'])

    def test_operation_identity_cannot_be_used_as_replacement_source(self):
        record=editable_record(self.project,'C');record.update(id='new-claim',replaces=decode(self.project.work.history.commands[0],purpose='history')['id'])
        with self.assertRaisesRegex(ContractError,'existing original'):prepare_edits(self.project,[record],'An operation is not a scientific node.')

    def test_removed_anchor_association_keeps_before_impact_in_comparison(self):
        p,_=self.register('abstract');record=editable_record(p,'abstract');record['body']['expresses']=[]
        candidate,preview=prepare_edits(p,[record],'The manuscript use was removed.')
        # The exact graphs retain the old association; impact starts at the changed anchor.
        self.assertTrue(any(e['source_id']=='abstract' and e['target_id']=='C' for e in preview['before']['relations']))
        self.assertFalse(any(e['source_id']=='abstract' and e['target_id']=='C' for e in preview['after']['relations']))

    def test_scoped_pending_work_matches_full_projection_without_replaying_other_episodes(self):
        from claimbranch.application.paper_service import PaperService
        from claimbranch.fixtures import replay_example
        history=replay_example('manual',series=True);service=PaperService(history)
        episode=history.episodes()[-1]['id'];scoped=service.pending_work(episode_id=episode)
        whole=PaperService(history).pending_work()
        self.assertEqual([i for i in whole['items'] if i['episode_id']==episode],scoped['items'])
        self.assertIsNone(service._pending_work)

    def test_selected_share_preserves_title_and_declared_origin_without_raw_revision(self):
        from claimbranch.application.canonical_share import prepare_share,verify_share
        record=editable_record(self.project,'C');record['title']='A bounded selected title'
        project,_=prepare_edits(self.project,[record],'Retain origin.','ai')
        raw=prepare_share(project,dict(schema='claimbranch.share-selection/v1',record_ids=['C'],reason_ids=[]))
        self.assertTrue(verify_share(project,raw));output=decode(raw,purpose='project')
        self.assertEqual('claimbranch.canonical-share/v2',output['schema'])
        claim=next(r for r in output['records'] if r['kind']=='claim' and r['content'].get('title'))
        self.assertEqual('A bounded selected title',claim['content']['title']);self.assertIn('ai',claim['content']['origins'])
        self.assertNotIn('graph_revisions',str(output));self.assertNotIn('proposal_source',str(output))

    def test_closed_experiment_schema_refuses_status_and_claim_fields(self):
        for extra in ({'status':'planned'},{'claim_id':'C'}):
            key=self.project.work.history.view('main')['experiments'][0]['id'];record=editable_record(self.project,key);record['body'].update(extra)
            with self.assertRaises(ContractError):prepare_edits(self.project,[record],'An experiment is not a plan or scientific edge.')

    def test_editor_records_from_experiment_lens_and_stale_preview_preserves_input(self):
        from types import SimpleNamespace
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui_graph_edit import GraphEditUI
        from claimbranch.application.tui import Buffer,Frame
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview);app=project_workspace(self.project)
            app.recovery=PersonalProjectRecovery(store,app,self.project)
            app.switch_lens('evidence',evidence_id='O');app.select('C');app.notes[app.context_key()]='Retain my research writing'
            term=SimpleNamespace(app=app,modal=None,screen=SimpleNamespace(getmaxyx=lambda:(32,120)))
            ui=GraphEditUI(term);ui.open();ui.fields[0]=('title',Buffer('Edited beside the experiment'));ui.fields[-1]=('reason',Buffer('Keep this limited reading.'))
            ui.key_event('keep');self.assertEqual('graph-edit-preview',term.modal)
            ui.scroll=100000;ui.draw(Frame(120,32));ui.key_event('r')
            ui.key_event('enter');self.assertEqual('graph-edit-confirm',term.modal)
            ui.draw(Frame(120,32));ui.confirmation.insert('record');ui.key_event('enter')
            self.assertIsNone(term.modal);self.assertEqual(('evidence','O','C'),(app.lens,app.evidence_root,app.selected_id))
            self.assertEqual('Edited beside the experiment',app.title('C'));self.assertIn('Retain my research writing',app.notes.values())
            app.recovery.save(app);before=app.paper.history.manifest()
            ui.open();ui.fields[0]=('title',Buffer('Unrecorded changed title'));ui.fields[-1]=('reason',Buffer('Fresh reason.'))
            ui.key_event('keep');ui.scroll=100000;ui.draw(Frame(120,32));ui.key_event('r')
            ui.draw(Frame(120,32))
            app.notes[app.context_key()]='Newer writing changes the review binding'
            ui.confirmation.insert('record');ui.dispatch('enter')
            self.assertEqual('graph-edit-fields',term.modal);self.assertEqual(before,app.paper.history.manifest())
            self.assertEqual('Unrecorded changed title',ui.fields[0][1].text)

    def test_kind_choice_acceptance_uses_thesis_identity_and_relinks_remain_opt_in(self):
        from types import SimpleNamespace
        from claimbranch.application.tui_graph_edit import GraphEditUI
        from claimbranch.application.tui import Buffer
        app=project_workspace(self.project)
        term=SimpleNamespace(app=app,modal='graph-edit-fields',screen=SimpleNamespace(getmaxyx=lambda:(32,120)))
        ui=GraphEditUI(term);ui.key=('local-episode','O');ui.record=editable_record(self.project,'O');ui.origin='human';ui.relinks=[];ui.base_history=app.history_digest;ui.proposed=None;ui.proposal_source=None;ui._fields()
        ui.key_event('\x0b');self.assertEqual('graph-edit-kind',term.modal)
        ui.option=ui.options.index('claim');ui.key_event('enter')
        self.assertEqual('graph-edit-fields',term.modal);self.assertEqual('O',ui.record['replaces']);self.assertNotEqual('O',ui.record['id'])
        self.assertEqual([app.view['thesis_id']],ui.record['body']['parent_ids']);self.assertEqual([],ui.relinks)
        self.assertEqual('claim',ui.record['kind']);self.assertTrue(ui.choices()==[])

    def test_replacement_has_public_mapping_and_exact_share_round_trip(self):
        from claimbranch.application.canonical_share import prepare_share,verify_share
        record=editable_record(self.project,'C');record.update(id='replacement',replaces='O',title='An explicit new reading')
        project,_=prepare_edits(self.project,[record],'Retain observation; introduce reasoning.')
        raw=prepare_share(project,dict(schema='claimbranch.share-selection/v1',record_ids=['replacement'],reason_ids=[]))
        self.assertTrue(verify_share(project,raw));self.assertIn(b'An explicit new reading',raw)
        self.assertNotIn(b'original_item',raw)

    def test_edge_revision_marks_dependent_claims_for_review_without_rewriting_status(self):
        edge=next(r for r in self.project.work.history.view('main')['changes'] if r['kind']=='scientific-edge')
        record=editable_record(self.project,edge['id']);record['body']['rationale']='A newly scoped rationale; recheck dependent wording.'
        project,review=prepare_edits(self.project,[record],'Changed rationale still needs dependent review.')
        nodes={n['id']:n for n in review['after']['nodes']}
        self.assertTrue(nodes['C']['content']['review_required']);self.assertTrue(nodes['T']['content']['review_required'])
        before=next(c for c in self.project.work.history.view('main')['claims'] if c['id']=='C')['status']
        self.assertEqual(before,nodes['C']['content']['status'])

    def test_default_edge_and_anchor_captions_do_not_publish_private_ids_or_reasons(self):
        edge=next(r for r in self.project.work.history.view('main')['changes'] if r['kind']=='scientific-edge')
        record=editable_record(self.project,edge['id'])
        self.assertEqual('supports connection',record['title']);self.assertNotEqual(edge['body']['rationale'],record['title'])
        project,_=self.register('private-anchor-identity');record=editable_record(project,'private-anchor-identity')
        self.assertEqual('Registered text block',record['title'])
