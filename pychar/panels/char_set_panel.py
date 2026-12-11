"""Right panel, two tabs.  Char Set: every char of the set (256 at the start), zoomable (7x by default: four across); clicking one
loads it into the editor.  Shift+click selects a range, Ctrl+click adds / removes one char; Copy / Paste / Delete
work on the selection.  Add appends an empty char, Insert (button or key) puts one before the current char.  Tile Set:
the tiles built from the chars (tile_view.py).

Below either tab, under a divider: the Preview of what the editor shows (the current char, or the current tile) at 4
times its 1:1 size, as the C64 shows it."""
from __future__ import annotations

import pygame

from .. import constants
from ..constants import ACCENT, BAR, BTN_HOT, CHAR_H, CHAR_W, DIM, GRID_LINE, PANEL, TEXT
from ..widgets import Button
from .base import Panel
from .tile_view import TileView


class CharSetPanel(Panel):
    TITLE_H = 72                    # two rows: title + zoom, then the edit buttons (more if they wrap)
    TAB_H = 36                      # the Char Set / Tile Set tabs above
    TABS = (("Char Set", "chars"), ("Tile Set", "tiles"))
    ZOOMS = (1, 2, 3, 4, 5, 6, 7, 8)
    DEFAULT_ZOOM = 7                # four chars across the panel
    PREVIEW_ZOOM = 4                # the preview's scale: 4 screen pixels per hi-res pixel
    PREVIEW_HEAD = 30               # divider + "Preview" label above the picture

    def __init__(self, app):
        super().__init__(app)
        self.scroll = 0
        self.zoom = self.DEFAULT_ZOOM
        self.cols = 1
        self.hits: list[tuple[pygame.Rect, int]] = []
        self.clip = pygame.Rect(0, 0, 0, 0)
        self.buttons = [Button("-", "zoom_out"), Button("+", "zoom_in")]
        self.title_h = self.TITLE_H
        self.edit_buttons = [Button("Add", "add"), Button("Insert", "insert"), Button("Copy", "copy"),
                             Button("Paste", "paste"), Button("Delete", "delete")]
        self.tabs = [Button(label, view) for label, view in self.TABS]
        self.tiles = TileView(self)

    @property
    def cell_w(self) -> int:
        return max(CHAR_W * self.zoom + 12, 36)

    @property
    def cell_h(self) -> int:
        return CHAR_H * self.zoom + 8 + 20

    def step_zoom(self, d: int) -> None:
        if self.app.view == "tiles":
            self.tiles.step_zoom(d)
            return
        old_row = (self.app.cur // max(1, self.cols)) * self.cell_h
        self.zoom = max(self.ZOOMS[0], min(self.ZOOMS[-1], self.zoom + d))
        self.scroll = max(0, old_row - self.clip.h // 2 + self.cell_h // 2) if self.clip.h else 0
        self.app.status = f"Char set zoom {self.zoom}x"

    def draw(self) -> None:
        app, scr, r = self.app, self.app.screen, self.rect
        pygame.draw.rect(scr, PANEL, r)
        x = r.x + 8
        for b in self.tabs:                                 # the tabs, the active one joined to the panel below
            b.rect = pygame.Rect(x, r.y + 6, (r.w - 20) // 2, self.TAB_H - 6)
            x = b.rect.right + 4
            on = b.action == app.view
            pygame.draw.rect(scr, PANEL if on else BTN_HOT if b.rect.collidepoint(pygame.mouse.get_pos())
                             else BAR, b.rect, border_top_left_radius=6, border_top_right_radius=6)
            if on:
                pygame.draw.line(scr, ACCENT, (b.rect.x + 4, b.rect.y + 1), (b.rect.right - 5, b.rect.y + 1), 3)
            app.text(b.label, (b.rect.centerx - app.font.size(b.label)[0] // 2, b.rect.y + 6), TEXT if on else DIM)
        pygame.draw.line(scr, BAR, (r.x, r.y + self.TAB_H), (r.right, r.y + self.TAB_H))
        r = pygame.Rect(r.x, r.y + self.TAB_H, r.w, r.h - self.TAB_H)
        ph = self.preview_h(r)
        preview = pygame.Rect(r.x, r.bottom - ph, r.w, ph)
        r.h -= ph
        if app.view == "tiles":
            self.tiles.draw(r)
        else:
            self.draw_chars(r)
        self.draw_preview(preview)

    # ---- the preview ----

    def preview_h(self, r: pygame.Rect) -> int:
        """The preview's height: the current view's picture at 4x (never over 45% of the panel)."""
        rows = self.app.set.tile_h if self.app.view == "tiles" else 1
        pic = CHAR_H * rows * self.PREVIEW_ZOOM
        return self.PREVIEW_HEAD + min(pic, int(r.h * 0.45) - self.PREVIEW_HEAD - 20) + 8 + 12

    def draw_preview(self, pr: pygame.Rect) -> None:
        app, scr, cs = self.app, self.app.screen, self.app.set
        pygame.draw.line(scr, GRID_LINE, (pr.x + 8, pr.y + 4), (pr.right - 9, pr.y + 4))
        label = "Preview"
        app.text(label, (pr.x + 12, pr.y + 9), DIM)
        if app.view == "tiles" and not cs.tiles:
            app.text("no tiles yet", (pr.x + 12 + app.font.size(label + "  ")[0], pr.y + 9), DIM)
            return
        pic = app.tile_image(app.tile) if app.view == "tiles" else app.thumb(app.cur)
        w, h = pic.get_size()
        room_w, room_h = pr.w - 24 - 8, pr.h - self.PREVIEW_HEAD - 8 - 12
        fit = min(room_w / w, room_h / h)
        z = min(self.PREVIEW_ZOOM, int(fit)) if fit >= 1 else fit          # whole pixels when it fits
        size = (max(1, round(w * z)), max(1, round(h * z)))
        pic = pygame.transform.scale(pic, size) if z >= 1 else pygame.transform.smoothscale(pic, size)
        if z != self.PREVIEW_ZOOM:
            note = f"{z}x" if z >= 1 else f"{round(z * 100)}%"
            app.text(note, (pr.x + 12 + app.font.size(label + "  ")[0], pr.y + 9), ACCENT)
        box = pygame.Rect(0, 0, size[0] + 8, size[1] + 8)
        box.midtop = (pr.centerx, pr.y + self.PREVIEW_HEAD + 4)
        pygame.draw.rect(scr, constants.C64[cs.bg], box)
        pygame.draw.rect(scr, GRID_LINE, box, 1)
        scr.blit(pic, (box.x + 4, box.y + 4))

    # ---- the char list ----

    def draw_chars(self, r: pygame.Rect) -> None:
        app, scr = self.app, self.app.screen
        n = len(app.set.chars)
        sel = len(app.selected)
        app.text(f"{sel} of {n} selected" if sel > 1 else f"Char set  ({n})", (r.x + 12, r.y + 10),
                 TEXT if sel > 1 else DIM)
        app.layout_buttons(self.buttons[::-1], r.right - 12, r.y + 6, 30, h=26, gap=4, right=True)
        for b in self.buttons:
            b.enabled = (self.zoom > self.ZOOMS[0]) if b.action == "zoom_out" else (self.zoom < self.ZOOMS[-1])
            app.draw_button(b)
        zl = f"{self.zoom}x"
        app.text(zl, (self.buttons[0].rect.x - app.font.size(zl)[0] - 8, r.y + 10), TEXT)
        bottom = app.flow_buttons(self.edit_buttons, r.x + 12, r.y + 38, r.right - 12, w=56, h=26, gap=5)
        self.title_h = max(self.TITLE_H, bottom - r.y + 8)
        for b in self.edit_buttons:
            b.enabled = bool(app.clipboard) if b.action == "paste" else True
            app.draw_button(b)

        self.clip = clip = pygame.Rect(r.x, r.y + self.title_h, r.w, r.h - self.title_h)
        cw, ch, z = self.cell_w, self.cell_h, self.zoom
        self.cols = cols = max(1, (r.w - 16) // cw)
        x0 = r.x + (r.w - 8 - cols * cw) // 2
        content_h = ((n + cols - 1) // cols) * ch + 8
        self.scroll = max(0, min(self.scroll, content_h - clip.h))
        mouse = pygame.mouse.get_pos()
        scr.set_clip(clip)
        self.hits = []
        self.hint = ""
        bg = constants.C64[app.set.bg]
        first = max(0, (self.scroll // ch) * cols)
        for i in range(first, n):
            cell = pygame.Rect(x0 + (i % cols) * cw, clip.y + (i // cols) * ch - self.scroll, cw - 4, ch - 4)
            if cell.y > clip.bottom:
                break
            hot = cell.collidepoint(mouse) and clip.collidepoint(mouse)
            chosen = i in app.selected
            if chosen or hot:
                pygame.draw.rect(scr, BTN_HOT, cell, border_radius=4)
            box = pygame.Rect(0, 0, CHAR_W * z + 4, CHAR_H * z + 4)
            box.midtop = (cell.centerx, cell.y + 4)
            pygame.draw.rect(scr, bg, box)
            scr.blit(app.thumb(i, z), (box.x + 2, box.y + 2))
            pygame.draw.rect(scr, ACCENT if chosen else GRID_LINE, box, 2 if i == app.cur else 1)
            mc = app.set.multicolor(i, app.ctx_tile)
            label = f"{i:03d}" + (" mc" if mc and z >= 5 else "")
            app.text(label, (cell.centerx - app.small.size(label)[0] // 2, box.bottom + 2),
                     TEXT if i == app.cur else ACCENT if mc and z < 5 else DIM, app.small)
            self.hits.append((cell.clip(clip), i))
            if hot:
                self.hint = (f"char {i}  {'multicolor' if mc else 'hi-res'}"
                             + "    Shift+click range, Ctrl+click add/remove;  Ctrl+C copy, Ctrl+X cut,"
                               " Ctrl+V paste over, Ctrl+Shift+V insert")
        scr.set_clip(None)
        app.scrollbar(clip, content_h, self.scroll, lambda v: setattr(self, "scroll", v))

    def click(self, pos, button: int) -> None:
        if button == 1:
            for b in self.tabs:
                if b.rect.collidepoint(pos):
                    self.app.set_view(b.action)
                    return
        if self.app.view == "tiles":
            self.tiles.click(pos, button)
            return
        if button != 1:
            return
        for b in self.buttons:
            if b.enabled and b.rect.collidepoint(pos):
                self.step_zoom(-1 if b.action == "zoom_out" else 1)
                return
        for b in self.edit_buttons:
            if b.enabled and b.rect.collidepoint(pos):
                self.app.do(b.action)
                return
        mods = pygame.key.get_mods()
        for rect, i in self.hits:
            if rect.collidepoint(pos):
                self.app.brush_picked()
                if mods & pygame.KMOD_SHIFT:
                    self.app.select_range(i)
                elif mods & pygame.KMOD_CTRL:
                    self.app.select_toggle(i)
                else:
                    self.app.select(i)
                return

    def show(self, i: int) -> None:
        """Scroll so char i is in view (the next draw clamps the scroll)."""
        if not self.clip.h:
            return
        top = (i // max(1, self.cols)) * self.cell_h
        if top < self.scroll:
            self.scroll = top
        elif top + self.cell_h > self.scroll + self.clip.h:
            self.scroll = top + self.cell_h - self.clip.h + 8

    def wheel(self, pos, d: int) -> None:
        if self.app.view == "tiles":
            self.tiles.wheel(pos, d)
            return
        self.scroll = max(0, self.scroll + d * 40)

    def set_changed(self) -> None:
        self.scroll = 0
        self.tiles.scroll = 0
