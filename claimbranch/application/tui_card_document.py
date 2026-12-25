"""Edit one field inside the same reading card; other bodies remain documents."""
from .tui_model import wrap, cell_width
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
        heading=('CARD PREVIEW' if preview else 'EDIT CARD')+' · '+ui.fields[0][1].text
        x,y,w,h=frame.panel(x,y,w,h,heading,True)
        if ui.terminal.modal == 'graph-edit-text':
            left = x + 2
            for label, event, style in (
                ('[Back · Esc]', 'escape', 'muted'),
                ('[Review · Ctrl+S]', 'keep', 'selected_meta'),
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
        frame.put(y+2,x+2,' · '.join(properties)+' · Not recorded','muted',w-4)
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
        for index in editable_sections(ui):
            name,buf=ui.fields[index];label=document_label(ui.record['kind'],name)
            active=index==ui.field and not preview
            if active:
                active_start=len(rows)
                rows.append(('┌ '+label+' '+'─'*max(0,measure-len(label)-5)+'┐','accent','border'))
                if ui.choice_field():
                    cursor=(len(rows),2)
                    rows.extend((text,'body','input') for text in wrap(buf.text or 'None selected',measure-4))
                    rows.append(('Enter: choose from available values','muted','input'))
                else:
                    lines,row,col=buf.position(measure-4)
                    cursor=(len(rows)+row,col+2)
                    rows.extend((text,'body','input') for text,_,_ in lines)
                rows.append(('└'+'─'*(measure-2)+'┘','accent','border'))
            else:
                rows.append((label,'heading','text'))
                if buf.text:
                    if name in PROSE_FIELDS:
                        rows.extend((text,style,'render') for text,style in self.rendered(index,buf.text,measure))
                    else:rows.extend((text,'lead' if name=='title' else 'body','text') for text in wrap(buf.text,measure))
                else:rows.append(('Not yet written','muted','text'))
            rows.append(('','body','text'))
        for text,style in signals:
            if text.startswith(('Source ·','Needs review ·')):continue
            rows.extend((line,style,'text') for line in wrap(text,measure))
        rows.append(('Ctrl+G Source & history · Ctrl+O All fields','muted','text'))
        self.visible=max(1,h-5-len(alerts));self.total=len(rows)
        if self.follow and cursor:
            if cursor[0]<self.offset:self.offset=max(0,active_start)
            elif cursor[0]>=self.offset+self.visible:self.offset=cursor[0]-self.visible+1
        self.offset=max(0,min(self.offset,max(0,len(rows)-self.visible)))
        for i,(text,style,kind) in enumerate(rows[self.offset:self.offset+self.visible]):
            yy=body_y+i
            if kind=='input':
                frame.put(yy,body_x,'│','accent',1)
                frame.put(yy,body_x+2,text,style,measure-4)
                frame.put(yy,body_x+measure-1,'│','accent',1)
            elif kind=='render':paint(frame,yy,body_x,text,style,measure)
            else:frame.put(yy,body_x,text,style,measure)
        frame.cursor=None
        if cursor and not ui.choice_field() and self.offset<=cursor[0]<self.offset+self.visible:
            frame.cursor=(body_y+cursor[0]-self.offset,body_x+min(cursor[1],measure-3))
        frame.put(y+h-1,x+2,f'{self.offset+1}–{min(self.total,self.offset+self.visible)} / {self.total} · PgUp/PgDn scroll','muted',w-4)
        for yy in range(frame.height-3,frame.height):frame.fill(yy,0,frame.width,'canvas')
        action='Enter Choose' if ui.choice_field() else '/ Format' if ui.fields[ui.field][0] in PROSE_FIELDS else 'Type to edit'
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
