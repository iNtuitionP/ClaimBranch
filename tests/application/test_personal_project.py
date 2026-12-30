"""Own-project personal persistence, with no native key or protected authority."""
from contextlib import redirect_stdout, redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from claimbranch.application.cli import main
from claimbranch.application.paper_work_store import PaperWork, WorkReopenRequired
from claimbranch.application.project_work import preview_association
from claimbranch.application.tui import render_snapshot
from claimbranch.application.tui_project import prepare_project, project_workspace
from claimbranch.core.canonical import ContractError, decode


class PersonalProjectTests(unittest.TestCase):
    def test_paper_profile_can_reopen_and_restore_native_plan_origin(self):
        from claimbranch.application.paper_profile_project import new_paper_project
        self.project = new_paper_project(self.preview, 'my-study', 'Paper profile',
                                         'The rubric misses qualitative change.', 'How should we test it?')
        self.assert_native_plan_round_trip()

    def test_clicked_experiment_proposal_edits_and_saves_without_opening_actions(self):
        self.clicked_plan(edit=True)

    def test_clicked_experiment_proposal_saves_directly_without_opening_actions(self):
        self.clicked_plan(edit=False)

    def test_review_and_add_selected_plan_requires_decision_and_explicit_record(self):
        self.clicked_plan(edit=False, review=True)

    def test_add_plan_button_keeps_paper_writing_and_does_not_decide(self):
        from claimbranch.application.paper_profile_project import new_paper_project
        self.project = new_paper_project(self.preview, 'my-study', 'Paper profile',
                                         'The rubric misses qualitative change.', 'How should we test it?')
        self.project = self.project.with_writing_card(decode(self.project.work.history.seed)['anchor_id'],
            title='Keep this',description='',markdown='My private paragraph')
        self.clicked_plan(edit=True, add=True)

    def clicked_plan(self, *, edit, review=False, add=False):
        from claimbranch.application.tui import Frame
        from unittest.mock import Mock
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Terminal
        from claimbranch.application.tui_input import PrimaryClick
        from claimbranch.application.tui_llm_terminal import LiveTerminal

        self.save_initial()
        with self.store() as store:
            project = store.load()
            app = project_workspace(project)
            app.recovery = PersonalProjectRecovery(store, app, project)
            screen = Mock()
            screen.getmaxyx.return_value = (52, 187)
            with patch.object(Terminal, 'setup_styles'):
                terminal = Terminal(screen, app, Mock())
            terminal.styles = {}
            live = LiveTerminal(terminal)
            self.addCleanup(live.close)
            token = live.client_request(dict(action='begin', key=live.picker_key, client='Claude Code'))['key']
            citation = live.client_request(dict(action='cite', key=token))
            plan = dict(objective='Repeat trial', conditions='Fixed model',
                        metric=dict(name='Preference', unit='fraction', definition='Blind vote', comparison='Baseline'))
            receipt = live.client_request(dict(action='propose-plan', key=token, schema='claimbranch.native-plan/v1',
                                               turn_id=citation['edit_turn'], plan=plan))
            proposal = terminal.native_plans[receipt['proposal_id']]
            def press(event):
                if event == 'keep':
                    screen.get_wch.return_value = '\x13'
                    event = terminal.read()
                    self.assertEqual('keep', event)
                self.assertIsNone(terminal.key(event))
                if event in ('keep', 'escape'):
                    self.assertTrue(terminal.checkpoint())
                terminal.paint()
            with patch('os.get_terminal_size', side_effect=OSError):
                terminal.paint()
                x, y, *_ = terminal._paint_proposal_hits[proposal.id]
                press(PrimaryClick(x, y))
                self.assertEqual('draft-document', terminal.modal)
                if edit:
                    for event in (*'dseq;', 'enter', ('paste', ' 한글')):
                        press(event)
                    # An idle checkpoint must not treat an unsaved CLI proposal
                    # as an ordinary unfinished candidate for the last owner.
                    for owner in (None, proposal.owner):
                        terminal._candidates_ui.owner_key = owner
                        self.assertTrue(terminal.checkpoint())
                        self.assertTrue(app.uncheckpointed_editor)
                        self.assertNotIn('한글'.encode(), store.load().payload)
                    press('escape')
                    self.assertIsNone(terminal.modal)
                    press(PrimaryClick(x, y))
                    press('d')
                    self.assertTrue(terminal.buffers[0].text.endswith('dseq;\n 한글d'))
                    press('ctrl-g')
                    self.assertEqual('llm-review', terminal.modal)
                    comparison = terminal.draw_modal(Frame(120, 38)).plain()
                    self.assertIn('AI original · Objective', comparison)
                    self.assertIn('Your edit · Objective', comparison)
                    press('d')
                    self.assertIn('Discard', terminal.native_plan_notice)
                    press('escape')
                    self.assertIn(proposal.id, terminal.native_plans)
                    self.assertIn('한글', terminal.native_plan_edits[proposal.id]['body']['objective'])
                    press('e')
                    press('escape')
                    self.assertFalse(app.paper.candidates(*proposal.owner).records)
                else:
                    press('s')
                    self.assertEqual('draft-document', terminal.modal)
                    press('undo')
                    press('escape')
                    from claimbranch.application.native_graph_proposals import open_proposal_review
                    self.assertTrue(open_proposal_review(terminal))
                    self.assertEqual('draft-document', terminal.modal)
                    press('ctrl-g')
                press('keep' if edit else 's')
                self.assertEqual('candidate-list', terminal.modal)
                self.assertNotIn(proposal.id, terminal.native_plans)
                self.assertNotIn(proposal.id, terminal.native_plan_edits)
                if add:
                    screen.getmaxyx.return_value = (24, 80)
                    terminal.paint()
                    frame = terminal.draw_modal(Frame(80, 24))
                    self.assertIn('The rubric misses qualitative change.', frame.plain())
                    self.assertIn('Add plan', frame.plain())
                    hit = next(r for r in frame.card_actions if r[-1][0] == '+')
                    press(' ')
                    terminal.modal_key(hit[-1])
                    self.assertNotIn(proposal.id, app.nodes)
                    press(' ')
                    press(PrimaryClick(hit[1], hit[0]))
                    self.assertIsNone(terminal.modal, terminal._candidates_ui.notice)
                    self.assertEqual(app.selected_id, proposal.id)
                    self.assertIn('decision unchanged', app.message)
                    press('+')
                    saved = store.load()
                    self.assertIn(b'My private paragraph', saved.payload)
                    self.assertEqual(len(saved.work.history.native_plans), 1)
                    self.assertIsNone(saved.work.history.view('main')['judgment'])
                    reopened = project_workspace(saved)
                    self.assertIn('한글',reopened.nodes[proposal.id]['content']['objective'])
                    return
                if review:
                    def click(command):
                        hits = terminal._paint_card_actions[2]
                        hit = next((r for r in hits if r[-1] == command), None)
                        self.assertIsNotNone(hit, (command, hits, terminal.modal))
                        press(PrimaryClick(hit[1], hit[0]))
                    press('escape')
                    x, y, *_ = next(hit for hit in terminal._argument_hits if hit[-1][0] == 'drafts')
                    press(PrimaryClick(x, y))
                    self.assertEqual('candidate-list', terminal.modal)
                    click(' ')
                    press('a')
                    self.assertEqual('candidate-list', terminal.modal)
                    click(' ')
                    click('a')
                    self.assertEqual('personal-draft', terminal.modal, terminal._candidates_ui.notice)
                    self.assertIn('Repeat trial', terminal.draw_modal(Frame(80,24)).plain())
                    click('keep')
                    self.assertEqual('personal-draft', terminal.modal)
                    press(('paste', 'Repeat with fixed model'))
                    press('keep')
                    self.assertEqual(1, terminal._personal_ui.draft_field)
                    click('escape')
                    press('R')
                    self.assertEqual('Repeat with fixed model', terminal.buffers[0].text)
                    click(('draft-field', 1))
                    press(('paste', 'The comparison needs a baseline.'))
                    click('keep')
                    ui = terminal._personal_ui
                    self.assertEqual('personal-preview', terminal.modal, ui.notice)
                    click('escape')
                    self.assertEqual('personal-draft', terminal.modal)
                    press('keep')
                    self.assertEqual('personal-preview', terminal.modal, ui.notice)
                    press('enter')
                    self.assertEqual('personal-preview', terminal.modal)
                    if not ui.seen_end:
                        click('end')
                    click('2')
                    self.assertNotIn(proposal.id, app.nodes)
                    self.assertEqual('leave-for-later', ui.preview.display['explanation']['state'])
                    if not ui.seen_end:
                        click('end')
                    click('enter')
                    self.assertIsNone(terminal.modal, ui.notice)
                    self.assertEqual(proposal.id, app.selected_id)
                    self.assertEqual('experiment-plan', app.nodes[proposal.id]['kind'])
                    reopened = project_workspace(store.load())
                    self.assertIn(proposal.id, reopened.nodes)
                    self.assertTrue(ui.preview.display['ai_origin_retained'])
                    self.assertEqual(ui.preview.origin_record, reopened.paper._recorded_origins[-1])
                    self.assertFalse(any(hit[-1][0] == 'drafts' for hit in terminal._argument_hits))
                    return
                press('enter')
                doc = terminal.document
                self.assertEqual('objective', doc.fields[doc.field][0])
                for height, width in ((42,160), (24,80), (18,48)):
                    frame = terminal.draw_modal(Frame(width,height))
                    self.assertIn('AI DRAFT', frame.plain())
                    self.assertIsNotNone(frame.cursor)
                press(('paste', '한글'))
                self.assertTrue(doc.record['body']['objective'].endswith('한글'))
                press('undo')
                press('escape')
                press('g')
                editor = terminal._candidates_ui
                editor.graph.select(proposal.id)
                press('enter')
                self.assertEqual('draft-document', terminal.modal)
                press('d')
                self.assertTrue(editor.record['body']['objective'].endswith('d'))
                press('undo')
                press('escape')
                self.assertEqual('candidate-graph', terminal.modal)
                press('enter')
                press(('paste', ' revised'))
                press('keep')
                self.assertEqual('candidate-list', terminal.modal)
        with self.store() as store:
            saved = store.load()
            self.assertEqual(project.work.history.manifest(), saved.work.history.manifest())
            restored = project_workspace(saved).paper.candidates(*proposal.owner)
            self.assertEqual([proposal.id], list(restored.records))
            self.assertEqual('한글' in restored.records[proposal.id]['body']['objective'], edit)
            self.assertTrue(restored.origins[proposal.id].ai_influenced)
            self.assertTrue(restored.records[proposal.id]['body']['objective'].endswith(' revised'))
            self.assertIn(b'Repeat trial', restored.origins[proposal.id].payload)

    def test_linked_cli_plan_is_edited_and_saved_once_with_original_citation(self):
        self.assert_native_plan_round_trip()

    def assert_native_plan_round_trip(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Frame, Terminal
        from claimbranch.application.tui_candidates_ui import candidates_ui
        from claimbranch.application.tui_llm_terminal import LiveTerminal
        from claimbranch.application.native_graph_proposals import save_native_draft

        checkpoint = self.save_initial()
        before = checkpoint.read_bytes()
        with self.store() as store:
            project = store.load()
            app = project_workspace(project)
            app.recovery = PersonalProjectRecovery(store, app, project)
            terminal = Terminal.__new__(Terminal)
            terminal.app, terminal.screen = app, SimpleNamespace(getmaxyx=lambda: (34, 104))
            terminal.native_plan_edits = {}
            live = LiveTerminal(terminal)
            self.addCleanup(live.close)
            key = live.client_request({'action': 'begin', 'key': live.picker_key, 'client': 'Codex'})['key']
            citation = live.client_request({'action': 'cite', 'key': key})
            plan = {'objective': 'Blind rubric comparison', 'conditions': 'Fixed models',
                    'metric': {'name': 'Preference', 'unit': 'fraction', 'definition': 'Blind vote',
                               'comparison': 'Human vote versus rubric score'}}
            receipt = live.client_request(dict(action='propose-plan', key=key, schema='claimbranch.native-plan/v1',
                                               turn_id=citation['edit_turn'], plan=plan))
            proposal = terminal.native_plans[receipt['proposal_id']]
            terminal.native_plan_id, terminal.modal, terminal.save_scroll = proposal.id, 'llm-review', 0
            terminal.draw_modal(Frame(104, 34))
            with patch.object(type(proposal), 'current_target', return_value=('0' * 64, {'statement': 'Updated claim'})):
                with self.assertRaisesRegex(ContractError, 'target or draft changed'):
                    save_native_draft(terminal, proposal)
                self.assertIn('Updated claim', terminal.draw_modal(Frame(104, 34)).plain())
            terminal.draw_modal(Frame(104, 34))
            terminal.modal_key('e')
            editor = candidates_ui(terminal)
            self.assertEqual('draft-document', terminal.modal)
            terminal.modal_key(('paste', ' / 사람 평가 추가'))
            terminal.modal_key('keep')
            edited = terminal.native_plan_edits[proposal.id]
            self.assertIn('사람 평가 추가', edited['body']['objective'])
            with self.assertRaisesRegex(ContractError, 'Compare the current preview'):
                save_native_draft(terminal, proposal)
            terminal.draw_modal(Frame(104, 34))
            with patch.object(store, '_sync', side_effect=OSError('before replacement')):
                terminal.modal_key('s')
            self.assertIn('prior checkpoint retained', terminal.native_plan_notice)
            self.assertEqual(before, checkpoint.read_bytes())
            work = app.paper.candidates(*proposal.owner)
            self.assertEqual({}, work.records)
            terminal.draw_modal(Frame(104, 34))
            real_sync = store._sync
            def uncertain(directory_or_file):
                if directory_or_file == store._dir:
                    raise OSError('after replacement')
                real_sync(directory_or_file)
            with patch.object(store, '_sync', side_effect=uncertain):
                terminal.modal_key('s')
            self.assertIn('close and reopen', terminal.native_plan_notice)
            self.assertNotEqual(before, checkpoint.read_bytes())
            self.assertEqual({}, work.records)
            uncertain_result = checkpoint.read_bytes()
            with self.assertRaises(WorkReopenRequired):
                app.recovery.save(app)
            self.assertEqual(uncertain_result, checkpoint.read_bytes())
        with self.store() as store:
            saved = store.load()
            reopened = project_workspace(saved)
            reopened.recovery = PersonalProjectRecovery(store, reopened, saved)
            self.assertEqual(project.work.history.manifest(), saved.work.history.manifest())
            work = reopened.paper.candidates(*proposal.owner)
            self.assertEqual({proposal.id: edited}, work.records)
            self.assertTrue(work.origins[proposal.id].ai_influenced)
            draft_graph = work.project()
            self.assertTrue(any(row['source_id'] == proposal.id and row['target_id'] == citation['id']
                                and row['type'] == 'tests' for row in draft_graph['graph']['relations']))
            work.save_new_native_draft(work.origins[proposal.id], lambda: self.fail('Duplicate draft written'))
            terminal.app = reopened
            terminal.native_plan_notice = ''
            terminal.draw_modal(Frame(104, 34))
            terminal.modal_key('s')
            self.assertEqual('candidate-list', terminal.modal)
            self.assertNotIn(proposal.id, terminal.native_plans)
            editor.key('h')
            readback = terminal.draw_modal(Frame(104, 34)).plain()
            self.assertIn('Blind rubric comparison', readback)
            self.assertIn(citation['id'], readback)
            restored_dir = self.root / 'recovered'
            restored_dir.mkdir(mode=0o700)
            replica = store.restore_backup(store.backup(), restored_dir)
            self.assertEqual(saved.payload, replica.payload)
            from claimbranch.core.canonical import digest
            snapshot = decode(saved.work.payload)['workspace']
            revisions = snapshot['proposals']['origins'][0]['lineages'][0]['revisions']
            native = revisions[0]['native_origin']
            native['citation']['fields']['statement'] = 'A substituted claim'
            native['citation_digest'] = digest(native['citation'])
            revisions[1]['parent_digest'] = digest(revisions[0])
            with self.assertRaisesRegex(ContractError, 'citation differs from its replayed'):
                PaperWork.create(saved.work.history, workspace=snapshot)
            work.remove(proposal.id)
            reopened.recovery.save(reopened)
            self.assertFalse(project_workspace(store.load()).paper.candidates(*proposal.owner).records)
        self.assertEqual(self.source, (self.paper / 'paper.tex').read_bytes())

    def test_explicit_provider_attaches_on_init_and_open_without_saving_configuration(self):
        from claimbranch.application.provider_profile import ProviderProfile, ProviderProfileStore
        from claimbranch.application.tui_proposals import available
        config=self.root/'llm'; config.mkdir(mode=0o700)
        with ProviderProfileStore(config) as store:
            store.write(ProviderProfile.create(api='openai-chat',endpoint='https://llm.example/v1/chat/completions',
                model='my/personal-model',credential_env='MY_PERSONAL_KEY').payload)
        connections=[]
        def inspect(history, *, workspace):
            connections.append(workspace.provider_connection)
            self.assertTrue(available(workspace)); self.assertFalse(workspace.paper.ai_available)
            workspace.keep_draft('내 판단','내 이유'); workspace.recovery.save(workspace)
            return 0
        with redirect_stdout(io.StringIO()) as out, patch('sys.stdin.isatty',return_value=True), \
             patch('sys.stdout.isatty',return_value=True), patch.dict(os.environ,{'TERM':'xterm-256color'}), \
             patch('builtins.input',side_effect=['', 'create']), patch('socket.socket',side_effect=AssertionError('no network')), \
             patch('claimbranch.application.tui.run_terminal',side_effect=inspect):
            self.assertEqual(0,main(self.arguments()+['--provider-directory',str(config)]))
            self.assertIn('my/personal-model', out.getvalue())
            self.assertIn('Provider configured, no request sent', out.getvalue())
            self.assertNotIn('AI off', out.getvalue())
            self.assertEqual([], list(self.directory.iterdir()))
            self.assertEqual(0,main(self.arguments()+['--provider-directory',str(config)]))
            self.assertEqual(0,main(['project','open','--directory',str(self.directory),'--provider-directory',str(config)]))
        self.assertTrue(all(not c.enabled and c.store._dir is None for c in connections))
        with self.store() as store: saved=store.load()
        self.assertNotIn(b'MY_PERSONAL_KEY',saved.payload); self.assertNotIn(b'my/personal-model',saved.payload)
        reopened=project_workspace(saved); self.assertFalse(available(reopened))
        self.assertEqual('내 판단',reopened.draft()['text'])

    def test_bad_provider_prevents_project_creation_and_dry_run_never_creates_state(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(1,main(self.arguments()+['--provider-directory',str(self.root/'missing'),'--dry-run']))
        self.assertEqual([],list(self.directory.iterdir()))
        from claimbranch.application.provider_profile import ProviderProfile, ProviderProfileStore
        config=self.root/'llm'; config.mkdir(mode=0o700)
        with ProviderProfileStore(config) as store:
            store.write(ProviderProfile.create(api='anthropic-messages',endpoint='https://llm.example/v1/messages',model='mine').payload)
        with redirect_stdout(io.StringIO()) as out, patch('socket.socket',side_effect=AssertionError('no network')):
            self.assertEqual(0,main(self.arguments()+['--provider-directory',str(config),'--dry-run']))
        self.assertFalse(__import__('json').loads(out.getvalue())['personal_llm']['dispatch_available'])
        self.assertEqual([],list(self.directory.iterdir()))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.paper, self.directory = self.root / 'paper', self.root / 'personal'
        self.paper.mkdir(); self.directory.mkdir(mode=0o700)
        subprocess.run(['git', 'init', '-q', str(self.paper)], check=True)
        self.source = b'% claimbranch:start id=anchor\nUnfinished.\n% claimbranch:end id=anchor\n'
        (self.paper / 'paper.tex').write_bytes(self.source)
        self.preview = preview_association(self.paper, 'paper.tex', 'anchor', self.directory)
        self.project = prepare_project(self.preview, project_id='my-study', title='My study',
            thesis='훈련 조건에 따라 결과가 달라진다.', question='어떤 조건에서 재현될까?')

    def store(self, *, create=False, project_id=None):
        from claimbranch.application.personal_project import PersonalProjectStore
        return (PersonalProjectStore.create(self.directory, project_id='my-study') if create else
                PersonalProjectStore(self.directory, project_id=project_id))

    def save_initial(self):
        with self.store(create=True) as store:
            store.save(self.project, preview=self.preview)
        return self.directory / 'personal.cbp'

    def test_creation_only_archive_refusal_ends_after_first_successful_save(self):
        from claimbranch.application.tui_work_recovery import snapshot_value
        with self.store(create=True) as store:
            store.save(self.project,preview=self.preview)
            # A later unrelated archive file cannot turn ordinary saves into
            # another project-creation attempt. Public archive still refuses here.
            archive=self.directory/'project.json'; archive.write_bytes(b'unrelated export')
            archive.chmod(0o600)
            app=project_workspace(store.load()); app.keep_note('Later writing survives')
            updated=self.project.with_work(PaperWork.create(app.paper.history,workspace=snapshot_value(app)))
            store.save(updated)
            self.assertEqual('Later writing survives',project_workspace(store.load()).note())

    def arguments(self):
        return ['project', 'init', '--directory', str(self.directory),
                '--paper-root', str(self.paper), '--manuscript', 'paper.tex',
                '--project-id', 'my-study', '--title', 'My study',
                '--thesis', '훈련 조건에 따라 결과가 달라진다.', '--question', '어떤 조건에서 재현될까?']

    def test_public_preview_requires_no_key_or_terminal_and_writes_nothing(self):
        with patch('claimbranch.application.work_cipher.MacWorkCipher') as native, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(0, main(self.arguments() + ['--dry-run']))
        native.assert_not_called()
        value = __import__('json').loads(out.getvalue())
        self.assertEqual('personal-project-preview', value['kind'])
        self.assertEqual('off', value['ai'])
        self.assertEqual(0, value['new_evidence'])
        self.assertFalse(value['authorization_verified'])
        self.assertEqual([], list(self.directory.iterdir()))
        self.assertEqual(self.source, (self.paper / 'paper.tex').read_bytes())

    def test_paper_init_reviews_both_paths_and_question_at_confirmation(self):
        from claimbranch.application.tui_model import cell_width
        manuscript = self.paper / 'paper.tex'
        source = b'\\section{Results}\\label{sec:results}\nMeasurements.\n'
        manuscript.write_bytes(source)
        args = self.arguments() + ['--profile', 'paper', '--label', 'sec:results']
        reviews = []
        def inspect(prompt):
            reviews.append(out.getvalue() + prompt)
            out.seek(0)
            out.truncate()
            return ' Details ' if len(reviews) == 1 else ''

        with redirect_stdout(io.StringIO()) as out, patch('sys.stdin.isatty', return_value=True), \
             patch('sys.stdout.isatty', return_value=True), patch.dict(os.environ, TERM='xterm'), \
             patch('builtins.input', side_effect=inspect):
            self.assertEqual(0, main(args))
        first, details = reviews
        self.assertTrue(details.endswith(first))
        for value in ('My study', '훈련 조건에 따라 결과가 달라진다.', '어떤 조건에서 재현될까?',
                      'sec:results', 'anchor', str(self.paper), 'paper.tex', str(self.directory),
                      'read-only', 'unencrypted', 'AI off', 'details', 'create', 'cancel'):
            self.assertIn(value, first)
        self.assertNotIn('"history-bytes"', first)
        self.assertIn('"history-bytes"', details)
        self.assertLessEqual(sum(1 + cell_width(line) // 80 for line in first.splitlines()), 22)
        self.assertEqual([], list(self.directory.iterdir()))
        self.assertEqual(source, manuscript.read_bytes())

    def test_long_thesis_is_complete_and_source_changed_during_review_is_refused(self):
        args = self.arguments()
        thesis = 'Measured only. ' * 30 + 'Scope ends here.'
        args[args.index('--thesis') + 1] = thesis
        manuscript = self.paper / 'paper.tex'
        changed = self.source.replace(b'Unfinished', b'New text')

        def confirm(prompt):
            self.assertIn(thesis, out.getvalue())
            manuscript.write_bytes(changed)
            return 'create'

        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()), \
             patch('sys.stdin.isatty', return_value=True), patch('sys.stdout.isatty', return_value=True), \
             patch.dict(os.environ, TERM='xterm'), patch('builtins.input', side_effect=confirm):
            self.assertEqual(1, main(args))
        self.assertEqual([], list(self.directory.iterdir()))
        self.assertEqual(changed, manuscript.read_bytes())

    def test_cancel_creates_no_project_or_key(self):
        with redirect_stdout(io.StringIO()), patch('sys.stdin.isatty', return_value=True), \
             patch('sys.stdout.isatty', return_value=True), patch.dict(os.environ, {'TERM': 'xterm-256color'}), \
             patch('builtins.input', return_value=''), patch('claimbranch.application.work_cipher.MacWorkCipher') as native:
            self.assertEqual(0, main(self.arguments()))
        native.assert_not_called()
        self.assertEqual([], list(self.directory.iterdir()))

    def test_review_escapes_controls_preserves_path_and_requires_exact_create(self):
        args = self.arguments()
        args[args.index('--thesis') + 1] = 'Test $\\alpha$\n\x1b[31m\u202eEnd'
        destination = self.root / 'cafe\u0301'
        destination.mkdir(mode=0o700)
        args[args.index('--directory') + 1] = str(destination)
        with redirect_stdout(io.StringIO()) as out, patch('sys.stdin.isatty', return_value=True), \
             patch('sys.stdout.isatty', return_value=True), patch.dict(os.environ, TERM='xterm'), \
             patch('builtins.input', return_value='create '):
            self.assertEqual(0, main(args))
        self.assertIn(str(destination), out.getvalue())
        self.assertIn(r'Test $\\alpha$\n\x1b[31m\u202eEnd', out.getvalue())
        self.assertIn('one backslash', out.getvalue())
        self.assertEqual([], list(destination.iterdir()))

    def test_public_create_and_open_keep_writing_without_native_code(self):
        created_history = []
        def write(history, *, workspace):
            created_history.append(history.manifest())
            workspace.keep_note('직접 쓴 연구 노트')
            workspace.recovery.save(workspace, ('edit', ['미완성 판단', '근거는 확인 중']))
            self.assertIn('PERSONAL', render_snapshot(workspace))
            self.assertNotIn('SYNTHETIC', render_snapshot(workspace))
            return 0
        with redirect_stdout(io.StringIO()), patch('sys.stdin.isatty', return_value=True), \
             patch('sys.stdout.isatty', return_value=True), patch.dict(os.environ, {'TERM': 'xterm-256color'}), \
             patch('builtins.input', side_effect=['details', 'create']), patch('claimbranch.application.work_cipher.MacWorkCipher') as native, \
             patch('claimbranch.application.tui.run_terminal', side_effect=write):
            self.assertEqual(0, main(self.arguments()))
        native.assert_not_called()
        with self.store() as store:
            saved = store.load()
        app = project_workspace(saved)
        self.assertEqual('직접 쓴 연구 노트', app.note())
        self.assertEqual(['미완성 판단', '근거는 확인 중'], app.unfinished[(*app.work_key(), 'edit')])
        self.assertEqual(created_history[0], saved.work.history.manifest())
        self.assertFalse(app.paper.ai_available)
        def inspect(history, *, workspace):
            self.assertEqual('직접 쓴 연구 노트', workspace.note())
            self.assertIn('PERSONAL', render_snapshot(workspace, 80, 24))
            self.assertNotIn('encrypted', render_snapshot(workspace))
            return 0
        with redirect_stdout(io.StringIO()), patch('sys.stdin.isatty', return_value=True), \
             patch('sys.stdout.isatty', return_value=True), patch.dict(os.environ, {'TERM': 'xterm-256color'}), \
             patch('claimbranch.application.tui.run_terminal', side_effect=inspect):
            self.assertEqual(0, main(['project', 'open', '--directory', str(self.directory)]))
        self.assertEqual(self.source, (self.paper / 'paper.tex').read_bytes())

    def test_fresh_process_retains_context_writing_and_no_authority(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        with self.store(create=True) as store:
            store.save(self.project, preview=self.preview)
            app = project_workspace(self.project)
            app.recovery = PersonalProjectRecovery(store, app, self.project)
            app.keep_note('독립 프로세스에서 읽을 노트')
            app.recovery.save(app, ('edit', ['아직 끝나지 않은 판단', '']))
        code = '''import json,sys
from claimbranch.application.personal_project import PersonalProjectStore
from claimbranch.application.tui_project import project_workspace
from claimbranch.core.canonical import decode
with PersonalProjectStore(sys.argv[1]) as store:
    project=store.load(); app=project_workspace(project)
    print(json.dumps({'note':app.note(),'text':app.unfinished[(*app.work_key(),'edit')],
        'project':project.project_id,'authority':decode(project.payload)['authority'],
        'authorization':decode(project.payload)['authorization_verified'],'ai':app.paper.ai_available},ensure_ascii=False))
'''
        result = subprocess.run([sys.executable, '-B', '-c', code, str(self.directory)],
            check=True, capture_output=True, text=True)
        value = __import__('json').loads(result.stdout)
        self.assertEqual('독립 프로세스에서 읽을 노트', value['note'])
        self.assertEqual(['아직 끝나지 않은 판단', ''], value['text'])
        self.assertEqual('my-study', value['project'])
        self.assertEqual('unaccepted-work', value['authority'])
        self.assertFalse(value['authorization']); self.assertFalse(value['ai'])

    def test_corrupt_newer_wrong_project_and_missing_files_never_replace_history(self):
        path = self.save_initial(); original = path.read_bytes()
        for raw in (b'corrupt', original[:5] + b'\x02' + original[6:]):
            path.write_bytes(raw)
            with self.assertRaises(ContractError):
                with self.store() as store: store.load()
            self.assertEqual(raw, path.read_bytes())
        path.write_bytes(original)
        with self.assertRaises(ContractError):
            with self.store(project_id='other-project') as store: store.load()
        self.assertEqual(original, path.read_bytes())
        path.unlink()
        with self.assertRaises(ContractError):
            with self.store(): pass
        self.assertFalse(path.exists())

    def test_competing_open_and_external_changes_preserve_saved_and_live_work(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        path = self.save_initial()
        with self.store() as store:
            saved = store.load(); app = project_workspace(saved)
            app.recovery = PersonalProjectRecovery(store, app, saved)
            with self.assertRaises(ContractError):
                with self.store(): pass
            app.keep_note('새 글은 메모리에 남는다')
            path.write_bytes(b'external change')
            with self.assertRaises(WorkReopenRequired): app.recovery.save(app)
            with self.assertRaises(WorkReopenRequired): app.recovery.save(app)
            self.assertEqual('새 글은 메모리에 남는다', app.note())
            self.assertEqual(b'external change', path.read_bytes())

    def test_failed_replace_and_uncertain_flush_do_not_report_success(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        path = self.save_initial(); original = path.read_bytes()
        with self.store() as store:
            saved = store.load(); app = project_workspace(saved)
            app.recovery = PersonalProjectRecovery(store, app, saved)
            app.keep_note('살려야 할 글')
            with patch('claimbranch.application.paper_work_store.os.replace', side_effect=OSError('disk full')):
                with self.assertRaises(ContractError): app.recovery.save(app)
            self.assertEqual(original, path.read_bytes())
            self.assertEqual('살려야 할 글', app.note())
            sync = store._sync
            def fail_after_replace(descriptor):
                if descriptor == store._dir: raise OSError('directory sync failed')
                return sync(descriptor)
            with patch.object(store, '_sync', side_effect=fail_after_replace):
                with self.assertRaises(WorkReopenRequired): app.recovery.save(app)
            with self.assertRaises(WorkReopenRequired): app.recovery.save(app)
        with self.store() as reopened:
            self.assertEqual('살려야 할 글', project_workspace(reopened.load()).note())

    def test_encrypted_workspace_and_linked_or_public_file_are_not_adopted(self):
        legacy = self.directory / 'work.cbw'; legacy.write_bytes(b'CBWD\x00\x01owned legacy work')
        legacy.chmod(0o600)
        with self.assertRaises(ContractError):
            with self.store(create=True): pass
        self.assertEqual({'work.cbw'}, {p.name for p in self.directory.iterdir()})
        legacy.unlink()
        path = self.save_initial(); original = path.read_bytes()
        path.chmod(0o644)
        with self.assertRaises(ContractError):
            with self.store() as store: store.load()
        path.chmod(0o600); path.unlink()
        target = self.root / 'target'; target.write_bytes(original); target.chmod(0o600)
        path.symlink_to(target)
        with self.assertRaises(ContractError):
            with self.store() as store: store.load()
        self.assertEqual(original, target.read_bytes())

    def test_native_checkpoint_namespace_cannot_strand_personal_work(self):
        from claimbranch.application.paper_work_store import PaperWorkStore
        path = self.save_initial(); original = path.read_bytes()
        store = PaperWorkStore.__new__(PaperWorkStore)
        store._configure(self.directory, codec=SimpleNamespace(), project_id='my-study')
        with self.assertRaisesRegex(ContractError, 'personal'):
            with store: pass
        self.assertEqual(original, path.read_bytes())
        self.assertFalse((self.directory / 'work.cbw').exists())

    def test_uncertain_public_create_does_not_claim_files_retained(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err, \
             patch('sys.stdin.isatty', return_value=True), patch('sys.stdout.isatty', return_value=True), \
             patch.dict(os.environ, {'TERM': 'xterm-256color'}), patch('builtins.input', return_value='create'), \
             patch.object(PersonalProjectStore, 'save', side_effect=WorkReopenRequired('save outcome uncertain')):
            self.assertEqual(1, main(self.arguments()))
        self.assertIn('not confirmed', err.getvalue())
        self.assertNotIn('Original files retained', err.getvalue())

    def test_wrong_storage_mode_names_its_reason_without_claiming_a_save_attempt(self):
        legacy = self.directory / 'work.cbw'
        legacy.write_bytes(b'legacy checkpoint'); legacy.chmod(0o600)
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err, \
             patch('sys.stdin.isatty', return_value=True), patch('sys.stdout.isatty', return_value=True), \
             patch.dict(os.environ, {'TERM': 'xterm-256color'}), patch('builtins.input', return_value='create'):
            self.assertEqual(1, main(self.arguments()))
        self.assertIn('separate destination', err.getvalue())
        self.assertNotIn('Saving is not confirmed', err.getvalue())
        self.assertEqual({'work.cbw'}, {p.name for p in self.directory.iterdir()})

    def test_personal_ui_retention_does_not_rewrite_scientific_or_user_text(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui import Terminal, Frame
        from claimbranch.application.tui_intake_ui import intake_ui
        app = project_workspace(self.project)
        # This is a copy/rendering test; the stub owns no filesystem sidecar.
        with patch('claimbranch.application.tui_view_state.load',return_value=None):
            app.recovery = PersonalProjectRecovery(SimpleNamespace(), app, self.project)
        app.keep_note('encrypted samples are a scientific condition')
        terminal = Terminal.__new__(Terminal)
        terminal.app, terminal.modal, terminal.buffers = app, None, []
        terminal.screen = SimpleNamespace(getmaxyx=lambda: (24, 80))
        intake_ui(terminal).enter('new')
        text = intake_ui(terminal).draw(Frame(80, 24)).plain()
        self.assertIn('Personal draft', text)
        self.assertIn('local recovery', text)
        self.assertNotIn('encrypted recovery', text)
        terminal.modal = 'help'; terminal.help_scroll = 0
        text = terminal.draw_modal(Frame(132, 38)).plain()
        self.assertIn('Shortcuts', text)
        terminal.modal_key('tab')
        text = terminal.draw_modal(Frame(132, 38)).plain()
        self.assertIn('PERSONAL WRITING', text)
        terminal.modal_key('enter')
        text = terminal.draw_modal(Frame(132, 38)).plain()
        self.assertIn('no application encryption', text)
        self.assertEqual('encrypted samples are a scientific condition', app.note())

    def test_changed_missing_source_preserves_prior_context_and_writing(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        with self.store(create=True) as store:
            store.save(self.project, preview=self.preview)
            app = project_workspace(self.project)
            app.recovery = PersonalProjectRecovery(store, app, self.project)
            app.keep_note('원래 관찰을 다시 확인해야 한다')
            app.recovery.save(app)
        source = self.paper / 'paper.tex'
        for raw, status in ((self.source + b'% edit\n', 'source-changed-reconciliation-required'),
                            (None, 'unavailable-or-unsupported')):
            if raw is None: source.unlink()
            else: source.write_bytes(raw)
            with self.store() as store:
                saved = store.load(); app = project_workspace(saved)
                self.assertEqual(status, app.project_source_status)
                self.assertEqual('원래 관찰을 다시 확인해야 한다', app.note())
                self.assertEqual(decode(self.project.payload)['associations'], decode(saved.payload)['associations'])


class ExternalProposalCommandTests(unittest.TestCase):
    from tests.application.test_personal_research import PersonalResearchTests as _fixture
    setUp = _fixture.setUp

    def test_private_import_preview_cancel_save_and_backup_restore(self):
        from claimbranch.core.canonical import canonical_bytes
        from claimbranch.application.personal_project import PersonalProjectStore
        from tests.application.test_paper_proposals import response
        value=response();value['items']=[value['items'][0]]
        query={'schema_version':1,'project_id':self.app.view['project_id'],'episode_id':self.app.episode_id,
            'ref':self.app.ref,'view_digest':self.app.view['digest'],'purpose':'critique-interpretation',
            'selections':[{'record_id':'thesis','fields':['statement','role']}],'scientific_edge_ids':[]}
        source={'kind':'external-diagnostic','verification':'unverified-import','model':'gpt-6-sol',
            'request_id':'request-external','request_body_digest':'a'*64,'reported_response_digest':'b'*64}
        envelope={'schema':'claimbranch.external-proposal/v1','owner':list(self.app.context_key()),
            'request':query,'source':source,'result':value}
        path=self.directory.parent/'import.json';path.write_bytes(canonical_bytes(envelope));path.chmod(0o600)
        before=self.store.load().payload;self.store.close()
        command=['project','import-proposal','--directory',str(self.directory),'--input',str(path)]
        with redirect_stdout(io.StringIO()),patch('socket.socket',side_effect=AssertionError('no network')):
            self.assertEqual(0,main(command+['--dry-run']))
            with patch('builtins.input',return_value=''):
                self.assertEqual(0,main(command))
            with PersonalProjectStore(self.directory) as store: self.assertEqual(before,store.load().payload)
            with patch('builtins.input',return_value='import'):
                self.assertEqual(0,main(command))
        with PersonalProjectStore(self.directory) as store:
            project=store.load();backup=store.backup()
        self.assertEqual('claimbranch.project-work/v7',decode(project.payload)['schema'])
        destination=self.directory.parent/'restored-import';destination.mkdir(mode=0o700)
        restored=PersonalProjectStore.restore_backup(backup,destination)
        app=project_workspace(restored);entry=app.paper.proposal_history()[0]
        self.assertEqual(source,entry['external']);self.assertFalse(entry['dispatched'])
        self.assertFalse(app.paper.ai_available);self.assertEqual(0,app.review.session()._prior_dispatches)
        self.assertEqual(self.source,(self.paper/'paper.tex').read_bytes())
