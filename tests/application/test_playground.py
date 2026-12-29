"""Project-local template and draft persistence without accepted graph changes."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from application import test_argument_registration as fixtures
from claimbranch.application import playground
from claimbranch.application.personal_archive import personal_backup, split_personal_backup
from claimbranch.application.personal_project import PersonalProjectRecovery, PersonalProjectStore
from claimbranch.application.tui import Frame, Terminal
from claimbranch.application.tui_playground import playground_ui
from claimbranch.application.tui_project import project_workspace
from claimbranch.core.canonical import ContractError


class PlaygroundTests(unittest.TestCase):
    def test_branch_reuses_source_id_and_rejects_missing_source_atomically(self):
        state = playground.remember_type(playground.empty_playground(), 'Question')
        type_id = state['types'][0]['id']
        state = playground.remember_type(state, 'Research question', type_id=type_id)
        state, parent = playground.add_card(state, episode='local', ref='main', title='Alternative',
                                           markdown='## Limit\nA result observation should stay outside the template.',
                                           type_id=type_id)
        state, child = playground.add_card(state, episode='local', ref='main', title='Next test')
        state = playground.attach_card(state, child, dict(kind='card', id=parent))
        state = playground.attach_card(state, parent, playground.record_reference('O'), record_ids={'O'})
        state = playground.attach_card(state, parent, playground.record_reference('T'), record_ids={'T'}, attachment=True)
        with self.assertRaisesRegex(ContractError, 'recorded card'):
            playground.attach_card(state, parent, playground.record_reference(child))
        state = playground.remember_branch(state, 'Competing explanations', root=parent)
        branch = state['branches'][0]['id']
        original = deepcopy(state)
        with self.assertRaisesRegex(ContractError, 'referenced record'):
            playground.instantiate_branch(state, branch, episode='local', ref='main',
                                          anchor=playground.record_reference('C'), record_ids={'C'})
        self.assertEqual(original, state)
        first, root1 = playground.instantiate_branch(state, branch, episode='local', ref='main',
                                                       anchor=playground.record_reference('C'), record_ids={'C', 'O'})
        second, root2 = playground.instantiate_branch(first, branch, episode='local', ref='main',
                                                       anchor=playground.record_reference('C'), record_ids={'C', 'O'})
        self.assertNotEqual(root1, root2)
        self.assertIn('## Limit', str(second['cards'][-2:]))
        self.assertFalse(any(edge['target']['id'] == 'T' and edge['source']['id'] in (root1, root2)
                             for edge in second['links']))
        self.assertEqual(6, len(second['cards']))
        for root in (root1, root2):
            self.assertIn(dict(episode='local', ref='main', source=dict(kind='card', id=root),
                               target=dict(kind='record', id='O'), role='related'), second['links'])
            self.assertEqual(type_id, next(card['type_id'] for card in second['cards'] if card['id'] == root))
        self.assertNotIn('A result observation should stay outside the template.',
                         str(second['cards'][-2:]))

    def test_saved_catalog_is_versioned_and_reopens_with_full_private_backup(self):
        fixture = fixtures.ImportedProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        original = fixture.project
        state = playground.remember_type(playground.empty_playground(), 'Question')
        changed = original.with_playground(state)
        self.assertEqual(original.work.payload, changed.work.payload)
        with PersonalProjectStore.create(fixture.work, project_id=original.project_id) as store:
            store.save(original, preview=fixture.preview)
            self.assertEqual(original.payload, store.load().payload)
            store.save(changed)
        with PersonalProjectStore(fixture.work) as store:
            reopened = store.load()
            self.assertEqual(state, reopened.playground)
            with self.assertRaisesRegex(ContractError, 'retain its playground'):
                store.save(original)
        backup = personal_backup(reopened)
        self.assertEqual(reopened.payload, split_personal_backup(backup).payload)
        destination = fixture.root / 'restored'
        destination.mkdir(mode=0o700)
        PersonalProjectStore.restore_backup(backup, destination, project_id=original.project_id)
        with PersonalProjectStore(destination) as store:
            self.assertEqual(reopened.payload, store.load().payload)
        self.assertEqual(state, reopened.with_work(reopened.work).playground)

    def test_library_keeps_title_creates_type_and_template_and_keeps_science_unchanged(self):
        fixture = fixtures.ImportedProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        with PersonalProjectStore.create(fixture.work, project_id=fixture.project.project_id) as store:
            store.save(fixture.project, preview=fixture.preview)
            app = project_workspace(fixture.project)
            app.recovery = PersonalProjectRecovery(store, app, fixture.project)
            term = Terminal.__new__(Terminal)
            term.app, term.modal, term.buffers = app, None, []
            term.screen = SimpleNamespace(getmaxyx=lambda: (42, 160))
            term.activate_graph_control('candidate:new-kind')
            term.key(('paste', 'Pending question'))
            term.key('source')
            self.assertEqual('playground-library', term.modal)
            term.key('escape')
            self.assertEqual('Pending question', term.buffers[0].text)
            term.key('source')
            term.key('3')
            term.key('n')
            term.key(('paste', 'Lab question'))
            term.key('enter')
            term.key('1')
            term.key('n')
            term.key('\x14')
            term.key(('paste', '## Follow-up test'))
            term.key('keep')
            ui = playground_ui(term)
            self.assertEqual('playground-graph', term.modal, ui.notice)
            self.assertEqual('Lab question', ui.graph.kind(ui.graph.selected_id))
            self.assertIn('Pending question', ui.draw(Frame(160, 42)).plain())
            term.key('t')
            term.key(('paste', 'My template'))
            term.key('enter')
            saved = store.load()
            self.assertEqual('My template', saved.playground['templates'][0]['name'])
            self.assertEqual('## Follow-up test', saved.playground['templates'][0]['markdown'])
            self.assertEqual(fixture.project.work.history.manifest(), saved.work.history.manifest())

            def broken(*args, **kwargs):
                raise OSError('Simulated write failure')
            with patch.object(app.recovery, '_write_checkpoint', side_effect=broken):
                term.key('n')
                term.key('keep')
            self.assertIn('Simulated write failure', ui.notice)
            self.assertEqual(saved.playground, store.load().playground)


if __name__ == '__main__':
    unittest.main()


class PrivateGraphTests(unittest.TestCase):
    def setUp(self):
        fixture=fixtures.ImportedProjectTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture=fixture
        self.store=self.enterContext(PersonalProjectStore.create(fixture.work,project_id=fixture.project.project_id))
        self.store.save(fixture.project,preview=fixture.preview)
        self.reopen()

    def reopen(self):
        from claimbranch.application.tui_argument import Argument
        project=self.store.load()
        self.app=project_workspace(project)
        self.app.recovery=PersonalProjectRecovery(self.store,self.app,project)
        self.app.argument=Argument()
        self.t=Terminal.__new__(Terminal)
        self.t.app,self.t.modal,self.t.buffers=self.app,None,[]
        self.t.screen=SimpleNamespace(getmaxyx=lambda:(38,120))
        self.pg=playground_ui(self.t)

    def test_atomic_change_replay_and_failed_save(self):
        state,key=playground.add_card(self.pg.state,episode='local',ref='main',title='Private thought')
        for q in ('O','C','T'):
            state=playground.attach_card(state,key,playground.record_reference(q),record_ids=self.app.nodes)
        self.pg.save(state)
        first,_,third=[playground.link_key(self.fixture.project.project_id,x) for x in state['links']]
        detached=playground.detach(state,first,project_id=self.fixture.project.project_id)
        self.pg.save(detached)
        self.assertEqual(third,playground.link_key(self.fixture.project.project_id,self.pg.state['links'][1]))
        self.pg.undo()
        self.assertEqual(state,self.pg.state)
        self.pg.undo(redo=True)
        self.assertEqual(detached,self.pg.state)
        with patch.object(self.store,'save',side_effect=OSError('synthetic full disk')):
            with self.assertRaises((ContractError,OSError)):
                self.pg.undo()
        self.assertEqual(detached,self.pg.state)
        self.assertEqual(detached,self.store.load().playground)
        self.assertEqual(detached,split_personal_backup(self.store.backup()).playground)
        self.reopen()
        with self.assertRaises(ContractError):
            self.pg.undo()
        self.assertEqual(self.fixture.project.work.history.manifest(),self.store.load().work.history.manifest())

    def test_private_card_is_in_the_same_view_and_reversible(self):
        from claimbranch.application.tui import compose
        self.app.select('O')
        self.t.key('tab')
        self.t.key('enter')
        self.assertIn('Add node',self.pg.draw(Frame(120,38)).plain())
        self.assertNotIn('nodet card',self.pg.draw(Frame(120,38)).plain())
        self.t.key(('paste','Why did blind preference decline?'))
        self.t.key('enter')
        self.assertIsNone(self.t.modal)
        self.assertIn('Why did blind',compose(self.app,120,38).plain())
        from claimbranch.application.tui_help import bindings
        private_keys = dict(bindings(self.app,120,38))
        self.assertIn('Delete', private_keys)
        self.assertIn('Ctrl+_', private_keys)
        self.assertNotIn('n', private_keys)
        self.assertNotIn('Delete', dict(bindings(self.app,70,20)))
        key=self.pg.state['cards'][0]['id']
        self.assertEqual('O',self.pg.state['links'][0]['target']['id'])
        self.assertNotIn(key,self.app.nodes)
        self.t.key('undo')
        self.assertEqual([],self.pg.state['cards'])
        self.t.key('redo')
        self.assertEqual(key,self.pg.state['cards'][0]['id'])
        self.assertEqual(self.fixture.project.work.history.manifest(),self.store.load().work.history.manifest())

    def test_removed_idea_warns_before_removal_and_undo_recovers_session_text(self):
        t = self.t
        for key in ('tab','enter','A','enter','enter','x','escape','delete'):
            t.key(key)
        self.assertIn('Unsaved edits', self.pg.draw(Frame(120,38)).plain())
        t.key('enter')
        self.assertFalse(self.pg.has_pending_edits)
        t.key('undo')
        self.assertTrue(self.pg.has_pending_edits)
        self.pg.finish(self.pg.state['cards'][0]['id'])
        t.key('enter')
        self.assertEqual('x',t.buffers[1].text)

    def test_new_idea_formatting_closes_one_level_and_pasted_paths_stay_literal(self):
        t = self.t
        for key in ('tab','enter',('paste','Idea'),'tab','/','h','2'):
            t.key(key)
        self.assertIsNotNone(self.pg.format_menu)
        self.pg.draw(Frame(120,38))
        t.key('escape')
        self.assertEqual('playground-card', t.modal)
        self.assertEqual('/h2', t.buffers[1].text)
        for key in ('enter',('paste','/results.csv'),'home','/','backtab'):
            t.key(key)
        self.assertEqual('/h2\n//results.csv',t.buffers[1].text)
        self.assertEqual(0, self.pg.field)

    def test_private_body_resumes_without_a_write_and_keeps_title_and_prose(self):
        t = self.t
        self.pg.save(playground.remember_type(self.pg.state, 'Question'))
        t.key('tab')
        t.key('enter')
        t.key(('paste', 'My idea'))
        t.key('enter')
        t.key('enter')
        self.assertEqual('draft-document', t.modal)
        t.key('\x14')
        for key in ('d', 'enter', '/', 'h', '2', 'enter', ('paste','한글'), 'escape'):
            t.key(key)
        self.assertIsNone(t.modal)
        t.key('enter')
        t.key('enter')
        t.key('/')
        t.screen = SimpleNamespace(getmaxyx=lambda: (24,47))
        t.key('escape')
        self.assertEqual('draft-document', t.modal)
        t.key('escape')
        self.assertIsNone(t.modal)
        t.screen = SimpleNamespace(getmaxyx=lambda: (38,120))
        t.key('enter')
        t.key('undo')
        t.key('undo')
        t.key('escape')
        self.assertEqual('', self.pg.state['cards'][0]['markdown'])
        t.key('q')
        self.assertEqual('quit', t.modal)
        self.assertIn('Unsaved edits', t.draw_modal(Frame(120,38)).plain())
        t.key('escape')
        t.key('enter')
        self.assertEqual('d\n## 한글', t.buffers[1].text)
        t.key('backtab')
        t.key('!')
        t.key('keep')
        card = self.store.load().playground['cards'][0]
        self.assertEqual(('My idea!', 'd\n## 한글'), (card['title'],card['markdown']))
        self.assertEqual(self.pg.state['types'][0]['id'], card['type_id'])
        self.assertFalse(self.pg.pending_cards)

    def test_disconnect_rewire_remove_and_branch_undo(self):
        state,key=playground.add_card(self.pg.state,episode='local',ref='main',title='Idea')
        state=playground.attach_card(state,key,playground.record_reference('O'),record_ids=self.app.nodes)
        state=playground.remember_branch(state,'Pair',root=key)
        self.pg.save(state)
        owner=self.fixture.project.project_id
        link=playground.link_key(owner,state['links'][0])
        rewired=playground.detach(state,link,project_id=owner,replacement=playground.record_reference('C'),
                                   record_ids=self.app.nodes)
        self.pg.save(rewired)
        self.pg.undo()
        self.assertEqual(state,self.pg.state)
        self.pg.save(playground.remove_card(state,key,episode='local',ref='main'))
        self.assertFalse(self.pg.state['links'])
        with self.assertRaises(ContractError):
            self.pg.undo(redo=True)
        self.pg.undo()
        self.assertEqual(state,self.pg.state)
        ids=[]
        for _ in range(2):
            new,root=playground.instantiate_branch(self.pg.state,state['branches'][0]['id'],
                episode='local',ref='main',anchor=playground.record_reference('T'),record_ids=self.app.nodes)
            self.pg.save(new)
            ids.append(root)
        self.assertNotEqual(ids[0],ids[1])
        self.pg.undo()
        self.assertEqual([key,ids[0]],[item['id'] for item in self.pg.state['cards']])
        self.pg.undo(redo=True)
        self.assertEqual(new,self.store.load().playground)
        self.reopen()
        self.assertEqual(new,self.pg.state)

    def test_foreign_context_and_stale_change_refused_and_missing_target_is_shown(self):
        from claimbranch.application.tui import compose
        state,key=playground.add_card(self.pg.state,episode='local',ref='main',title='Draft')
        state=playground.attach_card(state,key,playground.record_reference('gone'),record_ids={'gone'})
        self.pg.save(state)
        self.pg.finish(key)
        self.assertIn('Missing record',compose(self.app,120,38).plain())
        self.t.key('r')
        self.assertIn('Missing · gone',self.pg.draw(Frame(120,38)).plain())
        self.t.key('enter')
        self.t.key('enter')
        self.assertIn(self.pg.state['links'][0]['target']['id'],self.app.nodes)
        self.pg.start('edit')
        self.app.ref='alternative'
        with self.assertRaises(ContractError):
            self.pg.save(state)
        self.app.ref='main'
        changed=playground.change_card(self.pg.state,key,title='Different',markdown='',type_id=None)
        self.pg.write(changed)
        self.t.key('keep')
        self.assertIn('changed',self.pg.notice)
        self.assertEqual(changed,self.store.load().playground)

    def test_hidden_draft_cannot_edit_the_previously_selected_claim(self):
        state,key=playground.add_card(self.pg.state,episode='local',ref='main',title='Private card')
        self.pg.save(state)
        self.pg.finish(key)
        self.t.key('tab')
        self.t.key('n')
        self.assertIsNone(self.t.modal)
        self.assertIsNone(getattr(self.t,'_graph_edit_ui',None))
        self.t.key('delete')
        self.t.key('enter')
        self.assertFalse(self.pg.state['cards'])
        self.t.key('undo')
        self.assertEqual(state,self.pg.state)

    def test_return_from_library_and_reject_wrong_link_targets(self):
        state=playground.remember_template(self.pg.state,'Question',title='What if?',markdown='A caveat')
        self.pg.save(state)
        for key in ('tab','enter','source','escape'):
            self.t.key(key)
        self.assertEqual('playground-card', self.t.modal)
        for key in ('source','enter','keep'):
            self.t.key(key)
        self.assertIsNone(self.t.modal)
        state=self.pg.state
        source=state['cards'][0]['id']
        self.assertEqual('A caveat',state['cards'][0]['markdown'])
        state,other=playground.add_card(state,episode='local',ref='alternative',title='Alternative')
        owner=self.fixture.project.project_id
        link=playground.link_key(owner,state['links'][0])
        for kind,key in [('card',source),('card',other),('card','missing'),('other','C')]:
            with self.assertRaises(ContractError):
                playground.detach(state,link,project_id=owner,replacement=dict(kind=kind,id=key))
        self.t.key('left')
        self.assertEqual(('T',),self.app.selected_path)
