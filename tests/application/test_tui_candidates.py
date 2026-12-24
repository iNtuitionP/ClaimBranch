"""Keyboard-only manual construction before a complete judgment exists."""
from types import SimpleNamespace
from pathlib import Path
import tempfile
import unittest

from claimbranch.application.tui import Frame, Terminal
from claimbranch.application.tui_model import TerminalWorkspace
from claimbranch.fixtures import replay_example
from claimbranch.core.research_history import ResearchHistory


class AuthoringTests(unittest.TestCase):
    def setUp(self):
        self.history = replay_example('manual', paper=True)
        self.original = self.history.manifest()
        self.t = Terminal.__new__(Terminal)
        self.t.app = TerminalWorkspace(self.history, ai_off=True)
        self.t.app.select('obs-1')
        self.t.modal, self.t.buffers, self.t.field = None, [], 0
        self.t.screen = SimpleNamespace(getmaxyx=lambda: (24, 80))

    def action(self, title):
        from claimbranch.application.tui_actions import actions_ui
        self.t.key(';'); self.t.key('?')
        ui = actions_ui(self.t)
        ui.index = next(i for i, item in enumerate(ui.items()) if item.title == title)
        self.t.key('enter')

    def ui(self):
        from claimbranch.application.tui_candidates_ui import candidates_ui
        return candidates_ui(self.t)

    def field(self, name, text):
        ui = self.ui()
        ui.index = ui.fields.index(name)
        self.t.key('enter')
        self.t.key(('paste', text))
        self.t.key('escape')

    def new_claim(self):
        self.action('Add a claim or subclaim')
        ui = self.ui()
        ui.index = ui.fields.index('role')
        self.t.key('enter')
        self.t.key('enter')  # main claim, with an explicit parent selection
        ui.index = ui.fields.index('parent_ids')
        self.t.key('enter')
        self.t.key('enter')  # sole thesis
        self.field('statement', '다른 pruning mask는 아직 측정하지 않았다.')
        self.field('scope', 'A single measured mask only.')
        self.t.key('keep')
        return next(iter(ui.work.records))

    def test_add_node_keeps_a_disconnected_claim_and_connects_the_same_draft(self):
        self.action('Add node')
        self.t.key('enter')
        self.field('statement', '동일한 점수라도 사람의 선호는 달라질 수 있다.')
        self.field('scope', 'One blinded preference comparison.')
        self.t.key('keep')
        ui = self.ui()
        key = next(iter(ui.work.records))
        self.t.key('g')
        self.assertEqual('candidate-graph', self.t.modal)
        self.assertEqual(key, ui.graph.selected_id)
        self.assertTrue(ui.graph.selected_row().unlinked)
        self.assertNotIn(key, {r['source_id'] for r in ui.graph.view['relations']})
        frame = ui.draw(Frame(120, 38)).plain()
        self.assertIn('동일한 점수라도', frame)
        self.assertIn('Connect', frame)
        self.t.key('c')
        ui.index = next(i for i, choice in enumerate(ui.choices) if choice[0] == ui.graph.view['thesis_id'])
        self.t.key('enter')  # Choose the thesis for this draft's parent.
        self.t.key('keep')
        self.t.key('g')
        self.assertIn(key, ui.graph.nodes)
        target = ui.graph.view['thesis_id']
        self.assertTrue(any(r['source_id'] == key and r['target_id'] == target and r['type'] == 'part-of'
                            for r in ui.graph.view['relations']))
        self.assertEqual(self.original, self.history.manifest())

    def test_add_branch_and_connect_prefill_the_selected_record(self):
        self.t.app.select('claim-pruning')
        self.action('Add branch')
        ui = self.ui()
        self.assertEqual(['claim-pruning'], ui.record['body']['parent_ids'])
        self.assertEqual('subclaim', ui.record['body']['role'])
        self.t.key('escape')
        self.t.key('escape')
        self.t.app.select('obs-1')
        self.action('Connect')
        self.assertEqual('obs-1', ui.record['body']['source_id'])
        self.assertEqual('target_id', ui.fields[ui.index])

    def test_unrun_experiment_can_be_read_before_it_has_a_target(self):
        self.action('Add node')
        self.t.key('down')
        self.t.key('down')
        self.t.key('enter')
        self.field('objective', 'Compare rubric optimization with blinded human preference.')
        self.t.key('keep')
        self.t.key('g')
        ui = self.ui()
        self.assertTrue(ui.graph.selected_row().unlinked)
        self.assertIn('UNRUN PLAN', ui.draw(Frame(104, 34)).plain())
        self.t.key('enter')
        self.assertIn('blinded human preference', ui.draw(Frame(104, 34)).plain())

    def test_markdown_template_inserts_editable_headings_on_request(self):
        self.action('Add a claim or subclaim')
        ui = self.ui()
        ui.index = ui.fields.index('scope')
        self.t.key('enter')
        self.assertEqual('', self.t.buffers[0].text)
        self.t.key('/')
        for char in 'template':
            self.t.key(char)
        self.assertIn('Note template', self.t.draw_modal(Frame(104, 34)).plain())
        self.t.key('enter')
        self.t.key(('paste', '내가 쓴 조건'))
        self.t.key('escape')
        scope = ui.record['body']['scope']
        self.assertIn('## Scope', scope)
        self.assertIn('내가 쓴 조건', scope)

    def test_create_connect_project_and_return_without_judgment_or_ai(self):
        key = self.new_claim()
        ui = self.ui()
        self.assertEqual('candidate-list', self.t.modal)
        self.t.key('l')
        for field, wanted in (('source_id', 'obs-1'), ('target_id', key), ('edge_type', 'qualifies')):
            ui.index = ui.fields.index(field)
            self.t.key('enter')
            ui.index = next(i for i, choice in enumerate(ui.choices) if choice[0] == wanted)
            self.t.key('enter')
        self.field('rationale', 'The existing observation covers only one mask.')
        self.t.key('keep')
        self.t.key('g')
        self.assertEqual('candidate-graph', self.t.modal)
        self.assertIn(key, ui.graph.nodes)
        self.assertEqual('E1', ui.graph.node_label('obs-1'))
        self.assertEqual(self.t.app.node_label('claim-pruning'), ui.graph.node_label('claim-pruning'))
        for width, height in ((144, 42), (80, 24), (48, 18)):
            self.assertIn('DRAFT GRAPH', self.t.draw_modal(Frame(width, height)).plain())
        self.t.key('e')  # unsupported candidate judgment cannot become a checkpoint target
        self.assertEqual('candidate-graph', self.t.modal)
        self.assertFalse(ui.graph.paper._drafts)
        self.t.key('escape')
        self.t.key('escape')
        self.t.app.select('claim-comparison')
        self.action('Return to authored work')
        self.t.key('enter')
        self.assertEqual('obs-1', self.t.app.selected_id)
        self.assertIn(key, ui.work.records)
        self.assertEqual('', self.t.app.draft()['text'])
        self.assertEqual([], self.t.app.review.session().state()['traces'])
        self.assertEqual(self.original, self.history.manifest())

    def plan(self, target='claim-pruning'):
        self.action('Plan a follow-up experiment')
        ui = self.ui()
        self.assertEqual('candidate-form', self.t.modal)
        ui.index = ui.fields.index('claim_id')
        self.t.key('enter')
        self.assertNotIn('obs-1', [choice[0] for choice in ui.choices])
        ui.index = next(i for i, choice in enumerate(ui.choices) if choice[0] == target)
        self.t.key('enter')
        for field, text in (
            ('objective', '새 mask에서도 같은 범위가 유지되는가?'),
            ('conditions', 'Model A, a new fixed mask, the same evaluation split.'),
            ('metric.name', 'Classification accuracy loss'),
            ('metric.definition', '100 times the correct-count difference divided by 2000.'),
            ('metric.unit', 'percentage points'),
            ('metric.comparison', 'Unchanged Model A on the same split.')):
            self.field(field, text)
        key = ui.record['id']
        self.t.key('keep')
        return key

    def test_new_plan_without_judgment_has_explicit_measurement_and_unrun_graph(self):
        from claimbranch.application.tui_graph import node_heading
        key = self.plan()
        ui = self.ui()
        record = ui.work.records[key]
        self.assertEqual('planned', record['body']['status'])
        self.assertEqual('percentage points', record['body']['metric']['unit'])
        self.t.key('g')
        self.assertEqual('candidate-graph', self.t.modal)
        self.assertEqual('D1', ui.graph.node_label(key))
        self.assertIn('DRAFT UNRUN PLAN', node_heading(ui.graph, key))
        links = [edge for edge in ui.graph.view['relations'] if edge['source_id'] == key]
        self.assertEqual(1, len(links))
        self.assertEqual(('tests', 'claim-pruning', True, False),
                         tuple(links[0][field] for field in ('type', 'target_id', 'draft', 'scientific')))
        ui.graph.select(key)
        self.t.key('enter')
        for width, height in ((144, 42), (80, 24), (48, 18)):
            frame = self.t.draw_modal(Frame(width, height)).plain()
            self.assertIn('DRAFT GRAPH', frame)
        self.assertFalse(ui.graph.paper._drafts)
        self.assertEqual('', self.t.app.draft()['text'])
        self.assertEqual([], self.t.app.review.session().state()['traces'])
        self.assertEqual(self.original, self.history.manifest())

    def test_empty_plan_creates_no_pending_work_and_missing_metric_is_repairable(self):
        self.action('Plan a follow-up experiment')
        ui = self.ui()
        self.t.key('escape')
        self.assertFalse(ui.inputs)
        self.assertFalse(ui.work.records)
        self.t.key('p')
        self.field('metric.definition', '미완성 측정 정의')
        self.t.key('escape')
        self.assertFalse(ui.work.records)
        key = next(iter(ui.inputs))
        self.t.key('enter')
        self.t.key('keep')
        self.t.key('g')
        self.assertEqual('candidate-list', self.t.modal)
        self.assertIn('Metric name', ui.notice)
        self.assertIn('Comparison / baseline', ui.notice)
        self.assertEqual('미완성 측정 정의', ui.work.records[key]['body']['metric']['definition'])
        self.assertEqual(self.original, self.history.manifest())

    def test_plan_on_draft_claim_preserves_omission_and_requires_claim_at_review(self):
        claim = self.new_claim()
        self.t.key('escape')
        plan = self.plan(claim)
        ui = self.ui()
        self.assertEqual([plan], ui.work.dependents(claim))
        ui.work.toggle(claim)
        self.t.app.keep_draft('Need a discriminating experiment.', 'The new mask remains unmeasured.')
        self.t.key('R')
        preview = self.t.app.review.session().get_changes_preview()['preview']
        self.assertIn(claim, preview['selection']['required'])
        self.assertIn(plan, preview['selection']['selected'])
        lines = '\n'.join(text for text, _ in self.t.app.review.lines())
        self.assertIn('CLAIM TO TEST', lines)
        self.assertIn('Proposed: D1', lines)
        self.assertIn('MEASUREMENT UNIT', lines)
        self.assertNotIn("{'name'", lines)
        self.t.key('G')
        from claimbranch.application.tui_review_ui import review_ui
        self.assertEqual(ui.work.alias(plan), review_ui(self.t).graphs['after'].node_label(plan))
        compared = review_ui(self.t).graphs['after']
        compared.select(plan)
        self.assertNotIn('Press s', '\n'.join(text for text, _ in compared.detail()))
        self.t.draw_modal(Frame(80, 24))
        self.t.key('escape')
        self.t.key('enter')
        self.assertFalse(self.t.app.review.session().get_changes_review()['acceptance_available'])
        record = ui.work.records[plan]
        record['body']['metric']['comparison'] = 'A newly chosen baseline, still unmeasured.'
        ui.work.put(record)
        self.assertIsNone(self.t.app.review.session().get_changes_review())
        self.assertIn(plan, ui.work.project()['authored_ids'])
        self.assertEqual(self.original, self.history.manifest())

    def test_plan_edit_retains_omission_fields_and_draft_identity(self):
        key = self.plan()
        ui = self.ui()
        self.t.key(' ')
        self.t.key('enter')
        self.field('metric.unit', ' per evaluation split')
        self.t.key('keep')
        self.assertNotIn(key, ui.work.selected)
        self.assertEqual('D1', ui.work.alias(key))
        self.assertEqual('percentage points per evaluation split', ui.work.records[key]['body']['metric']['unit'])
        self.assertEqual('Classification accuracy loss', ui.work.records[key]['body']['metric']['name'])
        self.t.key('g')
        ui.graph.select(key)
        detail = '\n'.join(text for text, _ in ui.graph.detail())
        self.assertIn('percentage points per evaluation split', detail)
        self.assertIn('NOT RUN', detail)
        self.assertNotIn('Press s', detail)

    def test_existing_plan_keeps_objective_only_edit_policy(self):
        plan = next(key for key, item in self.t.app.review.records().items() if item['kind'] == 'experiment-plan')
        self.t.app.review.stage(plan, {'objective': 'A revised question.'})
        self.action('Open argument drafts')
        self.t.key('enter')
        self.assertEqual(('objective',), self.ui().fields)
        self.assertIn('UNRUN', self.t.draw_modal(Frame(48, 18)).plain())

    def test_reopening_plan_target_picker_preserves_current_target(self):
        key = self.plan()
        self.assertIn(self.t.app.node_label('claim-pruning'), self.ui().record_text(self.ui().work.records[key]))
        self.t.key('enter')
        self.ui().index = 0
        self.t.key('enter')
        self.assertEqual('claim-pruning', self.ui().choices[self.ui().index][0])
        self.t.key('enter')
        self.t.key('keep')
        self.assertEqual('claim-pruning', self.ui().work.records[key]['body']['claim_id'])

    def test_incomplete_input_cancel_and_omit_are_distinct(self):
        self.action('Add a claim or subclaim')
        self.field('statement', '미완성 주장')
        self.t.key('escape')
        self.assertEqual({}, self.ui().work.records)
        self.assertTrue(self.t.app.review.volatile_work())
        self.t.key('enter')
        self.t.key('keep')
        self.assertEqual('candidate-list', self.t.modal)
        self.t.key('g')
        self.assertEqual('candidate-graph', self.t.modal)
        self.assertTrue(self.ui().graph.selected_row().unlinked)
        self.assertIn('미완성 주장', self.t.draw_modal(Frame(80, 24)).plain())
        self.assertEqual(self.original, self.history.manifest())

    def test_resize_pauses_edits_and_delete_requires_confirmation(self):
        key = self.new_claim()
        self.t.key('d')
        self.assertEqual('candidate-remove', self.t.modal)
        self.t.key('escape')
        self.assertIn(key, self.ui().work.records)
        self.t.key('enter')
        self.t.screen.getmaxyx = lambda: (12, 36)
        before = self.ui().record.copy()
        self.t.key('keep')
        self.assertEqual('candidate-form', self.t.modal)
        self.assertIn('paused', self.t.draw_modal(Frame(36, 12)).plain())
        self.assertEqual(before, self.ui().record)
        self.t.key('escape')
        self.assertIn(key, self.ui().work.records)

    def test_new_claim_reaches_final_review_and_keeps_its_alias(self):
        from claimbranch.application.tui import compose
        from claimbranch.application.tui_review_ui import review_ui
        key = self.new_claim()
        ui = self.ui()
        ui.work.create('scientific-edge', {'source_id': 'obs-1', 'target_id': key,
            'edge_type': 'qualifies', 'rationale': 'Only one measured mask.'})
        self.t.key('b')
        self.t.app.keep_draft('Measured condition only.', 'Other masks remain untested.')
        self.t.key('w')
        self.t.key('R')
        self.assertIsNotNone(self.t.app.review.session().get_changes_preview())
        compose(self.t.app, 80, 24)
        self.t.key('G')
        self.assertEqual(ui.work.alias(key), review_ui(self.t).graphs['after'].node_label(key))
        self.t.draw_modal(Frame(144, 42))
        self.t.key('escape')
        self.t.key('enter')
        self.assertFalse(self.t.app.review.session().get_changes_review()['acceptance_available'])
        self.assertEqual(self.original, self.history.manifest())

    def test_candidate_and_unkept_fields_never_enter_manual_checkpoint(self):
        from claimbranch.application.tui_recovery import DraftRecovery
        key = self.new_claim()
        self.t.key('enter')
        self.field('statement', ' Unkept extra text.')
        self.t.key('escape')
        self.t.key('escape')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.json'
            store = DraftRecovery(path, self.t.app)
            try:
                store.save(self.t.app)
            finally:
                store.close()
            self.assertNotIn(key, path.read_text())
            self.assertNotIn('Unkept extra text', path.read_text())
        self.assertTrue(self.t.app.review.volatile_work())

    def test_unkeep_preserves_incomplete_text_and_unblocks_other_candidates(self):
        key = self.new_claim()
        ui = self.ui()
        self.t.key('n')
        self.field('statement', 'An unfinished second thought.')
        self.t.key('keep')
        second = next(k for k in ui.work.records if k != key)
        ui.index = list(ui.items()).index(second)
        self.t.key('u')
        self.assertNotIn(second, ui.work.records)
        self.assertIn('An unfinished', ui.inputs[second]['body']['statement'])
        self.t.key('g')
        self.assertEqual('candidate-graph', self.t.modal)
        self.assertIn(key, ui.graph.nodes)
        self.assertNotIn(second, ui.graph.nodes)

    def test_kept_selection_is_visible_beside_unkept_edits_and_review_uses_kept_text(self):
        key = self.new_claim()
        ui = self.ui()
        self.t.key('enter')
        self.field('statement', 'Unkept additional wording.')
        self.t.key('escape')
        text = self.t.draw_modal(Frame(80, 24)).plain()
        self.assertIn('SELECTED', text)
        self.assertIn('UNKEPT', text)
        self.t.key('b')
        self.t.app.keep_draft('My judgment.', 'My reason.')
        self.t.key('w')
        self.t.key('R')
        preview = self.t.app.review.session().get_changes_preview()['preview']
        self.assertNotIn('Unkept additional', str(preview['amendments']))
        self.assertIn('UNKEPT CANDIDATE', '\n'.join(t for t, _ in self.t.app.review.lines()))

    def test_existing_record_form_preserves_its_original_editable_fields(self):
        self.t.app.review.stage('claim-pruning', {'statement': 'A changed claim.', 'scope': 'One mask.'})
        self.action('Open argument drafts')
        self.t.key('enter')
        self.assertEqual(('statement', 'scope'), self.ui().fields)

    def test_remove_lists_and_explicitly_removes_unkept_dependent_forms(self):
        key = self.new_claim()
        ui = self.ui()
        self.t.key('l')
        self.field('rationale', 'A connection still being written.')
        ui.record['body']['target_id'] = key
        self.t.key('escape')
        dependency = next(iter(ui.inputs))
        ui.index = 0
        self.t.key('d')
        self.assertIn(dependency, ui.dependencies(key))
        self.t.key('2')
        self.assertFalse(ui.inputs)
        self.assertFalse(ui.work.records)

    def test_source_refresh_displays_newer_source_and_requires_explicit_choice(self):
        history = replay_example('manual', series=True)
        self.t.app = TerminalWorkspace(ResearchHistory(history.seed, history.commands[:11]), ai_off=True)
        self.t.app.select('obs-1')
        self.t.app.review.stage('edge-pruning', {'edge_type': 'supports', 'rationale': 'Tentative reason.'})
        self.action('Open argument drafts')
        self.t.app.paper.update_history(history)
        self.t.key('s')
        self.assertEqual('candidate-source', self.t.modal)
        text = self.t.draw_modal(Frame(144, 42)).plain()
        self.assertIn('Current source: challenges', text)
        self.assertIn('Your draft: supports', text)
        self.t.key('escape')
        self.t.key('g')
        self.assertEqual('candidate-list', self.t.modal)
        self.t.key('s')
        self.t.key('enter')
        self.ui().work.require_current()
        self.assertEqual('supports', self.ui().work.records['edge-pruning']['body']['edge_type'])

    def test_unchanged_nullable_field_does_not_create_pending_work(self):
        self.t.app.review.stage('claim-pruning', {'statement': 'A changed claim.', 'scope': None})
        self.action('Open argument drafts')
        self.t.key('enter')
        self.ui().index = self.ui().fields.index('scope')
        self.t.key('enter')
        self.t.key('escape')
        self.assertIsNone(self.ui().record['body']['scope'])
        self.assertFalse(self.ui().inputs)

    def test_existing_claim_projection_and_domain_limits_agree(self):
        from claimbranch.core.canonical import ContractError
        self.t.app.review.stage('claim-pruning', {'statement': 'A revised claim.', 'scope': 'One mask.'})
        self.action('Open argument drafts')
        self.t.key('g')
        self.assertEqual('candidate-graph', self.t.modal)
        self.t.key('escape')
        self.t.app.review.stage('claim-pruning', {'statement': 'A revised claim.', 'scope': None})
        with self.assertRaises(ContractError):
            self.ui().work.project()
        self.t.app.keep_draft('A judgment.', 'A reason.')
        with self.assertRaises(ContractError):
            self.t.app.review.prepare_changes()
        with self.assertRaises(ContractError):
            self.t.app.review.stage('thesis', {'statement': 'Changed thesis.', 'scope': 'One condition.'})


if __name__ == '__main__':
    unittest.main()


class PrivateAdoptionTests(unittest.TestCase):
    def setUp(self):
        from application.test_argument_registration import ImportedProjectTests
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application import playground
        f=ImportedProjectTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.store=self.enterContext(PersonalProjectStore.create(f.work,project_id=f.project.project_id))
        state,self.key=playground.add_card(playground.empty_playground(),episode='local',ref='main',
            title='A possible claim',markdown='Private working notes')
        state=playground.attach_card(state,self.key,playground.record_reference('O'),record_ids={'O'})
        self.original=f.project.with_playground(state)
        self.store.save(self.original,preview=f.preview)
        self.open()

    def open(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        p=self.store.load()
        self.app=project_workspace(p)
        self.app.recovery=PersonalProjectRecovery(self.store,self.app,p)

    def plan(self, **args):
        from claimbranch.application.private_adoption import prepare
        values=dict(parent='C',statement='The effect depends on evaluation',scope='This task',observation='O',
                    relation='qualifies',reason='Preference and rubric disagree.')
        return prepare(self.app,self.key,**{**values,**args})

    def test_preview_cancel_retry_and_exact_restore(self):
        from claimbranch.application.private_adoption import keep
        from claimbranch.application.personal_archive import split_personal_backup
        from claimbranch.core.canonical import ContractError
        plan=self.plan()
        self.assertEqual(self.original.payload,self.store.load().payload)
        self.assertIn('Private working notes',plan.preview)
        self.assertIn('qualifies',plan.preview)
        self.assertIn('unknown',plan.preview.lower())
        claim=keep(self.app,plan)
        self.assertEqual(claim,keep(self.app,plan))
        self.assertFalse(self.app.review.candidates().selected)
        saved=self.store.load()
        self.assertEqual('unknown', saved.playground['bindings'][0]['private_origin'])
        self.assertEqual(saved.payload,split_personal_backup(self.store.backup()).payload)
        self.assertEqual(self.original.work.history.manifest(),saved.work.history.manifest())
        self.open()
        work=self.app.review.candidate_works[('local','main','C')]
        self.assertEqual(2,len(work.records))
        self.assertFalse(work.selected)
        self.assertEqual(claim,keep(self.app,self.plan()))
        self.assertEqual(saved.payload,self.store.load().payload)
        with self.assertRaises(ContractError):
            keep(self.app,self.plan(scope='Different'))

    def test_refuse_wrong_source_or_missing_rationale_and_stale_review(self):
        from claimbranch.application.private_adoption import keep
        from claimbranch.core.canonical import ContractError
        for change in (dict(parent='O'),dict(observation='C'),dict(reason=''),dict(relation='part-of')):
            with self.assertRaises(ContractError):
                self.plan(**change)
        prior=self.plan()
        self.app.keep_note('Changed since preview')
        with self.assertRaises(ContractError):
            keep(self.app,prior)
        self.assertEqual(self.original.work.history.manifest(),self.store.load().work.history.manifest())

    def test_ui_can_cancel_and_keep_only_after_exact_preview(self):
        from claimbranch.application.tui_argument import Argument
        from claimbranch.application.tui_playground import playground_ui
        t=Terminal.__new__(Terminal)
        t.app,t.buffers,t.modal=self.app,[],None
        t.screen=SimpleNamespace(getmaxyx=lambda:(38,120))
        t.app.argument=Argument()
        pg=playground_ui(t)
        pg.finish(self.key)
        t.key('p')
        for event in ('right','right','tab',('paste','My claim'),'tab',('paste','Task only'),'keep'):
            t.key(event)
        self.assertIsNotNone(pg.adoption.plan,pg.notice)
        t.key('escape')
        self.assertEqual(self.original.payload,self.store.load().payload)
        t.key('keep')
        t.key('k')
        self.assertEqual('playground-adopt',t.modal)
        self.assertIn('Private working notes',pg.draw(Frame(120,38)).plain())
        t.key('k')
        self.assertEqual('candidate-list',t.modal,pg.notice)
        self.assertEqual(1,len(self.store.load().playground['bindings']))

    def test_candidate_edit_or_failed_write_does_not_duplicate_a_claim(self):
        from claimbranch.application.private_adoption import keep
        from claimbranch.core.canonical import ContractError
        from unittest.mock import patch
        plan=self.plan()
        self.assertIn('AI-assisted',plan.preview)
        with patch.object(self.store,'save',side_effect=OSError('synthetic')):
            with self.assertRaises((ContractError,OSError)):
                keep(self.app,plan)
        self.assertEqual(self.original.payload,self.store.load().payload)
        self.assertFalse(self.app.review.candidate_works)
        self.assertEqual(self.original.playground,self.app.recovery.project.playground)
        self.open()
        claim=keep(self.app,self.plan())
        work=self.app.review.candidates()
        record=work.records[claim]
        record['body']['scope']='Changed after mapping'
        work.put(record)
        with self.assertRaises(ContractError):
            keep(self.app,self.plan())
        self.assertEqual(2,len(work.records))

    def test_removed_idea_keeps_original_binding_and_retry_identity(self):
        from claimbranch.application.private_adoption import keep
        from claimbranch.application.playground import remove_card
        plan=self.plan()
        claim=keep(self.app,plan)
        p=self.app.recovery.project
        after=p.with_playground(remove_card(p.playground,self.key,episode='local',ref='main'))
        self.store.save(after)
        self.open()
        self.assertEqual(claim,keep(self.app,plan))
        self.assertEqual(after.payload,self.store.load().payload)
        self.assertEqual('Private working notes',after.playground['bindings'][0]['original']['markdown'])
