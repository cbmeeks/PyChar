from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

if TYPE_CHECKING:
    from ..app import App


class Panel:
    """One region of the window.  App sets rect every frame before draw(); input arrives in screen coordinates.
    click() goes to the panel under the mouse; motion() and release() go to the panel the press started in while a
    button is held (so a stroke that leaves the panel still ends properly), otherwise to the panel under the mouse."""
    hint = ""

    def __init__(self, app: App):
        self.app = app
        self.rect = pygame.Rect(0, 0, 0, 0)

    def draw(self) -> None: ...
    def click(self, pos, button: int) -> None: ...
    def motion(self, e) -> None: ...
    def release(self, pos, button: int) -> None: ...
    def wheel(self, pos, d: int) -> None: ...
    def key(self, e) -> bool:                   # True when the key was used
        return False
    def escape(self) -> None: ...
    def set_changed(self) -> None: ...          # a new char set was loaded / created
