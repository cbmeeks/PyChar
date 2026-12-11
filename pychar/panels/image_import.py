"""The bitmap tabs' Import Image window (Hi-Res and Multicolor Bitmap): how to fit and color a picture, then which.

A small window under the Import Image button (an App.popup that stays open while clicked in):
  Fitting     Fit, keep proportions / Stretch to fill / Fill and crop
  Dithering   None (flat: pixel art, logos) / Dithered (Floyd-Steinberg: photos)
  Choose Image...  closes it and asks for the file (PNG; other pictures pygame reads work too);  Cancel / Esc
The choices are remembered between sessions (history.json).  The conversion is bitmap_import.py's; the picture
replaces the open tab's bitmap (after asking, unless it is empty) as one undo step, and sets that bitmap's own
background.
"""
from __future__ import annotations

import os
from pathlib import Path

import pygame

from .. import bitmap_import, constants, filedialog
from ..constants import ACCENT, BTN, BTN_HOT, COLOR_NAMES, DIM, GRID_LINE, PANEL, TEXT
from ..model import MC_COLORS

WIDTH, ROW = 320, 26
PNG_FILTERS = [("PNG images (*.png)", "*.png *.PNG")] + filedialog.IMAGE_FILTERS
DITHERS = (("none", "None  (pixel art, logos)"), ("dither", "Dithered  (photos)"))


class ImageImportWindow:
    def __init__(self, map_panel):
        self.mp = map_panel
        self.app = map_panel.app

    @property
    def hires(self) -> bool:
        return self.app.on_hires

    @property
    def what(self) -> str:
        return "the hi-res bitmap" if self.hires else "the multicolor bitmap"

    # ---- the choices (remembered) ----

    @property
    def fit(self) -> str:
        v = self.app.history.value("mc_import_fit", "fit")
        return v if v in bitmap_import.FITS else "fit"

    @property
    def dither(self) -> bool:
        return self.app.history.value("mc_import_dither", "none") == "dither"

    # ---- layout ----

    def rect(self) -> pygame.Rect:
        b = self.mp.import_button.rect
        r = pygame.Rect(0, b.bottom + 4, WIDTH, 36 + 18 + 3 * ROW + 26 + 2 * ROW + 50)
        r.right = b.right
        sw = self.app.screen.get_width()
        r.x = max(8, min(r.x, sw - 8 - r.w))
        return r

    def items(self) -> list[tuple[pygame.Rect, str, str, bool]]:
        """(rect, label, action, chosen) for the radio rows and the buttons."""
        r = self.rect()
        out = []
        y = r.y + 36 + 18
        for f in bitmap_import.FITS:
            out.append((pygame.Rect(r.x + 10, y, r.w - 20, ROW - 2), bitmap_import.FIT_NAMES[f], "fit:" + f,
                        self.fit == f))
            y += ROW
        y += 26
        for key, label in DITHERS:
            out.append((pygame.Rect(r.x + 10, y, r.w - 20, ROW - 2), label, "dither:" + key,
                        self.dither == (key == "dither")))
            y += ROW
        y += 12
        bw = (r.w - 30) // 2
        out.append((pygame.Rect(r.x + 10, y, bw, 30), "Choose Image...", "choose", False))
        out.append((pygame.Rect(r.right - 10 - bw, y, bw, 30), "Cancel", "cancel", False))
        return out

    # ---- drawing / input ----

    def draw(self) -> None:
        app, scr = self.app, self.app.screen
        r = self.rect()
        pygame.draw.rect(scr, PANEL, r, border_radius=6)
        pygame.draw.rect(scr, ACCENT, r, 2, border_radius=6)
        app.text("Import Image", (r.x + 12, r.y + 8), TEXT)
        app.text("to " + self.what, (r.x + 12 + app.font.size("Import Image ")[0], r.y + 10), DIM, app.small)
        pygame.draw.line(scr, GRID_LINE, (r.x + 8, r.y + 34), (r.right - 8, r.y + 34))
        items = self.items()
        app.text("Fitting", (r.x + 12, items[0][0].y - 18), DIM, app.small)
        app.text("Dithering", (r.x + 12, items[3][0].y - 18), DIM, app.small)
        mouse = pygame.mouse.get_pos()
        for cell, label, action, chosen in items:
            hot = cell.collidepoint(mouse)
            if action in ("choose", "cancel"):
                pygame.draw.rect(scr, BTN_HOT if hot else ACCENT if action == "choose" else BTN, cell, border_radius=4)
                fw = app.font.size(label)[0]
                app.text(label, (cell.centerx - fw // 2, cell.y + 5), TEXT)
                continue
            if hot:
                pygame.draw.rect(scr, BTN, cell, border_radius=4)
            c = (cell.x + 14, cell.centery)
            pygame.draw.circle(scr, ACCENT if chosen else DIM, c, 7, 2)
            if chosen:
                pygame.draw.circle(scr, ACCENT, c, 3)
            app.text(label, (cell.x + 30, cell.y + 3), TEXT if chosen else DIM)

    def click(self, pos) -> None:
        h = self.app.history
        for cell, _, action, _ in self.items():
            if not cell.collidepoint(pos):
                continue
            if action.startswith("fit:"):
                h.put("mc_import_fit", action[4:])
            elif action.startswith("dither:"):
                h.put("mc_import_dither", action[7:])
            elif action == "choose":
                self.app.popup = None
                self.ask()
            elif action == "cancel":
                self.app.popup = None
            return

    def open(self) -> None:
        app = self.app
        if app.popup is not None and app.popup.get("owner") is self:
            app.popup = None                        # a second click on the button closes it
            return
        app.popup = {"rect": self.rect(), "draw": self.draw, "click": self.click, "stay": True, "owner": self}
        app.status = "Import Image: pick how to fit and color the picture, then Choose Image..."

    # ---- the import ----

    def ask(self) -> None:
        app = self.app
        start = app.history.folder("mc_import_dir", app.last_image_dir)
        what = self.what
        app.ask_file(lambda: filedialog.ask_open(f"Import an image to {what}", start, PNG_FILTERS),
                     self.chosen,
                     lambda: app.prompt(f"Image to convert to {what} (PNG)", str(start) + os.sep,
                                        lambda t: self.chosen(Path(os.path.expanduser(t))) if t
                                        else "Enter a file name"))

    def chosen(self, path: Path) -> str | None:
        """Convert the picture at path and put it in the open tab's bitmap (asking first unless that is empty).
        An error message (also shown) when it can't be read."""
        app, cs = self.app, self.app.set
        path = Path(path)
        src, err = bitmap_import.load(path)
        if src is None:
            app.warn(err)
            return err
        app.history.remember("mc_import_dir", path.parent)
        fit, dither = self.fit, self.dither
        hires, what = self.hires, self.what
        rows = bitmap_import.fitted(src, fit, hires)
        palette = [tuple(c) for c in constants.C64]
        if hires:
            bitmap, colors, bg, stats = bitmap_import.convert_hires(rows, palette, dither)
        else:
            bitmap, screen, colorram, bg, stats = bitmap_import.convert(rows, palette, dither)
        w, h = src.get_size()

        def put() -> None:
            if hires:
                cs.bitmap[:] = bitmap
                cs.bitmap_colors[:] = colors
                cs.bitmap_bg = bg
            else:
                cs.mc_bitmap[:] = bitmap
                cs.mc_screen[:] = screen
                cs.mc_colorram[:] = colorram
                cs.mc_bg = bg
            app.mark()
            over = stats["cells_over"]
            app.status = (f"Imported {path.name} ({w} x {h}, {bitmap_import.FIT_NAMES[fit].lower()}"
                          f"{', dithered' if dither else ''}): background {COLOR_NAMES[bg]} ({bg})"
                          + (f";  {over} cells had more than {n} colors (the nearest kept)" if over else
                             f";  every cell fit in {n} colors"))

        n = 2 if hires else 4
        dflt = MC_COLORS[0] << 4 | MC_COLORS[1]
        empty = (not any(cs.bitmap) and set(cs.bitmap_colors) == {1} if hires else
                 not any(cs.mc_bitmap) and set(cs.mc_screen) == {dflt} and set(cs.mc_colorram) == {MC_COLORS[2]})
        if empty:
            put()
        else:
            app.confirm([f"Replace {what} with {path.name}?  (Undo brings it back.)"], put)
        return None
