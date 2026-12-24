"""Warnings that can't wait for Claude. While he coaches you in Minecraft, this reads your hearts and your totem straight off the
screen many times a second and calls out the moment one of them goes wrong. It only looks: it never touches the game.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any, Callable

import cv2
import numpy as np

from . import minecraft, pc

LOW, FINE = 8, 13                         # health out of 20: warn at the first, and be ready to warn again from the second
AGAIN = 6.0                               # the same warning not more often than this
SURE = 3                                  # so many pictures in a row have to show the same
ALIKE = 26                                # how far colours may be off; the closest other item in the game is 51 away
POPPED, LAST, LOW_LIFE, LOW_BARE = "Re-totem!", "Totem gone, get out!", "Low! Heal up!", "Low and no totem! Run!"
LINES = (POPPED, LAST, LOW_LIFE, LOW_BARE)


def art(folder: Path, version: str) -> tuple[Any, ...]:
    """The hearts, the totem and the box around the off hand, as they look in the Minecraft on this PC."""
    names = {"item/totem_of_undying": (16, 16), "gui/sprites/hud/hotbar_offhand_left": (29, 24), "gui/sprites/hud/hotbar_offhand_right": (29, 24)}
    found = minecraft.pictures(names, folder, version)
    return minecraft.from_the_game(folder, version)[1], *([icon[:, :, [2, 1, 0, 3]] for icon in found[name]] for name in names)


Shape = list[tuple[np.ndarray, np.ndarray]]


def solid(icons: list[np.ndarray]) -> Shape:
    """The colours, and where you can't see through them."""
    return [(icon[:, :, :3].astype(np.int16), icon[:, :, 3] > 240) for icon in icons]


def there(small: np.ndarray, x: int, y: int, what: Shape) -> bool:
    if x < 0 or y < 0:
        return False
    for colours, seen in what:
        high = min(small.shape[0] - y, seen.shape[0])         # the last line of the box is below the edge of the screen
        colours, seen = colours[:high], seen[:high]
        spot = small[y:y + high, x:x + seen.shape[1]]
        if spot.shape[:2] == seen.shape and seen.any() and float(np.abs(spot[seen].astype(np.int16) - colours[seen]).mean()) < ALIKE:
            return True
    return False


class Reflex:
    def __init__(self, say: Callable[[str], None], art: Callable[..., Any] = art):
        self.say, self._art = say, art
        self.on = True                    # you can tell him to leave these out
        self._window, self._game = 0, False
        self.forget()

    def forget(self) -> None:
        """A new round: nothing of the last one counts."""
        self.reader: minecraft.Reader | None = None
        self._totem: Shape = []
        self._left: Shape = []
        self._right: Shape = []
        self._scales: list[int] = []
        self._missed = 0
        self.health: int | None = None
        self.food: int | None = None
        self.off, self.spare = False, 0   # a totem in the off hand, and how many are on the bar
        self._held = self._gone = 0       # pictures in a row with it and without it
        self._armed, self._low = True, 0
        self._said: dict[str, float] = {}

    # -- is this Minecraft, and where? --------------------------------------------------------------
    def _playing(self) -> bool:
        hwnd = pc.user32.GetForegroundWindow() if pc.WINDOWS else 0
        if hwnd != self._window:
            self._window, before = hwnd, self._game
            _, title, exe = pc.foreground()
            self._game = exe.lower() in ("javaw.exe", "java.exe") and bool(re.search(r"minecraft|lunar", title, re.I))
            if self._game and (self.reader is None or not before):
                self._prepare(hwnd)
        return self._game and self.reader is not None

    def _prepare(self, hwnd: int) -> None:
        folder, version = minecraft.home_of(hwnd)
        try:
            icons, *pictures = self._art(folder, version)
            want = int(minecraft.settings(folder).get("guiScale", "0") or 0)
        except (minecraft.Trouble, ValueError, OSError):
            self._game = False
            return
        area = pc.inside(hwnd)
        most = max(1, min(area["width"] // 320, area["height"] // 240))
        first = min(want, most) if want else most
        self._scales = [first, *(g for g in range(most, 0, -1) if g != first)]
        self.reader = minecraft.Reader(None, icons, first)
        self._totem, self._left, self._right = map(solid, pictures)

    def see(self, image: np.ndarray, screen: dict) -> bool:
        """One picture of a whole screen, from the camera. True means it is worth looking often."""
        if not self.on or not self._playing():
            return False
        area = pc.inside(self._window)
        x, y = area["left"] - screen["left"], area["top"] - screen["top"]
        over = max(-x, -y, y + area["height"] - image.shape[0], x + area["width"] - image.shape[1], 0)
        if over > 8 or area["width"] < 300 or area["height"] < 200:
            return False                  # it is on the other screen, or minimised
        if over:                          # some games make their window a pixel bigger than the screen
            image = cv2.copyMakeBorder(image, over, over, over, over, cv2.BORDER_CONSTANT)
        self.read(image[y + over:y + over + area["height"], x + over:x + over + area["width"], :3])
        return True

    # -- the bottom of the screen ---------------------------------------------------------------------
    def read(self, game: np.ndarray, now: float | None = None) -> None:
        now, g = time.monotonic() if now is None else now, self.reader.scale
        small = self.reader.strip(game)
        health = self.reader.bar(small, "heart")
        if health is None:                                    # a menu, a hit that makes them flash, or another menu size
            self._missed += 1
            if self._missed % 40 == 0 and len(self._scales) > 1:
                self.reader.scale = self._scales[(self._scales.index(g) + 1) % len(self._scales)]
            return
        self._missed = 0
        self.food = self.reader.bar(small, "food")
        middle, low = small.shape[1] // 2, small.shape[0] - 19
        off = any(there(small, x, low, self._totem) for x in (middle - 117, middle + 101))
        box = there(small, middle - 120, low - 4, self._left) or there(small, middle + 91, low - 4, self._right)
        self.spare = sum(there(small, middle - 88 + 20 * n, low, self._totem) for n in range(9))
        plain = any(seen.any() for _, seen in self._left)
        # no box: that hand is empty. Something else in it: you swapped on purpose. Some packs hide the box, but a totem that pops leaves you low
        self._judge(health, off, not box if plain else health <= FINE - 3, now)

    def _judge(self, health: int, off: bool, empty: bool, now: float) -> None:
        self.health = health
        if off:
            self._held, self._gone, self.off = self._held + 1, 0, True
        elif self.off:
            self._gone += 1
            if self._gone >= 2:
                if self._held >= SURE and empty and health > 0:
                    self._warn(POPPED if self.spare else LAST, now)
                self.off, self._held = False, 0
        self._low = self._low + 1 if 0 < health <= LOW else 0
        if health >= FINE or health == 0:
            self._armed = True
        elif self._armed and self._low >= 2:
            self._armed = False
            if now - max(self._said.get(POPPED, -99.0), self._said.get(LAST, -99.0)) > 2:    # a totem that pops leaves you low anyway
                self._warn(LOW_LIFE if self.off or not self._totems_matter else LOW_BARE, now)

    @property
    def _totems_matter(self) -> bool:
        """Without a single totem so far, this isn't that kind of fight."""
        return bool(self.spare or self._said.get(POPPED) or self._said.get(LAST))

    def _warn(self, line: str, now: float) -> None:
        if now - self._said.get(line, -99.0) >= AGAIN / (2 if line in (POPPED, LAST) else 1):
            self._said[line] = now
            self.say(line)

    def about(self) -> str:
        """What he has read, for Claude, who only sees a small picture."""
        if not self._game or not self.health or self._missed > 40:
            return ""
        totem = "a totem in the off hand" if self.off else "no totem in the off hand" if self._totems_matter else ""
        return ", ".join(p for p in (f"health {self.health}/20", f"food {self.food}/20" if self.food is not None else "", totem,
                                     f"{self.spare} totems on the bar" if self.spare else "") if p)
