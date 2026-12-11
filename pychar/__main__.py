"""PyChar: a Commodore 64 character set and tile editor (PyGame), in the spirit of CharPad.

Run:  ./pychar.sh [file.pychar]      or      python3 -m pychar [file.pychar]
      (a file that doesn't exist yet starts a new char set that saves there)
Desktop launcher and icon:  python3 -m pychar.install_desktop   (--uninstall removes them)

New, Open, Import (CharPad .ctm), Save, Save As, Export (CharPad-style .bin), Undo, Redo and Exit work; Compress is
shown grayed out until a later version.

Layout (PySprite's architecture: one App, immediate-mode redraw every frame, one class per panel)
  app.py                 window, top bar, status bar, event dispatch, modals, undo, char and tile operations
  model.py               Char / Tile / CharSet (VIC-II char data), coloring methods, rendering
  project.py             the .pychar project file (a ZIP: project.json + chars.bin, see its docstring)
  charpad.py             Import: reading CharPad projects (.ctm, format versions 1-9), read only
  export.py              Export: the .bin files for a game, in CharPad's export layouts
  history.py             folders and settings remembered between runs (history.json next to the app)
  appicon.py             the icon, drawn in code;  install_desktop.py: the desktop launcher
  petscii.py             PETSCII glyphs, read from VICE's C64 character ROM
  palette.py             VICE's internal NTSC palette (a port of VICE's color code), VICE .vpl files
  transform.py           scroll / flip / rotate / mirror / tuck for the edit column
  reference.py           the reference image under the editor's grid (panels/image_menu: its menu)
  panels/color_panel     left:   the 16 colors, the pens, Color Swaps, the palette chooser
  panels/editor_panel    center: the Char Editor (the magnified char or tile), its toolbar and tool columns
  panels/color_menu      the toolbar's Coloring menu: Per Project / Per Tile / Per Char
  panels/map_panel       center, right of the drawing tools: the Map Editor (Screen Editor, Tile Map Editor)
  panels/hires           the Map Editor's bitmap tabs: Hi-Res Bitmap (320 x 200, a color for each 8 x 8 cell) and
                         Multicolor Bitmap (160 x 200, three colors for each 4 x 8 cell)
  panels/image_import    the bitmap tabs' Import Image window (bitmap_import.py: the picture's conversion)
  prg.py                 Export PRG: a C64 program that shows the hi-res or multicolor bitmap
  panels/anim_panel      center, in place of the grid: the Anim Set (char and tile animations; gif.py: export)
  panels/char_set_panel  right: tabs.  Char Set: every char, zoomable (7x default: four across); click one to edit it.
                         Tile Set (panels/tile_view): the tiles, each a W x H grid of chars (up to 8 x 8)
                         Below both tabs: the Preview (4x)

C64 rules (multicolor text mode)
  hi-res char:     8 x 8 pixels, 1 bit each: background ($D021) / char color (color RAM)
  multicolor char: 4 x 8 fat pixels (2 wide), 2 bits each:
                   00 background ($D021), 01 multicolor 1 ($D022), 10 multicolor 2 ($D023), 11 char color
  The char color is always 0-7; bit 3 of color RAM is the mode (Hi-res / Multicolor buttons, M).
  Coloring (CharPad's Matrix Coloring Method): Per Project (one char color for all), Per Tile (each tile's
  own), Per Char (each char's own).  Background and multicolor 1 / 2 are shared by every char.

Mouse: left paints with the active pen, right paints the background; wheel over the editor zooms (Shift+wheel: 1x steps);
       wheel over the char set scrolls it, Ctrl+wheel zooms it (or its - / + buttons).
Keys:  1-4 pick pen (background, char color, multicolor 1, multicolor 2)   M hi-res/multicolor (char color
       bit 3)   G grid   + / - zoom   [ ] / PgUp PgDn / arrows: other char (Tile Set: other tile)
       Drawing with Multicolor 1 / 2 on a hi-res char switches it to multicolor.
       char set: Shift+click (or Shift+arrows) selects a range, Ctrl+click adds / removes one;
       Delete (key or button) deletes the selected chars (tiles using them show char 0 instead, asks first);
       Add appends an empty char, Insert (key or button) puts one before the current char (at most 256 chars)
       Ctrl+C copy / Ctrl+X cut the selected chars, Ctrl+V paste over the chars from the current one on,
       Ctrl+Shift+V insert them before the current one
       D pen   T thick pen (2x2)   F flood fill   L line   R rectangle   Shift+R filled rectangle   C circle
       Shift+C filled circle (shapes: drag from corner to corner, Shift keeps them square / round, Esc cancels)
       A airbrush: hold to spray single pixels around the mouse.  Click it again for its side window: a slider
       (or the wheel) sets the spray size, 4 x 4 to 24 x 24
       PETSCII (button under Fill): the C64's characters (upper case / graphics or lower case); clicking one stamps
       it into the current char (hi-res, in its char color).  Insert and advance... moves on to the next char (the
       next tile cell in the Tile Set) after each stamp.  Read from VICE's character ROM (PYCHAR_CHARGEN=file).
Edit column (right of the drawing tools): scroll (wraps), flip X / Y, rotate (45 ... 315, Any; Apply to current
       or Add as a new copy), mirror X / Y, tuck right / left / top / bottom.  Tile Set: the whole tile when its
       chars share one mode and no char repeats.
Tile Set tab: Add (from W x H selected chars, else blank unused chars), Insert, Copy, Paste, Delete (Delete /
       Insert keys, Ctrl+C / Ctrl+V); Size (1x1 ... 8x8).  Clicking a tile edits its chars in place: every tile
       using one of them changes too.  In the editor a click makes the char under it current (Ctrl+click: only
       that, no drawing).
Toolbar: Hi-res / Multicolor, Zoom, Coloring menu, Grid, Image menu (reference image to trace; Space Move Image,
       middle drag / Ctrl+wheel move and zoom it), Clear;  Char Editor / Map Editor / Anim Set switch the center
Map Editor: four tabs, Screen Editor, Tile Map Editor (each with its own size), Hi-Res Bitmap and Multicolor Bitmap, each with its own zoom and scroll.  The Screen Editor
       paints whole chars on a
       W x H screen (40 x 25 by default; Width / Height at the top resize it: the right / bottom are cut or padded
       with char 0, Enter / Tab / a click elsewhere applies, Esc reverts; 1-1024 a side, at most 65536 cells).  The
       brush is the current char, or on the Tile Set tab the current tile (its chars, top-left at the mouse).  Left
       paints, right erases (char 0).  Pen / thick pen stamp the brush (a drag stamps it every brush width / height
       from the start), airbrush scatters cells, line / rectangles / circles / fill repeat the brush as a pattern
       from where they start (fill floods touching cells holding the same char).  Wheel zooms around the mouse,
       middle drag (or the bars) pans, G / Grid toggles the char grid, + / - zoom, Clear empties the screen.  No
       PETSCII, edit column, pens, modes or reference image there.  Saved with the project, undone with the rest.
       The Tile Map Editor works the same way with tiles: a W x H map of tiles (20 x 12 by default, the same
       limits), the brush is the current tile (the tab shows the right panel's Tile Set), right erases (tile 0),
       the grid is a line at every tile edge.  Inserting / deleting tiles keeps the map showing the same tiles
       (deleting one it shows asks first; those cells show tile 0).
       Animations: the film strip under the tools lists the tab's animations (char animations on the screen, tile
       animations on the tile map); pick one to paint with it (one cell each, every tool works; picking a char /
       tile in the right panel, or the same animation again, goes back).  Play / Stop (top right, left of the zoom)
       run every animated cell at the Anim Set's clock / timer / Ping-Pong; stopped, they show their first frame
       (marked in a corner).  Export writes the first frames.  The header shows the size in bytes (one a cell).
       Attributes (the button left of Play): each char's attribute, in green hex in its middle (0 is not
       shown; on the tile map every char of each tile); hidden when the chars are under 12 pixels on screen.
       Hi-Res Bitmap (third tab): a fixed 320 x 200 C64 hi-res bitmap, its own data (not the chars).  Every
       drawing tool works on its pixels; pen 2 (Cell color, any of the 16) turns pixels on in its color (their
       8 x 8 cell takes it: one color a cell), pen 1 / the right button turns them off (in the bitmap's own
       background: each bitmap tab has its own, not the project's); no multicolor pens.  The color brush (the paint
       brush under the film strip) makes every tool recolor the 8 x 8 cells it touches instead (right click: pick
       up a cell's color).  Grid marks the cells; Clear turns everything off and white (asks first).  Import
       Image and Export PRG as on the Multicolor Bitmap tab (below), each cell getting one color of its own.
       Multicolor Bitmap (fourth tab): a fixed 160 x 200 multicolor bitmap (fat pixels; 4 x 8 cells), its own
       data.  Pen 1 draws bit pair 00 (its own background, shared by its cells), 2 draws 11 (color RAM), 3 draws 01 (screen RAM
       high nybble), 4 draws 10 (low nybble); each takes any of the 16 colors and gives the cell drawn on that
       color for its bit pair.  The color brush recolors the current pen's color in the cells touched (right
       click picks it up).  Clear asks first.  Import Image (the button left of the zoom) converts a picture
       (PNG; JPG, GIF, BMP too) into it: a window picks the fitting (fit keeping proportions / stretch to fill /
       fill and crop) and dithering (none / Floyd-Steinberg), then the file; the background and each cell's
       three colors are chosen to fit the picture best (one undo step).  Export PRG (left of it) writes a C64
       program that shows the bitmap (LOAD, RUN; a key goes back to BASIC): data at $0900 / $0D00 copied to
       $0400 / $D800, the bitmap at $2000.
Anim Set: Char Animations / Tile Animations (they follow the right panel's Char Set / Tile Set tab).  New,
       Rename, Delete an animation; Add Frame adds the chars selected in the right panel (or the current tile)
       after the selected frame and moves on to the next; Remove Frame.  Play / Pause / Stop (Space plays or
       pauses, Esc stops), NTSC 60 / PAL 50, Timer (0-99 slows the clock), Ping-Pong.  Export... writes the
       animation as a GIF (4x size), Export All... one GIF per animation into a folder.  Inserting or deleting
       chars / tiles keeps the animations showing the same pictures (deleting one that is shown asks first).
       Ctrl+N new   Ctrl+O open   Ctrl+I import (CharPad)   Ctrl+S save   Ctrl+Shift+S save as
       (the desktop's file dialog: zenity, kdialog or tkinter; PYCHAR_DIALOG=prompt types the path instead;
        each dialog starts in the folder last used, kept in history.json next to the app, never in a project;
        PYCHAR_HISTORY=file uses another history file.  Saving never overwrites a file that isn't a .pychar)
       Ctrl+Z undo   Ctrl+Y / Ctrl+Shift+Z redo   Ctrl+Q exit (asks first when there are unsaved
       changes)
Attributes (under the grid): 16 squares 0-F, CharPad's "materials".  The current char's attribute is highlighted;
       clicking a square sets it for the selected chars (Tile Set view: the tile's current char).  One undo step.
       Saved in the project; exported later as CharPad's L1 byte MMMM:CCCC (attribute : color RAM, the color nybble
       only under Per Char coloring, else 0).  The L2 byte (CharPad's bitmap modes) is not implemented.
Import (top bar, Ctrl+I): a CharPad project (.ctm, CharPad 1.0 to 3.x: format versions 1-9).  Its chars, materials
       (as attributes), colors, coloring method, background / multicolor 1 / 2, tiles and tile size, and its map
       (a tile map becomes the Map Editor's tile map, a char map, from a project without tiles, its screen); not
       tile names / tags or $D024.  At most 256 chars / 256 tiles / 8 x 8 tiles, maps at most 1024 a side and
       65536 cells (the rest is cut, and said so); hi-res and ECM colors 8-15 show as 0-7, bitmap colors are
       approximated.  Then: New project (with the map; unsaved: Save asks for a .pychar), or Append (its chars
       after this set's, in the colors they showed; its tiles too when this set has none or the same tile size;
       not its map: this project's maps stay; one undo step), or Cancel.  The .ctm is only read, never written.
       The import dialog remembers its own folder (history.json).
Export (top bar): raw .bin files in CharPad's export layouts, so a game loading CharPad's files only needs the new
       names: "<Name> - PyChars.bin" (8 bytes a char), "- PyCharAttributes_L1.bin" (1 byte a char, MMMM:CCCC),
       "- PyCharTiles.bin" (W x H bytes a tile; empty without tiles), "- PyCharTileAttributes_L1.bin" (Per Tile
       coloring only: 1 byte a tile, its color), "- PyCharMap(WxH).bin" (the Map Editor's tile map: W x H bytes,
       a tile number each, top-left first), "- PyCharScreen(WxH).bin" (the Map Editor's screen: W x H bytes, a char number each, top-left first),
       "- PyCharHiResScreen.bin" (the hi-res bitmap: 8000 bytes, as the C64 keeps it) and
       "- PyCharHiResScreenColors.bin" (its 1000 cell colors as screen RAM: color << 4 | background),
       "- PyCharMCScreen.bin" (the multicolor bitmap: 8000 bytes), "- PyCharMCScreenColors.bin" (its screen RAM:
       1000 bytes, bit pair 01's color << 4 | 10's) and "- PyCharMCScreenColorRAM.bin" (1000 bytes, 11's color).
       <Name> comes from the file picked in the dialog; asks before replacing; the folder is remembered.
Color Swaps (left panel): swap two pens' pixels in the current multicolor char (asks first).
Palette list (left panel): click shows a palette; double-click makes it the default for new projects.

Self tests:  python3 -m pychar.model --selftest    python3 -m pychar.transform --selftest
             python3 -m pychar.project --selftest  python3 -m pychar.history --selftest
             python3 -m pychar.petscii --selftest      python3 -m pychar.gif --selftest
             python3 -m pychar.export --selftest
             python3 -m pychar.charpad --selftest [folders...]   (also reads every .ctm in the folders)
"""
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):                       # run as a plain script: python3 pychar
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = "pychar"

from pychar import palette, project                 # noqa: E402
from pychar.app import App                          # noqa: E402
from pychar.model import CharSet                    # noqa: E402


def main() -> int:
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return 0
    palette.startup()
    cs, status = CharSet(), ""
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        path = Path(args[0]).expanduser().resolve()
        if path.exists():
            loaded, err = CharSet.load(path)
            if err:
                print(f"pychar: {err}", file=sys.stderr)
                return 1
            cs, status = loaded, f"Opened {path}"
        else:
            cs.path = project.with_ext(path)
            status = f"New char set: {cs.path} (not saved yet)"
    App(cs, status).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
