"""Render one native CLI PTY inside the ClaimBranch frame."""
from collections import deque
from dataclasses import dataclass
import errno
import fcntl
import os
import pty
import signal
import struct
import termios

from claimbranch.core.canonical import ContractError
from .tui_model import excerpt


KEYS = {
    'up': b'\x1b[A', 'down': b'\x1b[B', 'right': b'\x1b[C', 'left': b'\x1b[D',
    'home': b'\x1b[H', 'end': b'\x1b[F', 'page-up': b'\x1b[5~', 'page-down': b'\x1b[6~',
    'delete': b'\x1b[3~', 'backspace': b'\x7f', 'enter': b'\r', 'escape': b'\x1b',
    'tab': b'\t', 'backtab': b'\x1b[Z', 'interrupt': b'\x03', 'keep': b'\x13',
    'redraw': b'\x0c', 'undo': b'\x1f', 'redo': b'\x19', 'suspend': b'\x1a',
    'source': b'\x0f', 'reuse-reason': b'\x12',
}
ALTERNATE_SCREEN = {47, 1047, 1049}
SHARED_PRIVATE_MODES = {1, 25, 2004}


@dataclass(frozen=True)
class TerminalContext:
    node_id: str | None
    title: str
    pinned: bool
    hook_seen: bool


class ScreenPair:
    """Direct escape-sequence events to the primary or alternate screen."""
    def __init__(self, pyte, columns, rows, reply):
        self.primary = pyte.Screen(columns, rows)
        self.alternate = pyte.Screen(columns, rows)
        self.screen = self.primary
        for screen in (self.primary, self.alternate):
            screen.write_process_input = reply

    def __getattr__(self, name):
        # The parser binds event handlers once. Resolve the screen on each event.
        getattr(self.screen, name)
        return lambda *args, **kwargs: getattr(self.screen, name)(*args, **kwargs)

    def set_mode(self, *modes, private=False):
        if private and ALTERNATE_SCREEN.intersection(modes):
            if self.screen is self.primary:
                if 1049 in modes:
                    self.primary.save_cursor()
                self.alternate.reset()
                self.alternate.set_mode(*(mode for mode in SHARED_PRIVATE_MODES
                                          if mode << 5 in self.primary.mode), private=True)
                self.alternate.reset_mode(*(mode for mode in SHARED_PRIVATE_MODES
                                            if mode << 5 not in self.primary.mode), private=True)
                self.screen = self.alternate
        self.screen.set_mode(*(mode for mode in modes if not private or mode not in ALTERNATE_SCREEN),
                             private=private)
        if private and self.screen is self.alternate:
            self.primary.set_mode(*SHARED_PRIVATE_MODES.intersection(modes), private=True)

    def reset_mode(self, *modes, private=False):
        if private and ALTERNATE_SCREEN.intersection(modes):
            if self.screen is self.alternate and 1049 in modes:
                self.primary.restore_cursor()
            self.screen = self.primary
        self.screen.reset_mode(*(mode for mode in modes if not private or mode not in ALTERNATE_SCREEN),
                               private=private)
        if private and self.screen is self.alternate:
            self.primary.reset_mode(*SHARED_PRIVATE_MODES.intersection(modes), private=True)

    def resize(self, columns, rows):
        for screen in (self.primary, self.alternate):
            screen.resize(lines=rows, columns=columns)


class EmbeddedTerminal:
    def __init__(self, pyte, directory, argv, columns, rows):
        self.focused = True
        self.size = (columns, rows)
        self.pending = deque()
        self.queued = 0
        self.notice = ''
        self.screens = ScreenPair(pyte, columns, rows, lambda text: self.send(text.encode()))
        self.stream = pyte.ByteStream(self.screens)
        env = {**os.environ, 'TERM': 'xterm-256color'}
        self.pid, self.fd = pty.fork()
        if not self.pid:
            try:
                fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', rows, columns, 0, 0))
                os.chdir(directory)
                os.execve(argv[0], argv, env)
            except OSError:
                os.write(2, b'Could not start the ClaimBranch CLI picker.\r\n')
            finally:
                os._exit(126)
        try:
            os.set_blocking(self.fd, False)
        except OSError:
            self.close()
            raise

    def resize(self, columns, rows):
        if self.fd is not None and self.size != (columns, rows):
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack('HHHH', rows, columns, 0, 0))
            self.screens.resize(columns, rows)
            self.size = (columns, rows)

    def send(self, data):
        if self.fd is None or not data:
            return
        if self.queued + len(data) > 64 * 1024:
            self.notice = 'Input is busy. Try again after the CLI catches up.'
            return
        self.notice = ''
        self.pending.append(data)
        self.queued += len(data)
        self.flush()

    def flush(self):
        while self.pending and self.fd is not None:
            data = self.pending[0]
            try:
                written = os.write(self.fd, data)
            except BlockingIOError:
                break
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                break
            if not written:
                break
            self.queued -= written
            if written == len(data):
                self.pending.popleft()
            else:
                self.pending[0] = data[written:]
                break

    def poll(self):
        self.flush()
        changed = False
        for _ in range(4):
            try:
                data = os.read(self.fd, 16_384)
            except BlockingIOError:
                break
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                data = b''
            if not data:
                self.close()
                return True
            self.stream.feed(data)
            changed = True
        return changed

    def key(self, event):
        if isinstance(event, tuple) and event[0] in ('paste', 'terminal-sequence'):
            text = event[1]
            if event[0] == 'paste' and (2004 << 5) in self.screens.screen.mode:
                text = '\x1b[200~' + text.replace('\x1b', '') + '\x1b[201~'
            elif event[0] == 'paste':
                # A paste into a prompt without bracketed paste must not submit.
                text = ''.join(c if c.isprintable() else ' ' for c in text)
            self.send(text.encode())
        elif isinstance(event, str):
            self.send(KEYS.get(event, event.encode() if len(event) == 1 else b''))

    def draw(self, frame, x, y, width, height, *, context=None):
        x, y, width, height = frame.panel(x, y, width, height, 'LLM TERMINAL', self.focused, terminal=True)
        columns = max(1, width - 4)
        body_start = 4
        if context:
            hook = 'Hook active' if context.hook_seen else 'Hook pending'
            mode = 'Pinned' if context.pinned else 'Following'
            reference = f"Next citation · @{context.node_id} · {mode}" if context.node_id else 'No citation'
            if context.node_id and len(reference) > columns:
                reference = f"{mode} · @{context.node_id}"
            status_room = len(hook) + 2 if columns >= len(reference) + len(hook) + 2 else 0
            frame.put(y + 2, x + 2, reference, 'accent', columns - status_room)
            if status_room:
                frame.put(y + 2, x + width - 2 - len(hook), hook,
                          'muted' if context.hook_seen else 'warning')
            title = excerpt(context.title, columns, 2 if height >= 18 else 1)
            for index, line in enumerate(title):
                frame.put(y + 3 + index, x + 2, line, 'muted', columns)
            body_start = 3 + max(1, len(title))
        rows = max(1, height - body_start - 1)
        self.resize(columns, rows)
        screen = self.screens.screen
        for row in range(rows):
            line = screen.buffer.get(row)
            if line:
                for column, cell in line.items():
                    if 0 <= column < columns and cell.data:
                        style = 'selected' if cell.reverse else 'lead' if cell.bold else 'body'
                        frame.put(y + body_start + row, x + 2 + column, cell.data, style, columns - column)
        if self.notice:
            frame.put(y + height - 1, x + 2, self.notice, 'warning', columns)
        if self.focused and not screen.cursor.hidden:
            frame.cursor = (y + body_start + min(rows - 1, max(0, screen.cursor.y)),
                            x + 2 + min(columns - 1, max(0, screen.cursor.x)))

    def close(self):
        if self.fd is None:
            return
        os.close(self.fd)
        self.fd = None
        self.pending.clear()
        try:
            if os.waitpid(self.pid, os.WNOHANG)[0]:
                return
            try:
                os.killpg(self.pid, signal.SIGKILL)
            except (PermissionError, ProcessLookupError):
                try:
                    os.kill(self.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            os.waitpid(self.pid, 0)
        except ChildProcessError:
            pass


def emulator():
    try:
        import pyte
    except ImportError as error:
        raise ContractError('The built-in LLM terminal requires pyte 0.8.2 in this Python environment.') from error
    return pyte
