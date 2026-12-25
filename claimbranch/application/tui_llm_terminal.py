"""Right-hand native CLI terminal with a session-scoped, on-demand cursor citation."""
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
from . import llm_terminal_client
from .native_graph_proposals import NativeNodeDraft, NativePlan, NativeTopology, citation_record
from .tui_claude_terminal import launch_dir, launch_host, prepare_folder


@dataclass
class TerminalPeer:
    deadline: float
    incoming: bytearray = field(default_factory=bytearray)
    outgoing: bytes | None = None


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


class LiveTerminal:
    def __init__(self, terminal):
        self.terminal = terminal
        self.pane = None
        self.external = False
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
        self.client_generation = 0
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
        for name in llm_terminal_client.CLIENTS:
            llm_terminal_client.configure(folder, str(self.endpoint), name)
        argv = [sys.executable, '-I', str(Path(llm_terminal_client.__file__).resolve()),
                'picker' if pyte is None else 'embedded-picker', str(self.endpoint), self.picker_key]
        if pyte is None:
            self.external = True
            self.pane = launch_host(folder, argv, replace_shell=True)
        else:
            self.embedded = EmbeddedTerminal(pyte, folder, argv, 76, 24)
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

    def caption(self):
        from .tui_embedded_terminal import TerminalContext
        record = self.citation()
        if not record:
            return TerminalContext(None, self.notice or 'Select a scientific node.',
                                   False, self.hook_seen)
        node_id = record['id']
        return TerminalContext(node_id, self.terminal.app.title(node_id),
                               self.pinned is not None, self.hook_seen)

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

    def poll(self):
        now = time.monotonic()
        if len(self.peers) < 4:
            try:
                connection, _ = self.sock.accept()
            except BlockingIOError:
                pass
            else:
                connection.setblocking(False)
                self.peers[connection] = TerminalPeer(now + 1)
        changed = False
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
                    peer.outgoing = self.read_message(bytes(peer.incoming))
                    if peer.outgoing is None:
                        self.close_peer(connection)
                        continue
                    changed = True
                sent = connection.send(peer.outgoing)
                if sent == len(peer.outgoing):
                    self.close_peer(connection)
                else:
                    peer.outgoing = peer.outgoing[sent:]
            except BlockingIOError:
                continue
            except OSError:
                self.close_peer(connection)
        return changed

    def read_message(self, message):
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
                value = self.client_request(decode(message[1:]))
            except (ValueError, RecursionError):
                value = None
        else:
            return None
        payload = json.dumps(value, ensure_ascii=False).encode()
        return (payload if len(payload) < 100_000 else b'null') + b'\n'

    def client_request(self, request):
        if not isinstance(request, dict):
            return None
        action, key = request.get('action'), request.get('key')
        if not isinstance(key, str) or not key.isascii():
            return None
        fields = {'action', 'key'}
        start = (action == 'begin' and set(request) == fields | {'client'}
                 and request['client'] in NATIVE_AUTHORS)
        stop = action == 'end' and set(request) == fields
        if (start or stop) and secrets.compare_digest(key, self.picker_key):
            self.turn = self.delivery = None
            self.hook_seen = False
            self.client_generation += 1
            self.client_name = request['client'] if start else None
            self.client_key = secrets.token_hex(24) if start else None
            return {'key': self.client_key}
        if self.client_key is None or not secrets.compare_digest(key, self.client_key):
            return None
        proposal_request = llm_terminal_client.PROPOSAL_REQUESTS.get(action) if isinstance(action, str) else None
        if proposal_request:
            schema, field = proposal_request
            if set(request) == fields | {'schema', 'turn_id', field} and request['schema'] == schema:
                return self.deliver_proposal(action, request['turn_id'], request[field])
            return None
        if action != 'cite' or set(request) != fields:
            return None
        self.hook_seen = True
        record = self.citation(verify=True)
        self.turn = self.delivery = None
        if record is not None and record['kind'] not in ('manuscript-anchor', 'critique-question'):
            self.turn = CitedTurn(secrets.token_hex(24), self.client_generation,
                                  json.dumps(record, ensure_ascii=False, sort_keys=True).encode(),
                                  len(self.terminal.app.paper.history.commands))
            return {**record, 'edit_turn': self.turn.identity}
        return record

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
        for connection in tuple(self.peers):
            self.close_peer(connection)
        if self.embedded is not None:
            self.embedded.close()
            if getattr(self.terminal.app, 'embedded_terminal', None) is self.embedded:
                self.terminal.app.embedded_terminal = None
        self.sock.close()
        self.lease.close()
        self.runtime.cleanup()


def open_terminal(terminal):
    current = getattr(terminal, 'live_terminal', None)
    try:
        if current and current.project == terminal.app.view['project_id'] and current.active():
            current.focus()
            terminal.app.message = 'Use the open LLM terminal. Its enabled prompt hook attaches the graph reference.'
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
                                else 'LLM terminal open · choose a CLI and enable its prompt hook.')
    except (ContractError, OSError, ValueError, subprocess.SubprocessError) as error:
        terminal.app.message = 'LLM terminal unavailable · ' + str(error)
