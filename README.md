# PyChar

A Commodore 64 character set and tile editor written in Python with PyGame, in the spirit of CharPad. It is
PySprite's sibling and uses the same layout: the colors and pens on the left, the Char Editor in the middle (with
the same two tool columns), and the Char Set / Tile Set on the right.

New, Open, Import, Save, Save As, Export, Undo, Redo and Exit work. Compress is grayed out until a later version.

## Running

    ./pychar.sh [file.pychar]
    python3 -m pychar [file.pychar]

A file that doesn't exist yet starts a new char set that Save writes there.

`python3 -m pychar --help` lists every key and mouse action. `python3 -m pychar.install_desktop` adds PyChar, with
its icon, to the desktop's app grid / menu (Fedora's Activities; `--uninstall` removes it).

## Importing CharPad projects

Import (Ctrl+I) reads a CharPad project, `.ctm`: every format version, 1 to 9 (CharPad 1.0 through CharPad Pro 3.x,
including the "82" files CharPad 3.0 wrote as version 8). PyChar takes everything it supports:

- the chars, their materials (as attributes), the char / tile / project colors and the coloring method;
- background, multicolor 1 and multicolor 2;
- the tiles and their size;
- the map. A tile map becomes the Map Editor's tile map; a char map (from a project without tiles) becomes its
  screen.

Tile names and tags, and $D024, are left out. A set holds at most 256 chars and 256 tiles of up to 8 x 8, and a map
at most 1024 cells a side and 65536 in all, so anything beyond that is cut (the import says what; a map cell
showing a char or tile that was cut shows 0). PyChar shows chars the way multicolor text mode does, so a
hi-res or ECM project's colors 8-15 show as 0-7, and the bitmap modes' colors are approximated.

After reading the file, Import asks:

- **New project**: the import, map included, replaces the open set (asking first about unsaved changes). It has no
  file yet, so Save asks for a new `.pychar`.
- **Append**: its chars go after this set's, each in the color it showed in CharPad. Its tiles come too if this set
  has no tiles (it takes their size) or the same tile size. Its map is left out: this set's screen and tile map
  stay, as do its coloring and colors. One undo step.
- **Cancel**.

The `.ctm` file is only read: Import never writes it, or anything next to it. The import dialog remembers its own
folder, separate from the project folder.

## Exporting for the C64

Export writes raw binary files (no load address) laid out exactly like CharPad's binary exports, so a game that
loads CharPad's files only needs the new names. Pick any file name in the dialog: the project name is taken from
it (`Ship - PyChars.bin` or just `Ship` both give `Ship`), and every file goes into that folder. Export asks before
replacing files, and remembers its folder separately from the project, import and image folders.

| File                                  | CharPad's name     | Contents                                                       |
|---------------------------------------|--------------------|----------------------------------------------------------------|
| `<Name> - PyChars.bin`                | `Chars`            | 8 bytes a char, top pixel row first                            |
| `<Name> - PyCharAttributes_L1.bin`    | `CharAttribs_L1`   | 1 byte a char, `MMMM:CCCC`: the attribute, then the char's color RAM value under Per Char coloring (else 0) |
| `<Name> - PyCharTiles.bin`            | `Tiles`            | W x H bytes a tile, top-left first, each a char number (0 bytes when there are no tiles) |
| `<Name> - PyCharTileAttributes_L1.bin`| `TileAttribs_L1`   | Per Tile coloring only: 1 byte a tile, the tile's color        |
| `<Name> - PyCharMap(20x12).bin`       | `Map (20x12)`      | The Map Editor's tile map: W x H bytes in tiles, top-left first, each a tile number |
| `<Name> - PyCharScreen(40x25).bin`    | `Map` (1x1 tiles)  | The Map Editor's screen: W x H bytes in chars, top-left first, each a char number |
| `<Name> - PyCharHiResScreen.bin`      | (none)             | The Map Editor's hi-res bitmap: 8000 bytes, as the C64 keeps a bitmap (40 x 25 cells of 8 bytes, a byte a pixel row, bit 7 the leftmost pixel) |
| `<Name> - PyCharHiResScreenColors.bin`| (none)             | Its 1000 cell colors as hi-res bitmap mode reads screen RAM: the cell's color in the high nybble (1 bits), the background in the low nybble (0 bits) |
| `<Name> - PyCharMCScreen.bin`         | (none)             | The Map Editor's multicolor bitmap: 8000 bytes, the same layout, a bit pair a fat pixel (bits 7-6 the leftmost) |
| `<Name> - PyCharMCScreenColors.bin`   | (none)             | Its screen RAM, 1000 bytes: the colors of bit pairs 01 (high nybble) and 10 (low nybble) in each cell |
| `<Name> - PyCharMCScreenColorRAM.bin` | (none)             | Its color RAM (`$D800`), 1000 bytes: the color of bit pair 11 in each cell. Bit pair 00 is the background, `$D021` |

CharPad exports either a screen map (one char a cell) or a tile map; PyChar writes both. Each map file's name
carries its size.

Checked against CharPad's own exports of the same projects: the chars, attributes and tiles are byte for byte the
same.

## Attributes

Each char has an attribute, 0-F: CharPad's "materials" (solid, ladder, water, ... whatever the game reads it as).
The 16 squares under the Char Editor show the current char's attribute (other values held by the selected chars are
outlined); clicking one sets it for every selected char, or in the Tile Set view for the tile's current char. On a
narrow window they wrap onto two rows of 8.

Attributes are saved in the project and will be exported as CharPad's **L1 byte**, `MMMM:CCCC`: the attribute in the
high nybble, the char's color RAM value in the low nybble. As in CharPad, the color nybble only matters under Per
Char coloring; otherwise it is 0. The readout above the squares shows the current char's L1 byte. CharPad's L2 byte
(its bitmap modes) is not implemented.

## Project files (.pychar)

Open (Ctrl+O), Save (Ctrl+S) and Save As (Ctrl+Shift+S) use the desktop's file dialog (zenity, kdialog or
tkinter; `PYCHAR_DIALOG=prompt` types the path in the editor instead). Each dialog starts in the folder used last,
remembered between runs in `history.json` next to the app (never in a project; `PYCHAR_HISTORY=file` uses another
one). The project, reference image and GIF export folders are remembered separately.

A `.pychar` file is a ZIP archive, like PySprite's `.pysprite`:

| Entry          | Holds                                                                                        |
|----------------|----------------------------------------------------------------------------------------------|
| `mimetype`     | `application/x-pychar` (first, uncompressed)                                                 |
| `project.json` | palette, background / multicolor 1 / 2, the coloring method and project color, the tile size, each char's color and attribute, the tiles (chars and color; only when there are any), the animations and playback settings, the screen and tile map sizes |
| `chars.bin`    | the chars as the C64 keeps them: 8 bytes each                                                |
| `screen.bin`   | the Map Editor's screen: W x H bytes, row by row, each a char number (its size is in `project.json`) |
| `tilemap.bin`  | the Map Editor's tile map: W x H bytes, row by row, each a tile number (its size is in `project.json`) |
| `screen_anims.bin`, `tilemap_anims.bin` | which cells play an animation: W x H bytes each, 0 = static, k + 1 = animation k |
| `bitmap.bin`   | the hi-res bitmap: 8000 bytes, as the C64 keeps a bitmap                                     |
| `bitmap_colors.bin` | the hi-res bitmap's cell colors: 1000 bytes, each 0-15                                  |
| `mc_bitmap.bin`, `mc_screen.bin`, `mc_colorram.bin` | the multicolor bitmap: 8000 bytes, then its screen RAM and color RAM, 1000 bytes each |

Saving writes a temporary file first, so a failed save leaves the old file intact, and never overwrites a file
that is not a PyChar project. Files from a newer PyChar (a higher format version) are refused.

## Chars and colors

- A new set has 256 empty chars (8 x 8) and no tiles.
- A char color can only be 0-7: in the C64's multicolor text mode, bit 3 of color RAM is the char's mode. So with the
  Char color pen active, only colors 0-7 are shown. Picking one keeps the char's mode, and the toolbar's Hi-res /
  Multicolor buttons (or M) switch the mode.
- Background ($D021), Multicolor 1 ($D022) and Multicolor 2 ($D023) are shared by every char.
- A new set starts with a white char color, green Multicolor 1 and orange Multicolor 2.
- Drawing with Multicolor 1 or 2 on a hi-res char switches it to multicolor (Ctrl+Z undoes both).

| Multicolor bits | Shows |
|---|---|
| 00 | background, $D021 |
| 01 | multicolor 1, $D022 |
| 10 | multicolor 2, $D023 |
| 11 | char color, 0-7 (color RAM) |

## Coloring (CharPad's Matrix Coloring Method)

Pick it in the editor toolbar's **Coloring** menu:

| Method | The char color comes from |
|---|---|
| Per Project | one color for every char |
| Per Tile | the tile the char is shown in (in the Char Set: the current tile; with no tiles, the project color) |
| Per Char | each char's own color |

Each method keeps its own colors, so switching back and forth loses nothing.

## Tiles

- A tile is a W x H grid of char indices, from 1 x 1 up to 8 x 8. Every tile in the set has the same size.
- Many tiles can share one char, and editing a tile edits its chars in place.
- **Add** builds a new tile from the selected chars when exactly W x H are selected. Otherwise it uses blank chars
  that no tile uses yet.
- Deleting chars keeps every tile pointing at the same chars. A cell whose char was deleted shows char 0 (PyChar
  asks first).
- Tiles are only saved when there are any.

## PETSCII

The **PETSCII** button, under Fill in the drawing tools, opens a window of the C64's own characters. A toggle picks
either set: *Upper case / graphics* (the power-on set) or *Lower case*.

- Clicking a character stamps it into the current char. The glyph is drawn in the char color, and a multicolor char
  is switched to hi-res (it keeps its color). Each stamp is one undo step.
- **Insert and advance...** (unchecked by default): after each stamp the next char is selected, so a range of font
  chars can be filled one click at a time. In the Tile Set view it moves to the next cell of the tile.

The glyphs are read from VICE's C64 character ROM (`chargen-901225-01.bin` in VICE's `C64` data folder); PyChar does
not include the ROM. `PYCHAR_CHARGEN=/path/to/chargen` uses another copy.

## Map Editor

The **Char Editor** / **Map Editor** / **Anim Set** buttons in the editor's toolbar switch the center of the window.
The Map Editor has four tabs: **Screen Editor**, **Tile Map Editor**, **Hi-Res Bitmap** and **Multicolor Bitmap**.
Each has its own zoom and scroll; the first two also have their own size.

### Screen Editor

The Screen Editor paints with whole chars instead of pixels, on a screen of W x H chars (40 x 25 by default):

- **Width** / **Height** at the top resize it. Enter, Tab or a click elsewhere applies the new size; Esc cancels.
  Making it wider pads on the right with char 0 and making it narrower cuts the right side; the height does the same
  at the bottom. Each side is 1-1024 chars, and W x H is at most 65536 cells (64 KB).
- The brush is the current char. On the right panel's **Tile Set** tab it is the current tile: its chars go in with
  the tile's top-left at the mouse.
- Left button paints, right button erases (char 0).
- **Pen** stamps the brush (**thick pen**: 2 x 2 brushes). A drag stamps it again every full brush width or height
  from where it started, so tiles sit edge to edge. **Airbrush** scatters cells around the mouse.
- **Line**, **rectangles**, **circles** and **fill** repeat the brush as a pattern from where they start. Fill floods
  the touching cells that hold the same char.
- The mouse wheel zooms around the mouse; middle drag, or the bars on the right and bottom, pan a screen bigger than
  the view. **Grid** (G) shows a line at every char edge. **Clear** empties the screen.
- PETSCII, the edit column (scroll, flip, rotate, mirror, tuck), the pens, Hi-res / Multicolor and the reference
  image don't apply to whole chars, so they are hidden or grayed out there.

The screen is saved with the project and undone with everything else. Deleting a char the screen shows asks first;
those cells then show char 0.

The header also shows the screen's size in bytes (one byte a cell, as exported), in decimal and hex.

### Tile Map Editor

The Tile Map Editor works the same way, but paints tiles on a map of W x H tiles (20 x 12 by default):

- The brush is the current tile. Picking the tab switches the right panel to the Tile Set, where you pick it.
- Left button paints, right button erases (tile 0). The same tools work, one tile per cell.
- Width / Height resize the map like the screen (padded with tile 0), with the same limits.
- **Grid** shows a line at every tile edge.
- Until the set has tiles there is nothing to paint with, and the map says so.

The tile map is saved with the project and undone with everything else. Inserting or deleting tiles keeps the map
showing the same tiles. Deleting a tile the map shows asks first; those cells then show tile 0. Changing the tile
size keeps the map's tile numbers.

### Painting with animations

Both tabs can paint with the animations made in the Anim Set: char animations on the screen, tile animations on the
tile map.

- The **film strip** button, under its own divider at the bottom of the tools, opens the list of the tab's
  animations. Pick one to paint with it; every tool works, one cell at a time. Picking a char or tile in the right
  panel, or the same animation again, goes back to painting with that.
- **Play** and **Stop**, left of the zoom at the top, run every animated cell at the project's playback settings (the
  Anim Set's NTSC / PAL clock, timer and Ping-Pong). Stopped, animated cells show their first frame, marked with a
  small triangle in the corner.
- An animated cell is saved with its link to the animation. Export writes its first frame, so the `.bin` files stay
  plain CharPad layouts.
- Deleting an animation (it asks first when cells use it) leaves those cells showing its first frame.

### Attributes

The **Attributes** button, left of Play, writes each char's attribute (set in the Char Editor) over the map as a green
hex digit in the middle of the char, so collision, ladders and so on can be checked in place. 0 is not shown.
On the tile map every char inside each tile gets its own digit. Animated cells show their current frame's. The digits
hide when the chars are under 12 pixels on screen (zoom in), and the status bar shows the attribute under the mouse.

### Hi-Res Bitmap

A C64 hi-res bitmap: 320 x 200 pixels in 40 x 25 cells of 8 x 8. Each cell has its own color, any of the 16, for its
pixels that are on; every cell shares the bitmap's background for the pixels that are off. The size is fixed. The
bitmap is its own data, separate from the chars: drawing on it never changes the Char Set.

Each bitmap tab has its **own background**, not the project's: a game shows a bitmap as a picture of its own (a title
screen, say) and sets `$D021` for it, so changing it never changes the chars, screen or tile map, and theirs never
changes it. Projects saved before the bitmaps had their own start with the project background.

- All of the Char Editor's drawing tools work on the whole picture: pen, thick pen, airbrush, line, rectangles,
  circles and fill (which floods the touching pixels of the same color).
- **Pen 2, Cell color**, turns pixels on in its color, any of the 16. A cell has one color for all its pixels, so
  drawing in a cell gives the whole cell the pen's color. **Pen 1, Background**, turns pixels off (so does the right
  button) and leaves the cell's color as it is; its color is the bitmap's background. The multicolor pens (3, 4) are
  grayed out here.
- The **color brush**, the paint brush under the film strip (which is grayed out here), is a mode for every tool:
  while it is on, the tools recolor each 8 x 8 cell they touch with the cell color, and no pixel changes. The right
  button then picks up the color of the cell clicked.
- Grid (toolbar) marks the cells; Clear turns every pixel off and every cell white (it asks first).

Export writes it as `<Name> - PyCharHiResScreen.bin` (the 8000 bitmap bytes) and
`<Name> - PyCharHiResScreenColors.bin` (the 1000 cell colors, as screen RAM: color << 4 | background).
It also has **Import Image** and **Export PRG** (below).

### Multicolor Bitmap

A C64 multicolor bitmap: 160 x 200 fat pixels (each two hi-res pixels wide) in 40 x 25 cells of 4 x 8. A pixel's bit
pair picks its color, so each cell has three colors of its own plus the shared background:

| Pen (key) | Bit pair | Its color comes from                          |
|-----------|----------|-----------------------------------------------|
| 1         | `00`     | the background, `$D021`, shared by every cell |
| 2         | `11`     | the cell's color RAM (`$D800`)                |
| 3         | `01`     | the cell's screen RAM, high nybble            |
| 4         | `10`     | the cell's screen RAM, low nybble             |

The pens are numbered as in a multicolor char. Each pen takes any of the 16 colors, and drawing with pen 2, 3 or 4
gives the whole cell that pen's color for its bit pair. The right button draws the background. All the drawing tools
work, as on the hi-res tab; Shift makes rectangles and circles square on screen.

The **color brush** recolors the current pen's color in every cell the tool touches and leaves the pixels alone
(with the Background pen it does nothing, the background being shared); the right button then picks up that pen's
color from the cell. Clear turns every pixel to the background and gives every cell the default colors.

Export writes three files, each copied straight to its own C64 address: `<Name> - PyCharMCScreen.bin` (the 8000
bitmap bytes), `<Name> - PyCharMCScreenColors.bin` (the 1000 screen RAM bytes: bit pair 01's color in the high
nybble, 10's in the low) and `<Name> - PyCharMCScreenColorRAM.bin` (the 1000 color RAM bytes: bit pair 11's color).
Hi-res bitmap mode never reads color RAM, which is why its export has two files and this one three. The background
is not exported: set `$D021` to it (it is shown on pen 1, and saved with the project).

### Import Image and Export PRG (both bitmap tabs)

The Hi-Res Bitmap and Multicolor Bitmap tabs each have two buttons left of the zoom: **Export PRG** (a picture with
an arrow going out) and **Import Image** (a picture with an arrow coming in). Each works on the open tab's bitmap.

#### Export PRG

**Export PRG** writes a C64 program, `<Name> - PyCharHiResScreen.prg` or `<Name> - PyCharMCScreen.prg` by
default, that shows the bitmap: `LOAD "NAME",8` and `RUN`. It sets
the border and background to the bitmap's background and shows the picture until a key is pressed, then goes back to
the normal text screen and BASIC. The file loads at `$0801` with everything at its own address:

| Address | What                                                              |
|---------|-------------------------------------------------------------------|
| `$0801` | `10 SYS2061`                                                      |
| `$080D` | the viewer (machine code)                                         |
| `$0900` | the screen RAM bytes (1000), copied to `$0400`. Hi-res: each cell's color << 4 \| the background |
| `$0D00` | multicolor only: the color RAM bytes (1000), copied to `$D800` (hi-res bitmap mode doesn't use it) |
| `$2000` | the bitmap (8000 bytes, to `$3F3F`), where the VIC-II reads it    |

#### Import Image

**Import Image** converts a picture, a PNG or anything else pygame reads (JPG, GIF, BMP, ...), into the bitmap.
It opens a small window first:

- **Fitting:** *Fit, keep proportions* scales the picture to fit the 320 x 200 screen undistorted and centers it
  (the rest is background); *Stretch to fill* fills the screen whatever the picture's shape; *Fill and crop* covers
  the screen undistorted and cuts off what overflows. Pictures made smaller are smoothed; pictures made bigger keep
  their pixels sharp.
- **Dithering:** *None* gives each pixel the nearest color its cell can show (best for pixel art and logos);
  *Dithered* mixes the colors in patterns to fake the shades in between (Floyd-Steinberg; best for photos).
- **Choose Image...** asks for the file. The choices are remembered.

The conversion matches every pixel to the nearest of the 16 C64 colors (in the palette shown), tries the picture's
most common colors as the background and keeps the one that loses the least, then gives every cell the other
colors it needs most: three in the multicolor bitmap (4 x 8 cells of fat pixels), one in the hi-res bitmap (8 x 8
cells of full-width pixels: sharper, but only two colors a cell). Transparent pixels and empty borders become the
background, black when that costs nothing. The status line says how many cells needed more colors than they have. The picture replaces the bitmap (after asking,
unless it is empty) and sets its background, as one undo step; the picture file is only read.

## Anim Set

The Anim Set has two tabs, **Char Animations** and **Tile Animations**, which follow the right panel's Char Set /
Tile Set tab. An animation is a named chain of frames:

- **New**, **Rename**, **Delete** manage the animations of the tab.
- **Add Frame** adds the chars selected in the right panel (or the current tile) after the selected frame, then
  selects the next char / tile, so pressing it again adds that one. **Remove Frame** takes the selected frame out.
- **Play**, **Pause**, **Stop** (Space plays or pauses, Esc stops). **NTSC 60** / **PAL 50** sets the clock and the
  **Timer** (0-99) slows it down; **Ping-Pong** plays forwards then backwards. These are one setting for the whole
  set and are not undone; frames and animations are.
- **Export...** writes the animation as an animated GIF (4x size, at the speed shown); **Export All...** writes one
  GIF per animation into a folder.

Inserting or deleting chars and tiles keeps every animation showing the same pictures. Deleting a char or tile an
animation shows asks first, then removes those frames.

## Self tests

    python3 -m pychar.model --selftest
    python3 -m pychar.transform --selftest
    python3 -m pychar.palette --selftest
    python3 -m pychar.petscii --selftest
    python3 -m pychar.gif --selftest
    python3 -m pychar.project --selftest
    python3 -m pychar.history --selftest
    python3 -m pychar.export --selftest
    python3 -m pychar.charpad --selftest [folders...]    # also reads every .ctm in the folders
