"""The PyChar project file (.pychar): one file holding the whole char set, its tiles, animations, screen and tile map.

It is a ZIP archive (like PySprite's .pysprite), so it can grow (maps, previews, ...) without a new container:
  mimetype        first entry, stored uncompressed: "application/x-pychar"
  project.json    {"format": "pychar", "version": 1, "palette": "<label>", "bg": n, "mc1": n, "mc2": n,
                   "color": n, "coloring": "project" | "tile" | "char", "tile": [w, h],
                   "chars": [{"color": n, "attr": n}, ...],         color RAM value 0-15 (bit 3: multicolor),
                                                                    the attribute 0-15 (CharPad's material)
                   "tiles": [{"chars": [index, ...], "color": n}, ...],   W * H chars each, row by row; only
                                                                          written when there are tiles
                   "screen": [w, h],                                the Screen Editor's size, in chars
                   "tilemap": [w, h],                               the Tile Map Editor's size, in tiles
                   "animations": [{"name": "<name>", "type": "char" | "tile", "frames": [index, ...]}, ...],
                   "playback": {"clock": "ntsc" | "pal", "delay": 0-99, "pingpong": bool}}
  chars.bin       the chars as the C64 keeps them: 8 bytes each, char i at offset i * 8
  screen.bin      the Screen Editor's cells: W x H bytes, row by row, each a char index
  tilemap.bin     the Tile Map Editor's cells: W x H bytes, row by row, each a tile index
  screen_anims.bin, tilemap_anims.bin
                  which cells play an animation: W x H bytes each, 0 = static, k + 1 = animation k
  bitmap.bin      the hi-res bitmap: 8000 bytes, as the C64 keeps a bitmap (model.py)
  bitmap_colors.bin
                  the hi-res bitmap's cell colors: 1000 bytes, each 0-15 (the 1 bits' color)
  mc_bitmap.bin   the multicolor bitmap: 8000 bytes, a bit pair a fat pixel (model.py)
  mc_screen.bin   its screen RAM: 1000 bytes, each the colors of bit pairs 01 (high nybble) and 10 (low)
  mc_colorram.bin its color RAM: 1000 bytes, each the color of bit pair 11 (0-15)
Readers ignore entries they don't know.  A file with a higher "version" than this code knows is refused.

Saving never overwrites a file that is not a PyChar project (so a CharPad file can't be clobbered), and writes a
temporary file next to the target first, so a failed save leaves the old project intact.

Self test:  python3 -m pychar.project --selftest
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

from .model import Animation, CharSet, Tile

EXT = ".pychar"
MIMETYPE = "application/x-pychar"
VERSION = 1


def with_ext(path: Path) -> Path:
    """The path with the .pychar extension (added, or replacing another one)."""
    path = Path(path)
    return path if path.suffix.lower() == EXT else path.with_suffix(EXT)


def is_project(path: Path) -> bool:
    """True when the file is a PyChar project (by content, not by name)."""
    try:
        with zipfile.ZipFile(path) as z:
            return z.read("mimetype").decode("ascii", "replace").strip() == MIMETYPE
    except (OSError, zipfile.BadZipFile, KeyError):
        return False


def save_project(cs: CharSet, path: Path) -> str | None:
    """Write the set to path (.pychar).  Returns an error message, or None (and cs.path is set)."""
    path = with_ext(path)
    if path.exists() and not is_project(path):
        return f"Not saved: {path.name} exists and is not a PyChar project (it is never overwritten)"
    meta = dict(format="pychar", version=VERSION, **cs.to_dict())
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
        os.close(fd)
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(zipfile.ZipInfo("mimetype"), MIMETYPE, compress_type=zipfile.ZIP_STORED)
            z.writestr("project.json", json.dumps(meta, indent=2) + "\n")
            z.writestr("chars.bin", cs.char_bytes())
            z.writestr("screen.bin", bytes(cs.screen))
            z.writestr("tilemap.bin", bytes(cs.tilemap))
            z.writestr("screen_anims.bin", bytes(cs.screen_anim))
            z.writestr("tilemap_anims.bin", bytes(cs.map_anim))
            z.writestr("bitmap.bin", bytes(cs.bitmap))
            z.writestr("bitmap_colors.bin", bytes(cs.bitmap_colors))
            z.writestr("mc_bitmap.bin", bytes(cs.mc_bitmap))
            z.writestr("mc_screen.bin", bytes(cs.mc_screen))
            z.writestr("mc_colorram.bin", bytes(cs.mc_colorram))
        os.replace(tmp, path)
        tmp = None
    except OSError as e:
        return f"Cannot write {path}: {e.strerror or e}"
    finally:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    cs.path = path
    return None


def load_project(path: Path) -> tuple[CharSet | None, str | None]:
    """(set, None), or (None, error message)."""
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "mimetype" not in names or z.read("mimetype").decode("ascii", "replace").strip() != MIMETYPE:
                return None, f"{path.name} is not a PyChar project"
            meta = json.loads(z.read("project.json")) if "project.json" in names else {}
            data = z.read("chars.bin") if "chars.bin" in names else b""
            screen = z.read("screen.bin") if "screen.bin" in names else b""
            tilemap = z.read("tilemap.bin") if "tilemap.bin" in names else b""
            links = [z.read(n) if n in names else b"" for n in ("screen_anims.bin", "tilemap_anims.bin")]
            bitmap = [z.read(n) if n in names else b"" for n in ("bitmap.bin", "bitmap_colors.bin", "mc_bitmap.bin",
                                                                 "mc_screen.bin", "mc_colorram.bin")]
    except OSError as e:
        return None, f"Cannot read {path}: {e.strerror or e}"
    except zipfile.BadZipFile:
        return None, f"{path.name} is not a PyChar project (not a ZIP archive)"
    except (ValueError, zipfile.LargeZipFile) as e:
        return None, f"{path.name} is damaged: {e}"
    if not isinstance(meta, dict):
        return None, f"{path.name} is damaged: project.json is not an object"
    version = meta.get("version", 1)
    if isinstance(version, int) and version > VERSION:
        return None, f"{path.name} is from a newer PyChar (format version {version}; this one reads {VERSION})"
    cs = CharSet.from_dict(meta, data, screen, tilemap, *links, *bitmap)
    cs.path = path
    return cs, None


# ---- self test ------------------------------------------------------------------------------------

def _selftest() -> int:
    cs = CharSet(20)
    cs.chars[0].data[0] = 0x80
    cs.chars[4].color, cs.chars[4].data[7], cs.chars[4].attr = 13, 0xE4, 11
    cs.tile_w, cs.tile_h = 3, 2
    cs.tiles = [Tile([4, 0, 1, 2, 3, 4], 10), Tile([19] * 6, 3), Tile([0] * 6)]
    cs.bg, cs.mc1, cs.mc2, cs.color, cs.coloring, cs.palette = 6, 2, 9, 12, "tile", "metroid"
    cs.anims = [Animation("run", "char", [0, 4, 0]), Animation("tiles", "tile", [2, 1])]
    cs.clock, cs.delay, cs.pingpong = "pal", 60, True
    cs.resize_screen(7, 3)
    cs.screen[:] = bytes(range(19, -1, -1)) + b"\x04"
    cs.resize_map(2, 3)
    cs.tilemap[:] = bytes([2, 1, 0, 1, 2, 2])
    cs.screen_anim[5], cs.map_anim[3] = 1, 2
    cs.set_bitmap_pixel(9, 17, 1)
    cs.set_bitmap_color(41, 14)
    cs.set_mc_pixel(5, 9, 3)
    cs.set_mc_color(41, 3, 12)
    cs.set_mc_color(41, 1, 4)
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        assert save_project(cs, td / "a") is None and cs.path == td / "a.pychar"
        back, err = load_project(td / "a.pychar")
        assert err is None and back.to_dict() == cs.to_dict() and back.path == td / "a.pychar", err
        assert back.char_bytes() == cs.char_bytes() and back.tiles[0].chars == [4, 0, 1, 2, 3, 4]
        assert back.chars[4].attr == 11 and back.chars[3].attr == 0
        assert back.screen == cs.screen and (back.screen_w, back.screen_h) == (7, 3)
        assert back.tilemap == cs.tilemap and (back.map_w, back.map_h) == (2, 3)
        assert back.screen_anim == cs.screen_anim and back.map_anim == cs.map_anim and back.map_anim[3] == 2
        assert back.anims[1].kind == "tile" and back.clock == "pal" and back.coloring == "tile"
        assert back.bitmap == cs.bitmap and back.bitmap_pixel(9, 17) == 1 and back.bitmap_colors[41] == 14
        assert back.mc_pixel(5, 9) == 3 and back.mc_colorram[41] == 12 and back.mc_screen[41] >> 4 == 4
        assert back.mc_bitmap == cs.mc_bitmap and back.mc_screen == cs.mc_screen
        with zipfile.ZipFile(td / "a.pychar") as z:
            assert z.namelist()[0] == "mimetype" and z.getinfo("mimetype").compress_type == zipfile.ZIP_STORED
            assert len(z.read("chars.bin")) == 20 * 8
            meta = json.loads(z.read("project.json"))
            assert meta["format"] == "pychar" and meta["version"] == VERSION
        empty = CharSet()
        assert save_project(empty, td / "e.pychar") is None                # no tiles: none written
        with zipfile.ZipFile(td / "e.pychar") as z:
            assert "tiles" not in json.loads(z.read("project.json"))
        assert load_project(td / "e.pychar")[0].tiles == []
        assert save_project(cs, td / "a.pychar") is None                   # overwriting a project is fine
        foreign = td / "b.pychar"                                           # not a project, even with the name
        foreign.write_bytes(b"CTM\x05not a project")
        assert save_project(cs, foreign) and foreign.read_bytes() == b"CTM\x05not a project"
        ctm = td / "c.ctm"
        ctm.write_bytes(b"CTM")
        assert save_project(cs, ctm) is None and ctm.read_bytes() == b"CTM"  # saved as c.pychar instead
        assert (td / "c.pychar").exists()
        assert load_project(foreign)[1] and load_project(td / "missing.pychar")[1]
        with zipfile.ZipFile(td / "d.pychar", "w") as z:
            z.writestr("mimetype", MIMETYPE)
            z.writestr("project.json", json.dumps({"version": VERSION + 1}))
        assert "newer" in load_project(td / "d.pychar")[1]
        with zipfile.ZipFile(td / "f.pychar", "w") as z:
            z.writestr("mimetype", MIMETYPE)
            z.writestr("project.json", "[1, 2]")
        assert "damaged" in load_project(td / "f.pychar")[1]
        assert not [p for p in td.iterdir() if p.name.endswith(".tmp")]    # no temporary files left
    print("project selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
