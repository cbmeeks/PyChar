"""Reading CharPad projects (.ctm) for Import (read only: the file is opened for reading and never written).

Layouts from CharPad C64 Pro 3.69's manual ("CTM File Format, Version 1-9").  Version byte at [3]; 82 is V8 (the
manual: "8, or 82 due to an earlier discontinued prototype").  Numbers are LSB first; counts are stored minus one.
  V1   20-byte header: bg [4-6], char color [7], coloring [8], MC mode [9], map W [$a,$b], H [$c,$d],
       chars-1 [$e] (8 bit), tiles-1 [$f]; chars (8 bytes), tiles (4 x 4, 8-bit cells), cell colors (per tile
       cell), tile colors (per tile), map (8-bit cells)
  V2   as V1, but chars-1 [$e,$f] 16 bit, tiles-1 [$10], tile size [$11] (square); chars are 9 bytes (the 9th the
       material), 16-bit tile cells, tile colors, cell colors, map (map W / H as V1; the cell size, 8 or 16 bits,
       is read from what is left of the file: no sample to check against)
  V3   as V2 plus CHAREX [$12]; chars 8 bytes, tiles (absent when CHAREX), cell attributes MMMMCCCC, tile colors, map
  V4   24-byte header: MC mode [9], chars-1 [$a,$b], tiles-1 [$c], tile W [$d], H [$e], map W [$f,$10],
       H [$11,$12], CHAREX [$13]; chars, char attributes MMMMCCCC, tiles (absent when CHAREX), cell attributes,
       tile colors, map (8-bit cells)
  V5   20-byte header: flags [9] (b0 tile system, b1 CHAREX, b2 MC mode), chars-1 [$a,$b], tiles-1 [$c,$d],
       tile W [$e], H [$f], map W [$10,$11], H [$12,$13]; chars, char attributes, tiles (absent when CHAREX),
       tile colors, map (16-bit cells)
  V6   10-byte header: bg [4-6], char color [7], coloring [8], flags [9] (b0 MC mode, b1 tile system); then blocks
       (each after a 2-byte marker $DA $Bn): chars (count-1, 8 bytes each), char attributes MMMMCCCC, tiles
       (count-1, W, H, 16-bit cells), tile colors (per tile coloring), tile tags (a byte a tile) and tile names (a
       zero-ended string a tile; both only with the tile system), map (W, H: 16 bits each, not minus one; 16-bit
       cells)
  V7   12-byte header: bg [4-7], char color [8], coloring [9], display mode [$a], flags [$b] (b0 tile system);
       blocks as V6
  V8   14-byte header: display mode [4], coloring [5], flags [6] (b0 tile system), bg [7-$a], base colors [$b-$d]
       (color matrix, screen low, screen high); blocks: chars, materials, char colors (per char coloring: 1-3
       bytes a char by display mode), tiles, tile colors (per tile: 1-3 bytes), tags, names, map
  V9   19-byte header: as V8 with the flexi-grid at [7-$b], so bg [$c-$f], base colors [$10-$12]
Coloring: 0 per project, 1 per tile, 2 per char (V1-V4: per tile cell, read here as per char: each char takes the
color of the first tile cell showing it, or V4's char attribute).  Display mode: 0 text hi-res, 1 text multicolor,
2 ECM, 3 bitmap hi-res, 4 bitmap multicolor.

The map's cells are tiles with the tile system on, chars without it (its size is in the header up to V5, in its own
block from V6 on).  Every map lies at the very end of the file.

PyChar keeps the chars (at most 256), their materials (as attributes), the colors and the coloring, background and
multicolor 1 / 2, the tiles (at most 256, at most 8 x 8) and the tile size, and the map: a tile map becomes the Map
Editor's tile map, a char map its screen (at most 1024 a side and 65536 cells; cells past the last tile / char
show 0).  Not kept: tile names and tags, $D024.  PyChar shows chars the way multicolor text mode does (bit 3 of a char color: multicolor), so a hi-res or ECM
project's colors 8-15 become 0-7, and the bitmap modes' colors are approximated.

Self test:  python3 -m pychar.charpad --selftest [folders...]   (folders: also read every .ctm in them)
"""
from __future__ import annotations

import sys
from pathlib import Path

from .constants import CHAR_BYTES, MAX_CHARS, MAX_SCREEN_CELLS, MAX_SCREEN_SIDE, MAX_TILES
from .model import COLORING_NAMES, MAX_TILE, Char, CharSet, Tile

EXT = ".ctm"
COLORINGS = {0: "project", 1: "tile", 2: "char"}
MODES = {0: "text hi-res", 1: "text multicolor", 2: "ECM", 3: "bitmap hi-res", 4: "bitmap multicolor"}
TEXT_HR, TEXT_MC, ECM, BMP_HR, BMP_MC = range(5)
DEFAULT_FOLDERS = ["/data/gdrive/Projects/gaming/c64"]


class CharPadError(ValueError):
    pass


class _Reader:
    def __init__(self, raw: bytes, pos: int, name: str):
        self.raw, self.pos, self.name = raw, pos, name

    def take(self, n: int) -> bytes:
        if n < 0 or self.pos + n > len(self.raw):
            raise CharPadError(f"{self.name} is damaged: it ends early (offset {self.pos}, {n} bytes wanted)")
        b = self.raw[self.pos:self.pos + n]
        self.pos += n
        return b

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        b = self.take(2)
        return b[0] | b[1] << 8

    def cells16(self, n: int) -> list[int]:
        b = self.take(2 * n)
        return [b[i] | b[i + 1] << 8 for i in range(0, 2 * n, 2)]

    def marker(self) -> None:
        """A V6+ block marker: $DA $Bn (only skipped: the manual says the order alone tells the blocks apart)."""
        self.take(2)


class _Project:
    """What a CTM file holds that PyChar can use, before PyChar's limits are applied."""

    def __init__(self):
        self.version = 0
        self.mode = TEXT_MC
        self.coloring = "char"
        self.bg = self.mc1 = self.mc2 = 0
        self.color = 1                          # the project's char color (as the display mode stores it)
        self.chars: list[bytes] = []
        self.materials: list[int] = []
        self.char_colors: list[int] | None = None
        self.tile_w = self.tile_h = 0
        self.tiles: list[list[int]] = []
        self.tile_colors: list[int] | None = None
        self.map_w = self.map_h = 0
        self.map_cells: list[int] | None = None   # W x H, row by row: tiles (tile system on) or chars
        self.map_note = ""                        # why the map was not read, when it wasn't


def _header(raw: bytes, n: int, name: str) -> None:
    if len(raw) < n:
        raise CharPadError(f"{name} is damaged: the header is cut short")


def _first_cell_colors(p: _Project, cell_colors: bytes, size: int) -> list[int]:
    """Per tile cell colors (V1-V3) as per char colors: each char takes the color of the first cell showing it."""
    colors: list[int | None] = [None] * len(p.chars)
    for t, tile in enumerate(p.tiles):
        for k, c in enumerate(tile):
            j = t * size + k
            if c < len(colors) and colors[c] is None and j < len(cell_colors):
                colors[c] = cell_colors[j] & 15
    return [p.color if c is None else c for c in colors]


def _charex_tiles(p: _Project, count: int, size: int) -> list[list[int]]:
    """CHAREX: the tile data is left out because tile t is simply chars t * size ... (t + 1) * size - 1."""
    return [list(range(t * size, (t + 1) * size)) for t in range(count)]


def _old(raw: bytes, v: int, name: str) -> _Project:
    """V1-V5: one header, then the data blocks back to back."""
    p = _Project()
    p.version = v
    _header(raw, 24 if v == 4 else 20, name)
    p.bg, p.mc1, p.mc2, p.color = raw[4] & 15, raw[5] & 15, raw[6] & 15, raw[7] & 15
    meth = raw[8]
    charex, tilesys = False, True
    if v == 1:
        nchars, ntiles, w = raw[0xE] + 1, raw[0xF] + 1, 4
        h, mc, head = 4, raw[9] & 1, 20
    elif v in (2, 3):
        nchars, ntiles, w = (raw[0xE] | raw[0xF] << 8) + 1, raw[0x10] + 1, raw[0x11]
        h, mc, head, charex = w, raw[9] & 1, 20, v == 3 and bool(raw[0x12] & 1)
    elif v == 4:
        nchars, ntiles, w, h = (raw[0xA] | raw[0xB] << 8) + 1, raw[0xC] + 1, raw[0xD], raw[0xE]
        mc, head, charex = raw[9] & 1, 24, bool(raw[0x13] & 1)
    else:
        flags = raw[9]
        tilesys, charex, mc = bool(flags & 1), bool(flags & 2), flags >> 2 & 1
        nchars, ntiles, w, h = (raw[0xA] | raw[0xB] << 8) + 1, (raw[0xC] | raw[0xD] << 8) + 1, raw[0xE], raw[0xF]
        head = 20
    p.mode = TEXT_MC if mc else TEXT_HR
    p.coloring = COLORINGS.get(meth, "char")
    if not tilesys:
        ntiles = 0
        if p.coloring == "tile":                            # (the manual: never set without tiles)
            p.coloring = "project"
    p.tile_w, p.tile_h = (w, h) if tilesys else (0, 0)
    size = w * h
    if tilesys and not (1 <= w <= 255 and 1 <= h <= 255):
        raise CharPadError(f"{name} is damaged: tile size {w} x {h}")
    r = _Reader(raw, head, name)
    if v == 2:                                              # 9 bytes a char: the 9th is the material
        for _ in range(nchars):
            b = r.take(9)
            p.chars.append(b[:8])
            p.materials.append(b[8] & 15)
    else:
        data = r.take(nchars * CHAR_BYTES)
        p.chars = [data[i * 8:i * 8 + 8] for i in range(nchars)]
        p.materials = [0] * nchars
    if v >= 4:                                              # char attributes: MMMMCCCC
        attrs = r.take(nchars)
        p.materials = [a >> 4 for a in attrs]
        if p.coloring == "char":
            p.char_colors = [a & 15 for a in attrs]
    if ntiles:
        if charex:
            p.tiles = _charex_tiles(p, ntiles, size)
        elif v == 1:
            cells = r.take(ntiles * size)
            p.tiles = [list(cells[t * size:(t + 1) * size]) for t in range(ntiles)]
        else:
            cells = r.cells16(ntiles * size)
            p.tiles = [cells[t * size:(t + 1) * size] for t in range(ntiles)]
    tile_colors = cell_colors = None
    if v == 1:
        if meth == 2:
            cell_colors = r.take(ntiles * size)
        if meth == 1:
            tile_colors = r.take(ntiles)
    elif v == 2:
        if meth == 1:
            tile_colors = r.take(ntiles)
        if meth == 2:
            cell_colors = r.take(ntiles * size)
    elif v in (3, 4):
        cell_attrs = r.take(ntiles * size)
        if v == 3:                                          # V3 keeps materials (and colors) per tile cell only
            p.materials = [_first_material(p, cell_attrs, size, i) for i in range(nchars)]
            if meth == 2:
                cell_colors = bytes(a & 15 for a in cell_attrs)
        if meth == 1:
            tile_colors = r.take(ntiles)
    elif meth == 1 and ntiles:
        tile_colors = r.take(ntiles)
    if tile_colors is not None:
        p.tile_colors = [c & 15 for c in tile_colors]
    if cell_colors is not None and p.char_colors is None:
        p.char_colors = _first_cell_colors(p, cell_colors, size)
    if p.coloring == "char" and p.char_colors is None:
        p.char_colors = [p.color] * nchars
    mw, mh = {4: (0xF, 0x11), 5: (0x10, 0x12)}.get(v, (0xA, 0xC))
    p.map_w, p.map_h = raw[mw] | raw[mw + 1] << 8, raw[mh] | raw[mh + 1] << 8
    n = p.map_w * p.map_h
    left = len(raw) - r.pos
    size = {1: 1, 4: 1, 5: 2}.get(v) or (2 if left >= 2 * n else 1)
    if n and left >= size * n:
        p.map_cells = list(r.take(n)) if size == 1 else r.cells16(n)
    elif n:
        p.map_note = "its map is cut short (not imported)"
    return p


def _first_material(p: _Project, cell_attrs: bytes, size: int, i: int) -> int:
    """V3: a char's material, from the first tile cell showing it (0 when no tile shows it)."""
    for t, tile in enumerate(p.tiles):
        for k, c in enumerate(tile):
            if c == i and t * size + k < len(cell_attrs):
                return cell_attrs[t * size + k] >> 4
    return 0


def _new(raw: bytes, v: int, name: str) -> _Project:
    """V6-V9: a header, then blocks each after a 2-byte marker."""
    p = _Project()
    p.version = v
    if v == 6:
        _header(raw, 10, name)
        p.bg, p.mc1, p.mc2, p.color, meth, flags = raw[4] & 15, raw[5] & 15, raw[6] & 15, raw[7] & 15, raw[8], raw[9]
        p.mode = TEXT_MC if flags & 1 else TEXT_HR
        tilesys, head, width = bool(flags & 2), 10, 1
    elif v == 7:
        _header(raw, 12, name)
        p.bg, p.mc1, p.mc2, p.color, meth = raw[4] & 15, raw[5] & 15, raw[6] & 15, raw[8] & 15, raw[9]
        p.mode, tilesys, head, width = min(raw[0xA], ECM), bool(raw[0xB] & 1), 12, 1
    else:
        head = 19 if v == 9 else 14
        _header(raw, head, name)
        b = 0xC if v == 9 else 7                            # bg0 (the flexi-grid comes first in V9)
        p.mode, meth, tilesys = raw[4], raw[5], bool(raw[6] & 1)
        if p.mode not in MODES:
            raise CharPadError(f"{name}: display mode {p.mode} is not known")
        p.bg, p.mc1, p.mc2 = raw[b] & 15, raw[b + 1] & 15, raw[b + 2] & 15
        p.color = _pick(p.mode, raw[b + 4:b + 7])
        width = {BMP_HR: 2, BMP_MC: 3}.get(p.mode, 1)
    p.coloring = COLORINGS.get(meth, "char")
    r = _Reader(raw, head, name)
    r.marker()
    nchars = r.u16() + 1
    data = r.take(nchars * CHAR_BYTES)
    p.chars = [data[i * 8:i * 8 + 8] for i in range(nchars)]
    r.marker()
    attrs = r.take(nchars)
    p.materials = [a >> 4 for a in attrs] if v < 8 else [a & 15 for a in attrs]
    if v < 8:
        if p.coloring == "char":
            p.char_colors = [a & 15 for a in attrs]
    elif p.coloring == "char":
        r.marker()
        cols = r.take(nchars * width)
        p.char_colors = [_pick(p.mode, cols[i * width:(i + 1) * width]) for i in range(nchars)]
    if tilesys:
        r.marker()
        ntiles = r.u16() + 1
        p.tile_w, p.tile_h = r.u8(), r.u8()
        size = p.tile_w * p.tile_h
        if not size:
            raise CharPadError(f"{name} is damaged: tile size {p.tile_w} x {p.tile_h}")
        cells = r.cells16(ntiles * size)
        p.tiles = [cells[t * size:(t + 1) * size] for t in range(ntiles)]
        if p.coloring == "tile":
            r.marker()
            cols = r.take(ntiles * width)
            p.tile_colors = [_pick(p.mode, cols[t * width:(t + 1) * width]) if v >= 8 else cols[t] & 15
                             for t in range(ntiles)]
    elif p.coloring == "tile":
        p.coloring = "project"
    try:
        if tilesys:
            r.marker()
            r.take(ntiles)                                  # tags
            r.marker()
            for _ in range(ntiles):                         # names: zero-ended strings
                while r.u8():
                    pass
        r.marker()
        p.map_w, p.map_h = r.u16(), r.u16()
        p.map_cells = r.cells16(p.map_w * p.map_h)
    except CharPadError:
        p.map_note = "its map is cut short (not imported)"
    return p


def _pick(mode: int, cols: bytes) -> int:
    """The color a V8+ color entry gives the char's "char color" (color matrix low; bitmap hi-res: screen high)."""
    if mode == BMP_HR:
        return cols[1] & 15 if len(cols) > 1 else 1
    return cols[0] & 15


def _shown(mode: int, c: int) -> int:
    """A CharPad char color as PyChar's color RAM value (0-7, plus 8 for multicolor)."""
    if mode == TEXT_MC:
        return c & 15
    if mode == BMP_MC:
        return (c & 7) | 8
    return c & 7


def _to_set(p: _Project, name: str) -> tuple[CharSet, str]:
    notes = []
    cs = CharSet(0)
    cs.bg, cs.mc1, cs.mc2 = p.bg, p.mc1, p.mc2
    cs.coloring = p.coloring
    total = len(p.chars)
    n = min(total, MAX_CHARS)
    if total > MAX_CHARS:
        notes.append(f"only the first {MAX_CHARS} of its {total} chars")
    raw_colors = [p.color] + (p.char_colors or []) + (p.tile_colors or [])
    if p.mode in (TEXT_HR, ECM) and any(c >= 8 for c in raw_colors):
        notes.append("hi-res colors 8-15 shown as 0-7")
    if p.mode == ECM:
        notes.append("ECM read as hi-res")
    elif p.mode in (BMP_HR, BMP_MC):
        notes.append("bitmap colors approximated")
    cs.color = _shown(p.mode, p.color)
    for i in range(n):
        color = p.char_colors[i] if p.char_colors is not None and i < len(p.char_colors) else p.color
        cs.chars.append(Char(p.chars[i], _shown(p.mode, color), p.materials[i] if i < len(p.materials) else 0))
    if not cs.chars:
        cs.chars.append(Char())
    if p.tiles:
        w, h = min(p.tile_w, MAX_TILE), min(p.tile_h, MAX_TILE)
        if (w, h) != (p.tile_w, p.tile_h):
            notes.append(f"tiles {p.tile_w} x {p.tile_h} cut to {w} x {h}")
        if len(p.tiles) > MAX_TILES:
            notes.append(f"only the first {MAX_TILES} of its {len(p.tiles)} tiles")
        lost = 0
        for t, cells in enumerate(p.tiles[:MAX_TILES]):
            chars = [cells[y * p.tile_w + x] for y in range(h) for x in range(w)]
            lost += sum(c >= n for c in chars)
            color = p.tile_colors[t] if p.tile_colors is not None and t < len(p.tile_colors) else p.color
            cs.tiles.append(Tile([c if c < n else 0 for c in chars], _shown(p.mode, color)))
        cs.tile_w, cs.tile_h = w, h
        if lost:
            notes.append(f"{lost} tile cells showed chars past {MAX_CHARS - 1} (now char 0)")
    elif cs.coloring == "tile":
        cs.coloring = "project"
    map_info = _map(p, cs, notes)
    notes.append("tile names / tags and $D024 are not imported")
    tiles = f"{len(cs.tiles)} tiles {cs.tile_w}x{cs.tile_h}" if cs.tiles else "no tiles"
    version = f"V{p.version}"
    info = (f"CharPad {version}, {len(cs.chars)} chars, {tiles}, {map_info}, {COLORING_NAMES[cs.coloring]}, "
            f"{MODES[p.mode]}; " + "; ".join(notes))
    return cs, info


def _map(p: _Project, cs: CharSet, notes: list[str]) -> str:
    """Put the project's map into the set: a tile map (tile system on) as the tile map, a char map as the screen.
    Returns how it is described."""
    if p.map_note:
        notes.append(p.map_note)
    if p.map_cells is None or not p.map_w or not p.map_h:
        return "no map"
    tiles = bool(p.tiles)
    w = min(p.map_w, MAX_SCREEN_SIDE)
    h = min(p.map_h, MAX_SCREEN_SIDE, MAX_SCREEN_CELLS // w)
    if (w, h) != (p.map_w, p.map_h):
        notes.append(f"map {p.map_w} x {p.map_h} cut to {w} x {h}")
    limit = len(cs.tiles) if tiles else len(cs.chars)
    cells, lost = bytearray(w * h), 0
    for y in range(h):
        for x in range(w):
            c = p.map_cells[y * p.map_w + x]
            if c >= limit:
                lost += 1
                c = 0
            cells[y * w + x] = c
    what = "tile" if tiles else "char"
    if lost:
        notes.append(f"{lost} map cells showed {what}s past {limit - 1} (now {what} 0)")
    if tiles:
        cs.resize_map(w, h)
        cs.tilemap[:] = cells
        return f"a {w}x{h} tile map"
    cs.resize_screen(w, h)
    cs.screen[:] = cells
    return f"a {w}x{h} char map (as the screen)"


def parse(raw: bytes, name: str = "file") -> tuple[CharSet, str]:
    """(char set, description) from the bytes of a CharPad project.  Raises CharPadError."""
    if raw[:3] != b"CTM" or len(raw) < 4:
        raise CharPadError(f"{name} is not a CharPad project (no CTM header)")
    v = 8 if raw[3] == 82 else raw[3]
    if 1 <= v <= 5:
        p = _old(raw, v, name)
    elif 6 <= v <= 9:
        p = _new(raw, v, name)
    else:
        raise CharPadError(f"{name}: CharPad format version {raw[3]} is not supported (versions 1-9 are)")
    return _to_set(p, name)


def read_charpad(path: Path) -> tuple[CharSet | None, str]:
    """(set, description), or (None, error message).  The file is only read."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError as e:
        return None, f"Cannot read {path}: {e.strerror or e}"
    try:
        return parse(raw, path.name)
    except CharPadError as e:
        return None, str(e)


# ---- self test ------------------------------------------------------------------------------------

def _blocks(*parts: bytes) -> bytes:
    return b"".join(bytes([0xDA, 0xB0 + k]) + part for k, part in enumerate(parts))


def _u16(n: int) -> bytes:
    return bytes([n & 255, n >> 8])


def _cells(cells: list[int]) -> bytes:
    return b"".join(_u16(c) for c in cells)


def _selftest(folders: list[str]) -> int:
    chars = [bytes([i] * 8) for i in range(4)]
    data = b"".join(chars)
    # V9: per char, multicolor, tiles 2x1
    head9 = b"CTM\x09" + bytes([1, 2, 1]) + bytes(5) + bytes([6, 2, 9, 0]) + bytes([3, 0, 0])
    raw9 = head9 + _blocks(_u16(3) + data, bytes([0x05, 0x0F, 0, 0x12]), bytes([13, 1, 9, 7]),
                           _u16(1) + bytes([2, 1]) + _cells([0, 1, 3, 2]), b"\0\0", b"\0\0", _u16(1) + _u16(1) + _u16(0))
    cs, info = parse(raw9)
    assert [c.attr for c in cs.chars] == [5, 15, 0, 2] and [c.color for c in cs.chars] == [13, 1, 9, 7], info
    assert (cs.bg, cs.mc1, cs.mc2, cs.coloring) == (6, 2, 9, "char") and bytes(cs.chars[2].data) == chars[2]
    assert [t.chars for t in cs.tiles] == [[0, 1], [3, 2]] and (cs.tile_w, cs.tile_h) == (2, 1)
    assert "V9" in info and "multicolor" in info
    # V8 ("82" too): per tile, hi-res text (colors 8-15 shown as 0-7), no map needed
    head8 = b"CTM\x52" + bytes([0, 1, 1]) + bytes([0, 1, 2, 3]) + bytes([10, 0, 0])
    raw8 = head8 + _blocks(_u16(3) + data, bytes(4), _u16(0) + bytes([1, 2]) + _cells([1, 2]), bytes([12]))
    cs, info = parse(raw8)
    assert cs.coloring == "tile" and cs.tiles[0].color == 4 and cs.color == 2 and "8-15" in info and "V8" in info
    # V7: tiles off, per project, ECM
    raw7 = b"CTM\x07" + bytes([0, 1, 2, 3, 5, 0, 2, 0]) + _blocks(_u16(3) + data, bytes([0x30, 0, 0, 0]))
    cs, info = parse(raw7)
    assert cs.tiles == [] and cs.coloring == "project" and cs.color == 5 and cs.chars[0].attr == 3 and "ECM" in info
    # V6: MC mode, tiles, per char from MMMMCCCC
    raw6 = (b"CTM\x06" + bytes([0, 1, 2, 3, 2, 3]) + _blocks(_u16(3) + data, bytes([0x2D, 0x11, 0, 0]),
                                                             _u16(0) + bytes([1, 1]) + _cells([3])))
    cs, info = parse(raw6)
    assert cs.chars[0].color == 13 and cs.chars[0].attr == 2 and cs.tiles[0].chars == [3] and cs.mc1 == 1
    # V5: CHAREX (tile data left out), per tile
    raw5 = (b"CTM\x05" + bytes([0, 1, 2, 3, 1, 0b111]) + _u16(3) + _u16(1) + bytes([2, 1]) + _u16(1) + _u16(1)
            + data + bytes([0x40, 0, 0, 0]) + bytes([9, 10]))
    cs, info = parse(raw5)
    assert [t.chars for t in cs.tiles] == [[0, 1], [2, 3]] and [t.color for t in cs.tiles] == [9, 10]
    assert cs.chars[0].attr == 4
    # V4: per tile cell -> per char from the char attributes
    raw4 = (b"CTM\x04" + bytes([0, 1, 2, 3, 2, 1]) + _u16(3) + bytes([0, 1, 1]) + bytes(4) + bytes([0]) + bytes(4)
            + data + bytes([0x1A, 0x2B, 0x3C, 0x4D]) + _cells([2]) + bytes([0]))
    cs, info = parse(raw4)
    assert cs.coloring == "char" and [c.color for c in cs.chars] == [10, 11, 12, 13] and cs.chars[3].attr == 4
    # limits: 300 chars, 10 x 10 tiles, a cell past 255
    big = [bytes([i & 255] * 8) for i in range(300)]
    rawb = (b"CTM\x09" + bytes([1, 0, 1]) + bytes(5) + bytes([0, 1, 2, 0]) + bytes([1, 0, 0])
            + _blocks(_u16(299) + b"".join(big), bytes(300), _u16(0) + bytes([10, 10]) + _cells([299] + [1] * 99)))
    cs, info = parse(rawb)
    assert len(cs.chars) == 256 and (cs.tile_w, cs.tile_h) == (8, 8) and cs.tiles[0].chars[:2] == [0, 1]
    assert "300" in info and "10 x 10" in info and "char 0" in info
    # maps: V9's (a 2 x 1 tile map: 1, 0 above), V1's 8-bit tile map, V5's 16-bit char map (no tiles) as the screen
    cs, info = parse(raw9)
    assert (cs.map_w, cs.map_h) == (1, 1) and bytes(cs.tilemap) == b"\0" and "1x1 tile map" in info
    raw9m = raw9[:-8] + bytes([0xDA, 0xB6]) + _u16(2) + _u16(1) + _cells([1, 5])     # the map block replaced
    cs, info = parse(raw9m)
    assert (cs.map_w, cs.map_h) == (2, 1) and bytes(cs.tilemap) == bytes([1, 0]) and "1 map cells showed tiles" in info
    head1 = b"CTM\x01" + bytes([0, 1, 2, 3, 0, 1]) + _u16(3) + _u16(2) + bytes([3, 1]) + bytes(4)
    raw1 = head1 + data + bytes(range(16)) + bytes([0, 1] * 8) + bytes([1, 0, 1, 1, 1, 0])
    cs, info = parse(raw1)
    assert (cs.map_w, cs.map_h) == (3, 2) and bytes(cs.tilemap) == bytes([1, 0, 1, 1, 1, 0]), info
    head5 = b"CTM\x05" + bytes([0, 1, 2, 3, 0, 0b100]) + _u16(3) + _u16(0) + bytes([1, 1]) + _u16(2) + _u16(2)
    cs, info = parse(head5 + data + bytes(4) + _cells([3, 2, 1, 7]))
    assert cs.tiles == [] and (cs.screen_w, cs.screen_h) == (2, 2) and bytes(cs.screen) == bytes([3, 2, 1, 0])
    assert "char map" in info and "1 map cells showed chars" in info
    cs, info = parse(head5 + data + bytes(4) + _cells([3, 2]))               # cut short: the rest is still read
    assert "cut short" in info and not any(cs.screen) and len(cs.chars) == 4
    big = (b"CTM\x07" + bytes([0, 1, 2, 3, 5, 0, 0, 0]) + _blocks(_u16(3) + data, bytes(4))
           + bytes([0xDA, 0xB2]) + _u16(2000) + _u16(100) + bytes(2000 * 100 * 2))
    cs, info = parse(big)
    assert (cs.screen_w, cs.screen_h) == (1024, 64) and "2000 x 100 cut to 1024 x 64" in info
    # errors
    for bad in (b"XYZ", b"CTM\x0a" + bytes(40), raw9[:40], b"CTM\x09"):
        try:
            parse(bad)
            raise AssertionError(f"parsed {bad[:8]!r}")
        except CharPadError:
            pass
    assert read_charpad(Path("/nonexistent.ctm"))[0] is None
    print("charpad selftest ok")

    files = sorted({p for d in folders if Path(d).is_dir() for p in Path(d).rglob("*") if p.suffix.lower() == EXT
                    and p.is_file()})
    if files:
        ok, failed = 0, []
        versions: dict[int, int] = {}
        for f in files:
            raw = f.read_bytes()
            try:
                parse(raw, f.name)
                ok += 1
                versions[raw[3]] = versions.get(raw[3], 0) + 1
            except CharPadError as e:
                failed.append(f"{f}: {e}")
        print(f"{ok} of {len(files)} .ctm files read  (by version byte: {dict(sorted(versions.items()))})")
        for line in failed[:20]:
            print("  failed:", line)
        if failed:
            return 1
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest([a for a in sys.argv[1:] if a != "--selftest"]))
    print(__doc__)
