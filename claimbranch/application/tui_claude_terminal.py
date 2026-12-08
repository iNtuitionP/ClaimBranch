"""Open the user's interactive Claude Code. Research only crosses via a reviewed clipboard copy."""
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import unicodedata

from claimbranch.core.advisory import discussion_input
from claimbranch.core.canonical import ContractError, decode
from claimbranch.core.context import SENSITIVE
from .tui_markdown import wrapped
from .tui_model import wrap


HERDR_PANE_ID = re.compile(r'w[A-Za-z0-9]+:p[A-Za-z0-9]+')


def launch_dir():
    root = Path.home() / 'Library/Caches' if sys.platform == 'darwin' else Path.home() / '.cache'
    return root / ('claimbranch-terminal-' + secrets.token_hex(12))


def launch(folder, claude):
    if sys.platform != 'darwin':
        raise ContractError('The terminal launcher requires macOS.')
    if not claude or not Path(claude).is_absolute() or shutil.which('claude') != claude:
        raise ContractError('Check the official claude executable on PATH and reopen the launcher.')
    prepare_folder(folder)
    pane = launch_host(folder, [claude])
    return ('Claude Code launch requested in the right pane.' if pane else
            'Claude Code launch requested in Terminal.app.')


def prepare_folder(folder):
    home = Path.home()
    library = home / 'Library'
    try:
        ancestors = (home, library, library / 'Caches') if sys.platform == 'darwin' else (home, home / '.cache')
        if folder.parent != ancestors[-1]:
            raise ContractError('Choose a fresh folder in your macOS user cache.')
        for ancestor in ancestors:
            if ancestor == home / '.cache':
                ancestor.mkdir(mode=0o700, exist_ok=True)
            info = ancestor.stat()
            if ancestor.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o022:
                raise ContractError('The cache path must be owned and writable only by your user.')
        folder.mkdir(mode=0o700)
    except OSError as error:
        raise ContractError('Cannot create the fresh working directory. Reopen the launcher.') from error


def launch_host(folder, argv, *, replace_shell=False):
    parent = os.environ.get('HERDR_PANE_ID')
    if parent:
        herdr = shutil.which('herdr')
        if not herdr:
            raise ContractError('Herdr was detected but its CLI is missing from PATH.')
        if not HERDR_PANE_ID.fullmatch(parent):
            raise ContractError('Herdr caller pane identity is unavailable.')
    command = shlex.join(['/bin/sh', '-c', 'cd "$1" && shift && exec "$@"', 'sh', str(folder), *argv])
    if parent:
        try:
            split = subprocess.run([herdr, 'pane', 'split', parent, '--direction', 'right',
                                    '--cwd', str(folder), '--focus'], capture_output=True, timeout=5, check=True)
        except (OSError, subprocess.SubprocessError) as error:
            raise ContractError('Herdr split unconfirmed. Inspect the host before reopening this action.') from error
        try:
            pane = json.loads(split.stdout)['result']['pane']['pane_id']
            if not isinstance(pane, str) or not HERDR_PANE_ID.fullmatch(pane) or pane == parent:
                raise ValueError
        except (TypeError, KeyError, ValueError) as error:
            raise ContractError('Herdr did not identify a new pane. Inspect the split before launching again.') from error
        # Only a fixed invocation reaches the new shell. A draft never enters pane run.
        if replace_shell:
            command = 'exec ' + command
        try:
            subprocess.run([herdr, 'pane', 'run', pane, command], check=True, timeout=5, capture_output=True)
        except (OSError, subprocess.SubprocessError) as error:
            raise ContractError(f'Check Herdr pane {pane}. Claude Code startup is unconfirmed.') from error
        return pane
    tmux_pane = os.environ.get('TMUX_PANE')
    if os.environ.get('TMUX') and tmux_pane:
        if not re.fullmatch(r'%[0-9]+', tmux_pane):
            raise ContractError('Invalid tmux pane identity.')
        output = subprocess.run(['tmux', 'split-window', '-h', '-t', tmux_pane, '-c', str(folder),
                                 '-P', '-F', '#{pane_id}', *argv], capture_output=True, check=True, timeout=5)
        return output.stdout.decode().strip()
    if sys.platform != 'darwin':
        raise ContractError('Run ClaimBranch inside Herdr or tmux for a right-hand LLM terminal.')
    script = ('on run argv\n'
              'tell application "Terminal"\n'
              'do script (item 1 of argv)\n'
              'activate\nend tell\nend run\n')
    subprocess.run(['/usr/bin/osascript', '-', command], input=script.encode(),
                   check=True, timeout=8, capture_output=True)
    return None


def excerpt(terminal):
    from .tui_chat import graph_chat, review_catalog
    from .tui_proposals import proposals_ui
    app = terminal.app
    question = graph_chat(app).current
    if not question or not question.citations:
        raise ContractError('Cite a recorded node with ;A before preparing an excerpt.')
    prompt = question.buffer.text
    if prompt:
        discussion_input({'prompt': prompt, 'previous': []})
        if SENSITIVE.search(prompt):
            raise ContractError('Remove secrets or absolute file paths from the question.')
    view = proposals_ui(terminal).origin_view(question)
    catalog = review_catalog(view)
    nodes, edges = [], []
    for key, citation in question.citations.items():
        if catalog.get(key) != citation:
            raise ContractError('The graph revision changed. Use ;A to refresh unchanged fields, or remove and re-cite edited records.')
        if citation.kind == 'scientific-relation':
            edges.append(key)
        else:
            nodes.append({'record_id': key, 'fields': list(decode(citation.values))})
    request = {key: view[key] for key in ('project_id', 'episode_id', 'ref')}
    bundle = app.service.compile_context(dict(request, schema_version=1, view_digest=view['digest'],
                                              purpose='critique-interpretation', selections=nodes,
                                              scientific_edge_ids=edges))
    # Use the compiler's bounded, selected projection, including its revision and authority label.
    content = {'question': prompt, 'graph_context': decode(bundle.payload)}
    raw = json.dumps(content, ensure_ascii=False, indent=2)
    # Terminal rendering normalizes text and hides controls. Escape such code points
    # in the actual clipboard representation too, keeping ordinary Unicode readable.
    if SENSITIVE.search(raw):
        raise ContractError('The excerpt contains a secret or absolute file path.')
    if not unicodedata.is_normalized('NFC', raw):
        return json.dumps(content, ensure_ascii=True, indent=2)
    return ''.join(c if c == '\n' or c.isprintable() else json.dumps(c)[1:-1] for c in raw)


class ClaudeTerminalUI:
    def __init__(self, terminal):
        self.terminal = terminal
        self.preview = None
        self.notice = ''
        self.layout_width = None
        self.offset = self.maximum = self.page = 0
        self.seen_end = False

    def open(self):
        self.folder = launch_dir()
        self.claude = shutil.which('claude')
        self.launched = False
        self.reset()

    def reset(self):
        self.preview = None
        self.layout_width = None
        self.offset = 0
        self.notice = ''
        self.terminal.modal = 'claude-terminal'

    def key(self, event):
        if event == 'escape':
            if self.preview is None:
                self.terminal.modal = None
            else:
                self.reset()
            return
        height, width = self.terminal.screen.getmaxyx()
        if height < 16 or width < 48:
            return
        try:
            if self.preview is None:
                if event == 'enter' and not self.launched:
                    self.launched = True
                    self.terminal.app.message = launch(self.folder, self.claude)
                    self.terminal.modal = None
                elif event == 'p':
                    self.preview = excerpt(self.terminal)
                    self.owner = self.terminal.app.graph_chat.current.owner
                    self.offset = 0
                    self.seen_end = False
                    self.notice = ''
            elif event == 'c':
                if not self.seen_end:
                    self.notice = 'Scroll to the end before copying.'
                elif (excerpt(self.terminal) != self.preview
                      or self.terminal.app.graph_chat.current.owner != self.owner):
                    self.reset()
                    self.notice = 'Draft changed. Review the new excerpt.'
                else:
                    subprocess.run(['/usr/bin/pbcopy'], input=self.preview.encode('utf-8'), check=True,
                                   env={**os.environ, 'LC_ALL': 'en_US.UTF-8'}, timeout=3, capture_output=True)
                    self.reset()
                    self.notice = 'Copied. Paste only at the Claude prompt when ready.'
            if event in ('home', 'end', 'up', 'down', 'page-up', 'page-down'):
                delta = {'up': -1, 'down': 1, 'page-up': -self.page, 'page-down': self.page,
                         'home': -self.maximum, 'end': self.maximum}[event]
                self.offset = max(0, min(self.maximum, self.offset + delta))
        except ContractError as error:
            self.notice = str(error)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            if event == 'enter':
                self.notice = 'Launch unconfirmed. Inspect the host and macOS Automation permission. Esc to exit.'
            else:
                self.notice = 'Could not prepare or copy this excerpt. Your draft is retained.'

    def draw(self, frame):
        title = 'Claude Code terminal' if self.preview is None else 'Claude Code · clipboard preview'
        x, y, w, h = frame.panel(0, 0, frame.width, frame.height, title, True)
        if frame.width < 48 or frame.height < 16:
            frame.put(y+2, x+2, 'Enlarge to 48 × 16 · Esc back', 'muted', w-4)
            return frame
        target = 'Herdr · new right pane' if os.environ.get('HERDR_PANE_ID') else 'Terminal.app · new window'
        if self.preview is None:
            lines = [target, 'Folder: ' + str(self.folder), 'Command: ' + (self.claude or 'claude (missing from PATH)'),
                     'Sign in with your own Claude account in Claude Code. Check /status before sending.',
                     'Claude Code controls its file access, tools and conversation history.',
                     'Preview copies only the question and cited science on c. Earlier replies stay here. The system clipboard may sync across devices.']
            footer = ('p Preview excerpt · Esc Back' if self.launched else
                      'Enter Open · p Preview excerpt · Esc Back')
        else:
            if self.layout_width != w:
                self.preview_rows = [row for line in self.preview.split('\n')
                                     for row, _ in wrapped([(line, 'body')], w-4, literal=True)]
                self.layout_width = w
            footer = '↑↓ / PgDn / End Read · c Copy · Esc Back'
        body = (self.preview_rows if self.preview is not None else
                [row for line in lines for row in wrap(line, w-4)])
        notices = wrap(self.notice, w-4) if self.notice else []
        self.page = h-5-max(1, len(notices))
        self.maximum = max(0, len(body)-self.page)
        self.offset = min(self.offset, self.maximum)
        if self.preview is not None and self.offset == self.maximum:
            self.seen_end = True
        for i, row in enumerate(body[self.offset:self.offset+self.page]):
            frame.put(y+2+i, x+2, row, 'body', w-4)
        for i, row in enumerate(notices):
            frame.put(y+h-2-len(notices)+i, x+2, row, 'warning', w-4)
        frame.put(y+h-2, x+2, footer, 'heading', w-4)
        return frame


def claude_terminal(terminal):
    if not hasattr(terminal, '_claude_terminal'):
        terminal._claude_terminal = ClaudeTerminalUI(terminal)
    return terminal._claude_terminal
