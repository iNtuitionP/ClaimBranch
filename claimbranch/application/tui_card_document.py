"""Edit one field inside the same reading card; other bodies remain documents."""
from .tui_model import wrap, cell_width, char_width, clip
from .tui_sections import document_label, PROSE_FIELDS
from .tui_markdown import render, paint


def editable_sections(editor):
    return list(range(len(editor.fields)))


class CardDocument:
    def __init__(self, editor):
        self.editor=editor
        self.offset=0
        self.follow=True
        self.visible=1
        self.total=0
        self.measure=40
        self.cache={}
        self.needs_placement = False

    def place(self, hit, column):
        _, card, field, value, offset, line = hit
        ui = self.editor
        if self is not card or value != ui.fields[field][1].text:
            return
        if getattr(ui,'plan_actions',None):
            ui.plan_actions.focus = None
        ui.field = field
        self.follow = True
        self.needs_placement = offset is None
        ui.card_notice = ''
        buf = ui.fields[field][1]
        if self.needs_placement:
            buf.cursor = 0
            self.guard(None)
            return
        # Both cells of a wide glyph belong to it. Skip combining marks
        # together with the preceding base character.
        for char in line:
            size = char_width(char)
            if column < size:
                break
            column -= size
            offset += 1
        buf.cursor = offset

    def guard(self, event):
        if not self.needs_placement:
            return False
        if event in ('left','right','up','down','home','end','escape','tab','backtab','shift-tab'):
            self.needs_placement = False
            self.editor.card_notice = ''
            return False
        if event in ('keep','ctrl-s','page-up','page-down','ctrl-p','ctrl-o','ctrl-g','\x07','\x10','\x14','source'):
            return False
        self.editor.card_notice = 'Markdown source shown · Click again or move the caret first'
        return True

    @staticmethod
    def literal_offsets(value, lines):
        # Track the complete sequence, never search for the first matching
        # word. Formatting can hide syntax or repeat a visible phrase.
        start = 0
        offsets = []
        for line in lines:
            if offsets and start < len(value) and value[start] == '\n':
                start += 1
            while start < len(value) and value[start].isspace() and not value.startswith(line, start):
                start += 1
            if not value.startswith(line, start):
                return [None] * len(lines)
            offsets.append(start)
            start += len(line)
        return offsets if not value[start:].strip() else [None] * len(lines)

    def scroll(self, amount):
        self.offset=max(0,min(max(0,self.total-self.visible),self.offset+amount))
        self.follow=False

    def measure_for(self,width,height):
        from .tui import panes
        areas=panes(self.editor.terminal.app,width,height)
        area=next((p for p in reversed(areas) if p[0]=='detail'),areas[-1])
        pane_width=area[3]
        padding=4 if width>=100 and pane_width>=34 else 0
        return min(72,pane_width-padding-8)

    def rendered(self,index,text,width):
        key=(text,width)
        cached=self.cache.get(index)
        if cached is None or cached[0]!=key:
            cached=(key,list(render(text,width)))
            self.cache[index]=cached
        return cached[1]

    def draw(self, frame, *, preview=False):
        from .tui import panes
        from .tui_presenters import source_signals
        ui=self.editor;app=ui.terminal.app
        candidates=[p for p in panes(app,frame.width,frame.height) if p[0]=='detail']
        _,x,y,w,h=candidates[-1] if candidates else panes(app,frame.width,frame.height)[-1]
        draft = getattr(ui, 'draft_label', None)
        if draft and not candidates:
            x,y,w,h=0,0,frame.width,frame.height-3
        heading=('CARD PREVIEW' if preview else 'EDIT CARD')+' · '+ui.fields[0][1].text
        if draft:
            heading = draft
            if w < 36:
                heading = heading.replace('experiment-plan','Plan').replace('scientific-edge','Link')
        x,y,w,h=frame.panel(x,y,w,h,heading,True)
        plan_actions = getattr(ui, 'plan_actions', None)
        if plan_actions:
            if w >= 43:
                frame.put(y,x+w-10,'Esc Back','muted')
                frame.card_actions.append((y,x+w-10,x+w-2,'escape'))
        elif ui.terminal.modal in ('graph-edit-text', 'draft-document'):
            left = x + 2
            compact = w < 36
            save = ui.save_label if draft else 'Review'
            for label, event, style in (
                ('[Back]' if compact else '[Back · Esc]', 'escape', 'muted'),
                (f'[{save}]' if compact else f'[{save} · Ctrl+S]', 'keep', 'selected_meta'),
            ):
                right = left + cell_width(label)
                if right <= x + w - 2:
                    frame.put(y+1,left,label,style)
                    frame.card_actions.append((y+1,left,right,event))
                left = right + 2
        measure=min(72,w-8);self.measure=measure
        inset=max(3,(w-measure)//2)
        body_x=x+inset
        content=ui.source_content()
        properties=[ui.record['kind'],ui.record['id']]
        if content.get('status'):properties.append(content['status'])
        if not plan_actions:
            frame.put(y+2,x+2,ui.context if draft else ' · '.join(properties)+' · Not recorded','muted',w-4)
        signals=list(source_signals(content))
        alerts=[]
        for text,style in signals:
            if text.startswith(('Source ·','Needs review ·')):
                alerts.extend((line,style) for line in wrap(text,measure))
        if len(alerts)>max(1,h-10):
            alerts=alerts[:max(0,h-11)]+[("More source notes · Ctrl+G","warning")]
        for i,(text,style) in enumerate(alerts):frame.put(y+3+i,body_x,text,style,measure)
        body_y=y+3+len(alerts)
        rows=[];cursor=None;active_start=0
        hits = {}
        for index in editable_sections(ui):
            name,buf=ui.fields[index];label=document_label(ui.record['kind'],name)
            if plan_actions:
                rows.extend(plan_actions.comparison(name,buf.text,label,measure))
            active=index==ui.field and not preview
            if active:
                active_start=len(rows)
                label = clip(label, measure-4)
                rows.append(('┌ '+label+' '+'─'*(measure-cell_width(label)-4)+'┐','accent','border'))
                if ui.choice_field():
                    cursor=(len(rows),2)
                    rows.extend((text,'body','input') for text in wrap(buf.text or 'None selected',measure-4))
                    rows.append(('Enter: choose from available values','muted','input'))
                else:
                    lines,row,col=buf.position(measure-4)
                    cursor=(len(rows)+row,col+2)
                    for text, start, _ in lines:
                        hits[len(rows)] = index, buf.text, start, text
                        rows.append((text, 'body', 'input'))
                rows.append(('└'+'─'*(measure-2)+'┘','accent','border'))
            else:
                rows.append((label,'heading','text'))
                first = len(rows)
                if buf.text:
                    if name in PROSE_FIELDS:
                        rows.extend((text,style,'render') for text,style in self.rendered(index,buf.text,measure))
                    else:rows.extend((text,'lead' if name=='title' else 'body','text') for text in wrap(buf.text,measure))
                else:rows.append(('Not yet written','muted','text'))
                if not preview:
                    lines = [text for text, _, _ in rows[first:]] if buf.text else ['']
                    for pos, (text, start) in enumerate(zip(lines, self.literal_offsets(buf.text, lines))):
                        hits[first+pos] = index, buf.text, start, text
            rows.append(('','body','text'))
        for text,style in signals:
            if text.startswith(('Source ·','Needs review ·')):continue
            rows.extend((line,style,'text') for line in wrap(text,measure))
        if plan_actions:
            plan_actions.claim_row = len(rows)
            if w < 45:
                rows.append(('AI · ' + plan_actions.plan.client, 'muted', 'text'))
            rows.append(('Claim to test' if plan_actions.inspection else 'Original claim', 'heading', 'text'))
            rows.extend((line,'body','text') for line in wrap(plan_actions.source,measure))
        if getattr(ui, 'writing', False):
            rows.extend((line, 'heading', 'text') for line in wrap('Linked manuscript · Read only', measure))
            rows.extend((line, 'muted', 'text') for line in wrap(ui.reference, measure))
            rows.append(('[Read TeX · Ctrl+G]', 'accent', 'source'))
        if not draft:rows.append(('Ctrl+G Source & history · Ctrl+O All fields','muted','text'))
        self.visible=max(1,h-5-len(alerts));self.total=len(rows)
        if self.follow and cursor:
            if cursor[0]<self.offset:self.offset=max(0,active_start)
            elif cursor[0]>=self.offset+self.visible:self.offset=cursor[0]-self.visible+1
        self.offset=max(0,min(self.offset,max(0,len(rows)-self.visible)))
        for i,(text,style,kind) in enumerate(rows[self.offset:self.offset+self.visible]):
            yy=body_y+i
            hit = hits.get(self.offset+i)
            if hit:
                pad = 2 if kind == 'input' else 0
                frame.card_actions.append((yy, body_x+pad, body_x+measure-pad, ('caret',self,*hit)))
            if kind=='input':
                frame.put(yy,body_x,'│','accent',1)
                frame.put(yy,body_x+2,text,style,measure-4)
                frame.put(yy,body_x+measure-1,'│','accent',1)
            elif kind == 'source':
                frame.put(yy,body_x,text,style,measure)
                frame.card_actions.append((yy,body_x,body_x+min(measure,cell_width(text)),'\x07'))
            elif kind=='render':paint(frame,yy,body_x,text,style,measure)
            else:frame.put(yy,body_x,text,style,measure)
        frame.cursor=None
        if cursor and not ui.choice_field() and self.offset<=cursor[0]<self.offset+self.visible:
            frame.cursor=(body_y+cursor[0]-self.offset,body_x+min(cursor[1],measure-3))
        frame.put(y+h-1,x+2,f'{self.offset+1}–{min(self.total,self.offset+self.visible)} / {self.total} · PgUp/PgDn scroll','muted',w-4)
        for yy in range(frame.height-3,frame.height):frame.fill(yy,0,frame.width,'canvas')
        if plan_actions:
            plan_actions.draw(ui,frame,rows,x,y,w,h)
            return frame
        action='Enter Choose' if ui.choice_field() else '/ Format' if ui.fields[ui.field][0] in PROSE_FIELDS else 'Type to edit'
        if draft:
            frame.put(frame.height-3,2,f'Ctrl+S {ui.save_label}   {action}   Esc Back','top_accent',frame.width-4)
            hint = 'Enter Choose' if ui.choice_field() else 'Enter New line'
            if ui.fields[ui.field][0] == 'title':
                hint = 'One line'
            if ui.writing:
                hint = 'Ctrl+G Read source'
            elif not ui.private and not ui.owner.native_edit and frame.width >= 67:
                hint += ' · Ctrl+O All fields'
            frame.put(frame.height-2,2,'Tab / Shift+Tab Sections · ' + hint,'top_muted',frame.width-4)
            warning = getattr(app,'recovery_error',None) or ui.card_notice or ui.fields[ui.field][1].notice
            frame.put(frame.height-1,2,warning or ui.status,'top_warning' if warning else 'top_muted',frame.width-4)
            return frame
        frame.put(frame.height-3,2,'Ctrl+S Review changes   '+action+'   Esc Back','top_accent',frame.width-4)
        frame.put(frame.height-2,2,'Tab Next section · Ctrl+P Preview · Ctrl+O All fields · Ctrl+G History','top_muted',frame.width-4)
        notice=ui.fields[ui.field][1].notice or ui.card_notice
        previous = getattr(app.recovery,'previous_input',None)
        retained = getattr(app,'card_edits',{}).get(ui.key)
        checkpointed = bool(retained and previous and retained in previous[1].get('card_edits',()))
        status = ('Draft saved privately · No recorded change' if checkpointed else
                  'Session only · No recorded change')
        failure = getattr(app,'recovery_error',None)
        frame.put(frame.height-1,2,failure or notice or status,'top_warning' if failure else 'top_muted',frame.width-4)
        return frame


class DraftDocument:
    """Shared card surface. The existing owners still validate and save their own work."""

    writing = False
    plan_actions = None
    choices = {'claim_id', 'parent_ids', 'observation_ids', 'role',
               'source_id', 'target_id', 'edge_type'}

    def __init__(self, owner, *, private=False, back=None):
        self.owner = owner
        self.terminal = t = owner.terminal
        self.private = private
        self.back = back
        self.card_notice = ''
        self.slash = None
        self.card = CardDocument(self)
        self.save_label = 'Save draft'
        if private:
            self.record = {'id': owner.card_key, 'kind': 'idea'}
            self.field = 1
            self.initial_type = owner.type_id
            pending = owner.pending_cards.get((owner.scope, owner.card_key))
            if pending:
                t.buffers, owner.type_id, self.initial_type = pending
            self.fields = list(zip(('title','markdown'), t.buffers))
            self.draft_label = 'PRIVATE IDEA'
            self.private_context()
        else:
            self.record = owner.record
            self.fields = [(name, self.buffer(name)) for name in owner.fields]
            self.field = next(i for i, (name, _) in enumerate(self.fields) if name in PROSE_FIELDS)
            t.buffers = [buf for _, buf in self.fields]
            proposal = owner.native_edit
            kind = self.record['kind']
            target = self.record['body'].get('claim_id')
            if proposal:
                from .native_graph_proposals import NativePlan
                from .tui_inline_plan import PlanActions
                if isinstance(proposal, NativePlan) and back is None:
                    self.plan_actions = PlanActions(self, proposal)
                self.save_label = 'Compare'
                self.draft_label = 'AI PROPOSAL · ' + kind
                if self.plan_actions:
                    self.draft_label = 'AI PROPOSAL · Unrun plan'
                self.context = ('Would test @' + target if target else 'Cited @' + proposal.owner[2])
            else:
                origin = (owner.work.origins.get(self.record['id'])
                          or t.app.paper.origin_for(self.record['id']))
                ai = origin and origin.ai_influenced
                self.draft_label = ('AI DRAFT' if ai else 'DRAFT') + ' · ' + kind
                self.origin_hint = 'AI source retained · ' if ai else ''
                self.draft_context()
        t.document = self
        t.app._draft_document_open = True
        t.modal = 'draft-document'

    def draft_context(self):
        target = self.record['body'].get('claim_id')
        self.context = self.origin_hint + ('Tests @' + target if target else self.record['id'])

    def private_context(self):
        label = next((item['name'] for item in self.owner.state['types']
                      if item['id'] == self.owner.type_id), 'No type')
        self.context = f'Ctrl+T Type · {label}'

    def buffer(self, name):
        from .tui import Buffer
        from .tui_candidates_ui import field_value
        value = field_value(self.record['body'], name)
        return Buffer(', '.join(value) if isinstance(value, list) else value or '')

    def choice_field(self):
        return self.fields[self.field][0] in self.choices

    def source_content(self):
        return {}

    @property
    def status(self):
        if not self.private and self.owner.native_edit:
            return 'Session only · Compare with original before saving'
        if self.private:
            changed = self.owner.type_id != self.initial_type or any(
                buf.text != buf.initial for _, buf in self.fields)
            if changed:
                return 'Session edits · Ctrl+S to save privately'
        elif self.record != self.owner.work.records.get(self.record['id']):
            return 'Unfinished · Ctrl+S to keep draft'
        return 'Private draft · No recorded change'

    def draw(self, frame):
        if frame.width < 48 or frame.height < 18:
            frame.put(0, 0, 'Esc Back · Resize to 48 × 18 to edit', 'warning')
            return frame
        self.card.draw(frame)
        if self.slash:
            frame.card_actions.clear()
            self.slash.draw(frame)
        return frame

    def resume_picker(self):
        for i, (name, _) in enumerate(self.fields):
            if name in self.choices:
                self.fields[i] = name, self.buffer(name)
        if not self.owner.native_edit:
            self.draft_context()
        self.terminal.modal = 'draft-document'
        self.card.follow = True

    def leave(self, save):
        t, owner = self.terminal, self.owner
        if self.private:
            changed = any(buf.text != buf.initial for _, buf in self.fields) or owner.type_id != self.initial_type
            if save:
                from claimbranch.core.canonical import ContractError
                if owner.scope != owner.owner() or owner.state != owner.expected:
                    raise ContractError('Work changed. Reopen this card before saving.')
                current = next((v for v in owner.state['cards'] if v['id'] == owner.card_key), None)
                if not current or (current['title'], current['markdown'], current['type_id']) != (
                        t.buffers[0].initial, t.buffers[1].initial, self.initial_type):
                    raise ContractError('Private card changed. Your session edits were retained.')
                if changed:
                    owner.keep_card()
            elif changed:
                owner.pending_cards[owner.scope, owner.card_key] = t.buffers, owner.type_id, self.initial_type
            if save or not changed:
                owner.pending_cards.pop((owner.scope, owner.card_key), None)
            owner.integrated = False
            t.modal = None
        elif owner.native_edit:
            owner.return_native()
            if not save:
                t.modal = self.back
        elif save and owner.work.records.get(self.record['id']) != self.record:
            t.modal = 'candidate-form'
            owner.key('keep')
        else:
            owner.retain()
            if self.back == 'candidate-list':
                owner.open('list')
                items = list(owner.items())
                if self.record['id'] in items:
                    owner.index = items.index(self.record['id'])
            else:
                t.modal = self.back
        t.app._draft_document_open = False
        t.document = None
        t.buffers = []

    def dispatch(self, event):
        from claimbranch.core.canonical import ContractError
        from .tui_candidates_ui import set_field
        from .tui_markdown_menu import MarkdownMenu, blank_line
        t = self.terminal
        height, width = t.screen.getmaxyx()
        if (width < 48 or height < 18) and event != 'escape':
            return
        if self.plan_actions and not self.slash and self.plan_actions.handle(self,event):
            return
        if self.card.guard(event):
            return
        self.card_notice = ''
        name, buf = self.fields[self.field]
        old = buf.text
        try:
            self.card.follow = True
            if self.slash:
                if not self.slash.key(event):
                    self.slash = None
            elif event in ('escape', 'keep', 'ctrl-s'):
                self.leave(event != 'escape')
                return
            elif event in ('tab', 'backtab', 'shift-tab'):
                self.field = (self.field + (1 if event == 'tab' else -1)) % len(self.fields)
            elif event in ('page-up', 'page-down'):
                self.card.scroll(self.card.visible * (1 if event == 'page-down' else -1))
            elif event == 'source' and not self.private and not self.owner.native_edit:
                self.owner.index = self.field
                t.modal = 'candidate-form'
                t.document = None
                t.buffers = []
                t.app._draft_document_open = False
            elif self.private and not self.writing and event == '\x14':
                types = [None, *(item['id'] for item in self.owner.state['types'])]
                self.owner.type_id = types[(types.index(self.owner.type_id) + 1) % len(types)]
                self.private_context()
            elif self.choice_field():
                if event == 'enter':
                    self.owner.index = self.field
                    self.owner.edit_field()
                else:
                    self.card_notice = 'Enter to choose an available value'
            elif event == '/' and name in PROSE_FIELDS and blank_line(buf):
                self.slash = MarkdownMenu(buf, kind=self.record['kind'])
            elif name == 'title' and (event == 'enter' or
                    isinstance(event, tuple) and event[0] == 'paste' and '\n' in event[1]):
                self.card_notice = 'Title is one line · Tab to body'
            else:
                buf.key(event, self.card.measure - 4)
            if not self.private and old != buf.text:
                set_field(self.record['body'], name, buf.text)
                self.owner.retain()
        except (ContractError, OSError, ValueError) as error:
            t.modal = 'draft-document'
            self.card_notice = str(error)
            if not self.writing:
                self.owner.notice = self.card_notice


class WritingDocument(DraftDocument):
    """Project-private prose for a stable manuscript anchor, separate from its TeX binding."""

    writing = True
    private = True
    back = None
    save_label = 'Save draft'
    source_open = False
    names = ('title', 'description', 'manuscript_draft')

    def __init__(self, terminal, key, *, title_first):
        from .tui import Buffer
        from .paper_storage_codec import decode
        self.terminal = terminal
        app = terminal.app
        self.recovery = app.recovery
        project = self.recovery.project
        self.record = {'id': key, 'kind': 'manuscript-anchor'}
        self.draft_label = f'{app.node_label(key)} · PRIVATE WRITING'
        self.context = 'Ctrl+G · Read-only TeX'
        node = app.nodes[key]['content']
        self.source = node.get('source') or decode(project.payload)['associations'][-1]
        name = bytes.fromhex(self.source['manuscript']).decode('utf-8', errors='replace')
        self.reference = f'{name} · @{key}'
        if 'block' in node:
            self.reference += ' · V from map to review registered links'
        self.pending = terminal.__dict__.setdefault('pending_writing', {})
        self.identity = self.recovery, key
        self.original = project.writing_card(key)
        if self.identity in self.pending:
            self.original, buffers = self.pending[self.identity]
        else:
            buffers = [Buffer(self.original.get(field, '')) for field in ('title','description','markdown')]
        self.fields = list(zip(self.names, buffers))
        self.field = 0 if title_first else 2
        self.card = CardDocument(self)
        self.slash = None
        self.card_notice = ''
        terminal.buffers = buffers
        terminal.document = self
        app._draft_document_open = True
        terminal.modal = 'draft-document'

    @property
    def dirty(self):
        return any(buf.text != buf.initial for _, buf in self.fields)

    @property
    def status(self):
        if self.dirty:
            return 'Unsaved · Ctrl+S saves privately. TeX stays read only.'
        return 'Private draft · TeX stays read only.' if self.original else 'New draft · TeX stays read only.'

    def leave(self, save):
        from claimbranch.core.canonical import ContractError
        t, key = self.terminal, self.record['id']
        app = t.app
        if save and self.dirty:
            if (app.recovery is not self.recovery or app.selected_id != key or app.ref != 'main'
                    or self.recovery.project.writing_card(key) != self.original):
                raise ContractError('Writing target changed. Edits retained in this session.')
            title, description, body = (buf.text for _, buf in self.fields)
            if len(title) > 240:
                raise ContractError('Title exceeds 240 characters. Shorten it before saving.')
            for label, text in (('Description', description), ('Draft', body)):
                if len(text.encode('utf-8')) > 16_384:
                    raise ContractError(f'{label} exceeds 16,384 UTF-8 bytes. Shorten it before saving.')
            self.recovery.save(app)
            candidate = self.recovery.project.with_writing_card(
                key, title=title, description=description, markdown=body)
            self.recovery._write_checkpoint(candidate)
            app.message = 'Private writing saved · Manuscript unchanged'
        if not save and self.dirty:
            self.pending[self.identity] = self.original, t.buffers
            app.message = 'Writing kept in this session · Reopen and save before quitting'
        else:
            self.pending.pop(self.identity, None)
        app._draft_document_open = False
        t.document = t.modal = None
        t.buffers = []

    def read_source(self):
        from claimbranch.core.canonical import ContractError
        from .manuscript_anchors import read_binding
        try:
            current, block = read_binding(self.source)
            if current != self.source:
                return 'Source changed. Check the paper connection before reading this passage.'
            return block.decode('utf-8') or '(Empty passage)'
        except (ContractError, OSError, UnicodeError):
            return 'Source unavailable. Your private draft remains editable.'

    def dispatch(self, event):
        if self.source_open:
            if event in ('escape','\x07'):
                self.source_open = False
                self.card.follow = True
            elif event in ('up','down','page-up','page-down','home','end'):
                amount = {'up':-1,'down':1,'page-up':-self.source_height,'page-down':self.source_height,
                          'home':-len(self.lines),'end':len(self.lines)}[event]
                self.source_offset = max(0, min(max(0,len(self.lines)-self.source_height),
                                               self.source_offset + amount))
            return
        if event == '\x07' and not self.slash:
            self.source_open = True
            self.source_offset = 0
            self.source_height = 1
            from .tui import Buffer
            self.source_buffer = Buffer(self.read_source())
            self.source_width = 0
            self.lines = []
            return
        super().dispatch(event)

    def draw(self, frame):
        if not self.source_open:
            return super().draw(frame)
        from .tui import panes
        frame.cursor = None
        frame.card_actions.clear()
        if frame.width < 48 or frame.height < 18:
            frame.put(0,0,'Esc Back · Resize to read','warning')
            return frame
        area = next((p for p in panes(self.terminal.app,frame.width,frame.height) if p[0]=='detail'),
                    ('detail',0,0,frame.width,frame.height-3))
        _,x,y,w,h = area
        x,y,w,h = frame.panel(x,y,w,h,'TEX · READ ONLY',True)
        if self.source_width != w:
            self.source_width = w
            self.lines = [line for line, _, _ in self.source_buffer.segments(w-4)]
        self.source_height = max(1,h-4)
        self.source_offset = min(self.source_offset,max(0,len(self.lines)-self.source_height))
        frame.put(y+1,x+2,'[Esc Back]', 'accent')
        frame.card_actions.append((y+1,x+2,x+12,'escape'))
        frame.put(y+2,x+2,self.reference,'muted',w-4)
        for i,line in enumerate(self.lines[self.source_offset:self.source_offset+self.source_height]):
            frame.put(y+3+i,x+2,line,'body',w-4)
        for row in range(frame.height-3,frame.height):
            frame.fill(row,0,frame.width,'canvas')
        frame.put(frame.height-3,2,'Esc Back to writing · ↑↓ / PgUp PgDn Read','top_accent',frame.width-4)
        frame.put(frame.height-2,2,'Snapshot at open · Read only · Private draft kept separately','top_muted',frame.width-4)
        return frame
