"""Pixel-art icons for the editor's tool buttons, drawn from 16 x 16 text grids and scaled up 2x.

Grid characters: '.' transparent, '#' outline, 'y' pencil body, 'e' eraser, 'm' metal band (and the drag
handles on the line / rectangle), 't' bare wood, 'g' graphite, 'o' bucket inside, 'p' the mark / paint (drawn
in the 'ink' color, which follows the button state).
"""
from __future__ import annotations

import pygame

from .constants import ACCENT, TEXT

SCALE = 2

PEN = [
    "................",
    "............##..",
    "...........#ee#.",
    "..........#eeee#",
    ".........#mmee#.",
    "........#yymm#..",
    ".......#yyyy#...",
    "......#yyyy#....",
    ".....#yyyy#.....",
    "....#tyyy#......",
    "...#ttty#.......",
    "...#ttt#........",
    "...gg##.........",
    "..gg.....pp.....",
    "...pp...p..p...p",
    ".....ppp....ppp.",
]

PEN2 = [
    "................",
    "............##..",
    "...........#ee#.",
    "..........#eeee#",
    ".........#mmee#.",
    "........#yymm#..",
    ".......#yyyy#...",
    "......#yyyy#....",
    ".....#yyyy#.....",
    "....#tyyy#......",
    "...#ttty#.......",
    "...#ttt#........",
    "...gg##...pp....",
    "..ggpp..pppppp..",
    "..pppppppp..pppp",
    "....pppp......pp",
]

AIR = [             # the airbrush: a spray can, a cloud of dots out of its nozzle
    "..p..p..........",
    "p..p..p.........",
    "..p...p..####...",
    "p..p..pp#gggg#..",
    ".p..p.p.#gggg#..",
    "p..p....######..",
    ".......########.",
    ".......#mmmmmm#.",
    ".......#meeeem#.",
    ".......#meeeem#.",
    ".......#meeeem#.",
    ".......#mmmmmm#.",
    ".......#mmmmmm#.",
    ".......#mmmmmm#.",
    ".......########.",
    "................",
]

FILL = [
    ".....###........",
    "....#...#.......",
    "...#..####......",
    "..#.##oooo#.....",
    "..##ooooooo#....",
    ".#oooooooooo#...",
    ".#ooooooooopp#..",
    "#oooooooooppppp.",
    ".#ooooooopppppp.",
    "..##oooopp##.pp.",
    "....##opp#...pp.",
    "......###....pp.",
    ".............pp.",
    "..............p.",
    "...........pppp.",
    "..........pppppp",
]

LINE = [
    "................",
    "..........mmmmm.",
    "..........m...m.",
    "..........m.p.m.",
    "..........mp..m.",
    "..........pmmmm.",
    ".........p......",
    "........p.......",
    ".......p........",
    "......p.........",
    ".mmmmp..........",
    ".m..pm..........",
    ".m.p.m..........",
    ".m...m..........",
    ".mmmmm..........",
    "................",
]

RECT = [
    "................",
    "................",
    ".mmmmm..........",
    ".m...m..........",
    ".m.pppppppppp...",
    ".m.p.m......p...",
    ".mmpmm......p...",
    "...p........p...",
    "...p........p...",
    "...p......mmpmm.",
    "...p......m.p.m.",
    "...pppppppppp.m.",
    "..........m...m.",
    "..........mmmmm.",
    "................",
    "................",
]

RECTF = [
    "................",
    "................",
    ".mmmmm..........",
    ".m...m..........",
    ".m.pppppppppp...",
    ".m.pppppppppp...",
    ".mmpppppppppp...",
    "...pppppppppp...",
    "...pppppppppp...",
    "...ppppppppppmm.",
    "...pppppppppp.m.",
    "...pppppppppp.m.",
    "..........m...m.",
    "..........mmmmm.",
    "................",
    "................",
]

CIRCLE = [
    "................",
    "......pppp......",
    "....pp....pp....",
    "...p........p...",
    "..p..........p..",
    "..p..........p..",
    ".p............p.",
    ".p............p.",
    ".p............p.",
    ".p............p.",
    "..p..........p..",
    "..p..........p..",
    "...p........p...",
    "....pp....pp....",
    "......pppp......",
    "................",
]

CIRCLEF = [
    "................",
    "......pppp......",
    "....pppppppp....",
    "...pppppppppp...",
    "..pppppppppppp..",
    "..pppppppppppp..",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    "..pppppppppppp..",
    "..pppppppppppp..",
    "...pppppppppp...",
    "....pppppppp....",
    "......pppp......",
    "................",
]

PLAY = [
    "................",
    "...pp...........",
    "...pppp.........",
    "...pppppp.......",
    "...pppppppp.....",
    "...pppppppppp...",
    "...pppppppppppp.",
    "...ppppppppppppp",
    "...ppppppppppppp",
    "...pppppppppppp.",
    "...pppppppppp...",
    "...pppppppp.....",
    "...pppppp.......",
    "...pppp.........",
    "...pp...........",
    "................",
]

PAUSE = [
    "................",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "...pppp...pppp..",
    "................",
]

STOP = [
    "................",
    "................",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    ".pppppppppppppp.",
    "................",
    "................",
]


def _rot(grid: list[str]) -> list[str]:
    """The grid turned a quarter clockwise."""
    n = len(grid)
    return ["".join(grid[n - 1 - x][y] for x in range(n)) for y in range(n)]


def _mirror(grid: list[str]) -> list[str]:
    """The grid reversed left to right."""
    return [row[::-1] for row in grid]


# the edit column (transform.py): one drawing per kind, the other directions derived from it
SCROLL_LEFT = [
    "................",
    ".mmmmmmmmmmmmmm.",
    ".m............m.",
    ".m............m.",
    ".m....p.......m.",
    ".m...pp.......m.",
    ".m..ppp.......m.",
    ".m.pppppppppp.pp",
    ".m.pppppppppp.pp",
    ".m..ppp.......m.",
    ".m...pp.......m.",
    ".m....p.......m.",
    ".m............m.",
    ".m............m.",
    ".mmmmmmmmmmmmmm.",
    "................",
]

FLIP_X = [
    "................",
    ".......mm.......",
    ".......mm.......",
    ".....p....p.....",
    "....pp.mm.pp....",
    "...ppp.mm.p.p...",
    "..pppp....p..p..",
    ".ppppp.mm.p...p.",
    ".ppppp.mm.p...p.",
    "..pppp....p..p..",
    "...ppp.mm.p.p...",
    "....pp.mm.pp....",
    ".....p....p.....",
    ".......mm.......",
    ".......mm.......",
    "................",
]

MIRROR_X = [
    "................",
    ".......mm.......",
    ".....ppmmpp.....",
    "....ppp....p....",
    "...ppppmm...p...",
    "..pppppmm....p..",
    ".pppppp.......p.",
    ".ppppppmm.....p.",
    ".ppppppmm.....p.",
    ".pppppp.......p.",
    "..pppppmm....p..",
    "...ppppmm...p...",
    "....ppp....p....",
    ".....ppmmpp.....",
    ".......mm.......",
    "................",
]

TUCK_RIGHT = [
    "................",
    ".......mm.......",
    ".......mm.......",
    ".......mm.......",
    ".......mm...p...",
    ".......mm..pp...",
    ".......mm.ppp...",
    ".......mmppppppp",
    ".......mmppppppp",
    ".......mm.ppp...",
    ".......mm..pp...",
    ".......mm...p...",
    ".......mm.......",
    ".......mm.......",
    ".......mm.......",
    "................",
]

ROTATE = [          # the folded Rotate button: a clockwise arrow round the middle
    "........pp......",
    "......ppppp.....",
    "....pppppppp....",
    "...ppp..ppp.....",
    "..pp....pp......",
    "..pp....p.......",
    ".pp.............",
    ".pp....mm.....p.",
    ".pp....mm....pp.",
    ".pp..........pp.",
    "..pp........pp..",
    "..pp........pp..",
    "...ppp....ppp...",
    "....pppppppp....",
    "......pppp......",
    "................",
]

MIRROR = [          # the folded Mirror button: one quarter filled, the others its outline
    "................",
    "......pmmp......",
    "....pppmm.pp....",
    "...pppp.....p...",
    "..pppppmm....p..",
    "..pppppmm....p..",
    ".pppppp.......p.",
    ".mm.mm.mm.mm.mm.",
    ".mm.mm.mm.mm.mm.",
    ".p............p.",
    "..p....mm....p..",
    "..p....mm....p..",
    "...p........p...",
    "....pp.mm.pp....",
    "......pmmp......",
    "................",
]

TUCK = [            # the folded Tuck button: all four sides pointing in at the middle
    ".......pp.......",
    ".......pp.......",
    "....pppppppp....",
    ".....pppppp.....",
    "..p...pppp...p..",
    "..pp...pp...pp..",
    "..ppp......ppp..",
    "pppppp.mm.pppppp",
    "pppppp.mm.pppppp",
    "..ppp......ppp..",
    "..pp...pp...pp..",
    "..p...pppp...p..",
    ".....pppppp.....",
    "....pppppppp....",
    ".......pp.......",
    ".......pp.......",
]

SCROLL_UP = _rot(SCROLL_LEFT)
FLIP_Y = _rot(FLIP_X)
MIRROR_Y = _rot(MIRROR_X)
TUCK_TOP = _rot(_mirror(TUCK_RIGHT))        # from above, pointing down at the middle
EDIT_GRIDS = {"scroll_left": SCROLL_LEFT, "scroll_right": _mirror(SCROLL_LEFT), "scroll_up": SCROLL_UP,
              "scroll_down": SCROLL_UP[::-1], "flip_x": FLIP_X, "flip_y": FLIP_Y, "mirror_x": MIRROR_X,
              "mirror_y": MIRROR_Y, "tuck_right": TUCK_RIGHT, "tuck_left": _mirror(TUCK_RIGHT), "tuck_top": TUCK_TOP,
              "tuck_bottom": TUCK_TOP[::-1], "tuck": TUCK, "mirror": MIRROR, "rotate": ROTATE}

PETSCII = [                     # four PETSCII characters: club, heart / spade, diamond
    "..ppp....pp.pp..",
    "..ppp...ppppppp.",
    "pp.p.pp.ppppppp.",
    "ppppppp.ppppppp.",
    "pp.p.pp..ppppp..",
    "...p......ppp...",
    "..ppp......p....",
    "................",
    "...p.......p....",
    "..ppp.....ppp...",
    ".ppppp...ppppp..",
    "ppppppp.ppppppp.",
    "ppppppp..ppppp..",
    "...p......ppp...",
    "..ppp......p....",
    "................",
]

ANIM = [                        # a strip of film: sprocket holes along both edges, three frames
    "................",
    "................",
    "pppppppppppppppp",
    "p.pp.pp.pp.pp.pp",
    "pppppppppppppppp",
    "p....p....p....p",
    "p.mm.p.m..p..m.p",
    "p.mm.p..m.p.m..p",
    "p.mm.p.m..p..m.p",
    "p.mm.p..m.p.m..p",
    "p....p....p....p",
    "pppppppppppppppp",
    "p.pp.pp.pp.pp.pp",
    "pppppppppppppppp",
    "................",
    "................",
]

ATTRS = [                       # a char cell with its attribute, a hex digit, in the middle
    "pppppppppppppppp",
    "p..............p",
    "p..............p",
    "p..............p",
    "p....pppppp....p",
    "p....pp........p",
    "p....pp........p",
    "p....ppppp.....p",
    "p....pp........p",
    "p....pp........p",
    "p....pp........p",
    "p..............p",
    "p..............p",
    "p..............p",
    "p..............p",
    "pppppppppppppppp",
]

BRUSH = [                       # a paint brush, handle up and to the right, wiping a streak of colors
    "............ttt.",
    "...........ttt..",
    "..........ttt...",
    ".........ttt....",
    "........ttt.....",
    ".......mmm......",
    "......mmmm......",
    ".....mmm#.......",
    "....####........",
    "...####.........",
    "..###...........",
    "................",
    "yyyyyeeeeepppp..",
    "yyyyyeeeeepppppp",
    ".yyyyeeeeeppp...",
    "................",
]

IMPORT_IMG = [                  # a picture (hills and a sun) with an arrow coming into it from above
    "......pp........",
    "......pp........",
    "......pp........",
    "....pppppp......",
    ".....pppp.......",
    "......pp........",
    "pppppppppppppppp",
    "p..............p",
    "p.........yy...p",
    "p.........yy...p",
    "p....e.........p",
    "p...eee.....m..p",
    "p..eeeee...mmm.p",
    "p.eeeeeeemmmmmmp",
    "peeeeeeeeemmmmmp",
    "pppppppppppppppp",
]

EXPORT_PRG = [                  # a picture with an arrow going out of it, up
    "......pp........",
    ".....pppp.......",
    "....pppppp......",
    "......pp........",
    "......pp........",
    "......pp........",
    "pppppppppppppppp",
    "p..............p",
    "p.........yy...p",
    "p.........yy...p",
    "p....e.........p",
    "p...eee.....m..p",
    "p..eeeee...mmm.p",
    "p.eeeeeeemmmmmmp",
    "peeeeeeeeemmmmmp",
    "pppppppppppppppp",
]

GRIDS = {"pen": PEN, "pen2": PEN2, "air": AIR, "line": LINE, "rect": RECT, "rectf": RECTF, "circle": CIRCLE,
         "circlef": CIRCLEF, "fill": FILL, "petscii": PETSCII, "play": PLAY, "pause": PAUSE, "stop": STOP, "anim": ANIM,
         "attrs": ATTRS, "colorbrush": BRUSH, "importimg": IMPORT_IMG, "exportprg": EXPORT_PRG,
         **EDIT_GRIDS}

COLORS = {
    "#": (20, 20, 26),
    "y": (240, 200, 70),
    "e": (235, 130, 150),
    "m": (180, 180, 195),
    "t": (225, 190, 140),
    "g": (60, 60, 70),
    "o": (95, 95, 110),
}

_cache: dict[tuple[str, tuple], pygame.Surface] = {}


def icon(name: str, active: bool = False) -> pygame.Surface:
    """The icon, 32 x 32.  On an active (accent colored) button the mark draws in TEXT so it still shows."""
    ink = TEXT if active else ACCENT
    key = (name, ink)
    surf = _cache.get(key)
    if surf is None:
        grid = GRIDS[name]
        small = pygame.Surface((16, 16), pygame.SRCALPHA)
        for y, row in enumerate(grid):
            for x, ch in enumerate(row):
                if ch != ".":
                    small.set_at((x, y), ink if ch == "p" else COLORS[ch])
        surf = pygame.transform.scale(small, (16 * SCALE, 16 * SCALE))
        _cache[key] = surf
    return surf


_chevrons: dict[tuple, pygame.Surface] = {}


def chevron(color: tuple[int, int, int], up: bool = False) -> pygame.Surface:
    """The dropdown mark on a menu button: a smooth chevron, 10 x 6, pointing down (up while its menu is open).
    Drawn 8x larger and scaled down, so its edges are antialiased."""
    key = (tuple(color), up)
    surf = _chevrons.get(key)
    if surf is None:
        k = 8
        big = pygame.Surface((10 * k, 6 * k), pygame.SRCALPHA)
        pts = [(int(1.3 * k), int(1.3 * k)), (5 * k, int(4.7 * k)), (int(8.7 * k), int(1.3 * k))]
        if up:
            pts = [(x, 6 * k - y) for x, y in pts]
        pygame.draw.lines(big, (*color, 255), False, pts, int(2.4 * k))
        for p in (pts[0], pts[2]):                      # round ends
            pygame.draw.circle(big, (*color, 255), p, int(1.2 * k))
        surf = _chevrons[key] = pygame.transform.smoothscale(big, (10, 6))
    return surf
