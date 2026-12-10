"""PETSCII: the C64's own characters, for the editor's PETSCII stamp window.

The glyphs come from the C64 character ROM (4096 bytes: 512 glyphs of 8 bytes), read at runtime from VICE's data
folder like VICE's palettes (palette.vice_dirs).  Commodore's ROM is never part of PyChar itself.
  set 0  upper case / graphics (the power-on set): bytes    0 - 2047
  set 1  lower case / upper case:                  bytes 2048 - 4095
A glyph is addressed by its screen code (0-255): 128-255 are the reversed copies of 0-127.

PYCHAR_CHARGEN=<file> names the ROM file to use instead (when it is set, only that file is tried).

Self test:  python3 -m pychar.petscii --selftest
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from .palette import vice_dirs

ROM_NAMES = ("chargen-901225-01.bin", "chargen")
ROM_SIZE = 4096
SET_NAMES = ("Upper case / graphics", "Lower case")

_rom: bytes | None = None
_tried = False


def search_dirs() -> list[Path]:
    """Where the ROM is looked for (for the message when it isn't found)."""
    return vice_dirs()


def find_rom() -> Path | None:
    env = os.environ.get("PYCHAR_CHARGEN")
    if env:
        p = Path(env).expanduser()
        return p if p.is_file() else None
    for d in search_dirs():
        for name in ROM_NAMES:
            p = d / name
            if p.is_file():
                return p
    return None


def read_rom(path: Path | None) -> bytes | None:
    """The ROM's bytes, or None when the file is missing, unreadable or not a C64 character ROM (4096 bytes)."""
    if path is None:
        return None
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return data if len(data) == ROM_SIZE else None


def load() -> bytes | None:
    """The character ROM, read once (None when there is none)."""
    global _rom, _tried
    if not _tried:
        _tried = True
        _rom = read_rom(find_rom())
    return _rom


def available() -> bool:
    return load() is not None


def glyph(set_index: int, code: int) -> bytes:
    """The 8 bytes of screen code `code` (0-255) in set 0 (upper case / graphics) or 1 (lower case)."""
    rom = load()
    if rom is None:
        raise RuntimeError("no C64 character ROM")
    start = (set_index & 1) * 2048 + (code & 255) * 8
    return rom[start:start + 8]


def missing_message() -> str:
    env = os.environ.get("PYCHAR_CHARGEN")
    if env:
        return f"PETSCII: PYCHAR_CHARGEN names {env}, which isn't a C64 character ROM ({ROM_SIZE} bytes)"
    dirs = ", ".join(str(d) for d in search_dirs()) or "no VICE folder found"
    return (f"PETSCII needs VICE's C64 character ROM ({ROM_NAMES[0]}).  It wasn't found in {dirs}; "
            f"set PYCHAR_CHARGEN to its path")


def _selftest() -> int:
    import tempfile
    assert read_rom(None) is None and read_rom(Path("/nonexistent/chargen")) is None
    with tempfile.TemporaryDirectory() as td:
        short = Path(td) / "short.bin"
        short.write_bytes(bytes(100))
        assert read_rom(short) is None                  # not 4096 bytes: not a character ROM
    if not available():
        print("petscii selftest: no character ROM here, glyph checks skipped (" + missing_message() + ")")
        return 0
    assert glyph(0, 1) == bytes([0x18, 0x3C, 0x66, 0x7E, 0x66, 0x66, 0x66, 0x00])      # A
    assert glyph(0, 129) == bytes(b ^ 0xFF for b in glyph(0, 1))                         # reversed A
    assert glyph(0, 32) == bytes(8)                                                       # space
    assert glyph(1, 1) != glyph(0, 1)                                                     # lower case a
    print(f"petscii selftest ok ({find_rom()})")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
