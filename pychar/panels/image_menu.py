"""The editor toolbar's Image menu: the reference image to trace (reference.py).

Import Image..., Show / Hide, Move Image (Space), Reset (Fit / 1:1), Opacity (25 / 50 / 75 / 100 %), Remove Image.
It is a popup (App.popup): any click closes it, a click on a row also picks it.
"""
from __future__ import annotations

import pygame

from ..constants import ACCENT, BTN, BTN_HOT, BTN_OFF, DIM, GRID_LINE, PANEL, TEXT
from ..reference import OPACITIES

ROW_H = 30
WIDTH = 300


class ImageMenu:
    def __init__(self, editor):
        self.editor = editor
        self.app = editor.app

    def rows(self) -> list[tuple[str, list[tuple[str, str]], bool]]:
        """(title, [(label, action)], enabled): a row is one action, or a title and cells to pick from."""
        ref = self.app.ref
        has = ref.loaded
        return [("", [("Import Image...", "import")], True),
                ("", [("Hide Image" if ref.shown else "Show Image", "toggle")], has),
                ("", [(("[x] " if ref.moving else "[  ] ") + "Move Image  (Space)", "move")], has),
                ("Reset", [("Fit", "fit"), ("1:1", "one")], has),
                ("Opacity", [(f"{round(o * 100)}%", f"op{o}") for o in OPACITIES], has),
                ("", [("Remove Image", "remove")], has)]

    def rect(self) -> pygame.Rect:
        b = self.editor.image_button.rect
        r = pygame.Rect(b.x, b.bottom + 4, WIDTH, len(self.rows()) * ROW_H + 40)
        r.right = min(r.right, self.app.screen.get_width() - 8)
        return r

    def cells(self) -> list[tuple[pygame.Rect, str, str, bool, str]]:
        """(rect, label, action, enabled, row title) for every clickable cell."""
        r = self.rect()
        out = []
        y = r.y + 32
        for title, items, enabled in self.rows():
            x0 = r.x + 8 + (70 if title else 0)
            w = (r.right - 8 - x0 - 4 * (len(items) - 1)) // len(items)
            for k, (label, action) in enumerate(items):
                out.append((pygame.Rect(x0 + k * (w + 4), y, w, ROW_H - 4), label, action, enabled, title))
            y += ROW_H
        return out

    def draw(self) -> None:
        app, scr, ref = self.app, self.app.screen, self.app.ref
        r = self.rect()
        pygame.draw.rect(scr, PANEL, r, border_radius=6)
        pygame.draw.rect(scr, ACCENT, r, 2, border_radius=6)
        head = (f"Reference image: {ref.path.name}  ({ref.size[0]} x {ref.size[1]})" if ref.loaded
                else "Reference image (to trace; never saved)")
        while len(head) > 10 and app.small.size(head)[0] > r.w - 20:
            head = head[:-5] + "..."
        app.text(head, (r.x + 10, r.y + 8), DIM, app.small)
        mouse = pygame.mouse.get_pos()
        titled = set()
        for cell, label, action, enabled, title in self.cells():
            if title and title not in titled:
                titled.add(title)
                app.text(title, (r.x + 12, cell.y + 4), TEXT if enabled else DIM)
            on = enabled and ((action == f"op{ref.opacity}") or (action == "move" and ref.moving))
            col = BTN_OFF if not enabled else ACCENT if on else BTN_HOT if cell.collidepoint(mouse) else BTN
            pygame.draw.rect(scr, col, cell, border_radius=4)
            fw = app.font.size(label)[0]
            app.text(label, (cell.centerx - fw // 2 if title else cell.x + 10, cell.y + 3), TEXT if enabled else DIM)
        pygame.draw.line(scr, GRID_LINE, (r.x + 8, r.y + 28), (r.right - 8, r.y + 28))

    def click(self, pos) -> None:
        for cell, _, action, enabled, _ in self.cells():
            if enabled and cell.collidepoint(pos):
                self.editor.image_action(action)
                return

    def open(self) -> None:
        self.app.popup = {"rect": self.rect(), "draw": self.draw, "click": self.click}
