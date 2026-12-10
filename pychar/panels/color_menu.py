"""The editor toolbar's Coloring menu: where a char's color (color RAM) comes from, as CharPad's Matrix Coloring
Method.

  Per Project   one char color for every char
  Per Tile      each tile has its own char color; a char shows the color of the tile it is in
  Per Char      each char has its own color

Every method keeps its own colors, so switching back and forth loses nothing.  Switching is one undo step.
It is a popup (App.popup): any click closes it, a click on a row also picks it.
"""
from __future__ import annotations

import pygame

from ..constants import ACCENT, BTN_HOT, DIM, GRID_LINE, PANEL, TEXT
from ..model import COLORING_NAMES, COLORINGS

ROW_H = 46
WIDTH = 380
NOTES = {"project": "One char color for every char",
         "tile": "Each tile has its own char color",
         "char": "Each char has its own color"}


class ColorMenu:
    def __init__(self, editor):
        self.editor = editor
        self.app = editor.app

    def rect(self) -> pygame.Rect:
        b = self.editor.color_button.rect
        r = pygame.Rect(b.x, b.bottom + 4, WIDTH, len(COLORINGS) * ROW_H + 40)
        r.right = min(r.right, self.app.screen.get_width() - 8)
        return r

    def rows(self) -> list[tuple[pygame.Rect, str]]:
        r = self.rect()
        return [(pygame.Rect(r.x + 8, r.y + 34 + k * ROW_H, r.w - 16, ROW_H - 4), c) for k, c in enumerate(COLORINGS)]

    def draw(self) -> None:
        app, scr = self.app, self.app.screen
        r = self.rect()
        pygame.draw.rect(scr, PANEL, r, border_radius=6)
        pygame.draw.rect(scr, ACCENT, r, 2, border_radius=6)
        app.text("Coloring: where the char color comes from", (r.x + 10, r.y + 8), DIM, app.small)
        pygame.draw.line(scr, GRID_LINE, (r.x + 8, r.y + 28), (r.right - 8, r.y + 28))
        mouse = pygame.mouse.get_pos()
        for row, c in self.rows():
            on = c == app.set.coloring
            if row.collidepoint(mouse):
                pygame.draw.rect(scr, BTN_HOT, row, border_radius=4)
            dot = (row.x + 14, row.y + 13)
            pygame.draw.circle(scr, TEXT, dot, 7, 1)
            if on:
                pygame.draw.circle(scr, ACCENT, dot, 4)
            app.text(COLORING_NAMES[c], (row.x + 30, row.y + 3), TEXT if on else DIM)
            app.text(NOTES[c], (row.x + 30, row.y + 23), DIM, app.small)

    def click(self, pos) -> None:
        for row, c in self.rows():
            if row.collidepoint(pos):
                self.app.set_coloring(c)
                return

    def open(self) -> None:
        self.app.popup = {"rect": self.rect(), "draw": self.draw, "click": self.click}
