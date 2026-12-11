"""Center panel: the Char Editor, the magnified char grid and its toolbar (the preview is in the right panel).

The editor shows a Layout: one char in the Char Set view, or the current tile's W x H chars in the Tile Set view
(drawing there edits the chars themselves, so every tile that uses one of them changes too).  The zoom is the size
of one hi-res pixel in screen pixels.  The largest zoom is whatever makes the whole layout fit the panel, recomputed
every frame; the editor starts at that largest zoom and stays there when the window is resized, until the user zooms
out.

A char's mode is bit 3 of its char color (model.py): hi-res or multicolor; the color itself is always 0-7.  Drawing
with Multicolor 1 / 2 in a hi-res char switches it to multicolor first (one undo step with the drawing).

The Image menu (image_menu.py) puts a reference image under the grid to trace (reference.py).  Space toggles Move
Image; middle drag and Ctrl+wheel move / zoom it at any time.  The Coloring menu (color_menu.py) picks where the char
color comes from: Per Project, Per Tile or Per Char.

The toolbar's Char Editor / Map Editor / Anim Set buttons switch the workspace.  In the Anim Set workspace only the
toolbar is drawn here (its char buttons grayed out); the animation editor (anim_panel.py) takes the space below.  In
the Map Editor workspace the toolbar and the drawing tools stay (no PETSCII, no edit column; Hi-res, Multicolor and
Image grayed out; Zoom, Grid and Clear act on the screen / tile map) and the map editor (map_panel.py) takes the rest.

Left of the grid: the drawing tools (grouped under dividers: pens and the airbrush, line, rectangles, circles, fill,
PETSCII; clicking the selected airbrush again opens a side window with its spray size slider, 4 x 4 to 24 x 24),
then the edit column (transform.py): scroll (wrapping), flip, rotate, mirror and tuck.  In the Tile Set view they act
on the whole tile when its chars share one mode, else on the current char.  Rotate, mirror and tuck are folded:
clicking one shows its buttons in a row to its right.  Rotate's options: Apply to current, or Add as a new copy (a
turned copy of the char inserted after it, or a new tile after the current tile made of turned copies of its chars).

PETSCII opens a window of the C64's own characters (petscii.py: read from VICE's character ROM), both sets: clicking
one stamps it into the current char, as hi-res in its char color.  With Insert and advance checked, the next char
(the next cell of the tile in the Tile Set view) is selected after each stamp, to fill a range of chars one click at a
time.

In the Tile Set view a click makes the char under it current (the colors and mode buttons act on it); Ctrl+click
does only that, without drawing.

Under the grid: the Attributes row, 16 squares 0-F (CharPad's materials, model.py).  The current char's attribute is
highlighted (other values held by the selected chars are outlined); clicking a square sets it for the selected chars
(in the Tile Set view: the current char of the tile).  Its L1 byte (MMMM:CCCC) is shown on the right.
"""
from __future__ import annotations

import math
import random

import pygame

from .. import constants, petscii, transform
from ..constants import ACCENT, BTN, BTN_HOT, CHAR_H, CHAR_W, DIM, GRID_LINE, PANEL, TEXT, UI_BG, WARN
from ..icons import icon
from ..model import PEN_BG, PEN_CHAR, PEN_MC1, PEN_MC2, Char, CharSet, CharView, COLORING_NAMES
from ..widgets import Button, dim
from .base import Panel
from .color_menu import ColorMenu
from .image_menu import ImageMenu


class EditorPanel(Panel):
    TOOL_H = 64                 # toolbar strip, one row of buttons
    MARGIN = 16
    MIN_ZOOM = 2
    STRIP_W = 60                # the drawing tools' column on the left, between the colors and the grid (the edit
                                # column(s) are as wide, to its right)
    GROUP_SEP = 17              # the edit column's space between groups (a divider line in the middle)
    ICON_BTN = 44
    ATTR_SQ, ATTR_GAP = 26, 4   # the Attributes squares under the grid (smaller when the panel is narrow)
    ATTR_MIN = 18               # below this, the 16 squares wrap onto two rows of 8
    ATTR_CAPTION = 20           # the caption line above them: "Attributes", the L1 byte
    ANGLE_W = 54                # the Rotate row's angle buttons (text: "315°")
    OPTION_H = 26               # the Rotate options' rows
    ROT_TIPS = {"rot_custom": "Rotate by any angle: type it in (negative turns counter-clockwise)",
                "rot_apply": "Rotating changes the current char (the whole tile in the Tile Set view)",
                "rot_add": "Rotating adds a turned copy: after the current char, or (Tile Set view) a new tile after "
                           "the current one, made of turned copies of its chars"}
    GROUP_GAP = 21              # space (with a separator line) between toolbar button groups
    TOOLS = {"draw": ("pen", "Pen: single pixels (D)"), "draw2": ("pen2", "Thick pen: 2x2 marks (T)"),
             "air": ("air", "Airbrush: hold to spray single pixels (A); click again for the spray size"),
             "line": ("line", "Line: drag from end to end (L)"),
             "rect": ("rect", "Rectangle: drag from corner to corner, Shift: square (R)"),
             "rectf": ("rectf", "Filled rectangle: drag from corner to corner, Shift: square (Shift+R)"),
             "circle": ("circle", "Circle: drag the box it fits in, Shift: round (C)"),
             "circlef": ("circlef", "Filled circle: drag the box it fits in, Shift: round (Shift+C)"),
             "fill": ("fill", "Fill (F)")}
    TOOL_GROUPS = (("draw", "draw2", "air"), ("line",), ("rect", "rectf"), ("circle", "circlef"), ("fill",),
                   ("petscii",), ("anim",), ("colorbrush",))
    PET_TIP = "PETSCII: stamp a C64 character into the char (click to show / hide)"
    ANIM_TIP = "Animation: paint with an animation (click to show / hide the list)"
    BRUSH_TIP = ("Color brush: while on, every tool recolors the cells it touches with the pen's color instead of "
                 "drawing pixels (right click picks up a cell's color)")
    PET_ZOOM, PET_GAP = 3, 4    # the PETSCII window: glyphs at 3x, 4 pixels apart, 16 x 16 of them
    AIR_MIN, AIR_MAX = 4, 24    # the airbrush's spray size in hi-res pixels (square: 4 x 4 to 24 x 24)
    AIR_TRACK = 220             # its size slider's length
    NAMES = {"draw": "pen", "draw2": "thick pen", "air": "airbrush", "line": "line", "rect": "rectangle",
             "rectf": "filled rectangle",
             "circle": "circle", "circlef": "filled circle", "fill": "fill"}
    SHAPES = ("line", "rect", "rectf", "circle", "circlef")     # dragged from one point to another, drawn on release
    BOXES = ("rect", "rectf", "circle", "circlef")              # shapes that fill the box dragged out
    FOLDS = {"rotate": "Rotate: turn clockwise (click to show / hide the angles and options)",
             "mirror": "Mirror: one half, mirrored, onto the other (click to show / hide X, Y)",
             "tuck": "Tuck: one half moves 1 pixel toward the middle (click to show / hide right, left, top, bottom)"}

    def __init__(self, app):
        super().__init__(app)
        self.zoom = 0
        self.tool_h = self.TOOL_H               # grows when the buttons wrap onto a second row
        self.at_max = True                      # follow the largest zoom (the default, and after zooming to it)
        self.grid = True
        self.canvas = pygame.Rect(0, 0, 0, 0)   # where the grid is on screen
        self.max_zoom = 1
        self.stroke: int | None = None          # the pen painting while a button is held (PEN_*)
        self.last_cell: tuple[int, int] | None = None
        self.changed = False                    # the stroke changed something (one undo step on release)
        self.shape: tuple[tuple[int, int], tuple[int, int]] | None = None  # line / rectangle being dragged
        self.tool_buttons = [Button(label, action) for action, (_, label) in self.TOOLS.items()]
        self.tool_buttons.append(Button(self.PET_TIP, "petscii"))   # not a tool: it opens the PETSCII window
        self.tool_buttons.append(Button(self.ANIM_TIP, "anim"))     # the Map Editor's: opens the animation list
        self.tool_buttons.append(Button(self.BRUSH_TIP, "colorbrush"))  # the Hi-Res Bitmap's: a mode for the tools
        self.pet_set = 0                        # the PETSCII window: the glyph set shown (petscii.SET_NAMES)
        self.pet_advance = False                # "Insert and advance...": go to the next char after a stamp
        self.pet_cells: list[tuple[pygame.Rect, int]] = []     # (rect, screen code) of every glyph
        self.pet_set_buttons = [Button(name, str(k)) for k, name in enumerate(petscii.SET_NAMES)]
        self.pet_check = pygame.Rect(0, 0, 0, 0)               # the checkbox row
        self._pet_sheet: tuple[tuple, pygame.Surface] | None = None    # (key, 256 glyphs at 1:1)
        self.edit_groups: list[list[Button]] = []
        self.fold_buttons: dict[str, list[Button]] = {}   # a folded group's buttons, shown when it is open
        for group in transform.GROUPS:
            buttons = [Button(transform.OPS[a][1], a) for a in group]
            key = group[0].split("_")[0]
            if key in self.FOLDS:
                self.fold_buttons[key] = buttons
                self.edit_groups.append([Button(self.FOLDS[key], key)])
            else:
                self.edit_groups.append(buttons)
            if group[0] == "flip_x":                    # Rotate: folded, right under Flip
                self.edit_groups.append([Button(self.FOLDS["rotate"], "rotate")])
                self.fold_buttons["rotate"] = ([Button(f"{a}°", f"rot_{a}") for a in transform.ANGLES]
                                               + [Button("Any°", "rot_custom")])
        self.rot_options = [Button("Apply to current", "rot_apply"), Button("Add as a new copy", "rot_add")]
        self.rot_mode = "rot_apply"
        self.rot_last = "30"                    # the last custom angle typed
        self.rot_origins: dict[tuple, tuple[list[list[int]], float]] = {}   # a rotated picture -> (the picture
        # it was turned from, the total angle): keyed by its pixels, so it holds only while it is unedited
        self.rot_sep: tuple[int, int, int] = (0, 0, 0)
        self.edit_buttons = [b for group in self.edit_groups for b in group]
        self.open_fold: str | None = None       # the folded group showing its buttons (until clicked again)
        self.fold_rect = pygame.Rect(0, 0, 0, 0)  # the open group's backing, over the grid
        self.edit_dividers: list[tuple[int, int, int]] = []
        self.tool_dividers: list[tuple[int, int, int]] = []
        self.air_w = 6                          # the airbrush's spray size in hi-res pixels (square)
        self.air_track = pygame.Rect(0, 0, 0, 0)
        self.air_drag = False
        self.strip_w = self.STRIP_W * 2
        self.buttons = [Button("Hi-res", "hires"), Button("Multicolor", "multi"),
                        Button("Zoom -", "zoom_out"), Button("Zoom +", "zoom_in"),
                        Button("Coloring", "coloring", menu=True), Button("Grid", "grid"),
                        Button("Image", "image", menu=True), Button("Clear", "clear"),
                        Button("Char Editor", "ws_char"), Button("Map Editor", "ws_map"),
                        Button("Anim Set", "ws_anim")]
        self.color_button = self.buttons[4]
        self.color_menu = ColorMenu(self)
        self.image_button = self.buttons[6]
        self.image_menu = ImageMenu(self)
        self.panning: tuple[int, int] | None = None   # the reference image being dragged: the last mouse position
        self.work = pygame.Rect(0, 0, 0, 0)     # the area right of the tools and below the toolbar
        self.group_starts = (2, 4, 8)           # mode | zoom | the rest | the workspace buttons (centered in the
                                                # room left on their row)
        self.separators: list[tuple[int, int]] = []
        self.attr_rects: list[pygame.Rect] = []     # the Attributes squares 0-F (empty while they are hidden)
        self.attr_cols, self.attr_sq, self.attr_h = 16, self.ATTR_SQ, 0     # their layout (fit() sets it)

    @property
    def no_tiles(self) -> bool:
        """The Tile Set view with no tiles yet: nothing to edit."""
        return self.app.view == "tiles" and not self.app.set.tiles

    @property
    def lay(self) -> Layout:
        """What the editor shows now: the current char, or the current tile in the Tile Set view."""
        app, cs = self.app, self.app.set
        if app.view == "tiles" and cs.tiles:
            return Layout(cs, cs.tiles[app.tile].chars, cs.tile_w, cs.tile_h, app.tile)
        return Layout(cs, [app.cur], 1, 1, app.ctx_tile)

    def menu_open(self, menu) -> bool:
        """The toolbar dropdown (Image / Coloring menu) is the popup showing now."""
        pop = self.app.popup
        return pop is not None and pop["click"] == menu.click

    # ---- the tool columns ----

    def layout_strip(self) -> None:
        """Place the edit buttons in columns right of the drawing tools, group by group under dividers; a group
        that doesn't fit below the last one starts a new column.  Sets strip_w, the width of all the columns."""
        r = self.rect
        top, bottom = r.y + self.tool_h + 8, r.bottom - 8
        step = self.ICON_BTN + 8
        by, by0 = top, (self.STRIP_W - self.ICON_BTN) // 2
        self.tool_dividers = []
        on_map = self.app.workspace == "map"
        hires = self.app.on_bitmap                          # (either bitmap tab)
        # no PETSCII on the map (chars are painted whole), animations are painted on the map only (not on the
        # bitmap: there the film strip is grayed out), the color brush is the bitmap's
        hidden = {"petscii"} if on_map else {"anim"}
        if not hires:
            hidden.add("colorbrush")
        for b in self.tool_buttons:
            b.enabled = not (hires and b.action == "anim")
        if hires and self.open_fold == "anim":
            self.open_fold = None
        for group in self.TOOL_GROUPS:
            if len(group) == 1 and group[0] in hidden:
                for b in self.tool_buttons:
                    if b.action == group[0]:
                        b.rect = pygame.Rect(0, 0, 0, 0)
                continue
            for b in self.tool_buttons:
                if b.action in group:
                    b.rect = pygame.Rect(r.x + by0, by, self.ICON_BTN, self.ICON_BTN)
                    by += step
            self.tool_dividers.append((r.x + 6, r.x + self.STRIP_W - 6, by + self.GROUP_SEP // 2 - 4))
            by += self.GROUP_SEP
        if on_map:                                          # no edit column on the map
            for b in self.edit_buttons:
                b.rect = pygame.Rect(0, 0, 0, 0)
            self.edit_dividers = []
            self.strip_w = self.STRIP_W
            self.fold_rect = pygame.Rect(0, 0, 0, 0)
            if self.open_fold not in (None, "air", "anim"):
                self.open_fold = None
            if self.open_fold is None:
                return
            parent = next(b for b in self.tool_buttons if b.action == self.open_fold)
            if self.open_fold == "anim":
                self.fold_rect = self.app.map_panel.layout_anim_list(parent.rect.right + 14, parent.rect.y)
            else:
                self.layout_air(parent.rect.right + 14, parent.rect.y)
            return
        col, y = 1, top
        self.edit_dividers = []
        for group in self.edit_groups:
            need = len(group) * step - 8
            if y > top:
                if y + self.GROUP_SEP + need > bottom:
                    col, y = col + 1, top
                else:
                    x0 = r.x + col * self.STRIP_W + 6
                    self.edit_dividers.append((x0, x0 + self.STRIP_W - 12, y + self.GROUP_SEP // 2 - 4))
                    y += self.GROUP_SEP
            x = r.x + col * self.STRIP_W + (self.STRIP_W - self.ICON_BTN) // 2
            for b in group:
                b.rect = pygame.Rect(x, y, self.ICON_BTN, self.ICON_BTN)
                y += step
        self.strip_w = (col + 1) * self.STRIP_W
        self.fold_rect = pygame.Rect(0, 0, 0, 0)
        if self.open_fold is None:
            return
        parent = next(b for b in self.edit_buttons + self.tool_buttons if b.action == self.open_fold)
        x, y = parent.rect.right + 14, parent.rect.y
        row = self.fold_buttons.get(self.open_fold, [])
        if self.open_fold == "petscii":
            self.layout_petscii(x, y)
            return
        if self.open_fold == "air":
            self.layout_air(x, y)
            return
        if self.open_fold == "rotate":                  # angles | custom, the options below
            for b in row[:-1]:
                b.rect = pygame.Rect(x, y, self.ANGLE_W, self.ICON_BTN)
                x += self.ANGLE_W + 6
            x += self.GROUP_SEP - 6
            self.rot_sep = (x - self.GROUP_SEP // 2, y + 4, y + self.ICON_BTN - 4)
            row[-1].rect = pygame.Rect(x, y, self.ANGLE_W, self.ICON_BTN)
            oy = y + self.ICON_BTN + 14
            for b in self.rot_options:
                b.rect = pygame.Rect(row[0].rect.x, oy, row[-1].rect.right - row[0].rect.x, self.OPTION_H)
                oy += self.OPTION_H + 4
            parts = row + self.rot_options
        else:
            for b in row:
                b.rect = pygame.Rect(x, y, self.ICON_BTN, self.ICON_BTN)
                x += step
            parts = row
        box = parts[0].rect.unionall([b.rect for b in parts[1:]]).inflate(12, 12)
        W, H = self.app.screen.get_size()               # keep it on screen (it may reach over the panels)
        dx = min(0, W - 8 - box.right)
        dy = min(0, H - 36 - box.bottom)
        for b in parts:
            b.rect.move_ip(dx, dy)
        if self.open_fold == "rotate":
            self.rot_sep = (self.rot_sep[0] + dx, self.rot_sep[1] + dy, self.rot_sep[2] + dy)
        self.fold_rect = box.move(dx, dy)

    def layout_air(self, x: int, y: int) -> None:
        """The airbrush's spray size, right of its button: a label over a slider."""
        self.air_track = pygame.Rect(x + 10, y + 36, self.AIR_TRACK, 8)
        box = pygame.Rect(x, y, self.AIR_TRACK + 20, 64).inflate(12, 12).move(-6, 0)
        box.y = y - 6
        W, H = self.app.screen.get_size()
        dx, dy = min(0, W - 8 - box.right), min(0, H - 36 - box.bottom)
        self.air_track.move_ip(dx, dy)
        self.fold_rect = box.move(dx, dy)

    def layout_petscii(self, x: int, y: int) -> None:
        """The PETSCII window right of its button: the two set buttons, 16 x 16 glyphs, the checkbox row; moved up /
        left as needed to stay on screen."""
        cell = CHAR_W * self.PET_ZOOM + self.PET_GAP
        grid_w = 16 * cell - self.PET_GAP
        top = y + 4
        bx = x + 4
        for b in self.pet_set_buttons:
            b.rect = pygame.Rect(bx, top, (grid_w - 6) // 2, 30)
            bx = b.rect.right + 6
        gy = top + 30 + 12
        self.pet_cells = [(pygame.Rect(x + 4 + (c % 16) * cell, gy + (c // 16) * cell, cell - self.PET_GAP,
                                       cell - self.PET_GAP), c) for c in range(256)]
        self.pet_check = pygame.Rect(x + 4, gy + 16 * cell + 6, grid_w, 26)
        box = pygame.Rect(x - 6, y - 6, grid_w + 20, self.pet_check.bottom - y + 14)
        W, H = self.app.screen.get_size()
        dx, dy = min(0, W - 8 - box.right), min(0, H - 36 - box.bottom)
        dy = max(dy, self.rect.y + 4 - box.y)                   # never above the panel
        for b in self.pet_set_buttons:
            b.rect.move_ip(dx, dy)
        self.pet_cells = [(r.move(dx, dy), c) for r, c in self.pet_cells]
        self.pet_check.move_ip(dx, dy)
        self.fold_rect = box.move(dx, dy)

    def pet_sheet(self) -> pygame.Surface:
        """The 256 glyphs of the set shown, 1:1 in a 16 x 16 sheet, in the current char's color on the background
        (as they will stamp: always hi-res)."""
        app = self.app
        fg, bg = app.pen_shown_color(PEN_CHAR), app.set.bg
        key = (self.pet_set, fg, bg, app.pal_gen)
        if self._pet_sheet is None or self._pet_sheet[0] != key:
            sheet = pygame.Surface((16 * CHAR_W, 16 * CHAR_H))
            sheet.fill(constants.C64[bg])
            ink = constants.C64[fg]
            for c in range(256):
                g = petscii.glyph(self.pet_set, c)
                ox, oy = (c % 16) * CHAR_W, (c // 16) * CHAR_H
                for y in range(CHAR_H):
                    for x in range(CHAR_W):
                        if g[y] >> (7 - x) & 1:
                            sheet.set_at((ox + x, oy + y), ink)
            self._pet_sheet = (key, sheet)
        return self._pet_sheet[1]

    def draw_petscii(self) -> None:
        app, scr = self.app, self.app.screen
        for b in self.pet_set_buttons:
            app.draw_button(b, int(b.action) == self.pet_set)
        sheet = self.pet_sheet()
        mouse = pygame.mouse.get_pos()
        hot = None
        for r, c in self.pet_cells:
            src = pygame.Rect((c % 16) * CHAR_W, (c // 16) * CHAR_H, CHAR_W, CHAR_H)
            scr.blit(pygame.transform.scale(sheet.subsurface(src), r.size), r)
            pygame.draw.rect(scr, GRID_LINE, r.inflate(2, 2), 1)          # each glyph framed: they never run together
            if r.inflate(self.PET_GAP, self.PET_GAP).collidepoint(mouse):
                hot = (r, c)
        if hot is not None:
            pygame.draw.rect(scr, ACCENT, hot[0].inflate(4, 4), 2)
        ck = self.pet_check
        box = pygame.Rect(ck.x + 2, ck.centery - 8, 16, 16)
        if ck.collidepoint(mouse):
            pygame.draw.rect(scr, BTN_HOT, ck, border_radius=4)
        pygame.draw.rect(scr, TEXT, box, 1, border_radius=3)
        if self.pet_advance:
            pygame.draw.lines(scr, ACCENT, False, [(box.x + 3, box.centery), (box.x + 7, box.bottom - 4),
                                                   (box.right - 3, box.y + 3)], 3)
        app.text("Insert and advance...", (box.right + 10, ck.centery - app.font.get_height() // 2),
                 TEXT if self.pet_advance else DIM)
        what = f"char {app.cur}"
        if hot is not None:
            c = hot[1]
            self.hint = (f"PETSCII {petscii.SET_NAMES[self.pet_set].lower()}: screen code ${c:02X} ({c})   click: "
                         f"stamp into {what}" + (", then go to the next char" if self.pet_advance else ""))
        elif ck.collidepoint(mouse):
            self.hint = ("Insert and advance: after each stamp the next char is selected, to fill a range of chars "
                         "one click at a time")
        elif self.fold_rect.collidepoint(mouse):
            self.hint = f"PETSCII: click a character to stamp it into {what} (as hi-res, in its char color)"

    def petscii_click(self, pos) -> None:
        for b in self.pet_set_buttons:
            if b.rect.collidepoint(pos):
                self.pet_set = int(b.action)
                self.app.status = f"PETSCII: {petscii.SET_NAMES[self.pet_set].lower()}"
                return
        if self.pet_check.collidepoint(pos):
            self.pet_advance = not self.pet_advance
            self.app.status = ("Insert and advance: on (each stamp moves to the next char)" if self.pet_advance
                               else "Insert and advance: off")
            return
        for r, c in self.pet_cells:
            if r.inflate(self.PET_GAP, self.PET_GAP).collidepoint(pos):
                self.app.stamp_petscii(self.pet_set, c, self.pet_advance)
                return

    def fold_outside(self, pos) -> None:
        """A click anywhere but the open folded group (or its own button, which toggles it) folds it away."""
        if self.open_fold is None or self.fold_rect.collidepoint(pos):
            return
        parent = next(b for b in self.edit_buttons + self.tool_buttons if b.action == self.open_fold)
        if not parent.rect.collidepoint(pos):
            self.open_fold = None
            self.layout_strip()

    @property
    def fold_shown(self) -> list[Button]:
        if self.open_fold is None:
            return []
        return self.fold_buttons.get(self.open_fold, []) + (self.rot_options if self.open_fold == "rotate" else [])

    def draw_fold(self) -> None:
        """The open folded group, over the grid (and the panel on the right when it is wide).  The App calls it
        after every panel is drawn."""
        if self.open_fold is None:
            return
        app, scr = self.app, self.app.screen
        pygame.draw.rect(scr, PANEL, self.fold_rect, border_radius=7)
        pygame.draw.rect(scr, GRID_LINE, self.fold_rect, 1, border_radius=7)
        if self.open_fold == "petscii":
            self.draw_petscii()
            return
        if self.open_fold == "anim":
            app.map_panel.draw_anim_list()
            return
        if self.open_fold == "air":
            t = self.air_track
            app.text(f"Spray size  {self.air_w} x {self.air_h}", (t.x, self.fold_rect.y + 10), TEXT)
            app.text("drag or wheel", (t.right - app.small.size("drag or wheel")[0], self.fold_rect.y + 13), DIM,
                     app.small)
            pygame.draw.rect(scr, UI_BG, t, border_radius=4)
            k = (self.air_w - self.AIR_MIN) / (self.AIR_MAX - self.AIR_MIN)
            pygame.draw.rect(scr, ACCENT, (t.x, t.y, round(t.w * k), t.h), border_radius=4)
            pygame.draw.circle(scr, TEXT, (t.x + round(t.w * k), t.centery), 9)
            pygame.draw.circle(scr, ACCENT, (t.x + round(t.w * k), t.centery), 6)
            return
        if self.open_fold != "rotate":
            for b in self.fold_shown:
                app.draw_icon_button(b, icon(b.action))
            return
        for b in self.fold_buttons["rotate"]:
            app.draw_button(b)
        x, y0, y1 = self.rot_sep
        pygame.draw.line(scr, GRID_LINE, (x, y0), (x, y1))
        top = self.rot_options[0].rect.y - 7
        pygame.draw.line(scr, GRID_LINE, (self.fold_rect.x + 8, top), (self.fold_rect.right - 9, top))
        mouse = pygame.mouse.get_pos()
        for b in self.rot_options:
            if b.rect.collidepoint(mouse):
                pygame.draw.rect(scr, BTN_HOT, b.rect, border_radius=4)
            c = (b.rect.x + 14, b.rect.centery)
            pygame.draw.circle(scr, TEXT, c, 7, 1)
            if b.action == self.rot_mode:
                pygame.draw.circle(scr, ACCENT, c, 4)
            app.text(b.label, (b.rect.x + 30, b.rect.centery - app.font.get_height() // 2),
                     TEXT if b.action == self.rot_mode else DIM)

    # ---- the airbrush ----

    @property
    def air_h(self) -> int:
        """The spray is square: 4 x 4 up to 24 x 24."""
        return self.air_w

    def set_air(self, w: int) -> None:
        self.air_w = max(self.AIR_MIN, min(self.AIR_MAX, w))
        self.app.status = f"Airbrush spray size {self.air_w} x {self.air_h}"

    def air_slide(self, x: int) -> None:
        t = self.air_track
        k = max(0.0, min(1.0, (x - t.x) / max(1, t.w)))
        w = round(self.AIR_MIN + k * (self.AIR_MAX - self.AIR_MIN))
        if w != self.air_w:
            self.set_air(w)

    def spray(self, lay: Layout) -> None:
        """While the airbrush is held: a few single pixels at random inside the spray circle around the mouse (every
        frame, so it keeps spraying when the mouse stands still).  Pixels past the edge are dropped, never wrapped."""
        z, cv = self.zoom, self.canvas
        if z <= 0:
            return
        mx, my = pygame.mouse.get_pos()
        cx, cy = (mx - cv.x) / z, (my - cv.y) / z               # in hi-res pixels
        rx, ry = self.air_w / 2, self.air_h / 2
        for _ in range(max(1, self.air_w * self.air_h // 100)):
            a, d = random.uniform(0, 2 * math.pi), math.sqrt(random.random())
            hx, hy = math.floor(cx + rx * d * math.cos(a)), math.floor(cy + ry * d * math.sin(a))
            lay = self.put(lay, hx, hy)

    # ---- zoom ----

    def fit(self, lay: Layout) -> None:
        r = self.rect
        self.layout_strip()
        avail_w = r.w - self.strip_w - 2 * self.MARGIN
        self.layout_attrs(r.w - self.strip_w)
        avail_h = r.h - self.tool_h - self.attr_h - 2 * self.MARGIN
        self.max_zoom = max(1, min(avail_w // lay.px_w, avail_h // lay.px_h))
        if self.at_max or self.zoom > self.max_zoom:
            self.zoom = self.max_zoom
        self.zoom = max(min(self.MIN_ZOOM, self.max_zoom), self.zoom)
        self.at_max = self.zoom == self.max_zoom
        w, h = lay.px_w * self.zoom, lay.px_h * self.zoom
        top = r.y + self.tool_h
        left = r.x + self.strip_w
        bottom = r.bottom - self.attr_h
        self.canvas = pygame.Rect(left + (r.right - left - w) // 2, top + (bottom - top - h) // 2, w, h)

    ZOOM_RATE = 0.2                 # one zoom step: about 20% of the zoom (at least 1x), so the whole range
                                    # (2x to ~100x for one char) is a few wheel notches, not a hundred

    def step_zoom(self, d: int, fine: bool = False) -> None:
        """Zoom d steps in (d > 0) or out; fine: 1x per step."""
        z = self.zoom
        for _ in range(abs(d)):
            step = 1 if fine else max(1, round(z * self.ZOOM_RATE))
            z += step if d > 0 else -step
        z = max(self.MIN_ZOOM, min(self.max_zoom, z))
        self.zoom = z
        self.at_max = z == self.max_zoom
        self.app.status = f"Zoom {z}x" + ("  (largest)" if self.at_max else "")

    # ---- actions ----

    def do(self, action: str) -> None:
        app = self.app
        if action == "air":                     # a second click shows / hides the spray size
            if app.tool == "air":
                self.open_fold = None if self.open_fold == "air" else "air"
            else:
                app.set_tool("air")
                self.open_fold = "air"
            self.layout_strip()
        elif action in ("ws_char", "ws_map", "ws_anim"):
            app.set_workspace(action[3:])
        elif app.workspace == "map" and action in ("zoom_in", "zoom_out", "grid", "clear"):
            app.map_panel.do(action)
        elif action == "anim":
            self.open_fold = None if self.open_fold == "anim" else "anim"
            self.layout_strip()
        elif action == "colorbrush":
            app.hires_color_mode = not app.hires_color_mode
            app.status = (f"Color brush on: the tools recolor the cells they touch with {app.map_panel.b.own_brush_name().removeprefix('color brush, ')}"
                          f"; right click picks up a cell's color" if app.hires_color_mode
                          else "Color brush off: the tools draw pixels")
        elif action == "petscii":
            if self.open_fold == "petscii":
                self.open_fold = None
            elif petscii.available():
                self.open_fold = "petscii"
                app.status = "PETSCII: click a character to stamp it into the char"
            else:
                app.warn(petscii.missing_message())
            self.layout_strip()
        elif action in self.TOOLS:
            app.set_tool(action)
        elif action in ("hires", "multi"):
            app.set_mode(action == "multi")
        elif action == "zoom_in":
            self.step_zoom(1)
        elif action == "zoom_out":
            self.step_zoom(-1)
        elif action == "coloring":
            self.color_menu.open()
        elif action == "grid":
            self.grid = not self.grid
        elif action == "image":
            self.image_menu.open()
        elif action == "clear":
            if self.no_tiles:
                app.status = "No tiles yet: Add in the Tile Set panel creates one"
            elif app.view == "tiles":
                for i in set(self.lay.slots):
                    app.set.chars[i].clear()
                app.mark()
                app.status = f"Tile {app.tile} cleared (its chars: every tile using them changes too)"
            else:
                app.char.clear()
                app.mark()
                app.status = f"Char {app.cur} cleared"

    def transform(self, action: str) -> None:
        """Scroll / flip / mirror / tuck (transform.py) the current char, or in the Tile Set view the whole tile
        when its chars share one mode (else the current char only).  One undo step."""
        app = self.app
        if self.no_tiles:
            app.status = "No tiles yet: Add in the Tile Set panel creates one"
            return
        fn, _, verb = transform.OPS[action]
        lay, what, note = self.edit_target()
        if transform.write(lay, fn(transform.read(lay))):
            app.mark()
            app.status = f"{what}: {verb}{note}"
        else:
            app.status = f"{what}: {verb}, nothing changed{note}"

    def edit_target(self) -> tuple[Layout, str, str]:
        """What the edit column works on: (layout, name for the status, note)."""
        app = self.app
        lay, what, note = self.lay, f"Char {app.cur}", ""
        if app.view == "tiles":
            if len(set(lay.slots)) < len(lay.slots):
                note = "  (current char only: the tile uses a char more than once)"
            elif len({v.multicolor for v in lay.views}) > 1:
                note = "  (current char only: the tile mixes hi-res and multicolor chars)"
            else:
                return lay, f"Tile {app.tile}", ""
            lay = Layout(app.set, [app.cur], 1, 1, app.tile)
        return lay, what, note

    def fold_action(self, action: str) -> None:
        """A click on a button of the open folded group."""
        app = self.app
        if action in ("rot_apply", "rot_add"):
            self.rot_mode = action
            app.status = ("Rotate: the turned copy is added as a new char / tile" if action == "rot_add"
                          else "Rotate: the current char / tile is turned")
        elif action == "rot_custom":
            def ok(text: str) -> str | None:
                try:
                    deg = float(text.strip().rstrip("°"))
                except ValueError:
                    return "Type an angle in degrees, like 30 or -12.5"
                if deg != deg or abs(deg) == float("inf"):
                    return "Type an angle in degrees, like 30 or -12.5"
                self.rot_last = text.strip()
                self.rotate(deg)
                return None
            app.prompt("Rotate by how many degrees?  (clockwise; negative turns counter-clockwise)", self.rot_last,
                       ok, select_all=True)
        elif action.startswith("rot_"):
            self.rotate(float(action[4:]))
        else:
            self.transform(action)

    @staticmethod
    def rot_key(unit: int, grid: list[list[int]]) -> tuple:
        return unit, tuple(map(tuple, grid))

    def rotate(self, deg: float) -> None:
        """Turn the edit target clockwise by deg (transform.rotate): in place, or (Add as a new copy) as a new char
        after the current one / a new tile after the current one.  A picture that is still exactly what an earlier
        rotation made is turned from that rotation's original by the summed angle (rot_origins), so nearest-pixel
        losses never pile up.  One undo step."""
        app = self.app
        if self.no_tiles:
            app.status = "No tiles yet: Add in the Tile Set panel creates one"
            return
        lay, what, note = self.edit_target()
        grid = transform.read(lay)
        orig, total = self.rot_origins.get(self.rot_key(lay.unit, grid), (grid, 0.0))
        total = (total + deg) % 360
        if min(total, 360 - total) < 1e-6:
            total = 0.0
        turned = [row[:] for row in orig] if total == 0 else transform.rotate(orig, total, lay.unit)
        if total:
            self.rot_origins[self.rot_key(lay.unit, turned)] = (orig, total)
            while len(self.rot_origins) > 256:
                del self.rot_origins[next(iter(self.rot_origins))]
        verb = f"rotated {deg:g}° clockwise" if deg >= 0 else f"rotated {-deg:g}° counter-clockwise"
        if total == 0 and orig is not grid:
            verb += " (back to the original)"
        elif orig is not grid:
            verb += f" ({total:g}° from the original)"
        if self.rot_mode == "rot_apply":
            if transform.write(lay, turned):
                app.mark()
                app.status = f"{what}: {verb}{note}"
            else:
                app.status = f"{what}: {verb}, nothing changed{note}"
            return
        copies = [Char(*app.set.chars[i].as_tuple()) for i in lay.slots]
        views = [CharView(c, v.color) for c, v in zip(copies, lay.views)]
        transform.write(Layout(app.set, list(range(len(copies))), lay.w, lay.h, views=views), turned)
        if len(copies) > 1:
            app.add_tile_from_copies(copies, f"{what.lower()} {verb}")
        else:
            app.insert_char_copy(app.cur + 1, copies[0], f"{what.lower()} {verb}{note}")

    # ---- drawing ----

    def draw(self) -> None:
        app, scr, r = self.app, self.app.screen, self.rect
        pygame.draw.rect(scr, UI_BG, r)
        tiles = app.view == "tiles"
        empty = self.no_tiles
        lay = self.lay
        anim = app.workspace == "anim"
        on_map = app.workspace == "map"
        mp = app.map_panel
        if self.stroke is not None and app.tool == "air" and not empty and app.workspace == "char":
            self.spray(lay)

        # toolbar: title and buttons, wrapping under the title when the panel is narrow
        title = "TILE SET" if empty else f"TILE {app.tile:03d}" if tiles else f"CHAR {app.cur:03d}"
        if on_map:
            title = f"{ {'screen': 'SCREEN', 'tilemap': 'TILE MAP'}.get(app.map_tab, 'BITMAP')} {mp.b.w}x{mp.b.h}"
            if app.map_tab == "mc":                             # (its size is in the header: a long title wraps)
                title = "MC BITMAP"
        x = r.x + 14 + app.big.size(title)[0] + 24
        self.separators = []
        bottom = app.flow_buttons(self.buttons, x, r.y + 13, r.right - 12, w=60, h=30, wrap_x=r.x + 14,
                                  groups=self.group_starts, group_gap=self.GROUP_GAP, separators=self.separators)
        self.center_workspace_buttons(r.right - 12)
        self.tool_h = max(self.TOOL_H, bottom - r.y + 12)
        if on_map:
            self.layout_strip()
        elif not anim:
            self.fit(lay)
        tb = pygame.Rect(r.x, r.y, r.w, self.tool_h - 8)
        pygame.draw.rect(scr, PANEL, tb)
        app.text(title, (r.x + 14, r.y + 6), ACCENT, app.big)
        self.color_button.open = self.menu_open(self.color_menu)
        self.image_button.open = self.menu_open(self.image_menu)
        mc = app.char_view.multicolor
        for b in self.buttons:
            if b.action.startswith("ws_"):
                b.enabled = True
                app.draw_button(b, b.action == "ws_" + app.workspace)
                continue
            if on_map:
                live = mp.paintable
                active = live and ((b.action == "grid" and mp.grid)
                                   or (b.action == "coloring" and self.menu_open(self.color_menu)))
                b.enabled = not (b.action in ("hires", "multi", "image")
                                 or (app.on_bitmap and b.action == "coloring")
                                 or (not live and b.action in ("zoom_in", "zoom_out"))
                                 or (b.action == "zoom_in" and mp.zoom >= mp.max_zoom)
                                 or (b.action == "zoom_out" and mp.zoom <= 1))
                app.draw_button(b, active)
                continue
            active = not anim and (
                     (b.action == "hires" and not mc and not empty) or (b.action == "multi" and mc and not empty)
                      or (b.action == "grid" and self.grid)
                      or (b.action == "coloring" and self.menu_open(self.color_menu))
                      or (b.action == "image" and (app.ref.shown or self.menu_open(self.image_menu))))
            b.enabled = not (anim or (b.action == "zoom_in" and self.zoom >= self.max_zoom)
                             or (b.action == "zoom_out" and self.zoom <= self.MIN_ZOOM)
                             or (empty and b.action in ("hires", "multi", "clear", "zoom_in", "zoom_out")))
            app.draw_button(b, active)
        for sx, sy in self.separators:
            pygame.draw.line(scr, GRID_LINE, (sx, sy + 3), (sx, sy + 26))
        zr = next(b.rect for b in self.buttons if b.action == "zoom_in")
        if on_map and mp.paintable:
            app.text(f"{mp.zoom}x", (zr.x + 4, zr.bottom + 1), DIM, app.small)
        elif not empty and not anim and not on_map:
            app.text(f"{self.zoom}x", (zr.x + 4, zr.bottom + 1), DIM, app.small)
        cr = self.color_button.rect
        app.text(COLORING_NAMES[app.set.coloring], (cr.x + 4, cr.bottom + 1), DIM, app.small)
        self.attr_rects = []                        # shown again below, with the grid
        if anim:
            self.hint = ""
            return                                  # the animation editor draws below the toolbar

        # the two tool columns on the left (the grid's zoom never moves them)
        strip = pygame.Rect(r.x, r.y + self.tool_h, self.strip_w, r.h - self.tool_h)
        pygame.draw.rect(scr, PANEL, strip)
        pygame.draw.line(scr, UI_BG, (strip.x + self.STRIP_W, strip.y), (strip.x + self.STRIP_W, strip.bottom - 1))
        for b in self.tool_buttons:
            if not b.rect.w:                                    # PETSCII on the map
                continue
            active = (b.action == app.tool or b.action == self.open_fold == "petscii"
                      or (b.action == "anim" and b.enabled
                          and (self.open_fold == "anim" or app.map_anim.get(app.map_tab) is not None))
                      or (b.action == "colorbrush" and app.hires_color_mode))
            mark = icon(self.TOOLS[b.action][0] if b.action in self.TOOLS else b.action, active)
            if not b.enabled:                                   # the film strip on the bitmap: grayed out
                mark = mark.copy()
                mark.set_alpha(70)
            app.draw_icon_button(b, mark, active)
        for x0, x1, y in self.tool_dividers:
            pygame.draw.line(scr, GRID_LINE, (x0, y), (x1, y))
        if on_map:                                              # the map editor draws the rest (map_panel.py)
            mouse = pygame.mouse.get_pos()
            tip = next((b for b in self.tool_buttons if b.rect.collidepoint(mouse)), None)
            self.hint = tip.label if tip is not None else ""
            return
        for b in self.edit_buttons:
            active = b.action == self.open_fold
            app.draw_icon_button(b, icon(b.action, active), active)
        for x0, x1, y in self.edit_dividers:
            pygame.draw.line(scr, GRID_LINE, (x0, y), (x1, y))
        self.work = pygame.Rect(strip.right, strip.y, r.right - strip.right, strip.h)

        mouse = pygame.mouse.get_pos()
        tip = next((b for b in self.tool_buttons + self.edit_buttons + self.fold_shown
                    if b.rect.collidepoint(mouse)), None)
        if empty:                                               # nothing to edit: say how to make a tile
            self.canvas = pygame.Rect(0, 0, 0, 0)
            for i, line in enumerate(("No tiles yet.", "Add in the Tile Set panel (right) creates one.")):
                font = app.big if i == 0 else app.font
                w = font.size(line)[0]
                app.text(line, (self.work.centerx - w // 2, self.work.centery - 30 + i * 40), DIM if i else TEXT,
                         font)
            self.hint = tip.label if tip is not None else ""
            return

        # the grid: every char of the layout in its own mode and colors, over the reference image
        cv, z = self.canvas, self.zoom
        pygame.draw.rect(scr, constants.C64[app.set.bg], cv)
        app.ref.draw(scr, app.view, (lay.px_w, lay.px_h), cv, z)
        for k_, view in enumerate(lay.views):
            box = self.slot_rect(lay, k_)
            pw = z * 2 if view.multicolor else z
            for y in range(CHAR_H):
                for x in range(view.width):
                    v = view.get(x, y)
                    if v:
                        scr.fill(constants.C64[app.set.pixel_color(view, v)], (box.x + x * pw, box.y + y * z, pw, z))
        if self.grid and z >= 4:
            for k_, view in enumerate(lay.views):
                box = self.slot_rect(lay, k_)
                pw = z * 2 if view.multicolor else z
                for x in range(1, view.width):
                    gx = box.x + x * pw
                    pygame.draw.line(scr, GRID_LINE, (gx, box.y), (gx, box.bottom - 1))
                for y in range(1, CHAR_H):
                    gy = box.y + y * z
                    pygame.draw.line(scr, GRID_LINE, (box.x, gy), (box.right - 1, gy))
        edge = dim(ACCENT, 0.7)                                 # where one char ends and the next begins
        for sx in range(1, lay.w):
            x = cv.x + sx * CHAR_W * z
            pygame.draw.line(scr, edge, (x, cv.y), (x, cv.bottom - 1), 2)
        for sy in range(1, lay.h):
            y = cv.y + sy * CHAR_H * z
            pygame.draw.line(scr, edge, (cv.x, y), (cv.right - 1, y), 2)
        if tiles:                                               # the char the colors and mode buttons act on
            k0 = app.tile_slot
            known = 0 <= k0 < len(lay.slots) and lay.slots[k0] == app.cur
            for k_, i in enumerate(lay.slots):
                if (k_ == k0) if known else (i == app.cur):
                    pygame.draw.rect(scr, WARN, self.slot_rect(lay, k_), 2)
        if self.shape is not None and self.stroke is not None:  # the shape being dragged, drawn when released
            for gx, gy in self.shape_cells(*self.shape):
                col = lay.pen_color(gx, gy, self.stroke)
                if col is not None:
                    scr.fill(constants.C64[col], self.cell_rect(lay, gx, gy))
            for gx, gy in self.shape:
                pygame.draw.rect(scr, ACCENT, self.cell_rect(lay, gx, gy), 1)
        pygame.draw.rect(scr, ACCENT, cv.inflate(4, 4), 2)
        attr_hover = self.draw_attrs(mouse)

        cell = self.cell_at(mouse)
        if tip is None and self.fold_rect.collidepoint(mouse):
            cell = None                                         # the open group's backing hides the grid there
        ref = app.ref
        if tip is not None:
            self.hint = self.ROT_TIPS.get(tip.action, (f"Rotate {tip.label} clockwise"
                                                       if tip.action.startswith("rot_") else tip.label))
            if tip.action.startswith("rot_") and tip.action not in ("rot_apply", "rot_add"):
                self.hint += ("  (adds a new copy)" if self.rot_mode == "rot_add" else "  (changes this one)")
        elif ref.shown and (ref.moving or self.panning is not None) and self.work.collidepoint(mouse):
            ox, oy, k = ref.get(app.view, (lay.px_w, lay.px_h))
            self.hint = (f"image at {ox:.1f}, {oy:.1f}  scale {k:.2f}    drag moves, wheel zooms (Shift: finer), "
                         "arrows nudge (Shift: 8)" + (",  Space / Esc ends" if ref.moving else ""))
        elif cell is not None and not (ref.moving and ref.shown):
            gx, gy = cell
            hit = lay.locate(gx, gy)
            picking = tiles and self.shape is None and pygame.key.get_mods() & pygame.KMOD_CTRL
            n = 2 if app.tool == "draw2" else 1
            name = self.NAMES.get(app.tool, app.tool)
            if picking:
                pass
            elif app.tool == "air":                             # the spray's reach
                spot = pygame.Rect(0, 0, self.air_w * z, self.air_h * z)
                spot.center = mouse
                scr.set_clip(cv)
                pygame.draw.ellipse(scr, ACCENT, spot, 1)
                scr.set_clip(None)
                name = f"{name} {self.air_w} x {self.air_h}"
            else:
                pygame.draw.rect(scr, ACCENT, self.cell_rect(lay, gx, gy, n).clip(cv), 1)
            if self.shape is not None:
                (x0, y0), (x1, y1) = self.shape
                name = f"{name} {x0},{y0} to"
                if app.tool in self.BOXES:
                    name = f"{name} ({abs(x1 - x0) + 1} x {abs(y1 - y0) + 1})"
            i, view, lx, ly = hit
            mode = "multicolor" if view.multicolor else "hi-res"
            if picking:
                self.hint = f"Ctrl+click: select char {i}  (no drawing)"
            else:
                self.hint = ((f"{name}  char {i} ({mode})  x {lx}  y {ly}" if tiles
                              else f"{name}  x {lx}  y {ly}  ({mode})")
                             + (f"  (hi-res x {lx * 2}-{lx * 2 + 1})" if view.multicolor else "")
                             + ("    click fills the area (right click: background)" if app.tool == "fill" else ""))
        else:
            self.hint = f"zoom {z}x (largest {self.max_zoom}x)"
        if attr_hover is not None and tip is None:
            targets = self.attr_targets()
            who = f"char {targets[0]}" if len(targets) == 1 else f"the {len(targets)} selected chars"
            self.hint = (f"Attribute {attr_hover:X}: click sets it for {who}  (CharPad's material: the high nybble of "
                         f"the L1 byte, MMMM:CCCC)")

    # ---- attributes ----

    def attr_targets(self) -> list[int]:
        """The chars an Attributes click sets: the tile's current char in the Tile Set view, else the selected."""
        app = self.app
        return [app.cur] if app.view == "tiles" else sorted(app.selected)

    def layout_attrs(self, work_w: int) -> None:
        """The Attributes squares' size: one row of 16 when they fit at ATTR_MIN or more, else two rows of 8; and
        the height they take under the grid (attr_h)."""
        room, gap = work_w - 2 * self.MARGIN, self.ATTR_GAP
        cols = 16 if room // 16 - gap >= self.ATTR_MIN else 8
        self.attr_cols = cols
        self.attr_sq = max(12, min(self.ATTR_SQ, room // cols - gap))
        self.attr_h = self.ATTR_CAPTION + (16 // cols) * (self.attr_sq + gap) + 10

    def draw_attrs(self, mouse) -> int | None:
        """The Attributes squares under the grid (0-F, one row of 16 or two of 8), under a caption with the L1 byte.
        Returns the square under the mouse, or None."""
        app, scr, w = self.app, self.app.screen, self.work
        sq, cols, gap = self.attr_sq, self.attr_cols, self.ATTR_GAP
        row = cols * (sq + gap) - gap
        x = w.x + (w.w - row) // 2
        y = self.rect.bottom - self.attr_h + self.ATTR_CAPTION
        self.attr_rects = [pygame.Rect(x + (k % cols) * (sq + gap), y + (k // cols) * (sq + gap), sq, sq)
                           for k in range(16)]
        cap_y = y - self.ATTR_CAPTION + 1
        app.text("Attributes", (x, cap_y), DIM, app.small)
        cur = app.set.chars[app.cur].attr
        held = {app.set.chars[i].attr for i in self.attr_targets()}
        hover = None
        for k, rect in enumerate(self.attr_rects):
            over = rect.collidepoint(mouse)
            hover = k if over else hover
            pygame.draw.rect(scr, ACCENT if k == cur else BTN_HOT if over else BTN, rect, border_radius=4)
            if k != cur and k in held:
                pygame.draw.rect(scr, ACCENT, rect, 2, border_radius=4)
            digit = f"{k:X}"
            dw, dh = app.font.size(digit)
            app.text(digit, (rect.centerx - dw // 2, rect.centery - dh // 2), TEXT)
        l1 = f"char {app.cur}  L1 ${app.set.l1_byte(app.cur):02X}"
        app.text(l1, (x + row - app.small.size(l1)[0], cap_y), DIM, app.small)
        return hover

    def center_workspace_buttons(self, right_edge: int) -> None:
        """Char Editor / Map Editor / Anim Set: centered between the separator after Clear and right_edge, when they share
        Clear's row (when the toolbar wraps they stay where flow_buttons put them)."""
        clear = next(b for b in self.buttons if b.action == "clear")
        ws = [b for b in self.buttons if b.action.startswith("ws_")]
        if ws[0].rect.y != clear.rect.y:
            return
        sep_x = next((sx for sx, sy in self.separators if sy == clear.rect.y and sx > clear.rect.right), None)
        left = (sep_x if sep_x is not None else clear.rect.right) + 6
        width = ws[-1].rect.right - ws[0].rect.x
        shift = max(0, left + (right_edge - left - width) // 2 - ws[0].rect.x)
        for b in ws:
            b.rect.x += shift

    def slot_rect(self, lay: Layout, k: int) -> pygame.Rect:
        """Where slot k of the layout is on screen."""
        z, cv = self.zoom, self.canvas
        return pygame.Rect(cv.x + (k % lay.w) * CHAR_W * z, cv.y + (k // lay.w) * CHAR_H * z, CHAR_W * z, CHAR_H * z)

    def cell_rect(self, lay: Layout, gx: int, gy: int, n: int = 1) -> pygame.Rect:
        """The screen rectangle of the char cell under grid cell (gx, gy) (n x n of them for the thick pen)."""
        z, cv = self.zoom, self.canvas
        hx = gx * lay.unit
        hit = lay.locate(gx, gy)
        pw = 2 if hit is not None and hit[1].multicolor else lay.unit
        hx -= (hx % CHAR_W) % pw                                # the start of the char's own cell
        return pygame.Rect(cv.x + hx * z, cv.y + gy * z, pw * z * n, z * n)

    # ---- input ----

    def cell_at(self, pos, lay: Layout | None = None) -> tuple[int, int] | None:
        """The layout grid cell under pos, or None outside the grid."""
        lay = lay or self.lay
        if not self.canvas.collidepoint(pos) or self.zoom <= 0:
            return None
        x = (pos[0] - self.canvas.x) // (self.zoom * lay.unit)
        y = (pos[1] - self.canvas.y) // self.zoom
        if 0 <= x < lay.cols and 0 <= y < lay.rows:
            return x, y
        return None

    def clamped_cell(self, pos, lay: Layout | None = None) -> tuple[int, int]:
        """The cell under pos, or the nearest edge cell when pos is outside the grid."""
        lay = lay or self.lay
        x = (pos[0] - self.canvas.x) // max(1, self.zoom * lay.unit)
        y = (pos[1] - self.canvas.y) // max(1, self.zoom)
        return max(0, min(lay.cols - 1, x)), max(0, min(lay.rows - 1, y))

    def put(self, lay: Layout, hx: int, hy: int) -> Layout:
        """Paint the stroke's pen at hi-res pixel (hx, hy).  A multicolor pen on a hi-res char first switches that
        char to multicolor (App.make_multicolor), so the layout is read again: the layout to go on with is returned.
        Positions are in hi-res pixels so they stay right when the grid turns into fat pixels mid-stroke."""
        if not (0 <= hx < lay.px_w and 0 <= hy < lay.px_h):
            return lay
        hit = lay.locate(hx // lay.unit, hy)
        if self.stroke in (PEN_MC1, PEN_MC2) and not hit[1].multicolor:
            self.app.make_multicolor(hit[0], self.stroke)
            self.changed = True                                 # the switch alone is an edit (one undo step)
            lay = self.lay
        self.changed |= lay.set(hx // lay.unit, hy, self.stroke)
        return lay

    def stamp(self, lay: Layout, hx: int, hy: int) -> Layout:
        """One mark of the pen at hi-res pixel (hx, hy): one of the char's own cells, or 2 x 2 of them for the thick
        pen (cells past the edge are skipped)."""
        lay = self.put(lay, hx, hy)
        if self.app.tool != "draw2":
            return lay
        hit = lay.locate(hx // lay.unit, hy)
        pw = 2 if hit is not None and hit[1].multicolor else 1
        hx -= (hx % CHAR_W) % pw                                # the start of the char's own cell
        for dy in range(2):
            for dx in range(2):
                lay = self.put(lay, hx + dx * pw, hy + dy)
        return lay

    def click(self, pos, button: int) -> None:
        anim = self.app.workspace == "anim"
        for b in ([] if anim else self.tool_buttons) + self.buttons:
            if button == 1 and b.enabled and b.rect.w and b.rect.collidepoint(pos):
                self.do(b.action)
                return
        if anim:
            return
        if self.app.workspace == "map":                         # only the toolbar, the tools and the spray size
            if button == 1 and self.fold_rect.collidepoint(pos):
                if self.open_fold == "air":
                    self.air_drag = True
                    self.air_slide(pos[0])
                elif self.open_fold == "anim":
                    self.app.map_panel.anim_list_click(pos)
            return
        if self.fold_rect.collidepoint(pos):                    # the open folded group: never paints beneath
            if self.open_fold == "air" and button == 1:
                self.air_drag = True
                self.air_slide(pos[0])
                return
            if self.open_fold == "petscii":
                if button == 1:
                    self.petscii_click(pos)
                return
            for b in self.fold_shown:
                if button == 1 and b.rect.collidepoint(pos):
                    self.fold_action(b.action)
            return
        for b in self.edit_buttons:
            if button == 1 and b.rect.collidepoint(pos):
                if b.action in self.FOLDS:
                    self.open_fold = None if self.open_fold == b.action else b.action
                    self.layout_strip()
                else:
                    self.transform(b.action)
                return
        if self.no_tiles:
            return
        k = next((k for k, rect in enumerate(self.attr_rects) if rect.collidepoint(pos)), None)
        if k is not None:
            if button == 1:
                self.app.set_attr(k, self.attr_targets())
            return
        ref = self.app.ref
        if ref.shown and self.work.collidepoint(pos) and (button == 2 or (button == 1 and ref.moving)):
            self.panning = pos                                  # move the image, never paint
            return
        lay = self.lay
        cell = self.cell_at(pos, lay)
        if cell is None or button not in (1, 3):
            return
        hit = lay.locate(*cell)
        app = self.app
        if app.view == "tiles":
            app.focus(hit[0])                                   # the colors / mode buttons now act on this char
            app.tile_slot = (cell[1] // CHAR_H) * lay.w + (cell[0] * lay.unit) // CHAR_W   # (PETSCII advance)
            if pygame.key.get_mods() & pygame.KMOD_CTRL:        # Ctrl+click only picks the char, never paints
                app.status = f"Char {hit[0]} selected"
                return
        if self.open_fold is not None:                          # drawing folds the open group away
            self.open_fold = None
            self.layout_strip()
        pen = app.pen if button == 1 else PEN_BG
        if app.tool == "fill":
            switched = pen in (PEN_MC1, PEN_MC2) and not hit[1].multicolor
            if switched:                                        # a multicolor pen: the char turns multicolor first
                app.make_multicolor(hit[0], pen)
                lay = self.lay
                cell = self.cell_at(pos, lay)
                hit = lay.locate(*cell)
            if app.view == "tiles":
                changed = lay.fill(*cell, pen)
            else:
                _, view, lx, ly = hit
                changed = view.fill(lx, ly, view.pen_value(pen))
            if changed or switched:
                app.mark()
            return
        self.stroke = pen
        self.changed = False
        if app.tool in self.SHAPES:
            self.shape = (cell, cell)
            return
        if app.tool == "air":
            self.spray(lay)
            return
        hx = cell[0] * lay.unit
        self.last_cell = (hx, cell[1])
        self.stamp(lay, hx, cell[1])

    def motion(self, e) -> None:
        if self.air_drag:
            self.air_slide(e.pos[0])
            return
        if self.panning is not None:
            lay = self.lay
            self.app.ref.pan(self.app.view, (lay.px_w, lay.px_h), e.pos[0] - self.panning[0],
                             e.pos[1] - self.panning[1], self.zoom)
            self.panning = e.pos
            return
        if self.stroke is None or self.app.tool == "air" or self.no_tiles:  # the airbrush sprays every frame
            return
        lay = self.lay
        if self.shape is not None:
            self.shape = (self.shape[0], self.shape_end(e.pos, lay))
            return
        cell = self.cell_at(e.pos, lay)
        if cell is None:
            self.last_cell = None
            return
        here = (cell[0] * lay.unit, cell[1])                    # hi-res pixels (see put)
        for x, y in line_cells(self.last_cell or here, here):
            lay = self.stamp(lay, x, y)
        self.last_cell = here

    def release(self, pos, button: int) -> None:
        if self.air_drag:
            self.air_drag = False
            return
        if self.panning is not None:
            self.panning = None
            return
        if self.shape is not None and self.stroke is not None and not self.no_tiles:
            lay = self.lay
            unit = lay.unit                                     # the shape's cells are in this grid's units
            for x, y in self.shape_cells(self.shape[0], self.shape_end(pos, lay)):
                lay = self.put(lay, x * unit, y)
        self.shape = None
        if self.stroke is not None and self.changed:
            self.app.mark()
        self.stroke, self.last_cell, self.changed = None, None, False

    def escape(self) -> None:
        if self.shape is not None:                  # drop the shape being dragged
            self.shape, self.stroke = None, None
            self.app.status = f"{self.NAMES[self.app.tool].capitalize()} cancelled"

    def shape_end(self, pos, lay: Layout) -> tuple[int, int]:
        """The cell a shape being dragged ends at.  With Shift held, a box shape is made square on screen (a fat
        pixel is twice as wide as it is tall, so it takes half as many cells across)."""
        end = self.clamped_cell(pos, lay)
        if self.app.tool not in self.BOXES or not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            return end
        (x0, y0), (x1, y1) = self.shape[0], end
        aspect = lay.unit
        sx, sy = (1 if x1 >= x0 else -1), (1 if y1 >= y0 else -1)
        room_x = lay.cols - x0 if sx > 0 else x0 + 1
        room_y = lay.rows - y0 if sy > 0 else y0 + 1
        side = min(max((abs(x1 - x0) + 1) * aspect, abs(y1 - y0) + 1), room_x * aspect, room_y)
        w, h = max(1, round(side / aspect)), max(1, side)
        return x0 + sx * (w - 1), y0 + sy * (h - 1)

    def shape_cells(self, a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
        tool = self.app.tool
        if tool in ("rect", "rectf"):
            return rect_cells(a, b, tool == "rectf")
        if tool in ("circle", "circlef"):
            return ellipse_cells(a, b, tool == "circlef")
        return line_cells(a, b)

    def wheel(self, pos, d: int) -> None:
        app = self.app
        if app.workspace == "anim":
            return
        if self.open_fold == "air" and self.fold_rect.collidepoint(pos):
            self.set_air(self.air_w + d)
            return
        if self.open_fold == "anim" and self.fold_rect.collidepoint(pos):
            app.map_panel.anim_list_wheel(d)
            return
        if app.workspace == "map":
            return
        if self.no_tiles:
            return
        mods = pygame.key.get_mods()
        if app.ref.shown and (app.ref.moving or mods & pygame.KMOD_CTRL) and self.work.collidepoint(pos):
            lay = self.lay
            step = 1.02 if mods & pygame.KMOD_SHIFT else 1.1
            app.ref.zoom_at(app.view, (lay.px_w, lay.px_h), pos, self.canvas, self.zoom, step ** -d)
            return
        self.step_zoom(-d, fine=bool(mods & pygame.KMOD_SHIFT))     # Shift: 1x per notch

    # ---- the reference image ----

    def image_action(self, action: str) -> None:
        app, ref = self.app, self.app.ref
        lay = self.lay
        px = (lay.px_w, lay.px_h)
        if action == "import":
            app.import_image()
        elif action == "toggle":
            ref.visible = not ref.visible
            ref.moving = ref.moving and ref.visible
            app.status = f"Reference image {'shown' if ref.visible else 'hidden'}"
        elif action == "move":
            self.toggle_image_move()
        elif action in ("fit", "one"):
            ref.reset(app.view, px, fit=action == "fit")
            app.status = "Reference image fitted to the grid" if action == "fit" else \
                "Reference image at 1:1 (one image pixel per hi-res pixel), top left"
        elif action.startswith("op"):
            ref.opacity = float(action[2:])
            app.status = f"Reference image opacity {round(ref.opacity * 100)}%"
        elif action == "remove":
            name = ref.path.name if ref.path else "image"
            ref.remove()
            self.panning = None
            app.status = f"Reference image {name} removed (the file is untouched)"

    def toggle_image_move(self) -> None:
        app, ref = self.app, self.app.ref
        if not ref.loaded:
            app.status = "No reference image: Image menu > Import Image... first"
            return
        ref.moving = not ref.moving
        if ref.moving:
            ref.visible = True
        app.status = ("Move Image: drag moves it, the wheel zooms it, arrows nudge it;  Space / Esc goes back to "
                      "drawing" if ref.moving else "Move Image off: drawing again")


class Layout:
    """What the editor works on: W x H char slots, row by row, each holding a char index.  One slot (the current
    char) in the Char Set view, a tile in the Tile Set view.  Each slot is read in the mode the char has there
    (`tile`: the tile it is shown in, for Per Tile coloring).

    The tools draw on one grid of cells across the whole layout: fat pixels when every char in it is multicolor,
    else hi-res pixels.  Each cell belongs to one char and maps to a cell in that char's own mode, so a tile can mix
    hi-res and multicolor chars and shapes can cross from one char into the next.  A multicolor pen never paints a hi-res
    char here: the editor (EditorPanel.put) switches the char to multicolor first."""

    def __init__(self, cs: CharSet, slots: list[int], w: int, h: int, tile: int | None = None,
                 views: list[CharView] | None = None):
        self.cs, self.slots, self.w, self.h = cs, list(slots), w, h
        self.views = views if views is not None else [cs.view(i, tile) for i in self.slots]
        self.present = self.slots
        multi = [v.multicolor for v in self.views]
        self.unit = 2 if multi and all(multi) else 1            # a grid cell's width in hi-res pixels
        self.px_w, self.px_h = w * CHAR_W, h * CHAR_H           # the size in hi-res pixels
        self.cols, self.rows = self.px_w // self.unit, self.px_h

    def locate(self, gx: int, gy: int) -> tuple[int, CharView, int, int] | None:
        """(char index, its view, x, y in the char's own cells) for grid cell (gx, gy); None off the grid."""
        if not (0 <= gx < self.cols and 0 <= gy < self.rows):
            return None
        hx = gx * self.unit
        k = (gy // CHAR_H) * self.w + hx // CHAR_W
        v = self.views[k]
        return self.slots[k], v, (hx % CHAR_W) // (2 if v.multicolor else 1), gy % CHAR_H

    def cell_w(self, gx: int, gy: int) -> int:
        """How many grid cells wide the char's own cell at (gx, gy) is."""
        hit = self.locate(gx, gy)
        return max(1, (2 if hit is not None and hit[1].multicolor else 1) // self.unit)

    def color(self, gx: int, gy: int) -> int | None:
        """The C64 color shown at (gx, gy); None off the grid."""
        hit = self.locate(gx, gy)
        if hit is None:
            return None
        _, v, x, y = hit
        return self.cs.pixel_color(v, v.get(x, y))

    def pen_color(self, gx: int, gy: int, pen: int) -> int | None:
        """The C64 color the pen would leave at (gx, gy); None when it can't paint there."""
        hit = self.locate(gx, gy)
        if hit is None:
            return None
        value = hit[1].pen_value(pen)
        if value is None:                                       # it will turn the char multicolor
            return self.cs.pen_color(hit[1].color, pen)
        return self.cs.pixel_color(hit[1], value)

    def set(self, gx: int, gy: int, pen: int) -> bool:
        """Paint the cell with the pen in the char's own mode.  True when it changed."""
        hit = self.locate(gx, gy)
        if hit is None:
            return False
        _, v, x, y = hit
        value = v.pen_value(pen)
        if value is None:
            return False
        return v.set(x, y, value)

    def fill(self, gx: int, gy: int, pen: int) -> bool:
        """Flood fill from (gx, gy) across the whole layout: every cell reached through cells (4 ways) that show
        the same color, whichever char they are in.  The area is found first, then painted."""
        target = self.color(gx, gy)
        if target is None:
            return False
        area, todo = set(), [(gx, gy)]
        while todo:
            x, y = todo.pop()
            if (x, y) in area or self.color(x, y) != target:
                continue
            area.add((x, y))
            todo += [(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)]
        changed = False
        for x, y in area:
            changed |= self.set(x, y, pen)
        return changed


def line_cells(a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
    """Bresenham: every cell from a to b, so a fast drag leaves no gaps."""
    (x0, y0), (x1, y1) = a, b
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err, out = dx + dy, []
    while True:
        out.append((x0, y0))
        if (x0, y0) == (x1, y1):
            return out
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def rect_cells(a: tuple[int, int], b: tuple[int, int], filled: bool = False) -> list[tuple[int, int]]:
    """The outline of the rectangle with corners a and b (either way round), or all of it when filled."""
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    if filled:
        return [(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)]
    out = [(x, y) for x in range(x0, x1 + 1) for y in (y0, y1)]
    out += [(x, y) for y in range(y0 + 1, y1) for x in (x0, x1)]
    return list(dict.fromkeys(out))


def ellipse_cells(a: tuple[int, int], b: tuple[int, int], filled: bool = False) -> list[tuple[int, int]]:
    """The ellipse that fits the box with corners a and b (a circle when the box is square).  A cell is inside when
    its center is; the radii get a quarter cell extra so the shape reaches the box's edges without square corners
    on small circles.  The outline is the inside cells with a side (not just a corner) on the outside: one cell
    thick, with diagonal steps."""
    x0, x1 = sorted((a[0], b[0]))
    y0, y1 = sorted((a[1], b[1]))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) / 2 + 0.25, (y1 - y0) / 2 + 0.25
    inside = {(x, y) for y in range(y0, y1 + 1) for x in range(x0, x1 + 1)
              if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1}
    if filled:
        return sorted(inside, key=lambda c: (c[1], c[0]))
    return sorted(((x, y) for x, y in inside
                   if not {(x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)} <= inside), key=lambda c: (c[1], c[0]))
