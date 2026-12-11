from __future__ import annotations

import bisect
import os
import threading
from pathlib import Path

import pygame

from . import charpad, constants, export, filedialog, palette, petscii, prg, project
from .appicon import make_icon
from .constants import (ACCENT, ALERT, BAR, BTN, BTN_HOT, BTN_OFF, CHAR_H, CHAR_W, COLOR_NAMES, DEFAULT_MAP,
                        DEFAULT_SCREEN, DIM, GRID_LINE, MAX_CHARS, MAX_TILES, PANEL, TEXT, UI_BG, UNDO_LEVELS, WARN)
from .history import History
from .icons import chevron
from .model import (COLORING_NAMES, PEN_BG, PEN_CHAR, PEN_MC1, PEN_MC2, PEN_NAMES, Char, CharSet, CharView, Tile,
                    shown_color)
from .panels.anim_panel import AnimPanel
from .panels.base import Panel
from .panels.char_set_panel import CharSetPanel
from .panels.color_panel import PEN_ORDER, ColorPanel
from .panels.editor_panel import EditorPanel
from .panels.map_panel import MapPanel
from .reference import Reference
from .widgets import Button, TextEdit

LATER = {"compress"}     # top bar buttons not working yet (grayed)
DEFAULT_FILE = "chars.pychar"


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'s' * (n != 1)}"


class App:
    TOP_H = 52
    TOP_GROUPS = (1, 3, 5, 7, 9)    # top_buttons starting a group:
                                    # New | Open Import | Save Save As | Export Compress | Undo Redo | Exit
    TOP_GAP = 21                # the space between two groups (a separator line in the middle)
    STATUS_H = 28
    LEFT_W = 268
    RIGHT_W = 340
    ROW_H = 26

    def __init__(self, char_set: CharSet, status: str = ""):
        pygame.init()
        pygame.display.set_icon(make_icon(64))
        info = pygame.display.get_desktop_sizes()[0]
        self.screen = pygame.display.set_mode(info, pygame.RESIZABLE)
        try:
            pygame._sdl2.Window.from_display_module().maximize()
        except Exception:
            pass
        self.font = pygame.font.SysFont("dejavusans,sans", 16)
        self.small = pygame.font.SysFont("dejavusans,sans", 12)
        self.big = pygame.font.SysFont("dejavusans,sans", 26, bold=True)
        self.clock = pygame.time.Clock()

        self.set = char_set
        self.cur = 0                        # the char in the editor (in the Tile Set view: the char of the tile
                                            # that the colors and the mode buttons act on)
        self.view = "chars"                 # the right panel's tab: "chars" (Char Set) or "tiles" (Tile Set)
        self.workspace = "char"             # the center: "char" (Char Editor), "map" (Map Editor) or "anim" (Anim Set)
        self.map_tab = "screen"             # the Map Editor's tab: "screen" (Screen Editor), "tilemap" (Tile Map) or
                                            # "hires" (Hi-Res Bitmap) or "mc" (Multicolor Bitmap)
        self.hires_color = 1                # the Hi-Res Bitmap's cell color pen (0-15)
        self.mc_colors = {PEN_MC1: 5, PEN_MC2: 2, PEN_CHAR: 1}     # the Multicolor Bitmap's pens' colors
        self.hires_color_mode = False       # the color brush: the tools recolor cells instead of drawing pixels
        self.map_anim: dict[str, int | None] = {"screen": None, "tilemap": None}    # the animation painted with
        self.tile = 0                       # the current tile (when there are any)
        self.tile_slot = 0                  # the cell of the current tile the current char was picked in (a char
                                            # can fill several cells): where PETSCII's Insert and advance goes on
        self.popup: dict | None = None      # a dropdown over everything: rect, draw(), click(pos)
        self.selected: set[int] = {0}       # the chars selected in the set (always holds cur)
        self.anchor = 0                     # where a Shift+click range starts
        self.clipboard: list[tuple] = []    # copied chars (data, color); kept across New, never saved
        self.tile_clipboard: tuple | None = None    # a copied tile (chars, color)
        self.tool = "draw"
        self.pen = PEN_CHAR
        self.rev = 0                        # bumped by every edit
        self.dirty = False
        self.undo_stack: list[bytes] = []
        self.redo_stack: list[bytes] = []
        self.last = self.set.snapshot()     # the state after the last edit
        self.ref = Reference()              # the image under the editor's grid, to trace (never saved)
        self.palettes = palette.palette_sources()
        self.palette_index = 0
        self._thumbs: dict[int, tuple[tuple, pygame.Surface]] = {}     # char -> (key, 1:1)
        self._scaled: dict[int, tuple[int, pygame.Surface]] = {}       # the char set's zoomed thumbnails
        self._tile_pics: dict[int, tuple[tuple, pygame.Surface]] = {}  # tile -> (key, 1:1)
        self.pal_gen = 0                    # bumped when the palette changes (part of the thumbnail key)
        self.bars: list = []                # this frame's scrollbars: (track, content_h, view_h, setter)
        self.bar_drag = None
        self.entry: dict | None = None      # text prompt: title, edit (TextEdit), on_ok(text) -> error or None
        self.key_repeat = False
        self.dialog: dict | None = None     # confirmation: steps (messages), step, options
        self.file_request: dict | None = None   # a native file dialog running on a worker thread
        self.history = History(Path(os.environ["PYCHAR_HISTORY"])) if os.environ.get("PYCHAR_HISTORY") \
            else History()
        if self.set.path is not None and self.set.path.is_file():
            self.last_dir = self.set.path.parent        # a project opened from the command line
        self.running = True
        self.status = status or f"New char set: {len(self.set.chars)} chars, no tiles yet"
        self.alert = ""                     # the status, when it says something could not be done (shown red)

        self.color_panel = ColorPanel(self)
        self.editor = EditorPanel(self)
        self.char_panel = CharSetPanel(self)
        self.anim_panel = AnimPanel(self)
        self.map_panel = MapPanel(self)
        self.panels: list[Panel] = [self.color_panel, self.editor, self.char_panel]
        self.grab: Panel | None = None      # the panel a held mouse button was pressed in
        self.top_buttons = [Button("New", "new"), Button("Open", "open"), Button("Import", "import"),
                            Button("Save", "save"), Button("Save As", "save_as"), Button("Export", "export"),
                            Button("Compress", "compress"),
                            Button("Undo", "undo"), Button("Redo", "redo"),
                            Button("Exit", "exit")]
        self.apply_set_palette()
        self.update_caption()

    # ---- model ----------------------------------------------------------------------------------

    @property
    def char(self) -> Char:
        return self.set.chars[self.cur]

    @property
    def ctx_tile(self) -> int | None:
        """The tile chars are shown in (Per Tile coloring): the current tile, or None while there are no tiles."""
        return self.tile if self.set.tiles else None

    @property
    def char_view(self) -> CharView:
        """The current char, in the mode it has where it is shown."""
        return self.set.view(self.cur, self.ctx_tile)

    def mark(self) -> None:
        """Called after every edit: the snapshot taken after the previous edit goes on the undo stack."""
        self.dirty = True
        self.rev += 1
        blob = self.set.snapshot()
        if blob != self.last:
            self.undo_stack.append(self.last)
            del self.undo_stack[:-UNDO_LEVELS]
            self.redo_stack.clear()
            self.last = blob

    def undo(self) -> None:
        if not self.undo_stack:
            self.status = "Nothing to undo"
            return
        self.redo_stack.append(self.last)
        self.last = self.undo_stack.pop()
        self.restore("Undo")

    def redo(self) -> None:
        if not self.redo_stack:
            self.status = "Nothing to redo"
            return
        self.undo_stack.append(self.last)
        self.last = self.redo_stack.pop()
        self.restore("Redo")

    def restore(self, what: str) -> None:
        self.set.restore(self.last)
        self.cur = min(self.cur, len(self.set.chars) - 1)
        self.tile = max(0, min(self.tile, len(self.set.tiles) - 1))
        self.selected, self.anchor = {self.cur}, self.cur
        self.map_anim = {k: (v if v is not None and v < len(self.set.anims) else None) for k, v in self.map_anim.items()}
        self.clear_caches()
        self.rev += 1
        self.dirty = True
        self.status = what

    def clear_caches(self) -> None:
        self._thumbs.clear()
        self._scaled.clear()
        self._tile_pics.clear()

    def warn(self, msg: str) -> None:
        """A status message about something that was not done: shown in red until the status changes."""
        self.status = self.alert = msg

    # ---- views and selection ----

    def set_workspace(self, ws: str) -> None:
        """Char Editor ("char"), Map Editor ("map") or Anim Set ("anim") in the center."""
        if ws == self.workspace:
            return
        if self.workspace == "map":
            self.map_panel.apply()                  # a size being typed is applied
            self.map_panel.escape()
        self.workspace = ws
        self.editor.escape()
        if ws != "anim":
            self.anim_panel.pause()
        if ws == "anim":
            self.status = ("Anim Set: pick chars (or a tile) in the right panel and Add Frame;  Space plays / "
                           "pauses, Esc stops")
        elif ws == "map":
            self.editor.layout_strip()
            if self.on_hires:
                self.hires_pen()
            self.status = ("Map Editor: paint with the current char / tile, right button erases;  wheel zooms, "
                           "middle drag pans")
        else:
            self.status = "Char Editor"

    @property
    def on_hires(self) -> bool:
        """The Map Editor's Hi-Res Bitmap tab is shown."""
        return self.workspace == "map" and self.map_tab == "hires"

    @property
    def on_mc(self) -> bool:
        """The Map Editor's Multicolor Bitmap tab is shown."""
        return self.workspace == "map" and self.map_tab == "mc"

    @property
    def on_bitmap(self) -> bool:
        """One of the Map Editor's bitmap tabs is shown."""
        return self.workspace == "map" and self.map_tab in ("hires", "mc")

    def clear_mc_bitmap(self) -> None:
        """Every multicolor bitmap pixel back to the background and every cell to the default colors, after asking.
        One undo step."""
        from .model import MC_COLORS
        cs = self.set
        screen, colorram = MC_COLORS[0] << 4 | MC_COLORS[1], MC_COLORS[2]
        if not any(cs.mc_bitmap) and set(cs.mc_screen) == {screen} and set(cs.mc_colorram) == {colorram}:
            self.status = "The multicolor bitmap is already empty"
            return

        def clear() -> None:
            cs.mc_bitmap[:] = bytes(len(cs.mc_bitmap))
            cs.mc_screen[:] = bytes([screen]) * len(cs.mc_screen)
            cs.mc_colorram[:] = bytes([colorram]) * len(cs.mc_colorram)
            self.mark()
            self.status = "Multicolor bitmap cleared: every pixel the background, every cell's colors the default  (Ctrl+Z undoes)"
        self.choose("Clear the multicolor bitmap?  Every pixel becomes the background and every cell gets the default "
                    "colors.", [("Clear", clear), ("Cancel", None)])

    def hires_pen(self) -> None:
        """The Hi-Res Bitmap has no multicolor pens: Multicolor 1 / 2 give way to the cell color."""
        if self.pen in (PEN_MC1, PEN_MC2):
            self.pen = PEN_CHAR

    def clear_bitmap(self) -> None:
        """Every hi-res bitmap pixel off and every cell color white, after asking.  One undo step."""
        cs = self.set
        if not any(cs.bitmap) and all(c == 1 for c in cs.bitmap_colors):
            self.status = "The hi-res bitmap is already empty"
            return

        def clear() -> None:
            cs.bitmap[:] = bytes(len(cs.bitmap))
            cs.bitmap_colors[:] = bytes([1]) * len(cs.bitmap_colors)
            self.mark()
            self.status = "Hi-res bitmap cleared: every pixel off, every cell white  (Ctrl+Z undoes)"
        self.choose("Clear the hi-res bitmap?  Every pixel is turned off and every cell color set to white.",
                    [("Clear", clear), ("Cancel", None)])

    @staticmethod
    def anim_names(anims) -> str:
        names = [f'"{a.name}"' for a in anims]
        return ", ".join(names[:3]) + (", ..." if len(names) > 3 else "")

    @property
    def last_dir(self) -> Path:
        """The folder of the last project opened or saved (remembered in history.json)."""
        return self.history.folder("project_dir", Path(os.getcwd()))

    @last_dir.setter
    def last_dir(self, folder: Path) -> None:
        self.history.remember("project_dir", folder)

    @staticmethod
    def resolve(text: str, ext: bool = True) -> Path:
        """A typed path: ~ expanded, relative to the working folder; ext: with the .pychar extension."""
        p = Path(os.path.expanduser(text))
        p = project.with_ext(p) if ext else p
        return p if p.is_absolute() else Path(os.getcwd()) / p

    def set_view(self, view: str) -> None:
        """Switch the right panel's tab.  The Tile Set view opens the current tile."""
        if view == self.view:
            return
        self.view = view
        self.editor.escape()
        if view == "tiles":
            if self.set.tiles:
                self.set_tile(self.tile)
            else:
                self.status = "Tile Set: no tiles yet (Add creates one)"
        else:
            self.selected, self.anchor = {self.cur}, self.cur
            self.char_panel.show(self.cur)
            self.status = f"Char {self.cur}"

    def set_tile(self, t: int) -> None:
        """Edit tile t (its first char gets the focus unless the current char is in it)."""
        if not self.set.tiles:
            return
        self.tile = max(0, min(len(self.set.tiles) - 1, t))
        chars = self.set.tiles[self.tile].chars
        self.focus(self.cur if self.cur in chars else chars[0])
        self.char_panel.tiles.show(self.tile)
        self.status = f"Tile {self.tile} ({self.set.tile_w}x{self.set.tile_h}): chars " + ", ".join(
            map(str, chars[:12])) + (", ..." if len(chars) > 12 else "")

    def focus(self, i: int) -> None:
        """Make char i the current one without leaving the tile."""
        if 0 <= i < len(self.set.chars):
            self.cur = i
            self.selected, self.anchor = {i}, i
            if self.set.tiles:                      # its first cell in the tile (the editor's click says which)
                chars = self.set.tiles[self.tile].chars
                self.tile_slot = chars.index(i) if i in chars else 0

    def brush_picked(self) -> None:
        """The user picked a char / tile in the right panel: in the Map Editor, paint with it again (not with an
        animation)."""
        if self.workspace == "map" and self.map_anim.get(self.map_tab) is not None:
            self.map_anim[self.map_tab] = None

    def select(self, i: int) -> None:
        self.cur = max(0, min(len(self.set.chars) - 1, i))
        self.selected, self.anchor = {self.cur}, self.cur
        self.status = f"Char {self.cur}"

    def select_toggle(self, i: int) -> None:
        """Ctrl+click: add char i to the selection, or take it out (the last one selected stays)."""
        if not 0 <= i < len(self.set.chars):
            return
        self.anchor = i
        if i not in self.selected:
            self.selected.add(i)
            self.cur = i
        elif len(self.selected) > 1:
            self.selected.discard(i)
            if self.cur == i:
                self.cur = min(self.selected, key=lambda j: (abs(j - i), j))
        self.selection_status()

    def select_range(self, i: int) -> None:
        """Shift+click / Shift+arrows: every char from the anchor to i."""
        i = max(0, min(len(self.set.chars) - 1, i))
        self.anchor = max(0, min(len(self.set.chars) - 1, self.anchor))
        self.selected = set(range(min(self.anchor, i), max(self.anchor, i) + 1))
        self.cur = i
        self.selection_status()

    def selection_status(self) -> None:
        n = len(self.selected)
        self.status = f"{n} chars selected (Delete removes them)" if n > 1 else f"Char {self.cur}"

    def chars_only(self, what: str) -> bool:
        """Deleting, cutting and pasting chars work in the Char Set view only."""
        if self.view == "tiles":
            self.status = f"{what} works on the chars: switch to the Char Set tab first (the Tile Set has its own)"
            return False
        return True

    # ---- chars ----

    def copy_selected(self) -> None:
        sel = sorted(i for i in self.selected if 0 <= i < len(self.set.chars))
        self.clipboard = [self.set.chars[i].as_tuple() for i in sel]
        self.status = f"Copied {plural(len(self.clipboard), 'char')}"

    def cut_selected(self) -> None:
        if not self.chars_only("Cut"):
            return
        self.copy_selected()
        n = len(self.clipboard)
        self.delete_selected(f"Cut {plural(n, 'char')} (Ctrl+V pastes them, Ctrl+Z undoes)")

    def paste(self, insert: bool = False) -> None:
        """Ctrl+V: the copied chars over the chars from the current one on (one copied char goes into every selected
        char).  Ctrl+Shift+V: inserted before the current one.  The set never grows past 256 chars."""
        if not self.chars_only("Paste"):
            return
        if not self.clipboard:
            self.status = "Nothing to paste (Ctrl+C copies the selected chars)"
            return
        clip = [Char(*item) for item in self.clipboard]
        chars = self.set.chars

        def finish(targets: list[int], note: str = "") -> None:
            self.cur = targets[0]
            self.selected, self.anchor = set(targets), self.cur
            self.mark()
            n = len(targets)
            span = (f"{targets[0]}" if n == 1 else f"{targets[0]}-{targets[-1]}"
                    if targets == list(range(targets[0], targets[-1] + 1)) else ", ".join(map(str, targets)))
            self.status = f"{'Inserted' if insert else 'Pasted'} {plural(n, 'char')} at {span}{note}"

        if insert:
            at = self.cur
            self.insert_chars(at, clip, lambda: finish(list(range(at, at + len(clip)))))
            return
        if len(clip) == 1 and len(self.selected) > 1:
            targets = sorted(self.selected)
            clip = [Char(*self.clipboard[0]) for _ in targets]
        else:
            targets = list(range(self.cur, min(MAX_CHARS, self.cur + len(clip))))
        note = f" ({len(clip) - len(targets)} left out: a char set holds at most {MAX_CHARS})" \
            if len(targets) < len(clip) else ""
        while len(chars) <= targets[-1]:
            chars.append(Char())
        for i, c in zip(targets, clip):
            chars[i] = c
        self.clear_caches()
        finish(targets, note)

    def full(self, n: int) -> bool:
        """True (and the user is told) when n more chars would not fit the set."""
        if len(self.set.chars) + n <= MAX_CHARS:
            return False
        self.warn(f"The char set is full: it holds at most {MAX_CHARS} chars (all the C64 can use at once).  "
                  f"Delete chars first to make room.")
        return True

    def insert_chars(self, at: int, new: list[Char], done) -> None:
        """Put chars into the set before char at; the tiles and char animations keep showing the same chars.  done()
        then sets the current char, the status and marks the edit."""
        if self.full(len(new)):
            return
        n = len(new)
        self.set.chars[at:at] = new
        self.set.remap_tile_chars(lambda i: i + n if i >= at else i)
        self.set.remap_char_frames(lambda i: i + n if i >= at else i)
        self.set.remap_screen_chars(lambda i: i + n if i >= at else i)
        self.clear_caches()
        done()

    def add_char(self, insert: bool = False) -> None:
        """Add one empty char (one undo step): at the end of the set, or (insert) before the current one."""
        if not self.chars_only("Insert" if insert else "Add"):
            return
        at = self.cur if insert else len(self.set.chars)

        def done() -> None:
            self.cur, self.selected, self.anchor = at, {at}, at
            self.mark()
            self.char_panel.show(at)
            self.status = (f"{'Inserted' if insert else 'Added'} empty char {at} "
                           f"({len(self.set.chars)} chars, Ctrl+Z to undo)")

        self.insert_chars(at, [Char(color=self.set.chars[self.cur].color)], done)

    def insert_char_copy(self, at: int, char: Char, what: str) -> None:
        """Rotate's Add as a new copy: the turned char inserted at `at`."""
        def done() -> None:
            self.focus(at)
            self.mark()
            self.char_panel.show(at)
            self.status = f"Char {at} added: {what}  (Ctrl+Z undoes)"

        self.insert_chars(at, [char], done)

    def delete_selected(self, status: str = "") -> None:
        """Remove the selected chars (one undo step).  Deleting them all leaves one empty char.  When a tile uses one
        of them (those cells then show char 0) or a char animation shows one (those frames go) the user is asked
        first."""
        if not self.chars_only("Cut" if status else "Delete"):
            return
        cs = self.set
        gone = sorted(i for i in self.selected if 0 <= i < len(cs.chars))
        if not gone:
            return
        used, shown, on_screen = cs.tiles_using(gone), cs.char_anims_using(gone), cs.screen_uses(gone)
        if not used and not shown and not on_screen:
            self._delete(gone, status)
            return
        what = f"char {gone[0]}" if len(gone) == 1 else f"these {len(gone)} chars"
        it = "it" if len(gone) == 1 else "them"
        msg = f"{'Cut' if status else 'Delete'} {what}?"
        if used:
            names = ", ".join(map(str, used[:8])) + (f" and {len(used) - 8} more" if len(used) > 8 else "")
            msg += (f"  Tile{'s' * (len(used) != 1)} {names} use{'s' * (len(used) == 1)} {it}: those cells will "
                    f"show char 0 instead.")
        if shown:
            msg += (f"  Char animation{'s' * (len(shown) != 1)} {self.anim_names(shown)} show{'s' * (len(shown) == 1)}"
                    f" {it}: those frames will be removed.")
        if on_screen:
            msg += f"  The screen (Map Editor) shows {it}: those cells will show char 0."
        self.confirm([msg], lambda: self._delete(gone, status))

    def _delete(self, gone: list[int], status: str = "") -> None:
        n = len(self.set.chars)
        for i in reversed(gone):
            del self.set.chars[i]
        dead = set(gone)
        self.set.remap_tile_chars(lambda i: None if i in dead else i - bisect.bisect(gone, i))
        self.set.remap_char_frames(lambda i: None if i in dead else i - bisect.bisect(gone, i))
        self.set.remap_screen_chars(lambda i: None if i in dead else i - bisect.bisect(gone, i))
        if not self.set.chars:
            self.set.chars.append(Char())
        self.clear_caches()
        self.cur = min(gone[0], len(self.set.chars) - 1)
        self.selected, self.anchor = {self.cur}, self.cur
        self.mark()
        self.status = status or (f"Deleted {plural(len(gone), 'char')} (Ctrl+Z to undo)"
                                 + ("; one empty char left" if len(gone) == n else ""))

    # ---- the screen (Map Editor) ----

    def resize_screen(self, w: int, h: int) -> None:
        """A new screen size: the right / bottom are cut, or padded with char 0.  One undo step."""
        cs = self.set
        ow, oh = cs.screen_w, cs.screen_h
        if (w, h) == (ow, oh):
            return
        cs.resize_screen(w, h)
        self.mark()
        how = []
        if w != ow:
            how.append(f"{'cut' if w < ow else 'padded'} on the right")
        if h != oh:
            how.append(f"{'cut' if h < oh else 'padded'} at the bottom")
        self.status = f"Screen {ow}x{oh} -> {w}x{h}: {' and '.join(how)}  (Ctrl+Z undoes)"

    def clear_screen(self) -> None:
        """Every screen cell back to char 0.  One undo step."""
        cs = self.set
        if not any(cs.screen):
            self.status = "The screen is already empty (every cell char 0)"
            return
        cs.screen[:] = bytes(len(cs.screen))
        self.mark()
        self.status = "Screen cleared: every cell char 0  (Ctrl+Z undoes)"

    def resize_map(self, w: int, h: int) -> None:
        """A new tile map size: the right / bottom are cut, or padded with tile 0.  One undo step."""
        cs = self.set
        ow, oh = cs.map_w, cs.map_h
        if (w, h) == (ow, oh):
            return
        cs.resize_map(w, h)
        self.mark()
        how = []
        if w != ow:
            how.append(f"{'cut' if w < ow else 'padded'} on the right")
        if h != oh:
            how.append(f"{'cut' if h < oh else 'padded'} at the bottom")
        self.status = f"Tile map {ow}x{oh} -> {w}x{h}: {' and '.join(how)}  (Ctrl+Z undoes)"

    def clear_map(self) -> None:
        """Every tile map cell back to tile 0.  One undo step."""
        cs = self.set
        if not any(cs.tilemap):
            self.status = "The tile map is already empty (every cell tile 0)"
            return
        cs.tilemap[:] = bytes(len(cs.tilemap))
        self.mark()
        self.status = "Tile map cleared: every cell tile 0  (Ctrl+Z undoes)"

    # ---- tiles ----

    def new_tile_chars(self) -> tuple[list[int], str]:
        """The chars a new tile starts with: the selected chars when exactly W x H are selected in the Char Set,
        else the first blank chars no tile uses yet (char 0 when there aren't enough)."""
        cs = self.set
        need = cs.tile_size
        sel = sorted(self.selected)
        if self.view == "chars" and len(sel) == need and need > 1:
            return sel, "the selected chars"
        used = {i for t in cs.tiles for i in t.chars}
        free = [i for i, c in enumerate(cs.chars) if i not in used and c.is_blank()][:need]
        if len(free) == need:
            return free, "blank chars no tile used yet"
        return free + [0] * (need - len(free)), "char 0 where no blank, unused char was left"

    def add_tile(self, insert: bool = False) -> None:
        """Add (at the end) or insert (before the current tile) a new tile.  One undo step."""
        cs = self.set
        if len(cs.tiles) >= MAX_TILES:
            self.warn(f"The tile set is full: at most {MAX_TILES} tiles")
            return
        chars, how = self.new_tile_chars()
        at = self.tile if insert and cs.tiles else len(cs.tiles)
        color = cs.tiles[self.tile].color if cs.tiles else cs.color
        cs.tiles.insert(at, Tile(chars, color))
        cs.remap_tile_frames(lambda t: t + 1 if t >= at else t)     # tile animations keep their tiles
        old = len(cs.tiles) - 1                                     # and so does the tile map (its cells only
        cs.remap_map_tiles(lambda t: t + 1 if at <= t < old else t)  # point at real tiles once there are any)
        self._tile_pics.clear()
        if self.view != "tiles":
            self.view = "tiles"
        self.tile = at
        self.focus(chars[0])
        self.mark()
        self.char_panel.tiles.show(at)
        self.status = (f"{'Inserted' if insert else 'Added'} tile {at} ({cs.tile_w}x{cs.tile_h}) using {how}: "
                       + ", ".join(map(str, chars[:12])) + (", ..." if len(chars) > 12 else "") + "  (Ctrl+Z undoes)")

    def add_tile_from_copies(self, copies: list[Char], what: str) -> None:
        """Rotate's Add as a new copy in the Tile Set view: the turned chars appended to the char set, and a new tile
        of them after the current tile."""
        cs = self.set
        if self.full(len(copies)):
            return
        if len(cs.tiles) >= MAX_TILES:
            self.warn(f"The tile set is full: at most {MAX_TILES} tiles")
            return
        first = len(cs.chars)
        cs.chars.extend(copies)
        at = self.tile + 1
        cs.tiles.insert(at, Tile(list(range(first, first + len(copies))), cs.tiles[self.tile].color))
        cs.remap_tile_frames(lambda t: t + 1 if t >= at else t)
        cs.remap_map_tiles(lambda t: t + 1 if at <= t < len(cs.tiles) - 1 else t)
        self.clear_caches()
        self.tile = at
        self.focus(first)
        self.mark()
        self.char_panel.tiles.show(at)
        self.status = (f"Tile {at} added: {what}, as new chars {first}-{first + len(copies) - 1}  (Ctrl+Z undoes)")

    def copy_tile(self) -> None:
        if self.set.tiles:
            self.tile_clipboard = self.set.tiles[self.tile].as_tuple()
            self.status = f"Copied tile {self.tile}"

    def paste_tile(self) -> None:
        """The copied tile over the current one (a new tile when there are none).  When the tile size changed since
        the copy, it is cropped / padded with char 0."""
        cs = self.set
        if self.tile_clipboard is None:
            self.status = "Nothing to paste (Copy copies the current tile)"
            return
        chars, color = self.tile_clipboard
        tile = Tile(list(chars), color)
        if len(tile.chars) != cs.tile_size:
            tile.chars = (tile.chars + [0] * cs.tile_size)[:cs.tile_size]
        if cs.tiles:
            cs.tiles[self.tile] = tile
        else:
            cs.tiles.append(tile)
            self.tile = 0
        self._tile_pics.clear()
        self.focus(tile.chars[0])
        self.mark()
        self.status = f"Pasted over tile {self.tile} (Ctrl+Z undoes)"

    def delete_tile(self) -> None:
        """Remove the current tile (one undo step); when a tile animation shows it the user is asked first."""
        cs = self.set
        if not cs.tiles:
            return
        shown, on_map = cs.tile_anims_using([self.tile]), cs.map_uses([self.tile])
        if shown or on_map:
            msg = f"Delete tile {self.tile}?"
            if shown:
                msg += (f"  Tile animation{'s' * (len(shown) != 1)} {self.anim_names(shown)} "
                        f"show{'s' * (len(shown) == 1)} it: those frames will be removed.")
            if on_map:
                msg += "  The tile map (Map Editor) shows it: those cells will show tile 0."
            self.confirm([msg], self._delete_tile)
        else:
            self._delete_tile()

    def _delete_tile(self) -> None:
        cs = self.set
        t = self.tile
        del cs.tiles[t]
        cs.remap_tile_frames(lambda f: None if f == t else f - (f > t))
        cs.remap_map_tiles(lambda f: None if f == t else f - (f > t))
        self._tile_pics.clear()
        self.tile = max(0, min(t, len(cs.tiles) - 1))
        if cs.tiles:
            self.focus(cs.tiles[self.tile].chars[0])
        self.mark()
        self.status = (f"Deleted tile {t} (its chars stay in the char set; Ctrl+Z undoes)"
                       + ("" if cs.tiles else ".  No tiles left"))

    def set_tile_size(self, w: int, h: int) -> None:
        """Change the tile size.  With tiles present, after a warning: each tile keeps its top-left part, new cells
        show char 0.  One undo step."""
        cs = self.set
        if (w, h) == (cs.tile_w, cs.tile_h):
            return

        def apply() -> None:
            cs.resize_tiles(w, h)
            self._tile_pics.clear()
            self.mark()
            self.status = f"Tile size {w}x{h} ({plural(w * h, 'char')} a tile; Ctrl+Z undoes)"

        if not cs.tiles:
            apply()
            return
        self.confirm([f"Change the tile size from {cs.tile_w}x{cs.tile_h} to {w}x{h}?  Every tile keeps its "
                      f"top-left chars: cells that no longer fit are dropped, new cells show char 0."], apply)

    def tile_image(self, t: int) -> pygame.Surface:
        """Tile t at 1:1, every char in the colors it has in that tile."""
        cs = self.set
        tile = cs.tiles[t]
        key = (tuple(tile.chars), tuple(bytes(cs.chars[i].data) if i < len(cs.chars) else b"" for i in tile.chars),
               tuple(cs.char_color(i, t) for i in tile.chars), cs.bg, cs.mc1, cs.mc2, cs.tile_w, self.pal_gen)
        hit = self._tile_pics.get(t)
        if hit is not None and hit[0] == key:
            return hit[1]
        surf = pygame.Surface((cs.tile_w * CHAR_W, cs.tile_h * CHAR_H))
        surf.fill(constants.C64[cs.bg])
        for k, i in enumerate(tile.chars):
            if i < len(cs.chars):
                cs.draw_pixels(cs.view(i, t), surf, (k % cs.tile_w) * CHAR_W, (k // cs.tile_w) * CHAR_H)
        self._tile_pics[t] = (key, surf)
        return surf

    def thumb(self, i: int, scale: int = 1) -> pygame.Surface:
        """Char i at 1:1 (or scaled up), in the colors it has outside a tile (Per Tile: the current tile's),
        re-rendered only when what it shows changed."""
        cs = self.set
        c = cs.chars[i]
        key = (bytes(c.data), cs.char_color(i, self.ctx_tile), cs.bg, cs.mc1, cs.mc2, self.pal_gen)
        hit = self._thumbs.get(i)
        if hit is None or hit[0] != key:
            hit = (key, cs.render(i, self.ctx_tile))
            self._thumbs[i] = hit
            self._scaled.pop(i, None)
        if scale == 1:
            return hit[1]
        sc = self._scaled.get(i)
        if sc is None or sc[0] != scale:
            sc = (scale, pygame.transform.scale(hit[1], (CHAR_W * scale, CHAR_H * scale)))
            self._scaled[i] = sc
        return sc[1]

    # ---- tools, pens and colors ----

    def set_tool(self, tool: str) -> None:
        self.tool = tool
        self.status = {"fill": "Fill: click an area to fill it with the pen (right click: background)",
                       "draw2": "Thick pen: 2x2 marks",
                       "air": (f"Airbrush: hold to spray single pixels (right button: background); spray size "
                               f"{self.editor.air_w} x {self.editor.air_h} (click the airbrush again to change it)"),
                       "line": "Line: drag from one end to the other (right drag: background, Esc cancels)",
                       "rect": "Rectangle: drag from one corner to the other (Shift: square, right drag: "
                               "background, Esc cancels)",
                       "rectf": "Filled rectangle: drag from one corner to the other (Shift: square, right drag: "
                                "background, Esc cancels)",
                       "circle": "Circle: drag out the box it fits in (Shift: round, right drag: background, "
                                 "Esc cancels)",
                       "circlef": "Filled circle: drag out the box it fits in (Shift: round, right drag: "
                                  "background, Esc cancels)",
                       }.get(tool, "Pen: single pixels")

    def set_pen(self, pen: int) -> None:
        if self.on_hires and pen in (PEN_MC1, PEN_MC2):
            self.status = (f"{PEN_NAMES[pen]}: not in the hi-res bitmap (one color a cell, plus the background); "
                           f"use pen 1 or 2")
            return
        self.pen = pen
        if self.on_mc:
            from .panels.hires import MC_PEN_NAMES
            self.status = (f"Pen: {MC_PEN_NAMES[pen]}"
                           + ("  (the color brush is on: the tools recolor its color in the cells)"
                              if self.hires_color_mode and pen != PEN_BG else ""))
            return
        if self.on_hires:
            self.status = (f"Pen: {'Background (pixels off)' if pen == PEN_BG else 'Cell color (pixels on)'}"
                           + ("  (the color brush is on: the tools recolor cells)" if self.hires_color_mode else ""))
            return
        if pen in (PEN_MC1, PEN_MC2) and not self.char_view.multicolor:
            self.status = (f"Pen: {PEN_NAMES[pen]}  (char {self.cur} is hi-res: drawing with it makes the char "
                           f"multicolor)")
        else:
            self.status = f"Pen: {PEN_NAMES[pen]}"

    def pen_slot_color(self, pen: int) -> int:
        """The value a pen is set to for the current char: for the char color, the color RAM value (0-7, plus 8
        when the char is multicolor)."""
        cs = self.set
        if pen == PEN_CHAR and self.on_hires:
            return self.hires_color
        if pen == PEN_BG and self.on_bitmap:                # each bitmap has its own background
            return cs.mc_bg if self.on_mc else cs.bitmap_bg
        if pen != PEN_BG and self.on_mc:
            return self.mc_colors[pen]
        if pen == PEN_CHAR:
            return cs.char_color(self.cur, self.ctx_tile)
        return {PEN_BG: cs.bg, PEN_MC1: cs.mc1, PEN_MC2: cs.mc2}[pen]

    def pen_shown_color(self, pen: int) -> int:
        """The color a pen draws in the current char (0-15; the char color is always 0-7)."""
        c = self.pen_slot_color(pen)
        return shown_color(c) if pen == PEN_CHAR and not self.on_bitmap else c

    def set_pen_color(self, pen: int, c: int) -> None:
        cs = self.set
        if pen == PEN_BG and self.on_bitmap:                # the bitmap's own background, not the project's
            c &= 15
            if self.pen_slot_color(pen) == c:
                return
            if self.on_mc:
                cs.mc_bg = c
            else:
                cs.bitmap_bg = c
            self.mark()
            self.status = (f"{'Multicolor' if self.on_mc else 'Hi-res'} bitmap background: {COLOR_NAMES[c]} ({c})  "
                           f"(its own $D021; the project's background stays)")
            return
        if pen != PEN_BG and self.on_mc:
            from .panels.hires import MC_PEN_NAMES
            self.mc_colors[pen] = c & 15
            self.status = (f"{MC_PEN_NAMES[pen]}: {COLOR_NAMES[c & 15]} ({c & 15})"
                           + ("  (the color brush paints it on the cells)" if self.hires_color_mode
                              else "  (pixels drawn with this pen take it, and so does their whole cell)"))
            return
        if pen == PEN_CHAR and self.on_hires:
            self.hires_color = c & 15
            self.status = (f"Cell color: {COLOR_NAMES[c & 15]} ({c & 15})"
                           + ("  (the color brush paints it on the cells)" if self.hires_color_mode
                              else "  (pixels drawn take it, and so does their whole 8x8 cell)"))
            return
        if pen == PEN_CHAR:
            self.set_char_color(c)
            return
        if self.pen_slot_color(pen) == c:
            return
        if pen == PEN_BG:
            cs.bg = c
        elif pen == PEN_MC1:
            cs.mc1 = c
        else:
            cs.mc2 = c
        self.mark()
        self.status = f"{PEN_NAMES[pen]}: {COLOR_NAMES[c]} ({c}), for every char"

    def color_holders(self, char: int | None = None) -> tuple[list, str]:
        """What keeps the char color under the coloring method, and its name for the status: the project (Per
        Project, or Per Tile with no tiles yet), the current tile, or chars (char, else the current char in the Tile
        Set view and every selected char in the Char Set).  Each holder has a .color: 0-7, plus 8 for multicolor."""
        cs = self.set
        if cs.coloring == "project" or (cs.coloring == "tile" and not cs.tiles):
            return [cs], ("Every char" if cs.coloring == "project" else "Every char (no tiles yet: the project color)")
        if cs.coloring == "tile":
            return [cs.tiles[self.tile]], f"Tile {self.tile}"
        targets = [char] if char is not None else [self.cur] if self.view == "tiles" else sorted(self.selected)
        return ([cs.chars[i] for i in targets],
                f"Char {targets[0]}" if len(targets) == 1 else plural(len(targets), "char"))

    def change_char_color(self, fn, char: int | None = None) -> str | None:
        """Every holder's color becomes fn(its color).  Returns the holders' name, or None when nothing changed
        (no undo step is made here: the caller marks)."""
        holders, what = self.color_holders(char)
        new = [fn(h.color) & 15 for h in holders]
        if all(h.color == c for h, c in zip(holders, new)):
            return None
        for h, c in zip(holders, new):
            h.color = c
        return what

    def set_char_color(self, c: int) -> None:
        """The char color 0-7 (all a char can have), where the coloring method keeps it.  Each char keeps its mode
        (hi-res or multicolor).  One undo step."""
        c &= 7
        what = self.change_char_color(lambda old: c | (old & 8))
        if what is None:
            return
        self.mark()
        self.status = f"{what}: char color {COLOR_NAMES[c]} ({c})"

    def set_attr(self, v: int, targets: list[int]) -> None:
        """Chars `targets` get attribute v (0-15, CharPad's material).  One undo step."""
        v &= 15
        chars = [self.set.chars[i] for i in targets]
        if all(c.attr == v for c in chars):
            self.status = f"Attribute {v:X}: no change"
            return
        for c in chars:
            c.attr = v
        self.mark()
        if len(targets) == 1:
            self.status = f"Char {targets[0]}: attribute {v:X}  (L1 ${self.set.l1_byte(targets[0]):02X})"
        else:
            self.status = f"{plural(len(targets), 'char')}: attribute {v:X}"

    def set_mode(self, multicolor: bool) -> None:
        """Hi-res / Multicolor buttons (M key): bit 3 of the char color (the color itself stays).  One undo step."""
        if self.editor.no_tiles:
            return
        what = self.change_char_color(lambda old: (old & 7) | (8 if multicolor else 0))
        if what is None:
            return
        self.mark()
        self.status = f"{what}: {'multicolor (4 x 8, fat pixels)' if multicolor else 'hi-res (8 x 8)'}"

    def stamp_petscii(self, set_index: int, code: int, advance: bool = False) -> None:
        """The PETSCII window: glyph `code` of set `set_index` replaces the current char, as hi-res (a multicolor
        char is switched to hi-res, keeping its color; under Per Project / Per Tile coloring every char / the tile
        with it).  advance: then go on to the next char (Insert and advance).  One undo step per stamp."""
        if self.editor.no_tiles:
            self.status = "No tiles yet: Add in the Tile Set panel creates one"
            return
        i = self.cur
        self.char.data[:] = petscii.glyph(set_index, code)
        switched = self.change_char_color(lambda old: old & 7, i) if self.char_view.multicolor else None
        self.mark()
        self.status = (f"Char {i}: PETSCII ${code:02X} stamped" + (f" ({switched} switched to hi-res)" if switched
                                                                    else ""))
        if advance:
            self.advance_cell()

    def advance_cell(self) -> None:
        """Insert and advance: the next char (Char Set), or the next cell of the current tile (Tile Set)."""
        done = self.status
        if self.view == "tiles":
            chars = self.set.tiles[self.tile].chars
            k = self.tile_slot if 0 <= self.tile_slot < len(chars) and chars[self.tile_slot] == self.cur \
                else chars.index(self.cur)
            if k + 1 >= len(chars):
                self.status = f"{done};  that was the tile's last cell"
                return
            self.focus(chars[k + 1])
            self.tile_slot = k + 1
            self.status = f"{done};  next: cell {k + 1} of tile {self.tile} (char {self.cur})"
            return
        if self.cur + 1 >= len(self.set.chars):
            self.status = f"{done};  that was the last char"
            return
        self.select(self.cur + 1)
        self.char_panel.show(self.cur)
        self.status = f"{done};  next: char {self.cur}"

    def make_multicolor(self, char: int, pen: int) -> None:
        """A multicolor pen used on hi-res char `char`: switch it to multicolor (under Per Project / Per Tile
        coloring, every char / the whole tile with it).  The editor marks the undo step with the drawing."""
        what = self.change_char_color(lambda old: old | 8, char)
        if what is not None:
            self.status = (f"{what} switched to multicolor to draw with {PEN_NAMES[pen]}  (Hi-res or M switches "
                           f"back; Ctrl+Z undoes)")

    def set_coloring(self, coloring: str) -> None:
        cs = self.set
        if cs.coloring == coloring:
            return
        cs.coloring = coloring
        self.mark()
        note = {"project": "one char color for every char",
                "tile": ("each tile has its own char color" if cs.tiles
                         else "each tile has its own char color; no tiles yet, so the project color is used"),
                "char": "each char has its own color"}[coloring]
        self.status = f"Coloring: {COLORING_NAMES[coloring]} ({note}; Ctrl+Z undoes)"

    def swap_pens(self, a: int, b: int) -> None:
        """Color Swaps: after a confirmation, every pixel of pen a in the current char becomes pen b and every b
        becomes a (the colors themselves don't change).  One undo step."""
        i = self.cur
        na, nb = PEN_NAMES[a], PEN_NAMES[b]

        def apply() -> None:
            if self.set.view(i, self.ctx_tile).swap(a, b):
                self.mark()
                self.status = f"Char {i}: {na} and {nb} pixels swapped (Ctrl+Z undoes)"
            else:
                self.status = f"Char {i}: no {na} or {nb} pixels to swap"

        self.confirm([f"Swap the {na} and {nb} pixels in char {i}?  Every {na} pixel becomes {nb} and every "
                      f"{nb} pixel becomes {na} (the colors themselves don't change)."], apply)

    # ---- palette ----

    def choose_palette(self, i: int) -> None:
        label, path = self.palettes[i]
        try:
            palette.apply(palette.load_source(path))
        except (OSError, ValueError) as e:
            self.status = f"Palette not loaded: {e}"
            return
        self.palette_index = i
        self.pal_gen += 1
        if self.set.palette != label:
            self.set.palette = label
            self.dirty = True
        self.status = f"Palette: {label}"

    @property
    def default_palette(self) -> int:
        """The palette new projects start with: the one last double-clicked in the palette list, else the first."""
        want = self.history.value("default_palette")
        return next((i for i, (label, _) in enumerate(self.palettes) if label == want), 0)

    def set_default_palette(self, i: int) -> None:
        label = self.palettes[i][0]
        self.history.put("default_palette", label)
        self.status = f"Default palette: {label} (new projects start with it; double-click another to change it)"

    def apply_set_palette(self) -> None:
        want = self.set.palette
        dirty = self.dirty
        i = next((i for i, (label, _) in enumerate(self.palettes) if label == want), None) if want else None
        self.choose_palette(self.default_palette if i is None else i)
        if want and i is None:
            self.set.palette = want
            self.status = f"Palette '{want}' not found here: using {self.palettes[self.default_palette][0]}"
        self.dirty = dirty

    # ---- files ----

    @property
    def last_image_dir(self) -> Path:
        """The folder of the last reference image (its own: not the project folder)."""
        return self.history.folder("image_dir", self.last_dir)

    @last_image_dir.setter
    def last_image_dir(self, folder: Path) -> None:
        self.history.remember("image_dir", folder)

    def import_image(self) -> None:
        """Load a reference image to trace (read only: never changed, never saved with the project)."""
        start = self.last_image_dir
        self.ask_file(lambda: filedialog.ask_open("Import a reference image to trace", start, filedialog.IMAGE_FILTERS),
                      self.image_chosen,
                      lambda: self.prompt("Reference image to trace (PNG, JPG, GIF, BMP)", str(start) + os.sep,
                                          lambda t: self.image_chosen(Path(os.path.expanduser(t))) if t
                                          else "Enter a file name"))

    def image_chosen(self, path: Path) -> str | None:
        err = self.ref.load(path)
        if err:
            self.status = err
            return err
        self.last_image_dir = Path(path).parent
        w, h = self.ref.size
        self.status = (f"Reference image {Path(path).name} ({w} x {h}): not saved with the project.  Space: Move "
                       "Image;  middle drag / Ctrl+wheel move and zoom it any time")
        return None

    def ask_file(self, ask, on_done, fallback) -> None:
        """Run a native file dialog (ask() blocks until it closes) on a worker thread, so the editor keeps drawing
        meanwhile.  on_done(path) runs on the main thread when a file was chosen; fallback() opens the text box
        instead when there is no dialog program."""
        req = {"done": False, "result": None, "error": None, "on_done": on_done, "fallback": fallback}

        def work() -> None:
            try:
                req["result"] = ask()
            except filedialog.DialogUnavailable as e:
                req["error"] = e
            finally:
                req["done"] = True

        req["thread"] = threading.Thread(target=work, daemon=True)
        self.file_request = req
        req["thread"].start()

    def poll_file_request(self) -> None:
        req = self.file_request
        if req is None or not req["done"]:
            return
        self.file_request = None
        if req["error"] is not None:
            req["fallback"]()
            self.status = f"No file dialog ({req['error']}): type the path"
        elif req["result"] is None:
            self.status = "Cancelled"
        else:
            req["on_done"](req["result"])

    def save(self, path: Path | None = None) -> str | None:
        """Save to path, else to the project's own file (Save As when it has none).  Returns an error, or None."""
        path = path or self.set.path
        if path is None:
            self.save_as()
            return None
        err = self.set.save(path)                   # always a .pychar (see project.save_project)
        if err:
            self.warn(err)
            return err
        self.dirty = False
        self.last_dir = self.set.path.parent
        self.status = f"Saved {self.set.path}"
        return None

    def save_as(self) -> None:
        start = self.set.path or self.last_dir / DEFAULT_FILE
        self.ask_file(lambda: filedialog.ask_save("Save char set as", start), self.saved_as,
                      lambda: self.prompt("Save char set as", str(start),
                                          lambda t: self.save(self.resolve(t)) if t else "Enter a file name"))

    def saved_as(self, path: Path) -> None:
        self.save(project.with_ext(path))

    def open(self) -> None:
        start = self.set.path.parent if self.set.path else self.last_dir
        self.ask_file(lambda: filedialog.ask_open("Open char set", start), self.load_path,
                      lambda: self.prompt("Open char set", str(start) + os.sep, self.load))

    def load(self, text: str) -> str | None:
        """The text box's Open (when there is no file dialog)."""
        if not text:
            return "Enter a file name"
        return self.load_path(self.resolve(text))

    def load_path(self, path: Path) -> str | None:
        cs, err = CharSet.load(path)
        if err:
            self.warn(err)
            return err
        self.last_dir = Path(path).parent
        self.replace_set(cs, f"Opened {cs.path}  ({plural(len(cs.chars), 'char')}, {plural(len(cs.tiles), 'tile')})")
        return None

    @property
    def last_import_dir(self) -> Path:
        """The folder of the last file imported (its own: not the project, image or GIF folders)."""
        return self.history.folder("import_dir", self.last_dir)

    @last_import_dir.setter
    def last_import_dir(self, folder: Path) -> None:
        self.history.remember("import_dir", folder)

    def import_file(self) -> None:
        start = self.last_import_dir
        self.ask_file(lambda: filedialog.ask_open("Import a CharPad project", start, filedialog.IMPORT_FILTERS),
                      self.imported,
                      lambda: self.prompt("Import a CharPad project (.ctm)", str(start) + os.sep,
                                          lambda t: self.imported(self.resolve(t, ext=False)) if t
                                          else "Enter a file name"))

    def imported(self, path: Path) -> str | None:
        """Read a CharPad project to import (read only: the file is never written, and never becomes the project's
        file), then ask whether it becomes a new project or is added to this one."""
        path = Path(path)
        self.last_import_dir = path.parent
        cs, info = charpad.read_charpad(path)
        if cs is None:
            self.warn(info)
            return info
        what = f"{path.name} ({info})"
        self.choose(f"Import {what}.  Make it a new project (with its map), or add its chars (and tiles) to the end "
                    f"of this one (its map is left out: this project's map stays)?",
                    [("New project", lambda: self.unsaved_then("Start a new project",
                                                               lambda: self.import_new(cs, path.name))),
                     ("Append", lambda: self.import_append(cs, path.name)), ("Cancel", None)])
        return None

    def import_new(self, cs: CharSet, name: str) -> None:
        """The imported set as a new project: no file yet, so Save asks where (the imported file is never written)."""
        cs.palette = self.set.palette                   # keep showing the palette in use
        cs.path = None
        self.replace_set(cs, f"Imported {name} as a new project: {plural(len(cs.chars), 'char')}, "
                             f"{plural(len(cs.tiles), 'tile')}{self.imported_map(cs)} (not saved yet)")

    @staticmethod
    def imported_map(cs: CharSet) -> str:
        """How an imported set's map is described: in the Map Editor's tile map, or as its screen (a char map)."""
        if any(cs.tilemap) or (cs.tiles and (cs.map_w, cs.map_h) != DEFAULT_MAP):
            return f", the {cs.map_w}x{cs.map_h} tile map"
        if any(cs.screen) or (cs.screen_w, cs.screen_h) != DEFAULT_SCREEN:
            return f", the {cs.screen_w}x{cs.screen_h} map as the screen"
        return ""

    def import_append(self, cs: CharSet, name: str) -> None:
        """The imported chars after this set's, each in the color it showed in the import; its tiles too when this
        set has none (it takes their size) or has the same tile size.  This set's coloring, background and
        multicolors stay.  One undo step."""
        first, n = len(self.set.chars), len(cs.chars)
        if first + n > MAX_CHARS:
            self.warn(f"Not appended: {name} has {plural(n, 'char')} and this set {first}, but a set holds at most "
                      f"{MAX_CHARS}.  Delete chars first, or import it as a new project.")
            return
        for i, c in enumerate(cs.chars):
            tiles = cs.tiles_using([i])
            color = cs.char_color(i, tiles[0] if tiles else None)
            self.set.chars.append(Char(bytes(c.data), color, c.attr))
        note = ""
        if cs.tiles:
            if self.set.tiles and (cs.tile_w, cs.tile_h) != (self.set.tile_w, self.set.tile_h):
                note = (f"; its {plural(len(cs.tiles), 'tile')} skipped: {cs.tile_w}x{cs.tile_h}, this set's tiles "
                        f"are {self.set.tile_w}x{self.set.tile_h}")
            else:
                if not self.set.tiles:
                    self.set.tile_w, self.set.tile_h = cs.tile_w, cs.tile_h
                room = MAX_TILES - len(self.set.tiles)
                added = cs.tiles[:room]
                start = len(self.set.tiles)
                self.set.tiles.extend(Tile([c + first for c in t.chars], t.color) for t in added)
                note = f" and {plural(len(added), 'tile')} as tiles {start}-{start + len(added) - 1}" if added else ""
                if len(added) < len(cs.tiles):
                    note += f" ({len(cs.tiles) - len(added)} more did not fit: at most {MAX_TILES} tiles)"
        self.clear_caches()
        self.mark()
        self.select(first)
        self.status = f"Appended {name}: {plural(n, 'char')} as chars {first}-{first + n - 1}{note}"

    @property
    def last_export_dir(self) -> Path:
        """The folder of the last C64 export (its own: not the project, import, image or GIF folders)."""
        return self.history.folder("bin_export_dir", self.set.path.parent if self.set.path else self.last_dir)

    @last_export_dir.setter
    def last_export_dir(self, folder: Path) -> None:
        self.history.remember("bin_export_dir", folder)

    def export(self) -> None:
        """Export for the C64 (export.py): CharPad-style .bin files, named after the file picked in the dialog."""
        name = self.set.path.stem if self.set.path else "untitled"
        start = self.last_export_dir / f"{name}{export.CHARS}.bin"
        self.ask_file(lambda: filedialog.ask_save("Export for the C64 (CharPad-style .bin files)", start,
                                                  filedialog.BIN_FILTERS),
                      self.export_to,
                      lambda: self.prompt("Export for the C64: the chars file (the others go next to it)", str(start),
                                          lambda t: self.export_to(self.resolve(t, ext=False)) if t
                                          else "Enter a file name"))

    def export_bitmap_prg(self) -> None:
        """Export the open tab's bitmap (hi-res or multicolor) as a C64 program that shows it (prg.py)."""
        name = self.set.path.stem if self.set.path else "untitled"
        hires = self.on_hires
        what = "the hi-res bitmap" if hires else "the multicolor bitmap"
        start = self.last_export_dir / f"{name}{prg.HIRES_SUFFIX if hires else prg.SUFFIX}"
        done = lambda p: self.export_bitmap_prg_to(p, hires)
        self.ask_file(lambda: filedialog.ask_save(f"Export {what} as a C64 program", start, filedialog.PRG_FILTERS),
                      done,
                      lambda: self.prompt(f"Export {what} as a C64 program (.prg)", str(start),
                                          lambda t: done(self.resolve(t, ext=False)) if t else "Enter a file name"))

    def export_bitmap_prg_to(self, chosen: Path, hires: bool = False) -> str | None:
        path = Path(chosen)
        if path.suffix.lower() != ".prg":
            path = path.with_name(path.name + ".prg")
        if not path.parent.is_dir():
            msg = f"Not exported: {path.parent} is not a folder"
            self.warn(msg)
            return msg

        def write() -> None:
            try:
                path.write_bytes((prg.hires_bitmap_prg if hires else prg.mc_bitmap_prg)(self.set))
            except OSError as e:
                self.warn(f"Not exported: {e}")
                return
            self.last_export_dir = path.parent
            self.status = (f"Exported {path.name}: LOAD it and RUN on the C64 to show the "
                           f"{'hi-res' if hires else 'multicolor'} bitmap "
                           "(a key goes back to BASIC)")

        if path.exists():
            self.confirm([f"{path.name} already exists in {path.parent}.  Replace it?"], write)
        else:
            write()
        return None

    def export_to(self, chosen: Path) -> str | None:
        folder, name = Path(chosen).parent, export.project_name(chosen)
        files = export.file_names(name, self.set)

        def write() -> None:
            err = export.write(self.set, folder, name)
            if err:
                self.warn(err)
                return
            self.last_export_dir = folder
            self.status = (f"Exported {plural(len(self.set.chars), 'char')}, {plural(len(self.set.tiles), 'tile')}, "
                           f"the {self.set.map_w}x{self.set.map_h} tile map, the "
                           f"{self.set.screen_w}x{self.set.screen_h} screen and the hi-res bitmap "
                           f'to {folder} as "{name} - PyChar*.bin" ({len(files)} files)')

        if not folder.is_dir():
            msg = f"Not exported: {folder} is not a folder"
            self.warn(msg)
            return msg
        there = [f for f in files if (folder / f).exists()]
        if there:
            self.confirm([f"{len(there)} of the export files already exist in {folder} ({', '.join(there)}).  "
                          "Replace them?"], write)
        else:
            write()
        return None

    def update_caption(self) -> None:
        name = self.set.path.name if self.set.path else "untitled"
        pygame.display.set_caption(f"PyChar - {name}{' *' if self.dirty else ''}")

    def new(self) -> None:
        self.replace_set(CharSet(), f"New char set: {len(CharSet().chars)} chars, no tiles yet")

    def replace_set(self, cs: CharSet, status: str) -> None:
        self.set = cs
        self.cur, self.tile, self.tile_slot = 0, 0, 0
        self.selected, self.anchor = {0}, 0
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.last = cs.snapshot()
        self.dirty = False
        self.rev += 1
        self.clear_caches()
        for p in self.panels + [self.anim_panel, self.map_panel]:
            p.set_changed()
        self.map_anim = {"screen": None, "tilemap": None}
        self.hires_color_mode = False
        self.apply_set_palette()
        if not self.status.startswith("Palette '"):     # keep "the saved palette is not here" visible
            self.status = status

    def unsaved_then(self, what: str, then) -> None:
        if self.dirty:
            self.confirm([f"The char set has unsaved changes. {what} anyway and lose them?"], then)
        else:
            then()

    def do(self, action: str) -> None:
        if action == "new":
            self.unsaved_then("Start a new char set", self.new)
        elif action == "open":
            self.unsaved_then("Open another char set", self.open)
        elif action == "import":
            self.import_file()
        elif action == "export":
            self.export()
        elif action == "save":
            self.save()
        elif action == "save_as":
            self.save_as()
        elif action in LATER:
            self.status = "Not available yet: coming in a later version"
        elif action == "undo":
            self.undo()
        elif action == "redo":
            self.redo()
        elif action == "delete":
            self.delete_selected()
        elif action in ("add", "insert"):
            self.add_char(action == "insert")
        elif action == "copy":
            self.copy_selected()
        elif action == "paste":
            self.paste()
        elif action in ("tile_add", "tile_insert"):
            self.add_tile(action == "tile_insert")
        elif action == "tile_copy":
            self.copy_tile()
        elif action == "tile_paste":
            self.paste_tile()
        elif action == "tile_delete":
            self.delete_tile()
        elif action == "exit":
            if self.dialog is None:                 # a second close while the question is up changes nothing
                self.unsaved_then("Exit", self.quit)

    def quit(self) -> None:
        self.running = False

    # ---- drawing helpers ------------------------------------------------------------------------

    def text(self, s: str, pos, color=TEXT, font=None) -> pygame.Rect:
        return self.screen.blit((font or self.font).render(s, True, color), pos)

    def layout_buttons(self, buttons: list[Button], x: int, y: int, w: int, h: int = 30, gap: int = 6,
                       right: bool = False) -> None:
        for b in buttons:
            bw = max(w, self.button_w(b))
            b.rect = pygame.Rect(x - bw if right else x, y, bw, h)
            x = x - bw - gap if right else x + bw + gap

    def flow_buttons(self, buttons: list[Button], x: int, y: int, right_edge: int, w: int = 52, h: int = 26,
                     gap: int = 6, wrap_x: int | None = None, groups: tuple[int, ...] = (), group_gap: int = 20,
                     separators: list | None = None) -> int:
        """Left to right, wrapping at right_edge (the next row starts at wrap_x, default x).  groups: indexes of
        the buttons that start a new group, which keeps together (it wraps as a whole) and sits group_gap further
        right; the separator positions (x, y) between groups on the same row are appended to separators.
        Returns the y below the last row."""
        widths = [max(w, self.button_w(b)) for b in buttons]
        cx, start = x, x
        for i, (b, bw) in enumerate(zip(buttons, widths)):
            need = bw
            if i in groups:
                end = min([g for g in groups if g > i] + [len(buttons)])
                need = sum(widths[i:end]) + gap * (end - i - 1) + group_gap
            if cx + need > right_edge and cx > start:
                start = cx = wrap_x if wrap_x is not None else x
                y += h + 14
            elif i in groups and cx > start:
                if separators is not None:
                    separators.append((cx - gap + (group_gap + gap) // 2, y))
                cx += group_gap
            b.rect = pygame.Rect(cx, y, bw, h)
            cx += bw + gap
        return y + h

    def draw_button(self, b: Button, active: bool = False) -> None:
        mouse = pygame.mouse.get_pos()
        col = BTN_OFF if not b.enabled else (ACCENT if active else (BTN_HOT if b.rect.collidepoint(mouse) else BTN))
        pygame.draw.rect(self.screen, col, b.rect, border_radius=5)
        ink = TEXT if b.enabled else DIM
        cx = b.rect.centerx - (Button.MENU_W // 2 if b.menu else 0)
        self.text(b.label, (cx - self.font.size(b.label)[0] // 2, b.rect.centery - self.font.get_height() // 2), ink)
        if b.menu:
            mark = chevron(ink, b.open)
            self.screen.blit(mark, mark.get_rect(center=(b.rect.right - Button.MENU_W // 2 - 4, b.rect.centery + 1)))

    def button_w(self, b: Button) -> int:
        """A button's natural width: its label, padding, and the chevron of a menu button."""
        return self.font.size(b.label)[0] + 24 + (Button.MENU_W if b.menu else 0)

    def draw_icon_button(self, b: Button, icon: pygame.Surface, active: bool = False) -> None:
        mouse = pygame.mouse.get_pos()
        col = BTN_OFF if not b.enabled else (ACCENT if active else (BTN_HOT if b.rect.collidepoint(mouse) else BTN))
        pygame.draw.rect(self.screen, col, b.rect, border_radius=5)
        self.screen.blit(icon, icon.get_rect(center=b.rect.center))

    def draw_list(self, rect: pygame.Rect, title: str, items: list[tuple[str, object]], current, scroll: int,
                  setter=None) -> list:
        """A titled, scrollable list.  Returns [(object, visible row rect)] for hit testing."""
        pygame.draw.rect(self.screen, PANEL, rect)
        self.text(title, (rect.x + 12, rect.y + 8), DIM)
        clip = pygame.Rect(rect.x, rect.y + 34, rect.w, rect.h - 34)
        self.screen.set_clip(clip)
        hits = []
        for i, (label, obj) in enumerate(items):
            r = pygame.Rect(rect.x + 8, clip.y + i * self.ROW_H - scroll, rect.w - 20, self.ROW_H - 2)
            if r.bottom < clip.y or r.y > clip.bottom:
                continue
            if obj == current:
                pygame.draw.rect(self.screen, BTN_HOT, r, border_radius=4)
            self.text(label, (r.x + 6, r.y + 3), ACCENT if obj == current else TEXT)
            hits.append((obj, r.clip(clip)))
        self.screen.set_clip(None)
        self.scrollbar(clip, len(items) * self.ROW_H, scroll, setter)
        return hits

    def scrollbar(self, clip: pygame.Rect, content_h: int, scroll: int, setter=None) -> None:
        """A thin bar on the right edge of a list when it overflows; registered so it can be dragged."""
        if content_h <= clip.h:
            return
        track = pygame.Rect(clip.right - 8, clip.y, 8, clip.h)
        pygame.draw.rect(self.screen, UI_BG, track)
        th = max(24, track.h * clip.h // content_h)
        ty = track.y + (track.h - th) * scroll // max(1, content_h - clip.h)
        pygame.draw.rect(self.screen, ACCENT if self.bar_drag and self.bar_drag[0] == track.topleft else DIM,
                         (track.x + 1, ty, 6, th), border_radius=3)
        if setter:
            self.bars.append((track, content_h, clip.h, setter))

    def bar_set(self, bar, y: int) -> None:
        track, content_h, view_h, setter = bar
        th = max(24, track.h * view_h // content_h)
        frac = (y - track.y - th / 2) / max(1, track.h - th)
        setter(int(max(0, min(1, frac)) * (content_h - view_h)))

    def layout(self) -> None:
        W, H = self.screen.get_size()
        body_h = H - self.TOP_H - self.STATUS_H
        self.color_panel.rect = pygame.Rect(0, self.TOP_H, self.LEFT_W, body_h)
        self.char_panel.rect = pygame.Rect(W - self.RIGHT_W, self.TOP_H, self.RIGHT_W, body_h)
        self.editor.rect = pygame.Rect(self.LEFT_W + 2, self.TOP_H, W - self.LEFT_W - self.RIGHT_W - 4, body_h)

    def panel_at(self, pos) -> Panel | None:
        if self.workspace == "anim" and self.anim_panel.rect.collidepoint(pos):
            return self.anim_panel
        if self.workspace != "anim" and self.editor.fold_rect.collidepoint(pos):
            return self.editor                      # its open folded group, over the panels around it
        if self.workspace == "map" and self.map_panel.rect.collidepoint(pos):
            return self.map_panel
        for p in self.panels:
            if p.rect.collidepoint(pos):
                return p
        return None

    # ---- modal prompts --------------------------------------------------------------------------

    @property
    def modal(self) -> bool:
        return self.entry is not None or self.dialog is not None or self.file_request is not None

    def prompt(self, title: str, text: str, on_ok, select_all: bool = False) -> None:
        """Text box.  on_ok(text) returns None to accept, or an error message that keeps the box open."""
        self.entry = {"title": title, "edit": TextEdit(text, select_all), "on_ok": on_ok, "error": "",
                      "box": pygame.Rect(0, 0, 0, 0), "drag": False}

    def sync_key_repeat(self) -> None:
        want = self.entry is not None or (self.workspace == "map" and self.map_panel.focus is not None)
        if want != self.key_repeat:
            self.key_repeat = want
            pygame.key.set_repeat(400, 35) if want else pygame.key.set_repeat()

    def choose(self, message: str, options: list[tuple[str, object]]) -> None:
        """A dialog with a button per option: (label, fn), fn None = cancel.  Enter = the first option, Esc = the
        last; keys 1-n pick by number."""
        self.dialog = {"steps": [message], "step": 0,
                       "options": [(Button(label, str(i)), fn) for i, (label, fn) in enumerate(options)]}

    def confirm(self, steps: list[str], on_yes) -> None:
        """Yes / Cancel dialog.  Every message in steps has to be confirmed in turn before on_yes runs."""
        self.dialog = {"steps": steps, "step": 0,
                       "options": [(Button("Yes", "0"), on_yes), (Button("Cancel", "1"), None)]}

    def answer_dialog(self, index: int) -> None:
        d = self.dialog
        fn = d["options"][index][1]
        if fn is None:
            self.dialog = None
            self.status = "Cancelled"
        elif d["step"] + 1 < len(d["steps"]):
            d["step"] += 1
        else:
            self.dialog = None
            fn()

    def wrap(self, msg: str, width: int) -> list[str]:
        lines, cur = [], ""
        for word in msg.split():
            if cur and self.font.size(cur + " " + word)[0] > width:
                lines.append(cur)
                cur = word
            else:
                cur = (cur + " " + word).strip()
        return lines + [cur]

    def draw_modal(self) -> None:
        W, H = self.screen.get_size()
        veil = pygame.Surface((W, H), pygame.SRCALPHA)
        veil.fill((0, 0, 0, 120))
        self.screen.blit(veil, (0, 0))
        if self.file_request is not None:
            msg = "Waiting for the file dialog..."
            box = pygame.Rect(0, 0, self.font.size(msg)[0] + 60, 60)
            box.center = (W // 2, H // 2)
            pygame.draw.rect(self.screen, BAR, box, border_radius=8)
            pygame.draw.rect(self.screen, ACCENT, box, 2, border_radius=8)
            self.text(msg, (box.x + 30, box.centery - self.font.get_height() // 2))
        elif self.entry is not None:
            e = self.entry
            bw = min(W - 40, 760)
            box = pygame.Rect(W // 2 - bw // 2, H // 2 - 60, bw, 120)
            pygame.draw.rect(self.screen, BAR, box, border_radius=8)
            pygame.draw.rect(self.screen, ACCENT, box, 2, border_radius=8)
            self.text(e["title"] + "  (Enter = ok, Esc = cancel)", (box.x + 14, box.y + 10), DIM)
            field = pygame.Rect(box.x + 10, box.y + 36, box.w - 20, self.font.get_height() + 12)
            pygame.draw.rect(self.screen, UI_BG, field, border_radius=4)
            pygame.draw.rect(self.screen, GRID_LINE, field, 1, border_radius=4)
            e["box"] = field.inflate(-12, -12)
            e["edit"].draw(self.screen, self.font, e["box"], TEXT, (50, 90, 150),
                           caret=(pygame.time.get_ticks() // 530) % 2 == 0)
            if e["error"]:
                self.text(e["error"], (box.x + 14, box.y + 82), WARN)
        elif self.dialog is not None:
            d = self.dialog
            lines = self.wrap(d["steps"][d["step"]], 520)
            box = pygame.Rect(W // 2 - 280, H // 2 - 80, 560, 70 + len(lines) * 22 + 50)
            pygame.draw.rect(self.screen, BAR, box, border_radius=8)
            pygame.draw.rect(self.screen, WARN, box, 2, border_radius=8)
            for i, ln in enumerate(lines):
                self.text(ln, (box.x + 20, box.y + 30 + i * 22))
            buttons = [b for b, _ in d["options"]]
            self.layout_buttons(buttons[::-1], box.right - 20, box.bottom - 46, 100, h=32, gap=10, right=True)
            for b in buttons:
                self.draw_button(b)

    # ---- frame ----------------------------------------------------------------------------------

    def draw(self) -> None:
        W, H = self.screen.get_size()
        self.screen.fill(UI_BG)
        self.bars = []
        self.layout()
        for p in self.panels:
            p.draw()
        if self.workspace == "anim":                # below the editor's toolbar, in place of the grid
            ed = self.editor.rect
            self.anim_panel.rect = pygame.Rect(ed.x, ed.y + self.editor.tool_h - 8, ed.w, ed.h - self.editor.tool_h + 8)
            self.anim_panel.draw()
        else:
            if self.workspace == "map":             # right of the drawing tools, below the toolbar
                ed = self.editor.rect
                top = ed.y + self.editor.tool_h - 8
                self.map_panel.rect = pygame.Rect(ed.x + self.editor.strip_w, top, ed.w - self.editor.strip_w,
                                                  ed.bottom - top)
                self.map_panel.draw()
            self.editor.draw_fold()                 # may reach over the panel on the right

        pygame.draw.rect(self.screen, BAR, (0, 0, W, self.TOP_H))
        self.text("PYCHAR", (16, 10), ACCENT, self.big)
        for b in self.top_buttons:
            if b.action == "undo":
                b.enabled = bool(self.undo_stack)
            elif b.action == "redo":
                b.enabled = bool(self.redo_stack)
            elif b.action in LATER:
                b.enabled = False
        x, seps = W - 12, []                        # right to left, a separator line between the groups
        for i in range(len(self.top_buttons) - 1, -1, -1):
            b = self.top_buttons[i]
            bw = max(70, self.button_w(b))
            b.rect = pygame.Rect(x - bw, 11, bw, 30)
            x -= bw + 6
            if i in self.TOP_GROUPS:
                seps.append(x + 6 - self.TOP_GAP // 2)
                x -= self.TOP_GAP - 6
        for sx in seps:
            pygame.draw.line(self.screen, GRID_LINE, (sx, 15), (sx, 36))
        name = (str(self.set.path) if self.set.path else "untitled") + ("  *" if self.dirty else "")
        nx = 16 + self.big.size("PYCHAR")[0] + 20
        room = min(b.rect.x for b in self.top_buttons) - nx - 16
        while len(name) > 4 and self.font.size(name)[0] > room:
            name = "..." + name[4:]
        self.text(name, (nx, 17), WARN if self.dirty else DIM)
        for b in self.top_buttons:
            self.draw_button(b)

        pygame.draw.rect(self.screen, BAR, (0, H - self.STATUS_H, W, self.STATUS_H))
        alert = bool(self.alert) and self.alert == self.status
        self.text(self.status, (12, H - 24), ALERT if alert else WARN if self.dirty else DIM)
        mouse = pygame.mouse.get_pos()
        hover = self.panel_at(mouse)
        hint = hover.hint if hover else ""
        if any(b.action in LATER and b.rect.collidepoint(mouse) for b in self.top_buttons):
            hint = "Not available yet: coming in a later version"
        if hint and not alert:
            self.text(hint, (W - self.font.size(hint)[0] - 12, H - 24))

        if self.popup is not None:
            self.popup["draw"]()
        if self.modal:
            self.draw_modal()
        pygame.display.flip()
        self.update_caption()

    def key(self, e) -> None:
        ctrl, shift = e.mod & pygame.KMOD_CTRL, e.mod & pygame.KMOD_SHIFT
        k = e.key
        if ctrl:
            if k == pygame.K_s:
                self.save_as() if shift else self.save()
            elif k == pygame.K_o:
                self.do("open")
            elif k == pygame.K_i:
                self.do("import")
            elif k == pygame.K_n:
                self.do("new")
            elif k == pygame.K_z:
                self.redo() if shift else self.undo()
            elif k == pygame.K_y:
                self.redo()
            elif k == pygame.K_c:
                self.copy_tile() if self.view == "tiles" else self.copy_selected()
            elif k == pygame.K_x:
                self.cut_selected()
            elif k == pygame.K_v:
                self.paste_tile() if self.view == "tiles" else self.paste(insert=bool(shift))
            elif k == pygame.K_q:
                self.do("exit")
            return
        if self.workspace == "anim":
            if self.popup is not None and k == pygame.K_ESCAPE:
                self.popup = None
            elif self.anim_panel.key(e):
                pass
            elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP,
                       pygame.K_PAGEDOWN, pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
                self.move_key(k, shift)             # the right panel still picks the chars / tile
            return
        on_map = self.workspace == "map"
        pens = (pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4, pygame.K_KP1, pygame.K_KP2, pygame.K_KP3, pygame.K_KP4)
        if on_map and (k in (pygame.K_SPACE, pygame.K_m) or (k in pens and not self.on_bitmap)):
            return                                  # no reference image or modes on the map; pens on the bitmap only
        if on_map and k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS, pygame.K_MINUS, pygame.K_KP_MINUS):
            self.map_panel.do("zoom_out" if k in (pygame.K_MINUS, pygame.K_KP_MINUS) else "zoom_in")
            return
        if on_map and k == pygame.K_ESCAPE and self.popup is None and not self.editor.open_fold:
            self.map_panel.escape()
            return
        if k == pygame.K_SPACE:
            self.editor.toggle_image_move()
            return
        if not on_map and self.ref.moving and self.ref.shown and k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            n = 8 if shift else 1
            dx, dy = {pygame.K_LEFT: (-n, 0), pygame.K_RIGHT: (n, 0), pygame.K_UP: (0, -n), pygame.K_DOWN: (0, n)}[k]
            lay = self.editor.lay
            self.ref.nudge(self.view, (lay.px_w, lay.px_h), dx, dy)
            return
        pen_keys = {pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2, pygame.K_4: 3,
                    pygame.K_KP1: 0, pygame.K_KP2: 1, pygame.K_KP3: 2, pygame.K_KP4: 3}
        if k in pen_keys:
            self.set_pen(PEN_ORDER[pen_keys[k]])
        elif k == pygame.K_m:
            self.set_mode(not self.char_view.multicolor)
        elif k == pygame.K_f:
            self.set_tool("fill")
        elif k == pygame.K_d:
            self.set_tool("draw")
        elif k == pygame.K_t:
            self.set_tool("draw2")
        elif k == pygame.K_a:
            self.set_tool("air")
        elif k == pygame.K_l:
            self.set_tool("line")
        elif k == pygame.K_r:
            self.set_tool("rectf" if shift else "rect")
        elif k == pygame.K_c:
            self.set_tool("circlef" if shift else "circle")
        elif k == pygame.K_g:
            self.editor.do("grid")
        elif k in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.editor.step_zoom(1)
        elif k in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.editor.step_zoom(-1)
        elif k == pygame.K_DELETE:
            self.delete_tile() if self.view == "tiles" else self.delete_selected()
        elif k == pygame.K_INSERT:
            self.add_tile(insert=True) if self.view == "tiles" else self.add_char(insert=True)
        elif k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN, pygame.K_PAGEUP,
                   pygame.K_PAGEDOWN, pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
            self.move_key(k, shift)
        elif k == pygame.K_ESCAPE and self.popup is not None:
            self.popup = None
        elif k == pygame.K_ESCAPE and self.ref.moving:
            self.editor.toggle_image_move()
        elif k == pygame.K_ESCAPE:
            for p in self.panels:
                p.escape()

    def move_key(self, k: int, shift) -> None:
        """Arrows / PageUp / PageDown / [ ]: the next char or tile in the right panel."""
        tiles = self.view == "tiles"
        if k in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            cols = self.char_panel.tiles.cols if tiles else self.char_panel.cols
            step = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1, pygame.K_UP: -cols, pygame.K_DOWN: cols}[k]
        else:
            step = -1 if k in (pygame.K_PAGEUP, pygame.K_LEFTBRACKET) else 1
        if tiles:
            self.set_tile(self.tile + step)
        else:
            self.select_range(self.cur + step) if shift and abs(step) else self.select(self.cur + step)
            self.char_panel.show(self.cur)
        self.brush_picked()

    def handle(self, e: pygame.event.Event) -> None:
        if e.type == pygame.QUIT:
            self.do("exit")
        elif self.file_request is not None:
            return                                  # the file dialog has the input until it closes
        elif e.type == pygame.KEYDOWN:
            if self.entry is not None:
                en = self.entry
                if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    err = en["on_ok"](en["edit"].text.strip())
                    if err:
                        en["error"] = err
                    else:
                        self.entry = None
                elif e.key == pygame.K_ESCAPE:
                    self.entry = None
                elif en["edit"].key(e):
                    en["error"] = ""
            elif self.workspace == "map" and self.map_panel.focus is not None and self.dialog is None:
                self.map_panel.field_key(e)         # typing a screen / tile map size
            elif self.dialog is not None:
                last = len(self.dialog["options"]) - 1
                if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) or (e.key == pygame.K_y and last == 1):
                    self.answer_dialog(0)
                elif e.key == pygame.K_ESCAPE or (e.key == pygame.K_n and last == 1):
                    self.answer_dialog(last)
                elif e.unicode and e.unicode.isdigit() and 1 <= int(e.unicode) <= last + 1:
                    self.answer_dialog(int(e.unicode) - 1)
            else:
                self.key(e)
        elif self.dialog is not None:
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                for i, (b, _) in enumerate(self.dialog["options"]):
                    if b.rect.collidepoint(e.pos):
                        self.answer_dialog(i)
                        break
        elif self.entry is not None:
            en, ed = self.entry, self.entry["edit"]
            if e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and en["box"].inflate(12, 12).collidepoint(e.pos):
                shift = pygame.key.get_mods() & pygame.KMOD_SHIFT
                ed.move(ed.index_at(self.font, e.pos[0] - en["box"].x), bool(shift))
                en["drag"] = True
            elif e.type == pygame.MOUSEMOTION and en["drag"] and e.buttons[0]:
                ed.move(ed.index_at(self.font, e.pos[0] - en["box"].x), True)
            elif e.type == pygame.MOUSEBUTTONUP:
                en["drag"] = False
        elif e.type == pygame.MOUSEBUTTONDOWN and self.popup is not None:
            pop = self.popup
            inside = pop["rect"].collidepoint(e.pos)
            if not (inside and pop.get("stay")):
                self.popup = None
            if e.button == 1 and inside:
                pop["click"](e.pos)
        elif e.type == pygame.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
            self.editor.fold_outside(e.pos)         # a click off an open folded group hides it (and still acts)
            if self.workspace == "map":
                self.map_panel.blur_outside(e.pos)  # a click off the size being typed applies it
            if e.button == 1:
                for b in self.top_buttons:
                    if b.enabled and b.rect.collidepoint(e.pos):
                        self.do(b.action)
                        return
                for bar in self.bars:
                    if bar[0].inflate(8, 0).collidepoint(e.pos):
                        self.bar_drag = (bar[0].topleft,)
                        self.bar_set(bar, e.pos[1])
                        return
            p = self.panel_at(e.pos)
            if p is not None:
                self.grab = p
                p.click(e.pos, e.button)
        elif e.type == pygame.MOUSEWHEEL:
            if e.y:
                p = self.panel_at(pygame.mouse.get_pos())
                if p is self.char_panel and pygame.key.get_mods() & pygame.KMOD_CTRL:
                    p.step_zoom(1 if e.y > 0 else -1)
                elif p is not None:
                    p.wheel(pygame.mouse.get_pos(), -1 if e.y > 0 else 1)
        elif e.type == pygame.MOUSEBUTTONUP and e.button in (1, 2, 3):
            self.bar_drag = None
            if self.grab is not None:
                self.grab.release(e.pos, e.button)
                if not any(pygame.mouse.get_pressed()):
                    self.grab = None
        elif e.type == pygame.MOUSEMOTION:
            if self.bar_drag is not None and e.buttons[0]:
                for bar in self.bars:
                    if bar[0].topleft == self.bar_drag[0]:
                        self.bar_set(bar, e.pos[1])
                return
            p = self.grab if self.grab is not None and any(e.buttons) else self.panel_at(e.pos)
            if p is not None:
                p.motion(e)

    def run(self) -> None:
        while self.running:
            for e in pygame.event.get():
                self.handle(e)
            self.poll_file_request()
            self.sync_key_repeat()
            self.draw()
            self.clock.tick(60)
        pygame.quit()
