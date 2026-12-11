"""Left panel: the 16 C64 colors, the pens, Color Swaps and the palette chooser.

The char color pen follows the Coloring method (Per Project / Per Tile / Per Char): clicking a color sets the
project's, the current tile's or the current char's color (every selected char in the Char Set).  A char color can
only be 0-7 (in multicolor text mode the VIC-II uses color RAM's bit 3 as the mode), so while the char color pen is
active only colors 0-7 are shown; the mode stays as it is (Hi-res / Multicolor buttons, M).  Background ($D021),
Multicolor 1 ($D022) and Multicolor 2 ($D023) take any of the 16 colors and are shared by every char.

Multicolor 1 / 2 can always be picked; drawing with them on a hi-res char switches it to multicolor.

On the Map Editor's Hi-Res Bitmap tab the char color pen is the bitmap's cell color: any of the 16 colors (it draws
the 1 bits; the color brush recolors cells with it).  Multicolor 1 / 2 are grayed out there, and Color Swaps hidden.  On the Multicolor Bitmap tab every pen takes any of
the 16 colors: 2 is color RAM (bits 11), 3 and 4 screen RAM's high / low nybble (bits 01 / 10); the background (1) is
$D021, shared by every cell.

Color Swaps (collapsed until its header is clicked): for Char color, Multicolor 1 and Multicolor 2, the two other pens
are listed under it; clicking one swaps those two pens' pixels in the current char after a confirmation.  Multicolor
chars only: hi-res has one drawn color.

Palette (collapsed until its header is clicked): click shows a palette, double-click also makes it the default for
new projects."""
from __future__ import annotations

import pygame

from .. import constants
from ..constants import ACCENT, BTN_HOT, COLOR_NAMES, DIM, GRID_LINE, PANEL, TEXT
from ..model import COLORING_NAMES, PEN_BG, PEN_CHAR, PEN_MC1, PEN_MC2, PEN_NAMES, shown_color
from ..widgets import dim, ink_for
from .base import Panel


def _mc_names():
    from .hires import MC_PEN_NAMES       # (hires imports map_panel; only needed while drawing)
    return MC_PEN_NAMES

PEN_ORDER = (PEN_BG, PEN_CHAR, PEN_MC1, PEN_MC2)        # top to bottom; keys 1-4 in the same order
PEN_KEYS = {pen: str(i + 1) for i, pen in enumerate(PEN_ORDER)}
PEN_REG = {PEN_BG: "$D021", PEN_MC1: "$D022", PEN_MC2: "$D023", PEN_CHAR: "color RAM"}


class ColorPanel(Panel):
    COLS, GAP = 4, 6
    DOUBLE_MS = 400             # two clicks on one palette within this long make it the default
    PEN_H = 34
    SWAP_PENS = (PEN_CHAR, PEN_MC1, PEN_MC2)
    SWAP_HEAD_H, SWAP_ROW_H, SWAP_INDENT = 24, 20, 22

    def __init__(self, app):
        super().__init__(app)
        self.swatch_hits: list[tuple[pygame.Rect, int]] = []
        self.pen_hits: list[tuple[pygame.Rect, int]] = []
        self.pal_hits: list = []
        self.pal_scroll = 0
        self.last_click: tuple[int, int] = (-1, -1000)     # (palette, ticks): a second click soon after = double
        self.swaps_open = False
        self.swap_header = pygame.Rect(0, 0, 0, 0)
        self.swap_hits: list[tuple[pygame.Rect, int, int]] = []
        self.pal_open = False
        self.pal_header = pygame.Rect(0, 0, 0, 0)

    # ---- ui ----

    def draw(self) -> None:
        app, scr, r = self.app, self.app.screen, self.rect
        pygame.draw.rect(scr, PANEL, r)
        view = app.char_view
        x, y = r.x + 12, r.y + 8
        hires = app.on_hires
        mc_bitmap = app.on_mc
        char_pen = app.pen == PEN_CHAR and not (hires or mc_bitmap)     # (the bitmaps' pens take all 16)

        app.text("Colors  (click: set the active pen)", (x, y), DIM, app.small)
        y += 22
        sw = (r.w - 24 - (self.COLS - 1) * self.GAP) // self.COLS
        self.swatch_hits = []
        active_color = app.pen_slot_color(app.pen) & (7 if char_pen else 15)
        for c in range(8 if char_pen else 16):                  # the char color: 0-7 only
            sr = pygame.Rect(x + (c % self.COLS) * (sw + self.GAP), y + (c // self.COLS) * (sw + self.GAP), sw, sw)
            rgb = constants.C64[c]
            pygame.draw.rect(scr, rgb, sr, border_radius=4)
            app.text(str(c), (sr.x + 5, sr.y + 3), ink_for(rgb), app.small)
            sel = c == active_color
            pygame.draw.rect(scr, ACCENT if sel else GRID_LINE, sr, 3 if sel else 1, border_radius=4)
            self.swatch_hits.append((sr, c))
        if char_pen:                                            # where 8-15 would be: why they aren't (the panel
            note = pygame.Rect(x, y + 2 * (sw + self.GAP), r.w - 24, 2 * sw + self.GAP)  # below never moves)
            pygame.draw.rect(scr, GRID_LINE, note, 1, border_radius=4)
            lines = ["A char color can only be 0-7.", "",
                     "Hi-res / Multicolor (M) sets", "the char's mode."]
            ty = note.centery - len(lines) * 18 // 2
            for k, line in enumerate(lines):
                app.text(line, (note.centerx - app.small.size(line)[0] // 2, ty + k * 18), DIM, app.small)
        y += 4 * (sw + self.GAP) + 8

        app.text("Pens  (click / keys 1-4)", (x, y), DIM, app.small)
        y += 22
        self.pen_hits = []
        for pen in PEN_ORDER:
            pr = pygame.Rect(x, y, r.w - 24, self.PEN_H - 4)
            off = hires and pen in (PEN_MC1, PEN_MC2)           # no multicolor in the hi-res bitmap
            if pen == app.pen:
                pygame.draw.rect(scr, BTN_HOT, pr, border_radius=4)
                pygame.draw.rect(scr, ACCENT, pr, 2, border_radius=4)
            ci = app.pen_slot_color(pen)
            box = pygame.Rect(pr.x + 6, pr.y + 4, pr.h - 8, pr.h - 8)
            shown = shown_color(ci) if pen == PEN_CHAR and not (hires or mc_bitmap) else ci
            pygame.draw.rect(scr, dim(constants.C64[shown], 0.35) if off else constants.C64[shown], box)
            pygame.draw.rect(scr, GRID_LINE, box, 1)
            name = PEN_NAMES[pen]
            if mc_bitmap:
                name = _mc_names()[pen]
            elif pen == PEN_CHAR and hires:
                name = "Cell color  (hi-res bitmap)"
            elif pen == PEN_CHAR:
                name += f"  ({COLORING_NAMES[app.set.coloring].lower()})"
            app.text(f"{PEN_KEYS[pen]}  {name}", (box.right + 8, pr.y + 1), DIM if off else TEXT, app.small)
            if off:
                info = "not in the hi-res bitmap"
            elif mc_bitmap:
                info = (f"{COLOR_NAMES[ci]} ({ci})"
                        + ("  this bitmap's $D021" if pen == PEN_BG else "  in each cell drawn on")
                        + ("  (color brush on)" if app.hires_color_mode and pen != PEN_BG else ""))
            elif pen == PEN_CHAR and hires:
                info = f"{COLOR_NAMES[ci]} ({ci}),  pixels on" + ("  (color brush on)" if app.hires_color_mode
                                                                   else "")
            elif pen == PEN_BG and hires:
                info = f"{COLOR_NAMES[ci]}  this bitmap's {PEN_REG[pen]},  pixels off"
            elif pen == PEN_CHAR:
                info = f"{COLOR_NAMES[ci & 7]} ({ci & 7}),  {'multicolor' if ci >= 8 else 'hi-res'} char"
            else:
                info = f"{COLOR_NAMES[ci]}  {PEN_REG[pen]}"
            app.text(info, (box.right + 8, pr.y + 15), DIM, app.small)
            self.pen_hits.append((pr, pen))
            y += self.PEN_H

        if hires or mc_bitmap:                                  # no swaps in the bitmaps
            self.swap_hits, self.swap_header = [], pygame.Rect(0, 0, 0, 0)
        else:
            y = self.draw_swaps(x, y + 4, r.w - 24)
        y += 4
        self.pal_hits = []
        head_y = y
        if self.pal_open:
            items = [(label, i) for i, (label, _) in enumerate(app.palettes)]
            top = head_y + self.SWAP_HEAD_H + 4 - 34
            lr = pygame.Rect(r.x, top, r.w, r.bottom - top)
            self.pal_scroll = max(0, min(self.pal_scroll, len(items) * app.ROW_H - (lr.h - 34)))
            self.pal_hits = app.draw_list(lr, "", items, app.palette_index, self.pal_scroll,
                                          lambda v: setattr(self, "pal_scroll", v))
        title = "Palette" if self.pal_open else f"Palette:  {app.palettes[app.palette_index][0]}"
        self.pal_header = self.header(x, head_y, r.w - 24, title, self.pal_open,
                                      "(double-click: default)" if self.pal_open else "")
        default = app.default_palette
        for i, rr in self.pal_hits:                     # the default palette: a tag at the end of its row
            if i == default:
                tag = "default"
                tw = app.small.size(tag)[0] + 10
                box = pygame.Rect(rr.right - tw - 4, rr.y + 3, tw, rr.h - 6).clip(rr)
                scr.set_clip(rr)
                pygame.draw.rect(scr, BTN_HOT if i == app.palette_index else PANEL, box.inflate(8, 0))
                pygame.draw.rect(scr, ACCENT, box, 1, border_radius=4)
                app.text(tag, (box.x + 5, box.y + (box.h - app.small.get_height()) // 2), ACCENT, app.small)
                scr.set_clip(None)

        mouse = pygame.mouse.get_pos()
        self.hint = ""
        for sr, c in self.swatch_hits:
            if sr.collidepoint(mouse):
                rgb = constants.C64[c]
                self.hint = f"{c}  {COLOR_NAMES[c]}  #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
        for pr, pen in self.pen_hits:
            if pr.collidepoint(mouse) and pen in (PEN_MC1, PEN_MC2) and hires:
                self.hint = f"{PEN_NAMES[pen]}: the hi-res bitmap has one color a cell (plus the background)"
            elif pr.collidepoint(mouse) and pen in (PEN_MC1, PEN_MC2) and not view.multicolor:
                self.hint = (f"{PEN_NAMES[pen]}: char {app.cur} is hi-res, so drawing with it makes the char "
                             "multicolor")
        for sr, a, b in self.swap_hits:
            if sr.collidepoint(mouse):
                self.hint = f"Swap the {PEN_NAMES[a]} and {PEN_NAMES[b]} pixels in char {app.cur} (asks first)"
        if self.swap_header.collidepoint(mouse):
            self.hint = ("Hide" if self.swaps_open else "Show") + " the color swaps"
        if self.pal_header.collidepoint(mouse):
            self.hint = ("Hide" if self.pal_open else "Show") + " the palettes"

    def header(self, x: int, y: int, w: int, title: str, is_open: bool, right: str = "") -> pygame.Rect:
        """A collapsible section's header row at y: a triangle (right: closed, down: open), the title and optional
        text at the right end.  Highlighted under the mouse; returns its rect for the click."""
        app, scr = self.app, self.app.screen
        hr = pygame.Rect(x - 4, y, w + 4, self.SWAP_HEAD_H)
        pygame.draw.rect(scr, BTN_HOT if hr.collidepoint(pygame.mouse.get_pos()) else PANEL, hr, border_radius=4)
        cy = hr.centery
        tri = ([(x, cy - 3), (x + 8, cy - 3), (x + 4, cy + 3)] if is_open
               else [(x + 1, cy - 5), (x + 7, cy), (x + 1, cy + 5)])
        pygame.draw.polygon(scr, DIM, tri)
        ty = cy - app.small.get_height() // 2
        app.text(title, (x + 14, ty), DIM, app.small)
        if right:
            app.text(right, (hr.right - 6 - app.small.size(right)[0], ty), DIM, app.small)
        return hr

    def draw_swaps(self, x: int, y: int, w: int) -> int:
        """The Color Swaps section from y: its header (click: open / close) and, when open, each pen with the two
        pens it can swap pixels with under it.  Returns the y below it."""
        app, scr = self.app, self.app.screen
        mc = app.char_view.multicolor
        mouse = pygame.mouse.get_pos()
        self.swap_hits = []
        self.swap_header = self.header(x, y, w, "Color Swaps", self.swaps_open, "" if mc else "(multicolor only)")
        y = self.swap_header.bottom + 2
        if not self.swaps_open:
            return y
        for pen in self.SWAP_PENS:
            box = pygame.Rect(x, y + 3, 14, 14)
            pygame.draw.rect(scr, constants.C64[app.pen_shown_color(pen)], box)
            pygame.draw.rect(scr, GRID_LINE, box, 1)
            app.text(PEN_NAMES[pen], (box.right + 8, y + 1), TEXT if mc else DIM)
            y += self.SWAP_ROW_H + 2
            for other in self.SWAP_PENS:
                if other == pen:
                    continue
                rr = pygame.Rect(x + self.SWAP_INDENT, y, w - self.SWAP_INDENT, self.SWAP_ROW_H - 2)
                if mc:
                    if rr.collidepoint(mouse):
                        pygame.draw.rect(scr, BTN_HOT, rr, border_radius=4)
                    self.swap_hits.append((rr, pen, other))
                sb = pygame.Rect(rr.x + 6, rr.y + 4, 10, 10)
                pygame.draw.rect(scr, constants.C64[app.pen_shown_color(other)], sb)
                pygame.draw.rect(scr, GRID_LINE, sb, 1)
                app.text(f"swap with {PEN_NAMES[other]}", (sb.right + 8, rr.y + (rr.h - app.small.get_height()) // 2),
                         TEXT if mc else DIM, app.small)
                y += self.SWAP_ROW_H
            y += 4
        return y

    def click(self, pos, button: int) -> None:
        app = self.app
        for sr, c in self.swatch_hits:
            if sr.collidepoint(pos):
                app.set_pen_color(app.pen, c)
                return
        for pr, pen in self.pen_hits:
            if pr.collidepoint(pos):
                app.set_pen(pen)
                return
        if self.swap_header.collidepoint(pos):
            self.swaps_open = not self.swaps_open
            return
        for sr, a, b in self.swap_hits:
            if sr.collidepoint(pos):
                app.swap_pens(a, b)
                return
        if self.pal_header.collidepoint(pos):
            self.pal_open = not self.pal_open
            return
        for i, rr in self.pal_hits:
            if rr.collidepoint(pos):
                now = pygame.time.get_ticks()
                double = self.last_click[0] == i and now - self.last_click[1] <= self.DOUBLE_MS
                self.last_click = (-1, -1000) if double else (i, now)
                app.choose_palette(i)
                if double:
                    app.set_default_palette(i)
                return

    def wheel(self, pos, d: int) -> None:
        if self.pal_open:
            self.pal_scroll = max(0, self.pal_scroll + d * 40)
