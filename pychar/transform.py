"""Whole-picture edits for the editor's second tool column: scroll (wrapping), flip, rotate, mirror and tuck.

They work on a grid: a list of rows of pixel values in the chars' own cells (fat pixels for multicolor), read
from and written back to the editor's Layout (one char, or a whole tile whose chars share one mode).

Halves: the left half is columns [0, W//2), the right half [W - W//2, W); rows the same.  With an odd size the middle row
belongs to neither half, so Mirror and Tuck never touch it.

  scroll   every pixel moves 1 cell; what leaves one edge comes back on the opposite edge
  flip     the picture reversed left to right (X) or top to bottom (Y)
  rotate   the picture turned clockwise about its middle by any angle (nearest pixel, same size): what turns
           past an edge is lost, what turns in from outside is blank.  It turns in hi-res pixel space, so a
           multicolor fat pixel (aspect 2) keeps its real shape; a char (8 x 8) or square tile turns
           90 degrees without losing anything
  mirror   X: the left half, reversed, copied over the right half;  Y: the top half over the bottom half
  tuck     one half moves 1 cell toward the middle, inside that half: its cell next to the middle is dropped,
           the outer edge becomes blank, the other half is not touched
"""
from __future__ import annotations

import math
import sys

Grid = list[list[int]]


def scroll(g: Grid, dx: int, dy: int) -> Grid:
    h, w = len(g), len(g[0])
    return [[g[(y - dy) % h][(x - dx) % w] for x in range(w)] for y in range(h)]


def flip_x(g: Grid) -> Grid:
    return [row[::-1] for row in g]


def flip_y(g: Grid) -> Grid:
    return [row[:] for row in g[::-1]]


def mirror_x(g: Grid) -> Grid:
    out = [row[:] for row in g]
    w = len(g[0])
    for row, src in zip(out, g):
        for x in range(w // 2):
            row[w - 1 - x] = src[x]
    return out


def mirror_y(g: Grid) -> Grid:
    out = [row[:] for row in g]
    h = len(g)
    for y in range(h // 2):
        out[h - 1 - y] = g[y][:]
    return out


ANGLES = (45, 90, 135, 180, 225, 270, 315)     # the Rotate buttons, clockwise


def rotate(g: Grid, degrees: float, aspect: int = 1) -> Grid:
    """g turned clockwise by degrees about its middle; a cell is aspect hi-res pixels wide.  Each cell takes the
    source cell under its own middle turned back (nearest neighbour), 0 off the grid."""
    h, w = len(g), len(g[0])
    a = math.radians(degrees % 360)
    c, s = math.cos(a), math.sin(a)
    c, s = round(c) if abs(c - round(c)) < 1e-9 else c, round(s) if abs(s - round(s)) < 1e-9 else s
    cx, cy = w * aspect / 2, h / 2
    out = []
    for y in range(h):
        dy = y + 0.5 - cy
        row = []
        for x in range(w):
            dx = (x + 0.5) * aspect - cx
            sx = math.floor((cx + dx * c + dy * s) / aspect + 1e-9)    # turned back: counter-clockwise on screen
            sy = math.floor(cy - dx * s + dy * c + 1e-9)
            row.append(g[sy][sx] if 0 <= sx < w and 0 <= sy < h else 0)
        out.append(row)
    return out


def _transpose(g: Grid) -> Grid:
    return [list(col) for col in zip(*g)]


def _tuck_rows(g: Grid, side: str) -> Grid:
    """Tuck top / bottom on rows."""
    out = [row[:] for row in g]
    h, w = len(g), len(g[0])
    half = h // 2
    if side == "top":                       # rows 0 .. half-1 move down, row 0 blank
        for y in range(half - 1, 0, -1):
            out[y] = g[y - 1][:]
        if half:
            out[0] = [0] * w
    else:                                   # rows h-half .. h-1 move up, the last row blank
        for y in range(h - half, h - 1):
            out[y] = g[y + 1][:]
        if half:
            out[h - 1] = [0] * w
    return out


def tuck(g: Grid, side: str) -> Grid:
    if side in ("top", "bottom"):
        return _tuck_rows(g, side)
    return _transpose(_tuck_rows(_transpose(g), "top" if side == "left" else "bottom"))


# action: (function, tooltip, status verb)
OPS = {
    "scroll_up": (lambda g: scroll(g, 0, -1), "Scroll up 1 pixel (wraps around)", "scrolled up"),
    "scroll_down": (lambda g: scroll(g, 0, 1), "Scroll down 1 pixel (wraps around)", "scrolled down"),
    "scroll_left": (lambda g: scroll(g, -1, 0), "Scroll left 1 pixel (wraps around)", "scrolled left"),
    "scroll_right": (lambda g: scroll(g, 1, 0), "Scroll right 1 pixel (wraps around)", "scrolled right"),
    "flip_x": (flip_x, "Flip X: reverse left to right", "flipped left to right"),
    "flip_y": (flip_y, "Flip Y: reverse top to bottom", "flipped top to bottom"),
    "mirror_x": (mirror_x, "Mirror X: the left half, mirrored, onto the right half", "mirrored left onto right"),
    "mirror_y": (mirror_y, "Mirror Y: the top half, mirrored, onto the bottom half", "mirrored top onto bottom"),
    "tuck_right": (lambda g: tuck(g, "right"),
                   "Tuck Right: the right half moves 1 pixel toward the middle (the left half stays)",
                   "right half tucked in"),
    "tuck_left": (lambda g: tuck(g, "left"),
                  "Tuck Left: the left half moves 1 pixel toward the middle (the right half stays)",
                  "left half tucked in"),
    "tuck_top": (lambda g: tuck(g, "top"),
                 "Tuck Top: the top half moves 1 pixel toward the middle (the bottom half stays)",
                 "top half tucked in"),
    "tuck_bottom": (lambda g: tuck(g, "bottom"),
                    "Tuck Bottom: the bottom half moves 1 pixel toward the middle (the top half stays)",
                    "bottom half tucked in"),
}
GROUPS = (("scroll_up", "scroll_down", "scroll_left", "scroll_right"), ("flip_x", "flip_y"),
          ("mirror_x", "mirror_y"), ("tuck_right", "tuck_left", "tuck_top", "tuck_bottom"))


def read(lay) -> Grid:
    """The layout's pixel values, one per grid cell.  Every slot's char in one mode."""
    out = []
    for gy in range(lay.rows):
        row = []
        for gx in range(lay.cols):
            _, s, x, y = lay.locate(gx, gy)
            row.append(s.get(x, y))
        out.append(row)
    return out


def write(lay, g: Grid) -> bool:
    changed = False
    for gy, row in enumerate(g):
        for gx, v in enumerate(row):
            _, s, x, y = lay.locate(gx, gy)
            changed |= s.set(x, y, v)
    return changed


def _selftest() -> int:
    g = [[1, 2, 3], [4, 5, 6], [7, 8, 9]]
    assert scroll(g, 1, 0) == [[3, 1, 2], [6, 4, 5], [9, 7, 8]]
    assert scroll(g, 0, -1) == [[4, 5, 6], [7, 8, 9], [1, 2, 3]]
    assert scroll(scroll(scroll(g, 1, 0), 1, 0), 1, 0) == g
    assert flip_x(g) == [[3, 2, 1], [6, 5, 4], [9, 8, 7]] and flip_x(flip_x(g)) == g
    assert flip_y(g) == [[7, 8, 9], [4, 5, 6], [1, 2, 3]] and flip_y(flip_y(g)) == g
    assert mirror_x(g) == [[1, 2, 1], [4, 5, 4], [7, 8, 7]]
    assert mirror_y(g) == [[1, 2, 3], [4, 5, 6], [1, 2, 3]]
    e = [[1, 2, 3, 4], [5, 6, 7, 8]]
    assert mirror_x(e) == [[1, 2, 2, 1], [5, 6, 6, 5]]
    # tuck: inside its half only, outer edge blank, middle of an odd size untouched
    r = [[1, 2, 3, 4, 5, 6]]
    assert tuck(r, "right") == [[1, 2, 3, 5, 6, 0]]
    assert tuck(r, "left") == [[0, 1, 2, 4, 5, 6]]
    odd = [[1, 2, 3, 4, 5]]
    assert tuck(odd, "right") == [[1, 2, 3, 5, 0]] and tuck(odd, "left") == [[0, 1, 3, 4, 5]]
    col = [[v] for v in range(1, 22)]                    # 21 rows: halves 0-9 and 11-20, row 10 alone
    t = tuck(col, "top")
    assert [r_[0] for r_ in t] == [0] + list(range(1, 10)) + list(range(11, 22))
    b = tuck(col, "bottom")
    assert [r_[0] for r_ in b] == list(range(1, 11)) + [11] + list(range(13, 22)) + [0]
    m = mirror_y(col)
    assert m[10] == [11] and m[11] == [10] and m[20] == [1]
    # rotate: clockwise on screen; 180 is both flips; a square comes back after 4 x 90
    sq = [[1, 2], [3, 4]]
    assert rotate(sq, 90) == [[3, 1], [4, 2]] and rotate(sq, -90) == [[2, 4], [1, 3]]
    big = [[y * 24 + x for x in range(24)] for y in range(21)]
    assert rotate(big, 0) == big and rotate(big, 360) == big
    assert rotate(big, 180) == flip_x(flip_y(big))
    fat = [[y * 12 + x for x in range(12)] for y in range(21)]
    assert rotate(fat, 180, 2) == flip_x(flip_y(fat))
    s5 = [[y * 5 + x + 1 for x in range(5)] for y in range(5)]
    assert rotate(rotate(rotate(rotate(s5, 90), 90), 90), 90) == s5
    assert rotate(s5, 90) == flip_x(_transpose(s5))
    assert rotate(s5, 45)[2][2] == 13                    # the middle stays put

    from .model import CharSet
    from .panels.editor_panel import Layout
    cs = CharSet(4)
    hi = cs.view(0)
    hi.set(0, 0, 1)
    hi.set(7, 7, 1)
    lay = Layout(cs, [0], 1, 1)
    grid = read(lay)
    assert len(grid) == 8 and len(grid[0]) == 8 and grid[0][0] == 1
    assert not write(lay, grid)
    assert write(lay, OPS["scroll_right"][0](grid))
    assert hi.get(1, 0) == 1 and hi.get(0, 7) == 1 and hi.get(0, 0) == 0
    cs.chars[1].color = 13                              # multicolor
    cs.view(1).set(0, 0, 3)
    lay = Layout(cs, [1], 1, 1)
    grid = read(lay)
    assert len(grid[0]) == 4 and grid[0][0] == 3
    write(lay, flip_x(grid))
    assert cs.view(1).get(3, 0) == 3 and cs.view(1).get(0, 0) == 0
    # a 2 x 1 hi-res tile: scrolling carries a pixel from char 2 into char 3
    cs.view(2).set(7, 5, 1)
    lay = Layout(cs, [2, 3], 2, 1)
    write(lay, scroll(read(lay), 1, 0))
    assert cs.view(2).get(7, 5) == 0 and cs.view(3).get(0, 5) == 1
    print("transform selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
