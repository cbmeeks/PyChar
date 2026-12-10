"""C64 palettes: VICE's internal (computed) palette, VICE .vpl files, and switching between them.

Self test:  python3 -m pychar.palette --selftest
"""
from __future__ import annotations

import math
import os
import shutil
import sys
from pathlib import Path

from . import constants
from .constants import COLOR_NAMES, METROID_VPL, RGB, VICERC

INTERNAL_LABEL = "VICE internal (NTSC)"


# ---- VICE's internal palette ---------------------------------------------------------------------
#
# A port of what x64sc does with VICIIExternalPalette=0 on an NTSC 6567 (VICIIModel=3), VICE 3.10 sources:
#   src/viciisc/vicii-color.c   TOBIAS_COLORS + SEPERATE_ODD_EVEN_COLORS are defined, so the 6567 uses
#                               vicii_palette_6569r5 and video_cbm_palette_to_ycbcr takes its *_even table
#   src/video/video-color.c     video_convert_cbm_to_ycbcr (NTSC branch: I/Q, angle - 100/3 degrees),
#                               video_calc_palette + video_convert_renderer_to_rgb_gamma (SONY YIQ matrix)
#   src/video/video-resources.c VICII factory values: saturation 1250, contrast 1250, brightness/gamma/tint 1000

# luminance, angle, saturation, direction  (vicii_colors_6569r5_even)
_6569R5_EVEN = [
    (0.000 * 256.0,   0.00,          0.000 * 256.0, 0),     # Black
    (1.000 * 256.0,   0.00,          0.000 * 256.0, 0),     # White
    (0.306 * 256.0,  89.00,          0.202 * 256.0, 1),     # Red
    (0.639 * 256.0, 269.25 - 180.0,  0.191 * 256.0, -1),    # Cyan
    (0.363 * 256.0,  48.50 - 180.0,  0.226 * 256.0, -1),    # Purple
    (0.500 * 256.0, 235.45,          0.222 * 256.0, 1),     # Green
    (0.237 * 256.0, -12.40 - 360.0,  0.234 * 256.0, 1),     # Blue
    (0.763 * 256.0, 168.60 - 180.0,  0.231 * 256.0, -1),    # Yellow
    (0.363 * 256.0, 122.00 - 180.0,  0.213 * 256.0, -1),    # Orange
    (0.237 * 256.0, 140.00,          0.226 * 256.0, 1),     # Brown
    (0.500 * 256.0,  89.00,          0.202 * 256.0, 1),     # Light Red
    (0.306 * 256.0,   0.00,          0.000 * 256.0, 0),     # Dark Grey
    (0.461 * 256.0,   0.00,          0.000 * 256.0, 0),     # Medium Grey
    (0.763 * 256.0, 235.45 - 360.0,  0.222 * 256.0, 1),     # Light Green
    (0.461 * 256.0, -12.40 - 360.0,  0.234 * 256.0, 1),     # Light Blue
    (0.639 * 256.0,   0.00,          0.000 * 256.0, 0),     # Light Grey
]
_INT_SAT_ADJ = 1.75


def _clamp(v: float) -> int:
    return max(0, min(255, int(v + 0.5)))           # C: RMINMAX((int)(v + 0.5f), 0, 255)


def vice_internal_ntsc(saturation: int = 1250, contrast: int = 1250, brightness: int = 1000,
                       gamma: int = 1000, tint: int = 1000, phase: float = 0.0) -> list[RGB]:
    """The 16 colors VICE computes for an NTSC VIC-II with the given video settings (VICE resource units)."""
    sat = saturation / 1000.0
    bri = (brightness - 1000) * (128.0 / 1000.0)
    con = contrast / 1000.0
    gam = gamma / 1000.0
    tin = tint / (2000.0 / 50.0) - 25.0
    factor = 255.0 ** (1.0 - gam)

    def gamma_fn(v: float) -> float:                # video_gamma
        v = (v + bri) * con
        return 0.0 if v <= 0.0 else max(0.0, factor * v ** gam)

    out: list[RGB] = []
    for lum, angle, satur, direction in _6569R5_EVEN:
        base = satur / _INT_SAT_ADJ
        a = math.radians(angle + phase - 100.0 / 3.0)
        y, i, q = lum, base * math.sin(a), base * math.cos(a)
        if direction == 0:
            i = q = 0.0
        elif direction < 0:
            i, q = -i, -q
        q += tin
        i, q = i * sat, q * sat
        rgb = (_clamp(y + 1.630 * i + 0.317 * q),       # SONY matrix
               _clamp(y - 0.378 * i - 0.466 * q),
               _clamp(y - 1.089 * i + 1.677 * q))
        out.append(tuple(min(255, int(gamma_fn(c) + 0.5)) for c in rgb))
    return out


# ---- .vpl files -----------------------------------------------------------------------------------

def read_vpl(path: Path) -> list[RGB]:
    """The 16 colors of a VICE .vpl file: lines of hex 'RR GG BB [dither]', # comments and blank lines skipped."""
    out: list[RGB] = []
    for n, line in enumerate(Path(path).read_text(errors="replace").splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) not in (3, 4):
            raise ValueError(f"{path}: line {n}: expected 'RR GG BB [dither]'")
        try:
            r, g, b = (int(x, 16) for x in parts[:3])
        except ValueError:
            raise ValueError(f"{path}: line {n}: not a hex number") from None
        if not all(0 <= v <= 255 for v in (r, g, b)):
            raise ValueError(f"{path}: line {n}: a value is over FF")
        out.append((r, g, b))
    if len(out) != 16:
        raise ValueError(f"{path}: {len(out)} colors, a VIC-II palette has 16")
    return out


def vpl_name(path: Path) -> str:
    """The '# NAME:' line of a .vpl, or its file name."""
    try:
        for line in Path(path).read_text(errors="replace").splitlines():
            s = line.lstrip("#").strip()
            if s.upper().startswith("NAME:") and s[5:].strip():
                return s[5:].strip()
    except OSError:
        pass
    return Path(path).stem


def write_vpl(path: Path, colors: list[RGB], name: str) -> None:
    lines = ["#", "# VICE Palette file", "#", "# Syntax:", "# Red Green Blue", "#",
             "# TYPE:VICII", f"# NAME:{name}", ""]
    for nm, (r, g, b) in zip(COLOR_NAMES, colors):
        lines += [f"# {nm}", f"{r:02X} {g:02X} {b:02X}"]
    Path(path).write_text("\n".join(lines) + "\n")


def vice_dirs() -> list[Path]:
    """VICE's C64 data folders that exist (where its own .vpl files are)."""
    cands = []
    exe = shutil.which(os.environ.get("VICE", "x64sc"))
    if exe:
        cands.append(Path(exe).resolve().parent.parent / "share" / "vice" / "C64")
    cands += [Path("/usr/local/share/vice/C64"), Path("/usr/share/vice/C64")]
    out: list[Path] = []
    for d in cands:
        if d.is_dir() and d.resolve() not in [x.resolve() for x in out]:
            out.append(d)
    return out


def vicerc_palette() -> Path | None:
    """The external palette file in VICE's settings (VICIIPaletteFile), when it names an existing file."""
    try:
        for line in VICERC.read_text(errors="replace").splitlines():
            if line.startswith("VICIIPaletteFile="):
                val = line.split("=", 1)[1].strip().strip('"')
                p = Path(val)
                if p.is_file():
                    return p
                for d in vice_dirs():                   # a bare name like "pepto-pal"
                    for cand in (d / val, d / f"{val}.vpl"):
                        if cand.is_file():
                            return cand
    except OSError:
        pass
    return None


def palette_sources() -> list[tuple[str, Path | None]]:
    """(label, file or None for the internal palette): internal first, then metroid.vpl, the vicerc palette, VICE's."""
    out: list[tuple[str, Path | None]] = [(INTERNAL_LABEL, None)]
    seen: set[Path] = set()

    def add(label: str, f: Path) -> None:
        if f.is_file() and f.resolve() not in seen:
            seen.add(f.resolve())
            out.append((label, f))

    add("metroid", METROID_VPL)
    rc = vicerc_palette()
    if rc is not None:
        add(f"vicerc: {rc.stem}", rc)
    for d in vice_dirs():
        for f in sorted(d.glob("*.vpl")):
            add(vpl_name(f), f)
    return out


def load_source(path: Path | None) -> list[RGB]:
    return vice_internal_ntsc() if path is None else read_vpl(path)


def apply(colors: list[RGB]) -> None:
    """Make everything draw with these colors: constants.C64 is changed in place (the modules hold that list).
    The caller clears what was already rendered (App.palette_changed)."""
    constants.C64[:] = [tuple(c) for c in colors]


def startup() -> None:
    apply(vice_internal_ntsc())


# ---- self test ------------------------------------------------------------------------------------

def _selftest() -> int:
    import tempfile
    pal = vice_internal_ntsc()
    assert len(pal) == 16 and pal[0] == (0, 0, 0) and pal[1] == (255, 255, 255), pal[:2]
    for i, c in enumerate(pal):
        print(f"  {i:2d} {COLOR_NAMES[i]:12s} {c[0]:02X} {c[1]:02X} {c[2]:02X}")
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "t.vpl"
        write_vpl(f, pal, "Test")
        assert read_vpl(f) == pal and vpl_name(f) == "Test"
    srcs = palette_sources()
    for label, f in srcs[1:]:
        read_vpl(f)                                     # every listed file parses
    print(f"palette selftest ok: {len(srcs)} sources")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
