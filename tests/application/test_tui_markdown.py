"""Authored Markdown is readable without changing its stored scientific source."""
import unittest

from claimbranch.application.tui_model import cell_width


class MarkdownTests(unittest.TestCase):
    def render(self, text, width=40):
        from claimbranch.application.tui_markdown import render
        return list(render(text, width))

    def test_headings_emphasis_lists_and_quote_are_rendered(self):
        rows = self.render('### 해석\n\n**강한 주장**과 *단서*\n- 첫 근거\n- [ ] 추가 검증\n> 제한된 조건')
        text = '\n'.join(t for t, s in rows)
        self.assertIn('해석', text); self.assertNotIn('###', text)
        self.assertNotIn('**', text); self.assertIn('• 첫 근거', text)
        self.assertIn('[ ] 추가 검증', text); self.assertIn('│ 제한된 조건', text)
        self.assertTrue(any(style == 'md_bold' and '강한' in part for line, _ in rows for part, style in line.runs))

    def test_code_and_scientific_literals_do_not_become_emphasis(self):
        source = 'loss_per_seed = -0.0040\n\n```python\n  a = "**literal**"\n  print(a)\n```\n`x_y`'
        rows = self.render(source)
        text = '\n'.join(t for t, _ in rows)
        self.assertIn('loss_per_seed = -0.0040', text)
        self.assertIn('  a = "**literal**"', text)
        self.assertIn('x_y', text)
        self.assertTrue(any(style == 'md_code' for line, _ in rows for _, style in line.runs))

    def test_code_ticks_spaces_and_escaped_emphasis_survive_rendering(self):
        from claimbranch.application.tui_markdown import inline
        self.assertEqual([('a ` b * c', 'md_code')], inline('``a ` b * c``'))
        value = 'a     b  c'
        self.assertEqual(value, ''.join(t for t, _ in self.render('`' + value + '`', 4)))
        self.assertEqual('a ** b', ''.join(t for t, _ in inline(r'**a \** b**')))

    def test_header_only_or_irregular_table_does_not_drop_content(self):
        for source in ('| key | value |\n| --- | --- |',
                       '| key | value |\n| --- | --- |\n| a | b | c |'):
            rows = self.render(source, 8)
            text = ''.join(t for t, _ in rows)
            self.assertIn('value', text); self.assertIn('---', text)
            self.assertTrue(all(cell_width(t) <= 8 for t, _ in rows))

    def test_math_citations_and_paths_cannot_lose_scientific_characters(self):
        from claimbranch.application.tui_markdown import inline
        for value in ('a**2 + b**2', 'n = 2*3*4', '$p*q*r$', 'x^*b^*', '*a**',
                      r'$\{x \mid x>0\}$', r'C:\data\_raw', r'\\',
                      r'\[a_b * c*\]', r'\( *c* \)', r'\[', r'\]'):
            self.assertEqual(value, ''.join(t for t, _ in inline(value)), value)
        self.assertEqual('see [1] or docs (u)', ''.join(t for t, _ in inline('see [1] or [docs](u)')))

    def test_authored_headings_and_narrow_table_remain_distinguishable(self):
        rows = self.render('## Scope\n## Status: accepted')
        self.assertEqual('§ Scope', rows[0][0])
        self.assertEqual('§ Status: accepted', rows[1][0])
        rows = self.render('| Condition | Change |\n| --- | --- |\n| seed42 | -0.0040 |', 12)
        self.assertIn('Row 1', '\n'.join(t for t, _ in rows))
        self.assertIn('-0.0040', '\n'.join(t for t, _ in rows))
        self.assertIn('b|', ''.join(t for t, _ in self.render('a | b\n--- | ---\nx | b\\|', 40)))

    def test_monochrome_markdown_styles_and_long_line_rendering(self):
        from types import SimpleNamespace
        from claimbranch.application.tui import Terminal
        import time
        term = Terminal.__new__(Terminal)
        term.curses = SimpleNamespace(A_BOLD=1, A_DIM=2, A_REVERSE=4, A_UNDERLINE=8,
                                      has_colors=lambda: False)
        term.setup_styles()
        self.assertEqual(term.styles['lead'], term.styles['md_bold'])
        from claimbranch.core.graph_vocabulary import SCIENTIFIC_EDGE_TYPES
        self.assertTrue(set(SCIENTIFIC_EDGE_TYPES) <= term.styles.keys())
        started = time.monotonic()
        rows = self.render('scientific text ' * 12000, 72)
        self.assertGreater(len(rows), 2000)
        self.assertLess(time.monotonic() - started, 2)

    def test_links_show_destination_and_unsupported_markup_stays_literal(self):
        rows = self.render('[자료](https://example.test/a)\n<script>literal</script>\n**unfinished\n\\*not emphasis\\*', 80)
        text = '\n'.join(t for t, _ in rows)
        self.assertIn('자료 (https://example.test/a)', text)
        self.assertIn('<script>literal</script>', text)
        self.assertIn('**unfinished', text)
        self.assertIn('*not emphasis*', text)

    def test_table_values_remain_exact_at_wide_and_narrow_widths(self):
        source = '| 조건 | 변화 |\n| --- | --- |\n| seed42 | −0.0040 |\n| seed43 | +0.0100 |'
        for width in (16, 40, 72):
            rows = self.render(source, width)
            text = '\n'.join(t for t, _ in rows)
            self.assertIn('−0.0040', text); self.assertIn('+0.0100', text)
            self.assertIn('seed42', text); self.assertTrue(all(cell_width(t) <= width for t, _ in rows))

    def test_unicode_wrap_and_control_characters_are_safe(self):
        for width in (2, 16, 46):
            rows = self.render('**한글 근거** ' * 10 + '\x1b[31m\x07', width)
            self.assertTrue(all(cell_width(t) <= width for t, _ in rows))
            self.assertNotIn('\x1b', str(rows)); self.assertNotIn('\x07', str(rows))

    def test_reader_paints_inline_styles_but_raw_reading_is_literal(self):
        from claimbranch.application.tui import Frame
        from claimbranch.application.tui_reading import Reading
        from claimbranch.application.tui_markdown import paint
        doc = Reading([('Body', 'heading'), ('A **bounded** claim', 'markdown')], 30)
        doc.ensure(); frame = Frame(30, 3)
        paint(frame, 1, 0, *doc.rows[1], 30)
        self.assertIn('A bounded claim', frame.plain())
        self.assertEqual('md_bold', frame.cells[1][3][1])
        raw = Reading([('**exact source**', 'body')], 30); raw.ensure()
        self.assertEqual('**exact source**', raw.rows[0][0])

    def test_regular_node_reader_renders_source_without_mutating_it(self):
        from claimbranch.fixtures import replay_example
        from claimbranch.application.tui import compose
        from claimbranch.application.tui_model import TerminalWorkspace
        app = TerminalWorkspace(replay_example('manual', paper=True), ai_off=True)
        app.select('claim-comparison')
        source = '## 한계\n\n**방향만 지지**한다.\n- 다른 seed는 미검증'
        app.nodes[app.selected_id]['content']['statement'] = source
        app.open_view()
        text = compose(app, 120, 36).plain()
        self.assertIn('Statement', text); self.assertIn('방향만 지지', text)
        self.assertNotIn('**방향만 지지**', text)
        self.assertEqual(source, app.nodes[app.selected_id]['content']['statement'])
        app.mode = 'raw'
        self.assertIn('**방향만 지지**', str(app.detail()))


class MarkdownEditTests(unittest.TestCase):
    from application.test_graph_edits import GraphEditTests
    setUp = GraphEditTests.setUp

    def test_direct_section_edit_preview_record_and_reopen_preserve_markdown_and_origin(self):
        from collections import deque
        from types import SimpleNamespace
        from claimbranch.application.graph_edits import editable_record, prepare_edits
        from claimbranch.application.personal_project import PersonalProjectStore, PersonalProjectRecovery
        from claimbranch.application.personal_archive import personal_backup, split_personal_backup
        from claimbranch.application.tui_project import project_workspace
        from claimbranch.application.tui import Terminal, Buffer, Frame, compose
        from claimbranch.application.tui_graph_edit import graph_edit_ui
        original = editable_record(self.project, 'C')
        original['body']['statement'] = 'An AI-assisted initial claim.'
        project, _ = prepare_edits(self.project, [original], 'Selected synthetic AI wording.', 'ai')
        source = '## Limits\n\n**Rubric scores** do not establish writing quality.\n- 검증은 블라인드 평가로 진행'
        with PersonalProjectStore.create(self.work, project_id=project.project_id) as store:
            store.save(project, preview=self.preview)
            app = project_workspace(project)
            app.recovery = PersonalProjectRecovery(store, app, project)
            app.select('C'); app.open_view()
            term = Terminal.__new__(Terminal)
            term.app, term.modal = app, None
            term.screen = SimpleNamespace(getmaxyx=lambda: (36, 120))
            term.pending = deque(); term.curses = SimpleNamespace(flushinp=lambda: None)
            term.key('V'); ui = graph_edit_ui(term)
            opened_payload = store.load().payload
            self.assertEqual('statement', ui.fields[ui.field][0])
            keys = [name for name, _ in ui.fields]
            ui.fields[ui.field] = ('statement', Buffer(''))
            term.key('enter'); self.assertEqual('graph-edit-text', term.modal)
            term.key(('paste', source))
            cursor = ui.fields[ui.field][1].cursor
            term.key('\x10'); self.assertEqual('graph-edit-markdown', term.modal)
            preview = ui.draw(Frame(120, 36)).plain()
            self.assertIn('Statement', preview); self.assertIn('Rubric scores', preview)
            self.assertNotIn('**Rubric scores**', preview)
            for size in ((80, 24), (144, 42)):
                self.assertIsNotNone(ui.draw(Frame(*size)))
            term.key('escape'); self.assertEqual('graph-edit-text', term.modal)
            self.assertEqual(cursor, ui.fields[ui.field][1].cursor)
            self.assertEqual(keys, [name for name, _ in ui.fields])
            self.assertEqual(opened_payload, store.load().payload)
            term.key('escape')
            ui.fields[-1] = ('reason', Buffer('Clarify the limitation in my own words.'))
            term.key('keep'); ui.scroll = 100000; ui.draw(Frame(120, 36)); term.key('r')
            ui.draw(Frame(120, 36)); term.key(('paste', 'record')); term.key('enter')
            self.assertIsNone(term.modal)
            saved = store.load()
            self.assertEqual(source, editable_record(saved, 'C')['body']['statement'])
            self.assertEqual({'ai', 'human'}, {r['origin'] for r in saved.work.history.view('main')['graph_revisions']})
            restored = split_personal_backup(personal_backup(saved))
            reopened = project_workspace(restored); reopened.select('C'); reopened.open_view()
            self.assertEqual(source, reopened.nodes['C']['content']['statement'])
            self.assertIn('Rubric scores', compose(reopened, 120, 36).plain())
            self.assertEqual(project.work.history.commands, saved.work.history.commands[:-1])


if __name__ == '__main__':
    unittest.main()
