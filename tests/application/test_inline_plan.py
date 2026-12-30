"""A pending plan can point to exactly one claim before it is recorded."""

from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock, patch

from claimbranch.application.inline_plan import inspect_plan
from claimbranch.application.native_graph_proposals import NativePlan, citation_record
from claimbranch.core.canonical import ContractError, canonical_bytes
from tests.application import test_personal_research as fixture


class InlinePlanTests(TestCase):
    setUp = fixture.PersonalResearchTests.setUp

    def plan(self, token='a'):
        app = self.app
        body = {
            'objective': 'Repeat the latency test on CPU-B',
            'conditions': 'Replay 500 requests',
            'metric': {
                'name': 'p95 latency',
                'definition': '95th percentile',
                'unit': 'ms',
                'comparison': 'CPU-A',
            },
        }
        return NativePlan(
            'draft-' + token * 32,
            'Claude Code',
            canonical_bytes(citation_record(app.view, app.selected_id)),
            canonical_bytes(body),
            len(app.paper.history.commands),
        )

    def test_project_one_without_writing_or_following_focus(self):
        app = self.app
        a, b = self.plan(), self.plan('b')
        before = self.store.load().payload
        record = a.amendment
        review = inspect_plan(app, a, record)
        app.select(next(k for k in app.nodes if k != a.owner[2]))
        self.assertEqual(review, inspect_plan(app, a, record))
        self.assertEqual((a.id, 'tests', a.owner[2]), review.link)
        self.assertNotEqual(review, inspect_plan(app, b, b.amendment))
        record['body']['conditions'] = 'Different sample'
        self.assertNotEqual(review, inspect_plan(app, a, record))
        self.assertEqual(before, self.store.load().payload)
        self.assertNotIn(a.id, app.nodes)
        self.assertFalse(app.review.candidates().records)

    def test_changed_missing_and_retargeted_claims(self):
        plan = self.plan()
        citation = plan.target
        citation['fields']['statement'] = 'Earlier wording'
        for change in ({}, {'id': 'removed'}):
            other = replace(plan, citation=canonical_bytes({**citation, **change}))
            with self.assertRaises(ContractError):
                inspect_plan(self.app, other, other.amendment)
        for key, value in [('claim_id', 'other'), ('status', 'completed')]:
            record = plan.amendment
            record['body'][key] = value
            with self.assertRaises(ContractError):
                inspect_plan(self.app, plan, record)

    def terminal(self, *plans):
        from claimbranch.application.tui import Terminal

        with patch.object(Terminal, 'setup_styles'):
            t = Terminal(Mock(), self.app, Mock())
        t.styles = {}
        t.native_plans = {p.id: p for p in plans}
        t.native_plan_edits = {}
        t.screen.getmaxyx.return_value = (38, 144)
        return t

    def paint(self, t, w=144, h=38):
        from claimbranch.application import tui

        frames = []
        compose = tui.compose

        def collect(*args, **kwargs):
            frame = compose(*args, **kwargs)
            frames.append(frame)
            return frame

        t.screen.getmaxyx.return_value = (h, w)
        with patch('os.get_terminal_size', side_effect=OSError), patch.object(tui, 'compose', collect):
            t.paint()
        return frames[-1]

    def test_route_points_at_cited_claim_on_map_and_in_editor(self):
        from claimbranch.application.native_graph_proposals import open_proposal_review
        from claimbranch.application.tui_project import project_workspace

        self.app = project_workspace(self.store.load())
        self.app.recovery = fixture.PersonalProjectRecovery(self.store, self.app, self.store.load())
        plan = self.plan()
        t = self.terminal(plan)
        for editing in (False, True):
            if editing:
                open_proposal_review(t, plan.id)
            for w, h in ((144, 38), (120, 30), (80, 24)):
                frame = self.paint(t, w, h)
                x, y, width, height = frame.graph_hits[plan.owner[2]]
                heads = [
                    (i, j)
                    for j, row in enumerate(frame.cells)
                    for i, (ch, style) in enumerate(row)
                    if style == 'warning' and ch in '▲◀' and (i == x + width or j == y + height)
                ]
                self.assertTrue(heads, frame.plain())
                self.assertIn('tests', frame.plain())
                self.assertNotIn(plan.id, frame.graph_hits)
                if not editing:
                    self.assertIn(plan.id, frame.proposal_hits)
                self.assertNotIn(plan.id, self.app.nodes)

    def test_prediction_matches_recorded_location_and_stays_out_of_graph_reads(self):
        from claimbranch.application.native_graph_proposals import open_proposal_review
        from claimbranch.application.native_graph_reads import Graph

        plan = self.plan()
        t = self.terminal(plan)
        before = Graph.project(self.app.view)
        frame = self.paint(t)
        proposed = frame.proposal_hits[plan.id]
        self.assertEqual(before, Graph.project(self.app.view))
        open_proposal_review(t, plan.id)
        self.paint(t)
        with patch.object(self.app.paper.service, 'project_draft', side_effect=AssertionError):
            self.paint(t)
        t.modal_key('add-plan')
        after = self.paint(t)
        self.assertEqual(proposed, after.graph_hits[plan.id])
        self.assertNotIn(plan.id, after.proposal_hits)
        graph = Graph.project(self.app.view)
        self.assertIn(plan.id, graph.entities)
        links = [(r['from'], r['relationType'], r['to']) for r in graph.relations if r['from'] == plan.id]
        self.assertEqual(links, [(plan.id, 'tests', plan.owner[2])])

    def test_two_suggestions_do_not_count_as_recorded_nodes_or_mask_each_other(self):
        a, b = self.plan(), self.plan('b')
        t = self.terminal(a, b)
        t.native_plan_edits[a.id] = a.amendment
        t.native_plan_edits[a.id]['body']['objective'] = ''
        frame = self.paint(t, 80, 24)
        self.assertIn('2/2 visible', frame.plain())
        self.assertEqual(set(frame.proposal_hits), {a.id, b.id}, frame.plain())
        self.assertEqual(len(frame.graph_hits), 2)
        self.assertEqual(frame.plain().count('▲'), 2)
        wide = self.paint(t)
        self.assertEqual(wide.plain().count('▲'), 2)

    def test_folded_target_can_be_read_without_unfolding_or_linking_to_parent(self):
        from application.test_graph_edits import GraphEditTests
        from claimbranch.application.native_graph_proposals import open_proposal_review
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.tui_input import PrimaryClick

        paper = GraphEditTests()
        paper.setUp()
        self.addCleanup(paper.doCleanups)
        with PersonalProjectStore.create(paper.work, project_id=paper.project.project_id) as store:
            store.save(paper.project, preview=paper.preview)
            app = self.app = fixture.project_workspace(paper.project)
            app.recovery = fixture.PersonalProjectRecovery(store, app, paper.project)
            app.select('C')
            plan = self.plan()
            app.select('T')
            app.collapsed.add('T')
            t = self.terminal(plan)
            before = store.load().payload
            open_proposal_review(t, plan.id)
            frame = self.paint(t, 80, 24)
            self.assertNotIn('C', frame.graph_hits)
            self.assertNotIn(plan.id, frame.proposal_hits)
            self.assertIn('tests → C1', frame.plain())
            y, x, *_ = next(hit for hit in frame.card_actions if hit[-1] == 'show-plan-claim')
            t.key(PrimaryClick(x, y))
            frame = self.paint(t, 80, 24)
            self.assertIn('Claim to test', frame.plain())
            self.assertIn(plan.client, frame.plain())
            self.assertIn('T', app.collapsed)
            self.assertEqual(before, store.load().payload)

    def open(self, w=160, h=48):
        from claimbranch.application.native_graph_proposals import open_proposal_review

        plan = self.plan()
        t = self.terminal(plan)
        self.paint(t, w, h)
        open_proposal_review(t, plan.id)
        return t, plan, self.paint(t, w, h)

    def test_add_button_saves_exact_edits_with_lineage_without_other_screen(self):
        from claimbranch.application.tui_input import PrimaryClick

        t, plan, frame = self.open()
        self.assertIn('Add to graph', frame.plain())
        for value in ['+', 'enter', ('paste', '한글')]:
            t.key(value)
        self.assertNotIn(plan.id, self.app.nodes)
        f = self.paint(t, 160, 48)
        self.assertIn('AI original', f.plain())
        yy, xx, *_ = next(row for row in f.card_actions if row[-1] == 'add-plan')
        t.key(PrimaryClick(xx, yy))
        self.assertIsNone(t.modal, self.app.message)
        self.assertEqual(plan.id, self.app.selected_id)
        self.assertIn('+\n한글', self.app.nodes[plan.id]['content']['objective'])
        self.assertEqual(1, len(self.store.load().work.history.native_plans))

    def test_draft_shortcut_and_discard(self):
        t, plan, _ = self.open()
        t.modal_key('discard-plan')
        self.assertIn('Discard proposal', self.paint(t, 160, 48).plain())
        t.key('escape')
        self.assertIn(plan.id, t.native_plans)
        t.key('keep')
        self.assertIsNone(t.modal)
        self.assertNotIn(plan.id, self.app.nodes)
        self.assertIn(plan.id, self.app.paper.candidates(*plan.owner).records)

    def test_tab_toolbar_and_typing_do_not_record_accidentally(self):
        t, plan, _ = self.open()
        t.key('backtab')
        t.key('right')
        self.paint(t, 160, 48)
        t.key('enter')
        self.assertIsNone(t.modal)
        self.assertEqual(self.app.selected_id, plan.id)

    def test_long_plan_checks_reading_resize_and_current_content(self):
        t, plan, _ = self.open()
        t.key(('paste', ' changed ' * 55))
        t.modal_key('add-plan')
        self.assertIn(plan.id, t.native_plans)
        f = self.paint(t, 80, 24)
        self.assertFalse(any(a[-1] == 'add-plan' for a in f.card_actions))
        for _ in range(20):
            if t.document.card.offset == 0:
                break
            t.key('page-up')
            self.paint(t, 80, 24)
        for _ in range(20):
            if t.document.plan_actions.ready:
                break
            t.key('page-down')
            self.paint(t, 80, 24)
        self.assertTrue(t.document.plan_actions.ready)
        t.screen.getmaxyx.return_value = (38, 144)
        t.modal_key('add-plan')
        self.assertIn(plan.id, t.native_plans)
        self.assertFalse(self.app.paper.candidates(*plan.owner).records)

    def test_menu_cannot_complete_review_underneath_it(self):
        t, plan, _ = self.open()
        t.key('enter')
        t.key('/')
        frame = self.paint(t, 160, 48)
        self.assertIn('/ Format', frame.plain())
        self.assertFalse(t.document.plan_actions.ready)
        self.assertFalse(frame.card_actions)
        t.key('escape')
        t.modal_key('add-plan')
        self.assertIn(plan.id, t.native_plans)
        self.paint(t, 160, 48)
        self.assertTrue(t.document.plan_actions.ready)

    def test_session_replacement_does_not_save_a_different_plan(self):
        t, plan, _ = self.open()
        t.native_plans[plan.id] = replace(plan, client='Codex')
        t.modal_key('add-plan')
        self.assertNotIn(plan.id, self.app.nodes)
        self.assertFalse(self.app.paper.candidates(*plan.owner).records)

    def test_discard_with_keyboard_requires_explicit_confirmation(self):
        t, plan, _ = self.open()
        for event in ('backtab', 'left', 'enter', 'escape'):
            t.key(event)
        self.assertIn(plan.id, t.native_plans)
        for event in ('backtab', 'left', 'enter'):
            t.key(event)
        self.paint(t, 160, 48)
        t.key('d')
        self.assertNotIn(plan.id, t.native_plans)
        self.assertIsNone(t.modal)
        self.assertNotIn(plan.id, self.app.nodes)

    def fail_write(self, index, *, lost):
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.tui_work_recovery import WorkReopenRequired

        sibling = fixture.PersonalResearchTests.saved_plan(self, token='b').amendment['id']
        t, plan, _ = self.open()
        pending = self.plan('c')
        t.native_plans[pending.id] = pending
        before = self.store.load().payload
        actual = self.store.save
        calls = 0

        def write(project):
            nonlocal calls
            calls += 1
            if calls == index:
                if lost:
                    actual(project)
                raise OSError('lost response' if lost else 'disk full')
            actual(project)

        with patch.object(self.store, 'save', side_effect=write):
            t.modal_key('add-plan')
        self.assertEqual(index, calls)
        self.assertEqual(t.native_plans[pending.id], pending)
        if not lost and index == 1:
            self.assertEqual(self.store.load().payload, before)
            self.assertEqual(t.modal, 'draft-document')
            self.assertIn(plan.id, t.native_plans)
            self.assertIn('disk full', t.document.card_notice)
            return
        if lost:
            self.app.keep_note('Do not overwrite the checkpoint')
            with self.assertRaises(WorkReopenRequired):
                self.app.recovery.save(self.app)
        else:
            self.assertIn('Drafts only', self.app.message)
        self.store.close()
        with PersonalProjectStore(self.directory) as store:
            reopened = fixture.project_workspace(store.load())
            self.assertIn(sibling, reopened.paper.candidates(*plan.owner).record_ids)
            recorded = index == 2 and lost
            self.assertEqual(recorded, plan.id in reopened.paper.history.native_plans)
            self.assertEqual(not recorded, plan.id in reopened.paper.candidates(*plan.owner).record_ids)

    def test_failure_before_draft(self):
        self.fail_write(1, lost=False)

    def test_failure_after_draft(self):
        self.fail_write(1, lost=True)

    def test_failure_before_recording(self):
        self.fail_write(2, lost=False)

    def test_failure_after_recording(self):
        self.fail_write(2, lost=True)

    def test_add_after_moving_focus_keeps_original_target_and_sibling(self):
        from claimbranch.application.native_graph_proposals import open_proposal_review

        plan, pending = self.plan(), self.plan('b')
        t = self.terminal(plan, pending)
        t.native_plan_edits[pending.id] = pending.amendment
        t.native_plan_edits[pending.id]['body']['objective'] = ''
        self.app.select(next(k for k in self.app.nodes if k != plan.owner[2]))
        open_proposal_review(t, plan.id)
        self.paint(t, 160, 48)
        t.modal_key('add-plan')
        self.assertEqual(self.app.selected_id, plan.id, self.app.message)
        self.assertEqual(self.app.nodes[plan.id]['content']['claim_id'], plan.owner[2])
        self.assertEqual(t.native_plans, {pending.id: pending})
        self.assertEqual(t.native_plan_edits[pending.id]['body']['objective'], '')
        self.assertFalse(open_proposal_review(t, plan.id))
        self.assertEqual(list(self.store.load().work.history.native_plans), [plan.id])
        self.assertEqual((self.paper / 'paper.tex').read_bytes(), self.source)


def run_example():
    """Seed an inbox in a PTY child. No provider, CLI child or product test switch."""
    from claimbranch.application import tui

    case = InlinePlanTests()
    case.setUp()
    try:
        plan = case.plan()
        init = tui.Terminal.__init__

        def seeded(terminal, *args):
            init(terminal, *args)
            terminal.native_plans = {plan.id: plan}

        with patch.object(tui.Terminal, '__init__', seeded):
            return tui.run_terminal(case.app.paper.history, workspace=case.app)
    finally:
        case.doCleanups()
