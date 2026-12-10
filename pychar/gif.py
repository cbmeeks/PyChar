"""Animated GIF writing (GIF89a, looping forever), with no library beyond pygame.

Frames are pygame surfaces of one size.  The colors of all frames go into one global color table (a C64 animation has
at most 16 colors, plus the hatching of missing frames), so a set may use up to 256 colors.  Each frame is scaled up
by an integer factor (square pixels: multicolor chars already show their fat pixels 2 wide) and LZW compressed.

GIF delays are in hundredths of a second.  The delays are rounded so the total time stays right (15 fps: 7, 7, 6, ...),
and kept at 2 or more: most viewers play anything shorter at 10, i.e. far slower.

Self test:  python3 -m pychar.gif --selftest
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import pygame

MIN_DELAY = 2           # hundredths of a second


def frame_delays(seconds: float, count: int) -> list[int]:
    """Delays in hundredths for count frames of `seconds` each, rounded so the running total stays exact."""
    out, total = [], 0
    for k in range(1, count + 1):
        d = max(MIN_DELAY, round(seconds * 100 * k) - total)
        out.append(d)
        total += d
    return out


def _lzw(indices: bytes, min_bits: int) -> bytes:
    """GIF LZW: the image's color indices as variable-width codes, packed LSB first."""
    clear, end = 1 << min_bits, (1 << min_bits) + 1
    out = bytearray()
    acc = nbits = 0

    def emit(code: int, width: int) -> None:
        nonlocal acc, nbits
        acc |= code << nbits
        nbits += width
        while nbits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            nbits -= 8

    def reset() -> tuple[dict, int, int]:
        return {bytes([i]): i for i in range(clear)}, end + 1, min_bits + 1

    table, nxt, width = reset()
    emit(clear, width)
    cur = b""
    for b in indices:
        ext = cur + bytes([b])
        if ext in table:
            cur = ext
            continue
        emit(table[cur], width)
        if nxt < 4096:
            table[ext] = nxt
            nxt += 1
            if nxt > (1 << width) and width < 12:
                width += 1
        else:                                   # the table is full: start over
            emit(clear, width)
            table, nxt, width = reset()
        cur = bytes([b])
    if cur:
        emit(table[cur], width)
    emit(end, width)
    if nbits:
        out.append(acc & 0xFF)
    return bytes(out)


def _blocks(data: bytes) -> bytes:
    return b"".join(bytes([len(data[i:i + 255])]) + data[i:i + 255] for i in range(0, len(data), 255)) + b"\0"


def write_gif(path: Path, frames: list[pygame.Surface], delays: list[int], scale: int = 1) -> None:
    """Write an animated GIF that loops forever.  Raises OSError / ValueError."""
    if not frames:
        raise ValueError("no frames")
    w, h = frames[0].get_size()
    colors: dict[bytes, int] = {}
    images = []
    for f in frames:
        if f.get_size() != (w, h):
            raise ValueError("the frames are not all the same size")
        rgb = pygame.image.tobytes(f, "RGB")
        idx = bytearray(w * h)
        for p in range(w * h):
            c = rgb[p * 3:p * 3 + 3]
            i = colors.get(c)
            if i is None:
                if len(colors) == 256:
                    raise ValueError("more than 256 colors")
                i = colors[c] = len(colors)
            idx[p] = i
        if scale > 1:                           # nearest neighbour: every pixel scale x scale
            rows = []
            for y in range(h):
                row = bytes(v for v in idx[y * w:(y + 1) * w] for _ in range(scale))
                rows.append(row * scale)
            idx = b"".join(rows)
        images.append(bytes(idx))
    sw, sh = w * scale, h * scale
    bits = max(1, (len(colors) - 1).bit_length())           # color table size: 2 ** bits entries
    table = b"".join(colors) + b"\0" * (3 * ((1 << bits) - len(colors)))
    min_bits = max(2, bits)
    out = bytearray(b"GIF89a")
    out += struct.pack("<HHBBB", sw, sh, 0x80 | ((bits - 1) << 4) | (bits - 1), 0, 0)
    out += table
    out += b"\x21\xff\x0bNETSCAPE2.0\x03\x01\x00\x00\x00"    # loop forever
    for img, d in zip(images, delays):
        out += b"\x21\xf9\x04" + struct.pack("<BHB", 0x04, max(0, min(65535, d)), 0) + b"\0"   # keep the frame
        out += b"\x2c" + struct.pack("<HHHHB", 0, 0, sw, sh, 0)
        out += bytes([min_bits]) + _blocks(_lzw(img, min_bits))
    out += b"\x3b"
    Path(path).write_bytes(bytes(out))


def safe_name(name: str) -> str:
    """A file name made from an animation's name (no folders, nothing the file systems refuse)."""
    bad = '<>:"/\\|?*'
    s = "".join("_" if ch in bad or ord(ch) < 32 else ch for ch in name).strip().strip(".")
    return s or "animation"


# ---- self test ------------------------------------------------------------------------------------

def _selftest() -> int:
    import tempfile
    assert frame_delays(1 / 15, 6) == [7, 6, 7, 7, 6, 7] and sum(frame_delays(1 / 15, 15)) == 100
    assert frame_delays(1 / 60, 3) == [2, 2, 2]
    assert safe_name('a/b:c?.') == "a_b_c_" and safe_name(" .. ") == "animation"
    pygame.init()
    a = pygame.Surface((5, 3))
    a.fill((0, 0, 0))
    a.set_at((1, 1), (255, 0, 0))
    b = pygame.Surface((5, 3))
    b.fill((0, 0, 255))
    noise = pygame.Surface((64, 64))                # enough codes to fill the LZW table
    import random
    rnd = random.Random(1)
    for y in range(64):
        for x in range(64):
            noise.set_at((x, y), [(0, 0, 0), (255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255)][rnd.randrange(5)])
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "t.gif"
        write_gif(p, [a, b], [7, 6], scale=3)
        assert p.read_bytes()[:6] == b"GIF89a"
        try:
            from PIL import Image                   # only to check the result; not needed to write GIFs
        except ImportError:
            print("gif selftest ok (Pillow not installed: the decode check was skipped)")
            return 0
        im = Image.open(p)
        assert im.size == (15, 9) and im.n_frames == 2 and im.info.get("loop") == 0
        assert im.convert("RGB").getpixel((4, 4)) == (255, 0, 0) and im.convert("RGB").getpixel((0, 0)) == (0, 0, 0)
        assert im.info["duration"] == 70
        im.seek(1)
        assert im.convert("RGB").getpixel((4, 4)) == (0, 0, 255) and im.info["duration"] == 60
        q = Path(td) / "n.gif"
        write_gif(q, [noise], [10], scale=2)
        im = Image.open(q).convert("RGB")
        assert all(im.getpixel((x * 2 + 1, y * 2)) == noise.get_at((x, y))[:3] for y in range(64) for x in range(64))
    print("gif selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
