from __future__ import annotations

from pathlib import Path

import pygame


class Button:
    MENU_W = 16             # the room a menu button's chevron takes on its right

    def __init__(self, label: str, action: str, enabled: bool = True, menu: bool = False):
        self.label, self.action, self.enabled = label, action, enabled
        self.menu = menu    # opens a dropdown: drawn with a chevron (pointing up while open)
        self.open = False   # its dropdown is showing (set by its panel before drawing)
        self.rect = pygame.Rect(0, 0, 0, 0)


def dim(c: tuple[int, int, int], k: float) -> tuple[int, int, int]:
    return int(c[0] * k), int(c[1] * k), int(c[2] * k)


def ink_for(c: tuple[int, int, int]) -> tuple[int, int, int]:
    """Black or white, whichever reads on top of color c."""
    return (0, 0, 0) if 0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2] > 128 else (255, 255, 255)


def save_png(surf: pygame.Surface, path: Path) -> None:
    """Saved as plain 24 bit RGB: a surface in the display's format can carry an unused alpha channel that SDL writes
    as 0, which viewers show as an empty (white) image."""
    flat = pygame.Surface(surf.get_size(), 0, 24)
    flat.blit(surf, (0, 0))
    pygame.image.save(flat, str(path))


def _clip_get() -> str:
    try:
        import pygame.scrap
        if not pygame.scrap.get_init():
            pygame.scrap.init()
        return pygame.scrap.get_text() or ""
    except Exception:
        return ""


def _clip_put(text: str) -> None:
    try:
        import pygame.scrap
        if not pygame.scrap.get_init():
            pygame.scrap.init()
        pygame.scrap.put_text(text)
    except Exception:
        pass


class TextEdit:
    """One line of editable text with a cursor and a selection (anchor .. cursor).
    Keys: Left / Right (Ctrl: a word), Home / End, Shift + any of those selects; Ctrl+A all; Backspace / Delete
    (Ctrl: a word); Ctrl+C / X / V the clipboard; typing replaces the selection."""

    def __init__(self, text: str = "", select_all: bool = False, limit: int = 400):
        self.text, self.limit = text, limit
        self.cursor = len(text)
        self.anchor = 0 if select_all else self.cursor
        self.scroll = 0                     # pixels of text hidden on the left (set by draw)

    # ---- selection ----

    @property
    def sel(self) -> tuple[int, int]:
        return min(self.anchor, self.cursor), max(self.anchor, self.cursor)

    def selected(self) -> str:
        a, b = self.sel
        return self.text[a:b]

    def move(self, to: int, extend: bool) -> None:
        self.cursor = max(0, min(len(self.text), to))
        if not extend:
            self.anchor = self.cursor

    def word_left(self, i: int) -> int:
        while i > 0 and not self.text[i - 1].isalnum():
            i -= 1
        while i > 0 and self.text[i - 1].isalnum():
            i -= 1
        return i

    def word_right(self, i: int) -> int:
        n = len(self.text)
        while i < n and not self.text[i].isalnum():
            i += 1
        while i < n and self.text[i].isalnum():
            i += 1
        return i

    # ---- editing ----

    def insert(self, s: str) -> None:
        s = "".join(ch for ch in s if ch.isprintable())
        a, b = self.sel
        s = s[:max(0, self.limit - (len(self.text) - (b - a)))]
        self.text = self.text[:a] + s + self.text[b:]
        self.move(a + len(s), False)

    def erase(self, back: bool, word: bool) -> None:
        a, b = self.sel
        if a == b:
            if back:
                a = self.word_left(a) if word else max(0, a - 1)
            else:
                b = self.word_right(b) if word else min(len(self.text), b + 1)
        self.text = self.text[:a] + self.text[b:]
        self.move(a, False)

    def key(self, e) -> bool:
        """Handle a KEYDOWN.  True when the text changed."""
        ctrl, shift, k = e.mod & pygame.KMOD_CTRL, bool(e.mod & pygame.KMOD_SHIFT), e.key
        before = self.text
        if k in (pygame.K_LEFT, pygame.K_RIGHT):
            a, b = self.sel
            if ctrl:
                self.move(self.word_left(self.cursor) if k == pygame.K_LEFT else self.word_right(self.cursor), shift)
            elif a != b and not shift:                  # collapse the selection to the side the arrow points
                self.move(a if k == pygame.K_LEFT else b, False)
            else:
                self.move(self.cursor + (-1 if k == pygame.K_LEFT else 1), shift)
        elif k in (pygame.K_HOME, pygame.K_UP, pygame.K_PAGEUP):
            self.move(0, shift)
        elif k in (pygame.K_END, pygame.K_DOWN, pygame.K_PAGEDOWN):
            self.move(len(self.text), shift)
        elif k == pygame.K_BACKSPACE:
            self.erase(True, bool(ctrl))
        elif k == pygame.K_DELETE:
            if shift and not ctrl:                      # Shift+Delete: cut
                _clip_put(self.selected())
            self.erase(False, bool(ctrl))
        elif ctrl and k == pygame.K_a:
            self.anchor, self.cursor = 0, len(self.text)
        elif ctrl and k in (pygame.K_c, pygame.K_INSERT):
            if self.selected():
                _clip_put(self.selected())
        elif ctrl and k == pygame.K_x:
            if self.selected():
                _clip_put(self.selected())
                self.erase(True, False)
        elif (ctrl and k == pygame.K_v) or (shift and k == pygame.K_INSERT):
            self.insert(_clip_get().replace("\r", "").replace("\n", " ").replace("\0", ""))
        elif not ctrl and e.unicode and e.unicode.isprintable():
            self.insert(e.unicode)
        return self.text != before

    # ---- mouse ----

    def index_at(self, font, x: int) -> int:
        """The cursor position nearest to x (pixels from where the text starts, scroll included)."""
        x += self.scroll
        best, best_d = 0, abs(x)
        for i in range(1, len(self.text) + 1):
            d = abs(font.size(self.text[:i])[0] - x)
            if d < best_d:
                best, best_d = i, d
        return best

    # ---- drawing ----

    def draw(self, surf, font, rect, color, sel_color, caret: bool = True) -> None:
        """The text in rect (one line, scrolled to keep the cursor in view), the selection highlighted."""
        cx = font.size(self.text[:self.cursor])[0]
        if cx - self.scroll > rect.w - 4:
            self.scroll = cx - rect.w + 4
        elif cx - self.scroll < 0:
            self.scroll = cx
        self.scroll = max(0, min(self.scroll, max(0, font.size(self.text)[0] - rect.w + 4)))
        surf.set_clip(rect)
        x0, y = rect.x - self.scroll, rect.y
        a, b = self.sel
        if a != b:
            sx, ex = font.size(self.text[:a])[0], font.size(self.text[:b])[0]
            pygame.draw.rect(surf, sel_color, (x0 + sx, y, ex - sx, font.get_height()))
        surf.blit(font.render(self.text, True, color), (x0, y))
        if caret:
            pygame.draw.line(surf, color, (x0 + cx, y), (x0 + cx, y + font.get_height() - 1), 2)
        surf.set_clip(None)
