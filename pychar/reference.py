"""The reference image: a picture shown faded under the editor's grid, to trace.

It is for reference only: the image (in memory and on disk) is never changed, and it is never saved with the project
(it stays when another project is opened).  Its placement is locked to the editor's grid, not to the screen:
  ox, oy   where the image's top-left corner is, in hi-res pixels from the layout's top-left
  k        the size of one image pixel in hi-res pixels (1 = one image pixel per hi-res pixel)
so zooming the grid, resizing the window or going to another char keeps it lined up with the drawing.  The Char Set
Sets and Tile Sets views each keep their own placement (their grids differ in size); a view starts with the image
fitted into its grid.

Self test:  python3 -m pychar.reference --selftest
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import pygame

MIN_K, MAX_K = 1 / 64, 16       # an image pixel: 1/64 to 16 hi-res pixels
OPACITIES = (0.25, 0.5, 0.75, 1.0)


class Reference:
    def __init__(self):
        self.surface: pygame.Surface | None = None
        self.path: Path | None = None
        self.visible = True
        self.opacity = 0.5
        self.moving = False                 # Move Image mode: left drag pans, the wheel zooms, arrows nudge
        self.xf: dict[str, list[float]] = {}    # view -> [ox, oy, k]
        self._cache: tuple | None = None    # (key, piece, pos)

    @property
    def loaded(self) -> bool:
        return self.surface is not None

    @property
    def shown(self) -> bool:
        return self.surface is not None and self.visible

    @property
    def size(self) -> tuple[int, int]:
        return self.surface.get_size() if self.surface else (0, 0)

    def load(self, path: Path) -> str | None:
        """Load an image (PNG, JPG, GIF (first frame), BMP, TGA, ...).  On failure the old image stays and the error
        message is returned."""
        try:
            img = pygame.image.load(str(path))
        except (pygame.error, OSError, FileNotFoundError) as e:
            return f"Cannot load {Path(path).name}: {e}"
        try:
            img = img.convert_alpha() if img.get_alpha() is not None or img.get_flags() & pygame.SRCALPHA \
                else img.convert()
        except pygame.error:
            pass                            # no display (tests): keep it as loaded
        self.surface, self.path = img, Path(path)
        self.visible, self.moving = True, False
        self.xf.clear()                     # every view starts fitted again
        self._cache = None
        return None

    def remove(self) -> None:
        self.surface = self.path = None
        self.moving = False
        self.xf.clear()
        self._cache = None

    # ---- placement ----

    def fit(self, lay_px: tuple[int, int]) -> list[float]:
        """The whole image inside the layout (lay_px: its size in hi-res pixels), centered."""
        (w, h), (iw, ih) = lay_px, self.size
        k = max(MIN_K, min(MAX_K, w / iw, h / ih))
        return [(w - iw * k) / 2, (h - ih * k) / 2, k]

    def get(self, view: str, lay_px: tuple[int, int]) -> list[float]:
        if view not in self.xf:
            self.xf[view] = self.fit(lay_px)
        return self.xf[view]

    def reset(self, view: str, lay_px: tuple[int, int], fit: bool) -> None:
        self.xf[view] = self.fit(lay_px) if fit else [0.0, 0.0, 1.0]

    def pan(self, view: str, lay_px, dx: float, dy: float, zoom: int) -> None:
        """Move by a screen distance at the editor's zoom."""
        t = self.get(view, lay_px)
        t[0] += dx / zoom
        t[1] += dy / zoom

    def nudge(self, view: str, lay_px, dx: float, dy: float) -> None:
        """Move by hi-res pixels."""
        t = self.get(view, lay_px)
        t[0] += dx
        t[1] += dy

    def zoom_at(self, view: str, lay_px, pos, canvas: pygame.Rect, zoom: int, factor: float) -> None:
        """Scale the image by factor, keeping the point under the screen position pos where it is."""
        t = self.get(view, lay_px)
        px, py = (pos[0] - canvas.x) / zoom, (pos[1] - canvas.y) / zoom      # in hi-res pixels
        u, v = (px - t[0]) / t[2], (py - t[1]) / t[2]                        # in image pixels
        t[2] = max(MIN_K, min(MAX_K, t[2] * factor))
        t[0], t[1] = px - u * t[2], py - v * t[2]

    # ---- drawing ----

    def render(self, view: str, lay_px, canvas: pygame.Rect, zoom: int) -> tuple[pygame.Surface, tuple[int, int]] | None:
        """The part of the image inside the canvas, scaled for the screen and faded: (piece, screen position), or None
        when none of it is in view.  Only the visible part is scaled, so a big image at a big zoom stays cheap."""
        if not self.shown or zoom <= 0:
            return None
        ox, oy, k = self.get(view, lay_px)
        key = (id(self.surface), ox, oy, k, tuple(canvas), zoom, self.opacity)
        if self._cache is not None and self._cache[0] == key:
            return self._cache[1]
        s = k * zoom                                        # screen pixels per image pixel
        x0, y0 = canvas.x + ox * zoom, canvas.y + oy * zoom
        iw, ih = self.size
        u0 = max(0, math.floor((canvas.x - x0) / s))
        v0 = max(0, math.floor((canvas.y - y0) / s))
        u1 = min(iw, math.ceil((canvas.right - x0) / s))
        v1 = min(ih, math.ceil((canvas.bottom - y0) / s))
        if u1 <= u0 or v1 <= v0:
            result = None
        else:
            src = self.surface.subsurface((u0, v0, u1 - u0, v1 - v0))
            dx, dy = round(x0 + u0 * s), round(y0 + v0 * s)
            dw, dh = max(1, round(x0 + u1 * s) - dx), max(1, round(y0 + v1 * s) - dy)
            if s >= 1 or src.get_bitsize() < 24:
                piece = pygame.transform.scale(src, (dw, dh))           # pixel art stays crisp
            else:
                piece = pygame.transform.smoothscale(src, (dw, dh))     # a photo made smaller stays smooth
            if self.opacity < 1:
                piece.set_alpha(round(self.opacity * 255))
            result = (piece, (dx, dy))
        self._cache = (key, result)
        return result

    def draw(self, screen: pygame.Surface, view: str, lay_px, canvas: pygame.Rect, zoom: int) -> None:
        r = self.render(view, lay_px, canvas, zoom)
        if r is not None:
            old = screen.get_clip()
            screen.set_clip(canvas.clip(old) if old else canvas)
            screen.blit(*r)
            screen.set_clip(old)


# ---- self test ------------------------------------------------------------------------------------

def _selftest() -> int:
    import os
    import tempfile
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    pygame.init()
    pygame.display.set_mode((64, 64))
    img = pygame.Surface((48, 21))
    img.fill((10, 20, 30))
    img.fill((200, 0, 0), (0, 0, 4, 4))
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "ref.png"
        pygame.image.save(img, str(p))
        disk = p.read_bytes()
        ref = Reference()
        assert ref.load(Path(td) / "missing.png") and not ref.loaded
        assert ref.load(p) is None and ref.size == (48, 21) and ref.visible
        before = pygame.image.tobytes(ref.surface, "RGBA")
        lay = (24, 21)                                          # one sprite
        assert ref.get("sprites", lay) == [0.0, 5.25, 0.5]     # fitted: 48 wide into 24, centered vertically
        canvas = pygame.Rect(100, 50, 24 * 10, 21 * 10)
        ref.reset("sprites", lay, fit=False)
        assert ref.get("sprites", lay) == [0.0, 0.0, 1.0]
        pos = (100 + 75, 50 + 33)
        t0 = list(ref.get("sprites", lay))
        u = ((pos[0] - 100) / 10 - t0[0]) / t0[2]
        ref.zoom_at("sprites", lay, pos, canvas, 10, 1.1)
        t = ref.get("sprites", lay)
        assert abs(t[0] + u * t[2] - (pos[0] - 100) / 10) < 1e-9 and abs(t[2] - 1.1) < 1e-9   # fixed point
        ref.reset("sprites", lay, fit=False)
        ref.pan("sprites", lay, 20, -10, 10)
        ref.nudge("sprites", lay, 1, 1)
        assert ref.get("sprites", lay) == [3.0, 0.0, 1.0]
        piece, at = ref.render("sprites", lay, canvas, 10)
        assert at == (130, 50) and piece.get_size() == (210, 210)   # clipped to the canvas (48 px wide image)
        assert ref.render("sprites", lay, canvas, 10)[0] is piece   # cached
        ref.xf["sprites"] = [-300.0, -100.0, 16.0]                  # huge: only the visible piece is scaled
        piece, at = ref.render("sprites", lay, canvas, 40)
        assert piece.get_width() <= canvas.w + 2 * 16 * 40 and piece.get_height() <= canvas.h + 2 * 16 * 40
        ref.xf["sprites"] = [500.0, 0.0, 1.0]                       # out of view
        assert ref.render("sprites", lay, canvas, 10) is None
        ref.xf["sprites"] = [0.0, 0.0, 1.0]
        ref.opacity = 0.25
        assert ref.render("sprites", lay, canvas, 10)[0].get_alpha() == 64
        ref.visible = False
        assert ref.render("sprites", lay, canvas, 10) is None
        assert "tiles" not in ref.xf and ref.get("tiles", (48, 42))[2] == 1.0       # each view: its own placement
        assert pygame.image.tobytes(ref.surface, "RGBA") == before and p.read_bytes() == disk   # never changed
        ref.remove()
        assert not ref.loaded and not ref.xf
    print("reference selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
