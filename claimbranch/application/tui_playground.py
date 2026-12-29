"""Project-local template library and an exploratory branch graph."""

from copy import deepcopy

from claimbranch.core.canonical import ContractError
from . import playground
from .tui_model import TerminalWorkspace, wrap
from .tui_retention import personal


def available(app):
    return personal(app) and app.paper.history.schema_version in (4, 5, 14, 18)


class PlaygroundUI:
    def __init__(self, terminal):
        self.terminal = terminal
        self._project = None
        self.template_edits = {}
        self.histories = {}
        self.buffers = {}
        self.pending_cards = {}
        self.format_menu = None
        self.return_buffer = None
        self.scope = None
        self.integrated = False

    @property
    def app(self):
        return self.terminal.app

    @property
    def state(self):
        project = self.app.recovery.project
        if self._project is not project:
            self._state = project.playground or playground.empty_playground()
            self._project = project
        return self._state

    def open(self, *, branch=False, title=''):
        if not available(self.app):
            raise ContractError('Open a saved personal paper to use templates.')
        self.scope = self.owner()
        self.integrated = False
        self.return_buffer = None
        self.origin = self.terminal.modal
        self.parent_buffers = self.terminal.buffers
        self.subject = self.app.episode_id, self.app.ref, self.app.selected_id
        self.title = title
        self.page = 'branches' if branch else 'templates'
        self.anchor = playground.record_reference(self.subject[2]) if branch else None
        self.card_key = None
        self.connect_key = None
        self.notice = ''
        self.index = 0
        self.terminal.modal = 'playground-library'

    def owner(self):
        return (self.app.recovery.project.project_id, self.app.episode_id, self.app.ref, self.app.recovery)

    @property
    def has_pending_edits(self):
        # Keep the buffer available for undo, but a removed idea is no
        # longer a live draft the researcher can open before quitting.
        if not self.pending_cards:
            return False
        current = {item['id'] for item in self.state['cards']}
        return any(key in current for _, key in self.pending_cards)

    def history(self):
        from .tui_private_graph import History
        return self.histories.setdefault(self.owner(),History())

    def undo(self, *, redo=False):
        self.history().move(self.owner(), self.state, self.write, redo)
        self.app.message='Private change redone.' if redo else 'Private change undone.'

    def save(self,state):
        from .tui_private_graph import Patch
        if self.scope and self.scope != self.owner():
            raise ContractError('The project or graph changed. Reopen this card.')
        patch=Patch.between(self.owner(), self.state, state)
        self.write(state)
        self.history().remember(patch)

    def write(self, state):
        recovery = self.app.recovery
        recovery.save(self.app)
        expected = recovery.project
        candidate = expected.with_playground(state)
        recovery.store.verify_unchanged()
        recovery._write_checkpoint(candidate)
        self.notice = 'Saved in this project.'

    def choices(self):
        return self.state[self.page]

    def use(self, item):
        if self.page == 'types':
            self.name_form('Rename type', item['name'], item['id'])
        elif self.page == 'branches':
            self.branch = item
            self.scroll = 0
            if self.anchor is None:
                self.anchor = playground.record_reference(self.subject[2])
            self.terminal.modal = 'playground-branch'
        else:
            self.card_form(title=self.title or item['title'], markdown=item['markdown'], type_id=item['type_id'])

    def name_form(self, operation, current='', key=None):
        from .tui import Buffer
        self.operation = operation
        self.existing = key
        self.terminal.buffers = [Buffer(current)]
        self.terminal.modal = 'playground-name'

    def card_form(self, *, title='', markdown='', type_id=None, key=None):
        from .tui import Buffer
        self.card_key = key
        self.type_id = type_id
        self.field = 0 if not title else 1
        self.terminal.buffers = [Buffer(title), Buffer(markdown)]
        self.terminal.modal = 'playground-card'

    def build_graph(self, selected):
        if getattr(self.app,'argument',None) and self.app.lens=='argument' and self.app.navigation=='graph':
            if self.return_buffer:
                self.buffers.pop(self.return_buffer,None)
                self.return_buffer=None
            self.finish(selected if selected not in self.app.nodes else None)
            return
        state = self.state
        episode, ref, _ = self.subject
        base = self.app.paper.service.query(ref, episode_id=episode)
        graph = TerminalWorkspace(self.app.paper.history, ai_off=True)
        graph.switch_context(episode, ref)
        graph.view = deepcopy(base)
        cards = [item for item in state['cards'] if (item['episode'], item['ref']) == (episode, ref)]
        types = {row['id']: row['name'] for row in state['types']}
        graph._kind_overrides = {card['id']: types.get(card['type_id'], 'Card') for card in cards}
        graph.view['nodes'] += [dict(id=card['id'], kind='interpretation', draft=True,
                                     content=dict(title=card['title'], statement=card['markdown'] or card['title']))
                                for card in cards]
        graph.nodes = {node['id']: node for node in graph.view['nodes']}
        for index, link in enumerate(state['links']):
            a, b = link['source']['id'], link['target']['id']
            if (link['episode'], link['ref']) == (episode, ref) and a in graph.nodes and b in graph.nodes:
                graph.view['relations'].append(dict(key=f'playground-link-{index}', source_id=a, target_id=b,
                                                    type='related-to', scientific=False, draft=True, rationale=''))
        graph.projection_only = True
        graph.collapsed.clear()
        graph._build_outline()
        graph.select(selected, remember=False)
        self.graph = graph
        self.terminal.modal = 'playground-graph'

    def keep_card(self):
        t = self.terminal
        title, markdown = (buffer.text for buffer in t.buffers)
        if self.card_key:
            key = self.card_key
            saved = playground.change_card(self.state, key, title=title, markdown=markdown, type_id=self.type_id)
        else:
            episode, ref, _ = self.subject
            saved, key = playground.add_card(self.state, episode=episode, ref=ref, title=title,
                                             markdown=markdown, type_id=self.type_id)
            if self.anchor:
                saved = playground.attach_card(saved, key, self.anchor, record_ids=self.app.nodes, attachment=True)
        self.save(saved)
        if self.origin == 'candidate-quick-card':
            from .tui_candidates_ui import candidates_ui
            editor = candidates_ui(t)
            editor.quick_buffers.pop(editor.quick_owner, None)
            editor.quick_title = None
            self.origin = None
            self.parent_buffers = []
        if self.integrated:
            self.finish(key)
        else:
            self.build_graph(key)

    def finish(self,key):
        self.terminal.buffers=[]
        self.terminal.modal=None
        self.app.argument.overlay.view(self.app)
        self.app.argument.overlay.choose(key)
        self.app.message='Private draft saved · Ctrl+_ Undo · Ctrl+Y Redo' if key else 'Private graph · Ctrl+_ Undo · Ctrl+Y Redo'
        self.integrated=False

    def start(self,action):
        self.open(branch=action=='candidate:branch')
        self.integrated=True
        ui=self.app.argument
        ui.overlay.view(self.app)
        key=ui.overlay.selected(self.app)
        self.card_key=key
        self.anchor=playground._card_reference(key) if key else playground.record_reference(self.app.selected_id)
        self.link=None
        if action in ('candidate:new-kind','candidate:branch'):
            self.branch_mode=action=='candidate:branch'
            self.card_form()
            self.quick=True
            self.index=-1
            self.buffer_key=(self.scope, self.anchor['kind'], self.anchor['id'],self.branch_mode)
            if self.buffer_key in self.buffers:
                self.terminal.buffers,self.type_id=self.buffers[self.buffer_key]
        elif action=='promote':
            from .tui_adoption import Adoption
            self.adoption=Adoption(self.terminal,key)
            self.terminal.modal='playground-adopt'
        elif action=='edit':
            card=next(c for c in self.state['cards'] if c['id']==key)
            self.card_form(title=card['title'],markdown=card['markdown'],type_id=card['type_id'],key=key)
            self.quick=False
            from .tui_card_document import DraftDocument
            DraftDocument(self, private=True)
        elif action in ('template','branch-template'):
            self.integrated=False
            self.name_form('Save branch template' if action=='branch-template' else 'Save card template')
        elif action=='delete':
            self.terminal.modal='playground-remove'
        elif action in ('candidate:connect','links'):
            self.terminal.modal='playground-target' if action=='candidate:connect' else 'playground-links'
        self.expected=self.state

    def private_key(self,event):
        t=self.terminal
        mode=t.modal
        if event=='escape':
            if mode=='playground-branch':
                self.index=-1
                t.modal='playground-card'
                return
            if mode=='playground-card' and self.quick:
                self.buffers[self.buffer_key]=(t.buffers,self.type_id)
            if mode=='playground-target' and self.link:
                self.link=None
                t.modal='playground-links'
                return
            t.modal=None
            t.buffers=[]
            self.integrated=False
            return
        if self.scope!=self.owner() or self.state!=self.expected:
            raise ContractError('Work changed. Close this form and open it again.')
        if mode=='playground-remove':
            if event in ('enter','remove'):
                self.save(playground.remove_card(self.state,self.card_key,episode=self.app.episode_id,ref=self.app.ref))
                self.finish(None)
            return
        items=self.private_items(mode)
        if event in ('up','down') and (mode in ('playground-links','playground-target') or mode=='playground-card' and self.quick and self.field==0):
            self.index=max(-1 if mode=='playground-card' else 0,min(len(items)-1,self.index+(1 if event=='down' else -1)))
            return
        if isinstance(event,str) and event.startswith('pick:'):
            self.index=int(event[5:])
            event='enter'
        item=items[self.index] if 0<=self.index<len(items) else None
        if mode=='playground-card':
            if self.quick and self.field==0 and t.buffers[1].text and self.index>=0 and event=='enter':
                self.notice='Keep your Markdown before choosing a different template.'
                self.index=-1
                return
            if self.quick and self.field==0 and item and event=='enter':
                kind,row,_=item
                if kind=='builtin':
                    from .tui_candidates_ui import candidates_ui
                    editor=candidates_ui(t)
                    editor.quick_title=t.buffers[0]
                    editor.quick_owner=self.app.review.key
                    editor.open('new-kind')
                    editor.index=row
                    editor.key('enter')
                    self.integrated=False
                    self.buffers.pop(self.buffer_key,None)
                    return
                if kind=='branch':
                    self.branch=row
                    self.scroll=0
                    t.modal='playground-branch'
                elif kind=='type':
                    self.type_id=row['id']
                elif kind=='template':
                    self.card_form(title=t.buffers[0].text or row['title'],markdown=row['markdown'],type_id=row['type_id'])
                self.index=-1
                return
            if self.quick and event=='source':
                self.buffers[self.buffer_key]=(t.buffers,self.type_id)
                t.buffers=[]
                t.modal=None
                anchor=self.anchor
                self.open(branch=self.branch_mode,title=self.buffers[self.buffer_key][0][0].text)
                self.anchor=anchor
                self.return_buffer=self.buffer_key
                return
            if event=='keep' or event=='enter' and self.field==0:
                self.keep_card()
                if self.quick:self.buffers.pop(self.buffer_key,None)
                return
            return self.form_key(event)
        if mode=='playground-branch':
            if event in ('enter','keep'):
                value,root=playground.instantiate_branch(self.state,self.branch['id'],episode=self.app.episode_id,
                    ref=self.app.ref,anchor=self.anchor,record_ids=set(self.app.nodes))
                self.save(value)
                self.finish(root)
            elif event in ('page-up','page-down','up','down'):
                self.scroll=max(0,self.scroll+{'up':-1,'down':1,'page-down':8,'page-up':-8}[event])
            return
        if not item:return
        _,row,_=item
        project=self.scope[0]
        if mode=='playground-links':
            key=playground.link_key(project,row)
            if event in ('delete','x'):
                self.save(playground.detach(self.state,key,project_id=project))
                self.finish(self.card_key)
            elif event=='enter':
                self.link=key
                t.modal='playground-target'
                self.index=0
        elif mode=='playground-target' and event=='enter':
            if self.link:
                state=playground.detach(self.state,self.link,project_id=project,replacement=row,record_ids=self.app.nodes)
            else:
                state=playground.attach_card(self.state,self.card_key,row,record_ids=self.app.nodes)
            self.save(state)
            self.finish(self.card_key)

    def private_items(self,mode):
        if mode=='playground-card':
            if not self.quick:return []
            from .tui_candidates_ui import NEW_NODES
            builtin=[] if self.anchor['kind']=='card' else [
                ('builtin',i,'Scientific draft · '+name) for i,(_,name,_) in enumerate(NEW_NODES)]
            return ([('branch',v,'Branch · '+v['name']) for v in self.state['branches']] if self.branch_mode else []) + [
                (kind,v,kind.title()+' · '+v['name']) for kind in ('type','template') for v in self.state[kind+'s']]+builtin
        if mode not in ('playground-target','playground-links'):return []
        targets={('record',k):self.app.node_label(k)+' · '+self.app.title(k) for k in self.app.nodes}
        targets.update({('card',v['id']):'Draft · '+v['title'] for v in self.state['cards']
                        if (v['episode'],v['ref'])==self.scope[1:3] and v['id']!=self.card_key})
        if mode=='playground-target':
            return [('target',dict(kind=k,id=i),title) for (k,i),title in targets.items()]
        return [('link',v,targets.get((v['target']['kind'],v['target']['id']),'Missing · '+v['target']['id']))
            for v in self.state['links'] if v['source']['id']==self.card_key]

    def dispatch(self, event):
        t = self.terminal
        if self.format_menu:
            if not self.format_menu.key(event):
                self.format_menu = None
            return
        if (t.modal in ('playground-card','playground-template') and event == '/'
                and self.field == len(t.buffers) - 1):
            from .tui_markdown_menu import MarkdownMenu, blank_line
            if blank_line(t.buffers[-1]):
                self.format_menu = MarkdownMenu(t.buffers[-1])
                return
        try:
            if self.terminal.modal=='playground-adopt':
                self.notice=''
                self.adoption.dispatch(event)
            elif self.integrated:self.private_key(event)
            else:self.key(event)
        except (ContractError, OSError, ValueError) as error:
            self.notice = str(error)

    def key(self, event):
        t, mode = self.terminal, self.terminal.modal
        if event == 'escape':
            if mode == 'playground-graph' and self.connect_key:
                self.connect_key = None
            elif mode == 'playground-library' and self.return_buffer:
                self.start('candidate:branch' if self.branch_mode else 'candidate:new-kind')
            elif mode == 'playground-library':
                t.modal = self.origin
                t.buffers = self.parent_buffers
            elif mode == 'playground-template':
                self.template_edits[self.template_id] = (self.type_id, tuple(t.buffers))
                t.modal = 'playground-library'
            elif mode == 'playground-card' and self.card_key:
                self.build_graph(self.card_key)
            else:
                t.modal = 'playground-library'
            self.notice = ''
            return
        if mode == 'playground-library':
            choices = self.choices()
            if event in ('1', '2', '3'):
                self.page = {'1': 'templates', '2': 'branches', '3': 'types'}[event]
                self.index = 0
            elif event in ('up', 'down'):
                self.index = max(0, min(len(choices) - 1, self.index + (-1 if event == 'up' else 1)))
            elif isinstance(event, str) and event.startswith('template:'):
                key = event.split(':', 1)[1]
                item = next((item for item in choices if item['id'] == key), None)
                if item:
                    self.use(item)
            elif event == 'enter' and choices:
                self.use(choices[self.index])
            elif event == 'e' and self.page == 'templates' and choices:
                from .tui import Buffer
                item = choices[self.index]
                self.template_id = item['id']
                saved = self.template_edits.get(self.template_id)
                self.type_id, t.buffers = (saved if saved is not None else
                                           (item['type_id'], [Buffer(item['name']), Buffer(item['title']),
                                                              Buffer(item['markdown'])]))
                self.field = 0
                t.modal = 'playground-template'
            elif event == 'e' and self.page == 'branches' and choices:
                item = choices[self.index]
                self.name_form('Rename branch template', item['name'], item['id'])
            elif event == 'n' and self.page == 'types':
                self.name_form('New type')
            elif event == 'n':
                self.card_form(title=self.title)
            elif event == 'g' and self.state['cards']:
                self.build_graph(self.subject[2])
            return
        if mode == 'playground-name':
            if event in ('enter', 'keep'):
                name = t.buffers[0].text
                if self.operation in ('New type', 'Rename type'):
                    state = playground.remember_type(self.state, name, type_id=self.existing)
                elif self.operation == 'Save branch template':
                    state = playground.remember_branch(self.state, name, root=self.card_key)
                elif self.operation == 'Rename branch template':
                    state = playground.rename_branch(self.state, self.existing, name)
                else:
                    card = next(row for row in self.state['cards'] if row['id'] == self.card_key)
                    state = playground.remember_template(self.state, name, title=card['title'],
                                                         markdown=card['markdown'], type_id=card['type_id'])
                self.save(state)
                t.modal = 'playground-library'
            else:
                t.buffers[0].key(event, 66)
            return
        if mode in ('playground-card', 'playground-template'):
            return self.form_key(event)
        if mode == 'playground-branch' and event in ('up', 'down', 'page-up', 'page-down'):
            self.scroll = max(0, self.scroll + {'up': -1, 'down': 1, 'page-up': -8, 'page-down': 8}[event])
            return
        self.graph_key(event)

    def form_key(self,event):
        t,mode=self.terminal,self.terminal.modal
        if mode in ('playground-card', 'playground-template'):
            template = mode == 'playground-template'
            if event in ('tab', 'backtab', 'shift-tab'):
                self.field = (self.field + (1 if event == 'tab' else -1)) % len(t.buffers)
            elif event == '\x14':
                types = [None, *(item['id'] for item in self.state['types'])]
                self.type_id = types[(types.index(self.type_id) + 1) % len(types)]
            elif event == 'keep' and template:
                name, title, markdown = (buffer.text for buffer in t.buffers)
                self.save(playground.remember_template(self.state, name, title=title, markdown=markdown,
                                                       type_id=self.type_id, template_id=self.template_id))
                self.template_edits.pop(self.template_id, None)
                t.modal = 'playground-library'
            elif not template and (event == 'keep' or event == 'enter' and self.field == 0):
                self.keep_card()
            elif self.field == len(t.buffers) - 1 or (
                    event != 'enter' and not (isinstance(event, tuple) and '\n' in event[1])):
                t.buffers[self.field].key(event, 68)
            return
    def graph_key(self,event):
        t,mode=self.terminal,self.terminal.modal
        if mode == 'playground-branch' and event in ('enter', 'keep'):
            episode, ref, _ = self.subject
            saved, root = playground.instantiate_branch(self.state, self.branch['id'], episode=episode, ref=ref,
                                                         anchor=self.anchor, record_ids=set(self.app.nodes))
            self.save(saved)
            self.build_graph(root)
        if mode == 'playground-graph':
            from .tui_graph import move_graph
            if event in ('left', 'right', 'up', 'down'):
                move_graph(self.graph, event)
            chosen = isinstance(event, str) and event.startswith('card:')
            if chosen:
                self.graph.select(event.split(':', 1)[1])
            card = next((item for item in self.state['cards'] if item['id'] == self.graph.selected_id), None)
            if self.connect_key and (event == 'enter' or chosen):
                peer = (dict(kind='card', id=card['id']) if card else
                        playground.record_reference(self.graph.selected_id))
                source = self.connect_key
                self.save(playground.attach_card(self.state, source, peer, record_ids=self.app.nodes))
                self.connect_key = None
                self.build_graph(source)
            elif event == 'c' and card:
                self.connect_key = card['id']
            elif event in ('e', 'enter') and card:
                self.card_form(title=card['title'], markdown=card['markdown'], type_id=card['type_id'], key=card['id'])
            elif event in ('t', 'b') and card:
                self.card_key = card['id']
                self.name_form('Save card template' if event == 't' else 'Save branch template')
            elif event == 'n':
                self.anchor = (dict(kind='card', id=card['id']) if card else
                               playground.record_reference(self.graph.selected_id))
                self.card_form()

    def show_choices(self,frame,mode,top,width):
        items=self.private_items(mode)
        cap=max(1,frame.height-top-4)
        start=max(0,self.index-cap+1)
        if not items:
            frame.put(top,4,'No links' if mode=='playground-links' else 'None saved','muted')
        for i,(_,_,label) in enumerate(items[start:start+cap],start):
            line=top+i-start
            frame.put(line,4,label,'selected' if i==self.index else 'body',width)
            frame.card_actions.append((line,4,4+width,'pick:'+str(i)))

    def draw(self, frame):
        from .tui import Frame, compose
        t, mode = self.terminal, self.terminal.modal
        w, h = frame.width, frame.height
        if w < 48 or h < 18:
            out = Frame(w, h)
            out.put(1, 2, 'Resize to continue. Esc returns.', 'muted', w - 4)
            return out
        if mode=='playground-adopt':
            return self.adoption.draw(Frame(w,h),self.notice)
        if mode == 'playground-graph':
            out = compose(self.graph, w, h)
            out.fill(h - 3, 0, w, 'canvas')
            out.put(h - 3, 2, 'Choose a card · Enter connect · Esc cancel' if self.connect_key else
                    'Playground drafts · E edit · N add branch · C connect · T/B save template · Esc library',
                    'top_accent', w - 4)
            for key, (x, y, width, height) in out.graph_hits.items():
                for row in range(y, y + height):
                    out.card_actions.append((row, x, x + width, 'card:' + key))
        else:
            out = Frame(w, h)
            measure = min(w - 8, 84)
            if mode in ('playground-links','playground-target','playground-remove'):
                card=next(c for c in self.state['cards'] if c['id']==self.card_key)
                out.put(2,4,{'playground-links':'Draft links','playground-target':'Choose a new target',
                             'playground-remove':'Remove private draft and its links?'}[mode],'brand',measure)
                out.put(4,4,card['title'],'heading',measure)
                if mode=='playground-remove':
                    out.put(6,4,'[Remove]    Esc Cancel','warning')
                    out.card_actions.append((6,4,12,'remove'))
                    if (self.scope, self.card_key) in self.pending_cards:
                        out.put(8,4,'Unsaved edits return only if you undo before quitting.', 'warning', measure)
                else:
                    self.show_choices(out,mode,6,measure)
                    hints='Enter Reconnect   x Detach' if mode=='playground-links' else 'Enter Link'
                    out.put(h-3,4,hints+'   Esc Back','top_accent')
            elif mode == 'playground-library':
                x = 4
                for key, label in (('1', '[Card templates]'), ('2', '[Branch templates]'), ('3', '[Types]')):
                    right = x + len(label)
                    if right < w:
                        out.put(2, x, label, 'top_accent', len(label))
                        out.card_actions.append((2, x, right, key))
                    x = right + 2
                choices = self.choices()
                start = max(0, self.index - max(1, h - 12))
                for index, item in enumerate(choices[start:start + h - 9], start):
                    y = 5 + index - start
                    out.put(y, 4, item['name'], 'selected' if index == self.index else 'body', measure)
                    out.card_actions.append((y, 4, 4 + measure, 'template:' + item['id']))
                out.put(h - 3, 4, '1–3 switch · Enter use · E edit · N new · G draft graph · Esc back', 'top_accent', measure)
            elif mode == 'playground-branch':
                out.put(2, 4, 'Add branch · ' + self.branch['name'], 'brand', measure)
                anchor = self.anchor['id']
                out.put(4, 4, 'Attach to ' + (self.app.title(anchor) if anchor in self.app.nodes else anchor), 'heading', measure)
                titles = {card['id']: card['title'] for card in self.branch['cards']}
                lines = [line for card in self.branch['cards'] for line in wrap(card['title'], measure)]
                lines.append('')
                for edge in self.branch['edges']:
                    key = edge['target']['id']
                    title = (self.app.title(key) if edge['target']['kind'] == 'record' and key in self.app.nodes
                             else titles.get(key, key))
                    lines.extend(wrap(titles[edge['source']['id']] + ' · related to · ' + title, measure))
                shown = max(1, h - 11)
                self.scroll = min(self.scroll, max(0, len(lines) - shown))
                for index, line in enumerate(lines[self.scroll:self.scroll + shown]):
                    out.put(6 + index, 4, line, 'body', measure)
                out.put(h - 3, 4, '↑↓ Read · Enter Add draft cards and links · Esc Back', 'top_accent', measure)
            else:
                template = mode == 'playground-template'
                title = (self.operation if mode == 'playground-name' else 'Edit template' if template
                         else 'Edit draft card' if self.card_key else 'Add draft card')
                out.put(2, 4, title, 'brand', measure)
                if mode == 'playground-name' and self.operation == 'Save branch template':
                    out.put(4, 4, 'Saves titles, Markdown headings and recorded references.', 'muted', measure)
                if mode in ('playground-card', 'playground-template'):
                    type_name = next((item['name'] for item in self.state['types'] if item['id'] == self.type_id), 'Card')
                    out.put(4, 4, 'Type · ' + type_name + '   Ctrl+T choose', 'heading', measure)
                field = self.field if mode in ('playground-card', 'playground-template') else 0
                labels = ('Name', 'Title', 'Markdown') if template else ('Name',) if mode == 'playground-name' else ('Title', 'Markdown')
                for i, buffer in enumerate(t.buffers):
                    y = 6 + 3 * i
                    out.put(y, 4, labels[i], 'heading', measure)
                    lines, cursor_y, cursor_x = buffer.position(measure)
                    available = max(1, h - y - 5) if labels[i] == 'Markdown' else 1
                    start = max(0, cursor_y - available + 1)
                    for row, (line, *_rest) in enumerate(lines[start:start + available]):
                        out.put(y + 1 + row, 4, line, 'selected' if field == i else 'body', measure)
                    if field == i and y+1+cursor_y-start < h-3:
                        out.cursor = y + 1 + cursor_y - start, 4 + min(cursor_x, measure - 1)
                out.put(h - 3, 4, 'Ctrl+S Keep · Tab choose field · Esc Back', 'top_accent', measure)
                if self.integrated and mode=='playground-card' and self.quick and self.field==0:
                    out.fill(2,4,measure,'canvas')
                    out.fill(h-3,4,measure,'canvas')
                    out.put(2,4,'Add branch' if self.branch_mode else 'Add node','brand')
                    out.put(12,4,'▾ Project templates · ↓ Choose · Ctrl+O Library','accent',measure)
                    self.show_choices(out,mode,13,measure)
                    out.put(h-3,4,'Enter Keep draft · Tab Markdown · Ctrl+T Type · Esc Back','top_accent',measure)
                    out.put(h-2,4,'Private · related to '+(self.app.title(self.anchor['id']) if self.anchor['kind']=='record' else 'current draft'),'muted',measure)
        out.put(h - 1, 2, self.notice, 'top_warning', w - 4)
        if mode in ('playground-card','playground-template') and self.field == len(t.buffers) - 1:
            out.put(h-2,4,'/ Format on a blank line', 'top_muted',measure)
        if self.format_menu:
            self.format_menu.draw(out)
        return out


def playground_ui(terminal):
    if not hasattr(terminal, '_playground_ui'):
        terminal._playground_ui = PlaygroundUI(terminal)
    return terminal._playground_ui
