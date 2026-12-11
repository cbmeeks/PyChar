"""The Map Editor workspace: it takes the editor's place below the toolbar, right of the drawing tools.

Two tabs that work the same way, each on its own grid of cells (model.py), with its own zoom and scroll:

  Screen Editor     paints whole chars on the screen (W x H chars, 40 x 25 by default).  The brush is the current
                    char, or with the right panel on its Tile Set tab, the current tile: its chars go in with the
                    tile's top-left corner at the mouse.  Right button erases (char 0).
  Tile Map Editor   paints tiles on the tile map (W x H tiles, 20 x 12 by default).  The brush is the current tile
                    (picking the tab shows the right panel's Tile Set).  Right button erases (tile 0).
  Hi-Res Bitmap     draws pixels on a 320 x 200 hi-res bitmap, or with the color brush recolors its 8 x 8 cells
  Multicolor Bitmap the same on a 160 x 200 multicolor bitmap (4 x 8 cells, three colors each plus the background)
                    (hires.py: a bitmap board's cells are pixels, so the tools below work the same way on it).

  pen / thick pen   stamps the brush (thick: 2 x 2 brushes); dragging stamps it again every full brush width /
                    height from where the stroke started, so tiles sit edge to edge
  airbrush          scatters cells around the mouse while held
  line, rectangles, circles, fill
                    every cell they cover gets the brush's value at that cell's offset from where the shape started
                    (a tile's chars on the screen are repeated as a pattern); fill floods the touching cells holding
                    the same value

Width / Height at the top resize the grid (Enter, Tab or a click elsewhere applies, Esc reverts): the right / bottom
are cut, or padded with 0.  One undo step.

The mouse wheel zooms around the mouse (from 1x up; it starts at, and follows, the largest zoom that fits until zoomed
away from it); middle drag pans, the bars on the right / bottom drag too.  The toolbar's Grid shows a line at every
cell edge (a char on the screen, a tile on the tile map) once cells are 16 screen pixels or more.

Animations: the film strip under the tools opens the list of the tab's animations (char animations on the screen,
tile animations on the tile map); picking one paints with it, one cell each (picking a char / tile in the right
panel, or the same animation again, goes back to painting with that).  An animated cell holds the animation's first
frame plus a link to it (model.py).  Play / Stop at the top play every animated cell at the project's playback
settings (the Anim Set's clock, timer and Ping-Pong); stopped, they show their first frames, marked in a corner.

The screen is drawn from a 1:1 picture of the whole screen, rebuilt when the chars or colors change and patched cell
by cell when only cells changed (painting, undo).  The tile map (which can be far bigger in pixels) draws only the
cells in view, from each tile's picture scaled once per frame.
"""
from __future__ import annotations

import math
import random

import pygame

from .. import constants
from ..constants import ACCENT, ATTR_GREEN, BAR, BTN_HOT, CHAR_H, CHAR_W, DIM, GRID_LINE, PANEL, TEXT, UI_BG
from ..icons import icon
from ..model import frame_seconds, play_order, valid_screen_size
from ..widgets import Button, TextEdit
from .base import Panel
from .editor_panel import ellipse_cells, line_cells, rect_cells

SHAPES = ("line", "rect", "rectf", "circle", "circlef")
BOXES = ("rect", "rectf", "circle", "circlef")
CHUNK = 256                     # cells compared at once when looking for the ones that changed
MAX_ZOOM = 24                   # at least this far in (more when the grid fits bigger)
GHOST_ALPHA = 170
GRID_MIN = 16                   # the grid shows when a cell is at least this many screen pixels
ATTR_MIN = 12                   # attribute digits show when a char is at least this many screen pixels wide
LIST_ROW, LIST_W, LIST_ROWS = 40, 300, 8    # the animation list: row height, width, rows shown at once


class Board:
    """One tab's grid of cells, and how it is shown: zoom, scroll and the pictures."""
    name = ""                   # for the status: "Screen", "Tile map"
    unit = ""                   # what a cell holds: "char", "tile" (also the kind of animation it plays)
    which = ""                  # its grid in the model: "screen", "tilemap"
    grid_step = (1, 1)          # the grid's lines: every this many cells across, down
    bitmap = False              # a bitmap tab (hires.py): pixels, a fixed size, no animations
    max_zoom_floor = MAX_ZOOM   # zooming in goes at least this far

    def __init__(self, panel: MapPanel):
        self.panel = panel
        self.app = panel.app
        self.zoom, self.fit_zoom, self.max_zoom = 1, 1, MAX_ZOOM
        self.at_fit = True                      # follow the largest zoom that fits (until zoomed away from it)
        self.sx = self.sy = 0                   # scrolled, in screen pixels (when the grid is bigger than the view)
        self.origin = (0, 0)                    # where cell (0, 0) is on screen
        self._ghosts: dict[int, tuple[tuple, pygame.Surface]] = {}

    # the model's grid
    @property
    def w(self) -> int: ...
    @property
    def h(self) -> int: ...
    @property
    def cells(self) -> bytearray: ...
    @property
    def cell_px(self) -> tuple[int, int]:      # a cell's size at 1:1
        ...
    def image(self, i: int) -> pygame.Surface | None: ...     # what value i shows at 1:1 (None: nothing)
    def own_brush(self) -> tuple[int, int, list[int]]: ...    # (w, h, values): the current char / tile
    def own_brush_name(self) -> str: ...
    def resize(self, w: int, h: int) -> None: ...
    def clear(self) -> None: ...
    def draw_cells(self, scr: pygame.Surface, v: pygame.Rect) -> None: ...

    @property
    def empty_note(self) -> str:
        """Why nothing can be painted, or "" when it can."""
        return ""

    @property
    def links(self) -> bytearray:
        return self.app.set.grid(self.which)[1]

    def anim_brush(self):
        """(index, animation) painted with on this tab, or None."""
        k = self.app.map_anim.get(self.which)
        anims = self.app.set.anims
        if k is None or k >= len(anims) or anims[k].kind != self.unit:
            return None
        return k, anims[k]

    def brush(self) -> tuple[int, int, list[int], list[int]]:
        """(w, h, values, links): an animation (one cell: its first frame, linked to it), else the current char /
        tile (static cells)."""
        hit = self.anim_brush()
        if hit is not None:
            k, a = hit
            return 1, 1, [a.frames[0] if a.frames else 0], [k + 1]
        w, h, values = self.own_brush()
        return w, h, values, [0] * len(values)

    def brush_name(self) -> str:
        hit = self.anim_brush()
        return f'animation "{hit[1].name}"' if hit is not None else self.own_brush_name()

    def reset(self) -> None:
        self.at_fit, self.sx, self.sy = True, 0, 0
        self._ghosts.clear()

    def ghost(self, i: int) -> pygame.Surface | None:
        """Value i at the zoom, see-through: the brush under the mouse and the shape being dragged."""
        pic = self.image(i)
        if pic is None:
            return None
        cw, ch = self.cell_px
        key = (id(pic), self.zoom, cw, ch)
        hit = self._ghosts.get(i)
        if hit is None or hit[0] != key:
            s = pygame.transform.scale(pic, (cw * self.zoom, ch * self.zoom))
            s.set_alpha(GHOST_ALPHA)
            hit = (key, s)
            self._ghosts[i] = hit
        return hit[1]


class ScreenBoard(Board):
    name, unit, which = "Screen", "char", "screen"

    def __init__(self, panel):
        super().__init__(panel)
        self._surf: pygame.Surface | None = None    # the whole screen at 1:1
        self._key = None
        self._cells = b""

    w = property(lambda self: self.app.set.screen_w)
    h = property(lambda self: self.app.set.screen_h)
    cells = property(lambda self: self.app.set.screen)
    cell_px = property(lambda self: (CHAR_W, CHAR_H))

    def image(self, i: int) -> pygame.Surface | None:
        return self.app.thumb(i) if i < len(self.app.set.chars) else None

    def own_brush(self) -> tuple[int, int, list[int]]:
        """The current char, or (Tile Set tab, with tiles) the current tile's chars."""
        app, cs = self.app, self.app.set
        if app.view == "tiles" and cs.tiles:
            return cs.tile_w, cs.tile_h, list(cs.tiles[app.tile].chars)
        return 1, 1, [app.cur]

    def own_brush_name(self) -> str:
        app, cs = self.app, self.app.set
        return f"tile {app.tile} ({cs.tile_w}x{cs.tile_h})" if app.view == "tiles" and cs.tiles else f"char {app.cur}"

    def resize(self, w: int, h: int) -> None:
        self.app.resize_screen(w, h)

    def clear(self) -> None:
        self.app.clear_screen()

    def reset(self) -> None:
        super().reset()
        self._surf, self._key = None, None

    def refresh(self) -> pygame.Surface:
        """The 1:1 picture of the screen: rebuilt when the chars or colors changed, else only the changed cells
        drawn again."""
        app, cs = self.app, self.app.set
        key = (cs.char_bytes(), tuple(cs.char_color(i, app.ctx_tile) for i in range(len(cs.chars))), cs.bg,
               app.pal_gen, cs.mc1, cs.mc2, cs.screen_w, cs.screen_h)
        cells = cs.shown_cells("screen", self.panel.step)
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
        pic = self.image(i)
        if pic is not None:
            self._surf.blit(pic, (x, y))
        else:
            self._surf.fill(constants.C64[cs.bg], (x, y, CHAR_W, CHAR_H))

    def draw_cells(self, scr: pygame.Surface, v: pygame.Rect) -> None:
        z, (ox, oy) = self.zoom, self.origin
        surf = self.refresh()
        x0, y0 = max(0, (v.x - ox) // z), max(0, (v.y - oy) // z)
        x1 = min(surf.get_width(), -(-(v.right - ox) // z))
        y1 = min(surf.get_height(), -(-(v.bottom - oy) // z))
        if x1 > x0 and y1 > y0:
            part = surf.subsurface((x0, y0, x1 - x0, y1 - y0))
            scr.blit(pygame.transform.scale(part, ((x1 - x0) * z, (y1 - y0) * z)), (ox + x0 * z, oy + y0 * z))


class TileMapBoard(Board):
    name, unit, which = "Tile map", "tile", "tilemap"

    w = property(lambda self: self.app.set.map_w)
    h = property(lambda self: self.app.set.map_h)
    cells = property(lambda self: self.app.set.tilemap)
    cell_px = property(lambda self: (self.app.set.tile_w * CHAR_W, self.app.set.tile_h * CHAR_H))

    @property
    def empty_note(self) -> str:
        return "" if self.app.set.tiles else "No tiles yet: Add in the Tile Set panel (right) creates one."

    def image(self, i: int) -> pygame.Surface | None:
        return self.app.tile_image(i) if i < len(self.app.set.tiles) else None

    def own_brush(self) -> tuple[int, int, list[int]]:
        return 1, 1, [self.app.tile]

    def own_brush_name(self) -> str:
        return f"tile {self.app.tile}"

    def resize(self, w: int, h: int) -> None:
        self.app.resize_map(w, h)

    def clear(self) -> None:
        self.app.clear_map()

    def draw_cells(self, scr: pygame.Surface, v: pygame.Rect) -> None:
        """Only the cells in view, each tile's picture scaled once for the frame."""
        cs, z, (ox, oy) = self.app.set, self.zoom, self.origin
        cw, ch = self.cell_px
        sw, sh = cw * z, ch * z
        c0, r0 = max(0, (v.x - ox) // sw), max(0, (v.y - oy) // sh)
        c1, r1 = min(self.w, -(-(v.right - ox) // sw)), min(self.h, -(-(v.bottom - oy) // sh))
        pics: dict[int, pygame.Surface | None] = {}
        cells, w = cs.shown_cells("tilemap", self.panel.step), self.w
        for r in range(r0, r1):
            for c in range(c0, c1):
                t = cells[r * w + c]
                pic = pics.get(t, False)
                if pic is False:
                    one = self.image(t)
                    pic = pics[t] = None if one is None else pygame.transform.scale(one, (sw, sh))
                if pic is not None:
                    scr.blit(pic, (ox + c * sw, oy + r * sh))


class MapPanel(Panel):
    TAB_H = 36
    HEAD_H = 42                 # the Width / Height row
    TABS = (("Screen Editor", "screen"), ("Tile Map Editor", "tilemap"), ("Hi-Res Bitmap", "hires"),
            ("Multicolor Bitmap", "mc"))
    FIELD_W = 70
    BAR_W = 8                   # the scroll bars

    def __init__(self, app):
        super().__init__(app)
        self.tabs = [Button(label, tab) for label, tab in self.TABS]
        from .hires import HiResBoard, MCBoard     # (they build on Board, here)
        self.boards = {"screen": ScreenBoard(self), "tilemap": TileMapBoard(self), "hires": HiResBoard(self),
                       "mc": MCBoard(self)}
        self.ghosted: set[tuple[int, int]] = set()  # ghost spots drawn this frame (a cell is drawn once)
        self.grid = True
        self.view = pygame.Rect(0, 0, 0, 0)     # where the grid is shown
        self.panning: tuple[int, int] | None = None
        self.bar_drag: str | None = None        # "h" / "v": a scroll bar being dragged
        self.hbar = self.vbar = pygame.Rect(0, 0, 0, 0)
        self.fields = {"w": pygame.Rect(0, 0, 0, 0), "h": pygame.Rect(0, 0, 0, 0)}
        self.focus: str | None = None           # the size field being typed in
        self.edit = TextEdit()
        self.stroke: dict | None = None         # the stroke while a button is held
        self.playing = False                    # Play: the animated cells run (both tabs)
        self.play_start = 0                     # pygame ticks when Play was pressed
        self.play_buttons = [Button("Play the animated cells (the Anim Set's speed)", "play"),
                             Button("Stop: back to the first frames", "stop")]
        self.show_attrs = False                 # Attributes: each char's attribute over the map (both tabs)
        self.attr_button = Button("Attributes: show each char's attribute in hex (0 is not shown)", "attrs")
        self.import_button = Button("Import Image: convert a picture (PNG) to the multicolor bitmap", "importimg")
        self.prg_button = Button("Export PRG: a C64 program that shows the multicolor bitmap (LOAD, RUN; "
                                 "a key goes back to BASIC)", "exportprg")
        from .mc_import import McImportWindow
        self.import_window = McImportWindow(self)
        self.attr_fonts: dict[int, pygame.font.Font] = {}
        self.attr_digits: dict[tuple[int, int], tuple[pygame.Surface, pygame.Surface]] = {}
        self.list_scroll = 0                    # the animation list (the film strip's window)
        self.list_rows: list[tuple[pygame.Rect, int]] = []
        self.list_rect = pygame.Rect(0, 0, 0, 0)

    # ---- state ----

    @property
    def b(self) -> Board:
        """The tab shown."""
        return self.boards[self.app.map_tab]

    @property
    def zoom(self) -> int:
        return self.b.zoom

    @property
    def max_zoom(self) -> int:
        return self.b.max_zoom

    @property
    def paintable(self) -> bool:
        return not self.b.empty_note

    @property
    def step(self) -> int | None:
        """How many animation frames have gone by since Play (None: stopped, the first frames show)."""
        if not self.playing or self.app.workspace != "map":
            return None
        cs = self.app.set
        return int((pygame.time.get_ticks() - self.play_start) / 1000 / frame_seconds(cs.clock, cs.delay))

    def play(self) -> None:
        cs = self.app.set
        if not self.playing:
            self.playing, self.play_start = True, pygame.time.get_ticks()
        n = len(cs.linked_cells(self.b.which))
        fps = 1 / frame_seconds(cs.clock, cs.delay)
        self.app.status = (f"Playing {n} animated cell{'s' * (n != 1)} at {fps:.3g} fps"
                           + ("  (Ping-Pong)" if cs.pingpong else "") + "  (speed: the Anim Set's clock / timer)"
                           if n else f"Playing: no animated cells on the {self.b.name.lower()} yet (the film strip "
                                     f"under the tools paints with an animation)")

    def stop(self) -> None:
        self.playing = False
        self.app.status = "Stopped: the animated cells show their first frames"

    def set_tab(self, tab: str) -> None:
        app = self.app
        if tab == app.map_tab:
            return
        self.apply()
        self.escape()
        app.map_tab = tab
        if app.editor.open_fold == "anim":
            app.editor.open_fold = None
        app.editor.layout_strip()
        if tab == "hires":
            app.hires_pen()
            app.status = ("Hi-Res Bitmap: pen 2 (cell color) draws pixels, pen 1 / right button clears them; the color "
                          "brush (under the film strip) recolors whole cells instead")
        elif tab == "mc":
            app.status = ("Multicolor Bitmap: pens 2-4 draw bit pairs 11 / 01 / 10 in their colors (each cell takes "
                          "them), pen 1 / right button the background; the color brush recolors cells instead")
        elif tab == "tilemap":
            app.set_view("tiles")                   # the brush is the current tile
            app.status = ("Tile Map Editor: paint with the current tile (pick it in the Tile Set panel), right "
                          "button erases (tile 0)")
        else:
            app.status = ("Screen Editor: paint with the current char (on the Tile Set tab: the current tile), right "
                          "button erases (char 0)")

    # ---- the size fields ----

    def field_text(self, which: str) -> str:
        return str(self.b.w if which == "w" else self.b.h)

    def start_edit(self, which: str) -> None:
        self.focus = which
        self.edit = TextEdit(self.field_text(which), select_all=True, limit=6)

    def apply(self) -> None:
        """The typed size, if it is a good one (else the field goes back); the field loses the focus."""
        which, self.focus = self.focus, None
        if which is None:
            return
        b = self.b
        text = self.edit.text.strip()
        if text == self.field_text(which):
            return
        try:
            v = int(text)
        except ValueError:
            v = -1
        w, h = (v, b.h) if which == "w" else (b.w, v)
        if not valid_screen_size(w, h):
            name = "Width" if which == "w" else "Height"
            self.app.warn(f"{name} not changed: each side is 1-{constants.MAX_SCREEN_SIDE} {b.unit}s, and W x H at "
                          f"most {constants.MAX_SCREEN_CELLS} cells")
            return
        b.resize(w, h)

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
        b = self.b
        cw, ch = b.cell_px
        return b.w * cw * b.zoom, b.h * ch * b.zoom

    def place(self) -> None:
        """The zoom that fits, the scroll clamped, and where cell (0, 0) is."""
        b, v = self.b, self.view
        cw, ch = b.cell_px
        pw, ph = b.w * cw, b.h * ch
        b.fit_zoom = max(1, min(v.w // pw, v.h // ph)) if v.w > 0 and v.h > 0 else 1
        b.max_zoom = max(b.fit_zoom, b.max_zoom_floor)
        if b.at_fit:
            b.zoom = b.fit_zoom
        b.zoom = max(1, min(b.max_zoom, b.zoom))
        tw, th = self.content_size()
        b.sx = max(0, min(b.sx, tw - v.w)) if tw > v.w else 0
        b.sy = max(0, min(b.sy, th - v.h)) if th > v.h else 0
        ox = v.x - b.sx if tw > v.w else v.x + (v.w - tw) // 2
        oy = v.y - b.sy if th > v.h else v.y + (v.h - th) // 2
        b.origin = (ox, oy)

    def step_zoom(self, d: int, pos=None) -> None:
        """Zoom d steps in (d > 0) or out, keeping the point under pos (default: the view's middle) in place."""
        b = self.b
        old = b.zoom
        z = max(1, min(b.max_zoom, old + d))
        if z == old:
            return
        if pos is None or not self.view.collidepoint(pos):
            pos = self.view.center
        ox, oy = b.origin
        ux, uy = (pos[0] - ox) / old, (pos[1] - oy) / old       # in C64 pixels
        b.zoom = z
        b.at_fit = z == b.fit_zoom
        b.sx = round(ux * z - (pos[0] - self.view.x))
        b.sy = round(uy * z - (pos[1] - self.view.y))
        self.place()
        self.app.status = f"{b.name} zoom {z}x" + ("  (fits the view)" if b.at_fit else "")

    def bar_set(self, which: str, pos) -> None:
        tw, th = self.content_size()
        b, v = self.b, self.view
        if which == "h":
            b.sx = int((pos[0] - v.x) / max(1, v.w) * tw - v.w / 2)
        else:
            b.sy = int((pos[1] - v.y) / max(1, v.h) * th - v.h / 2)
        self.place()

    # ---- cells on screen ----

    def cell_rect(self, x: int, y: int) -> pygame.Rect:
        b = self.b
        z, (ox, oy), (cw, ch) = b.zoom, b.origin, b.cell_px
        return pygame.Rect(ox + x * cw * z, oy + y * ch * z, cw * z, ch * z)

    def cell_at(self, pos, clamp: bool = False) -> tuple[int, int] | None:
        b = self.b
        z, (ox, oy), (cw, ch) = b.zoom, b.origin, b.cell_px
        x, y = (pos[0] - ox) // (cw * z), (pos[1] - oy) // (ch * z)
        if clamp:
            return max(0, min(b.w - 1, x)), max(0, min(b.h - 1, y))
        if not self.view.collidepoint(pos) or not (0 <= x < b.w and 0 <= y < b.h):
            return None
        return x, y

    # ---- drawing ----

    def draw(self) -> None:
        app, scr, r = self.app, self.app.screen, self.rect
        pygame.draw.rect(scr, UI_BG, r)
        mouse = pygame.mouse.get_pos()
        x = r.x + 8
        for t in self.tabs:                                     # as the right panel's Char Set / Tile Set tabs
            t.rect = pygame.Rect(x, r.y + 6, app.font.size(t.label)[0] + 40, self.TAB_H - 6)
            x = t.rect.right + 4
            on = t.action == app.map_tab
            pygame.draw.rect(scr, PANEL if on else BTN_HOT if t.rect.collidepoint(mouse) else BAR, t.rect,
                             border_top_left_radius=6, border_top_right_radius=6)
            if on:
                pygame.draw.line(scr, ACCENT, (t.rect.x + 4, t.rect.y + 1), (t.rect.right - 5, t.rect.y + 1), 3)
            app.text(t.label, (t.rect.centerx - app.font.size(t.label)[0] // 2, t.rect.y + 6), TEXT if on else DIM)
        body = pygame.Rect(r.x, r.y + self.TAB_H, r.w, r.h - self.TAB_H)
        pygame.draw.rect(scr, PANEL, body)
        self.hint = ""
        b = self.b
        if self.stroke is not None and app.tool == "air":
            self.spray()

        # the Width / Height row
        hy = body.y + 8
        x = body.x + 14
        hires = b.bitmap                                        # a bitmap tab (hi-res or multicolor)
        for which, label in (() if hires else (("w", "Width:"), ("h", "Height:"))):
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
        if hires:                                               # a fixed size: no fields, nothing to play
            self.fields = {"w": pygame.Rect(0, 0, 0, 0), "h": pygame.Rect(0, 0, 0, 0)}
            x += 12
            size_name, cells_txt, size_txt = b.header
            app.text(size_name, (x - 12, hy + 5), TEXT)
            x += app.font.size(size_name)[0] + 8
        else:
            cells_txt = f"{b.unit}s,  {b.w * b.h} cells"
        app.text(cells_txt, (x - 12, hy + 7), DIM, app.small)
        sep_x = x - 12 + app.small.size(cells_txt)[0] + 12
        pygame.draw.line(scr, GRID_LINE, (sep_x, hy + 4), (sep_x, hy + 24))
        if not hires:
            size = b.w * b.h                                    # one byte a cell, as exported
            size_txt = f"{size} bytes (${size:04X})"
        app.text(size_txt, (sep_x + 12, hy + 7), DIM, app.small)
        zl = f"zoom {b.zoom}x"
        zx = body.right - 14 - app.font.size(zl)[0]
        app.text(zl, (zx, hy + 5), DIM if not self.paintable else TEXT)
        sep2 = zx - 12
        bx = sep2 - 12
        self.import_button.rect = self.prg_button.rect = pygame.Rect(0, 0, 0, 0)
        if hires:
            for pb in self.play_buttons + [self.attr_button]:
                pb.rect = pygame.Rect(0, 0, 0, 0)
            if app.map_tab == "mc":                                 # | Import Image | zoom
                pygame.draw.line(scr, GRID_LINE, (sep2, hy + 2), (sep2, hy + 26))
                ib = self.import_button
                ib.rect = pygame.Rect(bx - 34, hy - 1, 34, 30)
                open_ = self.app.popup is not None and self.app.popup.get("owner") is self.import_window
                pygame.draw.rect(scr, ACCENT if open_ else BTN_HOT if ib.rect.collidepoint(mouse) else BAR, ib.rect,
                                 border_radius=5)
                mark = pygame.transform.smoothscale(icon("importimg", open_), (20, 20))
                scr.blit(mark, mark.get_rect(center=ib.rect.center))
                pb = self.prg_button                                # | Export PRG  Import Image | zoom
                pb.rect = pygame.Rect(ib.rect.x - 4 - 34, hy - 1, 34, 30)
                pygame.draw.rect(scr, BTN_HOT if pb.rect.collidepoint(mouse) else BAR, pb.rect, border_radius=5)
                mark = pygame.transform.smoothscale(icon("exportprg"), (20, 20))
                scr.blit(mark, mark.get_rect(center=pb.rect.center))
                sep5 = pb.rect.x - 12
                pygame.draw.line(scr, GRID_LINE, (sep5, hy + 2), (sep5, hy + 26))
        else:
            pygame.draw.line(scr, GRID_LINE, (sep2, hy + 2), (sep2, hy + 26))
            for pb in reversed(self.play_buttons):
                bx -= 34
                pb.rect = pygame.Rect(bx, hy - 1, 34, 30)
                bx -= 4
            sep3 = bx - 8                                           # | Attributes | Play Stop | zoom
            pygame.draw.line(scr, GRID_LINE, (sep3, hy + 2), (sep3, hy + 26))
            self.attr_button.rect = pygame.Rect(sep3 - 12 - 34, hy - 1, 34, 30)
            sep4 = self.attr_button.rect.x - 12
            pygame.draw.line(scr, GRID_LINE, (sep4, hy + 2), (sep4, hy + 26))
            for pb in self.play_buttons + [self.attr_button]:
                active = (pb.action == "play" and self.playing) or (pb.action == "attrs" and self.show_attrs)
                pygame.draw.rect(scr, ACCENT if active else BTN_HOT if pb.rect.collidepoint(mouse) else BAR, pb.rect,
                                 border_radius=5)
                mark = pygame.transform.smoothscale(icon(pb.action, active), (20, 20))
                scr.blit(mark, mark.get_rect(center=pb.rect.center))
        hover_play = next((pb for pb in self.play_buttons + [self.attr_button, self.import_button,
                                                                 self.prg_button]
                           if pb.rect.collidepoint(mouse)), None)

        self.view = pygame.Rect(body.x + 10, hy + self.HEAD_H, body.w - 20, body.bottom - hy - self.HEAD_H - 10)
        v = self.view
        note = b.empty_note
        if note:                                                # nothing to paint with
            pygame.draw.rect(scr, GRID_LINE, v.inflate(2, 2), 1)
            app.text(note, (v.centerx - app.font.size(note)[0] // 2, v.centery - 10), TEXT)
            self.hbar = self.vbar = pygame.Rect(0, 0, 0, 0)
            if hover_play is not None:
                self.hint = hover_play.label
            return
        self.place()
        z = b.zoom
        ox, oy = b.origin
        tw, th = self.content_size()
        cw, ch = b.cell_px
        sw, sh = cw * z, ch * z
        scr.set_clip(v)
        pygame.draw.rect(scr, constants.C64[app.set.bg], (ox, oy, tw, th))
        b.draw_cells(scr, v)
        gsx, gsy = b.grid_step
        gw, gh = sw * gsx, sh * gsy
        if self.grid and min(gw, gh) >= GRID_MIN:
            top, bottom = max(v.y, oy), min(v.bottom, oy + th)
            left, right = max(v.x, ox), min(v.right, ox + tw)
            for c in range(max(1, (left - ox) // gw), min(-(-b.w // gsx), (right - ox) // gw + 1)):
                gx = ox + c * gw
                pygame.draw.line(scr, GRID_LINE, (gx, top), (gx, bottom - 1))
            for rr in range(max(1, (top - oy) // gh), min(-(-b.h // gsy), (bottom - oy) // gh + 1)):
                gy = oy + rr * gh
                pygame.draw.line(scr, GRID_LINE, (left, gy), (right - 1, gy))

        if self.step is None and min(sw, sh) >= GRID_MIN and not hires:     # stopped: mark the animated cells
            linked = app.set.linked_cells(b.which)
            if linked:
                c0, r0 = max(0, (v.x - ox) // sw), max(0, (v.y - oy) // sh)
                c1, r1 = min(b.w, -(-(v.right - ox) // sw)), min(b.h, -(-(v.bottom - oy) // sh))
                k = max(4, min(sw, sh) // 4)
                for cell_k in linked:
                    cx, cy = cell_k % b.w, cell_k // b.w
                    if c0 <= cx < c1 and r0 <= cy < r1:
                        x1, y1 = ox + (cx + 1) * sw - 1, oy + cy * sh
                        pygame.draw.polygon(scr, ACCENT, [(x1 - k, y1), (x1, y1), (x1, y1 + k)])

        if self.show_attrs and not hires:
            self.draw_attrs(v, sw, sh)

        # the shape being dragged, else the brush under the mouse
        self.ghosted.clear()
        st = self.stroke
        cell = self.cell_at(mouse)
        if st is not None and st["shape"] is not None:
            a, e = st["shape"]
            for gx, gy in self.shape_cells(a, e):
                self.blit_ghost(self.pattern(st, gx, gy)[0], gx, gy)
            for gx, gy in (a, e):
                pygame.draw.rect(scr, ACCENT, self.cell_rect(gx, gy), 1)
        elif cell is not None and self.panning is None and self.bar_drag is None:
            if app.tool == "air":
                spot = pygame.Rect(0, 0, app.editor.air_w * sw, app.editor.air_h * sh)
                spot.center = mouse
                pygame.draw.ellipse(scr, ACCENT, spot, 1)
            elif app.tool in ("draw", "draw2") and st is None:
                bw, bh, values, links = b.brush()
                anim = b.anim_brush()
                if anim is not None and anim[1].frames and self.step is not None:   # an animation: its frame now
                    order = play_order(anim[1], app.set.pingpong)
                    values = [order[self.step % len(order)]]
                n = 2 if app.tool == "draw2" else 1
                for ty in range(n):
                    for tx in range(n):
                        for k, i in enumerate(values):
                            gx, gy = cell[0] + tx * bw + k % bw, cell[1] + ty * bh + k // bw
                            if gx < b.w and gy < b.h:
                                self.blit_ghost(i, gx, gy)
                box = self.cell_rect(*cell)
                box.w, box.h = bw * n * sw, bh * n * sh
                pygame.draw.rect(scr, ACCENT, box, 1)
            else:
                pygame.draw.rect(scr, ACCENT, self.cell_rect(*cell), 1)
        scr.set_clip(None)
        pygame.draw.rect(scr, GRID_LINE, v.inflate(2, 2), 1)

        # scroll bars, when the grid is bigger than the view
        self.hbar = self.vbar = pygame.Rect(0, 0, 0, 0)
        if tw > v.w:
            self.hbar = pygame.Rect(v.x, v.bottom - self.BAR_W, v.w, self.BAR_W)
            pygame.draw.rect(scr, UI_BG, self.hbar)
            thumb = max(24, v.w * v.w // tw)
            tx = v.x + (v.w - thumb) * b.sx // max(1, tw - v.w)
            pygame.draw.rect(scr, ACCENT if self.bar_drag == "h" else DIM, (tx, self.hbar.y + 1, thumb, 6),
                             border_radius=3)
        if th > v.h:
            self.vbar = pygame.Rect(v.right - self.BAR_W, v.y, self.BAR_W, v.h)
            pygame.draw.rect(scr, UI_BG, self.vbar)
            thumb = max(24, v.h * v.h // th)
            ty = v.y + (v.h - thumb) * b.sy // max(1, th - v.h)
            pygame.draw.rect(scr, ACCENT if self.bar_drag == "v" else DIM, (self.vbar.x + 1, ty, 6, thumb),
                             border_radius=3)

        if hover_play is not None:
            self.hint = hover_play.label
        elif self.focus is not None:
            self.hint = f"Enter / Tab applies the size (the right / bottom are cut or padded with {b.unit} 0), Esc cancels"
        elif cell is not None:
            name = app.editor.NAMES.get(app.tool, app.tool)
            k = cell[1] * b.w + cell[0]
            if b.bitmap:
                self.hint = f"{b.readout(*cell)}    {name}: {b.brush_name()}  (right: " + (
                    "pick up the cell's color)" if app.hires_color_mode else "background)")
                return
            here = f"x {cell[0]}  y {cell[1]}  {b.unit} {b.cells[k]}"
            link = b.links[k]
            if link and link <= len(app.set.anims):
                here += f' (animation "{app.set.anims[link - 1].name}")'
            if self.show_attrs:
                here += f"  {self.attr_at(mouse, cell)}"
            self.hint = f"{here}    {name}: {b.brush_name()}  (right: erase)"

    # ---- attributes ----

    def char_box(self, sw: int, sh: int) -> tuple[int, int, int, int]:
        """(chars across, chars down, char width, char height) of one map cell on screen."""
        cs = self.app.set
        across, down = (cs.tile_w, cs.tile_h) if self.b.which == "tilemap" else (1, 1)
        return across, down, sw // across, sh // down

    def cell_chars(self, value: int) -> list[int]:
        """The chars a cell value shows: itself on the screen, the tile's chars on the tile map."""
        cs = self.app.set
        if self.b.which != "tilemap":
            return [value]
        return cs.tiles[value].chars if value < len(cs.tiles) else []

    def attr_digit(self, a: int, px: int) -> tuple[pygame.Surface, pygame.Surface]:
        """Attribute a's hex digit at font size px: (green text, its dark shadow), cached."""
        key = (a, px)
        got = self.attr_digits.get(key)
        if got is None:
            font = self.attr_fonts.get(px)
            if font is None:
                font = self.attr_fonts[px] = pygame.font.SysFont("dejavusans,sans", px, bold=True)
            got = self.attr_digits[key] = (font.render(f"{a:X}", True, ATTR_GREEN), font.render(f"{a:X}", True, (0, 0, 0)))
        return got

    def draw_attrs(self, v: pygame.Rect, sw: int, sh: int) -> None:
        """Each char's nonzero attribute as a green hex digit in its middle (the chars on display: an
        animated cell shows its current frame's).  Nothing when the chars are too small on screen."""
        app, b, scr = self.app, self.b, self.app.screen
        across, down, cw, ch = self.char_box(sw, sh)
        if cw < ATTR_MIN:
            return
        chars = app.set.chars
        if not any(c.attr for c in chars):
            return
        px = max(10, min(24, int(min(cw, ch) * 0.62)))
        ox, oy = b.origin
        shown = app.set.shown_cells(b.which, self.step)
        c0, r0 = max(0, (v.x - ox) // sw), max(0, (v.y - oy) // sh)
        c1, r1 = min(b.w, -(-(v.right - ox) // sw)), min(b.h, -(-(v.bottom - oy) // sh))
        for cy in range(r0, r1):
            for cx in range(c0, c1):
                for k, i in enumerate(self.cell_chars(shown[cy * b.w + cx])):
                    a = chars[i].attr if i < len(chars) else 0
                    if not a:
                        continue
                    text, shadow = self.attr_digit(a, px)
                    x = ox + cx * sw + (k % across) * cw + (cw - text.get_width()) // 2
                    y = oy + cy * sh + (k // across) * ch + (ch - text.get_height()) // 2
                    scr.blit(shadow, (x + 1, y + 1))
                    scr.blit(text, (x, y))

    def attr_at(self, mouse, cell: tuple[int, int]) -> str:
        """The status bar's note on the attribute under the mouse."""
        b = self.b
        z = b.zoom
        across, down, cw, ch = self.char_box(b.cell_px[0] * z, b.cell_px[1] * z)
        if cw < ATTR_MIN:
            return "(zoom in to see the attributes)"
        value = self.app.set.shown_cells(b.which, self.step)[cell[1] * b.w + cell[0]]
        ox, oy = b.origin
        lx = min(across - 1, (mouse[0] - ox - cell[0] * b.cell_px[0] * z) // cw)
        ly = min(down - 1, (mouse[1] - oy - cell[1] * b.cell_px[1] * z) // ch)
        cs_chars = self.cell_chars(value)
        k = ly * across + lx
        i = cs_chars[k] if 0 <= k < len(cs_chars) else 0
        a = self.app.set.chars[i].attr if i < len(self.app.set.chars) else 0
        return f"attr {a:X}" + (f" (char {i})" if self.b.which == "tilemap" else "")

    def blit_ghost(self, i: int, x: int, y: int) -> None:
        b = self.b
        spot = getattr(b, "ghost_spot", None)
        if spot is not None:                                    # the bitmap: a pixel, or the whole cell
            x, y, n = spot(x, y)
            if (x, y) in self.ghosted:
                return
            self.ghosted.add((x, y))
        g = b.ghost(i)
        r = self.cell_rect(x, y)
        if g is not None:
            self.app.screen.blit(g, r)
        else:                                                   # nothing to show (tile / char 0 past the end)
            pygame.draw.rect(self.app.screen, GRID_LINE, r, 1)

    # ---- painting ----

    def set_cell(self, x: int, y: int, vl: tuple[int, int]) -> None:
        """Cell (x, y) gets value and link vl."""
        b = self.b
        put = getattr(b, "put", None)
        if put is not None:                                     # the bitmap: a pixel, or its cell's color
            if put(x, y, vl[0]):
                self.stroke["changed"] = True
            return
        if 0 <= x < b.w and 0 <= y < b.h:
            k = y * b.w + x
            cells, links = b.cells, b.links
            if (cells[k], links[k]) != vl:
                cells[k], links[k] = vl
                self.stroke["changed"] = True

    @staticmethod
    def pattern(st: dict, x: int, y: int) -> tuple[int, int]:
        """The brush's (value, link) for cell (x, y): the brush repeated from the stroke's first cell."""
        bw, bh, values, links = st["brush"]
        ox, oy = st["origin"]
        k = ((y - oy) % bh) * bw + (x - ox) % bw
        return values[k], links[k]

    def stamp(self, x: int, y: int) -> None:
        """The whole brush with its top-left at (x, y) (2 x 2 of them for the thick pen)."""
        bw, bh, values, links = self.stroke["brush"]
        n = 2 if self.app.tool == "draw2" else 1
        for ty in range(n):
            for tx in range(n):
                for k, vl in enumerate(zip(values, links)):
                    self.set_cell(x + tx * bw + k % bw, y + ty * bh + k // bw, vl)

    def visit(self, x: int, y: int) -> None:
        """The pen reached cell (x, y): stamp the brush on the stroke's grid of brush-sized steps (once each)."""
        st = self.stroke
        bw, bh = st["brush"][:2]
        if self.app.tool == "draw2":
            bw, bh = bw * 2, bh * 2
        ox, oy = st["origin"]
        spot = (ox + ((x - ox) // bw) * bw, oy + ((y - oy) // bh) * bh)
        if spot not in st["stamped"]:
            st["stamped"].add(spot)
            self.stamp(*spot)

    def spray(self) -> None:
        """While the airbrush is held: a few cells at random inside the spray circle around the mouse."""
        st, b = self.stroke, self.b
        cw, ch = b.cell_px
        ox, oy = b.origin
        mx, my = pygame.mouse.get_pos()
        cx, cy = (mx - ox) / (cw * b.zoom), (my - oy) / (ch * b.zoom)
        ed = self.app.editor
        rx, ry = ed.air_w / 2, ed.air_h / 2
        for _ in range(max(1, ed.air_w * ed.air_h // 60)):
            a, d = random.uniform(0, 2 * math.pi), math.sqrt(random.random())
            x, y = math.floor(cx + rx * d * math.cos(a)), math.floor(cy + ry * d * math.sin(a))
            if 0 <= x < b.w and 0 <= y < b.h:
                self.set_cell(x, y, self.pattern(st, x, y))

    def fill(self, x: int, y: int) -> None:
        """Flood the touching cells (4 ways) that hold the same value as (x, y) with the brush's pattern."""
        b, st = self.b, self.stroke
        w, h, cells, links = b.w, b.h, b.cells, b.links
        value_at = getattr(b, "value_at", None)                 # the bitmap: the color each pixel shows
        if value_at is None:
            def value_at(cx: int, cy: int) -> tuple[int, int]:
                return cells[cy * w + cx], links[cy * w + cx]
            bw, bh, values, brush_links = st["brush"]
            if bw * bh == 1 and (values[0], brush_links[0]) == value_at(x, y):
                return
        target = value_at(x, y)
        area, todo = set(), [(x, y)]
        while todo:
            cx, cy = todo.pop()
            if (cx, cy) in area or not (0 <= cx < w and 0 <= cy < h) or value_at(cx, cy) != target:
                continue
            area.add((cx, cy))
            todo += [(cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)]
        for cx, cy in area:
            self.set_cell(cx, cy, self.pattern(st, cx, cy))

    def shape_end(self, pos, start: tuple[int, int]) -> tuple[int, int]:
        """The cell a shape being dragged ends at; Shift makes a box shape the same number of cells each way."""
        b = self.b
        end = self.cell_at(pos, clamp=True)
        if self.app.tool not in BOXES or not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            return end
        (x0, y0), (x1, y1) = start, end
        sx, sy = (1 if x1 >= x0 else -1), (1 if y1 >= y0 else -1)
        room_x = b.w - x0 if sx > 0 else x0 + 1
        room_y = b.h - y0 if sy > 0 else y0 + 1
        cw, ch = b.cell_px                                      # square on screen (a fat pixel is 2:1)
        side = min(max((abs(x1 - x0) + 1) * cw, (abs(y1 - y0) + 1) * ch), room_x * cw, room_y * ch)
        w, h = max(1, round(side / cw)), max(1, round(side / ch))
        return x0 + sx * (w - 1), y0 + sy * (h - 1)

    def shape_cells(self, a, e) -> list[tuple[int, int]]:
        tool = self.app.tool
        if tool in ("rect", "rectf"):
            return rect_cells(a, e, tool == "rectf")
        if tool in ("circle", "circlef"):
            return ellipse_cells(a, e, tool == "circlef")
        return line_cells(a, e)

    # ---- the animation list (the film strip's window, drawn over the panels by the editor) ----

    def list_anims(self) -> list[int]:
        """The animations this tab can paint with (their indices in the set)."""
        kind = self.b.unit
        return [k for k, a in enumerate(self.app.set.anims) if a.kind == kind]

    def layout_anim_list(self, x: int, y: int) -> pygame.Rect:
        """Lay out the list right of its button; returns its backing rect (kept on screen)."""
        ks = self.list_anims()
        rows = max(1, min(LIST_ROWS, len(ks)))
        self.list_scroll = max(0, min(self.list_scroll, len(ks) - rows))
        box = pygame.Rect(x - 6, y - 6, LIST_W + 12, 34 + rows * LIST_ROW + 10)
        W, H = self.app.screen.get_size()
        box.move_ip(min(0, W - 8 - box.right), min(0, H - 36 - box.bottom))
        self.list_rect = box
        self.list_rows = [(pygame.Rect(box.x + 6, box.y + 34 + n * LIST_ROW, LIST_W, LIST_ROW - 4), k)
                          for n, k in enumerate(ks[self.list_scroll:self.list_scroll + rows])]
        return box

    def draw_anim_list(self) -> None:
        app, scr, b = self.app, self.app.screen, self.b
        box = self.list_rect
        kind = b.unit
        app.text(f"Paint with a {kind} animation", (box.x + 10, box.y + 8), DIM)
        mouse = pygame.mouse.get_pos()
        cur = app.map_anim.get(b.which)
        ed = app.editor
        if not self.list_rows:
            app.text(f"No {kind} animations yet: make them in Anim Set", (box.x + 10, box.y + 42), TEXT, app.small)
            ed.hint = "Anim Set (toolbar) makes animations: chains of chars or tiles"
            return
        hover = None
        for r, k in self.list_rows:
            a = app.set.anims[k]
            over = r.collidepoint(mouse)
            hover = k if over else hover
            if k == cur or over:
                pygame.draw.rect(scr, ACCENT if k == cur else BTN_HOT, r, border_radius=4)
            pic_box = pygame.Rect(r.x + 4, r.y + 2, r.h - 4, r.h - 4)
            pygame.draw.rect(scr, constants.C64[app.set.bg], pic_box)
            if a.frames:
                pic = app.anim_panel.frame_image(a.frames[0], kind)
                pw, ph = pic.get_size()
                k_ = min(pic_box.w / pw, pic_box.h / ph)
                pic = pygame.transform.scale(pic, (max(1, int(pw * k_)), max(1, int(ph * k_))))
                scr.blit(pic, pic.get_rect(center=pic_box.center))
            app.text(a.name, (pic_box.right + 10, r.y + 3), TEXT)
            app.text(f"{len(a.frames)} frame{'s' * (len(a.frames) != 1)}", (pic_box.right + 10, r.y + 20), DIM,
                     app.small)
        n = len(self.list_anims())
        if n > LIST_ROWS:
            more = f"{self.list_scroll + 1}-{self.list_scroll + len(self.list_rows)} of {n} (wheel)"
            app.text(more, (box.right - 10 - app.small.size(more)[0], box.y + 11), DIM, app.small)
        if hover is not None:
            ed.hint = (f'click: paint with "{app.set.anims[hover].name}"' if hover != cur
                       else f"click: back to painting with the {kind}")
        else:
            ed.hint = f"Pick an animation to paint with; picking a {kind} in the right panel goes back to {kind}s"

    def anim_list_click(self, pos) -> None:
        app, b = self.app, self.b
        for r, k in self.list_rows:
            if r.collidepoint(pos):
                if app.map_anim.get(b.which) == k:
                    app.map_anim[b.which] = None
                    app.status = f"Painting with {b.own_brush_name()} again"
                else:
                    app.map_anim[b.which] = k
                    a = app.set.anims[k]
                    app.status = (f'Painting with the animation "{a.name}" ({len(a.frames)} frames; Play at the top '
                                  f"runs it)")
                app.editor.open_fold = None
                app.editor.layout_strip()
                return

    def anim_list_wheel(self, d: int) -> None:
        self.list_scroll = max(0, self.list_scroll + d)
        self.app.editor.layout_strip()

    # ---- actions ----

    def do(self, action: str) -> None:
        """The toolbar's Zoom - / + , Grid and Clear, in the Map Editor."""
        app, b = self.app, self.b
        if action == "grid":
            self.grid = not self.grid
            app.status = f"Grid {'on' if self.grid else 'off'}"
        elif action == "clear":
            b.clear()
        elif not self.paintable:
            app.status = b.empty_note
        elif action == "zoom_in":
            self.step_zoom(1)
        elif action == "zoom_out":
            self.step_zoom(-1)

    # ---- input ----

    def click(self, pos, button: int) -> None:
        app, b = self.app, self.b
        if button == 1:
            for t in self.tabs:
                if t.rect.collidepoint(pos):
                    self.set_tab(t.action)
                    return
            for pb in self.play_buttons:
                if pb.rect.collidepoint(pos):
                    self.play() if pb.action == "play" else self.stop()
                    return
            if self.prg_button.rect.collidepoint(pos):
                app.export_mc_prg()
                return
            if self.import_button.rect.collidepoint(pos):
                self.import_window.open()
                return
            if self.attr_button.rect.collidepoint(pos):
                self.show_attrs = not self.show_attrs
                app.status = ("Attributes shown: each char's in hex (0 is not shown)" if self.show_attrs
                              else "Attributes hidden")
                return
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
        if not self.paintable:
            return
        if button == 2 and self.view.collidepoint(pos):
            self.panning = pos
            return
        cell = self.cell_at(pos)
        if cell is None or button not in (1, 3) or self.stroke is not None:
            return
        if app.editor.open_fold is not None:                    # painting folds the spray size away
            app.editor.open_fold = None
        if b.bitmap and app.hires_color_mode and button == 3:   # the color brush: pick up a color
            app.status = b.pick(*cell)
            return
        bw, bh, values, links = b.brush()
        brush = (bw, bh, values, links) if button == 1 else (bw, bh, [0] * (bw * bh), [0] * (bw * bh))
        self.stroke = {"brush": brush, "origin": cell, "stamped": set(), "shape": None, "changed": False,
                       "last": cell}
        if app.tool == "fill":
            self.fill(*cell)
            changed = self.stroke["changed"]
            self.stroke = None
            if changed:
                app.mark()
                app.status = f"Filled with {b.brush_name() if button == 1 else 'the background' if b.bitmap else b.unit + ' 0'} (Ctrl+Z undoes)"
            return
        if app.tool in SHAPES:
            self.stroke["shape"] = (cell, cell)
            return
        if app.tool == "air":
            self.spray()
            return
        self.visit(*cell)

    def motion(self, e) -> None:
        b = self.b
        if self.bar_drag is not None:
            self.bar_set(self.bar_drag, e.pos)
            return
        if self.panning is not None:
            b.sx -= e.pos[0] - self.panning[0]
            b.sy -= e.pos[1] - self.panning[1]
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
        if self.paintable and self.view.collidepoint(pos):
            self.step_zoom(-d, pos)

    def escape(self) -> None:
        st = self.stroke
        if st is not None and st["shape"] is not None:
            self.stroke = None
            self.app.status = f"{self.app.editor.NAMES[self.app.tool].capitalize()} cancelled"

    def set_changed(self) -> None:
        self.focus, self.stroke, self.panning, self.bar_drag = None, None, None, None
        self.playing, self.list_scroll = False, 0
        for b in self.boards.values():
            b.reset()
