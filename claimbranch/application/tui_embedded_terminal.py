"""Render one native CLI PTY inside the ClaimBranch frame."""
from collections import deque
from dataclasses import dataclass
from copy import copy
import re
import time
import unicodedata
import errno
import fcntl
import os
import pty
import signal
import struct
import subprocess
import sys
import termios

from claimbranch.core.canonical import ContractError
from .tui_model import clip
from .tui_input import MAX_INPUT_BYTES, PrimaryDrag
from .tui_terminal_colors import cell_style


PASTE_WRAPPERS = 12
KEYS = {
    'up': b'\x1b[A', 'down': b'\x1b[B', 'right': b'\x1b[C', 'left': b'\x1b[D',
    'home': b'\x1b[H', 'end': b'\x1b[F', 'page-up': b'\x1b[5~', 'page-down': b'\x1b[6~',
    'delete': b'\x1b[3~', 'backspace': b'\x7f', 'enter': b'\r', 'escape': b'\x1b',
    'tab': b'\t', 'backtab': b'\x1b[Z', 'interrupt': b'\x03', 'keep': b'\x13',
    'redraw': b'\x0c', 'undo': b'\x1f', 'redo': b'\x19', 'suspend': b'\x1a',
    'source': b'\x0f', 'reuse-reason': b'\x12',
}
ALTERNATE_SCREEN = {47, 1047, 1049}
MOUSE_MODES = {1000, 1002, 1003}
SHARED_PRIVATE_MODES = {1, 25, 1006, 2004} | MOUSE_MODES


@dataclass(frozen=True)
class TerminalContext:
    node_id: str | None
    title: str
    pinned: bool
    hook_seen: bool
    returned: frozenset[str] = frozenset()


class TerminalStream:
    """Consume kitty keyboard pops that pyte 0.8.2 prints as text."""
    def __init__(self, pyte, screens):
        self.parser = pyte.ByteStream(screens)
        self.tail = b''

    def feed(self, data):
        data = self.tail + data
        self.tail = b''
        start = data.rfind(b'\x1b', max(0, len(data) - 12))
        if start >= 0 and re.fullmatch(rb'\x1b(?:\[(?:<[0-9]{0,9})?)?', data[start:]):
            self.tail = data[start:]
            data = data[:start]
        if data:
            self.parser.feed(re.sub(rb'\x1b\[<[0-9]{0,9}u', b'', data))


class ScreenPair:
    """Direct escape-sequence events to the primary or alternate screen."""
    def __init__(self, pyte, columns, rows, reply):
        from wcwidth import wcwidth
        self.width = wcwidth
        self.frozen = None
        class PrimaryScreen(pyte.Screen):
            def reset(self):
                self.history = deque(maxlen=300)
                self.offset = 0
                super().reset()

            def erase_in_display(self, how=0, *args, **kwargs):
                if how == 3:
                    self.history.clear()
                    self.offset = 0
                    return
                super().erase_in_display(how, *args, **kwargs)

            def remember(self, row):
                self.history.append(dict(self.buffer.get(row, {})))
                if self.offset:
                    self.offset = min(self.offset + 1, len(self.history))

            def index(self):
                top, bottom = self.margins or (0, self.lines - 1)
                if top == 0 and self.cursor.y == bottom:
                    self.remember(0)
                super().index()

        self.primary = PrimaryScreen(columns, rows)
        self.alternate = pyte.Screen(columns, rows)
        self.origin_mode = pyte.modes.DECOM
        self.screen = self.primary
        for screen in (self.primary, self.alternate):
            screen.write_process_input = reply

    def __getattr__(self, name):
        # The parser binds event handlers once. Resolve the screen on each event.
        getattr(self.screen, name)
        return lambda *args, **kwargs: getattr(self.screen, name)(*args, **kwargs)

    def draw(self, data):
        # pyte aborts the rest of a text run on a variation selector or joiner.
        if not data.isascii():
            data = ''.join(c for c in data if self.width(c) > 0 or unicodedata.combining(c))
        self.screen.draw(data)

    def thaw_if_timed_out(self):
        if self.frozen is not None and time.monotonic() >= self.deadline:
            self.frozen = None
            return True
        return False

    def report_device_status(self, *params, private=False):
        # pyte 0.8.2 dispatches DECXCPR with private=True to a handler that
        # accepts only ordinary DSR. Reply on the active virtual screen.
        screen = self.screen
        if params == (6,):
            row = screen.cursor.y + 1
            if self.origin_mode in screen.mode and screen.margins is not None:
                row -= screen.margins.top
            column = min(screen.cursor.x + 1, screen.columns)
            prefix = '?' if private else ''
            screen.write_process_input(f'\x1b[{prefix}{row};{column}R')
        elif not private and params == (5,):
            screen.report_device_status(5)

    def report_device_attributes(self, *params, private=False):
        # A private or multi-parameter reply is not a primary DA request.
        if not private and params == (0,):
            self.screen.report_device_attributes(0)

    def set_mode(self, *modes, private=False):
        if private and 2026 in modes and self.frozen is None:
            # Cells are immutable. Keep the last complete grid between PTY reads.
            self.frozen = copy(self.screen)
            self.frozen.cursor = copy(self.screen.cursor)
            if self.screen is self.primary and self.primary.offset:
                self.frozen.history = self.primary.history.copy()
            self.frozen.buffer = {y: dict(line) for y, line in self.screen.buffer.items()}
            self.deadline = time.monotonic() + .150
        if private and ALTERNATE_SCREEN.intersection(modes):
            if self.screen is self.primary:
                if 1049 in modes:
                    self.primary.save_cursor()
                self.primary.offset = 0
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
        if private and 2026 in modes:
            self.frozen = None
        if private and ALTERNATE_SCREEN.intersection(modes):
            if self.screen is self.alternate and 1049 in modes:
                self.primary.restore_cursor()
            self.screen = self.primary
        self.screen.reset_mode(*(mode for mode in modes if not private or mode not in ALTERNATE_SCREEN),
                               private=private)
        if private and self.screen is self.alternate:
            self.primary.reset_mode(*SHARED_PRIVATE_MODES.intersection(modes), private=True)

    def resize(self, columns, rows):
        # The frozen buffer is independent. Clip it to the new viewport until
        # the producer completes its synchronized update or the deadline fires.
        for screen in (self.primary, self.alternate):
            if rows < screen.lines:
                # pyte drops the top even when the cursor fits. Only scroll
                # enough to keep the input line in view, trimming below it.
                shift = max(0, screen.cursor.y + 1 - rows)
                if screen is self.primary:
                    for row in range(shift):
                        self.primary.remember(row)
                kept = {y - shift: line for y, line in screen.buffer.items()
                        if shift <= y < shift + rows}
                screen.buffer.clear()
                screen.buffer.update(kept)
                screen.lines = rows
                screen.cursor.y -= shift
                screen.set_margins()
            screen.resize(lines=rows, columns=columns)
            screen.cursor.x = min(screen.cursor.x, columns - 1)


def copy_text(text):
    """Only an explicit selection action may write to the host clipboard."""
    if sys.platform == 'darwin':
        command = ['/usr/bin/pbcopy']
    elif os.environ.get('WAYLAND_DISPLAY') and os.path.isfile('/usr/bin/wl-copy'):
        command = ['/usr/bin/wl-copy']
    elif os.environ.get('DISPLAY') and os.path.isfile('/usr/bin/xclip'):
        command = ['/usr/bin/xclip', '-selection', 'clipboard']
    else:
        raise OSError('No supported clipboard')
    subprocess.run(command, input=text.encode('utf-8'), check=True, timeout=2,
                   env={**os.environ, 'LC_ALL': 'en_US.UTF-8'},
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@dataclass
class TextSelection:
    # Freeze only the displayed CLI cells. The PTY continues to drain.
    cells: list
    start: tuple
    end: tuple
    released: bool = False

    def spans(self):
        (top, left), (bottom, right) = sorted((self.start, self.end))
        for y in range(top, bottom + 1):
            row = self.cells[y]
            a = left if y == top else 0
            b = right + 1 if y == bottom else len(row)
            if a and not row[a][0]:  # second cell of a wide glyph
                a -= 1
            if b < len(row) and not row[b][0]:
                b += 1
            yield y, a, b

    def text(self):
        return '\n'.join(''.join(ch for ch, _ in self.cells[y][a:b]).rstrip()
                         for y, a, b in self.spans())


class EmbeddedTerminal:
    def __init__(self, pyte, directory, argv, columns, rows, *, picker_key=None):
        self.focused = True
        self.size = (columns, rows)
        self.pending = deque()
        self.queued = 0
        self.notice = ''
        self.output_error = False
        self.screens = ScreenPair(pyte, columns, rows, lambda text: self.send(text.encode()))
        self.stream = TerminalStream(pyte, self.screens)
        env = {**os.environ, 'TERM': 'xterm-256color'}
        env.pop('CLAIMBRANCH_PICKER_KEY', None)
        env.pop('CLAIMBRANCH_GRAPH_CLIENT_KEY', None)
        if picker_key:
            env['CLAIMBRANCH_PICKER_KEY'] = picker_key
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
        if self.queued + len(data) > MAX_INPUT_BYTES + PASTE_WRAPPERS:
            self.notice = 'Input is busy. Try again after the CLI catches up.'
            return
        self.notice = ''
        self.pending.append(data)
        self.queued += len(data)
        self.flush()
        return True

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
        changed = self.screens.thaw_if_timed_out()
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
            try:
                self.stream.feed(data)
            except (TypeError, ValueError, LookupError, OverflowError, AssertionError):
                # Invalid control sequences can reach a pyte handler with
                # unsupported arguments. Don't forward raw output to the host
                # or keep accepting input against a partially decoded screen.
                self.output_error = True
                self.close()
                return True
            changed = True
        return changed and self.screens.frozen is None

    selection = None
    visible = None
    copy_button = None

    def copy_selection(self):
        selected = self.selection
        self.selection = self.copy_button = None
        text = selected.text()
        if not text.strip():
            self.notice = 'No text selected.'
            return
        try:
            copy_text(text)
            self.notice = 'Copied selection'
        except (OSError, subprocess.SubprocessError):
            self.notice = 'Clipboard unavailable · use Host / copy in settings.'

    def pointer(self, event):
        if self.visible is None:
            return False
        x, y, width, height = self.viewport
        point = event.y - y, event.x - x
        inside = 0 <= point[0] < height and 0 <= point[1] < width
        if isinstance(event, PrimaryDrag):
            if self.selection and not self.selection.released and inside:
                self.selection.end = point
            return True
        if self.copy_button and self.selection and self.selection.released:
            bx, by = self.copy_button
            if by == event.y and bx <= event.x < bx + 6:
                if event.pressed:
                    self._copy_pressed = True
                elif getattr(self, '_copy_pressed', False):
                    self._copy_pressed = False
                    self.copy_selection()
                return True
        self._copy_pressed = False
        if event.pressed:
            self.selection = self.copy_button = None
            if inside:
                self.selection = TextSelection(self.visible, point, point)
            return False  # ordinary matched clicks still set focus
        if self.selection and not self.selection.released:
            if inside and point != self.selection.start:
                self.selection.end = point
                self.selection.released = True
                self.focused = True
                return True
            self.selection = None
        return False

    def wheel(self, event):
        self.selection = self.copy_button = None
        x, y, width, height = getattr(self, 'viewport', (0, 0, 0, 0))
        if not (x <= event.x < x + width and y <= event.y < y + height):
            return
        screen = self.screens.screen
        if (1006 << 5 in screen.mode and
                any(mode << 5 in screen.mode for mode in MOUSE_MODES)):
            button = (64 if event.dy < 0 else 65) if event.dy else (66 if event.dx < 0 else 67)
            report = f'\x1b[<{button};{event.x - x + 1};{event.y - y + 1}M'
            self.send(report.encode() * min(8, abs(event.dy or event.dx)))
        elif screen is self.screens.primary:
            screen.offset = max(0, min(len(screen.history), screen.offset - 3 * event.dy))

    def key(self, event):
        self.screens.primary.offset = 0
        if isinstance(event, tuple) and event[0] == 'paste-error':
            self.notice = event[1]
            return
        if isinstance(event, tuple) and event[0] in ('paste', 'terminal-sequence'):
            text = event[1]
            if event[0] == 'paste':
                if len(text.encode()) > MAX_INPUT_BYTES:
                    self.notice = 'Paste exceeds 256 KiB. Nothing pasted.'
                    return
                if '\x1b' in text or '\0' in text:
                    self.notice = 'Unsupported paste controls. Nothing pasted.'
                    return
            if event[0] == 'paste' and (2004 << 5) in self.screens.screen.mode:
                text = '\x1b[200~' + text + '\x1b[201~'
            elif event[0] == 'paste':
                # A paste into a prompt without bracketed paste must not submit.
                if any(not c.isprintable() for c in text):
                    self.notice = 'CLI needs bracketed paste for multiline text. Nothing pasted.'
                    return
            return self.send(text.encode())
        elif isinstance(event, str):
            data = KEYS.get(event, event.encode() if len(event) == 1 else b'')
            if event in ('up', 'down', 'left', 'right', 'home', 'end') and (1 << 5) in self.screens.screen.mode:
                data = b'\x1bO' + data[-1:]
            return self.send(data)

    def draw(self, frame, x, y, width, height, *, context=None):
        x, y, width, height = frame.panel(x, y, width, height, 'LLM TERMINAL', self.focused, terminal=True)
        columns = max(1, width - 4)
        body_start = 3
        if context:
            if context.node_id:
                pin = 'Pinned · ' if context.pinned else ''
                reference = f"{pin}@{context.node_id} · {context.title}"
            else:
                reference = context.title if context.title.startswith('Detached') else 'No citation · ' + context.title
            frame.put(y + 2, x + 2, clip(reference, columns),
                      'accent' if context.node_id else 'warning', columns)
        rows = max(1, height - body_start - 1)
        self.resize(columns, rows)
        screen = getattr(self.screens, 'frozen', None) or self.screens.screen
        viewport = (x + 2, y + body_start, columns, rows)
        if viewport != getattr(self, 'viewport', None):
            self.selection = self.copy_button = None
            self._lines = {}
        self.viewport = viewport
        offset = getattr(screen, 'offset', 0)
        left, top, _, _ = viewport
        for row in range(rows if not self.selection else 0):
            line = screen.history[row - offset] if row < offset else screen.buffer.get(row - offset)
            if not line:
                self._lines.pop(row, None)
                continue
            # pyte mutates each row in place, but its individual cells are
            # immutable. Compare a shallow snapshot including ANSI styles.
            if line == self._lines.get(row):
                frame.cells[top + row][left:left + columns] = self.visible[row]
                continue
            self._lines[row] = dict(line)
            for column, cell in line.items():
                if 0 <= column < columns and cell.data:
                    frame.put(top + row, left + column, cell.data, cell_style(cell), columns - column)
        if self.notice:
            frame.put(y + height - 1, x + 2, self.notice, 'warning', columns)
        elif offset:
            frame.put(y + height - 1, x + 2, f'{offset} lines back · Type to return', 'muted', columns)
        if self.focused and not offset and not screen.cursor.hidden:
            frame.cursor = (y + body_start + min(rows - 1, max(0, screen.cursor.y)),
                            x + 2 + min(columns - 1, max(0, screen.cursor.x)))

        if self.selection:
            for i, cells in enumerate(self.selection.cells):
                frame.cells[top + i][left:left + columns] = cells
            if self.selection.start != self.selection.end:
                for i, a, b in self.selection.spans():
                    for j in range(a, b):
                        frame.cells[top+i][left+j] = self.selection.cells[i][j][0], 'selected_meta'
                frame.cursor = None
                if self.selection.released:
                    self.copy_button = left, top-1
                    frame.fill(top-1, left, columns, 'body')
                    frame.put(top-1, left, '[Copy]  Ctrl+C copy · Esc cancel', 'accent', columns)
        else:
            self.visible = [row[left:left + columns] for row in frame.cells[top:top + rows]]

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
