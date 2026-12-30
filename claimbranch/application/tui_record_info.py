"""On-demand provenance/history with no scientific writing authority."""
from .tui_reading import Reading
from .tui_markdown import paint
from .tui_presenters import metadata
from .tui_retention import personal


class RecordInfo:
    def __init__(self, terminal):
        self.terminal = terminal
        self.scroll = 0
        self.width = None
        self.rows = None
        self.visible = 1

    def open(self, return_mode=None, record_id=None):
        self.scroll, self.width = 0, None
        self.return_mode=return_mode
        self.record_id=record_id
        self.raw=False
        self.terminal.modal = 'record-info'

    def key(self, event):
        if event in ('escape','q','h'):
            self.terminal.modal = self.return_mode
        elif event == 'o':
            if self.return_mode:
                self.raw=not self.raw;self.width=None;self.scroll=0
            else:
                self.terminal.modal = None
                self.terminal.key('raw-reader')
        elif event in ('up','down','page-up','page-down','home','end') and self.rows:
            if event == 'end':self.rows.ensure();self.scroll = max(0,len(self.rows.rows)-self.visible)
            else:
                delta = {'up':-1,'down':1,'page-up':-self.visible,'page-down':self.visible}.get(event,0)
                self.scroll = self.rows.clamp(0 if event=='home' else self.scroll+delta,self.visible)

    def draw(self, frame):
        w,h = min(94,frame.width-4),min(30,frame.height-4)
        if w<36 or h<9:
            frame.put(1,1,'Resize to read source history. Esc Close','warning',frame.width-2)
            return frame
        x,y = (frame.width-w)//2,(frame.height-h)//2
        frame.box(x,y,w,h,'Source & history',True)
        frame.put(y+1,x+2,'Original contributions and later revisions. Reading changes nothing.','muted',w-4)
        if self.width!=w:
            app=self.terminal.app
            if self.record_id is None:
                content=(app.detail('raw',width=w-6) if self.raw else metadata(app,w-6,detailed=True))
            else:
                node=app.nodes.get(self.record_id)
                source=node['content'] if node else next((r for r in app.view['relations'] if r.get('record_id')==self.record_id),{})
                content=[(self.record_id,'heading')]
                if self.raw:
                    from .canonical_share import display_json
                    content.append((display_json(source,indent=2),'body'))
                    reader=getattr(app,'imported_original_source',None)
                    if source.get('imported_source') and reader:
                        original=reader(self.record_id)
                        content.extend([('RETAINED ORIGINAL / UNINTERPRETED','heading'),
                            (original if original is not None else 'Original source unavailable.','warning')])
                else:content.extend(metadata(app,w-6,detailed=True,content=source,kind=node['kind'] if node else 'scientific-edge'))
            key = self.record_id or app.selected_id
            if not self.raw and personal(app) and key in app.paper.history.native_plans:
                from .native_graph_proposals import saved_native_details
                content.append(('Saved Assistant plan · original and edits', 'heading'))
                for label, value in saved_native_details(app.paper.origin_for(key), app.paper.history):
                    content.extend([(label, 'heading'), (value, 'body')])
            self.rows=Reading(content,w-6)
            self.width=w
        self.visible=h-6
        self.scroll=self.rows.clamp(self.scroll,self.visible)
        for i,(text,style) in enumerate(self.rows.rows[self.scroll:self.scroll+self.visible]):
            paint(frame,y+3+i,x+3,text,style,w-6)
        frame.put(y+h-2,x+2,'↑↓ / PgDn Scroll · o Original / details · Esc Back','muted',w-4)
        return frame


def record_info(terminal):
    if not hasattr(terminal,'_record_info'):terminal._record_info=RecordInfo(terminal)
    return terminal._record_info
