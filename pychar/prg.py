"""A C64 program (.prg) that shows a bitmap, multicolor or hi-res: LOAD "NAME",8 then RUN (or LOAD "NAME",8,1).

The file loads at $0801 (BASIC start) and holds, at their own addresses:
  $0801  10 SYS2061                         the BASIC line RUN starts
  $080D  the viewer (machine code, below)
  $0900  the screen RAM bytes  (1000: multicolor bit pairs 01 / 10's colors; hi-res the cell's color << 4 |
         the background), copied to $0400
  $0D00  the color RAM bytes   (1000: multicolor bit pair 11's color), copied to $D800 (hi-res: none)
  $2000  the bitmap            (8000 bytes, ending at $3F3F), where the VIC-II reads it (bank 0)
The viewer sets the border and background ($D020 / $D021) to the bitmap's background, copies the colors, turns on
bitmap mode ($D011 = $3B, $D018 = $18: screen $0400, bitmap $2000; $D016 = $18 multicolor, $08 hi-res), waits for a key, then
goes back to the normal text screen (colors, mode and a cleared screen) and returns to BASIC.

Self test:  python3 -m pychar.prg --selftest
"""
from __future__ import annotations

import sys

from .model import CharSet

LOAD = 0x0801
CODE = 0x080D           # 2061, the SYS address
SCREEN_DATA = 0x0900
COLOR_DATA = 0x0D00
BITMAP = 0x2000
END = BITMAP + 8000     # $3F40
SUFFIX = " - PyCharMCScreen.prg"
HIRES_SUFFIX = " - PyCharHiResScreen.prg"

BASIC = bytes([0x0B, 0x08, 10, 0, 0x9E]) + b"2061" + bytes([0, 0, 0])     # 10 SYS2061 (then the end link)


def _code(bg: int, multicolor: bool = True) -> bytes:
    """The viewer, assembled for CODE."""
    out = bytearray()
    labels: dict[str, int] = {}
    fix: list[tuple[int, str]] = []

    def op(*b: int) -> None:
        out.extend(b)

    def abs_(opcode: int, addr: int) -> None:
        op(opcode, addr & 0xFF, addr >> 8)

    def here(name: str) -> None:
        labels[name] = CODE + len(out)

    def branch(opcode: int, name: str) -> None:
        op(opcode, 0)
        fix.append((len(out) - 1, name))

    lda_i, sta, ldx_i, lda_x, sta_x = 0xA9, 0x8D, 0xA2, 0xBD, 0x9D
    op(lda_i, bg & 15)
    abs_(sta, 0xD020)
    abs_(sta, 0xD021)
    op(ldx_i, 0)
    here("copy")                                    # 4 x 256 bytes (the last overlapping) of each
    for src, dst in ((SCREEN_DATA, 0x0400), (COLOR_DATA, 0xD800))[:2 if multicolor else 1]:
        for off in (0, 0x100, 0x200, 0x2E8):
            abs_(lda_x, src + off)
            abs_(sta_x, dst + off)
    op(0xE8)                                        # INX
    branch(0xD0, "copy")                            # BNE
    for value, reg in ((0x3B, 0xD011), (0x18 if multicolor else 0x08, 0xD016), (0x18, 0xD018)):
        op(lda_i, value)
        abs_(sta, reg)
    op(lda_i, 0)
    op(0x85, 0xC6)                                  # STA $C6: empty the keyboard buffer (RUN's RETURN)
    here("wait")
    abs_(0x20, 0xFFE4)                              # JSR GETIN
    branch(0xF0, "wait")                            # BEQ: no key yet
    for value, reg in ((0x1B, 0xD011), (0xC8, 0xD016), (0x15, 0xD018), (14, 0xD020), (6, 0xD021)):
        op(lda_i, value)
        abs_(sta, reg)
    abs_(0x20, 0xE544)                              # JSR: clear the screen
    op(0x60)                                        # RTS: back to BASIC
    for at, name in fix:
        rel = labels[name] - (CODE + at + 1)
        assert -128 <= rel <= 127
        out[at] = rel & 0xFF
    return bytes(out)


def mc_bitmap_prg(cs: CharSet) -> bytes:
    """The multicolor bitmap's .prg file (its first two bytes: the load address)."""
    return _prg(_code(cs.mc_bg), bytes(cs.mc_screen), bytes(c & 15 for c in cs.mc_colorram), bytes(cs.mc_bitmap))


def hires_bitmap_prg(cs: CharSet) -> bytes:
    """The hi-res bitmap's .prg file."""
    return _prg(_code(cs.bitmap_bg, False), cs.bitmap_color_bytes(), b"", bytes(cs.bitmap))


def _prg(code: bytes, screen: bytes, colorram: bytes, bitmap: bytes) -> bytes:
    mem = bytearray(END - LOAD)

    def put(addr: int, data: bytes) -> None:
        mem[addr - LOAD:addr - LOAD + len(data)] = data

    assert CODE + len(code) <= SCREEN_DATA
    put(LOAD, BASIC)
    put(CODE, code)
    put(SCREEN_DATA, screen)
    put(COLOR_DATA, colorram)
    put(BITMAP, bitmap)
    return bytes([LOAD & 0xFF, LOAD >> 8]) + bytes(mem)


def _selftest() -> int:
    cs = CharSet()
    cs.mc_bitmap[0], cs.mc_bitmap[7999] = 0x1B, 0xE4
    cs.mc_screen[0], cs.mc_screen[999] = 0x9A, 0x12
    cs.mc_colorram[0] = 7
    cs.mc_bg = 11
    p = mc_bitmap_prg(cs)
    assert p[:2] == b"\x01\x08" and len(p) == 2 + END - LOAD

    def at(addr: int) -> int:
        return p[2 + addr - LOAD]
    assert p[2:2 + len(BASIC)] == BASIC and at(0x0801 + 4) == 0x9E          # 10 SYS2061
    assert at(CODE) == 0xA9 and at(CODE + 1) == 11                          # LDA #background
    assert at(BITMAP) == 0x1B and at(END - 1) == 0xE4
    assert at(SCREEN_DATA) == 0x9A and at(SCREEN_DATA + 999) == 0x12 and at(COLOR_DATA) == 7
    code = _code(11)
    assert code[-1] == 0x60 and len(code) < SCREEN_DATA - CODE
    cs.bitmap[0], cs.bitmap_colors[0], cs.bitmap_bg = 0x81, 5, 2
    h = hires_bitmap_prg(cs)
    hcode = _code(2, False)
    assert h[2 + CODE - LOAD:2 + CODE - LOAD + len(hcode)] == hcode and h[2 + CODE - LOAD + 1] == 2
    assert h[2 + BITMAP - LOAD] == 0x81 and h[2 + SCREEN_DATA - LOAD] == 0x52 and h[2 + COLOR_DATA - LOAD] == 0
    assert bytes([0xA9, 0x08, 0x8D, 0x16, 0xD0]) in hcode and bytes([0xA9, 0x18, 0x8D, 0x16, 0xD0]) in code
    assert 0xD8 not in hcode and 0xD8 in code and len(hcode) < len(code)         # no color RAM copy
    print("prg selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
