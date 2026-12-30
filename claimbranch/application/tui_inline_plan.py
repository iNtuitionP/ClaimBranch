"""Plan-specific actions on the shared editable card."""

from copy import deepcopy
from dataclasses import replace

from claimbranch.core.canonical import ContractError, canonical_bytes

from .inline_plan import finish_plan, inspect_plan
from .tui_model import cell_width, wrap


class PlanActions:
    buttons = ('discard-plan', 'keep', 'add-plan')

    def __init__(self, doc, plan):
        self.plan = plan
        self.focus = None
        self.discarding = False
        self.painted = None
        self.ready = False
        self.problem = ''
        self.seen = set()
        self.inspection = None
        self.original = plan.amendment['body']
        self.source = plan.target['fields']['statement']
        try:
            # A partial edit can be resumed. Validate the original link once
            # here and the final edited record again on explicit activation.
            self.inspection = inspect_plan(doc.terminal.app, plan, plan.amendment)
        except (ContractError, ValueError) as error:
            self.problem = str(error)

    def comparison(self, name, text, label, width):
        from .tui_candidates_ui import field_value

        original = field_value(self.original, name)
        if original == text:
            return []
        return [
            ('AI original · ' + label, 'warning', 'text'),
            *((line, 'muted', 'text') for line in wrap(original, width)),
        ]

    def draw(self, doc, frame, rows, x, y, w, h):
        app, card = doc.terminal.app, doc.card
        size = frame.height, frame.width
        # Count only content actually rendered on the same comparison.
        basis = (size, doc.field, doc.record, len(rows), card.measure)
        if self.painted != basis:
            self.painted = deepcopy(basis)
            self.seen.clear()
        # A menu can cover the metric or target. Require a clear paint
        # after closing it before a queued activation can record the plan.
        if not doc.slash:
            self.seen.update(range(card.offset, min(len(rows), card.offset + card.visible)))
        missing = next((i for i, r in enumerate(rows) if r[0].strip() and i not in self.seen), None)
        self.ready = not doc.slash and missing is None and self.inspection is not None
        target = self.plan.owner[2]
        alias = app.node_label(target) if target in app.nodes else target
        label = 'tests → ' + alias
        if target not in frame.graph_hits and cell_width(label) + 13 <= w - 4:
            label = '[' + label + ' ↓]'
            frame.card_actions.append((y + 2, x + 2, x + 2 + cell_width(label), 'show-plan-claim'))
        frame.put(y + 2, x + 2, label + '  ·  Unrun', 'plan', w - 4)
        if w >= 45:
            client = self.plan.client
            frame.put(y + 2, x + w - 2 - min(18, cell_width(client)), client, 'muted', 18)
        if self.focus or self.discarding:
            frame.cursor = None

        def button(row, col, label, action, style='selected'):
            if action and action == self.focus:
                label = '›' + label[1:]
                style = 'selected_meta'
            frame.put(row, col, label, style)
            if action:
                frame.card_actions.append((row, col, col + cell_width(label), action))

        frame.fill(y + h - 1, x, w, 'body')
        if card.offset:
            button(y + h - 1, x + 2, '↑ PgUp', 'page-up', 'accent')
        if card.offset + card.visible < card.total:
            button(y + h - 1, x + w - 13, 'More ↓ PgDn', 'page-down', 'accent')
        row = frame.height - 2
        left = frame.width - 45
        if self.discarding:
            self.discard_shown = True
            button(row, left, ' Cancel ', 'escape')
            button(row, left + 22, ' Discard proposal ', 'confirm-discard', 'warning')
            frame.put(
                row - 1, 2, 'Discard edits? d Discard · Esc Cancel', 'top_warning', frame.width - 4
            )
            return
        button(row, left, ' Discard ', 'discard-plan')
        button(row, left + 11, ' Save draft ', 'keep')
        button(
            row,
            left + 25,
            '  + Add to graph  ',
            'add-plan' if self.ready else None,
            'plan_primary' if self.ready else 'muted',
        )
        help_text = '← → Actions   Enter Choose' if self.focus else 'Tab Fields   Esc Back'
        if left >= 60 and not self.focus:
            help_text = 'Tab Fields   Ctrl+S Save draft   Esc Back'
        frame.put(row if left >= 31 else row - 1, 2, help_text, 'top_accent', frame.width - 4)
        status = 'Adds one unrun test of ' + alias + '. Claim and decision unchanged.'
        if missing is not None:
            direction = 'PgUp' if missing < card.offset else 'PgDn'
            status = 'Review remaining details with ' + direction + ' before adding.'
        notice = (
            getattr(app, 'recovery_error', None)
            or doc.card_notice
            or self.problem
            or doc.fields[doc.field][1].notice
        )
        frame.put(
            row + 1, 2, notice or status, 'top_warning' if notice else 'top_muted', frame.width - 4
        )
        if left >= 31:
            frame.put(
                row - 1,
                2,
                'Ctrl+G Source   Shift+Tab from first field for actions',
                'top_muted',
                frame.width - 4,
            )

    def handle(self, doc, event):
        t = doc.terminal
        if self.discarding:
            self.discarding = False
            if (event == 'confirm-discard' or (event == 'd' and self.discard_shown)) and (
                t.native_plans.get(self.plan.id) == self.plan and t.native_plan_id == self.plan.id
            ):
                doc.leave(False)
                t.native_plans.pop(self.plan.id, None)
                t.native_plan_edits.pop(self.plan.id, None)
                t.app.message = 'Proposal discarded · Graph unchanged'
            return True
        if event in ('ctrl-g', '\x07'):
            doc.leave(True)
            return True
        if event == 'show-plan-claim':
            self.focus = None
            doc.card.scroll(self.claim_row - doc.card.offset)
            return True
        backwards = event in ('backtab', 'shift-tab')
        if self.focus:
            if event in ('left', 'right'):
                step = 1 if event == 'right' else -1
                self.focus = self.buttons[(self.buttons.index(self.focus) + step) % len(self.buttons)]
                return True
            if event == 'enter':
                event = self.focus
            self.focus = None
            if event in ('escape', 'tab') or backwards:
                return True
        elif backwards and doc.field == 0:
            self.focus = 'keep'
            return True
        if event == 'discard-plan':
            self.discarding = True
            self.discard_shown = False
            return True
        if event not in ('keep', 'ctrl-s', 'add-plan'):
            return False
        if (
            not self.painted
            or self.painted[:3] != (t.screen.getmaxyx(), doc.field, doc.record)
            or t.native_plan_id != self.plan.id
        ):
            doc.card_notice = 'Review the current card before saving.'
            return True
        add = event == 'add-plan'
        if not self.inspection or (add and not self.ready):
            doc.card_notice = self.problem or 'Read the remaining details before adding.'
            return True
        app = t.app
        try:
            actual = replace(self.inspection, record=canonical_bytes(doc.record))
            finish_plan(t, actual, doc.record, add=add)
        except (ContractError, OSError, ValueError) as error:
            if self.plan.id in t.native_plans:
                doc.card_notice = str(error)
                return True
            app.message = (
                'Reopen to check the plan before retrying.'
                if getattr(app.recovery, '_reopen_error', None)
                else 'Saved in Drafts only · ' + str(error)
            )
        else:
            if add:
                if getattr(app, 'argument', None):
                    app.argument.tree_focus = False
                    app.argument.follow = True
                app.message = (
                    'Plan added · '
                    + app.node_label(self.plan.id)
                    + ' tests '
                    + app.node_label(self.plan.owner[2])
                    + ' · Unrun · decision unchanged'
                )
            else:
                app.message = 'Saved in Drafts · Graph unchanged'
        doc.owner.native_edit = None
        app._draft_document_open = False
        t.modal = t.document = None
        t.buffers = []
        return True
