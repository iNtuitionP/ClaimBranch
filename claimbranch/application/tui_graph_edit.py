"""Direct selected-record editing with closed choices and detached comparison."""
from copy import deepcopy
from claimbranch.core.canonical import ContractError
from claimbranch.core.graph_vocabulary import SCIENTIFIC_EDGE_TYPES,NODE_KINDS
from .graph_edits import editable_record,prepare_edits,recheck_edits
from .tui_project_source import exact_path_buffer
from .tui_model import wrap
from .tui_sections import field_label, PROSE_FIELDS


def flatten(body,prefix=''):
    result=[]
    for key,value in body.items():
        path=prefix+key
        if isinstance(value,dict):result.extend(flatten(value,path+'.'))
        else:result.append((path,', '.join(value) if isinstance(value,list) else '' if value is None else str(value)))
    return result


class GraphEditUI:
    def __init__(self,terminal):
        self.terminal=terminal;self.sessions={};self.notice='';self.scroll=0;self.field=0;self.candidate=None
        self.inline=False

    def open(self,record_id=None,*,proposal=None,proposal_source=None,body_first=False,inline=False):
        from .personal_project import PersonalProjectRecovery
        app=self.terminal.app
        if not isinstance(app.recovery,PersonalProjectRecovery) or app.paper.history.schema_version not in (4, 5, 14, 18):
            raise ContractError('Card editing requires a saved paper project. Use Ctrl+N for a separate note or ; for new drafts.')
        if app.ref!='main' or app.view['episode']['status']!='active':raise ContractError('Choose active main before recording a revision')
        app.recovery.save(app)
        target_key=(app.episode_id,record_id or app.selected_id)
        if proposal is not None and target_key in self.sessions and self._session_has_edits(self.sessions[target_key]):
            raise ContractError('This card has unrecorded edits. Press n to resume, record or undo them before reopening an AI suggestion. Your input is retained.')
        if proposal is not None:
            self.record=deepcopy(proposal);self.proposed=deepcopy(proposal);self.proposal_source=deepcopy(proposal_source);self.origin='ai';self._fields()
        elif target_key in self.sessions:
            self.record,self.fields,self.origin,self.relinks,self.base_history,self.proposed,self.proposal_source=self.sessions[target_key]
        else:
            self.record=editable_record(app.recovery.project,target_key[1]);self.origin='human';self.proposed=None;self.proposal_source=None;self._fields()
        self.key=target_key
        if self.key not in self.sessions or proposal is not None:
            self.relinks=[];self.base_history=app.history_digest
        self.field=next((i for i,(name,_) in enumerate(self.fields) if name in ('statement','question','objective','rationale')),0) if body_first else 0
        self.candidate=None;self.notice='Tab: section / Enter: edit body or choose / Ctrl+P: Markdown preview / Ctrl+S: compare / Esc: retain input'
        self.terminal.modal='graph-edit-fields'
        self.inline=inline
        self.card_notice=''
        if inline:
            from .tui_card_document import CardDocument
            self.card=CardDocument(self)
            self.card_navigation=getattr(app,'_card_edit_navigation',None) or app._navigation()
            app._card_edit_navigation=self.card_navigation
            app.focus,app.mode,app.reading_relation,app.graph_view='detail','detail',False,'workspace'
            self.terminal.modal='graph-edit-text'

    def leave_card(self, recorded_id=None):
        app=self.terminal.app
        navigation=deepcopy(self.card_navigation)
        if recorded_id and recorded_id!=navigation['selected_id']:
            navigation.update(selected_id=recorded_id,selected_path=(),graph_follow=True)
        app._restore_navigation(navigation)
        app.__dict__.pop('_card_edit_navigation',None)
        self.terminal.modal=None

    def body_mode(self):
        if self.inline:
            from .tui_card_document import editable_sections
            editable=editable_sections(self)
            if self.field not in editable:self.field=editable[0]
            self.card.follow=True
        return 'graph-edit-text' if self.inline else 'graph-edit-fields'

    def card_body(self):
        from .tui_card_document import editable_sections
        return self.inline and self.field in editable_sections(self)

    def source_content(self):
        app=self.terminal.app;key=self.record['replaces'] or self.record['id']
        node=app.nodes.get(key)
        return node['content'] if node else next((r for r in app.view['relations'] if r.get('record_id')==key),{})

    def _fields(self):
        from .tui import Buffer
        self.fields=[('title',Buffer(self.record['title']))]
        order=('statement','scope','question','objective','method','conditions','metric.name',
               'metric.definition','metric.unit','metric.comparison','value','source_ref','rationale')
        body=flatten(self.record['body'])
        body.sort(key=lambda item:order.index(item[0]) if item[0] in order else len(order))
        self.fields.extend((k,Buffer(v)) for k,v in body)
        self.fields.append(('reason',Buffer('')))

    def retain(self):self.sessions[self.key]=(deepcopy(self.record),self.fields,self.origin,deepcopy(self.relinks),self.base_history,deepcopy(self.proposed),deepcopy(self.proposal_source))

    @staticmethod
    def _session_has_edits(session):
        record,fields,origin,relinks,base,proposed,source=session
        baseline=dict(flatten(record['body']),title=record['title'],reason='')
        return bool(record.get('replaces') or relinks or any(buf.text!=baseline[name] for name,buf in fields))

    def has_unrecorded(self):
        return any(self._session_has_edits(session) for session in self.sessions.values())

    def choices(self):
        name=self.fields[self.field][0];app=self.terminal.app
        try:body=self.value()[0]['body']
        except (KeyError,ValueError):body=self.record['body']
        if name=='status':return ['planned']
        if name=='edge_type':return list(SCIENTIFIC_EDGE_TYPES)
        if name=='role':return ['main','subclaim']
        if name=='kind':return ['text','figure','table','caption']
        if name=='parents':return [k for k,n in sorted(app.nodes.items()) if n['kind']=='manuscript-anchor' and n['content'].get('kind') in ('figure','table') and k!=self.record['id']]
        if name=='source_id':return [k for k,n in sorted(app.nodes.items()) if n['kind'] in ('claim','observation','interpretation') and k!=body.get('target_id')]
        if name in ('target_id','claim_id','parent_ids','expresses'):
            result=[k for k,n in sorted(app.nodes.items()) if n['kind']=='claim' and (name!='target_id' or k!=body.get('source_id')) and (name!='parent_ids' or k!=self.record['id'])]
            if name=='parent_ids':result=[k for k in result if (k==app.view['thesis_id'])==(body.get('role')=='main')]
            return result
        if name=='observation_ids' or name=='plots':return [k for k,n in sorted(app.nodes.items()) if n['kind']=='observation']
        return []

    def choice_field(self):
        return self.fields[self.field][0] in ('status','edge_type','role','kind','source_id',
            'target_id','claim_id','parent_ids','expresses','observation_ids','plots','parents')

    def open_choices(self):
        self.options=self.choices()
        if not self.options:
            self.card_notice=self.notice='No available values for this field. Current selection retained.'
            return
        name,buf=self.fields[self.field]
        current=[v.strip() for v in buf.text.split(',')] if isinstance(self.record['body'].get(name),list) else [buf.text]
        self.option=next((i for i,value in enumerate(self.options) if value in current),0)
        self.choice_return=self.terminal.modal
        self.terminal.modal='graph-edit-choice'

    def value(self):
        record=deepcopy(self.record);values={k:b.text for k,b in self.fields};record['title']=values.pop('title');reason=values.pop('reason')
        for path,text in values.items():
            keys=path.split('.');target=record['body']
            for k in keys[:-1]:target=target[k]
            old=target[keys[-1]]
            target[keys[-1]]=[v.strip() for v in text.split(',') if v.strip()] if isinstance(old,list) else None if old is None and not text else text
        return record,reason

    def dispatch(self,event):
        try:self.key_event(event)
        except (ContractError,OSError,ValueError) as error:
            self.notice=str(error);self.card_notice=str(error);self.candidate=None
            self.terminal.modal=self.body_mode();self.retain()

    def key_event(self,event):
        if isinstance(event,str):event={'keep':'ctrl-s','source':'ctrl-o','reuse-reason':'ctrl-r','\x0b':'ctrl-k','\x0e':'ctrl-n','\x06':'ctrl-f','\x10':'ctrl-p'}.get(event,event)
        term=self.terminal;app=term.app;mode=term.modal
        if mode=='graph-edit-slash':
            h,w=term.screen.getmaxyx()
            if (w<48 or h<18) and event!='escape':return
            if not self.slash.key(event):term.modal='graph-edit-text'
            self.retain();return
        if event=='escape':
            self.retain();self.candidate=None
            if mode=='graph-edit-choice':
                term.modal=getattr(self,'choice_return','graph-edit-fields');return
            if mode=='graph-edit-markdown':
                term.modal=self.preview_return;return
            if self.inline and mode=='graph-edit-text':
                if self.card_body():self.leave_card()
                else:term.modal='graph-edit-fields'
                return
            if self.inline and mode=='graph-edit-fields':term.modal=self.body_mode();return
            if self.inline and mode in ('graph-edit-preview','graph-edit-confirm'):
                term.modal=self.body_mode();return
            term.modal='graph-edit-fields' if mode in ('graph-edit-choice','graph-edit-kind','graph-edit-relinks','graph-edit-text') else None
            return
        h,w=term.screen.getmaxyx()
        if w<48 or h<18:return
        if self.card_body() and mode in ('graph-edit-text','graph-edit-markdown'):
            if event in ('page-up','page-down'):
                self.card.scroll(self.card.visible*(1 if event=='page-down' else -1));return
            if event=='\x07':
                from .tui_record_info import record_info
                record_info(term).open(return_mode=mode,record_id=self.record['replaces'] or self.record['id']);return
            if event=='ctrl-o':term.modal='graph-edit-fields';return
            self.card_notice=''
            self.card.follow=True
            if mode=='graph-edit-markdown' and event in ('up','down','home','end'):
                self.card.scroll(-self.card.total if event=='home' else self.card.total if event=='end' else 1 if event=='down' else -1);return
        if event=='ctrl-p' and mode in ('graph-edit-fields','graph-edit-text'):
            if self.fields[self.field][0] in PROSE_FIELDS:
                self.preview_return=mode;self.scroll=0;term.modal='graph-edit-markdown'
            else:self.card_notice=self.notice='Markdown preview is available for prose sections.'
            return
        if mode=='graph-edit-fields':
            if event in ('tab','backtab','shift-tab'):
                self.field=(self.field+(1 if event=='tab' else -1))%len(self.fields)
            elif event=='enter' and self.fields[self.field][0]=='title':
                self.notice='Titles use one line. Tab selects content; Ctrl+O opens full prose.'
            elif event=='ctrl-o' and not self.choice_field() and self.fields[self.field][0]!='title':term.modal='graph-edit-text'
            elif event=='ctrl-n' and getattr(self,'edge_ids',None) and self.record['kind']=='scientific-edge':
                self.retain();self.edge_index=(self.edge_index+1)%len(self.edge_ids);self.open(self.edge_ids[self.edge_index],inline=self.inline)
            elif event=='ctrl-k':
                self.options=[k for k in ('claim','interpretation','experiment-plan') if k!=self.record['kind'] and (k!='interpretation' or not any(n['kind']=='interpretation' and n['content'].get('episode_id')==app.episode_id for n in app.nodes.values()))];self.option=0;term.modal='graph-edit-kind'
            elif event=='ctrl-r' and self.record['replaces']:
                self.options=[r['record_id'] for r in app.view['relations'] if r['scientific'] and self.record['replaces'] in (r['source_id'],r['target_id'])];self.option=0
                if self.options:term.modal='graph-edit-relinks'
                else:self.notice='No incident scientific edges; original structural links remain on the original identity'
            elif event=='ctrl-f':
                self.base_history=app.history_digest;self.notice='Current history selected explicitly; Ctrl+S compares your retained fields against it.'
            elif event=='ctrl-s':
                if app.history_digest!=self.base_history:raise ContractError('Graph changed. Input retained; '+('Ctrl+O then ' if self.inline else '')+'Ctrl+F selects current history for a fresh comparison.')
                app.recovery.save(app);record,reason=self.value()
                if self.inline and not reason.strip():
                    self.field=next(i for i,(name,_) in enumerate(self.fields) if name=='reason')
                    self.card.follow=True;term.modal='graph-edit-text'
                    self.card_notice='Add a reason for this revision, then review changes.';return
                self.candidate,self.review=prepare_edits(app.recovery.project,[record]+self.relinks,reason,'mixed' if self.proposed is not None and (record!=self.proposed or self.relinks) else self.origin,self.proposal_source)
                self.originals={edit['id']:editable_record(app.recovery.project,edit['replaces'] or edit['id']) for edit in [record]+self.relinks}
                self.audit=False;self.review_rows=None;self.notice='';self.card_notice=''
                self.scroll=0;self.seen_end=False;term.modal='graph-edit-preview'
            elif event=='enter' and self.choice_field():self.open_choices()
            elif event=='enter':term.modal='graph-edit-text'
            else:
                # Closed categories cannot be typed into free text.
                if not self.choice_field() or event in ('undo','redo'):self.edit_buffer(event,w-8)
            self.retain()
        elif mode=='graph-edit-text':
            name,buf=self.fields[self.field]
            if event in ('tab','backtab','shift-tab'):
                from .tui_card_document import editable_sections
                editable=editable_sections(self)
                position=editable.index(self.field) if self.field in editable else 0
                self.field=editable[(position+(1 if event=='tab' else -1))%len(editable)]
            elif event=='/' and name in PROSE_FIELDS and not buf.text[:buf.cursor].rsplit('\n',1)[-1].strip() and len(buf.text)<12000:
                from .tui_markdown_menu import MarkdownMenu
                self.slash=MarkdownMenu(buf);term.modal='graph-edit-slash';self.retain()
            elif event=='ctrl-s':
                term.modal='graph-edit-fields';self.key_event(event)
            elif self.choice_field():
                if event=='enter':self.open_choices()
                elif event in ('undo','redo'):buf.key(event,w-6);self.retain()
                else:self.card_notice='Press Enter to choose an available value; this field is not free text.'
            elif event=='enter' and name=='title':buf.notice='Title must be one line. Press Tab to edit the body.'
            else:
                self.edit_buffer(event,self.card.measure_for(w,h)-4 if self.card_body() else w-6);self.retain()
        elif mode=='graph-edit-markdown':
            if event in ('ctrl-p','enter'):
                term.modal=self.preview_return
            elif event in ('up','down','page-up','page-down','home','end'):
                self.scroll=0 if event=='home' else 100000 if event=='end' else max(0,self.scroll+{'up':-1,'down':1,'page-up':-10,'page-down':10}[event])
        elif mode in ('graph-edit-kind','graph-edit-relinks'):
            if event in ('up','down'):self.option=(self.option+(1 if event=='down' else -1))%len(self.options)
            elif mode=='graph-edit-kind' and event=='enter':
                import secrets
                old=self.record;kind=self.options[self.option]
                text=old['body'].get('statement') or old['body'].get('objective') or old['body'].get('question') or ''
                root=app.view['thesis_id']
                body=dict(role='main',statement=text,scope='',parent_ids=[root]) if kind=='claim' else dict(statement=text,observation_ids=[]) if kind=='interpretation' else dict(claim_id=root,objective=text,status='planned',conditions='',metric=dict(name='',definition='',unit='',comparison=''))
                self.record=dict(id='replacement-'+secrets.token_hex(8),kind=kind,body=body,title=old['title'],replaces=old['replaces'] or old['id']);self.relinks=[];self._fields();self.field=0;term.modal='graph-edit-fields';self.retain()
                self.notice='Original retained. Ctrl+R explicitly selects scientific re-links; all other links stay on original. Complete fields, then Ctrl+S.'
            elif mode=='graph-edit-relinks' and event==' ':
                key=self.options[self.option];existing=next((r for r in self.relinks if r['id']==key),None)
                if existing:self.relinks.remove(existing)
                else:
                    edge=editable_record(app.recovery.project,key)
                    for field in ('source_id','target_id'):
                        if edge['body'][field]==self.record['replaces']:edge['body'][field]=self.record['id']
                    self.relinks.append(edge)
            elif mode=='graph-edit-relinks' and event=='enter':term.modal='graph-edit-fields'
        elif mode=='graph-edit-choice':
            if event in ('up','down'):self.option=(self.option+(1 if event=='down' else -1))%len(self.options)
            elif event=='enter':
                key,buf=self.fields[self.field];v=self.options[self.option]
                # List fields are editable comma-separated and chooser toggles membership.
                existing=[s.strip() for s in buf.text.split(',') if s.strip()]
                if isinstance(self.record['body'].get(key),list):
                    existing.remove(v) if v in existing else existing.append(v);v=', '.join(existing)
                if buf.text!=v:
                    buf.checkpoint();buf.text=v;buf.cursor=len(v);buf.notice=''
                term.modal=getattr(self,'choice_return','graph-edit-fields');self.retain()
        elif mode=='graph-edit-preview':
            if event in ('up','down','page-up','page-down','home','end'):
                self.scroll=0 if event=='home' else 100000 if event=='end' else max(0,self.scroll+{'up':-1,'down':1,'page-up':-10,'page-down':10}[event])
            elif event=='e':term.modal=self.body_mode();self.candidate=None
            elif event=='a':self.audit=not self.audit;self.scroll=0;self.review_rows=None;self.seen_end=False;self.notice=''
            elif event=='r':
                if not self.seen_end:self.notice='Read the complete comparison with PgDn/End before recording';return
                self.confirmation=exact_path_buffer('');self.fresh_confirmation=False;term.modal='graph-edit-confirm'
        elif mode=='graph-edit-confirm':
            if not getattr(self,'fresh_confirmation',False):return
            if event=='enter':
                if self.confirmation.text!='record':self.notice='Type record exactly; Esc retains input';return
                app.recovery.save(app);recheck_edits(app.recovery.project,self.review);app.recovery.store.verify_unchanged()
                from .tui_project import project_workspace
                from .personal_research import _install
                project_workspace(self.candidate)
                app.recovery.store.save(self.candidate);app.recovery.project=self.candidate
                key=self.record['id'];_install(app,self.candidate.work.history,app.episode_id,'main',key)
                self.sessions.pop(self.key,None);self.candidate=None;term.modal=None
                if self.inline:self.leave_card(recorded_id=key)
                app.message='Graph revision recorded. Originals and origins retained; dependencies need fresh review.'
            else:self.confirmation.key(event,w-8)

    def edit_buffer(self,event,width):
        name,buf=self.fields[self.field]
        if name=='title' and isinstance(event,tuple) and event[0]=='paste' and any(c in event[1] for c in '\r\n'):
            buf.notice='Title must be one line; paste multiline text into a body section.'
            return
        buf.key(event,width)

    def draw(self,frame):
        from .tui import Frame
        from .canonical_share import display_json
        out=Frame(frame.width,frame.height);w,h=out.width,out.height
        if w<48 or h<18:out.put(1,1,'Graph editor paused; resize to 48x18. Esc retains input.','top_warning',w-2);return out
        if self.card_body() and (self.terminal.modal in ('graph-edit-text','graph-edit-slash','graph-edit-markdown') or
                                self.terminal.modal=='graph-edit-choice' and getattr(self,'choice_return',None)=='graph-edit-text'):
            out=self.card.draw(frame,preview=self.terminal.modal=='graph-edit-markdown')
            if self.terminal.modal=='graph-edit-slash':self.slash.draw(out)
            if self.terminal.modal=='graph-edit-choice':self.draw_choices(out)
            return out
        out.put(0,2,'EDIT RECORDED GRAPH / '+self.record['kind']+' / '+self.record['id'],'brand',w-4)
        mode=self.terminal.modal
        if mode=='graph-edit-fields':
            start=max(0,self.field-(h-9)//2)
            for i,(name,buf) in enumerate(self.fields[start:start+h-8],start):
                out.put(3+i-start,2,('> ' if i==self.field else '  ')+field_label(self.record['kind'],name)+': '+buf.text,'accent' if i==self.field else 'body',w-4)
            # Full current field is readable/editable even when its row is abbreviated.
            current=self.fields[self.field];out.put(h-4,2,current[1].text[-(w-4):],'body',w-4)
        elif mode in ('graph-edit-text','graph-edit-slash'):
            name,buf=self.fields[self.field];lines,row,col=buf.position(w-6);start=max(0,row-(h-8));out.put(2,2,field_label(self.record['kind'],name)+' / Markdown source' if name in PROSE_FIELDS else field_label(self.record['kind'],name),'heading',w-4)
            out.put(1,2,'Tab / Shift+Tab: next / previous field · Esc: all fields, including title and kind','muted',w-4)
            for i,(text,_,_) in enumerate(lines[start:start+h-7]):out.put(4+i,3,text,'body',w-6)
            out.cursor=(4+row-start,3+col)
            if buf.notice:out.put(h-3,2,buf.notice,'warning',w-4)
        elif mode=='graph-edit-markdown':
            from .tui_markdown import render,paint
            name,buf=self.fields[self.field];measure=min(72,w-6)
            key=(buf.text,measure)
            if getattr(self,'markdown_key',None)!=key:
                self.markdown_rows=list(render(buf.text,measure));self.markdown_key=key
            rows=self.markdown_rows;visible=h-8
            self.scroll=min(self.scroll,max(0,len(rows)-visible))
            out.put(2,2,field_label(self.record['kind'],name)+' / Preview · not recorded','heading',w-4)
            for i,(text,style) in enumerate(rows[self.scroll:self.scroll+visible]):paint(out,4+i,3,text,style,measure)
        elif mode in ('graph-edit-choice','graph-edit-kind','graph-edit-relinks'):
            start=max(0,self.option-(h-8)//2)
            for i,value in enumerate(self.options[start:start+h-7],start):
                label=value
                if mode=='graph-edit-kind':label=NODE_KINDS[value].label
                if mode=='graph-edit-relinks':label=('checked / ' if any(r['id']==value for r in self.relinks) else 'kept original / ')+value
                if value in self.terminal.app.nodes:label=self.terminal.app.title(value)+' / '+value
                out.put(3+i-start,2,('> ' if i==self.option else '  ')+label,'accent' if i==self.option else 'body',w-4)
        elif mode=='graph-edit-confirm':
            if not getattr(self,'fresh_confirmation',False):
                term=self.terminal
                if hasattr(term,'pending'):term.pending.clear()
                if hasattr(term,'curses'):term.curses.flushinp()
                self.fresh_confirmation=True
            out.put(3,2,'Type record to save this exact revision. Esc retains input.','heading',w-4)
            out.put(5,2,self.confirmation.text,'body',w-4)
        else:
            if self.review_rows is None or self.review_rows[0]!=w:
                self.seen_end=False
                if self.audit:
                    content=[(line,'body') for line in display_json({k:v for k,v in self.review.items() if k!='project_digest'},indent=2).splitlines()]
                else:
                    from .tui_graph_review import review_content
                    content=review_content(self.review,self.originals)
                from .tui_reading import Reading
                document=Reading(content,w-4);document.ensure();self.review_rows=(w,document.rows)
            lines=self.review_rows[1]
            visible=h-6;self.scroll=min(self.scroll,max(0,len(lines)-visible))
            for i,(line,style) in enumerate(lines[self.scroll:self.scroll+visible]):out.put(2+i,2,line,style,w-4)
            if self.scroll+visible>=len(lines):self.seen_end=True
        if self.notice and mode in ('graph-edit-fields','graph-edit-choice','graph-edit-kind','graph-edit-relinks','graph-edit-preview'):out.put(h-3,2,self.notice,'top_warning',w-4)
        footer = ('Tab Next · / Format · Ctrl+P Preview · Ctrl+S Review · Esc Fields' if mode in ('graph-edit-text','graph-edit-slash') else
                  'PgUp/PgDn scroll · Ctrl+P / Esc return to source' if mode=='graph-edit-markdown' else
                  self.notice if mode=='graph-edit-fields' else 'PgDn/End Read · e Edit · r Confirm · a Exact audit · Esc Back')
        out.put(h-2,2,footer,'top_warning',w-4)
        if mode=='graph-edit-slash':self.slash.draw(out)
        return out

    def draw_choices(self,frame):
        from .tui_sections import document_label
        name,buf=self.fields[self.field]
        selected=[v.strip() for v in buf.text.split(',')] if isinstance(self.record['body'].get(name),list) else [buf.text]
        width=min(64,frame.width-4);visible=min(8,frame.height-10,len(self.options));height=visible+6
        x=(frame.width-width)//2;y=(frame.height-height)//2
        frame.box(x,y,width,height,document_label(self.record['kind'],self.fields[self.field][0]),True)
        frame.put(y+1,x+2,'Current: '+(buf.text or 'None selected'),'muted',width-4)
        start=max(0,self.option-visible+1)
        for row,value in enumerate(self.options[start:start+visible],start):
            label=self.terminal.app.title(value)+' / '+value if value in self.terminal.app.nodes else value
            frame.put(y+3+row-start,x+2,('› ' if row==self.option else '  ')+('[x] ' if value in selected else '[ ] ')+label,'accent' if row==self.option else 'body',width-4)
        frame.put(y+height-2,x+2,'↑↓ Choose · Enter Select/toggle · Esc Back','muted',width-4)
        frame.cursor=None


def graph_edit_ui(terminal):
    if not hasattr(terminal,'_graph_edit_ui'):terminal._graph_edit_ui=GraphEditUI(terminal)
    return terminal._graph_edit_ui
