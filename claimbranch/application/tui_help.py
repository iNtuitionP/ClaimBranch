"""Short contextual bindings plus the complete, separately chosen help topics."""
from .tui_model import wrap, clip

# Shared with dispatch: labels don't invent an alternate set of read shortcuts.
READ_VIEWS = {'d': ('Read record', 'detail'), 'i': ('What if', 'impact'),
              'm': ('Writing', 'writing'), 'p': ('Contributions', 'provenance')}
ENTRY_VIEWS = {'1': 'argument', '2': 'evidence'}


def topics(app):
    from .tui import HELP
    from .tui_retention import personal
    if not personal(app): return HELP
    return [('PERSONAL WRITING',
        'Kept and unfinished writing is checkpointed in this private directory. '
        'q saves before leaving; project open resumes it. Local files have no '
        'application encryption. Saving does not authorize scientific changes '
        'or write the manuscript. Reviews remain session-only.')] + HELP


def bindings(app, width=80, height=24):
    from .tui_argument import workspace as argument_workspace
    graph = app.focus == 'outline'
    workspace = argument_workspace(app, width, height) if graph else None
    return_to_graph = workspace and workspace.assistant
    if workspace and workspace.overlay.selected(app):
        return [
            ('Enter', 'All → Argument' if return_to_graph else 'Edit private draft'),
            ('c', 'Link this draft'),
            ('r · ; ?', 'Reconnect or detach a link'),
            ('Delete', 'Review draft removal'),
            ('Ctrl+_', 'Undo private graph change'),
            ('Ctrl+Y', 'Redo private graph change'),
            ('p', 'Propose a claim'),
            ('t / b', 'Save card / branch template'),
            ('Esc', 'Return to the recorded argument'),
            ('; t', 'Open or return to LLM terminal'),
            ('F6', 'Argument / Assistant'),
            ('q', 'Quit'),
        ]
    enter = 'Expand branch / read card'
    if workspace:
        enter = 'All → Argument' if return_to_graph else 'Open selected card'
    return [
        ('↑ ↓ ← →' if graph else '↑ ↓', 'Move between nodes' if graph else 'Scroll / select connection'),
        ('Enter' if graph or app.reading_relation else 'Home End', enter if graph else 'Follow connection' if app.reading_relation else 'First / last page'),
        ('Space' if graph else 'PgUp PgDn', 'Fold / unfold branch' if graph else 'Scroll page'),
        ('1 / 2', 'Thesis / experiment views'),
        ('n', 'Edit card title, content and properties'),
        ('Tab · /', 'Editor · next field / format'),
        ('Ctrl+S', 'Writing · save private draft' if app.nodes[app.selected_id]['kind']=='manuscript-anchor'
         else 'Card · review changes'),
        *([('Ctrl+G', 'Writing · read linked manuscript')] if app.nodes[app.selected_id]['kind']=='manuscript-anchor' else []),
        ('Ctrl+S', 'AI plan · save draft only'),
        ('Shift+Tab', 'First plan field · actions, then ← → and Enter'),
        ('d', 'Read card'),
        ('h', 'Source & history'),
        ('r', 'Read connection type and rationale'),
        ('; t', 'Open or return to LLM terminal'),
        *([('F6', 'Argument / Assistant'), ('A', 'Pin / follow in an open terminal'),
           ('D', 'Detach / follow in an open terminal')] if graph else []),
        ('e', 'Write judgment and reason' if graph else 'Edit eligible card / judgment'),
        ('Ctrl+N', 'Write a personal note'),
        ('; ?', 'All actions'),
        ('/', 'Find node'),
        ('f', 'Fit graph'),
        *([('H J K L', 'Pan the map · Esc recenters')] if graph and getattr(app, 'argument', None) else []),
        (',', 'Spacing and mouse settings'),
        *([] if workspace and workspace.assistant else [('Tab', 'Graph controls / switch pane')]),
        ('Esc', 'Go back'),
        ('q', 'Save and quit' if app.recovery else 'Quit'),
    ]


class HelpUI:
    def __init__(self, terminal):
        self.terminal = terminal
        self.page, self.index, self.scroll = 'keys', 0, 0
        self.visible = 12

    def open(self):
        self.page, self.index, self.scroll = 'keys', 0, 0
        self.terminal.modal = 'help'

    def key(self, event):
        HELP = topics(self.terminal.app)
        if event in ('?', 'q'):
            self.terminal.modal = None
        elif event == ';':
            self.terminal.modal = None
            self.terminal.key(';')
        elif event == 'escape':
            if self.page == 'topic': self.page, self.scroll = 'topics', 0
            elif self.page == 'topics': self.page = 'keys'
            else: self.terminal.modal = None
        elif event == 'tab':
            self.page, self.scroll = ('topics' if self.page == 'keys' else 'keys'), 0
        elif event == 'enter':
            if self.page == 'topics': self.page, self.scroll = 'topic', 0
            elif self.page == 'keys': self.terminal.modal = None
        elif event in ('up', 'down', 'page-up', 'page-down', 'home', 'end'):
            amount = {'up': -1, 'down': 1, 'page-up': -8, 'page-down': 8}.get(event, 0)
            if self.page == 'topics':
                self.index = (0 if event == 'home' else len(HELP) - 1 if event == 'end'
                              else max(0, min(len(HELP) - 1, self.index + amount)))
            elif self.page in ('keys','topic'):
                self.scroll = 0 if event == 'home' else 100000 if event == 'end' else max(0, self.scroll + amount)

    def wheel(self, dy):
        self.key('down' if dy > 0 else 'up')

    def draw(self, frame):
        HELP = topics(self.terminal.app)
        from .tui_retention import recovery_copy
        if frame.width < 48 or frame.height < 12:
            frame.put(1, 1, 'Help · resize to at least 48×12', 'heading', frame.width - 2)
            frame.put(3, 1, 'Esc Back · ; ? Actions', 'accent', frame.width - 2)
            return frame
        w = min(72,frame.width-4)
        if self.page=='keys': rows=bindings(self.terminal.app,frame.width,frame.height)
        elif self.page=='topics': rows=HELP
        else:
            title,text=HELP[self.index]
            rows=wrap(recovery_copy(self.terminal.app,text),w-6)
        room = min(12,max(1,frame.height-8),max(1,len(rows)))
        h=room+4
        x,y=(frame.width-w)//2,(frame.height-h)//2
        self.visible=room
        self.bounds=(x,y,w,h)
        frame.box(x,y,w,h,'Shortcuts' if self.page=='keys' else 'Help topics' if self.page=='topics' else 'Help',True)
        if self.page == 'keys':
            self.scroll=min(self.scroll,max(0,len(rows)-room))
            for row,(key,action) in enumerate(rows[self.scroll:self.scroll+room]):
                frame.put(y+2+row,x+2,key,'accent',12)
                frame.put(y+2+row,x+15,action,'body',w-17)
            frame.put(y+1,x+2,f'{self.scroll+1}–{min(len(rows),self.scroll+room)} / {len(rows)} · ↓ / wheel for more','muted',w-4)
            frame.put(y+h-2,x+2,'↑↓ / PgDn Scroll · Tab Topics · Esc Close','muted',w-4)
        elif self.page == 'topics':
            offset = max(0, self.index - room + 1)
            for row, (title, _) in enumerate(HELP[offset:offset + room]):
                frame.put(y + 2 + row, x + 2, ('› ' if offset + row == self.index else '  ') + title,
                          'selected' if offset + row == self.index else 'body', w - 4)
            frame.put(y + h - 2, x + 2, '↑↓ Choose · Enter Read · Tab Shortcuts · Esc Back', 'muted', w - 4)
        else:
            title, text = HELP[self.index]
            lines = rows
            self.scroll = min(self.scroll, max(0, len(lines) - room))
            frame.put(y + 1, x + 2, clip(title, w - 4), 'heading', w - 4)
            for row, text in enumerate(lines[self.scroll:self.scroll + room]):
                frame.put(y + 2 + row, x + 3, text, 'body', w - 6)
            frame.put(y + h - 2, x + 2, '↑↓ / PgDn Scroll · Esc Topics · ? Close', 'muted', w - 4)
        return frame


def help_ui(terminal):
    if not hasattr(terminal, '_help_ui'): terminal._help_ui = HelpUI(terminal)
    return terminal._help_ui
