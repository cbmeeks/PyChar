"""Install (or remove) PyChar's desktop launcher for this user: the menu / app grid entry (GNOME's Activities on
Fedora) and its icon.  Nothing outside ~/.local/share is touched, and no root is needed.

  python3 -m pychar.install_desktop              install (again: it overwrites its own files)
  python3 -m pychar.install_desktop --uninstall  remove them

Writes:
  ~/.local/share/applications/pychar.desktop            Exec = this checkout's pychar.sh (run it again after moving
                                                        the folder); StartupWMClass=PyChar matches the window (see
                                                        pychar/__init__.py), so the dock shows the icon for it
  ~/.local/share/icons/hicolor/<n>x<n>/apps/pychar.png  the icon (appicon.py) at 16 - 256 pixels
then refreshes the desktop and icon caches when their tools are installed.  (No .pychar file type yet: PyChar can't
open project files until a later version.)
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from .constants import REPO

SIZES = (16, 24, 32, 48, 64, 128, 256)
DATA = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
DESKTOP = DATA / "applications" / "pychar.desktop"
ICONS = DATA / "icons" / "hicolor"


def desktop_entry(launcher: Path) -> str:
    exe = str(launcher).replace("\\", "\\\\").replace('"', '\\"')
    return f"""[Desktop Entry]
Type=Application
Name=PyChar
GenericName=C64 Character Editor
Comment=Draw Commodore 64 character sets and tiles
Exec="{exe}"
Icon=pychar
Terminal=false
Categories=Graphics;2DGraphics;RasterGraphics;
Keywords=c64;commodore;charset;character;font;tile;pixel;charpad;
StartupWMClass=PyChar
"""


def refresh() -> None:
    for cmd in (["update-desktop-database", "-q", str(DESKTOP.parent)],
                ["gtk-update-icon-cache", "-q", "-f", "-t", str(ICONS)]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def install() -> int:
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")     # only drawing the icon: no window
    import pygame
    from .appicon import make_icon
    launcher = REPO / "pychar.sh"
    if not launcher.is_file():
        print(f"pychar.sh not found in {REPO}", file=sys.stderr)
        return 1
    if not os.access(launcher, os.X_OK):
        launcher.chmod(launcher.stat().st_mode | 0o111)
    pygame.init()
    big = make_icon(256)
    for n in SIZES:
        path = ICONS / f"{n}x{n}" / "apps" / "pychar.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(big if n == 256 else pygame.transform.smoothscale(big, (n, n)), str(path))
    DESKTOP.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP.write_text(desktop_entry(launcher))
    refresh()
    print(f"Installed {DESKTOP}\n  runs {launcher}\n  icon in {ICONS}/<size>/apps/pychar.png\n"
          f"PyChar is in the app grid / menu now (log out and in if it isn't yet).")
    return 0


def uninstall() -> int:
    gone = [p for p in [DESKTOP] + [ICONS / f"{n}x{n}" / "apps" / "pychar.png" for n in SIZES] if p.exists()]
    for p in gone:
        p.unlink()
    refresh()
    print(f"Removed {len(gone)} files" if gone else "Nothing to remove")
    return 0


if __name__ == "__main__":
    sys.exit(uninstall() if "--uninstall" in sys.argv else install())
