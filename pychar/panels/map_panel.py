"""The Map Editor workspace: it takes the editor's place below the toolbar, right of the drawing tools.

Two tabs: Screen Editor and Tile Map Editor (the tile map comes in a later version: its tab only says so).

The Screen Editor paints with whole chars on the screen (model.py: W x H cells, each a char index; 40 x 25 by
default).  The brush is the current char, or with the right panel on its Tile Set tab, the current tile: its chars go
in with the tile's top-left corner at the mouse.  Left button paints, right button erases (char 0).

  pen / thick pen   stamps the brush (thick: 2 x 2 brushes); dragging stamps it again every full brush width /
                    height from where the stroke started, so tiles sit edge to edge
  airbrush          scatters cells around the mouse while held
  line, rectangles, circles, fill
                    every cell they cover gets the brush's char at that cell's offset from where the shape started
                    (a tile is repeated as a pattern); fill floods the touching cells holding the same char

Width / Height at the top resize the screen (Enter, Tab or a click elsewhere applies, Esc reverts): the right /
bottom are cut, or padded with char 0.  One undo step.

The mouse wheel zooms around the mouse (from 1x up; it starts at, and follows, the largest zoom that fits until zoomed
away from it); middle drag pans, the bars on the right / bottom drag too.  The toolbar's Grid shows a line at every
char edge (zoom 2x and up).

The screen is drawn from a 1:1 picture of the whole screen, rebuilt when the chars or colors change and patched cell
by cell when only cells changed (painting, undo).
"""
from __future__ import annotations

import math
import random

import pygame

from .. import constants
from ..constants import ACCENT, BAR, BTN_HOT, CHAR_H, CHAR_W, DIM, GRID_LINE, PANEL, TEXT, UI_BG
from ..model import valid_screen_size
from ..widgets import Button, TextEdit
from .base import Panel
from .editor_panel import ellipse_cells, line_cells, rect_cells

SHAPES = ("line", "rect", "rectf", "circle", "circlef")
BOXES = ("rect", "rectf", "circle", "circlef")
CHUNK = 256                     # cells compared at once when looking for the ones that changed


class MapPanel(Panel):
    TAB_H = 36
    HEAD_H = 42                 # the Width / Height row
    TABS = (("Screen Editor", "screen"), ("Tile Map Editor", "tilemap"))
    FIELD_W = 70
    BAR_W = 8                   # the scroll bars
    MAX_ZOOM = 24               # at least this far in (more when the screen fits bigger)
    GHOST_ALPHA = 170

    def __init__(self, app):
        super().__init__(app)
        self.tabs = [Button(label, tab) for label, tab in self.TABS]
        self.grid = True
        self.zoom, self.fit_zoom, self.max_zoom = 1, 1, self.MAX_ZOOM
        self.at_fit = True                      # follow the largest zoom that fits (until zoomed away from it)
        self.sx = self.sy = 0                   # scrolled, in screen pixels (when the screen is bigger than the view)
        self.view = pygame.Rect(0, 0, 0, 0)     # where the screen is shown
        self.origin = (0, 0)                    # where cell (0, 0) is on screen
        self.panning: tuple[int, int] | None = None
        self.bar_drag: str | None = None        # "h" / "v": a scroll bar being dragged
        self.hbar = self.vbar = pygame.Rect(0, 0, 0, 0)
        self.fields = {"w": pygame.Rect(0, 0, 0, 0), "h": pygame.Rect(0, 0, 0, 0)}
        self.focus: str | None = None           # the size field being typed in
        self.edit = TextEdit()
        self.stroke: dict | None = None         # the stroke while a button is held
        self._surf: pygame.Surface | None = None    # the whole screen at 1:1
        self._key = None
        self._cells = b""
        self._scaled: dict[int, tuple[tuple, pygame.Surface]] = {}     # char -> (key, scaled for the ghost)

    # ---- state ----

    @property
    def active(self) -> bool:
        """The Screen Editor tab is the one shown (the Tile Map Editor comes later)."""
        return self.app.map_tab == "screen"

    def brush(self) -> tuple[int, int, list[int]]:
        """(w, h, chars): the current char, or (Tile Set tab, with tiles) the current tile's chars."""
        app, cs = self.app, self.app.set
        if app.view == "tiles" and cs.tiles:
            return cs.tile_w, cs.tile_h, list(cs.tiles[app.tile].chars)
        return 1, 1, [app.cur]

    def brush_name(self) -> str:
        app = self.app
        w, h, _ = self.brush()
        return f"tile {app.tile} ({w}x{h})" if (w, h) != (1, 1) or (app.view == "tiles" and app.set.tiles) \
            else f"char {app.cur}"

    # ---- the size fields ----

    def field_text(self, which: str) -> str:
        cs = self.app.set
        return str(cs.screen_w if which == "w" else cs.screen_h)

    def start_edit(self, which: str) -> None:
        self.focus = which
        self.edit = TextEdit(self.field_text(which), select_all=True, limit=6)

    def apply(self) -> None:
        """The typed size, if it is a good one (else the field goes back); the field loses the focus."""
        which, self.focus = self.focus, None
        if which is None:
            return
        app, cs = self.app, self.app.set
        text = self.edit.text.strip()
        if text == self.field_text(which):
            return
        try:
            v = int(text)
        except ValueError:
            v = -1
        w, h = (v, cs.screen_h) if which == "w" else (cs.screen_w, v)
        if not valid_screen_size(w, h):
            name = "Width" if which == "w" else "Height"
            app.warn(f"{name} not changed: each side is 1-{constants.MAX_SCREEN_SIDE} chars, and W x H at most "
                     f"{constants.MAX_SCREEN_CELLS} cells")
            return
        app.resize_screen(w, h)

    def blur_outside(self, pos) -> None:
        """A click anywhere but the field being typed in applies it."""
        if self.focus is not None and not self.fields[self.focus].collidepoint(pos):
            self.apply()

    def field_key(self, e) -> None:
        k = e.key
        if k in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.apply()
        elif k == pygame.K_TAB:
            nxt = "h" if self.focus == "w" else "w"
            self.apply()
            self.start_edit(nxt)
        elif k == pygame.K_ESCAPE:
            self.focus = None
            self.app.status = "Size not changed"
        else:
            self.edit.key(e)

    # ---- zoom and scrolling ----

    def content_size(self) -> tuple[int, int]:
        cs = self.app.set
        return cs.screen_w * CHAR_W * self.zoom, cs.screen_h * CHAR_H * self.zoom

    def place(self) -> None:
        """The zoom that fits, the scroll clamped, and where cell (0, 0) is."""
        cs, v = self.app.set, self.view
        pw, ph = cs.screen_w * CHAR_W, cs.screen_h * CHAR_H
        self.fit_zoom = max(1, min(v.w // pw, v.h // ph)) if v.w > 0 and v.h > 0 else 1
        self.max_zoom = max(self.fit_zoom, self.MAX_ZOOM)
        if self.at_fit:
            self.zoom = self.fit_zoom
        self.zoom = max(1, min(self.max_zoom, self.zoom))
        cw, ch = self.content_size()
        self.sx = max(0, min(self.sx, cw - v.w)) if cw > v.w else 0
        self.sy = max(0, min(self.sy, ch - v.h)) if ch > v.h else 0
        ox = v.x - self.sx if cw > v.w else v.x + (v.w - cw) // 2
        oy = v.y - self.sy if ch > v.h else v.y + (v.h - ch) // 2
        self.origin = (ox, oy)

    def step_zoom(self, d: int, pos=None) -> None:
        """Zoom d steps in (d > 0) or out, keeping the point under pos (default: the view's middle) in place."""
        old = self.zoom
        z = max(1, min(self.max_zoom, old + d))
        if z == old:
            return
        if pos is None or not self.view.collidepoint(pos):
            pos = self.view.center
        ox, oy = self.origin
        ux, uy = (pos[0] - ox) / old, (pos[1] - oy) / old       # in C64 pixels
        self.zoom = z
        self.at_fit = z == self.fit_zoom
        self.sx = round(ux * z - (pos[0] - self.view.x))
        self.sy = round(uy * z - (pos[1] - self.view.y))
        self.place()
        self.app.status = f"Screen zoom {z}x" + ("  (fits the view)" if self.at_fit else "")

    def bar_set(self, which: str, pos) -> None:
        cw, ch = self.content_size()
        v = self.view
        if which == "h":
            frac = (pos[0] - v.x) / max(1, v.w)
            self.sx = int(frac * cw - v.w / 2)
        else:
            frac = (pos[1] - v.y) / max(1, v.h)
            self.sy = int(frac * ch - v.h / 2)
        self.place()

    # ---- the picture ----

    def refresh(self) -> pygame.Surface:
        """The 1:1 picture of the screen: rebuilt when the chars or colors changed, else only the changed cells
        drawn again."""
        app, cs = self.app, self.app.set
        key = (cs.char_bytes(), tuple(cs.char_color(i, app.ctx_tile) for i in range(len(cs.chars))), cs.bg,
               app.pal_gen, cs.mc1, cs.mc2, cs.screen_w, cs.screen_h)
        cells = bytes(cs.screen)
        if self._surf is None or key != self._key:
            self._surf = pygame.Surface((cs.screen_w * CHAR_W, cs.screen_h * CHAR_H))
            self._surf.fill(constants.C64[cs.bg])
            for k, i in enumerate(cells):
                self.draw_cell(k, i)
            self._key, self._cells = key, cells
        elif cells != self._cells:
            old = self._cells
            for start in range(0, len(cells), CHUNK):
                if cells[start:start + CHUNK] != old[start:start + CHUNK]:
                    for k in range(start, min(start + CHUNK, len(cells))):
                        if cells[k] != old[k]:
                            self.draw_cell(k, cells[k])
            self._cells = cells
        return self._surf

    def draw_cell(self, k: int, i: int) -> None:
        cs = self.app.set
        x, y = (k % cs.screen_w) * CHAR_W, (k // cs.screen_w) * CHAR_H
        if i < len(cs.chars):
            self._surf.blit(self.app.thumb(i), (x, y))
        else:
            self._surf.fill(constants.C64[cs.bg], (x, y, CHAR_W, CHAR_H))

    def ghost(self, i: int) -> pygame.Surface:
        """Char i at the zoom, see-through: the brush under the mouse and the shape being dragged."""
        cs, z = self.app.set, self.zoom
        if i >= len(cs.chars):
            i = 0
        thumb = self.app.thumb(i)
        key = (id(thumb), z)
        hit = self._scaled.get(i)
        if hit is None or hit[0] != key:
            s = pygame.transform.scale(thumb, (CHAR_W * z, CHAR_H * z))
            s.set_alpha(self.GHOST_ALPHA)
            hit = (key, s)
            self._scaled[i] = hit
        return hit[1]

    def cell_rect(self, x: int, y: int) -> pygame.Rect:
        z, (ox, oy) = self.zoom, self.origin
        return pygame.Rect(ox + x * CHAR_W * z, oy + y * CHAR_H * z, CHAR_W * z, CHAR_H * z)

    def cell_at(self, pos, clamp: bool = False) -> tuple[int, int] | None:
        cs, z, (ox, oy) = self.app.set, self.zoom, self.origin
        x, y = (pos[0] - ox) // (CHAR_W * z), (pos[1] - oy) // (CHAR_H * z)
        if clamp:
            return max(0, min(cs.screen_w - 1, x)), max(0, min(cs.screen_h - 1, y))
        if not self.view.collidepoint(pos) or not (0 <= x < cs.screen_w and 0 <= y < cs.screen_h):
            return None
        return x, y

    # ---- drawing ----

    def draw(self) -> None:
        app, scr, r = self.app, self.app.screen, self.rect
        pygame.draw.rect(scr, UI_BG, r)
        mouse = pygame.mouse.get_pos()
        x = r.x + 8
        for b in self.tabs:                                     # as the right panel's Char Set / Tile Set tabs
            b.rect = pygame.Rect(x, r.y + 6, app.font.size(b.label)[0] + 40, self.TAB_H - 6)
            x = b.rect.right + 4
            on = b.action == app.map_tab
            pygame.draw.rect(scr, PANEL if on else BTN_HOT if b.rect.collidepoint(mouse) else BAR, b.rect,
                             border_top_left_radius=6, border_top_right_radius=6)
            if on:
                pygame.draw.line(scr, ACCENT, (b.rect.x + 4, b.rect.y + 1), (b.rect.right - 5, b.rect.y + 1), 3)
            app.text(b.label, (b.rect.centerx - app.font.size(b.label)[0] // 2, b.rect.y + 6), TEXT if on else DIM)
        body = pygame.Rect(r.x, r.y + self.TAB_H, r.w, r.h - self.TAB_H)
        pygame.draw.rect(scr, PANEL, body)
        self.hint = ""
        if not self.active:
            for k, line in enumerate(("Tile Map Editor: coming in a later version.",
                                      "It will lay out tiles on a map (exported as PyCharMap(WxH).bin).")):
                font = app.font
                app.text(line, (body.centerx - font.size(line)[0] // 2, body.centery - 30 + k * 30),
                         TEXT if k == 0 else DIM)
            self.view = pygame.Rect(0, 0, 0, 0)
            return
        if self.stroke is not None and app.tool == "air":
            self.spray()

        # the Width / Height row
        cs = app.set
        hy = body.y + 8
        x = body.x + 14
        for which, label in (("w", "Width:"), ("h", "Height:")):
            app.text(label, (x, hy + 5), DIM)
            x += app.font.size(label)[0] + 8
            f = pygame.Rect(x, hy, self.FIELD_W, 28)
            self.fields[which] = f
            focused = self.focus == which
            pygame.draw.rect(scr, UI_BG, f, border_radius=4)
            pygame.draw.rect(scr, ACCENT if focused else BTN_HOT if f.collidepoint(mouse) else GRID_LINE, f,
                             2 if focused else 1, border_radius=4)
            inner = f.inflate(-14, -8)
            if focused:
                self.edit.draw(scr, app.font, inner, TEXT, (50, 90, 150),
                               caret=(pygame.time.get_ticks() // 530) % 2 == 0)
            else:
                app.text(self.field_text(which), (inner.x, inner.y), TEXT)
            x = f.right + 20
        app.text(f"{cs.screen_w * cs.screen_h} cells", (x, hy + 7), DIM, app.small)

        self.view = pygame.Rect(body.x + 10, hy + self.HEAD_H, body.w - 20, body.bottom - hy - self.HEAD_H - 10)
        self.place()
        v, z = self.view, self.zoom
        ox, oy = self.origin
        cw, ch = self.content_size()
        surf = self.refresh()
        scr.set_clip(v)
        x0, y0 = max(0, (v.x - ox) // z), max(0, (v.y - oy) // z)
        x1 = min(surf.get_width(), -(-(v.right - ox) // z))
        y1 = min(surf.get_height(), -(-(v.bottom - oy) // z))
        if x1 > x0 and y1 > y0:
            part = surf.subsurface((x0, y0, x1 - x0, y1 - y0))
            scr.blit(pygame.transform.scale(part, ((x1 - x0) * z, (y1 - y0) * z)), (ox + x0 * z, oy + y0 * z))
        cell_w, cell_h = CHAR_W * z, CHAR_H * z
        if self.grid and z >= 2:
            c0, c1 = x0 // CHAR_W, -(-x1 // CHAR_W)
            r0, r1 = y0 // CHAR_H, -(-y1 // CHAR_H)
            top, bottom = max(v.y, oy), min(v.bottom, oy + ch)
            left, right = max(v.x, ox), min(v.right, ox + cw)
            for c in range(max(1, c0), min(cs.screen_w, c1 + 1)):
                gx = ox + c * cell_w
                pygame.draw.line(scr, GRID_LINE, (gx, top), (gx, bottom - 1))
            for rr in range(max(1, r0), min(cs.screen_h, r1 + 1)):
                gy = oy + rr * cell_h
                pygame.draw.line(scr, GRID_LINE, (left, gy), (right - 1, gy))

        # the shape being dragged, else the brush under the mouse
        st = self.stroke
        cell = self.cell_at(mouse)
        if st is not None and st["shape"] is not None:
            a, b = st["shape"]
            for gx, gy in self.shape_cells(a, b):
                scr.blit(self.ghost(self.pattern(st, gx, gy)), self.cell_rect(gx, gy))
            for gx, gy in (a, b):
                pygame.draw.rect(scr, ACCENT, self.cell_rect(gx, gy), 1)
        elif cell is not None and self.panning is None and self.bar_drag is None:
            if app.tool == "air":
                spot = pygame.Rect(0, 0, self.app.editor.air_w * cell_w, self.app.editor.air_h * cell_h)
                spot.center = mouse
                pygame.draw.ellipse(scr, ACCENT, spot, 1)
            elif app.tool in ("draw", "draw2") and st is None:
                bw, bh, chars = self.brush()
                n = 2 if app.tool == "draw2" else 1
                for ty in range(n):
                    for tx in range(n):
                        for k, i in enumerate(chars):
                            gx, gy = cell[0] + tx * bw + k % bw, cell[1] + ty * bh + k // bw
                            if gx < cs.screen_w and gy < cs.screen_h:
                                scr.blit(self.ghost(i), self.cell_rect(gx, gy))
                box = self.cell_rect(*cell)
                box.w, box.h = bw * n * cell_w, bh * n * cell_h
                pygame.draw.rect(scr, ACCENT, box, 1)
            else:
                pygame.draw.rect(scr, ACCENT, self.cell_rect(*cell), 1)
        scr.set_clip(None)
        pygame.draw.rect(scr, GRID_LINE, v.inflate(2, 2), 1)

        # scroll bars, when the screen is bigger than the view
        self.hbar = self.vbar = pygame.Rect(0, 0, 0, 0)
        if cw > v.w:
            self.hbar = pygame.Rect(v.x, v.bottom - self.BAR_W, v.w, self.BAR_W)
            pygame.draw.rect(scr, UI_BG, self.hbar)
            tw = max(24, v.w * v.w // cw)
            tx = v.x + (v.w - tw) * self.sx // max(1, cw - v.w)
            pygame.draw.rect(scr, ACCENT if self.bar_drag == "h" else DIM, (tx, self.hbar.y + 1, tw, 6),
                             border_radius=3)
        if ch > v.h:
            self.vbar = pygame.Rect(v.right - self.BAR_W, v.y, self.BAR_W, v.h)
            pygame.draw.rect(scr, UI_BG, self.vbar)
            th = max(24, v.h * v.h // ch)
            ty = v.y + (v.h - th) * self.sy // max(1, ch - v.h)
            pygame.draw.rect(scr, ACCENT if self.bar_drag == "v" else DIM, (self.vbar.x + 1, ty, 6, th),
                             border_radius=3)

        readout = f"zoom {z}x"
        if cell is not None:
            readout = f"x {cell[0]}  y {cell[1]}  char {cs.screen[cell[1] * cs.screen_w + cell[0]]}    " + readout
        app.text(readout, (body.right - 14 - app.font.size(readout)[0], hy + 5), TEXT if cell else DIM)
        if self.focus is not None:
            self.hint = "Enter / Tab applies the size (the right / bottom are cut or padded with char 0), Esc cancels"
        elif cell is not None:
            name = app.editor.NAMES.get(app.tool, app.tool)
            self.hint = f"{name}: {self.brush_name()}  (right: erase)"

    # ---- painting ----

    def set_cell(self, x: int, y: int, i: int) -> None:
        cs = self.app.set
        if 0 <= x < cs.screen_w and 0 <= y < cs.screen_h:
            k = y * cs.screen_w + x
            if cs.screen[k] != i:
                cs.screen[k] = i
                self.stroke["changed"] = True

    @staticmethod
    def pattern(st: dict, x: int, y: int) -> int:
        """The brush's char for cell (x, y): the brush repeated from the stroke's first cell."""
        bw, bh, chars = st["brush"]
        ox, oy = st["origin"]
        return chars[((y - oy) % bh) * bw + (x - ox) % bw]

    def stamp(self, x: int, y: int) -> None:
        """The whole brush with its top-left at (x, y) (2 x 2 of them for the thick pen)."""
        st = self.stroke
        bw, bh, chars = st["brush"]
        n = 2 if self.app.tool == "draw2" else 1
        for ty in range(n):
            for tx in range(n):
                for k, i in enumerate(chars):
                    self.set_cell(x + tx * bw + k % bw, y + ty * bh + k // bw, i)

    def visit(self, x: int, y: int) -> None:
        """The pen reached cell (x, y): stamp the brush on the stroke's grid of brush-sized steps (once each)."""
        st = self.stroke
        bw, bh, _ = st["brush"]
        if self.app.tool == "draw2":
            bw, bh = bw * 2, bh * 2
        ox, oy = st["origin"]
        spot = (ox + ((x - ox) // bw) * bw, oy + ((y - oy) // bh) * bh)
        if spot not in st["stamped"]:
            st["stamped"].add(spot)
            self.stamp(*spot)

    def spray(self) -> None:
        """While the airbrush is held: a few cells at random inside the spray circle around the mouse."""
        st, cs = self.stroke, self.app.set
        cw, ch = CHAR_W * self.zoom, CHAR_H * self.zoom
        ox, oy = self.origin
        mx, my = pygame.mouse.get_pos()
        cx, cy = (mx - ox) / cw, (my - oy) / ch
        ed = self.app.editor
        rx, ry = ed.air_w / 2, ed.air_h / 2
        for _ in range(max(1, ed.air_w * ed.air_h // 60)):
            a, d = random.uniform(0, 2 * math.pi), math.sqrt(random.random())
            x, y = math.floor(cx + rx * d * math.cos(a)), math.floor(cy + ry * d * math.sin(a))
            if 0 <= x < cs.screen_w and 0 <= y < cs.screen_h:
                self.set_cell(x, y, self.pattern(st, x, y))

    def fill(self, x: int, y: int) -> None:
        """Flood the touching cells (4 ways) that hold the same char as (x, y) with the brush's pattern."""
        cs, st = self.app.set, self.stroke
        w, h, scr = cs.screen_w, cs.screen_h, cs.screen
        target = scr[y * w + x]
        bw, bh, chars = st["brush"]
        if bw * bh == 1 and chars[0] == target:
            return
        area, todo = set(), [(x, y)]
        while todo:
            cx, cy = todo.pop()
            if (cx, cy) in area or not (0 <= cx < w and 0 <= cy < h) or scr[cy * w + cx] != target:
                continue
            area.add((cx, cy))
            todo += [(cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)]
        for cx, cy in area:
            self.set_cell(cx, cy, self.pattern(st, cx, cy))

    def shape_end(self, pos, start: tuple[int, int]) -> tuple[int, int]:
        """The cell a shape being dragged ends at; Shift makes a box shape square (cells are square)."""
        cs = self.app.set
        end = self.cell_at(pos, clamp=True)
        if self.app.tool not in BOXES or not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            return end
        (x0, y0), (x1, y1) = start, end
        sx, sy = (1 if x1 >= x0 else -1), (1 if y1 >= y0 else -1)
        room_x = cs.screen_w - x0 if sx > 0 else x0 + 1
        room_y = cs.screen_h - y0 if sy > 0 else y0 + 1
        side = min(max(abs(x1 - x0), abs(y1 - y0)) + 1, room_x, room_y)
        return x0 + sx * (side - 1), y0 + sy * (side - 1)

    def shape_cells(self, a, b) -> list[tuple[int, int]]:
        tool = self.app.tool
        if tool in ("rect", "rectf"):
            return rect_cells(a, b, tool == "rectf")
        if tool in ("circle", "circlef"):
            return ellipse_cells(a, b, tool == "circlef")
        return line_cells(a, b)

    # ---- actions ----

    def do(self, action: str) -> None:
        """The toolbar's Zoom - / + , Grid and Clear, in the Map Editor."""
        app = self.app
        if not self.active:
            app.status = "Tile Map Editor: coming in a later version"
            return
        if action == "zoom_in":
            self.step_zoom(1)
        elif action == "zoom_out":
            self.step_zoom(-1)
        elif action == "grid":
            self.grid = not self.grid
            app.status = f"Screen grid {'on' if self.grid else 'off'}"
        elif action == "clear":
            app.clear_screen()

    # ---- input ----

    def click(self, pos, button: int) -> None:
        app = self.app
        if button == 1:
            for b in self.tabs:
                if b.rect.collidepoint(pos):
                    app.map_tab = b.action
                    app.status = ("Screen Editor" if b.action == "screen"
                                  else "Tile Map Editor: coming in a later version")
                    return
        if not self.active:
            return
        if button == 1:
            for which, f in self.fields.items():
                if f.collidepoint(pos):
                    if self.focus != which:
                        self.start_edit(which)
                    else:
                        shift = pygame.key.get_mods() & pygame.KMOD_SHIFT
                        self.edit.move(self.edit.index_at(app.font, pos[0] - f.inflate(-14, -8).x), bool(shift))
                    return
            for which, bar in (("h", self.hbar), ("v", self.vbar)):
                if bar.w and bar.inflate(0, 4).collidepoint(pos):
                    self.bar_drag = which
                    self.bar_set(which, pos)
                    return
        if button == 2 and self.view.collidepoint(pos):
            self.panning = pos
            return
        cell = self.cell_at(pos)
        if cell is None or button not in (1, 3) or self.stroke is not None:
            return
        if app.editor.open_fold is not None:                    # painting folds the spray size away
            app.editor.open_fold = None
        bw, bh, chars = self.brush()
        brush = (bw, bh, chars) if button == 1 else (bw, bh, [0] * (bw * bh))
        self.stroke = {"brush": brush, "origin": cell, "stamped": set(), "shape": None, "changed": False,
                       "last": cell}
        if app.tool == "fill":
            self.fill(*cell)
            changed = self.stroke["changed"]
            self.stroke = None
            if changed:
                app.mark()
                app.status = f"Filled with {self.brush_name() if button == 1 else 'char 0'} (Ctrl+Z undoes)"
            return
        if app.tool in SHAPES:
            self.stroke["shape"] = (cell, cell)
            return
        if app.tool == "air":
            self.spray()
            return
        self.visit(*cell)

    def motion(self, e) -> None:
        if self.bar_drag is not None:
            self.bar_set(self.bar_drag, e.pos)
            return
        if self.panning is not None:
            self.sx -= e.pos[0] - self.panning[0]
            self.sy -= e.pos[1] - self.panning[1]
            self.panning = e.pos
            self.place()
            return
        st = self.stroke
        if st is None or self.app.tool == "air":
            return
        if st["shape"] is not None:
            st["shape"] = (st["shape"][0], self.shape_end(e.pos, st["shape"][0]))
            return
        here = self.cell_at(e.pos, clamp=True)
        if self.cell_at(e.pos) is None:
            st["last"] = None
            return
        for x, y in line_cells(st["last"] or here, here):
            self.visit(x, y)
        st["last"] = here

    def release(self, pos, button: int) -> None:
        if self.bar_drag is not None:
            self.bar_drag = None
            return
        if self.panning is not None and button == 2:
            self.panning = None
            return
        st = self.stroke
        if st is None:
            return
        if st["shape"] is not None:
            a = st["shape"][0]
            for x, y in self.shape_cells(a, self.shape_end(pos, a)):
                self.set_cell(x, y, self.pattern(st, x, y))
        self.stroke = None
        if st["changed"]:
            self.app.mark()

    def wheel(self, pos, d: int) -> None:
        if self.active and self.view.collidepoint(pos):
            self.step_zoom(-d, pos)

    def escape(self) -> None:
        st = self.stroke
        if st is not None and st["shape"] is not None:
            self.stroke = None
            self.app.status = f"{self.app.editor.NAMES[self.app.tool].capitalize()} cancelled"

    def set_changed(self) -> None:
        self.focus, self.stroke, self.panning, self.bar_drag = None, None, None, None
        self.at_fit, self.sx, self.sy = True, 0, 0
        self._surf, self._key = None, None
