"""The Map Editor's bitmap tabs: Hi-Res Bitmap and Multicolor Bitmap (model.py has both layouts).

  Hi-Res Bitmap       320 x 200 pixels in 40 x 25 cells of 8 x 8.  Each cell has one color of its own (any of the
                      16) for its pixels that are on; every cell shares the bitmap's background for those off.
                      Each bitmap has its own background, not the project's (a game shows it as a picture of its
                      own, setting $D021 for it); the Background pen sets it.
  Multicolor Bitmap   160 x 200 fat pixels (two hi-res pixels wide) in 40 x 25 cells of 4 x 8.  A pixel's bit pair
                      picks its color: 00 the shared background, 01 / 10 the cell's screen RAM high / low nybble,
                      11 its color RAM value; so each cell has three colors of its own.

Both are a fixed size.  Each tab is a Board of the map panel (map_panel.py) whose cells are pixels, so zoom,
scrolling, the scroll bars and every drawing tool work as on the other tabs:

  pixels        a pen draws its value: hi-res: pen 2 (Cell color) turns pixels on, pen 1 (Background) off;
                multicolor: pen 1 (bits 00, the background), 2 (11, color RAM), 3 (01, screen RAM high), 4 (10,
                screen RAM low), as in a multicolor char.  A pixel drawn with a color pen also gives its cell that
                pen's color (a cell has one color for each of its bit values).  The right button draws the
                background.  Fill floods the touching pixels (4 ways) showing the same color.
  color brush   (the paint brush under the film strip) while it is on, every tool recolors the cells it touches
                instead, and leaves the pixels alone: hi-res with the cell color, multicolor the current pen's
                color for that pen's bit value (with the Background pen it does nothing: the background is
                shared).  The right button picks up the cell's color (multicolor: the current pen's).

The grid (toolbar) shows the cells' edges.  The picture is kept at 1:1 in hi-res pixels and patched cell by cell
when only some cells changed.
"""
from __future__ import annotations

import pygame

from .. import constants
from ..constants import ACCENT, COLOR_NAMES
from ..model import BITMAP_CELLS, BITMAP_COLS, BITMAP_H, BITMAP_W, MC_BITMAP_W, PEN_BG, PEN_CHAR, PEN_MC1, PEN_MC2
from .map_panel import GHOST_ALPHA, Board

MC_PEN_NAMES = {PEN_BG: "Background (00)", PEN_CHAR: "Color RAM (11)", PEN_MC1: "Screen RAM high (01)",
                PEN_MC2: "Screen RAM low (10)"}


class BitmapBoard(Board):
    """What the two bitmap tabs share: drawing through put(), the picture, the ghosts."""
    unit = "pixel"
    bitmap = True
    cell_w = 8                                      # a cell's width in the board's pixels (its height is 8)
    max_zoom_floor = 48

    def __init__(self, panel):
        super().__init__(panel)
        self._surf: pygame.Surface | None = None
        self._key = None
        self._data: tuple[bytes, ...] = ()
        self._ghost_cache: dict[tuple, pygame.Surface] = {}

    h = property(lambda self: BITMAP_H)
    grid_step = property(lambda self: (self.cell_w, 8))

    @property
    def links(self) -> bytearray:
        return bytearray()

    @property
    def bg(self) -> int:
        """This bitmap's own background."""
        return self.app.set.mc_bg if self.which == "mc" else self.app.set.bitmap_bg

    @property
    def color_mode(self) -> bool:
        return self.app.hires_color_mode

    def image(self, i: int) -> pygame.Surface | None:
        return None

    def resize(self, w: int, h: int) -> None:
        pass                                        # fixed size

    def reset(self) -> None:
        super().reset()
        self._surf, self._key = None, None
        self._ghost_cache.clear()

    # what each kind provides
    def data(self) -> tuple[bytes, ...]: ...                                  # (bitmap, colors, ...) as they are now
    def cell_changed(self, k: int, old: tuple, new: tuple) -> bool: ...
    def cell_rows(self, k: int, data: tuple, pal: list[bytes], bg: bytes) -> list[bytes]: ...   # 8 rows of RGB
    def ghost_color(self, i: int) -> int: ...
    def pick(self, x: int, y: int) -> str: ...                               # the eyedropper; returns the status
    def readout(self, x: int, y: int) -> str: ...

    # ---- the ghosts ----

    def ghost_spot(self, x: int, y: int) -> tuple[int, int, int]:
        """Where the brush's ghost for pixel (x, y) goes: (x, y, size in pixels) - the whole cell for the color
        brush."""
        if self.color_mode:
            return x - x % self.cell_w, y & ~7, self.cell_w
        return x, y, 1

    def ghost(self, i: int) -> pygame.Surface | None:
        """A see-through pixel (or, color brush, a whole cell) in the brush's color, at the zoom."""
        z = self.zoom
        pw = self.cell_px[0] * z
        size = (pw * self.cell_w, 8 * z) if self.color_mode else (pw, z)
        c = self.ghost_color(i)
        key = (c, size, self.app.pal_gen, self.color_mode)
        s = self._ghost_cache.get(key)
        if s is None:
            s = pygame.Surface(size)
            s.fill(constants.C64[c])
            s.set_alpha(GHOST_ALPHA)
            if self.color_mode and size[1] >= 6:
                pygame.draw.rect(s, ACCENT, s.get_rect(), 1)
            if len(self._ghost_cache) > 64:
                self._ghost_cache.clear()
            self._ghost_cache[key] = s
        return s

    # ---- the picture ----

    def refresh(self) -> pygame.Surface:
        """The 1:1 picture (hi-res pixels): rebuilt when the background or the palette changed, else only the
        changed cells drawn again."""
        app, cs = self.app, self.app.set
        key = (self.bg, app.pal_gen)
        data = self.data()
        pal = [bytes(constants.C64[c]) for c in range(16)]
        bg = pal[self.bg & 15]
        if self._surf is None or key != self._key:
            rows = [bytearray() for _ in range(BITMAP_H)]
            for k in range(BITMAP_CELLS):
                y0 = (k // BITMAP_COLS) * 8
                for r, row in enumerate(self.cell_rows(k, data, pal, bg)):
                    rows[y0 + r] += row
            self._surf = pygame.image.frombytes(b"".join(map(bytes, rows)), (BITMAP_W, BITMAP_H), "RGB").convert()
            self._key = key
        elif data != self._data:
            for k in range(BITMAP_CELLS):
                if self.cell_changed(k, self._data, data):
                    pic = pygame.image.frombytes(b"".join(self.cell_rows(k, data, pal, bg)), (8, 8), "RGB")
                    self._surf.blit(pic, ((k % BITMAP_COLS) * 8, (k // BITMAP_COLS) * 8))
        self._data = data
        return self._surf

    def draw_cells(self, scr: pygame.Surface, v: pygame.Rect) -> None:
        z, (ox, oy) = self.zoom, self.origin
        surf = self.refresh()
        x0, y0 = max(0, (v.x - ox) // z), max(0, (v.y - oy) // z)
        x1 = min(BITMAP_W, -(-(v.right - ox) // z))
        y1 = min(BITMAP_H, -(-(v.bottom - oy) // z))
        if x1 > x0 and y1 > y0:
            part = surf.subsurface((x0, y0, x1 - x0, y1 - y0))
            scr.blit(pygame.transform.scale(part, ((x1 - x0) * z, (y1 - y0) * z)), (ox + x0 * z, oy + y0 * z))

    def where(self, k: int) -> str:
        return f"cell {k % BITMAP_COLS}, {k // BITMAP_COLS} (#{k})"


class HiResBoard(BitmapBoard):
    name, which = "Hi-res bitmap", "hires"
    cell_w = 8
    w = property(lambda self: BITMAP_W)
    cell_px = property(lambda self: (1, 1))
    header = ("320 x 200", "pixels,  40x25 cells of 8x8", "9000 bytes: 8000 bitmap ($1F40) + 1000 colors ($03E8)")

    @property
    def cells(self) -> bytearray:
        return self.app.set.bitmap

    def own_brush(self) -> tuple[int, int, list[int]]:
        """One pixel: the bit the pen draws, or (color brush) the cell color."""
        app = self.app
        if self.color_mode:
            return 1, 1, [app.hires_color]
        return 1, 1, [1 if app.pen == PEN_CHAR else 0]

    def own_brush_name(self) -> str:
        app = self.app
        color = f"{COLOR_NAMES[app.hires_color]} ({app.hires_color})"
        if self.color_mode:
            return f"color brush, {color}"
        return f"cell color pen, {color}" if app.pen == PEN_CHAR else "background pen (pixels off)"

    def clear(self) -> None:
        self.app.clear_bitmap()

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
        app = self.app
        if self.color_mode:
            return i
        return app.hires_color if i else self.bg

    def pick(self, x: int, y: int) -> str:
        cs = self.app.set
        c = cs.bitmap_colors[cs.bitmap_cell(x, y)]
        self.app.hires_color = c
        return f"Cell color: {COLOR_NAMES[c]} ({c}), picked up from the cell"

    def data(self) -> tuple[bytes, ...]:
        cs = self.app.set
        return bytes(cs.bitmap), bytes(cs.bitmap_colors)

    def cell_changed(self, k: int, old: tuple, new: tuple) -> bool:
        return old[1][k] != new[1][k] or old[0][k * 8:k * 8 + 8] != new[0][k * 8:k * 8 + 8]

    def cell_rows(self, k: int, data: tuple, pal: list[bytes], bg: bytes) -> list[bytes]:
        bitmap, colors = data
        fg = pal[colors[k] & 15]
        out = []
        for r in range(8):
            byte = bitmap[k * 8 + r]
            out.append(b"".join(fg if byte >> bit & 1 else bg for bit in range(7, -1, -1)))
        return out

    def readout(self, x: int, y: int) -> str:
        cs = self.app.set
        k = cs.bitmap_cell(x, y)
        c = cs.bitmap_colors[k]
        return (f"x {x}  y {y}  {self.where(k)}  color {c} {COLOR_NAMES[c]}  "
                f"pixel {'on' if cs.bitmap_pixel(x, y) else 'off'}")


class MCBoard(BitmapBoard):
    name, which = "Multicolor bitmap", "mc"
    cell_w = 4
    w = property(lambda self: MC_BITMAP_W)
    cell_px = property(lambda self: (2, 1))         # a fat pixel is two hi-res pixels wide
    header = ("160 x 200", "fat pixels,  40x25 cells of 4x8",
              "10000 bytes: 8000 bitmap ($1F40) + 1000 screen RAM + 1000 color RAM")

    @property
    def cells(self) -> bytearray:
        return self.app.set.mc_bitmap

    def own_brush(self) -> tuple[int, int, list[int]]:
        """One fat pixel: the pen's bit pair (the color brush recolors that bit pair's color)."""
        return 1, 1, [self.app.pen]

    def own_brush_name(self) -> str:
        app = self.app
        pen = app.pen
        what = MC_PEN_NAMES[pen]
        if pen != PEN_BG:
            c = app.mc_colors[pen]
            what += f", {COLOR_NAMES[c]} ({c})"
        return f"color brush, {what}" if self.color_mode else what

    def clear(self) -> None:
        self.app.clear_mc_bitmap()

    def put(self, x: int, y: int, value: int) -> bool:
        """Fat pixel (x, y) gets the pen's bit pair (a color pen also gives its cell the pen's color for that bit
        pair), or (color brush) its cell the pen's color for that bit pair.  True when it changed."""
        cs, app = self.app.set, self.app
        if not (0 <= x < MC_BITMAP_W and 0 <= y < BITMAP_H):
            return False
        cell = cs.mc_cell(x, y)
        if self.color_mode:
            return value != PEN_BG and cs.set_mc_color(cell, value, app.mc_colors[value])
        changed = cs.set_mc_pixel(x, y, value)
        if value != PEN_BG:
            changed |= cs.set_mc_color(cell, value, app.mc_colors[value])
        return changed

    def value_at(self, x: int, y: int) -> int:
        return self.app.set.mc_shown(x, y)

    def ghost_color(self, i: int) -> int:
        return self.bg if i == PEN_BG else self.app.mc_colors[i]

    def pick(self, x: int, y: int) -> str:
        app, cs = self.app, self.app.set
        pen = app.pen
        if pen == PEN_BG:
            return "The Background pen has no cell color to pick up (pick pen 2, 3 or 4)"
        c = cs.mc_color(cs.mc_cell(x, y), pen)
        app.mc_colors[pen] = c
        return f"{MC_PEN_NAMES[pen]}: {COLOR_NAMES[c]} ({c}), picked up from the cell"

    def data(self) -> tuple[bytes, ...]:
        cs = self.app.set
        return bytes(cs.mc_bitmap), bytes(cs.mc_screen), bytes(cs.mc_colorram)

    def cell_changed(self, k: int, old: tuple, new: tuple) -> bool:
        return (old[1][k] != new[1][k] or old[2][k] != new[2][k]
                or old[0][k * 8:k * 8 + 8] != new[0][k * 8:k * 8 + 8])

    def cell_rows(self, k: int, data: tuple, pal: list[bytes], bg: bytes) -> list[bytes]:
        bitmap, screen, colorram = data
        cols = (bg, pal[screen[k] >> 4], pal[screen[k] & 15], pal[colorram[k] & 15])
        cols = tuple(c + c for c in cols)           # a fat pixel: two hi-res pixels
        out = []
        for r in range(8):
            byte = bitmap[k * 8 + r]
            out.append(b"".join(cols[byte >> s & 3] for s in (6, 4, 2, 0)))
        return out

    def readout(self, x: int, y: int) -> str:
        cs = self.app.set
        k = cs.mc_cell(x, y)
        v = cs.mc_pixel(x, y)
        c1, c2, c3 = (cs.mc_color(k, n) for n in (1, 2, 3))
        return (f"x {x}  y {y}  {self.where(k)}  colors 01:{c1} 10:{c2} 11:{c3}  "
                f"pixel {v:02b} ({COLOR_NAMES[cs.mc_color(k, v)]})")
