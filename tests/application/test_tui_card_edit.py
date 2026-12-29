"""Card editing, local Markdown assistance and proportionate reading/help."""
import unittest
from collections import deque
from types import SimpleNamespace
from unittest.mock import patch

from claimbranch.application.tui import Buffer, Frame, Terminal, compose
from claimbranch.application.tui_graph_edit import graph_edit_ui
from claimbranch.application.tui_help import HelpUI, bindings
from claimbranch.application.tui_markdown_menu import MarkdownMenu


class SlashTests(unittest.TestCase):
    def test_explicit_choice_is_undoable_and_cancel_keeps_literal_input(self):
        buf=Buffer('before\n')
        menu=MarkdownMenu(buf)
        for key in 'table':self.assertTrue(menu.key(key))
        self.assertEqual('before\n/table',buf.text)
        self.assertFalse(menu.key('enter'))
        self.assertIn('| --- | --- |',buf.text)
        buf.key('undo',72);self.assertEqual('before\n/table',buf.text)
        menu=MarkdownMenu(Buffer(''))
        self.assertFalse(menu.key('escape'));self.assertEqual('/',menu.buffer.text)

    def test_paste_and_capacity_cannot_select_a_block(self):
        buf=Buffer();menu=MarkdownMenu(buf)
        self.assertFalse(menu.key(('paste','table\nrecord')))
        self.assertEqual('/table\nrecord',buf.text)
        buf=Buffer('x'*11999);menu=MarkdownMenu(buf)
        self.assertFalse(menu.key('enter'))
        self.assertEqual('x'*11999+'/',buf.text)
        self.assertIn('limit',buf.notice)


class CardEditTests(unittest.TestCase):
    from application.test_graph_edits import GraphEditTests
    setUp=GraphEditTests.setUp

    def terminal(self, store, size=(42,160)):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        app=project_workspace(self.project);app.recovery=PersonalProjectRecovery(store,app,self.project)
        app.select('C')
        term=Terminal.__new__(Terminal);term.app=app;term.modal=None
        term.screen=SimpleNamespace(getmaxyx=lambda:size);term.pending=deque();term.curses=SimpleNamespace(flushinp=lambda:None)
        return term

    def test_in_place_document_keeps_graph_and_renders_inactive_sections(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);app=term.app;before=app._navigation()
            from claimbranch.application.tui_view_state import snapshot
            expected_view=snapshot(app)
            term.key('n');term.key('tab');ui=graph_edit_ui(term)
            term.key(('paste','\n**Visible emphasis**'))
            active=ui.draw(compose(app,160,42)).plain()
            for text in ('ARGUMENT GRAPH','EDIT CARD','Statement','Scope','**Visible emphasis**','AI-assisted','Needs review'):
                self.assertIn(text,active)
            app.recovery.save(app)
            import json
            self.assertEqual(expected_view,json.loads((self.work/'ui-view.json').read_text()))
            term.key('tab')
            inactive=ui.draw(compose(app,160,42)).plain()
            self.assertIn('Visible emphasis',inactive);self.assertNotIn('**Visible emphasis**',inactive)
            term.key('escape');self.assertIsNone(term.modal)
            self.assertEqual(before,app._navigation())
            term.key('n');term.key('tab');self.assertTrue(ui.fields[ui.field][1].text.endswith('**Visible emphasis**'))
            self.assertEqual(self.project.work.history.commands,store.load().work.history.commands)

    def test_reading_card_opens_the_body_editor_and_returns_with_input_intact(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work, project_id=self.project.project_id) as store:
            store.save(self.project, preview=self.preview)
            term = self.terminal(store)
            app = term.app
            app.open_view()
            app.scroll = 2
            frame = compose(app, 160, 42)
            self.assertIn('Edit card · E', frame.plain())
            before = app._navigation()
            term.key('e')
            ui = graph_edit_ui(term)
            self.assertEqual('graph-edit-text', term.modal)
            self.assertEqual('statement', ui.fields[ui.field][0])
            buffer = ui.fields[ui.field][1]
            term.key(('paste', '\n\n**범위를 다시 확인한다.**'))
            pending = buffer.text, buffer.cursor
            term.key('source')
            term.key('escape')
            self.assertEqual('graph-edit-text', term.modal)
            self.assertEqual(pending, (buffer.text, buffer.cursor))
            term.key('escape')
            self.assertEqual(before, app._navigation())
            self.assertEqual(self.project.work.history.manifest(), store.load().work.history.manifest())

    def test_edit_and_back_buttons_use_the_same_record_as_the_reader(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryButton

        with PersonalProjectStore.create(self.work, project_id=self.project.project_id) as store:
            store.save(self.project, preview=self.preview)
            term = self.terminal(store, size=(30, 84))
            app = term.app
            app.open_view()
            frame = compose(app, 84, 30)
            def click(x, y):
                term.key(PrimaryButton(x, y, True))
                term.key(PrimaryButton(x, y, False))
            term._paint_layout = 84, 30, tuple(panes(app, 84, 30)), None
            term._paint_reader = term.reader_click_context(), frame.reader_hits, frame.reader_edit_hit
            y, x, _ = frame.reader_edit_hit
            click(x, y)
            ui = graph_edit_ui(term)
            self.assertEqual('C', ui.record['id'])
            self.assertEqual('statement', ui.fields[ui.field][0])
            term.key(('paste', '\n\nKorean text: **측정 한계**'))
            frame = ui.draw(compose(app, 84, 30))
            self.assertIn('[Review · Ctrl+S]', frame.plain())
            term._paint_card_actions = ((84, 30, tuple(panes(app, 84, 30)), term.modal),
                                        term.reader_click_context(), frame.card_actions)
            y, x, _, _ = next(action for action in frame.card_actions if action[-1] == 'escape')
            click(x, y)
            self.assertIsNone(term.modal)
            self.assertEqual(('C', 'detail'), (app.selected_id, app.focus))
            self.assertTrue(ui.has_unrecorded())
            self.assertEqual(self.project.work.history.manifest(), store.load().work.history.manifest())

    def test_context_round_trip_wheel_resize_and_preview_preserve_input(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.tui_input import Wheel
        from claimbranch.application.tui_record_info import record_info
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);term.app.mouse_scroll=True;term.key('n');term.key('tab');ui=graph_edit_ui(term)
            term.key(('paste','\n한글 with **emphasis**\n'*60));buf=ui.fields[ui.field][1]
            state=(buf.text,buf.cursor);ui.draw(compose(term.app,160,42));oldpan=term.app.graph_pan
            for _ in range(400):term.wheel(Wheel(100,12,0,1))
            ui.draw(compose(term.app,160,42))
            self.assertLessEqual(ui.card.offset,ui.card.total-ui.card.visible)
            self.assertEqual(state,(buf.text,buf.cursor));self.assertEqual(oldpan,term.app.graph_pan)
            term.key('\x07');self.assertEqual('record-info',term.modal)
            record_info(term).draw(compose(term.app,160,42));term.key('o')
            record_info(term).draw(compose(term.app,160,42));term.key('escape')
            self.assertEqual('graph-edit-text',term.modal);self.assertEqual(state,(buf.text,buf.cursor))
            for width,height in ((80,24),(48,18),(160,42)):
                frame=ui.draw(compose(term.app,width,height))
                if frame.cursor:self.assertTrue(0<=frame.cursor[0]<height and 0<=frame.cursor[1]<width)
                self.assertEqual(state,(buf.text,buf.cursor))
            term.key('\x10');ui.draw(compose(term.app,160,42));term.key('end')
            ui.draw(compose(term.app,160,42));self.assertEqual(ui.card.total-ui.card.visible,ui.card.offset)
            term.key('escape');term.key('undo');self.assertNotEqual(state[0],buf.text)

    def test_reason_prompt_exact_comparison_origin_audit_and_stale_refusal(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);term.key('n');term.key('tab');ui=graph_edit_ui(term)
            term.key(('paste',' New limitation.'));term.key('keep')
            self.assertEqual('reason',ui.fields[ui.field][0]);self.assertEqual('graph-edit-text',term.modal)
            term.key(('paste','Narrow the statement.'));term.key('keep')
            self.assertEqual('graph-edit-preview',term.modal)
            ui.draw(Frame(120,36));rows='\n'.join(t for t,_ in ui.review_rows[1])
            for value in ('Before','After','New limitation.','AI-assisted','Needs review','New input origin','Narrow the statement.'):
                self.assertIn(value,rows)
            self.assertNotIn('"nodes"',rows)
            term.key('a');term.key('end');ui.draw(Frame(120,36));self.assertIn('"nodes"',str(ui.review_rows))
            self.assertTrue(ui.seen_end)
            term.key('a');term.key('r');self.assertEqual('graph-edit-preview',term.modal)
            self.assertFalse(ui.seen_end)
            term.key('end');ui.draw(Frame(120,36));self.assertTrue(ui.seen_end)
            ui.scroll=0;ui.draw(Frame(80,24));self.assertFalse(ui.seen_end)
            term.key('end');ui.draw(Frame(120,36));term.key('r')
            ui.draw(Frame(120,36))
            with patch('claimbranch.application.tui_graph_edit.recheck_edits',side_effect=ValueError('Project changed')):
                term.key(('paste','record'));term.key('enter')
            self.assertEqual('graph-edit-text',term.modal);self.assertIn('Project changed',ui.card_notice)
            self.assertTrue(any(b.text.endswith(' New limitation.') for _,b in ui.fields))
            self.assertEqual(self.project.work.history.commands,store.load().work.history.commands)

    def test_return_from_all_fields_never_types_into_a_closed_category(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);term.key('n');term.key('tab');ui=graph_edit_ui(term);term.key('source')
            ui.field=next(i for i,(name,_) in enumerate(ui.fields) if name=='role')
            role=ui.fields[ui.field][1].text
            term.key('escape');term.key(('paste','proves'))
            self.assertEqual('role',ui.fields[ui.field][0])
            self.assertEqual(role,dict(ui.fields)['role'].text)

    def test_empty_reference_choices_do_not_allow_free_text(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);term.key('n');ui=graph_edit_ui(term)
            ui.field=next(i for i,(name,_) in enumerate(ui.fields) if name=='parent_ids')
            before=ui.fields[ui.field][1].text
            with patch.object(ui,'choices',return_value=[]):term.key('enter')
            self.assertIn('No available values',ui.card_notice)
            term.key(('paste',', missing-parent'))
            self.assertEqual(before,ui.fields[ui.field][1].text)
            self.assertEqual('graph-edit-text',term.modal)
            term.key('escape');self.assertIsNone(term.modal)
            self.assertEqual(self.project.work.history.commands,store.load().work.history.commands)

    def test_title_first_and_all_properties_reachable_without_advanced_screen(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);term.key('n');ui=graph_edit_ui(term)
            self.assertEqual('title',ui.fields[ui.field][0])
            for width,height in ((160,42),(80,24),(48,18)):
                frame=ui.draw(compose(term.app,width,height))
                self.assertIn('Title',frame.plain());self.assertIsNotNone(frame.cursor)
            buf=ui.fields[0][1];before=buf.text
            term.key(('paste','two\nlines'));self.assertEqual(before,buf.text)
            term.key('enter');self.assertEqual(before,buf.text)
            seen=[]
            for _ in ui.fields:
                name=ui.fields[ui.field][0];seen.append(name)
                if name=='role':
                    term.key(('paste','invalid-role'));self.assertEqual('main',ui.fields[ui.field][1].text)
                    self.assertIsNone(ui.draw(compose(term.app,160,42)).cursor)
                    term.key('enter');self.assertEqual('graph-edit-choice',term.modal)
                    chooser=ui.draw(compose(term.app,160,42)).plain()
                    for marker in ('ARGUMENT GRAPH','Current: main','[x] main'):self.assertIn(marker,chooser)
                    term.key('down');term.key('enter')
                    self.assertEqual('subclaim',ui.fields[ui.field][1].text)
                    term.key('undo');self.assertEqual('main',ui.fields[ui.field][1].text)
                    term.key('redo');self.assertEqual('subclaim',ui.fields[ui.field][1].text)
                    self.assertEqual('graph-edit-text',term.modal)
                    term.key('enter');term.key('escape');self.assertEqual('graph-edit-text',term.modal)
                term.key('tab')
            self.assertEqual([k for k,_ in ui.fields],seen)
            self.assertEqual(self.project.work.history.commands,store.load().work.history.commands)

    def test_edge_card_and_history_keep_the_edited_subjects_origin(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.tui_record_info import record_info
        from claimbranch.application.graph_edits import editable_record,prepare_edits
        edge_id=next(r['id'] for r in self.project.work.history.view('main')['changes'] if r['kind']=='scientific-edge')
        for origin in ('mixed','unknown'):
            record=editable_record(self.project,edge_id);record['title']='Edge revised by '+origin
            self.project,_=prepare_edits(self.project,[record],'EDGE ONLY REVISION',origin)
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);app=term.app;before=app._navigation()
            ui=graph_edit_ui(term);ui.open(edge_id,inline=True)
            screen=ui.draw(compose(app,160,42)).plain()
            for marker in ('AI-assisted','Author unknown'):self.assertIn(marker,screen)
            term.key('\x07');info=record_info(term);info.draw(Frame(120,36));info.rows.ensure()
            self.assertIn('EDGE ONLY REVISION',str(info.rows.rows))
            with patch.object(app,'imported_original_source',create=True,return_value='EDGE ORIGINAL') as reader:
                term.key('o');info.draw(Frame(120,36));info.rows.ensure()
                reader.assert_called_once_with(edge_id)
                self.assertIn('EDGE ORIGINAL',str(info.rows.rows))
            term.key('escape');term.key('escape');self.assertEqual(before,app._navigation())

    def test_title_and_body_record_together_and_reopen_with_original_origin(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.graph_edits import editable_record
        from claimbranch.application.tui_project import project_workspace
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);term.key('n');ui=graph_edit_ui(term)
            term.key(('paste',' — 새 제목'));title=ui.fields[0][1].text
            term.key('tab');term.key(('paste',' Revised statement.'))
            term.key('tab');term.key(('paste',' Narrow scope.'))
            term.key('keep');term.key(('paste','Clarify title and scope together.'));term.key('keep')
            ui.draw(Frame(120,36));rows=str(ui.review_rows)
            for text in ('Title','Before','After','새 제목','AI-assisted'):self.assertIn(text,rows)
            term.key('end');ui.draw(Frame(120,36));term.key('r');ui.draw(Frame(120,36))
            term.key(('paste','record'));term.key('enter')
            saved=store.load();record=editable_record(saved,'C');app=project_workspace(saved)
            self.assertEqual(title,app.title('C'))
            self.assertTrue(record['body']['statement'].endswith(' Revised statement.'))
            self.assertTrue(record['body']['scope'].endswith(' Narrow scope.'))
            self.assertEqual(self.project.work.history.commands,saved.work.history.commands[:-1])
            self.assertFalse(ui.has_unrecorded())

    def test_reopening_an_inline_target_keeps_one_return_context(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            term=self.terminal(store);before=term.app._navigation();term.key('n');term.key('tab');ui=graph_edit_ui(term)
            edge=next(r['record_id'] for r in term.app.view['relations'] if r['scientific'])
            ui.open(edge,inline=True);term.key('source')
            ui.edge_ids=[edge];ui.edge_index=0;term.key('\x0e')
            self.assertTrue(ui.inline)
            term.key('escape');self.assertIsNone(term.modal)
            self.assertEqual(before,term.app._navigation())
            self.assertFalse(hasattr(term.app,'_card_edit_navigation'))

    def test_n_edits_statement_and_scope_with_slash_and_preserves_note_and_history(self):
        from claimbranch.application.personal_project import PersonalProjectStore,PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        from claimbranch.application.graph_edits import editable_record
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            app=project_workspace(self.project);app.recovery=PersonalProjectRecovery(store,app,self.project)
            app.select('C');app.keep_note('separate note')
            app.switch_lens('evidence',evidence_id='O');app.select('C')
            navigation=app._navigation()
            term=Terminal.__new__(Terminal);term.app=app;term.modal=None
            term.screen=SimpleNamespace(getmaxyx=lambda:(36,120));term.pending=deque();term.curses=SimpleNamespace(flushinp=lambda:None)
            term.key('n');term.key('tab');ui=graph_edit_ui(term)
            self.assertEqual('graph-edit-text',term.modal)
            self.assertEqual('statement',ui.fields[ui.field][0])
            original=ui.fields[ui.field][1].text
            term.key('end');term.key('enter');term.key('/')
            self.assertEqual('graph-edit-slash',term.modal)
            for key in 'h2':term.key(key)
            self.assertIn('Heading 2',ui.draw(Frame(120,36)).plain())
            term.key('enter');term.key(('paste','추가 단서'))
            statement=original+'\n## 추가 단서'
            self.assertEqual(statement,ui.fields[ui.field][1].text)
            term.key('tab');self.assertEqual('scope',ui.fields[ui.field][0])
            term.key(('paste','\n새 범위를 명시한다.'))
            scope=ui.fields[ui.field][1].text
            term.key('keep');self.assertEqual('reason',ui.fields[ui.field][0])
            term.key(('paste','주장과 범위를 함께 명확히 했다.'))
            term.key('keep');ui.scroll=100000;ui.draw(Frame(120,36));term.key('r')
            ui.draw(Frame(120,36));term.key(('paste','record'));term.key('enter')
            saved=store.load();body=editable_record(saved,'C')['body']
            self.assertEqual(statement,body['statement']);self.assertEqual(scope,body['scope'])
            self.assertEqual('separate note',app.note())
            for key in ('focus','mode','graph_view','lens','evidence_root','selected_id','graph_pan'):
                self.assertEqual(navigation[key],app._navigation()[key],key)
            self.assertFalse(hasattr(app,'_card_edit_navigation'))
            self.assertEqual(self.project.work.history.commands,saved.work.history.commands[:-1])
            reopened=project_workspace(saved);reopened.select('C')
            self.assertEqual(statement,reopened.nodes['C']['content']['statement'])
            self.assertEqual('separate note',reopened.note())
            self.assertFalse(ui.has_unrecorded())

    def test_uri_paste_and_preview_do_not_invoke_slash_menu(self):
        from claimbranch.application.personal_project import PersonalProjectStore,PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            app=project_workspace(self.project);app.recovery=PersonalProjectRecovery(store,app,self.project);app.select('C')
            term=Terminal.__new__(Terminal);term.app=app;term.modal=None
            term.screen=SimpleNamespace(getmaxyx=lambda:(24,80))
            term.key('n');term.key('tab');ui=graph_edit_ui(term);before=app.paper.history.commands
            term.key(('paste','\nhttps:'));term.key('/');term.key('/')
            self.assertEqual('graph-edit-text',term.modal)
            term.key(('paste','\n/table\nrecord'))
            self.assertEqual('graph-edit-text',term.modal)
            term.key('\x10');self.assertEqual('graph-edit-markdown',term.modal)
            term.key('escape');self.assertEqual('graph-edit-text',term.modal)
            self.assertEqual(before,app.paper.history.commands)

    def test_unrecorded_card_edit_resumes_after_quit_and_needs_fresh_confirmation(self):
        from claimbranch.application.graph_edits import editable_record, prepare_edits
        from claimbranch.application.personal_archive import split_personal_backup
        from claimbranch.application.personal_project import PersonalProjectStore,PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            app=project_workspace(self.project);app.recovery=PersonalProjectRecovery(store,app,self.project);app.select('C')
            term=Terminal.__new__(Terminal);term.app=app;term.modal=None
            term.screen=SimpleNamespace(getmaxyx=lambda:(24,80))
            term.key('n');term.key('tab');ui=graph_edit_ui(term)
            term.key('escape');self.assertFalse(ui.has_unrecorded())
            term.key('n');term.key('tab');term.key(('paste',' unfinished'))
            term.key('escape');self.assertTrue(ui.has_unrecorded())
            self.assertEqual(0,term.key('q'))
            checkpoint = store.load()
            self.assertEqual(self.project.work.history, checkpoint.work.history)
            self.assertEqual(checkpoint.payload, split_personal_backup(store.backup()).payload)
            newer = editable_record(checkpoint, 'C')
            newer['body']['scope'] = 'Only the newly checked conditions.'
            checkpoint, _ = prepare_edits(checkpoint, [newer], 'A separately reviewed scope revision.')
            store.save(checkpoint)
            reopened = project_workspace(checkpoint)
            reopened.recovery = PersonalProjectRecovery(store,reopened,checkpoint)
            reopened.select('C')
            fresh = Terminal.__new__(Terminal);fresh.app=reopened;fresh.modal=None;fresh.screen=term.screen
            fresh.key('n');fresh.key('tab')
            restored_ui = graph_edit_ui(fresh)
            self.assertEqual('graph-edit-text',fresh.modal)
            self.assertTrue(restored_ui.fields[restored_ui.field][1].text.endswith(' unfinished'))
            fresh.key('keep')
            self.assertEqual('graph-edit-text',fresh.modal)
            self.assertIn('Graph changed',restored_ui.notice)
            fresh.key('source')
            fresh.key('\x06')
            self.assertEqual('Only the newly checked conditions.',dict(restored_ui.fields)['scope'].text)
            self.assertTrue(dict(restored_ui.fields)['statement'].text.endswith(' unfinished'))
            restored_ui.fields[-1][1].insert('Explain this change in my own words.')
            fresh.key('keep')
            self.assertEqual('graph-edit-preview',fresh.modal)
            restored_ui.scroll = 100000;restored_ui.draw(Frame(80,24));fresh.key('r')
            restored_ui.draw(Frame(80,24));restored_ui.confirmation.insert('record');fresh.key('enter')
            self.assertIsNone(fresh.modal,restored_ui.notice)
            self.assertFalse(project_workspace(store.load()).card_edits)

    def test_ai_prefill_cannot_replace_unrecorded_human_card_text(self):
        from claimbranch.application.personal_project import PersonalProjectStore,PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        from claimbranch.application.graph_edits import proposal_edit
        from application.test_graph_edit_proposals import GraphEditProposalTests
        from claimbranch.core.canonical import ContractError
        with PersonalProjectStore.create(self.work,project_id=self.project.project_id) as store:
            store.save(self.project,preview=self.preview)
            app=project_workspace(self.project);app.recovery=PersonalProjectRecovery(store,app,self.project);app.select('C')
            term=Terminal.__new__(Terminal);term.app=app;term.modal=None
            term.screen=SimpleNamespace(getmaxyx=lambda:(24,80))
            term.key('n');term.key('tab');ui=graph_edit_ui(term);term.key(('paste',' human revision'))
            term.key('escape')
            record,source=proposal_edit(self.project,GraphEditProposalTests.entry(self),'edit-C')
            with self.assertRaisesRegex(ContractError,'unrecorded edits'):ui.open('C',proposal=record,proposal_source=source)
            term.key('n');term.key('tab');self.assertTrue(ui.fields[ui.field][1].text.endswith(' human revision'))
            self.assertIsNone(ui.proposed)
            self.assertEqual(self.project.work.history.commands,store.load().work.history.commands)


class DisclosureTests(unittest.TestCase):
    def setUp(self):
        from claimbranch.application.tui_model import TerminalWorkspace
        from claimbranch.fixtures import replay_example
        self.app=TerminalWorkspace(replay_example('manual',paper=True))
        self.app.select('obs-1')
        self.term=Terminal.__new__(Terminal);self.term.app=self.app;self.term.modal=None
        self.term.screen=SimpleNamespace(getmaxyx=lambda:(24,80))

    def test_plain_summary_retains_ai_unknown_and_unresolved_without_dumping_audit(self):
        content=self.app.nodes['obs-1']['content']
        content['imported_source']=dict(contributor='mixed',recorded_at=None,original_body={},
            source_digest='a'*64,unresolved_pointer_pages=[['/ambiguous']],
            origin_flags={'ai':True,'unknown':True})
        content['graph_revisions']=[dict(origin='human',rationale='Earlier wording reason')]
        content['original_statement']='ORIGINAL WORDING'
        content['review_required']=True
        with patch.object(self.app,'imported_original_source',create=True,return_value='original ledger') as raw:
            body=str(self.app.detail())
            for value in ('Imported (not verified)','AI-assisted','Author unknown','1 unresolved','Fresh review required'):self.assertIn(value,body)
            for value in ('IMPORTED SOURCE','RECORDED REVISIONS','a'*64,'/ambiguous'):self.assertNotIn(value,body)
            before=self.app._navigation();self.term.key('h')
            from claimbranch.application.tui_record_info import record_info
            ui=record_info(self.term);ui.draw(Frame(80,24));ui.rows.ensure()
            self.assertIn('Earlier wording reason',str(ui.rows.rows));self.assertIn('/ambiguous',str(ui.rows.rows))
            self.assertIn('ORIGINAL WORDING',str(ui.rows.rows))
            raw.assert_not_called();self.term.key('escape');self.assertEqual(before,self.app._navigation())

    def test_note_shortcut_and_explicit_raw_route_dispatch(self):
        self.term.key('\x0e');self.assertEqual('note',self.term.modal)
        self.term.key('escape');self.term.key('h');self.term.key('o')
        self.assertIsNone(self.term.modal)
        self.assertEqual('raw',self.app.mode)

    def test_help_is_centered_small_and_every_binding_is_scrollable(self):
        ui=HelpUI(self.term);ui.open()
        before=self.app._navigation()
        for width,height in ((80,24),(220,60),(48,16)):
            ui.scroll=0;ui.draw(Frame(width,height));x,y,w,h=ui.bounds
            self.assertLessEqual(w,72);self.assertLessEqual(h,18)
            self.assertLessEqual(abs(2*x+w-width),1);self.assertLessEqual(abs(2*y+h-height),1)
        seen=set()
        for _ in range(25):
            ui.draw(Frame(80,24));seen.update(key for key,_ in bindings(self.app)[ui.scroll:ui.scroll+ui.visible]);ui.wheel(1)
        self.assertEqual({key for key,_ in bindings(self.app)},seen)
        ui.key('home');self.assertEqual(0,ui.scroll)
        ui.key('escape');self.assertIsNone(self.term.modal);self.assertEqual(before,self.app._navigation())


if __name__=='__main__':unittest.main()


class ArgumentSplitEditorTests(unittest.TestCase):
    setUp = CardEditTests.setUp
    terminal = CardEditTests.terminal

    def start(self):
        from claimbranch.application.personal_project import PersonalProjectStore
        from claimbranch.application.tui_argument import Argument
        store = self.enterContext(PersonalProjectStore.create(self.work, project_id=self.project.project_id))
        store.save(self.project, preview=self.preview)
        term = self.terminal(store, size=(24,80))
        term.app.argument = Argument()
        return store,term

    def test_default_writing_card_is_editable_without_registering_a_block(self):
        from claimbranch.application.native_graph_proposals import citation_record
        from claimbranch.application.personal_archive import split_personal_backup
        store, t = self.start()
        app = t.app
        source = self.project.source_location()
        key = source['anchor_id']
        file = source['paper_root'] / source['manuscript']
        raw = file.read_bytes()
        app.select(key)
        manifest = app.paper.history.manifest()
        self.assertEqual('W1',app.node_label(key))
        self.assertNotIn('block',app.nodes[key]['content'])
        t.key('enter')
        self.assertEqual('draft-document', t.modal)
        for w,h in ((160,42),(80,24),(48,18)):
            frame = t.draw_modal(compose(app,w,h))
            self.assertIn('PRIVATE WRITING',frame.plain())
            self.assertIsNotNone(frame.cursor)
        for keypress in ('d','enter','/','h','2','enter',('paste','한글 본문'),'tab',
                         ('paste','Private title'),'tab',('paste','**Description**'),'\x07'):
            t.key(keypress)
        reader = t.draw_modal(compose(app,160,42))
        self.assertIn('TEX · READ ONLY', reader.plain())
        self.assertIsNone(reader.cursor)
        self.assertNotIn('unavailable',reader.plain())
        t.key('x')
        t.key('keep')
        self.assertTrue(t.document.source_open)
        t.key('escape')
        self.assertEqual('draft-document', t.modal)
        t.key('escape')
        self.assertIsNone(t.modal)
        self.assertEqual({},store.load().writing_card(key))
        t.key('q')
        self.assertIn('Unsaved writing', t.draw_modal(Frame(120,38)).plain())
        t.key('escape')
        t.key('n')
        self.assertEqual(0,t.document.field)
        self.assertEqual('Private title',t.buffers[0].text)
        t.key('keep')
        self.assertIsNone(t.modal)
        self.assertIn('Private title',compose(app,160,42).plain())
        self.assertNotIn('Private title',app.title(key))
        expected = dict(anchor_id=key,title='Private title',description='**Description**',markdown='d\n## 한글 본문')
        t.key('enter')
        self.assertEqual('d\n## 한글 본문',t.buffers[2].text)
        t.key('escape')
        app.recovery.save(app)
        restored = split_personal_backup(store.backup())
        self.assertEqual(expected,restored.writing_card(key))
        self.assertEqual(manifest,restored.work.history.manifest())
        self.assertEqual(raw,file.read_bytes())
        self.assertEqual({},citation_record(app.view,key)['fields'])

    def test_registered_writing_opens_the_correct_tex_and_keeps_link_review(self):
        from claimbranch.application.tui_argument import Argument
        store,_ = self.start()
        self.project,_ = CardEditTests.GraphEditTests.register(self,'abstract')
        store.save(self.project)
        t = self.terminal(store)
        t.app.argument = Argument()
        t.app.select('abstract')
        t.key('enter')
        self.assertEqual('draft-document', t.modal)
        t.key('\x07')
        self.assertIn('Synthetic text only.',t.document.source_buffer.text)
        t.key('escape')
        t.key('escape')
        t.key('V')
        self.assertEqual('graph-edit-fields',t.modal)

    def test_large_multibyte_draft_remains_editable_after_save_refusal(self):
        store,t = self.start()
        key = self.project.source_location()['anchor_id']
        t.app.select(key)
        t.key('enter')
        t.key(('paste','한' * 5462))
        t.key('keep')
        self.assertIn('UTF-8 bytes',t.document.card_notice)
        self.assertFalse(store.load().writing_card(key))
        self.assertEqual('한' * 5462,t.buffers[2].text)
        t.key('backspace')
        t.key('keep')
        self.assertEqual('한' * 5461,store.load().writing_card(key)['markdown'])

    def test_blank_private_title_keeps_the_link_name_visible(self):
        store,t = self.start()
        key = self.project.source_location()['anchor_id']
        t.app.select(key)
        original = t.app.graph_title(key)
        t.key('n')
        t.key(('paste','   '))
        t.key('keep')
        self.assertEqual(original,t.app.graph_title(key))

    def test_writing_save_failure_and_changed_source_keep_draft_separate(self):
        store,t = self.start()
        source = self.project.source_location()
        key = source['anchor_id']
        file = source['paper_root'] / source['manuscript']
        t.app.select(key)
        t.key('enter')
        t.key(('paste','private'))
        before = file.read_bytes()
        file.write_bytes(before+b'\n% changed\n')
        t.key('\x07')
        self.assertIn('Source changed',t.document.source_buffer.text)
        t.key('escape')
        with patch.object(t.app.recovery,'_write_checkpoint',side_effect=OSError('Failed write')):
            t.key('keep')
        self.assertEqual('draft-document',t.modal)
        self.assertIn('Failed write',t.document.card_notice)
        self.assertEqual('private',t.buffers[2].text)
        self.assertFalse(store.load().writing_card(key))
        t.key('keep')
        self.assertEqual('private',store.load().writing_card(key)['markdown'])
        self.assertEqual(before+b'\n% changed\n',file.read_bytes())

    def test_all_returns_to_the_same_map_before_editing_with_or_without_cli(self):
        _, t = self.start()
        sent = []
        for child in (None, SimpleNamespace(focused=False, key=sent.append, draw=lambda *a,**kw:None)):
            t.app.embedded_terminal = child
            t.key('terminal-focus')
            if child:
                child.focused = False
            path = t.app.selected_path
            self.assertTrue(t.app.argument.assistant)
            t.key('enter')
            self.assertIsNone(t.modal)
            self.assertFalse(t.app.argument.assistant)
            self.assertEqual(path, t.app.selected_path)
            t.key('enter')
            self.assertEqual('graph-edit-text', t.modal)
            t.key('escape')
            self.assertFalse(sent)

    def test_click_source_offsets_wrap_blank_lines_and_markdown_safety(self):
        from unittest.mock import Mock
        from claimbranch.application.tui_input import PrimaryClick, PrimaryButton
        _, t = self.start()
        t.screen, t.curses, t.styles, t._paint_layout = Mock(), Mock(), {}, None
        t.screen.getmaxyx.return_value = (42,160)
        t.app.mouse_scroll = True
        ui = graph_edit_ui(t)

        def press(*events):
            for event in events:
                t.key(event)
                t.paint()

        def point(text, column=0):
            return next((left+column,y) for y,left,_,hit in t._paint_card_actions[2]
                        if isinstance(hit,tuple) and hit[-1] == text)

        press('enter', 'enter', ('paste', 'Alpha beta.'))
        buf = dict(ui.fields)['statement']
        press(PrimaryClick(*point('Alpha beta.',6)), 'X')
        self.assertTrue(buf.text.endswith('Alpha Xbeta.'))
        press('undo','end','enter',('paste', '한글x\u0301Z'))
        press(PrimaryClick(*point('한글x\u0301Z',1)), '!')
        self.assertTrue(buf.text.endswith('!한글x\u0301Z'))
        press('undo')
        press(PrimaryClick(*point('한글x\u0301Z',5)), '?')
        self.assertTrue(buf.text.endswith('한글x\u0301?Z'))
        press('end','enter',('paste','가'*40+'END'))
        last = buf.segments(ui.card.measure-4)[-1][0]
        press(PrimaryClick(*point(last,0)), 'x')
        self.assertTrue(buf.text.endswith('x'+last))
        press('tab')
        press(PrimaryClick(*point('Alpha beta.',10)), 'Y')
        self.assertTrue('Alpha betaY.' in buf.text)
        press('end','enter',('paste','**bold**'),'tab')
        press(PrimaryClick(*point('bold')), 'd')
        self.assertIn('Markdown source', ui.card_notice)
        self.assertIn('**bold**', buf.text)
        press(PrimaryClick(*point('**bold**',2)), 'd')
        self.assertIn('**dbold**', buf.text)
        x,y = point('**dbold**')
        cursor = buf.cursor
        t.key(PrimaryButton(x,y,True))
        t.screen.getmaxyx.return_value = (24,80)
        t.key(PrimaryButton(x,y,False))
        self.assertEqual(cursor, buf.cursor)
        self.assertEqual([0,2,3], ui.card.literal_offsets('a\n\nb', ['a','','b']))

    def test_slash_before_existing_path_is_literal(self):
        _, t = self.start()
        t.key('enter')
        buf = dict(graph_edit_ui(t).fields)['statement']
        for key in ('enter',('paste','results.csv'),'home','/','enter'):
            t.key(key)
        self.assertEqual('graph-edit-text', t.modal)
        self.assertTrue(buf.text.endswith('/\nresults.csv'))

    def test_f6_cannot_transfer_input_from_an_active_editor(self):
        store,t = self.start()
        t.key('enter')
        ui=graph_edit_ui(t)
        t.key(('paste','source still open'))
        buf=ui.fields[ui.field][1]
        pending=buf.text,buf.cursor
        t.key('terminal-focus')
        self.assertEqual('graph-edit-text',t.modal)
        self.assertFalse(t.app.argument.assistant)
        self.assertEqual(pending,(buf.text,buf.cursor))

    def test_enter_opens_statement_with_safe_caret_and_one_step_return(self):
        from claimbranch.application.tui import panes
        store,t = self.start()
        app = t.app
        before=store.load().work.payload
        path=app.selected_path
        t.key('enter')
        self.assertEqual('graph-edit-text',t.modal)
        ui=graph_edit_ui(t)
        self.assertEqual('statement',ui.fields[ui.field][0])
        self.assertEqual([(0,22),(22,29),(51,29)],[(x,w) for _,x,y,w,h in panes(app,80,24)])
        for w,h in ((80,24),(79,24),(80,23),(120,38),(187,52),(48,18),(80,24)):
            t.screen=SimpleNamespace(getmaxyx=lambda:(h,w))
            frame=ui.draw(compose(app,w,h))
            self.assertIn('EDIT CARD', frame.plain())
            y,x=frame.cursor
            self.assertTrue(0<=y<h-3 and 0<=x<w)
            if w>=80 and h>=24:
                self.assertGreaterEqual(x,panes(app,w,h)[-1][1])
                for name in (' All ','ARGUMENT GRAPH',' Nearby '):
                    self.assertIn(name,frame.plain())
        t.key('escape')
        app.recovery.save(app)
        self.assertEqual(before,store.load().work.payload)
        self.assertEqual(path,app.selected_path)
        self.assertEqual('outline',app.focus)

    def test_click_another_node_keeps_editor_on_original_owner(self):
        from claimbranch.application.tui import panes
        from claimbranch.application.tui_input import PrimaryClick
        store,t = self.start()
        app=t.app
        t.key('enter')
        self.assertEqual('graph-edit-text',t.modal)
        ui=graph_edit_ui(t)
        t.key(('paste',' **설명**'))
        frame=ui.draw(compose(app,80,24))
        t._paint_layout=(80,24,tuple(panes(app,80,24)),t.modal)
        t._paint_card_actions=(t._paint_layout,t.reader_click_context(),frame.card_actions)
        t._argument_hits=frame.argument_hits
        t._paint_graph_context=t.graph_click_context()
        for x in (21,22,50,51):
            t.key(PrimaryClick(x,3))
            self.assertEqual('graph-edit-text',t.modal)
        x,y,*_=next(hit for hit in frame.argument_hits if hit[-1]==('tree',('T',)))
        t.key(PrimaryClick(x,y))
        self.assertEqual(('T',None),(app.selected_id,t.modal))
        app.recovery.save(app)
        t.key('enter')
        self.assertNotIn('설명',ui.fields[ui.field][1].text)
        t.key('escape')
        app.select('C')
        t.key('enter')
        self.assertIn('설명',ui.fields[ui.field][1].text)
        self.assertEqual(self.project.work.history.manifest(),store.load().work.history.manifest())

    def test_checkpoint_footer_recovery_and_reverting_a_saved_draft(self):
        from claimbranch.application.personal_project import PersonalProjectRecovery
        from claimbranch.application.tui_project import project_workspace
        from claimbranch.application.tui_argument import Argument
        store,t = self.start()
        t.key('enter')
        ui=graph_edit_ui(t)
        t.key(('paste','!'))
        t.app.recovery.save(t.app)
        self.assertIn('Draft saved privately',ui.draw(compose(t.app,80,24)).plain())
        t.key('escape')
        for expected in (True,False):
            project=store.load()
            app=project_workspace(project)
            app.recovery=PersonalProjectRecovery(store,app,project)
            app.argument=Argument()
            app.select('C')
            t.app=app
            t.key('enter')
            self.assertEqual(expected,ui.fields[ui.field][1].text.endswith('!'))
            if expected:
                self.assertIn('Draft saved privately',ui.draw(compose(app,80,24)).plain())
                t.key('backspace')
            t.key('escape')
            app.recovery.save(app)
        self.assertFalse(app.card_edits)
        self.assertEqual(self.project.work.history.manifest(),store.load().work.history.manifest())

    def test_session_never_populates_another_recovery_with_the_same_ids(self):
        from claimbranch.application.tui_argument import Argument
        store,t=self.start()
        t.key('enter')
        t.key(('paste',' private thought'))
        t.key('escape')
        original=t.app
        t.app=self.terminal(store).app
        t.app.argument=Argument()
        t.key('enter')
        ui=graph_edit_ui(t)
        self.assertNotIn('private thought',ui.fields[ui.field][1].text)
        t.key('escape')
        t.app=original
        t.key('enter')
        self.assertIn('private thought',ui.fields[ui.field][1].text)

    def test_failed_checkpoint_is_never_labelled_saved(self):
        store,t=self.start()
        t.buffers=[]
        t.key('enter')
        ui=graph_edit_ui(t)
        t.key(('paste',' **보존**'))
        original=store.load().payload
        with patch.object(store,'save',side_effect=OSError('synthetic full disk')):
            self.assertFalse(t.checkpoint())
        self.assertIn('보존',ui.fields[ui.field][1].text)
        self.assertEqual(original,store.load().payload)
        text=ui.draw(compose(t.app,80,24)).plain()
        self.assertNotIn('Draft saved privately',text)
        self.assertIn('not confirmed',text)
