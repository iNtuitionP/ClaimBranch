"""Map native CLI styles onto a bounded set of curses pairs owned by this screen."""
from functools import lru_cache
from typing import NamedTuple
import os


ANSI = ('black', 'red', 'green', 'brown', 'blue', 'magenta', 'cyan', 'white')
CUBE = (0, 95, 135, 175, 215, 255)


class TerminalStyle(NamedTuple):
    fg: str
    bg: str
    bold: bool
    reverse: bool
    underline: bool
    italic: bool
    blink: bool


def cell_style(cell):
    if not hasattr(cell, 'fg'):
        return 'lead' if cell.bold else 'body'
    return TerminalStyle(cell.fg, cell.bg, cell.bold, cell.reverse, cell.underscore,
                         cell.italics, cell.blink)


@lru_cache(maxsize=1024)
def color_index(value, count, default):
    name = value.removeprefix('bright')
    if name in ANSI:
        return ANSI.index(name) + (8 if count >= 16 and name != value else 0)
    if len(value) != 6:
        return default
    try:
        rgb = tuple(int(value[i:i+2], 16) for i in (0, 2, 4))
    except ValueError:
        return default
    if count < 256:
        return sum(1 << i for i, channel in enumerate(rgb) if channel >= 128)
    r, g, b = [min(range(6), key=lambda i: abs(CUBE[i] - channel)) for channel in rgb]
    gray = max(0, min(23, round((sum(rgb) / 3 - 8) / 10)))
    gray_error = sum((channel - (8 + gray * 10)) ** 2 for channel in rgb)
    cube_error = sum((channel - CUBE[i]) ** 2 for channel, i in zip(rgb, (r, g, b)))
    return 232 + gray if gray_error < cube_error else 16 + 36 * r + 6 * g + b


class TerminalPalette:
    def __init__(self, driver, body):
        self.driver, self.body = driver, body
        self.pairs = {}
        self.count = driver.COLORS if driver.has_colors() and not os.environ.get('NO_COLOR') else 0

    def attr(self, style):
        c = self.driver
        attr = self.body
        if self.count >= 8 and (style.fg != 'default' or style.bg != 'default'):
            fg = color_index(style.fg, self.count, 253 if self.count >= 256 else 7)
            bg = color_index(style.bg, self.count, 235 if self.count >= 256 else 0)
            key = fg, bg
            if key not in self.pairs:
                # The graph owns pairs 1..31. Never redefine a pair in a live frame.
                pair = 32 + len(self.pairs)
                if pair < min(c.COLOR_PAIRS, 256):
                    try:
                        c.init_pair(pair, fg, bg)
                        self.pairs[key] = c.color_pair(pair)
                    except (c.error, ValueError, OverflowError):
                        self.pairs[key] = self.body
            attr = self.pairs.get(key, self.body)
        if style.reverse:
            attr |= c.A_REVERSE
        if style.bold:
            attr |= c.A_BOLD
        if style.underline:
            attr |= c.A_UNDERLINE
        if style.italic:
            attr |= getattr(c, 'A_ITALIC', c.A_UNDERLINE)
        if style.blink:
            attr |= c.A_BLINK
        return attr
