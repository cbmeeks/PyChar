"""PyChar: a Commodore 64 character set and tile editor."""
import os

# The window's class / app id: the name the desktop's app switcher shows (GNOME, KDE; X11 and Wayland).  Set before
# pygame is imported: "import pygame" sets SDL_VIDEO_X11_WMCLASS to the script's file name when it isn't set yet
# ("__main__.py" with python3 -m pychar), and SDL uses it as the app id.  A value already in the environment wins.
for _var in ("SDL_VIDEO_X11_WMCLASS", "SDL_VIDEO_WAYLAND_WMCLASS", "SDL_APP_ID", "SDL_APP_NAME"):
    os.environ.setdefault(_var, "PyChar")
del _var
