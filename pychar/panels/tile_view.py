"""The right panel's Tile Set tab: the tiles (CharPad style: each a W x H grid of char indices) and the size picker.

A new set has no tiles; Add creates one (from the selected chars when exactly W x H of them are selected, else from
the first blank chars no tile uses yet).  Insert puts a new tile before the current one, Copy / Paste copy a tile
over the current one, Delete removes the current tile (its chars stay in the char set).  Clicking a tile loads it into
the editor, where drawing edits its chars (every tile using them changes too).  The size box opens an 8 x 8 grid of
sizes (width x height); changing it with tiles present asks first, and each tile keeps its top-left part.
"""
from __future__ import annotations

import pygame

from .. import constants
from ..constants import ACCENT, BTN, BTN_HOT, CHAR_H, CHAR_W, DIM, GRID_LINE, PANEL, TEXT
from ..model import MAX_TILE
from ..widgets import Button


class TileView:
    ZOOMS = (1, 2, 3, 4, 5, 6)
    HEAD_H = 104                    # title + zoom, the size box, the edit buttons (more when they wrap)
    PICK_W, PICK_H = 40, 28         # one size in the picker

    def __init__(self, panel):
        self.panel = panel
        self.app = panel.app
        self.scroll = 0
        self.zoom = 3
        self.cols = 1
        self.cell_h = 1                         # a row of tiles in the list (set by draw)
        self.head_h = self.HEAD_H
        self.clip = pygame.Rect(0, 0, 0, 0)
        self.hits: list[tuple[pygame.Rect, int]] = []
        self.buttons = [Button("-", "zoom_out"), Button("+", "zoom_in")]
        self.size_button = Button("", "size", menu=True)
        self.edit_buttons = [Button("Add", "tile_add"), Button("Insert", "tile_insert"),
                             Button("Copy", "tile_copy"), Button("Paste", "tile_paste"),
                             Button("Delete", "tile_delete")]

    def icon_zoom(self, r: pygame.Rect) -> int:
        """The thumbnail zoom, made smaller when one tile wouldn't fit the panel's width."""
        w = self.app.set.tile_w * CHAR_W
        return max(1, min(self.zoom, (r.w - 40) // w))

    def step_zoom(self, d: int) -> None:
        self.zoom = max(self.ZOOMS[0], min(self.ZOOMS[-1], self.zoom + d))
        self.app.status = f"Tile set zoom {self.zoom}x"

    def draw(self, r: pygame.Rect) -> None:
        app, scr, cs = self.app, self.app.screen, self.app.set
        n = len(cs.tiles)
        app.text(f"Tile set  ({n})", (r.x + 12, r.y + 10), DIM)
        app.layout_buttons(self.buttons[::-1], r.right - 12, r.y + 6, 30, h=26, gap=4, right=True)
        for b in self.buttons:
            b.enabled = (self.zoom > self.ZOOMS[0]) if b.action == "zoom_out" else (self.zoom < self.ZOOMS[-1])
            app.draw_button(b)
        zl = f"{self.zoom}x"
        app.text(zl, (self.buttons[0].rect.x - app.font.size(zl)[0] - 8, r.y + 10), TEXT)

        sb = self.size_button
        sb.label = f"Size {cs.tile_w}x{cs.tile_h}"
        sb.rect = pygame.Rect(r.x + 12, r.y + 38, app.button_w(sb), 26)
        sb.open = app.popup is not None and app.popup["click"] == self.pick
        app.draw_button(sb, sb.open)
        app.text(f"{cs.tile_size} char{'s' * (cs.tile_size != 1)} a tile", (sb.rect.right + 10, sb.rect.y + 5), DIM,
                 app.small)
        bottom = app.flow_buttons(self.edit_buttons, r.x + 12, r.y + 70, r.right - 12, w=56, h=26, gap=5)
        self.head_h = max(self.HEAD_H, bottom - r.y + 8)
        for b in self.edit_buttons:
            b.enabled = (bool(app.tile_clipboard) if b.action == "tile_paste"
                         else bool(cs.tiles) if b.action in ("tile_copy", "tile_delete") else True)
            app.draw_button(b)

        clip = pygame.Rect(r.x, r.y + self.head_h, r.w, r.h - self.head_h)
        self.clip = clip
        self.hits = []
        self.panel.hint = ""
        if not n:
            for k, line in enumerate(("No tiles yet: Add creates one.", "A tile is a grid of chars; many tiles",
                                      "can share a char.  Tiles are only", "saved when there are any.")):
                app.text(line, (r.x + 14, clip.y + 14 + k * 20), TEXT if k == 0 else DIM, None if k == 0 else app.small)
            return
        z = self.icon_zoom(r)
        iw, ih = cs.tile_w * CHAR_W * z, cs.tile_h * CHAR_H * z
        cw, ch = max(iw + 16, 52), ih + 8 + 22
        self.cell_h = ch
        self.cols = cols = max(1, (r.w - 16) // cw)
        x0 = r.x + (r.w - 8 - cols * cw) // 2
        content_h = ((n + cols - 1) // cols) * ch + 8
        self.scroll = max(0, min(self.scroll, content_h - clip.h))
        mouse = pygame.mouse.get_pos()
        scr.set_clip(clip)
        for t in range(n):
            cell = pygame.Rect(x0 + (t % cols) * cw, clip.y + (t // cols) * ch - self.scroll, cw - 4, ch - 4)
            if cell.bottom < clip.y or cell.y > clip.bottom:
                continue
            hot = cell.collidepoint(mouse) and clip.collidepoint(mouse)
            chosen = t == app.tile
            if chosen or hot:
                pygame.draw.rect(scr, BTN_HOT, cell, border_radius=4)
            box = pygame.Rect(0, 0, iw + 8, ih + 8)
            box.midtop = (cell.centerx, cell.y + 4)
            pygame.draw.rect(scr, constants.C64[cs.bg], box)
            pic = app.tile_image(t)
            scr.blit(pygame.transform.scale(pic, (iw, ih)) if z > 1 else pic, (box.x + 4, box.y + 4))
            pygame.draw.rect(scr, ACCENT if chosen else GRID_LINE, box, 2 if chosen else 1)
            label = f"T{t:03d}"
            app.text(label, (cell.centerx - app.small.size(label)[0] // 2, box.bottom + 3),
                     TEXT if chosen else DIM, app.small)
            self.hits.append((cell.clip(clip), t))
            if hot:
                chars = cs.tiles[t].chars
                shown = ", ".join(map(str, chars[:8])) + (", ..." if len(chars) > 8 else "")
                self.panel.hint = f"tile {t}: chars {shown}    click: edit it"
        scr.set_clip(None)
        app.scrollbar(clip, content_h, self.scroll, lambda v: setattr(self, "scroll", v))

    # ---- the size picker ----

    def picker_rect(self) -> pygame.Rect:
        sb = self.size_button.rect
        w, h = MAX_TILE * self.PICK_W + 16, MAX_TILE * self.PICK_H + 40
        r = pygame.Rect(sb.x, sb.bottom + 4, w, h)
        screen = self.app.screen.get_rect()
        r.right = min(r.right, screen.right - 8)            # the panel is on the right: keep it on screen
        return r

    def pick_at(self, pos) -> tuple[int, int] | None:
        r = self.picker_rect()
        x, y = (pos[0] - r.x - 8) // self.PICK_W, (pos[1] - r.y - 32) // self.PICK_H
        if 0 <= x < MAX_TILE and 0 <= y < MAX_TILE:
            return x + 1, y + 1                             # column = the width, row = the height
        return None

    def draw_picker(self) -> None:
        app, scr, cs = self.app, self.app.screen, self.app.set
        r = self.picker_rect()
        pygame.draw.rect(scr, PANEL, r, border_radius=6)
        pygame.draw.rect(scr, ACCENT, r, 2, border_radius=6)
        app.text("Tile size: width x height (chars)", (r.x + 10, r.y + 8), DIM, app.small)
        mouse = pygame.mouse.get_pos()
        hot = self.pick_at(mouse) if r.collidepoint(mouse) else None
        for w in range(1, MAX_TILE + 1):
            for h in range(1, MAX_TILE + 1):
                c = pygame.Rect(r.x + 8 + (w - 1) * self.PICK_W, r.y + 32 + (h - 1) * self.PICK_H,
                                self.PICK_W - 3, self.PICK_H - 3)
                cur = (w, h) == (cs.tile_w, cs.tile_h)
                col = ACCENT if cur else BTN_HOT if hot == (w, h) else BTN
                pygame.draw.rect(scr, col, c, border_radius=3)
                label = f"{w}x{h}"
                app.text(label, (c.centerx - app.small.size(label)[0] // 2, c.centery - 8), TEXT, app.small)

    def pick(self, pos) -> None:
        size = self.pick_at(pos)
        if size is not None:
            self.app.set_tile_size(*size)

    # ---- input ----

    def click(self, pos, button: int) -> None:
        if button != 1:
            return
        for b in self.buttons:
            if b.enabled and b.rect.collidepoint(pos):
                self.step_zoom(-1 if b.action == "zoom_out" else 1)
                return
        if self.size_button.rect.collidepoint(pos):
            self.app.popup = {"rect": self.picker_rect(), "draw": self.draw_picker, "click": self.pick}
            return
        for b in self.edit_buttons:
            if b.enabled and b.rect.collidepoint(pos):
                self.app.do(b.action)
                return
        for rect, t in self.hits:
            if rect.collidepoint(pos):
                self.app.set_tile(t)
                return

    def show(self, t: int) -> None:
        """Scroll so tile t is in view (the next draw clamps the scroll)."""
        if not self.clip.h:
            return
        top = (t // max(1, self.cols)) * self.cell_h
        if top < self.scroll:
            self.scroll = top
        elif top + self.cell_h > self.scroll + self.clip.h:
            self.scroll = top + self.cell_h - self.clip.h + 8

    def wheel(self, pos, d: int) -> None:
        self.scroll = max(0, self.scroll + d * 40)
