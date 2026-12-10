"""Native file dialogs for Open / Save As / choosing a folder, run as a separate program so they never touch the SDL window.

Backends, first one that exists wins: zenity (GTK), kdialog (KDE), tkinter (in a child Python).
PYCHAR_DIALOG=zenity|kdialog|tk|prompt forces one ("prompt" = no dialog: the editor's own text box).
Each call blocks until the dialog closes: the App runs it on a worker thread.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# filters: [(name, "*.a *.b"), ...]
PROJECT_FILTERS = [("PyChar projects (*.pychar)", "*.pychar"), ("All files", "*")]
IMPORT_FILTERS = [("SpritePad files (*.spd *.spr)", "*.spd *.SPD *.spr *.SPR"),
                  ("PyChar JSON, old (*.json)", "*.json"), ("All files", "*")]
IMAGE_FILTERS = [("Images (*.png *.jpg *.jpeg *.gif *.bmp *.tga *.webp)",
                  "*.png *.PNG *.jpg *.JPG *.jpeg *.JPEG *.gif *.GIF *.bmp *.BMP *.tga *.TGA *.webp *.WEBP"),
                 ("All files", "*")]
BIN_FILTERS = [("C64 binary files (*.bin)", "*.bin *.BIN"), ("All files", "*")]
GIF_FILTERS = [("GIF images (*.gif)", "*.gif *.GIF"), ("All files", "*")]

_TK = r"""
import sys, tkinter
from tkinter import filedialog
mode, title, start = sys.argv[1:4]
root = tkinter.Tk(); root.withdraw()
types = [(n, g.split()) for n, g in __import__("json").loads(sys.argv[4])]
if mode == "dir":
    p = filedialog.askdirectory(title=title, initialdir=start, mustexist=True)
elif mode == "save":
    p = filedialog.asksaveasfilename(title=title, initialdir=str(__import__("pathlib").Path(start).parent),
                                     initialfile=__import__("pathlib").Path(start).name, filetypes=types)
else:
    p = filedialog.askopenfilename(title=title, initialdir=start, filetypes=types)
print(p or "")
"""


class DialogUnavailable(Exception):
    pass


def backend() -> str:
    forced = os.environ.get("PYCHAR_DIALOG", "").strip().lower()
    if forced:
        if forced == "prompt":
            raise DialogUnavailable("PYCHAR_DIALOG=prompt")
        return forced
    for name in ("zenity", "kdialog"):
        if shutil.which(name):
            return name
    try:
        import tkinter  # noqa: F401
        return "tk"
    except ImportError:
        raise DialogUnavailable("no zenity, kdialog or tkinter") from None


def _command(kind: str, save: bool, title: str, start: Path, filters: list[tuple[str, str]],
             folder: bool = False) -> list[str]:
    if folder:
        if kind == "zenity":
            return ["zenity", "--file-selection", "--directory", f"--title={title}",
                    f"--filename={str(start).rstrip(os.sep) + os.sep}"]
        if kind == "kdialog":
            return ["kdialog", "--title", title, "--getexistingdirectory", str(start)]
        if kind == "tk":
            return [sys.executable, "-I", "-c", _TK, "dir", title, str(start), "[]"]
        raise DialogUnavailable(f"unknown dialog '{kind}'")
    if kind == "zenity":
        name = str(start) if save else str(start).rstrip(os.sep) + os.sep   # a trailing / opens the folder
        return ["zenity", "--file-selection", f"--title={title}", f"--filename={name}"] + (["--save"] if save else []) \
            + [f"--file-filter={n} | {g}" for n, g in filters]
    if kind == "kdialog":
        return ["kdialog", "--title", title, "--getsavefilename" if save else "--getopenfilename", str(start),
                "\n".join(f"{g}|{n}" for n, g in filters)]
    if kind == "tk":
        return [sys.executable, "-I", "-c", _TK, "save" if save else "open", title, str(start), json.dumps(filters)]
    raise DialogUnavailable(f"unknown dialog '{kind}'")


def _run(save: bool, title: str, start: Path, filters: list[tuple[str, str]], folder: bool = False) -> Path | None:
    kind = backend()
    try:
        res = subprocess.run(_command(kind, save, title, start, filters, folder), capture_output=True, text=True)
    except OSError as e:
        raise DialogUnavailable(f"{kind}: {e}") from None
    out = res.stdout.strip().splitlines()
    if res.returncode == 1 or not out or not out[-1].strip():
        return None                                             # cancelled
    if res.returncode != 0:
        raise DialogUnavailable(f"{kind} failed: {res.stderr.strip()[:200]}")
    return Path(out[-1].strip())


def ask_open(title: str, start_dir: Path, filters=PROJECT_FILTERS) -> Path | None:
    return _run(False, title, start_dir, filters)


def ask_save(title: str, start_path: Path, filters=PROJECT_FILTERS) -> Path | None:
    """The chosen path as typed: the caller adds the extension it needs."""
    return _run(True, title, start_path, filters)


def ask_folder(title: str, start_dir: Path) -> Path | None:
    return _run(False, title, start_dir, [], folder=True)
