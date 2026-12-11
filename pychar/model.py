"""The char set: chars in VIC-II format, the tiles built from them, and the shared color registers.

A char is 8 bytes: 8 rows of 1 byte, the leftmost pixel in bit 7.
  hi-res:     8 x 8, one bit per pixel:  0 = background ($D021), 1 = the char color (color RAM)
  multicolor: 4 x 8 "fat" pixels (2 hi-res pixels wide), two bits per pixel:
              00 = background ($D021), 01 = multicolor 1 ($D022), 10 = multicolor 2 ($D023),
              11 = the char color (color RAM, only its low 3 bits: colors 0-7)
In multicolor text mode the VIC-II reads bit 3 of a cell's color RAM as the mode: clear shows the char hi-res, set
shows it multicolor; the char color itself is the low 3 bits (0-7) either way.  PyChar stores that color RAM value
(color + 8 for multicolor), so switching the mode only changes how the same bytes are read.

Where the char color comes from is the set's coloring (CharPad's Matrix Coloring Method):
  project   one color for every char ("Per Project", CharPad's Global)
  tile      each tile has a color; a char shows the color of the tile it is shown in ("Per Tile").  Outside a tile
            (the Char Set) the current tile's color is used, or the project color while there are no tiles
  char      each char has its own color ("Per Char")
All three colors are kept, so switching the method loses nothing.

Attributes (CharPad's "materials"): each char has an attribute 0-15 (collision, ladder, water, ... whatever the game
reads it as).  It is exported as CharPad's L1 byte, MMMM:CCCC: the attribute in the high nybble, the char's color RAM
value (bit 3: multicolor) in the low nybble.  As in CharPad the color nybble only means something under Per Char
coloring; otherwise it is 0.  (CharPad's L2 byte, for its bitmap modes, is not implemented.)

Tiles (CharPad style): each tile is a W x H grid (1-8 each, the same size for the whole set) of char indices, row by
row.  Many tiles can use the same char.  A new set has no tiles.

The screen (the Map Editor's Screen Editor, panels/map_panel.py): W x H cells (40 x 25 by default, at most 1024 a
side and 65536 cells), one byte each, row by row: the char shown there.  Resizing keeps the top-left part (the right
/ bottom are cut, or padded with char 0).  It follows the chars when they are inserted or deleted (a deleted char's
cells show char 0) and is undone with them.

The tile map (the Map Editor's Tile Map Editor): W x H cells (20 x 12 by default, the same limits), one byte each, row
by row: the tile shown there.  It resizes the same way (padded with tile 0) and follows the tiles when they are
inserted or deleted (a deleted tile's cells show tile 0).

Animated cells: each grid has a link layer the same size (screen_anim, map_anim): 0 for a static cell, k + 1 for a
cell that plays animation k (a char animation on the screen, a tile animation on the tile map).  The cell itself holds
the animation's first frame at the time it was painted; shown_cells() gives the cells as they look at any step of the
animations (and with step None, their first frames: what Export writes).  Deleting an animation leaves its cells
static, showing the value they hold.

Animations: named chains of frames, each frame a char index ("char" animations) or a tile index ("tile"
animations), played in the Anim Set workspace (panels/anim_panel.py).  They follow the chars and tiles when
those are inserted or deleted, and are undone with them.  How fast they play (the clock, the timer and Ping-Pong) is
one setting for the whole set, not undone.

The hi-res bitmap (the Map Editor's Hi-Res Bitmap tab): 320 x 200 pixels in 40 x 25 cells of 8 x 8, stored as the
C64 keeps a bitmap: cell k = (y // 8) * 40 + x // 8 takes bytes k * 8 ... k * 8 + 7, one a pixel row, bit 7 the
leftmost pixel.  Each cell has its own color (0-15) for its 1 bits; the 0 bits show the bitmap's own background
(bitmap_bg: a bitmap is a picture of its own, so its $D021 is not the chars' background).  It is its own data,
separate from the chars, and is undone with everything else.

The multicolor bitmap (the Multicolor Bitmap tab): 160 x 200 fat pixels (each two hi-res pixels wide) in the same 40 x
25 cells, now 4 x 8 pixels each; the same 8000-byte layout, a bit pair a pixel (bits 7-6 the leftmost).  A pixel's
bit pair picks its color: 00 its own background (mc_bg), 01 the cell's screen RAM high nybble, 10 its low nybble, 11 its
color RAM value; so each cell has three colors of its own (mc_screen: 1000 bytes, mc_colorram: 1000 bytes).  The bit
pairs are the pen values PEN_BG, PEN_MC1, PEN_MC2, PEN_CHAR, as in a multicolor char.

Self test:  python3 -m pychar.model --selftest
"""
from __future__ import annotations

import pickle
import sys
from pathlib import Path

import pygame

from . import constants
from .constants import (CHAR_BYTES, CHAR_H, CHAR_W, DEFAULT_BG, DEFAULT_CHARS, DEFAULT_COLOR, DEFAULT_MAP,
                        DEFAULT_MC1, DEFAULT_MC2, DEFAULT_SCREEN, MAX_CHARS, MAX_SCREEN_CELLS, MAX_SCREEN_SIDE, MAX_TILES)

BITMAP_W, BITMAP_H = 320, 200                      # the hi-res bitmap, in pixels
BITMAP_COLS, BITMAP_ROWS = BITMAP_W // 8, BITMAP_H // 8
BITMAP_CELLS = BITMAP_COLS * BITMAP_ROWS            # 1000
BITMAP_BYTES = BITMAP_CELLS * 8                     # 8000
BITMAP_COLOR = 1                                    # a new cell's color (white)
MC_BITMAP_W = BITMAP_W // 2                         # the multicolor bitmap's fat pixels across (160)
MC_COLORS = (5, 2, 1)                               # a new cell's colors: screen high, screen low, color RAM

# Pens: what a pixel value means.  In a multicolor char the value is the bit pair; hi-res uses BG and CHAR only.
PEN_BG, PEN_MC1, PEN_MC2, PEN_CHAR = 0, 1, 2, 3
PEN_NAMES = {PEN_BG: "Background", PEN_MC1: "Multicolor 1", PEN_MC2: "Multicolor 2", PEN_CHAR: "Char color"}
DEFAULT_TILE = (2, 2)       # the tile size, in chars (W x H)
MAX_TILE = 8                # tiles are at most 8 x 8 chars
COLORINGS = ("project", "tile", "char")
COLORING_NAMES = {"project": "Per Project", "tile": "Per Tile", "char": "Per Char"}
DEFAULT_COLORING = "char"
CLOCKS = {"ntsc": 60, "pal": 50}   # frames a second
DEFAULT_CLOCK = "ntsc"
DEFAULT_DELAY = 80          # 12 fps on NTSC (10 on PAL): 60 fps is far too fast for most animations
MAX_DELAY = 99
ANIM_KINDS = ("char", "tile")


def is_multicolor(color: int) -> bool:
    """Bit 3 of the color RAM value: the char is shown multicolor."""
    return color >= 8


def shown_color(color: int) -> int:
    """The char color itself (0-7), without the mode bit."""
    return color & 7


class Char:
    def __init__(self, data: bytes | None = None, color: int = DEFAULT_COLOR, attr: int = 0):
        self.data = bytearray(data if data is not None else CHAR_BYTES)
        self.color = color & 15         # used when the coloring is Per Char
        self.attr = attr & 15           # the attribute (CharPad's material): the L1 byte's high nybble

    def as_tuple(self) -> tuple:
        """Everything about the char: Char(*c.as_tuple()) is a copy."""
        return bytes(self.data), self.color, self.attr

    def clear(self) -> None:
        self.data[:] = bytes(CHAR_BYTES)

    def is_blank(self) -> bool:
        return not any(self.data)


class CharView:
    """A char read in one mode (the mode its char color gives it where it is shown), with PySprite's Sprite
    interface: get / set / fill / swap work in that mode's pixels (fat pixels for multicolor)."""

    def __init__(self, char: Char, color: int):
        self.char = char
        self.color = color              # the char color in effect (0-15)
        self.multicolor = is_multicolor(color)

    @property
    def data(self) -> bytearray:
        return self.char.data

    @property
    def width(self) -> int:
        """Pixels across in the current mode: 8 hi-res or 4 multicolor."""
        return CHAR_W // 2 if self.multicolor else CHAR_W

    def get(self, x: int, y: int) -> int:
        b = self.char.data[y]
        if self.multicolor:
            return (b >> (6 - x * 2)) & 3
        return (b >> (7 - x)) & 1

    def set(self, x: int, y: int, v: int) -> bool:
        """Set a pixel in the current mode.  Returns True when it changed."""
        if not (0 <= x < self.width and 0 <= y < CHAR_H):
            return False
        old = self.char.data[y]
        if self.multicolor:
            sh = 6 - x * 2
            new = (old & ~(3 << sh) & 0xFF) | ((v & 3) << sh)
        else:
            sh = 7 - x
            new = (old & ~(1 << sh) & 0xFF) | ((v & 1) << sh)
        if new == old:
            return False
        self.char.data[y] = new
        return True

    def fill(self, x: int, y: int, v: int) -> bool:
        """Flood fill (4-connected) the area of same-valued pixels around (x, y) with v."""
        if not (0 <= x < self.width and 0 <= y < CHAR_H):
            return False
        old = self.get(x, y)
        if old == (v & (3 if self.multicolor else 1)):
            return False
        stack = [(x, y)]
        while stack:
            cx, cy = stack.pop()
            if 0 <= cx < self.width and 0 <= cy < CHAR_H and self.get(cx, cy) == old:
                self.set(cx, cy, v)
                stack += ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1))
        return True

    def swap(self, a: int, b: int) -> bool:
        """Every pixel of value a becomes b and every b becomes a.  True when anything changed."""
        changed = False
        for y in range(CHAR_H):
            for x in range(self.width):
                v = self.get(x, y)
                if v in (a, b) and a != b:
                    changed |= self.set(x, y, b if v == a else a)
        return changed

    def pen_value(self, pen: int) -> int | None:
        """The pixel value a pen writes, or None when the pen can't be used here (Multicolor 1 / 2 in a hi-res
        char: it has only the background and the char color)."""
        if self.multicolor:
            return pen
        if pen in (PEN_MC1, PEN_MC2):
            return None
        return 1 if pen == PEN_CHAR else 0


class Tile:
    def __init__(self, chars: list[int], color: int = DEFAULT_COLOR):
        self.chars = list(chars)        # W * H char indices, row by row
        self.color = color & 15         # used when the coloring is Per Tile

    def as_tuple(self) -> tuple:
        return tuple(self.chars), self.color


def frame_seconds(clock: str, delay: int) -> float:
    """How long one animation frame shows: the clock's rate slowed by the delay, fps = rate * (100 - delay) / 100.
    NTSC: delay 0 = 60 fps, 50 = 30 fps, 75 = 15 fps, 80 = 12 fps, 99 = 0.6 fps."""
    delay = max(0, min(MAX_DELAY, int(delay)))
    return 1.0 / (CLOCKS.get(clock, CLOCKS[DEFAULT_CLOCK]) * (100 - delay) / 100)


class Animation:
    """A named chain of frames: char indices (kind "char") or tile indices (kind "tile"); a frame may repeat."""

    def __init__(self, name: str = "", kind: str = "char", frames: list[int] | None = None):
        self.name = name
        self.kind = kind if kind in ANIM_KINDS else "char"
        self.frames = list(frames or [])

    def to_json(self) -> dict:
        return {"name": self.name, "type": self.kind, "frames": list(self.frames)}

    @classmethod
    def from_json(cls, d) -> Animation | None:
        """None when d is not an animation; bad frames are left out."""
        if not isinstance(d, dict):
            return None
        frames = d.get("frames") if isinstance(d.get("frames"), list) else []
        return cls(str(d.get("name") or "animation"), d.get("type", "char"),
                   [f for f in frames if isinstance(f, int) and not isinstance(f, bool) and f >= 0])

    def as_tuple(self) -> tuple:
        return self.name, self.kind, tuple(self.frames)


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _color(v, default: int) -> int:
    """A saved color (0-15); anything else is the default."""
    return v & 15 if _int(v) else default


def _tile_size(v) -> tuple[int, int]:
    """A saved tile size: [w, h], each 1-8; anything else is the default."""
    if isinstance(v, list) and len(v) == 2 and all(_int(n) and 1 <= n <= MAX_TILE for n in v):
        return v[0], v[1]
    return DEFAULT_TILE


def resized_grid(old: bytes, ow: int, oh: int, w: int, h: int) -> bytearray:
    """A W x H grid of cells from an ow x oh one: the top-left part kept, the right / bottom cut or padded with 0."""
    new = bytearray(w * h)
    cw = min(w, ow)
    for y in range(min(h, oh)):
        new[y * w:y * w + cw] = old[y * ow:y * ow + cw]
    return new


def remapped_grid(cells: bytes, fn) -> bytearray:
    """Every cell's value i becomes fn(i) (None, or past 255: 0)."""
    table = bytes((lambda j: 0 if j is None or not 0 <= j < 256 else j)(fn(i)) for i in range(256))
    return bytearray(bytes(cells).translate(table))


def loaded_grid(size, data: bytes, default: tuple[int, int], count: int) -> tuple[int, int, bytearray]:
    """A saved grid: (w, h, cells).  A bad size is the default, short data is padded with 0 and values past
    count - 1 become 0."""
    w, h = size if isinstance(size, list) and len(size) == 2 and valid_screen_size(*size) else default
    cells = w * h
    return w, h, bytearray(c if c < count else 0 for c in (bytes(data[:cells]) + bytes(cells))[:cells])


def play_order(anim: Animation, pingpong: bool) -> list[int]:
    """The frames in the order they play once round: with Ping-Pong, there and back (the ends once each)."""
    f = list(anim.frames)
    return f + f[-2:0:-1] if pingpong and len(f) > 2 else f


def valid_screen_size(w, h) -> bool:
    return _int(w) and _int(h) and 1 <= w <= MAX_SCREEN_SIDE and 1 <= h <= MAX_SCREEN_SIDE \
        and w * h <= MAX_SCREEN_CELLS


class CharSet:
    def __init__(self, count: int = DEFAULT_CHARS):
        self.chars = [Char() for _ in range(count)]
        self.tiles: list[Tile] = []
        self.tile_w, self.tile_h = DEFAULT_TILE
        self.bg = DEFAULT_BG            # $D021
        self.mc1 = DEFAULT_MC1          # $D022
        self.mc2 = DEFAULT_MC2          # $D023
        self.color = DEFAULT_COLOR      # the char color when the coloring is Per Project (and the fallback)
        self.coloring = DEFAULT_COLORING
        self.anims: list[Animation] = []
        self.clock = DEFAULT_CLOCK      # animation playback, for the whole set (not undone)
        self.delay = DEFAULT_DELAY
        self.pingpong = False
        self.screen_w, self.screen_h = DEFAULT_SCREEN
        self.screen = bytearray(self.screen_w * self.screen_h)     # the Screen Editor's cells: char indices
        self.map_w, self.map_h = DEFAULT_MAP
        self.tilemap = bytearray(self.map_w * self.map_h)          # the Tile Map Editor's cells: tile indices
        self.screen_anim = bytearray(len(self.screen))             # 0, or k + 1: the cell plays animation k
        self.map_anim = bytearray(len(self.tilemap))
        self._linked: dict[str, tuple[bytes, list[int]]] = {}      # grid -> (its links, the linked cells)
        self.bitmap = bytearray(BITMAP_BYTES)                       # the hi-res bitmap (see the module notes)
        self.bitmap_colors = bytearray([BITMAP_COLOR] * BITMAP_CELLS)   # each cell's color, 0-15
        self.mc_bitmap = bytearray(BITMAP_BYTES)                    # the multicolor bitmap (see the module notes)
        self.mc_screen = bytearray([MC_COLORS[0] << 4 | MC_COLORS[1]] * BITMAP_CELLS)  # bits 01: high, 10: low
        self.mc_colorram = bytearray([MC_COLORS[2]] * BITMAP_CELLS)                    # bits 11
        self.bitmap_bg = DEFAULT_BG     # the hi-res bitmap's background ($D021 while it shows; not self.bg)
        self.mc_bg = DEFAULT_BG         # the multicolor bitmap's
        self.palette = ""               # label of the palette the set was drawn with ("" = the default palette)
        self.path: Path | None = None

    # ---- colors ----

    def char_color(self, i: int, tile: int | None = None) -> int:
        """The char color (0-15) char i has when it is shown in tile `tile` (None: outside any tile)."""
        if self.coloring == "project":
            return self.color
        if self.coloring == "tile":
            if tile is not None and 0 <= tile < len(self.tiles):
                return self.tiles[tile].color
            return self.color
        return self.chars[i].color

    def l1_byte(self, i: int) -> int:
        """Char i's attribute byte, as CharPad's L1: MMMM:CCCC (attribute, then its color RAM value under Per Char
        coloring, else 0)."""
        c = self.chars[i]
        return (c.attr << 4) | (c.color if self.coloring == "char" else 0)

    def multicolor(self, i: int, tile: int | None = None) -> bool:
        return is_multicolor(self.char_color(i, tile))

    def view(self, i: int, tile: int | None = None) -> CharView:
        return CharView(self.chars[i], self.char_color(i, tile))

    def pen_color(self, color: int, pen: int) -> int:
        """The C64 color a pen shows in a char whose char color is `color`."""
        if pen == PEN_BG:
            return self.bg
        if pen == PEN_MC1:
            return self.mc1
        if pen == PEN_MC2:
            return self.mc2
        return shown_color(color)

    def pixel_color(self, view: CharView, v: int) -> int:
        """The C64 color of pixel value v in the char's mode."""
        if view.multicolor:
            return self.pen_color(view.color, v)
        return shown_color(view.color) if v else self.bg

    # ---- tiles ----

    @property
    def tile_size(self) -> int:
        return self.tile_w * self.tile_h

    # ---- animations ----

    def remap_char_frames(self, fn) -> None:
        """After chars were inserted / deleted: every char animation frame i becomes fn(i) (None drops it)."""
        for a in self.anims:
            if a.kind == "char":
                a.frames = [j for j in map(fn, a.frames) if j is not None]

    def remap_tile_frames(self, fn) -> None:
        """After tiles were inserted / deleted: every tile animation frame t becomes fn(t) (None drops it)."""
        for a in self.anims:
            if a.kind == "tile":
                a.frames = [j for j in map(fn, a.frames) if j is not None]

    def char_anims_using(self, indices) -> list[Animation]:
        """The char animations with a frame showing one of these chars."""
        want = set(indices)
        return [a for a in self.anims if a.kind == "char" and want.intersection(a.frames)]

    def tile_anims_using(self, indices) -> list[Animation]:
        """The tile animations with a frame showing one of these tiles."""
        want = set(indices)
        return [a for a in self.anims if a.kind == "tile" and want.intersection(a.frames)]

    def tiles_using(self, indices) -> list[int]:
        """The tiles that show one of these chars."""
        want = set(indices)
        return [t for t, tile in enumerate(self.tiles) if want.intersection(tile.chars)]

    def remap_tile_chars(self, fn) -> None:
        """After chars were inserted / deleted: every tile's char i becomes fn(i) (None: char 0)."""
        for tile in self.tiles:
            tile.chars = [j if j is not None else 0 for j in map(fn, tile.chars)]

    def resize_tiles(self, w: int, h: int) -> None:
        """A new tile size: every tile keeps its top-left part, new cells show char 0."""
        for tile in self.tiles:
            old = tile.chars
            tile.chars = [old[y * self.tile_w + x] if x < self.tile_w and y < self.tile_h else 0
                          for y in range(h) for x in range(w)]
        self.tile_w, self.tile_h = w, h

    # ---- the screen ----

    def resize_screen(self, w: int, h: int) -> None:
        """A new screen size: the top-left part stays, the right / bottom are cut or padded with char 0."""
        self.screen = resized_grid(self.screen, self.screen_w, self.screen_h, w, h)
        self.screen_anim = resized_grid(self.screen_anim, self.screen_w, self.screen_h, w, h)
        self.screen_w, self.screen_h = w, h

    def remap_screen_chars(self, fn) -> None:
        """After chars were inserted / deleted: every screen cell's char i becomes fn(i) (None: char 0)."""
        self.screen = remapped_grid(self.screen, fn)

    def screen_uses(self, indices) -> bool:
        """True when a screen cell shows one of these chars."""
        return any(i in self.screen for i in indices)

    # ---- the tile map ----

    def resize_map(self, w: int, h: int) -> None:
        """A new tile map size: the top-left part stays, the right / bottom are cut or padded with tile 0."""
        self.tilemap = resized_grid(self.tilemap, self.map_w, self.map_h, w, h)
        self.map_anim = resized_grid(self.map_anim, self.map_w, self.map_h, w, h)
        self.map_w, self.map_h = w, h

    def remap_map_tiles(self, fn) -> None:
        """After tiles were inserted / deleted: every map cell's tile t becomes fn(t) (None: tile 0)."""
        self.tilemap = remapped_grid(self.tilemap, fn)

    def map_uses(self, indices) -> bool:
        """True when a tile map cell shows one of these tiles."""
        return any(t in self.tilemap for t in indices)

    # ---- the hi-res bitmap ----

    @staticmethod
    def bitmap_cell(x: int, y: int) -> int:
        """The cell (0-999) pixel (x, y) is in."""
        return (y >> 3) * BITMAP_COLS + (x >> 3)

    def bitmap_pixel(self, x: int, y: int) -> int:
        """Pixel (x, y)'s bit, 0 or 1."""
        return self.bitmap[self.bitmap_cell(x, y) * 8 + (y & 7)] >> (7 - (x & 7)) & 1

    def set_bitmap_pixel(self, x: int, y: int, bit: int) -> bool:
        """Set pixel (x, y)'s bit (off the bitmap: nothing).  True when it changed."""
        if not (0 <= x < BITMAP_W and 0 <= y < BITMAP_H):
            return False
        k = self.bitmap_cell(x, y) * 8 + (y & 7)
        mask = 0x80 >> (x & 7)
        old = self.bitmap[k]
        new = old | mask if bit else old & ~mask
        self.bitmap[k] = new
        return new != old

    def bitmap_shown(self, x: int, y: int) -> int:
        """The C64 color pixel (x, y) shows: its cell's color for a 1 bit, the background for a 0."""
        return self.bitmap_colors[self.bitmap_cell(x, y)] if self.bitmap_pixel(x, y) else self.bitmap_bg

    def set_bitmap_color(self, cell: int, c: int) -> bool:
        """A cell's color (0-15).  True when it changed."""
        if not 0 <= cell < BITMAP_CELLS or self.bitmap_colors[cell] == c & 15:
            return False
        self.bitmap_colors[cell] = c & 15
        return True

    def bitmap_color_bytes(self) -> bytes:
        """The cell colors as hi-res bitmap mode reads screen RAM: the cell's color in the high nybble (1 bits), the
        background in the low nybble (0 bits)."""
        bg = self.bitmap_bg & 15
        return bytes((c & 15) << 4 | bg for c in self.bitmap_colors)

    # ---- the multicolor bitmap ----

    @staticmethod
    def mc_cell(x: int, y: int) -> int:
        """The cell (0-999) fat pixel (x, y) is in."""
        return (y >> 3) * BITMAP_COLS + (x >> 2)

    def mc_pixel(self, x: int, y: int) -> int:
        """Fat pixel (x, y)'s bit pair, 0-3."""
        return self.mc_bitmap[self.mc_cell(x, y) * 8 + (y & 7)] >> (6 - 2 * (x & 3)) & 3

    def set_mc_pixel(self, x: int, y: int, v: int) -> bool:
        """Set fat pixel (x, y)'s bit pair (off the bitmap: nothing).  True when it changed."""
        if not (0 <= x < MC_BITMAP_W and 0 <= y < BITMAP_H):
            return False
        k = self.mc_cell(x, y) * 8 + (y & 7)
        shift = 6 - 2 * (x & 3)
        old = self.mc_bitmap[k]
        new = (old & ~(3 << shift)) | (v & 3) << shift
        self.mc_bitmap[k] = new
        return new != old

    def mc_color(self, cell: int, v: int) -> int:
        """The color bit pair v shows in a cell: the background (0), screen RAM high (1) / low (2), color RAM (3)."""
        if v == 0:
            return self.mc_bg
        if v == 3:
            return self.mc_colorram[cell] & 15
        return self.mc_screen[cell] >> 4 if v == 1 else self.mc_screen[cell] & 15

    def set_mc_color(self, cell: int, v: int, c: int) -> bool:
        """Bit pair v's color in a cell (v 1-3; 0, the shared background, is not a cell's).  True when it changed."""
        if not 0 <= cell < BITMAP_CELLS or v not in (1, 2, 3) or self.mc_color(cell, v) == c & 15:
            return False
        c &= 15
        if v == 3:
            self.mc_colorram[cell] = c
        elif v == 1:
            self.mc_screen[cell] = c << 4 | self.mc_screen[cell] & 15
        else:
            self.mc_screen[cell] = self.mc_screen[cell] & 0xF0 | c
        return True

    def mc_shown(self, x: int, y: int) -> int:
        """The C64 color fat pixel (x, y) shows."""
        return self.mc_color(self.mc_cell(x, y), self.mc_pixel(x, y))

    # ---- animated cells ----

    def grid(self, which: str) -> tuple[bytearray, bytearray]:
        """(cells, links) of "screen" or "tilemap"."""
        return (self.screen, self.screen_anim) if which == "screen" else (self.tilemap, self.map_anim)

    def linked_cells(self, which: str) -> list[int]:
        """The cells of the grid that play an animation (cached until its links change)."""
        links = bytes(self.grid(which)[1])
        hit = self._linked.get(which)
        if hit is None or hit[0] != links:
            hit = (links, [k for k, v in enumerate(links) if v] if any(links) else [])
            self._linked[which] = hit
        return hit[1]

    def shown_cells(self, which: str, step: int | None = None) -> bytes:
        """The grid's cells with every animated cell showing its animation's frame at `step` (None: the first
        frame).  An animation with no frames (or of the wrong kind) leaves the cell's own value."""
        cells, links = self.grid(which)
        linked = self.linked_cells(which)
        if not linked:
            return bytes(cells)
        out = bytearray(cells)
        kind = "char" if which == "screen" else "tile"
        seen: dict[int, int | None] = {}
        for k in linked:
            a = links[k] - 1
            v = seen.get(a, -1)
            if v == -1:
                anim = self.anims[a] if a < len(self.anims) else None
                order = play_order(anim, self.pingpong) if anim is not None and anim.kind == kind else []
                v = seen[a] = (order[0] if step is None else order[step % len(order)]) if order else None
            if v is not None and v < 256:
                out[k] = v
        return bytes(out)

    def anim_used(self, i: int) -> bool:
        """True when a screen or tile map cell plays animation i."""
        return (i + 1) in self.screen_anim or (i + 1) in self.map_anim

    def remap_anim_links(self, deleted: int) -> None:
        """Animation `deleted` is gone: its cells turn static (keeping the value they hold), later links move down."""
        fn = lambda v: 0 if v == deleted + 1 else v - 1 if v > deleted + 1 else v      # noqa: E731
        self.screen_anim = remapped_grid(self.screen_anim, fn)
        self.map_anim = remapped_grid(self.map_anim, fn)

    # ---- rendering ----

    def render(self, i: int, tile: int | None = None) -> pygame.Surface:
        """Char i at 1:1 (8 x 8) in the colors it has in tile `tile`."""
        surf = pygame.Surface((CHAR_W, CHAR_H))
        surf.fill(constants.C64[self.bg])
        self.draw_pixels(self.view(i, tile), surf)
        return surf

    def draw_pixels(self, view: CharView, surf: pygame.Surface, x0: int = 0, y0: int = 0) -> None:
        """The char's pixels onto surf at 1:1 (its background pixels left out)."""
        pw = 2 if view.multicolor else 1
        for y in range(CHAR_H):
            for x in range(view.width):
                v = view.get(x, y)
                if v:
                    surf.fill(constants.C64[self.pixel_color(view, v)], (x0 + x * pw, y0 + y, pw, 1))

    # ---- undo snapshots ----

    def snapshot(self) -> bytes:
        return pickle.dumps(([c.as_tuple() for c in self.chars], [t.as_tuple() for t in self.tiles],
                             (self.tile_w, self.tile_h), self.bg, self.mc1, self.mc2, self.color, self.coloring,
                             [a.as_tuple() for a in self.anims], (self.screen_w, self.screen_h, bytes(self.screen)),
                             (self.map_w, self.map_h, bytes(self.tilemap)),
                             (bytes(self.screen_anim), bytes(self.map_anim)),
                             (bytes(self.bitmap), bytes(self.bitmap_colors)),
                             (bytes(self.mc_bitmap), bytes(self.mc_screen), bytes(self.mc_colorram)),
                             (self.bitmap_bg, self.mc_bg)))

    def restore(self, blob: bytes) -> None:
        chars, tiles, (self.tile_w, self.tile_h), self.bg, self.mc1, self.mc2, self.color, self.coloring, anims, \
            (self.screen_w, self.screen_h, screen), (self.map_w, self.map_h, tilemap), (sa, ma), (bm, bc), \
            (mb, ms, mr), (self.bitmap_bg, self.mc_bg) = pickle.loads(blob)
        self.bitmap, self.bitmap_colors = bytearray(bm), bytearray(bc)
        self.mc_bitmap, self.mc_screen, self.mc_colorram = bytearray(mb), bytearray(ms), bytearray(mr)
        self.screen = bytearray(screen)
        self.tilemap = bytearray(tilemap)
        self.screen_anim, self.map_anim = bytearray(sa), bytearray(ma)
        self.anims[:] = [Animation(name, kind, list(frames)) for name, kind, frames in anims]
        self.chars[:] = [Char(*item) for item in chars]
        self.tiles[:] = [Tile(list(cs), color) for cs, color in tiles]

    def char_bytes(self) -> bytes:
        """The chars as the C64 keeps them: 8 bytes each."""
        return b"".join(bytes(c.data) for c in self.chars)

    # ---- project data (the .pychar file: project.py) ----

    def to_dict(self) -> dict:
        """Everything about the set but the char bytes (chars.bin) and the screen's / tile map's cells (screen.bin,
        tilemap.bin), as plain data.
        Tiles only when there are any."""
        d = {"palette": self.palette, "bg": self.bg, "mc1": self.mc1, "mc2": self.mc2, "color": self.color,
             "coloring": self.coloring, "tile": [self.tile_w, self.tile_h],
             "chars": [{"color": c.color, "attr": c.attr} for c in self.chars]}
        if self.tiles:
            d["tiles"] = [{"chars": list(t.chars), "color": t.color} for t in self.tiles]
        d["screen"] = [self.screen_w, self.screen_h]
        d["tilemap"] = [self.map_w, self.map_h]
        d["animations"] = [a.to_json() for a in self.anims]
        d["playback"] = {"clock": self.clock, "delay": self.delay, "pingpong": self.pingpong}
        d["bitmap_bg"], d["mc_bg"] = self.bitmap_bg, self.mc_bg
        return d

    @classmethod
    def from_dict(cls, d: dict, data: bytes = b"", screen: bytes = b"", tilemap: bytes = b"",
                  screen_anims: bytes = b"", tilemap_anims: bytes = b"", bitmap: bytes = b"",
                  bitmap_colors: bytes = b"", mc_bitmap: bytes = b"", mc_screen: bytes = b"",
                  mc_colorram: bytes = b"") -> CharSet:
        """The inverse of to_dict, with the chars' bytes (8 each), the screen's and the tile map's cells (W x H)
        and their animation links (W x H; a link to a missing animation, or one of the wrong kind, is dropped).  Tolerant: missing or bad values get the defaults,
        short data is padded, data holding more chars than the list keeps them (with the default color); at most
        256 chars and 256 tiles.  Tile cells, screen / map cells and animation frames pointing past the end are
        fixed (char / tile 0, left out); a bad screen / map size is the default, short cell data is padded with 0."""
        items = d.get("chars") if isinstance(d.get("chars"), list) else []
        n = min(MAX_CHARS, max(len(items), len(data) // CHAR_BYTES)) or 1
        cs = cls(0)
        for i in range(n):
            item = items[i] if i < len(items) and isinstance(items[i], dict) else {}
            raw = (data[i * CHAR_BYTES:(i + 1) * CHAR_BYTES] + bytes(CHAR_BYTES))[:CHAR_BYTES]
            cs.chars.append(Char(raw, _color(item.get("color"), DEFAULT_COLOR), _color(item.get("attr"), 0)))
        cs.bg = _color(d.get("bg"), DEFAULT_BG)
        cs.bitmap_bg = _color(d.get("bitmap_bg"), cs.bg)        # (saved before they had their own: the set's)
        cs.mc_bg = _color(d.get("mc_bg"), cs.bg)
        cs.mc1 = _color(d.get("mc1"), DEFAULT_MC1)
        cs.mc2 = _color(d.get("mc2"), DEFAULT_MC2)
        cs.color = _color(d.get("color"), DEFAULT_COLOR)
        cs.coloring = d.get("coloring") if d.get("coloring") in COLORINGS else DEFAULT_COLORING
        cs.palette = d.get("palette") if isinstance(d.get("palette"), str) else ""
        cs.tile_w, cs.tile_h = _tile_size(d.get("tile"))
        size = cs.tile_size
        tiles = d.get("tiles") if isinstance(d.get("tiles"), list) else []
        for t in tiles[:MAX_TILES]:
            if not isinstance(t, dict):
                continue
            chars = t.get("chars") if isinstance(t.get("chars"), list) else []
            chars = [c if _int(c) and 0 <= c < n else 0 for c in chars[:size]]
            cs.tiles.append(Tile(chars + [0] * (size - len(chars)), _color(t.get("color"), DEFAULT_COLOR)))
        cs.screen_w, cs.screen_h, cs.screen = loaded_grid(d.get("screen"), screen, DEFAULT_SCREEN, n)
        cs.map_w, cs.map_h, cs.tilemap = loaded_grid(d.get("tilemap"), tilemap, DEFAULT_MAP, max(1, len(cs.tiles)))
        anims = d.get("animations") if isinstance(d.get("animations"), list) else []
        cs.anims = [a for a in map(Animation.from_json, anims) if a is not None]
        for a in cs.anims:
            a.frames = [f for f in a.frames if f < (n if a.kind == "char" else len(cs.tiles))]
        pb = d.get("playback") if isinstance(d.get("playback"), dict) else {}
        cs.clock = pb.get("clock") if pb.get("clock") in CLOCKS else DEFAULT_CLOCK
        delay = pb.get("delay")
        cs.delay = delay if _int(delay) and 0 <= delay <= MAX_DELAY else DEFAULT_DELAY
        cs.pingpong = pb.get("pingpong") is True
        for which, raw in (("screen", screen_anims), ("tilemap", tilemap_anims)):
            cells, _ = cs.grid(which)
            kind = "char" if which == "screen" else "tile"
            ok = {k + 1 for k, a in enumerate(cs.anims[:255]) if a.kind == kind}
            links = bytearray(v if v in ok else 0 for v in (bytes(raw[:len(cells)]) + bytes(len(cells)))[:len(cells)])
            if which == "screen":
                cs.screen_anim = links
            else:
                cs.map_anim = links
        if len(bitmap) == BITMAP_BYTES:                         # the hi-res bitmap: whole, or not at all
            cs.bitmap = bytearray(bitmap)
        if len(bitmap_colors) == BITMAP_CELLS:
            cs.bitmap_colors = bytearray(c & 15 for c in bitmap_colors)
        if len(mc_bitmap) == BITMAP_BYTES:                      # the multicolor bitmap: the same, part by part
            cs.mc_bitmap = bytearray(mc_bitmap)
        if len(mc_screen) == BITMAP_CELLS:
            cs.mc_screen = bytearray(mc_screen)
        if len(mc_colorram) == BITMAP_CELLS:
            cs.mc_colorram = bytearray(c & 15 for c in mc_colorram)
        return cs

    def save(self, path: Path) -> str | None:
        """Write the set as a .pychar project.  Returns an error message, or None (and self.path is set)."""
        from .project import save_project
        return save_project(self, path)

    @classmethod
    def load(cls, path: Path) -> tuple[CharSet | None, str | None]:
        """(set, None), or (None, error message)."""
        from .project import load_project
        return load_project(path)


# ---- self test ------------------------------------------------------------------------------------

def _selftest() -> int:
    c = Char()
    hi = CharView(c, 1)
    assert not hi.multicolor and hi.width == 8
    assert hi.set(0, 0, 1) and hi.set(7, 7, 1) and not hi.set(0, 0, 1) and not hi.set(8, 0, 1)
    assert c.data[0] == 0x80 and c.data[7] == 0x01 and hi.get(0, 0) == 1 and hi.get(1, 0) == 0
    mc = CharView(c, 13)                                    # light green: multicolor
    assert mc.multicolor and mc.width == 4 and mc.get(0, 0) == 2 and mc.get(3, 7) == 1
    c.clear()
    for x, v in enumerate([1, 2, 3, 0]):
        mc.set(x, 3, v)
    assert c.data[3] == 0b01101100
    # pens: MC1 / MC2 are refused in a hi-res char
    assert hi.pen_value(PEN_MC1) is None and hi.pen_value(PEN_MC2) is None
    assert hi.pen_value(PEN_CHAR) == 1 and hi.pen_value(PEN_BG) == 0
    assert mc.pen_value(PEN_MC2) == 2 and mc.pen_value(PEN_CHAR) == 3
    # fill and swap
    f = Char()
    fv = CharView(f, 1)
    assert fv.fill(3, 3, 1) and bytes(f.data) == b"\xff" * 8 and not fv.fill(0, 0, 1)
    w = CharView(Char(), 9)
    for x, v in enumerate([1, 2, 3, 0]):
        w.set(x, 0, v)
    before = bytes(w.data)
    assert w.swap(PEN_CHAR, PEN_MC1) and [w.get(x, 0) for x in range(4)] == [3, 2, 1, 0]
    assert w.swap(PEN_MC1, PEN_CHAR) and bytes(w.data) == before
    # colors: the "11" pixels of a multicolor char show color & 7
    cs = CharSet()
    assert len(cs.chars) == DEFAULT_CHARS and cs.tiles == [] and cs.coloring == "char"
    cs.chars[5].color = 8                                   # orange: multicolor, shows black
    v5 = cs.view(5)
    assert v5.multicolor and cs.pixel_color(v5, 3) == 0 and cs.pixel_color(v5, 1) == cs.mc1
    assert cs.pixel_color(cs.view(4), 1) == 1 and cs.pixel_color(cs.view(4), 0) == cs.bg
    # coloring methods
    cs.tiles.append(Tile([5, 6, 7, 8], color=10))
    assert cs.char_color(5) == 8
    cs.coloring = "project"
    cs.color = 3
    assert cs.char_color(5) == 3 and cs.char_color(200) == 3 and not cs.multicolor(5)
    cs.coloring = "tile"
    assert cs.char_color(5, 0) == 10 and cs.multicolor(6, 0) and cs.char_color(5) == 3    # outside a tile
    cs.coloring = "char"
    assert cs.char_color(5, 0) == 8                         # every color was kept
    # snapshots
    cs.chars[5].data[0] = 0xAA
    blob = cs.snapshot()
    cs.chars[5].clear()
    cs.tiles.clear()
    cs.coloring, cs.tile_w = "tile", 4
    cs.restore(blob)
    assert cs.chars[5].data[0] == 0xAA and cs.chars[5].color == 8 and cs.coloring == "char"
    assert len(cs.tiles) == 1 and cs.tiles[0].chars == [5, 6, 7, 8] and cs.tile_w == 2
    # remapping: char 6 deleted, the later ones move back
    cs.remap_tile_chars(lambda i: None if i == 6 else i - (i > 6))
    assert cs.tiles[0].chars == [5, 0, 6, 7]
    assert cs.tiles_using([7]) == [0] and cs.tiles_using([100]) == []
    cs.resize_tiles(3, 1)
    assert cs.tiles[0].chars == [5, 0, 0] and cs.tile_size == 3
    cs.resize_tiles(2, 2)
    assert cs.tiles[0].chars == [5, 0, 0, 0]
    assert len(cs.char_bytes()) == 8 * DEFAULT_CHARS
    # animations
    cs = CharSet()
    assert cs.anims == [] and (cs.clock, cs.delay, cs.pingpong) == ("ntsc", DEFAULT_DELAY, False)
    cs.anims = [Animation("walk", "char", [0, 1, 2, 1]), Animation("boom", "tile", [3, 4])]
    blob = cs.snapshot()
    cs.anims[0].frames.append(9)
    del cs.anims[1]
    cs.restore(blob)
    assert [a.as_tuple() for a in cs.anims] == [("walk", "char", (0, 1, 2, 1)), ("boom", "tile", (3, 4))]
    assert Animation.from_json(cs.anims[0].to_json()).as_tuple() == cs.anims[0].as_tuple()
    assert Animation.from_json(5) is None
    bad = Animation.from_json({"frames": [1, -1, "x", True, 2], "type": "bogus"})
    assert bad.as_tuple() == ("animation", "char", (1, 2))
    assert cs.char_anims_using([2]) == [cs.anims[0]] and cs.char_anims_using([3]) == []
    assert cs.tile_anims_using([4]) == [cs.anims[1]] and cs.tile_anims_using([0]) == []
    cs.remap_char_frames(lambda i: None if i == 1 else i - (i > 1))
    cs.remap_tile_frames(lambda t: t + 1 if t >= 4 else t)
    assert cs.anims[0].frames == [0, 1] and cs.anims[1].frames == [3, 5]
    assert abs(frame_seconds("ntsc", 0) - 1 / 60) < 1e-9 and abs(frame_seconds("pal", 50) - 1 / 25) < 1e-9
    assert abs(frame_seconds("ntsc", 500) - frame_seconds("ntsc", MAX_DELAY)) < 1e-9
    # project data
    cs = CharSet(10)
    cs.chars[3].data[:] = bytes(range(8))
    cs.chars[4].color = 13
    cs.tiles = [Tile([3, 4, 9, 0, 1, 2], 10), Tile([1] * 6)]
    cs.tile_w, cs.tile_h = 3, 2
    cs.bg, cs.mc1, cs.mc2, cs.color, cs.coloring, cs.palette = 6, 2, 9, 4, "tile", "metroid"
    cs.anims = [Animation("a", "char", [3, 9]), Animation("b", "tile", [1, 0])]
    cs.clock, cs.delay, cs.pingpong = "pal", 50, True
    back = CharSet.from_dict(cs.to_dict(), cs.char_bytes())
    assert back.to_dict() == cs.to_dict() and back.char_bytes() == cs.char_bytes()
    assert "tiles" not in CharSet().to_dict()
    bad = CharSet.from_dict({"chars": [{"color": "x"}, 7], "bg": True, "coloring": "nope", "tile": [9, 1],
                             "tiles": [{"chars": [1, 99, -1, "x"]}, 5], "playback": {"delay": 300},
                             "animations": [{"type": "char", "frames": [0, 1, 5]}, {"type": "tile", "frames": [0, 1]}]},
                            b"\xff" * 12)
    assert len(bad.chars) == 2 and bad.chars[0].color == DEFAULT_COLOR and bytes(bad.chars[1].data) == b"\xff" * 4 + bytes(4)
    assert bad.bg == DEFAULT_BG and bad.coloring == DEFAULT_COLORING and (bad.tile_w, bad.tile_h) == DEFAULT_TILE
    assert len(bad.tiles) == 1 and bad.tiles[0].chars == [1, 0, 0, 0] and bad.delay == DEFAULT_DELAY
    assert bad.anims[0].frames == [0, 1] and bad.anims[1].frames == [0]
    # attributes: kept by copies, snapshots and project data; the L1 byte
    a = Char(bytes(8), 13, 9)
    assert Char(*a.as_tuple()).attr == 9 and Char(color=1, attr=0x1F).attr == 15
    cs = CharSet(4)
    cs.chars[2].attr, cs.chars[2].color = 9, 13
    assert cs.l1_byte(2) == 0x9D and cs.l1_byte(0) == DEFAULT_COLOR
    cs.coloring = "project"
    assert cs.l1_byte(2) == 0x90
    blob = cs.snapshot()
    cs.chars[2].attr = 0
    cs.restore(blob)
    assert cs.chars[2].attr == 9 and CharSet.from_dict(cs.to_dict(), cs.char_bytes()).chars[2].attr == 9
    assert CharSet.from_dict({"chars": [{"attr": "x"}, {"attr": True}, {}]}).chars[0].attr == 0
    assert len(CharSet.from_dict({}).chars) == 1 and len(CharSet.from_dict({}, bytes(8 * 300)).chars) == MAX_CHARS

    # the screen
    cs = CharSet(10)
    assert (cs.screen_w, cs.screen_h) == DEFAULT_SCREEN and len(cs.screen) == 1000 and not any(cs.screen)
    cs.resize_screen(3, 2)
    cs.screen[:] = bytes([1, 2, 3, 4, 5, 6])
    cs.resize_screen(4, 3)                                  # padded right and bottom
    assert bytes(cs.screen) == bytes([1, 2, 3, 0, 4, 5, 6, 0, 0, 0, 0, 0])
    cs.resize_screen(2, 1)                                  # cut right and bottom
    assert bytes(cs.screen) == bytes([1, 2]) and (cs.screen_w, cs.screen_h) == (2, 1)
    cs.resize_screen(3, 2)
    cs.screen[:] = bytes([1, 2, 3, 4, 5, 6])
    assert cs.screen_uses([5]) and not cs.screen_uses([7])
    cs.remap_screen_chars(lambda i: None if i == 2 else i - (i > 2))
    assert bytes(cs.screen) == bytes([1, 0, 2, 3, 4, 5])
    blob = cs.snapshot()
    cs.resize_screen(40, 25)
    cs.restore(blob)
    assert (cs.screen_w, cs.screen_h) == (3, 2) and bytes(cs.screen) == bytes([1, 0, 2, 3, 4, 5])
    back = CharSet.from_dict(cs.to_dict(), cs.char_bytes(), bytes(cs.screen))
    assert back.to_dict() == cs.to_dict() and back.screen == cs.screen
    bad = CharSet.from_dict({"screen": [0, 5]}, bytes(16), bytes([1, 9, 1]))      # 2 chars: 9 is past the end
    assert (bad.screen_w, bad.screen_h) == DEFAULT_SCREEN and bytes(bad.screen[:4]) == bytes([1, 0, 1, 0])
    # the tile map
    cs = CharSet(4)
    assert (cs.map_w, cs.map_h) == DEFAULT_MAP and len(cs.tilemap) == 240 and not any(cs.tilemap)
    cs.tiles = [Tile([0] * 4) for _ in range(5)]
    cs.resize_map(2, 2)
    cs.tilemap[:] = bytes([1, 2, 3, 4])
    cs.resize_map(3, 1)
    assert bytes(cs.tilemap) == bytes([1, 2, 0]) and cs.map_uses([2]) and not cs.map_uses([3])
    cs.remap_map_tiles(lambda t: None if t == 1 else t + 1)
    assert bytes(cs.tilemap) == bytes([0, 3, 1])
    blob = cs.snapshot()
    cs.resize_map(9, 9)
    cs.restore(blob)
    assert (cs.map_w, cs.map_h) == (3, 1) and bytes(cs.tilemap) == bytes([0, 3, 1])
    back = CharSet.from_dict(cs.to_dict(), cs.char_bytes(), bytes(cs.screen), bytes(cs.tilemap))
    assert back.to_dict() == cs.to_dict() and back.tilemap == cs.tilemap
    cs.tiles = cs.tiles[:2]                                 # cells past the last tile load as tile 0
    assert bytes(CharSet.from_dict(cs.to_dict(), cs.char_bytes(), b"", bytes(cs.tilemap)).tilemap) == bytes([0, 0, 1])
    # animated cells
    cs = CharSet(8)
    cs.anims = [Animation("t", "tile", [0]), Animation("walk", "char", [3, 4, 5])]
    cs.resize_screen(3, 2)
    cs.screen[:] = bytes([1, 3, 1, 3, 1, 1])
    cs.screen_anim[:] = bytes([0, 2, 0, 2, 0, 0])
    assert cs.shown_cells("screen") == bytes([1, 3, 1, 3, 1, 1])
    assert cs.shown_cells("screen", 1) == bytes([1, 4, 1, 4, 1, 1])
    assert cs.shown_cells("screen", 4) == bytes([1, 4, 1, 4, 1, 1])            # 3 frames: 4 % 3 = 1
    cs.pingpong = True
    assert [cs.shown_cells("screen", n)[1] for n in range(5)] == [3, 4, 5, 4, 3]
    cs.resize_screen(2, 2)
    assert bytes(cs.screen_anim) == bytes([0, 2, 2, 0]) and cs.anim_used(1) and not cs.anim_used(0)
    blob = cs.snapshot()
    cs.remap_anim_links(1)
    assert not any(cs.screen_anim) and cs.shown_cells("screen", 1)[1] == 3
    cs.restore(blob)
    assert bytes(cs.screen_anim) == bytes([0, 2, 2, 0])
    cs.map_anim[0] = 1                                      # the tile animation on the tile map
    back = CharSet.from_dict(cs.to_dict(), cs.char_bytes(), bytes(cs.screen), bytes(cs.tilemap),
                             bytes(cs.screen_anim), bytes(cs.map_anim))
    assert back.screen_anim == cs.screen_anim and back.map_anim == cs.map_anim
    bad = CharSet.from_dict(cs.to_dict(), cs.char_bytes(), bytes(cs.screen), b"", bytes([1, 2, 9, 0]), bytes([2]))
    assert bytes(bad.screen_anim) == bytes([0, 2, 0, 0]) and not any(bad.map_anim)   # wrong kind / missing: dropped
    assert play_order(Animation("a", "char", [1, 2, 3]), True) == [1, 2, 3, 2]
    assert not valid_screen_size(1024, 65) and valid_screen_size(1024, 64) and not valid_screen_size(True, 3)

    # the hi-res bitmap: addressing, colors, undo, project data
    cs = CharSet()
    assert len(cs.bitmap) == 8000 and set(cs.bitmap_colors) == {1}
    assert cs.set_bitmap_pixel(0, 0, 1) and cs.bitmap[0] == 0x80 and not cs.set_bitmap_pixel(0, 0, 1)
    assert cs.set_bitmap_pixel(7, 0, 1) and cs.bitmap[0] == 0x81
    assert cs.set_bitmap_pixel(8, 0, 1) and cs.bitmap[8] == 0x80                # the next cell
    assert cs.set_bitmap_pixel(0, 9, 1) and cs.bitmap[40 * 8 + 1] == 0x80       # the next cell row
    assert cs.set_bitmap_pixel(319, 199, 1) and cs.bitmap[7999] == 0x01
    assert not cs.set_bitmap_pixel(320, 0, 1) and not cs.set_bitmap_pixel(0, -1, 1)
    assert cs.bitmap_pixel(7, 0) == 1 and cs.bitmap_pixel(6, 0) == 0 and cs.bitmap_cell(319, 199) == 999
    cs.bitmap_bg = 6
    assert cs.set_bitmap_color(1, 0x17) and cs.bitmap_colors[1] == 7 and not cs.set_bitmap_color(1, 7)
    assert cs.bitmap_shown(8, 0) == 7 and cs.bitmap_shown(9, 0) == 6
    assert cs.bitmap_color_bytes()[:2] == bytes([0x16, 0x76])
    blob = cs.snapshot()
    cs.set_bitmap_pixel(0, 0, 0)
    cs.set_bitmap_color(1, 2)
    cs.restore(blob)
    assert cs.bitmap_pixel(0, 0) == 1 and cs.bitmap_colors[1] == 7
    cs.bg = 3                                               # the set's background is not the bitmap's
    assert cs.bitmap_shown(9, 0) == 6 and cs.bitmap_color_bytes()[0] == 0x16
    cs.bitmap_bg, cs.mc_bg = 6, 9
    blob = cs.snapshot()
    cs.bitmap_bg = cs.mc_bg = 0
    cs.restore(blob)
    assert (cs.bitmap_bg, cs.mc_bg) == (6, 9)
    old = cs.to_dict()
    del old["bitmap_bg"], old["mc_bg"]                      # saved before the bitmaps had their own
    assert (CharSet.from_dict(old).bitmap_bg, CharSet.from_dict(old).mc_bg) == (3, 3)
    back = CharSet.from_dict(cs.to_dict(), cs.char_bytes(), bitmap=bytes(cs.bitmap),
                             bitmap_colors=bytes(cs.bitmap_colors))
    assert back.bitmap == cs.bitmap and back.bitmap_colors == cs.bitmap_colors
    assert (back.bitmap_bg, back.mc_bg, back.bg) == (6, 9, 3)
    bad = CharSet.from_dict({}, bitmap=b"\1" * 10, bitmap_colors=b"\xff" * 1000)
    assert not any(bad.bitmap) and set(bad.bitmap_colors) == {15}
    # the multicolor bitmap
    cs = CharSet()
    assert cs.set_mc_pixel(0, 0, 1) and cs.mc_bitmap[0] == 0x40 and not cs.set_mc_pixel(0, 0, 1)
    assert cs.set_mc_pixel(3, 0, 3) and cs.mc_bitmap[0] == 0x43 and cs.mc_pixel(3, 0) == 3
    assert cs.set_mc_pixel(0, 0, 2) and cs.mc_bitmap[0] == 0x83
    assert cs.set_mc_pixel(4, 0, 1) and cs.mc_bitmap[8] == 0x40                 # the next cell
    assert cs.set_mc_pixel(159, 199, 3) and cs.mc_bitmap[7999] == 0x03 and cs.mc_cell(159, 199) == 999
    assert not cs.set_mc_pixel(160, 0, 1)
    cs.mc_bg = 6
    assert cs.set_mc_color(0, 1, 9) and cs.set_mc_color(0, 2, 10) and cs.set_mc_color(0, 3, 11)
    assert cs.mc_screen[0] == 0x9A and cs.mc_colorram[0] == 11 and not cs.set_mc_color(0, 0, 3)
    assert [cs.mc_shown(x, 0) for x in range(4)] == [10, 6, 6, 11] and cs.mc_shown(1, 1) == 6
    blob = cs.snapshot()
    cs.set_mc_pixel(0, 0, 0)
    cs.set_mc_color(0, 3, 1)
    cs.restore(blob)
    assert cs.mc_pixel(0, 0) == 2 and cs.mc_colorram[0] == 11
    back = CharSet.from_dict(cs.to_dict(), cs.char_bytes(), mc_bitmap=bytes(cs.mc_bitmap),
                             mc_screen=bytes(cs.mc_screen), mc_colorram=bytes(cs.mc_colorram))
    assert (back.mc_bitmap, back.mc_screen, back.mc_colorram) == (cs.mc_bitmap, cs.mc_screen, cs.mc_colorram)
    assert CharSet.from_dict({}, mc_colorram=b"\xfe" * 1000).mc_colorram[0] == 14
    print("model selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
