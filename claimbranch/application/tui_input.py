"""Mouse negotiation and bounded pointer reports, separate from keyboard input."""
from dataclasses import dataclass
import re
import sys


MAX_INPUT_BYTES = 256 * 1024
CITATION_KEYS = frozenset({"A", "D"})


@dataclass(frozen=True)
class Wheel:
    x: int
    y: int
    dx: int = 0
    dy: int = 0


@dataclass(frozen=True)
class PrimaryButton:
    x: int
    y: int
    pressed: bool


@dataclass(frozen=True)
class PrimaryClick:
    """A single ncurses report for a matched press and release."""
    x: int
    y: int


def sgr_mouse(suffix):
    match = re.fullmatch(r'\[<(\d{1,3});(\d{1,5});(\d{1,5})([Mm])', suffix)
    if not match:
        return None
    button, x, y = map(int, match.group(1, 2, 3))
    if not x or not y:
        return None
    pressed = match[4] == 'M'
    if button == 0:
        return PrimaryButton(x - 1, y - 1, pressed)
    if pressed and button in (64, 65, 66, 67):
        return Wheel(x - 1, y - 1, (0, 0, -1, 1)[button - 64], (-1, 1, 0, 0)[button - 64])
    return None


class Mouse:
    def __init__(self, curses):
        self.curses, self.owner, self.enabled = curses, None, False
        try:
            prefix = curses.tigetstr('kmous')
            if prefix == b'\x1b[M':
                # Older ncurses recognizes only X10. Leave it disabled and
                # request SGR explicitly so our bounded parser owns the bytes.
                self.owner = 'sgr'
            elif prefix == b'\x1b[<' and hasattr(curses, 'BUTTON5_PRESSED'):
                self.owner = 'curses'
        except (AttributeError, curses.error):
            pass

    def set(self, enabled):
        self.enabled = bool(enabled and self.owner)
        c = self.curses
        native = self.enabled and self.owner == 'curses'
        c.mousemask(c.ALL_MOUSE_EVENTS if native else 0)
        if native:
            # ncurses 6.6 can strand a buffered release with a zero interval.
            # Arm its shortest positive wait after enabling the mouse driver.
            c.mouseinterval(1)
        sys.stdout.write('\x1b[?1000h\x1b[?1006h' if self.enabled else
                         '\x1b[?1006l\x1b[?1000l')
        sys.stdout.flush()

    def read(self):
        if not self.enabled or self.owner != 'curses':
            return None
        c = self.curses
        try:
            _, x, y, _, state = c.getmouse()
        except c.error:
            return None
        if state & c.BUTTON4_PRESSED:
            return Wheel(x, y, dy=-1)
        if state & c.BUTTON5_PRESSED:
            return Wheel(x, y, dy=1)
        if state & (c.BUTTON_ALT | c.BUTTON_CTRL | c.BUTTON_SHIFT):
            return None
        if state == c.BUTTON1_PRESSED:
            return PrimaryButton(x, y, True)
        if state == c.BUTTON1_RELEASED:
            return PrimaryButton(x, y, False)
        if state == c.BUTTON1_CLICKED:
            return PrimaryClick(x, y)
        return None
