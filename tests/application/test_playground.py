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
