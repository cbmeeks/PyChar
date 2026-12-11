"""Export for the C64: the char set as raw binary files (no load address), byte for byte in CharPad's export layouts
(CharPad C64 Pro 3.69 manual, "Exporting Data To Files"), so a game that loads CharPad's files only needs the new
names.  <Name> is the project name.

  <Name> - PyChars.bin                    CharPad "Chars": 8 bytes a char, byte 0 = the top pixel row of char 0
  <Name> - PyCharAttributes_L1.bin        CharPad "CharAttribs_L1": 1 byte a char, MMMM:CCCC (the attribute, then
                                          the char's color RAM value under Per Char coloring, else 0)
  <Name> - PyCharTiles.bin                CharPad "Tiles": W x H bytes a tile, byte 0 = the top-left cell of tile 0,
                                          each a char number (0 bytes when the set has no tiles)
  <Name> - PyCharTileAttributes_L1.bin    CharPad "TileAttribs_L1", only under Per Tile coloring: 1 byte a tile,
                                          high nybble 0, low nybble the tile's color RAM value
  <Name> - PyCharMap(WxH).bin             CharPad "Map": the Map Editor's tile map, W x H bytes, each a tile
                                          number, byte 0 = top left; W and H in tiles (an animated cell: its
                                          animation's first frame, as in the screen file)
  <Name> - PyCharScreen(WxH).bin          The Map Editor's screen: W x H bytes, each a char number, byte 0 = top
                                          left; W and H in chars.  CharPad's "Map" layout for 1 x 1 tiles (CharPad
                                          exports either this or a tile map; PyChar writes both)
  <Name> - PyCharHiResScreen.bin          The Map Editor's hi-res bitmap: 8000 bytes, as the C64 keeps a bitmap
                                          (40 x 25 cells of 8 bytes, a byte a pixel row, bit 7 the leftmost pixel)
  <Name> - PyCharHiResScreenColors.bin    Its 1000 cell colors as hi-res bitmap mode reads screen RAM: the cell's
                                          color in the high nybble (1 bits), the background in the low (0 bits)
  <Name> - PyCharMCScreen.bin             The Map Editor's multicolor bitmap: 8000 bytes, the same layout, a bit
                                          pair a fat pixel (bits 7-6 the leftmost)
  <Name> - PyCharMCScreenColors.bin       Its screen RAM, 1000 bytes: the colors of bit pairs 01 (high nybble) and
                                          10 (low nybble) in each cell
  <Name> - PyCharMCScreenColorRAM.bin     Its color RAM ($D800), 1000 bytes: the color of bit pair 11 in each cell
                                          (the background, bit pair 00, is $D021: the set's)

Self test:  python3 -m pychar.export --selftest
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from .model import CharSet

CHARS, ATTRIBS, TILES, TILE_ATTRIBS = " - PyChars", " - PyCharAttributes_L1", " - PyCharTiles", " - PyCharTileAttributes_L1"
MAP = " - PyCharMap"
SCREEN = " - PyCharScreen"
HIRES, HIRES_COLORS = " - PyCharHiResScreen", " - PyCharHiResScreenColors"
MC, MC_COLORS, MC_COLORRAM = " - PyCharMCScreen", " - PyCharMCScreenColors", " - PyCharMCScreenColorRAM"


def map_suffix(w: int, h: int) -> str:
    return f"{MAP}({w}x{h})"


def screen_suffix(w: int, h: int) -> str:
    return f"{SCREEN}({w}x{h})"


def suffixes(cs: CharSet) -> list[str]:
    """The files written for this set (their names after the project name, without .bin)."""
    out = [CHARS, ATTRIBS, TILES]
    if cs.coloring == "tile":
        out.append(TILE_ATTRIBS)
    return out + [map_suffix(cs.map_w, cs.map_h), screen_suffix(cs.screen_w, cs.screen_h), HIRES, HIRES_COLORS,
                  MC, MC_COLORS, MC_COLORRAM]


def file_names(name: str, cs: CharSet) -> list[str]:
    return [f"{name}{s}.bin" for s in suffixes(cs)]


def project_name(chosen: Path) -> str:
    """The name to export as, from the file name picked in the dialog ("Ship - PyChars.bin" -> "Ship")."""
    name = Path(chosen).name
    if name.lower().endswith(".bin"):
        name = name[:-4]
    for s in (TILE_ATTRIBS, ATTRIBS, TILES, CHARS, HIRES_COLORS, HIRES, MC_COLORRAM, MC_COLORS, MC):
                                                                            # the longer ones first: " - PyChars"
                                                                            # starts the others
        if name.endswith(s):
            name = name[:-len(s)]
            break
    else:
        for s in (MAP, SCREEN):
            k = name.rfind(s + "(")
            if k >= 0 and name.endswith(")"):
                name = name[:k]
                break
    return name.strip() or "untitled"


def build(cs: CharSet) -> dict[str, bytes]:
    """{suffix: file contents} for every file of the export."""
    out = {CHARS: cs.char_bytes(),
           ATTRIBS: bytes(cs.l1_byte(i) for i in range(len(cs.chars))),
           TILES: b"".join(bytes(t.chars) for t in cs.tiles)}
    if cs.coloring == "tile":
        out[TILE_ATTRIBS] = bytes(t.color & 15 for t in cs.tiles)
    out[map_suffix(cs.map_w, cs.map_h)] = cs.shown_cells("tilemap")
    out[screen_suffix(cs.screen_w, cs.screen_h)] = cs.shown_cells("screen")
    out[HIRES] = bytes(cs.bitmap)
    out[HIRES_COLORS] = cs.bitmap_color_bytes()
    out[MC] = bytes(cs.mc_bitmap)
    out[MC_COLORS] = bytes(cs.mc_screen)
    out[MC_COLORRAM] = bytes(c & 15 for c in cs.mc_colorram)
    return out


def write(cs: CharSet, folder: Path, name: str) -> str | None:
    """Write every file of the export into folder.  Returns an error message, or None."""
    folder = Path(folder)
    for suffix, blob in build(cs).items():
        path = folder / f"{name}{suffix}.bin"
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=folder)
            with os.fdopen(fd, "wb") as f:
                f.write(blob)
            os.replace(tmp, path)
            tmp = None
        except OSError as e:
            return f"Export failed: {path}: {e.strerror or e}"
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
    return None


def _selftest() -> int:
    from .model import Tile
    cs = CharSet(4)
    cs.chars[1].data[:] = bytes(range(8))
    cs.chars[1].attr, cs.chars[1].color = 9, 13
    out = build(cs)
    assert set(out) == {CHARS, ATTRIBS, TILES, " - PyCharMap(20x12)", " - PyCharScreen(40x25)", HIRES, HIRES_COLORS,
                        MC, MC_COLORS, MC_COLORRAM}
    assert out[MC] == bytes(8000) and out[MC_COLORS] == bytes([0x52]) * 1000 and out[MC_COLORRAM] == bytes([1]) * 1000
    cs.set_mc_pixel(1, 2, 3)
    cs.set_mc_color(0, 2, 9)
    cs.set_mc_color(0, 3, 14)
    mc = build(cs)
    assert mc[MC][2] == 0x30 and mc[MC_COLORS][0] == 0x59 and mc[MC_COLORRAM][0] == 14
    assert out[HIRES] == bytes(8000) and out[HIRES_COLORS] == bytes([0x10]) * 1000   # white on black
    cs.set_bitmap_pixel(10, 3, 1)
    cs.set_bitmap_color(1, 7)
    cs.bitmap_bg, cs.bg = 6, 3                              # the bitmap's own background, not the set's
    out = build(cs)
    assert out[HIRES][8 + 3] == 0x20 and out[HIRES_COLORS][:2] == bytes([0x16, 0x76])
    cs.bitmap_bg = cs.bg = 0
    out = build(cs)
    assert out[" - PyCharScreen(40x25)"] == bytes(1000)
    assert out[CHARS][8:16] == bytes(range(8)) and len(out[CHARS]) == 32
    assert out[ATTRIBS] == bytes([0x01, 0x9D, 0x01, 0x01])            # Per Char: MMMM:CCCC
    assert out[TILES] == b"" and out[" - PyCharMap(20x12)"] == bytes(240)
    cs.coloring = "project"
    assert build(cs)[ATTRIBS] == bytes([0x00, 0x90, 0x00, 0x00])      # the color nybble only under Per Char
    cs.tiles = [Tile([0, 1, 2, 3], 10), Tile([3, 3, 1, 0], 4)]
    cs.coloring = "tile"
    cs.resize_screen(3, 2)
    cs.screen[:] = bytes([1, 2, 3, 3, 2, 1])
    cs.resize_map(2, 2)
    cs.tilemap[:] = bytes([1, 0, 0, 1])
    from .model import Animation
    cs.anims = [Animation("blink", "char", [3, 1])]
    cs.screen_anim[0] = 1                                   # an animated cell: its first frame is exported
    out = build(cs)
    assert out[" - PyCharMap(2x2)"] == bytes([1, 0, 0, 1])
    assert out[" - PyCharScreen(3x2)"] == bytes([3, 2, 3, 3, 2, 1])
    assert out[TILES] == bytes([0, 1, 2, 3, 3, 3, 1, 0]) and out[TILE_ATTRIBS] == bytes([10, 4])
    assert file_names("Ship", cs) == ["Ship - PyChars.bin", "Ship - PyCharAttributes_L1.bin", "Ship - PyCharTiles.bin",
                                      "Ship - PyCharTileAttributes_L1.bin", "Ship - PyCharMap(2x2).bin",
                                      "Ship - PyCharScreen(3x2).bin", "Ship - PyCharHiResScreen.bin",
                                      "Ship - PyCharHiResScreenColors.bin", "Ship - PyCharMCScreen.bin",
                                      "Ship - PyCharMCScreenColors.bin", "Ship - PyCharMCScreenColorRAM.bin"]
    for f in file_names("Ship 2", cs) + ["Ship 2.bin", "Ship 2"]:
        assert project_name(Path("/x") / f) == "Ship 2", f
    assert project_name(Path(" - PyChars.bin")) == "untitled"
    with tempfile.TemporaryDirectory() as td:
        assert write(cs, Path(td), "Ship") is None
        names = sorted(p.name for p in Path(td).iterdir())
        assert names == sorted(file_names("Ship", cs)), names
        assert (Path(td) / "Ship - PyCharTiles.bin").read_bytes() == out[TILES]
    print("export selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
