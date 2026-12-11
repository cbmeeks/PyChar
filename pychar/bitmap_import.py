"""Converting a picture (PNG, or anything pygame reads) to a C64 bitmap (model.py's layouts).

  multicolor  160 x 200 fat pixels, shown 320 x 200 (a fat pixel is twice as wide as it is tall), in 40 x 25 cells
              of 4 x 8.  Each cell shows at most four colors: the background, shared by every cell, and three of its
              own (bit pairs 01, 10, 11).
  hi-res      320 x 200 pixels in 40 x 25 cells of 8 x 8.  Each cell shows two colors: the background and one of its
              own (the 1 bits).

  fitted()    the picture on the 160 x 200 (hi-res: 320 x 200) grid, one of three ways:
                fit       scaled to fit the 320 x 200 screen without distortion, centered; the rest is left empty
                stretch   scaled to fill the screen, whatever its shape
                crop      scaled to cover the screen without distortion; the overflow is cut off (centered)
              Shrinking smooths (a photo); growing keeps the pixels sharp (pixel art).  Pixels mostly transparent
              (alpha under 128) are left empty.  Empty pixels become the background.
  convert()   the colors: every pixel's nearest C64 color (weighted "redmean" RGB distance, in the palette shown);
              the background is whichever of the picture's four most common colors leaves the least error (empty
              space counting as black, so a border or a transparent area is black unless that costs more); each
              cell keeps its three (hi-res: one) most common other colors.  Then each pixel takes the
              nearest of its cell's four colors, or with dithering (Floyd-Steinberg) the nearest for its color plus
              the error carried from the pixels before it, which passes the rest on.

The picture file is only read.

Self test:  python3 -m pychar.bitmap_import --selftest
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import pygame

COLS, ROWS = 40, 25
MC_W, H = 160, 200              # fat pixels
SHOWN_W = 320                   # on screen (hi-res pixels)
FITS = ("fit", "stretch", "crop")
FIT_NAMES = {"fit": "Fit, keep proportions", "stretch": "Stretch to fill", "crop": "Fill and crop"}

Rgb = tuple[int, int, int]


def load(path: Path) -> tuple[pygame.Surface | None, str]:
    """(the picture, "") or (None, why not)."""
    path = Path(path)
    try:
        return pygame.image.load(str(path)), ""
    except (pygame.error, OSError, ValueError) as e:
        return None, f"Cannot read {path.name} as an image: {e}"


def fitted(src: pygame.Surface, mode: str, hires: bool = False) -> list[list[Rgb | None]]:
    """The picture on the 160 x 200 fat-pixel grid, or hi-res the 320 x 200 one (rows of RGB; None: empty)."""
    sw, sh = src.get_size()
    W = SHOWN_W if hires else MC_W
    if mode == "stretch":
        dw, dh = W, H
    else:
        k = (min if mode == "fit" else max)(SHOWN_W / sw, H / sh)
        dw, dh = max(1, round(sw * k * W / SHOWN_W)), max(1, round(sh * k))
    canon = pygame.Surface((sw, sh), pygame.SRCALPHA, 32)   # any depth / palette / color key -> 32-bit RGBA
    canon.fill((0, 0, 0, 0))
    canon.blit(src, (0, 0))
    grow = dw >= sw and dh >= sh
    scaled = (pygame.transform.scale if grow else pygame.transform.smoothscale)(canon, (dw, dh))
    ox, oy = (W - dw) // 2, (H - dh) // 2           # where the scaled picture's top-left lands (negative: cut)
    alpha = True
    rows: list[list[Rgb | None]] = []
    for y in range(H):
        sy = y - oy
        row: list[Rgb | None] = []
        for x in range(W):
            sx = x - ox
            if 0 <= sx < dw and 0 <= sy < dh:
                c = scaled.get_at((sx, sy))
                row.append(None if alpha and c.a < 128 else (c.r, c.g, c.b))
            else:
                row.append(None)
        rows.append(row)
    return rows


def _dist(a: Rgb, b: Rgb) -> float:
    """Weighted RGB distance ("redmean"): closer to how different two colors look than plain RGB."""
    rm = (a[0] + b[0]) / 2
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return (2 + rm / 256) * dr * dr + 4 * dg * dg + (2 + (255 - rm) / 256) * db * db


def _dither_all(rows: list[list[Rgb | None]], palette: list[Rgb]) -> list[list[int | None]]:
    """Floyd-Steinberg over the whole picture with all 16 colors: each pixel's color (None: empty)."""
    out: list[list[int | None]] = []
    W = len(rows[0])
    carry = [[0.0, 0.0, 0.0] for _ in range(W + 2)]
    for row in rows:
        nxt = [[0.0, 0.0, 0.0] for _ in range(W + 2)]
        line: list[int | None] = []
        for x, c in enumerate(row):
            if c is None:
                line.append(None)
                continue
            ex = carry[x + 1]
            want = (min(255.0, max(0.0, c[0] + ex[0])), min(255.0, max(0.0, c[1] + ex[1])),
                    min(255.0, max(0.0, c[2] + ex[2])))
            v = min(range(16), key=lambda i: _dist(want, palette[i]))
            line.append(v)
            got = palette[v]
            d = (want[0] - got[0], want[1] - got[1], want[2] - got[2])
            for t, f in ((carry[x + 2], 7 / 16), (nxt[x], 3 / 16), (nxt[x + 1], 5 / 16), (nxt[x + 2], 1 / 16)):
                t[0] += d[0] * f
                t[1] += d[1] * f
                t[2] += d[2] * f
        out.append(line)
        carry = nxt
    return out


def convert(rows: list[list[Rgb | None]], palette: list[Rgb], dither: bool
            ) -> tuple[bytes, bytes, bytes, int, dict]:
    """(bitmap 8000 bytes, screen RAM 1000, color RAM 1000, background, stats) for a 160 x 200 picture."""
    bitmap, picks, bg, stats = _convert(rows, palette, dither, 3)
    return (bitmap, bytes((p[0] << 4) | p[1] for p in picks), bytes(p[2] for p in picks), bg, stats)


def convert_hires(rows: list[list[Rgb | None]], palette: list[Rgb], dither: bool
                  ) -> tuple[bytes, bytes, int, dict]:
    """(bitmap 8000 bytes, cell colors 1000 (each 0-15), background, stats) for a 320 x 200 picture."""
    bitmap, picks, bg, stats = _convert(rows, palette, dither, 1)
    return bitmap, bytes(p[0] for p in picks), bg, stats


def _convert(rows: list[list[Rgb | None]], palette: list[Rgb], dither: bool, nown: int
             ) -> tuple[bytes, list[tuple[int, ...]], int, dict]:
    """The bitmap, each cell's own colors (nown of them: 3 multicolor, 1 hi-res), the background and stats."""
    W = len(rows[0])
    cw_shift = 2 if nown == 3 else 3                # cells 4 (multicolor) or 8 (hi-res) pixels wide
    bits = 2 if nown == 3 else 1
    errs: dict[Rgb, list[float]] = {}

    def err(c: Rgb) -> list[float]:
        e = errs.get(c)
        if e is None:
            e = errs[c] = [_dist(c, p) for p in palette]
        return e

    def nearest(c: Rgb) -> int:
        e = err(c)
        return min(range(16), key=e.__getitem__)

    # every pixel's nearest color, cell by cell (None: empty, the background).  Dithered, the colors a cell needs
    # are the ones a dither over all 16 colors would mix there, not only the nearest (a smooth gradient's cell has
    # one nearest color, and nothing to dither with)
    near = (_dither_all(rows, palette) if dither else
            [[None if c is None else nearest(c) for c in row] for row in rows])
    cells: list[list[tuple[int, int]]] = [[] for _ in range(COLS * ROWS)]
    for y in range(H):
        for x in range(W):
            cells[(y >> 3) * COLS + (x >> cw_shift)].append((x, y))
    counts = [Counter(near[y][x] for x, y in cell if near[y][x] is not None) for cell in cells]
    total = Counter()
    for c in counts:
        total.update(c)
    empty = sum(1 for row in near for v in row if v is None)

    def plan(bg: int) -> tuple[list[tuple[int, int, int]], float]:
        """Each cell's own colors with background bg, and the error the nearest of them leaves."""
        picks, cost = [], empty * _dist((0, 0, 0), palette[bg])     # empty space: the background, best black
        for cell, cnt in zip(cells, counts):
            own = [c for c, _ in cnt.most_common() if c != bg][:nown]
            own += [bg] * (nown - len(own))
            four = (bg, *own)
            for x, y in cell:
                c = rows[y][x]
                if c is not None:
                    e = err(c)
                    cost += min(e[k] for k in four)
            picks.append(tuple(own))
        return picks, cost

    candidates = [c for c, _ in total.most_common(4)] or [0]
    if empty and 0 not in candidates:
        candidates.append(0)                        # an empty border: black is a fair guess too
    best = None
    for bg in candidates:
        picks, cost = plan(bg)
        if best is None or cost < best[2]:
            best = (bg, picks, cost)
    bg, picks, _ = best

    # the pixels: the nearest of the cell's four colors (dithered: with the carried error)
    bitmap = bytearray(8000)
    carry = [[0.0, 0.0, 0.0] for _ in range(W + 2)] if dither else None
    nxt = [[0.0, 0.0, 0.0] for _ in range(W + 2)] if dither else None
    for y in range(H):
        for x in range(W):
            k = (y >> 3) * COLS + (x >> cw_shift)
            four = (bg, *picks[k])
            c = rows[y][x]
            if c is None:
                v = 0
            elif dither:
                ex = carry[x + 1]
                want = (min(255.0, max(0.0, c[0] + ex[0])), min(255.0, max(0.0, c[1] + ex[1])),
                        min(255.0, max(0.0, c[2] + ex[2])))
                v = min(range(len(four)), key=lambda i: _dist(want, palette[four[i]]))
                got = palette[four[v]]
                d = (want[0] - got[0], want[1] - got[1], want[2] - got[2])
                for (cx, row), f in (((x + 2, carry), 7 / 16), ((x, nxt), 3 / 16), ((x + 1, nxt), 5 / 16),
                                     ((x + 2, nxt), 1 / 16)):
                    t = row[cx]
                    t[0] += d[0] * f
                    t[1] += d[1] * f
                    t[2] += d[2] * f
            else:
                e = err(c)
                v = min(range(len(four)), key=lambda i: e[four[i]])
            if v:
                per = 8 // bits                             # pixels a byte
                bitmap[k * 8 + (y & 7)] |= v << (bits * (per - 1 - (x % per)))
        if dither:
            carry, nxt = nxt, [[0.0, 0.0, 0.0] for _ in range(W + 2)]
    over = sum(1 for cnt in counts if len([c for c in cnt if c != bg]) > nown)
    return bytes(bitmap), picks, bg, {"cells_over": over, "empty": empty}


# ---- self test ------------------------------------------------------------------------------------

def _selftest() -> int:
    from . import constants, palette
    pygame.init()
    palette.startup()                               # the colors (constants.C64 is empty until a palette is loaded)
    pal = [tuple(c) for c in constants.C64]
    assert len(set(pal)) == 16

    # a picture made to fit: each cell uses the background (0) plus three colors of its own
    surf = pygame.Surface((320, 200))
    want = {}
    for k in range(1000):
        cx, cy = k % 40, k // 40
        own = (1 + k % 15, 1 + (k + 5) % 15, 1 + (k + 10) % 15)
        want[k] = own
        for y in range(8):
            for x in range(4):
                v = (x + y) % 4
                c = pal[0] if v == 0 else pal[own[v - 1]]
                surf.fill(c, ((cx * 4 + x) * 2, cy * 8 + y, 2, 1))
    rows = fitted(surf, "fit")
    assert len(rows) == 200 and len(rows[0]) == 160 and None not in rows[0]
    bitmap, screen, colorram, bg, stats = convert(rows, pal, False)
    assert bg == 0 and stats["cells_over"] == 0
    for k in range(1000):
        cols = (bg, screen[k] >> 4, screen[k] & 15, colorram[k])
        for y in range(8):
            byte = bitmap[k * 8 + y]
            for x in range(4):
                v = (x + y) % 4
                got = cols[byte >> (6 - 2 * x) & 3]
                expect = 0 if v == 0 else want[k][v - 1]
                assert got == expect, (k, x, y, got, expect)

    # fitting: a square picture is centered with empty borders; stretch fills; crop covers
    sq = pygame.Surface((100, 100))
    sq.fill(pal[2])
    rows = fitted(sq, "fit")                        # 200 tall -> 200 shown wide = 100 fat pixels, centered
    assert rows[0][29] is None and rows[0][30] == pal[2] and rows[0][129] == pal[2] and rows[0][130] is None
    assert all(c == pal[2] for c in fitted(sq, "stretch")[100])
    assert all(c == pal[2] for c in fitted(sq, "crop")[0])
    wide = pygame.Surface((640, 100))
    wide.fill(pal[5])
    rows = fitted(wide, "fit")                      # 320 x 50 shown: rows 75-124
    assert rows[74][80] is None and rows[75][80] == pal[5] and rows[124][80] == pal[5] and rows[125][80] is None
    # transparency: empty, then the background
    see = pygame.Surface((320, 200), pygame.SRCALPHA)
    see.fill((0, 0, 0, 0))
    see.fill((*pal[7], 255), (0, 0, 160, 200))
    rows = fitted(see, "fit")
    assert rows[0][0] == pal[7] and rows[0][100] is None
    bitmap, screen, colorram, bg, stats = convert(rows, pal, False)
    assert bitmap[8 * 30] == 0 and stats["empty"] == 80 * 200
    # a gradient, dithered: every pixel is one of its cell's four colors (by construction), and it mixes
    grad = pygame.Surface((320, 200))
    for x in range(320):
        grad.fill((x * 255 // 319, 80, 255 - x * 255 // 319), (x, 0, 1, 200))
    rows = fitted(grad, "fit")
    plain = convert(rows, pal, False)
    dith = convert(rows, pal, True)
    assert len(dith[0]) == 8000 and len(dith[1]) == 1000 and len(dith[2]) == 1000
    assert dith[0] != plain[0]
    # the background: the most common color wins when most cells are mostly it
    bgpic = pygame.Surface((320, 200))
    bgpic.fill(pal[6])
    bgpic.fill(pal[1], (0, 0, 40, 40))
    assert convert(fitted(bgpic, "fit"), pal, False)[3] == 6
    assert load(Path("/nonexistent.png"))[0] is None
    # hi-res: each 8 x 8 cell the background (0) and a color of its own, in a pattern
    hp = pygame.Surface((320, 200))
    hp.fill(pal[0])
    for k in range(1000):
        cx, cy = k % 40, k // 40
        for y in range(8):
            for x in range(8):
                if (x * 3 + y) % 5 < 2:
                    hp.set_at((cx * 8 + x, cy * 8 + y), pal[1 + k % 15])
    rows = fitted(hp, "fit", hires=True)
    assert len(rows) == 200 and len(rows[0]) == 320
    bitmap, colors, bg, stats = convert_hires(rows, pal, False)
    assert bg == 0 and stats["cells_over"] == 0 and all(colors[k] == 1 + k % 15 for k in range(1000))
    for k in (0, 41, 999):
        cx, cy = k % 40, k // 40
        for y in range(8):
            for x in range(8):
                bit = bitmap[k * 8 + y] >> (7 - x) & 1
                assert bit == ((x * 3 + y) % 5 < 2), (k, x, y)
    rows = fitted(sq, "fit", hires=True)            # 200 x 200 centered in 320
    assert rows[0][59] is None and rows[0][60] == pal[2] and rows[0][259] == pal[2] and rows[0][260] is None
    assert len(convert_hires(fitted(grad, "fit", hires=True), pal, True)[0]) == 8000
    print("bitmap_import selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
