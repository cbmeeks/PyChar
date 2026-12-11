from __future__ import annotations

from pathlib import Path


PKG_DIR = Path(__file__).resolve().parent           # pychar/pychar
REPO = PKG_DIR.parent                               # the project root, whatever the working directory is
METROID_VPL = Path("/data/gdrive/Projects/gaming/c64/MetroidLegacy/ultimate/metroid.vpl")
VICERC = Path.home() / ".config" / "vice" / "vicerc"

RGB = tuple[int, int, int]

# C64 is the palette everything draws with.  palette.apply() replaces its contents in place, so modules import it by
# name and see the change.  It starts as VICE's internal NTSC palette (palette.startup() fills it in).
C64: list[RGB] = [(0, 0, 0)] * 16
COLOR_NAMES = ["Black", "White", "Red", "Cyan", "Purple", "Green", "Blue", "Yellow",
               "Orange", "Brown", "Light Red", "Dark Grey", "Grey", "Light Green", "Light Blue", "Light Grey"]

# Char geometry (VIC-II text modes): 8 x 8 pixels, 1 byte per row, 8 bytes a char
CHAR_W, CHAR_H = 8, 8
CHAR_BYTES = 8
DEFAULT_CHARS = 256
MAX_CHARS = 256              # the most one char set can hold (the VIC-II shows 256 at once)
MAX_TILES = 256
DEFAULT_COLOR = 1            # the char color (color RAM): white, hi-res
DEFAULT_BG = 0               # background ($D021): black
DEFAULT_MC1 = 5              # $D022: green
DEFAULT_MC2 = 8              # $D023: orange
UNDO_LEVELS = 200
DEFAULT_MAP = (20, 12)       # the Tile Map Editor's map, in tiles (W x H)
DEFAULT_SCREEN = (40, 25)    # the Screen Editor's screen, in chars (W x H)
MAX_SCREEN_SIDE = 1024       # a screen / tile map is 1-1024 cells each way...
MAX_SCREEN_CELLS = 65536     # ...and at most 64 KB of cells (all the RAM a C64 has)

# UI theme (the World Builder's, as PySprite)
UI_BG = (28, 28, 34)
PANEL = (40, 40, 50)
BAR = (24, 24, 30)
TEXT = (225, 225, 230)
DIM = (130, 130, 145)
ACCENT = (90, 160, 255)
GRID_LINE = (70, 70, 86)
ATTR_GREEN = (90, 235, 90)       # the Map Editor's attribute digits
BTN = (62, 62, 80)
BTN_HOT = (84, 84, 110)
BTN_OFF = (44, 44, 54)
WARN = (255, 170, 80)
ALERT = (255, 105, 105)      # a status message about something that was not done (MC pen on a hi-res char)
