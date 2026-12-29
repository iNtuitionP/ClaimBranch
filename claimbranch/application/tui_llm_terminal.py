"""Right-hand native CLI terminal with a session-scoped, on-demand cursor citation."""
from collections import deque
from contextlib import ExitStack
import stat
import fcntl
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field

from claimbranch.core.canonical import ContractError, decode
from claimbranch.core.paper_changes import NATIVE_AUTHORS
from . import llm_terminal_client, native_graph_reads
from .native_graph_proposals import NativeNodeDraft, NativePlan, NativeTopology, citation_record
from .tui_claude_terminal import launch_dir, launch_host, prepare_folder

WITHHELD = 'Citation withheld · Selection changed. Reopen the client if this persists.'
PICKER_HINT = 'LLM terminal open · choose a CLI and enable its prompt hook.'


@dataclass
class TerminalPeer:
    deadline: float
    incoming: bytearray = field(default_factory=bytearray)
    outgoing: bytes | None = None
    receipt: dict | None = None
    generation: int = 0
    grant: tuple | None = None


@dataclass(frozen=True)
class CitedTurn:
    identity: str
    generation: int
    excerpt: bytes
    source_commands: int


def selected_record(app, *, verify=False, node_id=None):
    ui = getattr(app, 'argument', None)
    if app.navigation != 'graph' or (node_id is None and ui and ui.overlay.selection):
        return None
    view = app.view
    if verify:
        view = app.service.query(app.ref, episode_id=app.episode_id)
        if any(view[key] != app.view[key] for key in ('project_id', 'episode_id', 'ref', 'digest')):
            raise ContractError('The graph revision changed. Refresh your selection.')
    target = app.selected_id if node_id is None else node_id
    return citation_record(view, target)


@dataclass
class PendingTarget:
    identity: tuple | None
    typed_turns: int
    reads_at_enter: int


class SessionFiles:
    """Only the exact configuration created before an embedded launch is disposable."""

    def __init__(self, folder, files):
        self.folder = folder
        self.files = {p: text.encode() for p, text in files.items()}
        dirs = {folder}
        for path in files:
            dirs.update(folder / part for part in path.relative_to(folder).parents)
        self.dirs = sorted(dirs, key=lambda p: len(p.parts))
        self.identities = {p: p.lstat() for p in [*self.dirs, *self.files]}

    def cleanup(self):
        # Work relative to open directories. Never follow a replacement link
        # or descend into a directory a CLI or researcher created.
        with ExitStack() as stack:
            def opened(path, flags, parent=None):
                fd = os.open(path, flags | os.O_NOFOLLOW, dir_fd=parent)
                stack.callback(os.close, fd)
                return fd

            handles = {self.folder.parent: opened(self.folder.parent, os.O_RDONLY | os.O_DIRECTORY)}
            for path in self.dirs:
                fd = opened(path.name, os.O_RDONLY | os.O_DIRECTORY, handles[path.parent])
                if not os.path.samestat(os.fstat(fd), self.identities[path]):
                    return
                if set(os.listdir(fd)) != {p.name for p in self.identities if p.parent == path}:
                    return
                handles[path] = fd
            for path, content in self.files.items():
                parent = handles[path.parent]
                info = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                        or info.st_ctime_ns != self.identities[path].st_ctime_ns):
                    return
                fd = opened(path.name, os.O_RDONLY | os.O_NONBLOCK, parent)
                if (not os.path.samestat(os.fstat(fd), self.identities[path])
                        or os.read(fd, len(content) + 1) != content):
                    return
            for path in [*self.files, *reversed(self.dirs)]:
                parent = handles[path.parent]
                current = os.stat(path.name, dir_fd=parent, follow_symlinks=False)
                if not os.path.samestat(current, self.identities[path]):
                    return
                if path in self.files:
                    if current.st_ctime_ns != self.identities[path].st_ctime_ns:
                        return
                    os.unlink(path.name, dir_fd=parent)
                else:
                    os.rmdir(path.name, dir_fd=parent)


class LiveTerminal:
    def __init__(self, terminal):
        self.terminal = terminal
        self.pane = None
        self.external = False
        self.session_files = None
        self.embedded = None
        self.hook_seen = False
        self.connected = False
        self.detached = False
        self.pinned = None
        self.cached_key = None
        self.cached_record = None
        self.notice = ''
        self.project = terminal.app.view['project_id']
        self.peers = {}
        self.picker_key = secrets.token_hex(24)
        self.client_key = None
        self.client_name = None
        self.graph_enabled = os.environ.get('CLAIMBRANCH_GRAPH_READ') == '1'
        self.read_grant = None
        self.returned = deque(maxlen=32)
        self.recent_reads = deque(maxlen=32)
        self.read_count = 0
        self.client_generation = 0
        self.mixed_targets = False
        self.pending_targets = deque(maxlen=64)
        self.overflow = 0
        self.typed_since_enter = False
        self._awaiting_startup = False
        self._typing = self._menu_match = None
        self.turn = None
        self.delivery = None
        if not hasattr(terminal, 'native_plans'):
            terminal.native_plans = {}
        # A short private path also fits macOS sockaddr_un when the home path is long.
        self.runtime = tempfile.TemporaryDirectory(prefix='cb-graph-', dir='/tmp')
        self.endpoint = Path(self.runtime.name) / 'graph.sock'
        self.sock = socket.socket(socket.AF_UNIX)
        try:
            self.sock.bind(str(self.endpoint))
            self.sock.listen(4)
            self.sock.setblocking(False)
            self.lease = (self.endpoint.parent / 'active').open('xb')
            self.started = time.monotonic()
        except BaseException:
            self.sock.close()
            self.runtime.cleanup()
            raise

    def launch(self):
        from .tui_embedded_terminal import EmbeddedTerminal, emulator
        try:
            pyte = emulator()
        except ContractError:
            pyte = None
        folder = launch_dir()
        prepare_folder(folder)
        files = {}
        for name in llm_terminal_client.CLIENTS:
            files.update(llm_terminal_client.configure(folder, str(self.endpoint), name,
                                                       graph=self.graph_enabled and pyte is not None,
                                                       embedded=pyte is not None))
        if pyte is not None:
            self.session_files = SessionFiles(folder, files)
        argv = [sys.executable, '-I', str(Path(llm_terminal_client.__file__).resolve()),
                'picker' if pyte is None else 'embedded-picker', str(self.endpoint), self.picker_key]
        if pyte is None:
            self.external = True
            self.pane = launch_host(folder, argv, replace_shell=True)
        else:
            self.embedded = EmbeddedTerminal(pyte, folder, argv[:-1], 76, 24,
                                             picker_key=self.picker_key)
            self.terminal.app.embedded_terminal = self.embedded
            self.focus()

    def active(self):
        if self.embedded is not None and self.embedded.fd is None:
            return False
        try:
            fcntl.flock(self.lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.connected = True
            return True
        fcntl.flock(self.lease, fcntl.LOCK_UN)
        return not self.connected and time.monotonic()-self.started < 60

    def toggle_detach(self):
        self.turn = self.delivery = self.read_grant = None
        self._awaiting_startup = False
        self._typing = self._menu_match = None
        if self.pending_targets:
            self.mixed_targets = True
        self.detached = not self.detached
        self.pinned = self.cached_record = self.cached_key = None
        self.terminal.app.message = ('Detached · No citation. D resumes following selection.'
                                     if self.detached else 'Following the selected node.')

    def toggle_pin(self):
        if self.detached:
            self.toggle_detach()
            return
        if self.pinned is not None:
            self.pinned = None
            self.terminal.app.message = 'Chat context follows the selected node.'
        else:
            try:
                record = self.resolve(verify=True)
            except (ValueError, KeyError, TypeError, OSError) as error:
                self.terminal.app.message = str(error)
                return
            if record is None:
                self.terminal.app.message = 'Select a scientific node to pin its citation.'
                return
            self.pinned = record
            self.terminal.app.message = f"Pinned @{record['id']} for this conversation. A resumes following selection."
        self.cached_key = None

    def resolve(self, *, verify=False):
        app = self.terminal.app
        if self.detached:
            self.notice = 'Detached · No citation.'
            return None
        if self.project != app.view['project_id']:
            return None
        pin = self.pinned
        if pin and any(pin[key] != app.view[field] for key, field in (
                ('episode_id', 'episode_id'), ('ref', 'ref'), ('revision', 'digest'))):
            raise ContractError('Pinned citation is out of date. Press A to follow the current selection.')
        return selected_record(app, verify=verify, node_id=pin['id'] if pin else None)

    def citation(self, *, verify=False):
        app = self.terminal.app
        ui = getattr(app, 'argument', None)
        key = (ui.overlay.selection if ui else None, self.detached, app.view['project_id'], app.view['episode_id'], app.view['ref'],
               app.view['digest'], app.selected_id, app.navigation)
        if verify or key != self.cached_key:
            self.cached_key = key
            self.cached_record = None
            self.notice = ''
            try:
                self.cached_record = self.resolve(verify=verify)
            except (ValueError, KeyError, TypeError, OSError) as error:
                self.notice = str(error)
        return self.cached_record

    @staticmethod
    def target(record):
        if record is not None:
            return tuple(record[k] for k in ('project_id', 'episode_id', 'ref', 'revision', 'id'))

    def note_input(self, event):
        if event not in ('up', 'down'):
            self._awaiting_startup = False
        # A native menu may have consumed Enter on a different card. Only
        # track a simple, directly typed line following such a guard. No
        # reconstruction of edits, history recalls, or private input buffers.
        if not (isinstance(event, tuple) or (isinstance(event, str) and
                (len(event) == 1 or event in ('up', 'down', 'tab', 'right')))):
            self._typing = None
            return
        if not self.typed_since_enter and self.pending_targets and self.client_key:
            if not any(p.typed_turns for p in self.pending_targets):
                self._typing = llm_terminal_client.prompt_tag(self.client_key)
        self.typed_since_enter = True
        if self._typing is None:
            return
        if isinstance(event, tuple) and event[0] == 'paste':
            text = event[1]
        elif isinstance(event, str) and len(event) == 1 and event.isprintable():
            text = event
        else:
            self._typing = None
            return
        self._typing.update(text.encode())

    def note_enter(self):
        typed, self._typing = self._typing, None
        self._menu_match = None
        if self.pending_targets:
            self._awaiting_startup = False
        if self.client_key is None:
            return  # The picker has no prompt hook.
        # A native menu can consume Enter without invoking a hook. Never
        # store the user's input or grant a previous selection to a new turn.
        target = self.target(self.citation())
        if (typed and target and self.pending_targets and not self.overflow and not self.mixed_targets
                and all(not p.typed_turns and p.identity for p in self.pending_targets)):
            self._menu_match = (target, typed.hexdigest())
        if not self.mixed_targets and len(self.pending_targets) == 1:
            # A bare Enter can approve a tool call. Only retire its guard
            # on a later Enter after a read returned to the previous turn.
            # Reads alone never consume submissions or retire typed prompts.
            prior = self.pending_targets[0]
            if not prior.typed_turns and self.read_grant and self.read_count > prior.reads_at_enter:
                self.pending_targets.clear()
        if self.pending_targets and self.pending_targets[-1].identity == target:
            # Consecutive menu approvals need one guard. Count separately
            # typed questions so delayed hooks cannot skip over a queued turn.
            if self.typed_since_enter:
                self.pending_targets[-1].typed_turns += 1
            else:
                self.pending_targets[-1].reads_at_enter = self.read_count
        else:
            # Native hooks carry no submission ID. Once targets overlap,
            # neither callback order identifies the final question safely.
            self.mixed_targets = bool(self.pending_targets)
            if len(self.pending_targets) == self.pending_targets.maxlen:
                self.overflow += max(1, self.pending_targets[0].typed_turns)
            self.pending_targets.append(PendingTarget(target, int(self.typed_since_enter), self.read_count))
        self.typed_since_enter = False

    def hook_citation(self, prompt_tag=None):
        self.hook_seen = True
        record = self.citation(verify=True)
        target = self.target(record)
        match, self._menu_match = self._menu_match, None
        if (match and match[0] == target and prompt_tag
                and secrets.compare_digest(match[1], prompt_tag) and not self.overflow):
            # Only earlier bare Enter guards precede this exact typed
            # submission. Never skip a typed question or retarget a hook.
            self.pending_targets.clear()
            self.mixed_targets = False
            return record
        if self.overflow:
            self.overflow -= 1
            ambiguous = True
        elif self.pending_targets:
            ambiguous = self.mixed_targets or self.pending_targets[0].identity != target
            self.pending_targets[0].typed_turns -= 1
            if self.pending_targets[0].typed_turns <= 0:
                self.pending_targets.popleft()
        else:
            # A native CLI may also submit via its own controls.
            ambiguous = False
        if ambiguous:
            self.terminal.app.message = WITHHELD
            return None
        return record

    def caption(self):
        from .tui_embedded_terminal import TerminalContext
        record = self.citation()
        app = self.terminal.app
        now = time.monotonic()
        recent = frozenset(
            key for until, grant, keys in self.recent_reads
            if until > now and grant is self.read_grant and grant[1] == native_graph_reads.scope(app.view)
            for key in keys
        )
        if not record:
            return TerminalContext(None, self.notice or 'Select a scientific node.',
                                   False, self.hook_seen, recent)
        node_id = record['id']
        return TerminalContext(node_id, app.title(node_id),
                               self.pinned is not None, self.hook_seen, recent)

    def citation_details(self):
        record = self.citation(verify=True)
        if record is None:
            return [('No citation', self.notice or 'Select a scientific node.')]
        mode = 'Pinned' if self.pinned is not None else 'Following selection'
        return [
            (f"{mode} · @{record['id']}", self.terminal.app.title(record['id'])),
            ('Record context', f"{record['kind']} · {record['project_id']} / {record['episode_id']} / {record['ref']}"),
            ('Revision', record['revision']),
            *((key.replace('_', ' ').capitalize(), text) for key, text in record['fields'].items()),
            ('Source', ' · '.join(record['provenance']) or 'No source labels'),
            ('Authority', record['authority']),
        ]

    MAX_PEERS = 4

    def poll(self):
        now = time.monotonic()
        changed = False
        if self.read_grant and self.read_grant[1] != native_graph_reads.scope(self.terminal.app.view):
            self.read_grant = None
        while self.recent_reads and (self.recent_reads[0][0] <= now or
                                     self.recent_reads[0][1] is not self.read_grant):
            self.recent_reads.popleft()
            changed = True
        if len(self.peers) < self.MAX_PEERS:
            try:
                connection, _ = self.sock.accept()
            except BlockingIOError:
                pass
            else:
                connection.setblocking(False)
                self.peers[connection] = TerminalPeer(now + 1)
        for connection, peer in tuple(self.peers.items()):
            if now >= peer.deadline:
                self.close_peer(connection)
                continue
            try:
                if peer.outgoing is None:
                    size = 16_384 - len(peer.incoming)
                    chunk = connection.recv(size)
                    if not chunk:
                        self.close_peer(connection)
                        continue
                    peer.incoming.extend(chunk)
                    if peer.incoming[:1] == b'J' and not peer.incoming.endswith(b'\n'):
                        if len(peer.incoming) >= 16_384:
                            self.close_peer(connection)
                        continue
                    peer.generation = self.client_generation
                    peer.outgoing = self.read_message(bytes(peer.incoming), peer=peer)
                    if peer.outgoing is None:
                        self.close_peer(connection)
                        continue
                    changed = True
                # A short write can straddle a hook, detach or revision.
                # An incomplete page must never become a successful reply.
                if peer.receipt is not None and peer.grant is not self.read_grant:
                    self.close_peer(connection)
                    continue
                sent = connection.send(peer.outgoing)
                if sent == len(peer.outgoing):
                    if peer.receipt is not None and peer.generation == self.client_generation:
                        self.remember_read(peer.receipt)
                        changed = True
                    self.close_peer(connection)
                else:
                    peer.outgoing = peer.outgoing[sent:]
            except BlockingIOError:
                continue
            except OSError:
                self.close_peer(connection)
        return changed

    def read_message(self, message, *, peer=None):
        if message in (b'H', b'P'):
            if message == b'H' and self.client_key is not None:
                value = None
            elif message == b'H':
                self.hook_seen = True
                value = self.citation(verify=True)
            else:
                value = self.citation()
        elif message.startswith(b'J'):
            try:
                value = self.client_request(decode(message[1:]), peer=peer)
            except (ValueError, RecursionError):
                value = None
        else:
            return None
        payload = json.dumps(value, ensure_ascii=False).encode()
        return (payload if len(payload) < 100_000 else b'null') + b'\n'

    def client_request(self, request, *, peer=None):
        if not isinstance(request, dict):
            return None
        action, key = request.get('action'), request.get('key')
        if not isinstance(key, str) or not key.isascii():
            return None
        fields = {'action', 'key'}
        start = (action == 'begin' and set(request) == fields | {'client'}
                 and request['client'] in tuple(llm_terminal_client.CLIENTS))
        stop = action == 'end' and set(request) == fields
        if (start or stop) and secrets.compare_digest(key, self.picker_key):
            self.turn = self.delivery = self.read_grant = None
            self.hook_seen = False
            self.returned.clear()
            self.recent_reads.clear()
            self.client_generation += 1
            self.mixed_targets = False
            self.pending_targets.clear()
            self._typing = self._menu_match = None
            self.typed_since_enter = False
            self.overflow = 0
            self.client_name = request['client'] if start else None
            self._awaiting_startup = self.client_name == 'Claude Code' and self.embedded is not None
            if start and self.terminal.app.message == PICKER_HINT:
                self.terminal.app.message = ''
            self.client_key = secrets.token_hex(24) if start else None
            if start and self.graph_enabled and self.embedded is not None:
                return {'key': self.client_key, 'graph': True}
            return {'key': self.client_key}
        if self.client_key is None or not secrets.compare_digest(key, self.client_key):
            return None
        if action == 'startup' and set(request) == fields:
            # A single arrow/Enter choice before Claude's synchronous startup
            # hook is folder trust. Once started, arrows may recall a prompt.
            if self._awaiting_startup:
                self._awaiting_startup = False
                self.pending_targets.clear()
                self.typed_since_enter = False
            return None
        if action == 'read' and set(request) == fields | {'context_id', 'tool', 'arguments'}:
            return self.graph_read(request, peer)
        proposal_request = llm_terminal_client.PROPOSAL_REQUESTS.get(action) if isinstance(action, str) else None
        if proposal_request:
            schema, field = proposal_request
            if set(request) == fields | {'schema', 'turn_id', field} and request['schema'] == schema:
                return self.deliver_proposal(action, request['turn_id'], request[field])
            return None
        if action != 'cite' or set(request) not in (fields, fields | {'prompt_tag'}):
            return None
        self._awaiting_startup = False
        tag = request.get('prompt_tag')
        if tag is not None and (not isinstance(tag, str) or not tag.isascii() or len(tag) != 64):
            return None
        self.turn = self.delivery = self.read_grant = None
        if self.embedded is not None and not (self.overflow or self.pending_targets):
            return None
        record = self.hook_citation(tag)
        if record is None:
            return None
        if self.terminal.app.message == WITHHELD:
            self.terminal.app.message = ''
        result = dict(record)
        if self.graph_enabled and self.embedded is not None:
            identity = secrets.token_hex(16)
            self.read_grant = (identity, native_graph_reads.scope(self.terminal.app.view))
            result['context_id'] = identity
        if self.client_name in NATIVE_AUTHORS and record['kind'] not in native_graph_reads.IDENTITY_ONLY:
            self.turn = CitedTurn(secrets.token_hex(24), self.client_generation,
                                  json.dumps(record, ensure_ascii=False, sort_keys=True).encode(),
                                  len(self.terminal.app.paper.history.commands))
            result['edit_turn'] = self.turn.identity
        return result

    def graph_read(self, request, peer):
        if not self.read_grant or self.detached or request['context_id'] != self.read_grant[0]:
            return {'error': 'Graph unavailable. Check the link and ask a new question.'}
        try:
            graph = native_graph_reads.Graph.verified(self.terminal.app, self.read_grant[1])
        except (KeyError, ValueError, OSError, TypeError):
            self.read_grant = None
            return {'error': 'Graph changed or unavailable. Ask a new question.'}
        try:
            page = graph.read(request['tool'], request['arguments'])
        except ContractError as error:
            return {'error': str(error)}
        receipt = dict(revision=graph.scope[-1], complete=page['complete'],
                       entities=tuple(n['name'] for n in page['entities']),
                       relations=tuple(r['key'] for r in page['relations']))
        if peer is None:
            self.remember_read(receipt)
        else:
            # Do not claim delivery when a client abandons a partial response.
            peer.receipt = receipt
            peer.grant = self.read_grant
        return page

    def remember_read(self, receipt):
        self.read_count += 1
        self.returned.append(receipt)
        if self.read_grant and receipt['entities']:
            self.recent_reads.append((time.monotonic() + 5, self.read_grant, receipt['entities']))

    def deliver_proposal(self, action, turn_id, body):
        turn = self.turn
        if (turn is None or turn.generation != self.client_generation
                or not isinstance(turn_id, str) or not turn_id.isascii()
                or not secrets.compare_digest(turn_id, turn.identity)
                or self.project != self.terminal.app.view['project_id']):
            return {'status': 'refused', 'reason': 'Submit a new question with the intended card cited.'}
        try:
            if action == 'propose-topology':
                proposal = NativeTopology.from_request(turn, self.client_name, body, self.terminal.app.paper.history)
            elif action == 'propose-plan':
                proposal = NativePlan.from_request(turn, self.client_name, body)
                proposal.lineage()
            else:
                proposal = NativeNodeDraft.from_request(turn, self.client_name, body, self.terminal.app.paper.history)
        except ContractError as error:
            reason = 'Use the documented plan fields and review text limits.' if action == 'propose-plan' else str(error)
            return {'status': 'refused', 'reason': reason}
        pending = self.terminal.native_plans
        if self.delivery is not None:
            if self.delivery != proposal:
                return {'status': 'refused', 'reason': 'This question has already delivered a different proposal.'}
            return proposal.receipt(proposal.id in pending)
        if len(pending) >= 16:
            return {'status': 'refused', 'reason': 'Review pending proposals in the graph before sending another.'}
        pending[proposal.id] = self.delivery = proposal
        self.terminal.app.message = f"LLM proposal for @{proposal.target['id']} · Open Actions to review."
        return proposal.receipt(True)

    def close_peer(self, connection):
        del self.peers[connection]
        connection.close()

    def focus(self):
        if self.embedded is not None:
            chat = getattr(self.terminal.app, 'graph_chat', None)
            if chat and chat.current:
                chat.focus = None
                chat.current.pane_open = False
            ui = getattr(self.terminal.app, 'argument', None)
            if ui:
                ui.switch(self.terminal.app, True)
            else:
                self.embedded.focused = True
            return
        if not self.pane:
            return
        if self.pane.startswith('%'):
            subprocess.run(['tmux', 'select-pane', '-t', self.pane], check=True, capture_output=True, timeout=2)
        elif os.environ.get('HERDR_PANE_ID'):
            origin = ['--pane', os.environ['HERDR_PANE_ID'], '--direction', 'right']
            check = subprocess.run(['herdr', 'pane', 'neighbor', *origin], check=True, capture_output=True, timeout=2)
            try:
                neighbor = json.loads(check.stdout)['result']['neighbor']
                neighbor_id = neighbor['neighbor_pane_id'] if neighbor else None
            except (ValueError, KeyError, TypeError) as error:
                raise ContractError('Could not locate the linked terminal in Herdr.') from error
            if neighbor_id == self.pane:
                subprocess.run(['herdr', 'pane', 'focus', *origin], check=True, capture_output=True, timeout=2)

    def close(self):
        self.read_grant = self.client_key = self.turn = self.delivery = None
        self.returned.clear()
        self.recent_reads.clear()
        for connection in tuple(self.peers):
            self.close_peer(connection)
        if self.embedded is not None:
            self.embedded.close()
            if getattr(self.terminal.app, 'embedded_terminal', None) is self.embedded:
                self.terminal.app.embedded_terminal = None
        if self.session_files is not None:
            try:
                self.session_files.cleanup()
            except OSError:
                pass  # An unavailable or replaced path must not block shutdown.
            self.session_files = None
        self.sock.close()
        self.lease.close()
        self.runtime.cleanup()


def open_terminal(terminal):
    current = getattr(terminal, 'live_terminal', None)
    try:
        if current and current.project == terminal.app.view['project_id'] and current.active():
            current.focus()
            terminal.app.message = ''
            return
        if current:
            current.close()
            terminal.live_terminal = None
        current = LiveTerminal(terminal)
        try:
            current.launch()
        except BaseException:
            current.close()
            raise
        terminal.live_terminal = current
        terminal.app.message = ('Embedded emulator unavailable · using external LLM terminal.' if current.external
                                else PICKER_HINT)
    except (ContractError, OSError, ValueError, subprocess.SubprocessError) as error:
        terminal.app.message = 'LLM terminal unavailable · ' + str(error)
