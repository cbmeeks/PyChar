"""Remembered between runs: the last folder a project was opened / saved in, the last folder imported from, and
settings such as the default palette (double-click in the palette list).  Kept in history.json next to the app (never in a project file).

Self test:  python3 -m pychar.history --selftest
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from .constants import REPO

HISTORY_FILE = REPO / "history.json"


class History:
    KEYS = ("project_dir", "import_dir")

    def __init__(self, path: Path = HISTORY_FILE):
        self.path = Path(path)
        self.data: dict[str, str] = {}
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                self.data = {k: v for k, v in d.items() if isinstance(v, str)}
        except (OSError, ValueError):
            pass                                            # no history yet, or unreadable: start empty

    def folder(self, key: str, default: Path) -> Path:
        """The remembered folder, if it still exists; otherwise default."""
        p = self.data.get(key)
        return Path(p) if p and Path(p).is_dir() else Path(default)

    def remember(self, key: str, folder: Path) -> None:
        folder = str(Path(folder).resolve())
        if self.data.get(key) == folder:
            return
        self.data[key] = folder
        self.write()

    def value(self, key: str, default: str = "") -> str:
        return self.data.get(key, default)

    def put(self, key: str, value: str) -> None:
        if self.data.get(key) == value:
            return
        self.data[key] = value
        self.write()

    def write(self) -> None:
        """Best effort: a history that can't be written never gets in the way of editing."""
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(prefix=".history.", suffix=".tmp", dir=self.path.parent)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
                f.write("\n")
            os.replace(tmp, self.path)
            tmp = None
        except OSError:
            pass
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass


def _selftest() -> int:
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        h = History(td / "history.json")
        assert h.folder("project_dir", td) == td
        (td / "a").mkdir()
        h.remember("project_dir", td / "a")
        h.remember("import_dir", td)
        h2 = History(td / "history.json")
        assert h2.folder("project_dir", Path("/")) == td / "a" and h2.folder("import_dir", Path("/")) == td
        h2.put("default_palette", "Lemon64")
        assert History(td / "history.json").value("default_palette") == "Lemon64"
        assert History(td / "history.json").value("nope", "x") == "x"
        (td / "a").rmdir()
        assert h2.folder("project_dir", Path("/x")) == Path("/x")          # gone: the default
        (td / "history.json").write_text("not json")
        assert History(td / "history.json").data == {}
        assert not [p for p in td.iterdir() if p.name.endswith(".tmp")]
    print("history selftest ok")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    print(__doc__)
