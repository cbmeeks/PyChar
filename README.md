# PyChar

A Commodore 64 character set and tile editor written in Python with PyGame, in the spirit of CharPad. It is
PySprite's sibling and uses the same layout: the colors and pens on the left, the Char Editor in the middle (with
the same two tool columns), and the Char Set / Tile Set on the right.

**Phase 1:** the layout and editing. New, Undo, Redo and Exit work. Open, Import, Save, Save As, Export and
Compress are grayed out until a later version.

## Running

    ./pychar.sh
    python3 -m pychar

`python3 -m pychar --help` lists every key and mouse action. `python3 -m pychar.install_desktop` adds PyChar, with
its icon, to the desktop's app grid / menu (Fedora's Activities; `--uninstall` removes it).

## Chars and colors

- A new set has 256 empty chars (8 x 8) and no tiles.
- The char color (color RAM) decides the mode, as in the C64's multicolor text mode. Colors 0-7 make the char
  hi-res. Colors 8-15 make it multicolor, and its char-color pixels then show `color & 7`: Orange (8) shows Black,
  Light Blue (14) shows Blue.
- With the Char color pen active, colors 8-15 carry a centered "MC". While the current char is hi-res, they are
  drawn in the colors they would really show (0-7).
- Background ($D021), Multicolor 1 ($D022) and Multicolor 2 ($D023) are shared by every char.
- A new set starts with a white char color, green Multicolor 1 and orange Multicolor 2.
- Drawing with Multicolor 1 or 2 on a hi-res char changes nothing. The status bar then explains how to make the
  char multicolor.

| Multicolor bits | Shows |
|---|---|
| 00 | background, $D021 |
| 01 | multicolor 1, $D022 |
| 10 | multicolor 2, $D023 |
| 11 | char color & 7 (color RAM) |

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

## Self tests

    python3 -m pychar.model --selftest
    python3 -m pychar.transform --selftest
    python3 -m pychar.palette --selftest
