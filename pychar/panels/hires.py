"""The Map Editor's Hi-Res Bitmap tab: a C64 hi-res bitmap, 320 x 200 pixels in 40 x 25 cells of 8 x 8 (model.py).

Each cell has its own color (any of the 16) for its 1 bits; every cell shares the project background for its 0 bits.
The size is fixed.  The tab is a Board of the map panel (map_panel.py) whose cells are pixels, so zoom, scrolling,
the scroll bars and every drawing tool work as on the other tabs:

  pixels        the Cell color pen (2) turns pixels on in its color: the cell each pixel is in takes that color
                (a cell has one color for all its pixels).  The Background pen (1) and the right button turn
                pixels off and leave the cell's color as it is.  Fill floods the touching pixels (4 ways) showing the same color.
  color brush   (the paint brush under the film strip) while it is on, every tool recolors the 8 x 8 cells it
                touches with the cell color instead, and leaves the pixels alone; the right button picks up the
                color of the cell clicked.

The multicolor pens are not used here.  The grid (toolbar) shows the cells' edges.  The picture is kept at 1:1 and
patched cell by cell when only some cells changed.
"""
from __future__ import annotations

import pygame

from .. import constants
from ..constants import ACCENT
from ..model import BITMAP_CELLS, BITMAP_COLS, BITMAP_H, BITMAP_W, PEN_CHAR
from .map_panel import GHOST_ALPHA, Board


class HiResBoard(Board):
    name, unit, which = "Hi-res bitmap", "pixel", "hires"
    grid_every = 8                                  # the grid marks the 8 x 8 cells
    max_zoom_floor = 48

    def __init__(self, panel):
        super().__init__(panel)
        self._surf: pygame.Surface | None = None
        self._key = None
        self._bitmap = b""
        self._colors = b""
        self._ghost_cache: dict[tuple, pygame.Surface] = {}

    w = property(lambda self: BITMAP_W)
    h = property(lambda self: BITMAP_H)
    cell_px = property(lambda self: (1, 1))

    @property
    def cells(self) -> bytearray:
        return self.app.set.bitmap

    @property
    def links(self) -> bytearray:
        return bytearray()

    @property
    def color_mode(self) -> bool:
        return self.app.hires_color_mode

    def own_brush(self) -> tuple[int, int, list[int]]:
        """One pixel: the bit the pen draws, or (color brush) the cell color."""
        app = self.app
        if self.color_mode:
            return 1, 1, [app.hires_color]
        return 1, 1, [1 if app.pen == PEN_CHAR else 0]

    def own_brush_name(self) -> str:
        app = self.app
        color = f"{constants.COLOR_NAMES[app.hires_color]} ({app.hires_color})"
        if self.color_mode:
            return f"color brush, {color}"
        return f"cell color pen, {color}" if app.pen == PEN_CHAR else "background pen (pixels off)"

    def image(self, i: int) -> pygame.Surface | None:
        return None

    def resize(self, w: int, h: int) -> None:
        pass                                        # fixed size

    def clear(self) -> None:
        self.app.clear_bitmap()

    def reset(self) -> None:
        super().reset()
        self._surf, self._key = None, None
        self._ghost_cache.clear()

    # ---- painting (MapPanel.set_cell and fill call these) ----

    def put(self, x: int, y: int, value: int) -> bool:
        """Pixel (x, y) gets the brush value: its bit (a pixel turned on also gives its cell the pen's color), or
        (color brush) its cell the color.  True when it changed."""
        cs = self.app.set
        if not (0 <= x < BITMAP_W and 0 <= y < BITMAP_H):
            return False
        cell = cs.bitmap_cell(x, y)
        if self.color_mode:
            return cs.set_bitmap_color(cell, value)
        changed = cs.set_bitmap_pixel(x, y, value)
        if value:
            changed |= cs.set_bitmap_color(cell, self.app.hires_color)
        return changed

    def value_at(self, x: int, y: int) -> int:
        """What fill compares: the color the pixel shows."""
        return self.app.set.bitmap_shown(x, y)

    def ghost_color(self, i: int) -> int:
        """The C64 color brush value i shows in."""
        app = self.app
        if self.color_mode:
            return i
        return app.hires_color if i else app.set.bg

    def ghost_spot(self, x: int, y: int) -> tuple[int, int, int]:
        """Where the brush's ghost for pixel (x, y) goes: (x, y, size in pixels) - the whole cell for the color
        brush."""
        if self.color_mode:
            return x & ~7, y & ~7, 8
        return x, y, 1

    def ghost(self, i: int) -> pygame.Surface | None:
        """A see-through pixel (or, color brush, a whole cell) in the brush's color, at the zoom."""
        side = self.zoom * (8 if self.color_mode else 1)
        c = self.ghost_color(i)
        key = (c, side, self.app.pal_gen)
        s = self._ghost_cache.get(key)
        if s is None:
            s = pygame.Surface((side, side))
            s.fill(constants.C64[c])
            s.set_alpha(GHOST_ALPHA)
            if self.color_mode and side >= 6:
                pygame.draw.rect(s, ACCENT, s.get_rect(), 1)
            if len(self._ghost_cache) > 64:
                self._ghost_cache.clear()
            self._ghost_cache[key] = s
        return s

    # ---- showing it ----

    def refresh(self) -> pygame.Surface:
        """The 1:1 picture: rebuilt when the background or the palette changed, else only the changed cells drawn
        again."""
        app, cs = self.app, self.app.set
        key = (cs.bg, app.pal_gen)
        bitmap, colors = bytes(cs.bitmap), bytes(cs.bitmap_colors)
        if self._surf is None or key != self._key:
            self._surf = self.build(bitmap, colors)
            self._key = key
        elif bitmap != self._bitmap or colors != self._colors:
            old_b, old_c = self._bitmap, self._colors
            for k in range(BITMAP_CELLS):
                if colors[k] != old_c[k] or bitmap[k * 8:k * 8 + 8] != old_b[k * 8:k * 8 + 8]:
                    self.draw_cell(k, bitmap, colors[k])
        self._bitmap, self._colors = bitmap, colors
        return self._surf

    def build(self, bitmap: bytes, colors: bytes) -> pygame.Surface:
        """The whole picture at once."""
        cs = self.app.set
        pal = [bytes(constants.C64[c]) for c in range(16)]
        bg = pal[cs.bg & 15]
        rows = []
        for y in range(BITMAP_H):
            row = bytearray()
            base = (y >> 3) * BITMAP_COLS
            line = y & 7
            for cx in range(BITMAP_COLS):
                k = base + cx
                byte = bitmap[k * 8 + line]
                fg = pal[colors[k] & 15]
                for bit in range(7, -1, -1):
                    row += fg if byte >> bit & 1 else bg
            rows.append(bytes(row))
        return pygame.image.frombytes(b"".join(rows), (BITMAP_W, BITMAP_H), "RGB").convert()

    def draw_cell(self, k: int, bitmap: bytes, color: int) -> None:
        cs, surf = self.app.set, self._surf
        fg, bg = constants.C64[color & 15], constants.C64[cs.bg & 15]
        x0, y0 = (k % BITMAP_COLS) * 8, (k // BITMAP_COLS) * 8
        for r in range(8):
            byte = bitmap[k * 8 + r]
            for b in range(8):
                surf.set_at((x0 + b, y0 + r), fg if byte >> (7 - b) & 1 else bg)

    def draw_cells(self, scr: pygame.Surface, v: pygame.Rect) -> None:
        z, (ox, oy) = self.zoom, self.origin
        surf = self.refresh()
        x0, y0 = max(0, (v.x - ox) // z), max(0, (v.y - oy) // z)
        x1 = min(BITMAP_W, -(-(v.right - ox) // z))
        y1 = min(BITMAP_H, -(-(v.bottom - oy) // z))
        if x1 > x0 and y1 > y0:
            part = surf.subsurface((x0, y0, x1 - x0, y1 - y0))
            scr.blit(pygame.transform.scale(part, ((x1 - x0) * z, (y1 - y0) * z)), (ox + x0 * z, oy + y0 * z))

    def readout(self, x: int, y: int) -> str:
        """The status bar's note on pixel (x, y)."""
        cs = self.app.set
        k = cs.bitmap_cell(x, y)
        c = cs.bitmap_colors[k]
        return (f"x {x}  y {y}  cell {k % BITMAP_COLS}, {k // BITMAP_COLS} (#{k})  "
                f"color {c} {constants.COLOR_NAMES[c]}  pixel {'on' if cs.bitmap_pixel(x, y) else 'off'}")
