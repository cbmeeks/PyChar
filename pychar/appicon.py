"""PyChar's own icon, drawn in code (no image file in the repository): a C64 screen (light blue border, blue paper)
showing the letter A as a big 8 x 8 char on its pixel grid, and in front of it a 2 x 2 tile of multicolor chars.
Used for the window icon and, written as PNGs by install_desktop.py, for the desktop launcher.

Write it:  python3 -m pychar.appicon out.png [size]
"""
from __future__ import annotations

import sys
from pathlib import Path

import pygame

# The C64's own 'A' (character ROM, screen code 1)
LETTER = [0x18, 0x3C, 0x66, 0x7E, 0x66, 0x66, 0x66, 0x00]
# The tile: 2 x 2 multicolor chars as a game would use them, grass over bricks; fat pixels (8 across, 16 down).
# . paper (the mortar)  g green  l light green  o orange
TILE = [
    "gggggggg",
    "gglggglg",
    "gggggggg",
    "g.gg.gg.",
    "oooo.ooo",
    "oooo.ooo",
    "oooo.ooo",
    "........",
    "oo.oooo.",
    "oo.oooo.",
    "oo.oooo.",
    "........",
    "oooo.ooo",
    "oooo.ooo",
    "oooo.ooo",
    "........",
]
INK = {"g": (92, 196, 84), "l": (170, 240, 150), "o": (222, 128, 60)}
BACK = (36, 36, 46)             # the theme's panel, a little darker
BORDER = (134, 122, 222)        # the C64's light blue border
PAPER = (64, 49, 141)           # ... and its blue screen
GRID = (84, 70, 170)
LETTER_INK = (150, 140, 240)    # light blue text on blue, as the C64 starts up
SHADOW = (14, 10, 40, 150)


def make_icon(size: int = 256) -> pygame.Surface:
    """The icon, size x size, with a transparent outside (rounded corners)."""
    s = 256                                             # drawn at 256, then scaled
    surf = pygame.Surface((s, s), pygame.SRCALPHA)
    pygame.draw.rect(surf, BACK, (6, 6, s - 12, s - 12), border_radius=48)
    pygame.draw.rect(surf, BORDER, (22, 22, s - 44, s - 44), border_radius=26)
    screen = pygame.Rect(40, 40, s - 80, s - 80)        # 176 x 176
    pygame.draw.rect(surf, PAPER, screen, border_radius=10)

    cell = 16                                           # the big char: 8 x 8 cells of 16 pixels
    gx, gy = screen.x + 6, screen.y + 6
    for y, row in enumerate(LETTER):
        for x in range(8):
            if row >> (7 - x) & 1:
                surf.fill(LETTER_INK, (gx + x * cell, gy + y * cell, cell, cell))
    for k in range(9):
        pygame.draw.line(surf, GRID, (gx + k * cell, gy), (gx + k * cell, gy + 8 * cell), 1)
        pygame.draw.line(surf, GRID, (gx, gy + k * cell), (gx + 8 * cell, gy + k * cell), 1)

    fw, fh = 10, 5                                      # the tile: fat pixels 10 x 5, 80 x 80 in all,
                                                    # in the corner the A leaves empty
    tile = pygame.Rect(s - 26 - 8 * fw, s - 26 - 16 * fh, 8 * fw, 16 * fh)
    shadow = pygame.Surface((tile.w + 16, tile.h + 16), pygame.SRCALPHA)
    pygame.draw.rect(shadow, SHADOW, shadow.get_rect(), border_radius=10)
    surf.blit(shadow, (tile.x - 2, tile.y + 4))
    pygame.draw.rect(surf, (250, 250, 250), tile.inflate(12, 12), border_radius=8)
    surf.fill(PAPER, tile)
    for y, row in enumerate(TILE):
        for x, ch in enumerate(row):
            if ch != ".":
                surf.fill(INK[ch], (tile.x + x * fw, tile.y + y * fh, fw, fh))
    return surf if size == s else pygame.transform.smoothscale(surf, (size, size))


def save_icon(path: Path, size: int = 256) -> None:
    pygame.image.save(make_icon(size), str(path))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    pygame.init()
    save_icon(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 256)
