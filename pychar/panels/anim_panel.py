"""The Anim Set workspace: it takes the editor's place below the toolbar.

Two tabs, Char Animations and Tile Animations, work the same way: an animation is a named chain of frames (chars,
or tiles), built by picking chars / a tile in the right panel and pressing Add Frame.  The tab follows the right
panel's tab (Char Set / Tile Set) and the other way round.

The command bar over both tabs plays the selected animation: Play, Pause (holds the frame shown), Stop (back to the
first frame); the clock (NTSC 60 / PAL 50 fps), the timer (a delay of 0-99 that slows the clock, see
model.frame_seconds) and Ping-Pong (forwards, then backwards).  Those are one setting for the whole project, saved
with it (changing them is not an undo step).  Adding / removing frames and new / renamed / deleted animations are.

The preview is zoomed with the wheel from 1:1 up to the largest size that fits (where it stays until zoomed out).

Export... writes the selected animation as an animated GIF (file chooser, named after the animation); Export All...
writes every animation with frames into a chosen folder, one GIF each, named after the animations.  GIFs are
EXPORT_SCALE times the C64's size, play at the clock / timer's speed and include the way back with Ping-Pong on.
"""
from __future__ import annotations

import os
from pathlib import Path

import pygame

from .. import constants, filedialog
from ..gif import frame_delays, safe_name, write_gif
from ..constants import ACCENT, BAR, BTN, BTN_HOT, DIM, GRID_LINE, PANEL, CHAR_H, CHAR_W, TEXT, UI_BG, WARN
from ..icons import icon
from ..model import CLOCKS, MAX_DELAY, Animation, frame_seconds, play_order
from ..widgets import Button
from .base import Panel

KIND_VIEW = {"char": "chars", "tile": "tiles"}      # animation kind -> the right panel's tab
EXPORT_SCALE = 4                                        # GIF pixels per C64 (hi-res) pixel


class AnimPanel(Panel):
    TAB_H = 36
    BAR_H = 40                  # the command bar
    LIST_W = 240                # the animation list on the left
    STRIP_H = 104               # the frame strip at the bottom
    THUMB_H = 48                # a frame in the strip
    TABS = (("Char Animations", "char"), ("Tile Animations", "tile"))

    def __init__(self, app):
        super().__init__(app)
        self.tabs = [Button(label, kind) for label, kind in self.TABS]
        self.transport = [Button("Play", "play"), Button("Pause", "pause"), Button("Stop", "stop")]
        self.clock_buttons = [Button("NTSC 60", "ntsc"), Button("PAL 50", "pal")]
        self.timer_buttons = [Button("-", "dec"), Button("", "timer"), Button("+", "inc")]
        self.pingpong_button = Button("Ping-Pong", "pingpong")
        self.export_buttons = [Button("Export...", "export"), Button("Export All...", "export_all")]
        self.list_buttons = [Button("New", "new"), Button("Rename", "rename"), Button("Delete", "delete")]
        self.frame_buttons = [Button("Add Frame", "add"), Button("Remove Frame", "remove")]
        self.separators: list[tuple[int, int]] = []
        self.chosen = {"char": None, "tile": None}    # the selected animation per tab (an index in set.anims)
        self.list_scroll = 0
        self.list_hits: list = []
        self.strip_scroll = 0
        self.strip = pygame.Rect(0, 0, 0, 0)
        self.strip_hits: list[tuple[pygame.Rect, int]] = []
        self.preview = pygame.Rect(0, 0, 0, 0)
        self.timer_rect = pygame.Rect(0, 0, 0, 0)       # the timer's buttons and value: the wheel changes it there
        self.zoom, self.at_max, self.max_zoom = 1, True, 1
        self.playing = False
        self.paused = False         # stopped part way (Pause), not by Stop
        self.frame = 0              # the frame shown (a position in the animation's frames)
        self.pick: int | None = None    # the frame selected for Add (after it) / Remove
        self.step = 1               # ping-pong direction
        self.acc = 0.0              # seconds since the frame shown came up
        self.last_tick = 0
        self.kind_seen = "char"

    # ---- state ----

    @property
    def kind(self) -> str:
        return "tile" if self.app.view == "tiles" else "char"

    def kind_list(self, kind: str | None = None) -> list[int]:
        """The indexes in set.anims of the animations of this kind (the current tab's by default)."""
        kind = kind or self.kind
        return [i for i, a in enumerate(self.app.set.anims) if a.kind == kind]

    @property
    def anim(self) -> Animation | None:
        i = self.chosen[self.kind]
        return self.app.set.anims[i] if i is not None else None

    def sync(self) -> None:
        """Keep the choices valid after undo / redo, a new project, or a tab switched from the right panel."""
        for kind in self.chosen:
            ids = self.kind_list(kind)
            if self.chosen[kind] not in ids:
                self.chosen[kind] = ids[0] if ids else None
        if self.kind != self.kind_seen:
            self.kind_seen = self.kind
            self.stop(quiet=True)
        a = self.anim
        n = len(a.frames) if a else 0
        if self.frame >= n:
            self.frame = max(0, n - 1)
        if self.pick is not None and self.pick >= n:
            self.pick = n - 1 if n else None
        if n == 0:
            self.playing = False

    def choose(self, i: int | None) -> None:
        self.chosen[self.kind] = i
        self.pick = None
        self.strip_scroll = 0
        self.stop(quiet=True)

    # ---- playback ----

    def play(self) -> None:
        a = self.anim
        if a is None or not a.frames:
            self.app.status = "Nothing to play: " + ("add some frames first" if a else "make an animation (New)")
            return
        if not self.playing:
            self.playing, self.paused = True, False
            self.acc = 0.0
            self.last_tick = pygame.time.get_ticks()
        self.app.status = f"Playing {a.name}"

    def pause(self) -> None:
        if self.playing:
            self.playing, self.paused = False, True
            self.app.status = f"Paused at frame {self.frame + 1}"

    def stop(self, quiet: bool = False) -> None:
        self.playing = self.paused = False
        self.frame, self.step, self.acc = 0, 1, 0.0
        if not quiet:
            self.app.status = "Stopped"

    def advance(self) -> None:
        """Move the frame shown on by however many frames the time since the last call is worth."""
        if not self.playing:
            return
        now = pygame.time.get_ticks()
        self.acc += (now - self.last_tick) / 1000
        self.last_tick = now
        ss = self.app.set
        dur = frame_seconds(ss.clock, ss.delay)
        n = len(self.anim.frames)
        if self.acc > dur * 4:                      # a long stall (a dialog): don't race to catch up
            self.acc = dur
        while self.acc >= dur:
            self.acc -= dur
            if n < 2:
                self.frame = 0
            elif ss.pingpong:
                if not 0 <= self.frame + self.step < n:
                    self.step = -self.step
                self.frame += self.step
            else:
                self.frame = (self.frame + 1) % n

    # ---- settings (the whole project's, not undone) ----

    def settings_changed(self) -> None:
        self.app.dirty = True
        self.acc = 0.0

    def set_clock(self, clock: str) -> None:
        if self.app.set.clock != clock:
            self.app.set.clock = clock
            self.settings_changed()
        self.app.status = f"{clock.upper()} clock: {self.fps_text()}"

    def set_delay(self, delay: int) -> None:
        delay = max(0, min(MAX_DELAY, delay))
        if self.app.set.delay != delay:
            self.app.set.delay = delay
            self.settings_changed()
        self.app.status = f"Timer {delay}: {self.fps_text()}"

    def fps_text(self) -> str:
        return f"{1 / frame_seconds(self.app.set.clock, self.app.set.delay):.1f} fps"

    def toggle_pingpong(self) -> None:
        self.app.set.pingpong = not self.app.set.pingpong
        self.settings_changed()
        self.step = 1 if not self.app.set.pingpong else self.step
        self.app.status = f"Ping-Pong {'on: forwards, then backwards' if self.app.set.pingpong else 'off'}"

    def ask_delay(self) -> None:
        def ok(text: str) -> str | None:
            if not text.isdigit() or not 0 <= int(text) <= MAX_DELAY:
                return f"A number from 0 to {MAX_DELAY}"
            self.set_delay(int(text))
            return None
        self.app.prompt(f"Timer: 0 = full speed ({CLOCKS[self.app.set.clock]} fps) to {MAX_DELAY} (slowest)",
                        str(self.app.set.delay), ok, select_all=True)

    # ---- animations and frames (undoable) ----

    def ask_name(self, title: str, start: str, on_name, keep: int | None = None) -> None:
        def ok(text: str) -> str | None:
            if not text:
                return "Enter a name"
            if any(a.name == text for i, a in enumerate(self.app.set.anims) if a.kind == self.kind and i != keep):
                return f"There is already a {self.kind} animation called {text}"
            on_name(text)
            return None
        self.app.prompt(title, start, ok, select_all=True)

    def new_anim(self) -> None:
        kind = self.kind
        names = {a.name for a in self.app.set.anims if a.kind == kind}
        n = 1
        while f"{kind.capitalize()} animation {n}" in names:
            n += 1

        def make(name: str) -> None:
            self.app.set.anims.append(Animation(name, kind))
            self.choose(len(self.app.set.anims) - 1)
            self.app.mark()
            self.app.status = (f"New animation {name}: pick {'chars' if kind == 'char' else 'a tile'} in the "
                               f"right panel, then Add Frame")
        self.ask_name(f"New {kind} animation", f"{kind.capitalize()} animation {n}", make)

    def rename_anim(self) -> None:
        a, i = self.anim, self.chosen[self.kind]
        if a is None:
            return

        def rename(name: str) -> None:
            old, a.name = a.name, name
            self.app.mark()
            self.app.status = f"Renamed {old} to {name}"
        self.ask_name(f"Rename {a.name}", a.name, rename, keep=i)

    def delete_anim(self) -> None:
        a, i = self.anim, self.chosen[self.kind]
        if a is None:
            return

        def delete() -> None:
            self.app.set.remap_anim_links(i)
            del self.app.set.anims[i]
            self.app.map_anim = {k: (None if v is None or v == i else v - (v > i)) for k, v in self.app.map_anim.items()}
            self.chosen = {k: (c if c is None or c < i else c - 1 if c > i else None) for k, c in self.chosen.items()}
            self.choose(None)
            self.sync()
            self.app.mark()
            self.app.status = f"Deleted animation {a.name} (Ctrl+Z undoes)"
        note = ("  Map Editor cells painted with it keep its first frame." if self.app.set.anim_used(i) else "")
        self.app.confirm([f"Delete the animation {a.name} ({len(a.frames)} frames)?  The chars stay as they are."
                          + note], delete)

    def add_frames(self) -> None:
        a = self.anim
        if a is None:
            self.app.status = "Make an animation first (New)"
            return
        app = self.app
        if a.kind == "tile" and not app.set.tiles:
            app.status = "No tiles yet: Add in the Tile Set panel creates one"
            return
        new = sorted(app.selected) if a.kind == "char" else [app.tile]
        at = len(a.frames) if self.pick is None else self.pick + 1
        a.frames[at:at] = new
        self.pick = at + len(new) - 1
        if not self.playing:
            self.frame = self.pick
        self.scroll_to(self.pick)
        app.mark()
        what = "tile" if a.kind == "tile" else "char"
        added = (f"Added {what}{'s' * (len(new) > 1)} {', '.join(map(str, new))} as frame"
                 + (f"s {at + 1}-{at + len(new)}" if len(new) > 1 else f" {at + 1}") + f" of {a.name}")
        # move on to the next char / tile, so pressing Add Frame again adds it
        nxt = max(new) + 1
        if a.kind == "tile" and nxt < len(app.set.tiles):
            app.set_tile(nxt)
            app.char_panel.tiles.show(nxt)
            added += f"  (next: tile {nxt})"
        elif a.kind == "char" and nxt < len(app.set.chars):
            app.select(nxt)
            app.char_panel.show(nxt)
            added += f"  (next: char {nxt})"
        else:
            added += f"  (the last {what}: nothing after it)"
        app.status = added

    def remove_frame(self) -> None:
        a = self.anim
        if a is None or not a.frames:
            return
        k = self.pick if self.pick is not None else len(a.frames) - 1
        del a.frames[k]
        self.pick = min(k, len(a.frames) - 1) if a.frames else None
        if self.frame >= len(a.frames):
            self.frame = max(0, len(a.frames) - 1)
        if not a.frames:
            self.stop(quiet=True)
        self.app.mark()
        self.app.status = f"Removed frame {k + 1} of {a.name} (Ctrl+Z undoes)"

    # ---- GIF export ----

    @property
    def export_dir(self) -> Path:
        return self.app.history.folder("export_dir", self.app.last_dir)

    def sequence(self, a: Animation) -> list[int]:
        """The frames in the order they play once round: with Ping-Pong, there and back (the ends once each)."""
        return play_order(a, self.app.set.pingpong)

    def write_anim(self, a: Animation, path: Path) -> str | None:
        """Write one animation as a GIF.  Returns an error message, or None."""
        seq = self.sequence(a)
        frames = [self.frame_image(i, a.kind) for i in seq]
        try:
            write_gif(path, frames, frame_delays(frame_seconds(self.app.set.clock, self.app.set.delay), len(seq)),
                      EXPORT_SCALE)
        except (OSError, ValueError) as e:
            return f"Cannot write {path}: {getattr(e, 'strerror', None) or e}"
        return None

    def export(self) -> None:
        a = self.anim
        if a is None or not a.frames:
            self.app.status = "Nothing to export: " + ("add some frames first" if a else "make an animation (New)")
            return
        app = self.app
        start = self.export_dir / f"{safe_name(a.name)}.gif"

        def done(path: Path) -> str | None:
            path = Path(path)
            if path.suffix.lower() != ".gif":
                path = path.with_name(path.name + ".gif")
            if path.is_dir():
                path = path / f"{safe_name(a.name)}.gif"
            err = self.write_anim(a, path)
            if err:
                app.status = err
                return err
            app.history.remember("export_dir", path.parent)
            app.status = f"Exported {a.name} to {path}  ({len(self.sequence(a))} frames, {self.fps_text()})"
            return None

        app.ask_file(lambda: filedialog.ask_save(f"Export {a.name} as GIF", start, filedialog.GIF_FILTERS), done,
                     lambda: app.prompt(f"Export {a.name} as GIF to", str(start),
                                        lambda t: done(app.resolve(t, ext=False)) if t else "Enter a file name"))

    def export_all(self) -> None:
        app = self.app
        anims = [a for a in app.set.anims if a.frames]
        if not anims:
            app.status = "Nothing to export: no animation has frames yet"
            return
        start = self.export_dir

        def to_folder(folder: Path) -> str | None:
            folder = Path(folder)
            if not folder.is_dir():
                return f"{folder} is not a folder"
            names, files = set(), []
            for a in anims:                         # one file each, even when two animations share a name
                base = safe_name(a.name)
                name = base if base.lower() not in names else f"{base} ({a.kind})"
                k = 2
                while name.lower() in names:
                    name, k = f"{base} {k}", k + 1
                names.add(name.lower())
                files.append((a, folder / f"{name}.gif"))

            def write() -> None:
                for a, path in files:
                    err = self.write_anim(a, path)
                    if err:
                        app.status = err
                        return
                app.history.remember("export_dir", folder)
                skipped = len(app.set.anims) - len(anims)
                app.status = (f"Exported {len(files)} animation{'s' * (len(files) != 1)} to {folder}"
                              + (f"  ({skipped} without frames skipped)" if skipped else ""))

            there = [p.name for _, p in files if p.exists()]
            if there:
                app.confirm([f"{len(there)} of the files are already in {folder} ({', '.join(there[:4])}"
                             + (", ..." if len(there) > 4 else "") + ").  Replace them?"], write)
            else:
                write()
            return None

        app.ask_file(lambda: filedialog.ask_folder("Export all animations as GIFs into", start), to_folder,
                     lambda: app.prompt("Export all animations as GIFs into the folder", str(start) + os.sep,
                                        lambda t: to_folder(app.resolve(t, ext=False)) if t else "Enter a folder"))

    # ---- pictures ----

    def frame_size(self) -> tuple[int, int]:
        ss = self.app.set
        return (CHAR_W, CHAR_H) if self.kind == "char" else (ss.tile_w * CHAR_W, ss.tile_h * CHAR_H)

    def frame_image(self, index: int, kind: str | None = None) -> pygame.Surface:
        """Frame picture at 1:1: a char or a tile (hatched when the set no longer has it)."""
        app = self.app
        tile = (kind or self.kind) == "tile"
        if tile and 0 <= index < len(app.set.tiles):
            return app.tile_image(index)
        if not tile and 0 <= index < len(app.set.chars):
            return app.thumb(index)
        w, h = (app.set.tile_w * CHAR_W, app.set.tile_h * CHAR_H) if tile else (CHAR_W, CHAR_H)
        surf = pygame.Surface((w, h))
        surf.fill(UI_BG)
        for d in range(0, w + h, 4):
            pygame.draw.line(surf, GRID_LINE, (d, 0), (d - h, h))
        return surf

    # ---- drawing ----

    def draw(self) -> None:
        self.sync()
        self.advance()
        app, scr, r = self.app, self.app.screen, self.rect
        pygame.draw.rect(scr, PANEL, r)
        mouse = pygame.mouse.get_pos()
        self.hint = ""

        # tabs, like the right panel's
        x = r.x + 10
        for b in self.tabs:
            b.rect = pygame.Rect(x, r.y + 6, max(190, app.font.size(b.label)[0] + 40), self.TAB_H - 6)
            x = b.rect.right + 4
            on = b.action == self.kind
            pygame.draw.rect(scr, PANEL if on else BTN_HOT if b.rect.collidepoint(mouse) else BAR, b.rect,
                             border_top_left_radius=6, border_top_right_radius=6)
            if on:
                pygame.draw.line(scr, ACCENT, (b.rect.x + 4, b.rect.y + 1), (b.rect.right - 5, b.rect.y + 1), 3)
            app.text(b.label, (b.rect.centerx - app.font.size(b.label)[0] // 2, b.rect.y + 6), TEXT if on else DIM)
        pygame.draw.line(scr, BAR, (r.x, r.y + self.TAB_H), (r.right, r.y + self.TAB_H))

        self.draw_bar(pygame.Rect(r.x + 10, r.y + self.TAB_H + 8, r.w - 20, self.BAR_H - 6))
        top = r.y + self.TAB_H + self.BAR_H + 10
        pygame.draw.line(scr, BAR, (r.x, top - 4), (r.right, top - 4))
        self.draw_list(pygame.Rect(r.x + 10, top + 4, self.LIST_W, r.bottom - top - 14))

        right = pygame.Rect(r.x + self.LIST_W + 24, top + 4, r.w - self.LIST_W - 34, r.bottom - top - 14)
        self.strip = pygame.Rect(right.x, right.bottom - self.STRIP_H, right.w, self.STRIP_H)
        row_y = self.strip.y - 38
        self.preview = pygame.Rect(right.x, right.y, right.w, row_y - right.y - 8)
        self.draw_preview()
        self.draw_frame_row(right.x, row_y, right.right)
        self.draw_strip()

    def draw_bar(self, bar: pygame.Rect) -> None:
        app, scr, ss = self.app, self.app.screen, self.app.set
        a = self.anim
        h, x, y = bar.h, bar.x, bar.y
        self.separators = []

        def sep() -> None:
            nonlocal x
            self.separators.append((x + 8, y))
            x += 18

        for b in self.transport:
            b.rect = pygame.Rect(x, y, 48, h)
            b.enabled = a is not None and bool(a.frames)
            active = (b.action == "play" and self.playing) or (b.action == "pause" and self.paused)
            app.draw_icon_button(b, icon(b.action, active), active)
            x += 48 + 6
        sep()
        for b in self.clock_buttons:
            b.rect = pygame.Rect(x, y, app.font.size(b.label)[0] + 24, h)
            app.draw_button(b, ss.clock == b.action)
            x = b.rect.right + 6
        sep()
        app.text("Timer", (x, y + h // 2 - 10), DIM)
        x += app.font.size("Timer")[0] + 10
        minus, value, plus = self.timer_buttons
        minus.rect = pygame.Rect(x, y, 30, h)
        value.label = f"{ss.delay:02d}"
        value.rect = pygame.Rect(minus.rect.right + 4, y, 46, h)
        plus.rect = pygame.Rect(value.rect.right + 4, y, 30, h)
        minus.enabled, plus.enabled = ss.delay > 0, ss.delay < MAX_DELAY
        for b in self.timer_buttons:
            app.draw_button(b)
        self.timer_rect = minus.rect.union(plus.rect)
        x = plus.rect.right + 10
        fps = self.fps_text()
        app.text(fps, (x, y + h // 2 - 10), TEXT)
        x += app.font.size("00.0 fps")[0] + 12
        sep()
        pb = self.pingpong_button
        pb.rect = pygame.Rect(x, y, app.font.size(pb.label)[0] + 24, h)
        app.draw_button(pb, ss.pingpong)
        x = pb.rect.right + 6
        widths = [app.font.size(b.label)[0] + 24 for b in self.export_buttons]
        ex = max(x + 12, bar.right - sum(widths) - 6 * (len(widths) - 1))   # at the right end of the bar
        if ex > x + 12:
            self.separators.append((ex - 12, y))
        for b, w in zip(self.export_buttons, widths):
            b.rect = pygame.Rect(ex, y, w, h)
            b.enabled = (a is not None and bool(a.frames)) if b.action == "export" else \
                any(an.frames for an in ss.anims)
            app.draw_button(b)
            ex += w + 6
        for sx, sy in self.separators:
            pygame.draw.line(scr, GRID_LINE, (sx, sy + 4), (sx, sy + h - 4))

        mouse = pygame.mouse.get_pos()
        tips = {"play": "Play (Space)", "pause": "Pause: hold the frame shown (Space)",
                "stop": "Stop: back to the first frame (Esc)",
                "ntsc": "NTSC: the clock runs at 60 frames a second", "pal": "PAL: the clock runs at 50 frames a second",
                "dec": "Timer -1: faster (Shift: -10)", "inc": "Timer +1: slower (Shift: +10)",
                "timer": "Timer: 0 = every clock frame, 99 = slowest.  Click to type, wheel to change",
                "pingpong": "Ping-Pong: play forwards, then backwards",
                "export": f"Export the selected animation as an animated GIF ({EXPORT_SCALE}x size, this speed)",
                "export_all": f"Export every animation as its own GIF, named after it ({EXPORT_SCALE}x size)"}
        for b in self.transport + self.clock_buttons + self.timer_buttons + [pb] + self.export_buttons:
            if b.rect.collidepoint(mouse):
                self.hint = tips[b.action]

    def draw_list(self, lr: pygame.Rect) -> None:
        app = self.app
        a = self.anim
        bottom = app.flow_buttons(self.list_buttons, lr.x, lr.y, lr.right, w=60, h=26, gap=6)
        for b in self.list_buttons:
            b.enabled = b.action == "new" or a is not None
            app.draw_button(b)
        ids = self.kind_list()
        items = [(f"{app.set.anims[i].name}  ({len(app.set.anims[i].frames)})", i) for i in ids]
        box = pygame.Rect(lr.x - 10, bottom + 8, lr.w + 10, lr.bottom - bottom - 8)
        self.list_scroll = max(0, min(self.list_scroll, len(items) * app.ROW_H - (box.h - 34)))
        title = "Char animations" if self.kind == "char" else "Tile animations"
        self.list_hits = app.draw_list(box, f"{title}  ({len(items)})", items, self.chosen[self.kind],
                                       self.list_scroll, lambda v: setattr(self, "list_scroll", v))
        if not items:
            app.text("None yet: New makes one", (box.x + 18, box.y + 40), DIM, app.small)
        self.list_box = box

    def draw_preview(self) -> None:
        app, scr, pv = self.app, self.app.screen, self.preview
        pygame.draw.rect(scr, UI_BG, pv)
        a = self.anim
        fw, fh = self.frame_size()
        avail_w, avail_h = pv.w - 16, pv.h - 36
        self.max_zoom = max(1, min(avail_w // fw, avail_h // fh))
        if self.at_max or self.zoom > self.max_zoom:
            self.zoom = self.max_zoom
        self.at_max = self.zoom == self.max_zoom
        z = self.zoom
        box = pygame.Rect(0, 0, fw * z, fh * z)
        box.center = (pv.centerx, pv.y + 28 + avail_h // 2)
        if a is None or not a.frames:
            msg = ("Make an animation: New (on the left)" if a is None else
                   f"{a.name} has no frames: pick {'chars' if a.kind == 'char' else 'a tile'} in the right "
                   "panel, then Add Frame")
            app.text(msg, (pv.centerx - app.font.size(msg)[0] // 2, pv.centery - 10), DIM)
            return
        idx = a.frames[self.frame]
        pygame.draw.rect(scr, constants.C64[app.set.bg], box)
        pic = self.frame_image(idx)
        scr.blit(pic if z == 1 else pygame.transform.scale(pic, box.size), box.topleft)
        pygame.draw.rect(scr, GRID_LINE, box.inflate(4, 4), 1)
        what = "char" if a.kind == "char" else "tile"
        state = "playing" if self.playing else "paused" if self.paused else "stopped"
        info = f"{a.name}:  frame {self.frame + 1} / {len(a.frames)}  ({what} {idx})   {state}"
        app.text(info, (pv.x + 4, pv.y + 2), TEXT)
        zl = f"{'1:1' if z == 1 else f'{z}x'}" + ("  (largest)" if self.at_max and z > 1 else "")
        app.text(zl, (pv.right - app.small.size(zl)[0] - 4, pv.y + 6), DIM, app.small)
        if pv.collidepoint(pygame.mouse.get_pos()):
            self.hint = f"preview zoom {z}x (largest {self.max_zoom}x): wheel zooms"

    def draw_frame_row(self, x: int, y: int, right: int) -> None:
        app = self.app
        a = self.anim
        app.layout_buttons(self.frame_buttons, x, y, 100, h=30)
        for b in self.frame_buttons:
            b.enabled = a is not None and (b.action == "add" or bool(a.frames))
            app.draw_button(b)
        tx = self.frame_buttons[-1].rect.right + 14
        if a is not None:
            src = (f"char{'s' * (len(app.selected) > 1)} {', '.join(map(str, sorted(app.selected)[:8]))}"
                   + ("..." if len(app.selected) > 8 else "") if a.kind == "char" else f"tile {app.tile}")
            where = "at the end" if self.pick is None else f"after frame {self.pick + 1}"
            app.text(f"Add Frame puts {src} {where}", (tx, y + 6), DIM, app.small)
        mouse = pygame.mouse.get_pos()
        for b in self.frame_buttons:
            if b.rect.collidepoint(mouse):
                self.hint = ("Add the chars selected in the right panel (or its tile) after the selected frame"
                             if b.action == "add" else "Remove the selected frame (Delete)")

    def draw_strip(self) -> None:
        app, scr, st = self.app, self.app.screen, self.strip
        pygame.draw.rect(scr, BAR, st, border_radius=4)
        self.strip_hits = []
        a = self.anim
        if a is None or not a.frames:
            return
        fw, fh = self.frame_size()
        k = self.THUMB_H / fh
        tw, th = max(1, round(fw * k)), self.THUMB_H
        if tw > 160:
            tw, th = 160, max(1, round(fh * 160 / fw))
        cw = tw + 16
        content = len(a.frames) * cw + 8
        self.strip_scroll = max(0, min(self.strip_scroll, content - st.w))
        clip = st.inflate(-4, -4)
        scr.set_clip(clip)
        mouse = pygame.mouse.get_pos()
        for n, idx in enumerate(a.frames):
            cell = pygame.Rect(st.x + 6 + n * cw - self.strip_scroll, st.y + 6, cw - 4, st.h - 12)
            if cell.right < st.x or cell.x > st.right:
                continue
            hot = cell.collidepoint(mouse) and clip.collidepoint(mouse)
            if n == self.pick or hot:
                pygame.draw.rect(scr, BTN_HOT if hot else BTN, cell, border_radius=4)
            pic = self.frame_image(idx)
            pic = pygame.transform.scale(pic, (tw, th)) if k >= 1 and tw >= pic.get_width() \
                else pygame.transform.smoothscale(pic, (tw, th))
            box = pygame.Rect(0, 0, tw + 6, th + 6)
            box.midtop = (cell.centerx, cell.y + 6 + (self.THUMB_H - th) // 2)
            pygame.draw.rect(scr, constants.C64[app.set.bg], box)
            scr.blit(pic, (box.x + 3, box.y + 3))
            shown = n == self.frame
            pygame.draw.rect(scr, ACCENT if shown else WARN if n == self.pick else GRID_LINE, box,
                             3 if shown else 2 if n == self.pick else 1)
            label = f"{n + 1}: {'c' if a.kind == 'char' else 't'}{idx}"
            app.text(label, (cell.centerx - app.small.size(label)[0] // 2, cell.bottom - 18),
                     TEXT if shown or n == self.pick else DIM, app.small)
            self.strip_hits.append((cell.clip(clip), n))
            if hot:
                self.hint = (f"frame {n + 1}: {a.kind} {idx}    click selects "
                             "it (Add Frame goes after it, Delete removes it); wheel scrolls")
        scr.set_clip(None)
        if content > st.w:                                  # where the strip is scrolled to
            track = pygame.Rect(st.x + 4, st.bottom - 5, st.w - 8, 3)
            tw_ = max(24, track.w * st.w // content)
            tx = track.x + (track.w - tw_) * self.strip_scroll // max(1, content - st.w)
            pygame.draw.rect(scr, DIM, (tx, track.y, tw_, 3), border_radius=1)

    def scroll_to(self, n: int) -> None:
        """Bring frame n of the strip into view (next frame drawn)."""
        fw, fh = self.frame_size()
        tw = min(160, max(1, round(fw * self.THUMB_H / fh)))
        cw = tw + 16
        if self.strip.w:
            x = n * cw
            if x < self.strip_scroll:
                self.strip_scroll = x
            elif x + cw > self.strip_scroll + self.strip.w - 12:
                self.strip_scroll = x + cw - self.strip.w + 12

    # ---- input ----

    def click(self, pos, button: int) -> None:
        if button != 1:
            return
        self.sync()
        app = self.app
        shift = pygame.key.get_mods() & pygame.KMOD_SHIFT
        for b in self.tabs:
            if b.rect.collidepoint(pos):
                app.set_view(KIND_VIEW[b.action])
                self.sync()
                return
        acts = {"play": self.play, "pause": self.pause, "stop": self.stop,
                "dec": lambda: self.set_delay(app.set.delay - (10 if shift else 1)),
                "inc": lambda: self.set_delay(app.set.delay + (10 if shift else 1)),
                "timer": self.ask_delay, "pingpong": self.toggle_pingpong,
                "ntsc": lambda: self.set_clock("ntsc"), "pal": lambda: self.set_clock("pal"),
                "new": self.new_anim, "rename": self.rename_anim, "delete": self.delete_anim,
                "add": self.add_frames, "remove": self.remove_frame,
                "export": self.export, "export_all": self.export_all}
        for b in (self.transport + self.clock_buttons + self.timer_buttons + [self.pingpong_button]
                  + self.export_buttons
                  + self.list_buttons + self.frame_buttons):
            if b.enabled and b.rect.collidepoint(pos):
                acts[b.action]()
                return
        for i, rr in self.list_hits:
            if rr.collidepoint(pos):
                if i != self.chosen[self.kind]:
                    self.choose(i)
                    self.app.status = f"Animation {app.set.anims[i].name}"
                return
        for rr, n in self.strip_hits:
            if rr.collidepoint(pos):
                self.pick = None if self.pick == n else n
                if self.pick is not None and not self.playing:
                    self.frame = n
                return

    def wheel(self, pos, d: int) -> None:
        if self.timer_rect.collidepoint(pos):
            step = 10 if pygame.key.get_mods() & pygame.KMOD_SHIFT else 1
            self.set_delay(self.app.set.delay - d * step)       # wheel up: a bigger number (slower)
        elif self.preview.collidepoint(pos):
            self.zoom = max(1, min(self.max_zoom, self.zoom - d))
            self.at_max = self.zoom == self.max_zoom
            self.app.status = f"Preview zoom {'1:1' if self.zoom == 1 else f'{self.zoom}x'}" + (
                "  (largest)" if self.at_max else "")
        elif self.strip.collidepoint(pos):
            self.strip_scroll = max(0, self.strip_scroll + d * 60)
        elif getattr(self, "list_box", pygame.Rect(0, 0, 0, 0)).collidepoint(pos):
            self.list_scroll = max(0, self.list_scroll + d * 40)

    def key(self, e) -> bool:
        if e.key == pygame.K_SPACE:
            self.pause() if self.playing else self.play()
        elif e.key == pygame.K_ESCAPE:
            self.stop()
        elif e.key in (pygame.K_DELETE, pygame.K_BACKSPACE):
            self.remove_frame()
        elif e.key in (pygame.K_INSERT, pygame.K_RETURN, pygame.K_KP_ENTER):
            self.add_frames()
        else:
            return False
        return True

    def set_changed(self) -> None:
        self.chosen = {"char": None, "tile": None}
        self.pick = None
        self.list_scroll = self.strip_scroll = 0
        self.stop(quiet=True)
