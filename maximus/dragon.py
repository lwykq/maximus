"""Bows and the Ender Dragon, as rules instead of a fixed route.

He works out the arc of an arrow himself, looks where the crystals are, and picks a place from which the arrow clears the edge of the
pillar. When he misses he tries a bit higher or lower, and starts from what worked at the next one. The dragon itself can only be hit
well while it sits on the portal, so he waits right beside the middle, where its breath doesn't reach.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

import numpy as np

if TYPE_CHECKING:
    from .minecraft import Look, Player

SPEED, DRAG, FALL = 3.0, 0.99, 0.05                           # a full bow, in blocks per tick
DRAW = 1.1                                                    # seconds until the bow is full
RING, PILLARS = 42, 10
HEIGHTS = tuple(76 + 3 * i for i in range(10))                # every pillar has one of these heights, and each height is there once
CAGED = (79, 82)                                              # these two have iron bars around the crystal, so arrows can't get in
SAFE = 17                                                     # this far from the middle neither its breath nor its head reaches him
TRIES = (0.0, 0.8, -0.8, 1.6, -1.6, 2.4)                      # how much higher he aims when it didn't work
BESIDE = ((2.6, 0.5), (0.5, 2.6), (-1.6, 0.5), (0.5, -1.6))   # around the pillar in the middle, below its neck
PINK, DARK = (130, 170), (28, 36)                             # least blue and red of the full and the empty part of its bar


def arc(up: float, ticks: int = 140) -> tuple[np.ndarray, np.ndarray]:
    """How far and how high an arrow is after every tick, shot this many degrees upwards."""
    vx, vy, x, y = SPEED * math.cos(math.radians(up)), SPEED * math.sin(math.radians(up)), 0.0, -0.1
    far, high = [x], [y]
    for _ in range(ticks):
        x, y = x + vx, y + vy
        vx, vy = vx * DRAG, vy * DRAG - FALL
        far.append(x)
        high.append(y)
    return np.array(far), np.array(high)


ANGLES = np.arange(-60.0, 80.0, 0.5)
ARCS = [arc(a) for a in ANGLES]


def aim(far: float, high: float, edge: float = 0.0) -> tuple[float, float] | None:
    """(degrees up, seconds in the air) to hit something this far away and this much higher than your eyes. With edge, the arrow has to
    come in over a flat roof of that size around it. None if that can't be done."""
    best, before = None, None
    for up, (xs, ys) in zip(ANGLES, ARCS):
        if xs[-1] < far:
            before = None
            continue
        off = float(np.interp(far, xs, ys)) - high
        if before is not None and before[1] * off <= 0 and before[1] != off:
            turn = float(before[0] + (up - before[0]) * before[1] / (before[1] - off))
            path, tall = arc(turn)
            ticks = float(np.interp(far, path, np.arange(len(path))))
            over = float(np.interp(far - edge, path, tall)) - (high - 2.0) if edge else 9.0
            if over > 0.35 and (best is None or ticks < best[1] * 20):
                best = turn, ticks / 20
        before = up, off
    return best


def pillars() -> list[tuple[int, int]]:
    """Where the pillars stand. It's the same in every world, only their heights are mixed."""
    return [(math.floor(RING * math.cos(2 * (math.pi / PILLARS * i - math.pi))), math.floor(RING * math.sin(2 * (math.pi / PILLARS * i - math.pi))))
            for i in range(PILLARS)]


def wide(height: int) -> int:
    return 2 + (height - 76) // 9


def stand(x: float, z: float, height: int, eyes: float) -> tuple[float, float, float] | None:
    """The best place to shoot this crystal from: on the line through the middle, where the arrow is in the air the shortest."""
    away, best = math.hypot(x, z), None
    for far in range(20, 79, 3):
        if abs(away - far) < SAFE:                            # it may sit down in the middle and breathe there
            continue
        shot = aim(far, height + 2.0 - eyes, wide(height) + 0.5)
        if shot and (best is None or shot[1] < best[0] - 0.05):
            best = shot[1], far
    if not best:
        return None
    keep = (away - best[1]) / away
    return x * keep, z * keep, best[1]


class Hunter:
    def __init__(self, player: "Player", sword: int, bow: int, food: int = 0):
        self.p, self.game, self.sword, self.bow = player, player.game, sword, bow
        if food:
            player.food_slot = food
        self.left: float | None = None                        # how much of the dragon is left, going by the bar on top
        self.seen_bar = False
        self.high = 0.0                                       # how much higher he has to aim than he thinks, learned from misses
        self.shots = self.hits = self.swings = 0
        self.gone: list[tuple] = []
        self.spot = 0

    # -- what's on the screen ---------------------------------------------------------------------------------------------------
    def look(self) -> "Look":
        return self.p.see(False)

    def where(self, x: float, y: float, z: float, look: "Look", shape: tuple) -> tuple[float, float] | None:
        """Where a point of the world is in the picture."""
        dx, dy, dz = x - look.x, y - look.y - 1.62, z - look.z
        yaw, pitch = math.radians(look.yaw), math.radians(look.pitch)
        flat = -math.sin(yaw) * dx + math.cos(yaw) * dz
        ahead = flat * math.cos(pitch) - math.sin(pitch) * dy
        if ahead < 0.3:
            return None
        f = shape[0] / 2 / math.tan(math.radians(self.game.fov) / 2)
        right, up = -math.cos(yaw) * dx - math.sin(yaw) * dz, flat * math.sin(pitch) + math.cos(pitch) * dy
        return shape[1] / 2 + f * right / ahead, shape[0] / 2 - f * up / ahead

    def glow(self, x: float, z: float, height: int, look: "Look", image: np.ndarray) -> float:
        """How much of the place where this crystal would be is lit up. The sky and the pillars are dark, a crystal isn't."""
        ends = [self.where(x + a, height + b, z + c, look, image.shape) for a in (-1, 1) for b in (1, 3) for c in (-1, 1)]
        if any(e is None for e in ends):
            return -1.0
        a, b = min(e[0] for e in ends), max(e[0] for e in ends)
        c, d = min(e[1] for e in ends), max(e[1] for e in ends)
        if c < 20 * self.p.reader.scale or d > image.shape[0] * 0.8 or a < 0 or b >= image.shape[1]:
            return -1.0                                       # out of the picture, or behind the dragon's bar
        a, b, c, d = int(a), int(b), int(c), int(d)
        lit = image[max(0, c - 3):d + 4, max(0, a - 3):b + 4].max(axis=2) > 125
        sides = (lit[:, :7].any(axis=1), lit[:, -7:].any(axis=1), lit[:7].any(axis=0), lit[-7:].any(axis=0))
        outline = min(float(s.mean()) for s in sides)         # up close the box around it is mostly empty, but it has four sides
        return max(float(lit[3:-3, 3:-3].mean()), 0.5 * outline if outline > 0.6 else 0.0)

    def crystal(self, x: float, z: float) -> int:
        """The height of the pillar whose crystal is still there, or 0."""
        for _ in range(2):                                    # the dragon may fly through the picture
            left = set(HEIGHTS)
            for pitch in (-5, -35, -60):                      # as far up as it takes to see all of them
                look = self.p.turn(self.p.toward(x + .5, 0, z + .5)[0], pitch, close=1.0)
                image = self.game.grab()
                glow = {h: self.glow(x + .5, z + .5, h, look, image) for h in left}
                best = max(glow, key=lambda h: glow[h])
                if glow[best] > 0.12:
                    return best
                left -= {h for h, g in glow.items() if g >= 0}
                if not left:
                    break
            self.game.sleep(0.12)
        return 0

    def bar(self) -> float | None:
        """How much of the dragon is left, from the pink bar on top."""
        image, g = self.game.grab(), self.p.reader.scale
        top = image[g // 2:image.shape[0] // 4:g, g // 2::g].astype(int)
        b, gr, r = top[:, :, 0], top[:, :, 1], top[:, :, 2]
        part, full = (b >= DARK[0]) & (r >= DARK[1]) & (gr < 60) & (r > b), (b >= PINK[0]) & (r >= PINK[1]) & (gr < 60)
        long = done = 0
        for row in np.flatnonzero(part.sum(axis=1) >= 120):   # one unbroken line, wherever their HUD puts it
            gaps = np.flatnonzero(~np.concatenate([[False], part[row], [False]]))
            at = int(np.diff(gaps).argmax())
            if (run := int(gaps[at + 1] - gaps[at] - 1)) >= 120:
                long, done = max(long, run), max(done, int(full[row][gaps[at]:gaps[at + 1] - 1].sum()))
        if not long:
            return None
        self.seen_bar = True
        return min(1.0, done / long)

    # -- the bow ------------------------------------------------------------------------------------------------------------------------
    def shoot(self, x: float, y: float, z: float, edge: float = 0.0, higher: float = 0.0) -> float:
        """One arrow at a point. Returns how long it's in the air."""
        look = self.look()
        self.p.tap(f"hotbar.{self.bow}")
        self.game.hold("use", True)
        try:
            began, up = self.game.now(), None
            while True:
                far = math.hypot(x - look.x, z - look.z)
                up = aim(far, y + higher - look.y - 1.62, edge) or aim(far, y + higher - look.y - 1.62)
                if not up:
                    from .minecraft import Trouble
                    raise Trouble(f"{x:.0f} {y:.0f} {z:.0f} is too far away for an arrow. Go closer.")
                look = self.p.turn(self.p.toward(x, y, z)[0], -up[0], close=0.25)
                if self.game.now() - began >= DRAW:
                    break
                self.game.sleep(max(0.01, min(0.2, DRAW - (self.game.now() - began))))
        finally:
            self.game.hold("use", False)
        self.shots += 1
        return up[1]

    def break_crystal(self, x: int, z: int) -> str:
        """Find a good place, shoot, look whether it's gone, and learn from a miss."""
        height = self.crystal(x, z)
        if not height:
            return "gone"
        if height in CAGED:
            return "caged"
        place = stand(x + .5, z + .5, height, self.p.last.y + 1.62)
        if not place:
            return "too high"
        self.walk(place[0], place[1])
        for more in TRIES:
            higher = self.high + more
            wait = self.shoot(x + .5, height + 2.0, z + .5, wide(height) + 0.5, higher)
            self.game.sleep(wait + 0.35)
            if not self.crystal(x, z):
                self.high, self.hits = higher, self.hits + 1
                return "broken"
            if stop := self.trouble():
                return stop
        return "missed"

    # -- staying alive ----------------------------------------------------------------------------------------------------------------
    def trouble(self) -> str:
        """Eat when it's needed. Says why he has to stop, or nothing."""
        look = self.look()
        if self.p.heard and self.p.heard():
            return "the user said something"
        if look.health is not None and look.health <= 9:
            if look.health <= 4 and not self.p.food_slot:
                return f"health is down to {look.health}/20"
            away = max(1.0, math.hypot(look.x, look.z))
            if away < SAFE + 3:                               # away from the middle first
                self.walk(look.x * (SAFE + 5) / away, look.z * (SAFE + 5) / away)
            for _ in range(10):
                look = self.look()
                if look.health is None or look.health >= 15 or not self.p.food_slot:
                    break
                if look.food is not None and look.food < 20:
                    self.eat()
                else:
                    self.game.sleep(1.5)
            if (self.look().health or 20) <= 4:
                return f"health is down to {self.p.last.health}/20"
        elif look.food is not None and look.food <= 14 and self.p.food_slot:
            self.eat()
        return ""

    def eat(self) -> None:
        from .minecraft import Trouble
        try:
            self.p.eat()
        except Trouble:                                       # nothing left in that slot
            self.p.food_slot = 0

    # -- the dragon ---------------------------------------------------------------------------------------------------------------------
    def strike(self, seconds: float) -> None:
        """Stand beside the middle and hit it for as long as it sits there."""
        self.p.tap(f"hotbar.{self.sword}")
        ends, last, health, at = self.game.now() + seconds, -9.0, self.look().health, 0
        ways = [(turn, pitch) for pitch in (-30, -55, -10, -75) for turn in (0, 35, -35)]
        while self.game.now() < ends:
            look = self.look()
            if look.entity.startswith("ender_dragon"):
                if self.game.now() - last > 0.64:             # a full swing hits hardest
                    self.p.tap("attack", 0.03)
                    self.swings, last = self.swings + 1, self.game.now()
                self.game.sleep(0.02)
            else:                                             # look for a part of it above the middle
                turn, pitch = ways[at % len(ways)]
                at += 1
                self.p.turn(self.p.toward(0.5, 0, 0.5)[0] + turn, pitch, close=4)
            if health is not None and look.health is not None and look.health <= health - 3:
                self.spot = (self.spot + 1) % len(BESIDE)     # its breath or its head: go around the pillar in the middle
                self.beside()
                health = self.p.last.health
                if health is not None and health <= 9:
                    return
            if look.health is not None and (health is None or look.health > health):
                health = look.health

    def walk(self, x: float, z: float) -> None:
        """Go there, but around the middle."""
        look = self.look()
        (ax, az), (dx, dz) = (look.x, look.z), (x - look.x, z - look.z)
        long = math.hypot(dx, dz)
        part = max(0.0, min(1.0, -(ax * dx + az * dz) / max(1.0, long * long)))
        near = math.hypot(ax + dx * part, az + dz * part)     # how close to the middle the straight way comes
        if near < SAFE - 4 and math.hypot(ax, az) > SAFE - 4 and math.hypot(x, z) > SAFE - 4:
            side = 1 if ax * dz - az * dx < 0 else -1         # the shorter way around
            begin, turn = math.atan2(az, ax), (math.atan2(z, x) - math.atan2(az, ax)) % (2 * math.pi)
            turn = turn if turn <= math.pi else turn - 2 * math.pi
            turn = turn if abs(abs(turn) - math.pi) > 0.05 else side * abs(turn)
            for part in (1 / 3, 2 / 3):
                self.p.go((SAFE + 2) * math.cos(begin + turn * part), (SAFE + 2) * math.sin(begin + turn * part), near=3, seconds=20)
        self.p.go(x, z, near=2.5, seconds=30)

    def beside(self) -> None:
        from .minecraft import Trouble
        try:
            self.p.go(*BESIDE[self.spot], near=0.8, seconds=8)
        except Trouble:
            self.spot = (self.spot + 1) % len(BESIDE)

    def report(self) -> str:
        left = "" if self.left is None else f", the dragon has {self.left * 100:.0f}% left"
        return f"{len(self.gone)} of 10 crystals are gone, {self.shots} arrows shot, {self.swings} sword hits{left}"

    def fight(self, seconds: float) -> str:
        """Crystals first, then the dragon, until it's dead or something is wrong."""
        ends, tried, missing, again = self.game.now() + seconds, {}, 0, False
        self.p.combo("debug.overlay", "b")                    # the outlines make crystals easy to see
        self.p.brave = True
        try:
            while self.game.now() < ends:
                self.p.now = f"fighting the Ender Dragon: {self.report()}"
                if stop := self.trouble():
                    return f"Stopped because {stop}. {self.report()}"
                self.left = self.bar()
                if self.left is None and self.seen_bar:
                    missing += 1
                    if missing >= 4:
                        self.left = 0.0
                        return f"THE ENDER DRAGON IS DEAD! {self.report()}"
                    self.game.sleep(0.8)
                    continue
                missing = 0
                todo = [p for p in pillars() if p not in self.gone and tried.get(p, 0) < 2]
                if todo:
                    look = self.p.last
                    x, z = min(todo, key=lambda p: (tried.get(p, 0), abs(math.atan2(p[0] * look.z - p[1] * look.x, p[0] * look.x + p[1] * look.z))))
                    how = self.break_crystal(x, z)
                    tried[x, z] = tried.get((x, z), 0) + (2 if how in ("caged", "too high") else 1)
                    if how in ("gone", "broken"):
                        self.gone.append((x, z))
                    continue
                if not self.hits and len(self.gone) == PILLARS and not again:  # not one to be seen: the outlines were on, and that switched them off
                    self.p.combo("debug.overlay", "b")
                    again, self.gone, tried = True, [], {}
                    continue
                self.beside()
                self.strike(6)
            return f"Time is up. {self.report()}"
        finally:
            self.p.brave = False
            for what in ("use", "attack", "forward"):
                self.game.hold(what, False)
            self.p.combo("debug.overlay", "b")


def slots(text: str) -> dict[str, int]:
    """"sword 1, bow 2, food 3" as numbers."""
    import re
    return {name: int(n) for name, n in re.findall(r"(sword|axe|bow|food)\D{0,12}([1-9])", text.lower())}


def fight(player: Any, text: str, seconds: float) -> str:
    from .minecraft import Trouble
    have = slots(text)
    if player.see(False).world != "the_end":
        raise Trouble("The dragon lives in the End, and you aren't there yet")
    if "bow" not in have or not {"sword", "axe"} & set(have):
        raise Trouble('Say which hotbar slots to use in text, for example "sword 1, bow 2, food 3"')
    return Hunter(player, have.get("sword") or have["axe"], have["bow"], have.get("food", 0)).fight(seconds)
