"""Building by hand in Minecraft: walk up, take the block, aim at the side of another one, click, and look whether it is there.
For high parts he flies in creative, and in survival he jumps up on blocks under his feet and digs them away again afterwards.
"""

from __future__ import annotations

import math
from collections import deque
from typing import TYPE_CHECKING, Iterator

if TYPE_CHECKING:
    from .minecraft import Player

EYES = 1.62
REACH = 4.3                               # a bit less than the game allows
MOST = 1500
SIDES = ((0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1), (0, 1, 0))
Cell = tuple[int, int, int]


def plan(text: str) -> dict[Cell, int]:
    """Each line: slot x y z, or slot x y z x2 y2 z2 for a whole box. Slot 0 leaves a hole, such as a door in a wall."""
    cells: dict[Cell, int] = {}
    for line in text.replace(";", "\n").splitlines():
        if not (words := line.split("#")[0].replace(",", " ").split()):
            continue
        try:
            slot, *n = (math.floor(float(w)) for w in words)
        except ValueError:
            raise ValueError(f"lay needs numbers: slot x y z, or slot x y z x2 y2 z2. This isn't: {line[:60]}") from None
        if len(n) not in (3, 6) or not 0 <= slot <= 9:
            raise ValueError(f"lay needs: slot x y z, or slot x y z x2 y2 z2, with a hotbar slot from 1 to 9. This isn't: {line[:60]}")
        a, b = n[:3], n[-3:]
        if math.prod(abs(p - q) + 1 for p, q in zip(a, b)) > 20 * MOST:
            raise ValueError("That box is far too big to build by hand")
        for x in range(min(a[0], b[0]), max(a[0], b[0]) + 1):
            for y in range(min(a[1], b[1]), max(a[1], b[1]) + 1):
                for z in range(min(a[2], b[2]), max(a[2], b[2]) + 1):
                    if slot:
                        cells[x, y, z] = slot
                    else:
                        cells.pop((x, y, z), None)
    if not cells:
        raise ValueError("lay needs text with what goes where")
    if len(cells) > MOST:
        raise ValueError(f"That's {len(cells)} blocks. By hand at most {MOST} at a time, so split it up or make it smaller.")
    return cells


class Builder:
    def __init__(self, him: "Player", spare: int = 0):
        self.him, self.spare = him, spare                     # the slot with blocks to climb on
        self.cells: dict[Cell, int] = {}                      # what goes where
        self.solid: set[Cell] = set()                         # what he knows is there
        self.wrong: set[tuple[Cell, Cell]] = set()            # (block, side) that turned out not to work
        self.bad: set[tuple[Cell, Cell]] = set()      # (block, where he stood) that didn't work out
        self.ground = 0
        self.flying = False
        self.tower: list[Cell] = []
        self.towers: list[list[Cell]] = []                    # the ones he jumped off
        self.climbed: set[tuple[int, ...]] = set()            # where he already got up on it
        self.slot = 0

    # -- the way there -------------------------------------------------------------------------------------------------------
    def fits(self, x: int, h: int, z: int) -> bool:
        """Is there room for him? Flying he can't keep his height to the inch, so he needs one more above his head."""
        return not any(self.is_solid((x, k, z)) for k in range(h, h + (3 if self.flying else 2)))

    def steps(self, at: Cell) -> Iterator[Cell]:
        """Where he can get to from there in one go: flying in any direction, walking with a jump up or a drop of three."""
        x, h, z = at
        if self.flying:
            yield from (c for c in ((x + dx, h + dy, z + dz) for dx, dy, dz in SIDES) if self.fits(*c))
            return
        for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            to = x + dx, z + dz
            if self.fits(to[0], h, to[1]):
                low = next((k for k in range(h, h - 4, -1) if self.is_solid((to[0], k - 1, to[1]))), None)
                if low is not None:
                    yield to[0], low, to[1]
            elif self.fits(to[0], h + 1, to[1]) and not self.is_solid((x, h + 2, z)):
                yield to[0], h + 1, to[1]

    def here(self) -> Cell:
        look = self.him.last
        return math.floor(look.x), math.floor(look.y + 0.01), math.floor(look.z)

    def ways(self) -> dict[Cell, Cell | None]:
        """Every place he can get to around what he built, and the one before it on the way."""
        start = self.here()
        every = [*self.solid, start]
        box = [(min(c[k] for c in every) - 6, max(c[k] for c in every) + 6) for k in range(3)]
        came: dict[Cell, Cell | None] = {start: None}
        todo = deque([start])
        while todo:
            at = todo.popleft()
            for to in self.steps(at):
                if to not in came and all(low <= v <= high for v, (low, high) in zip(to, box)):
                    came[to] = at
                    todo.append(to)
        return came

    def straight(self, a: Cell, b: Cell) -> bool:
        """Can he go there in one line, with room for his shoulders and a floor under his feet?"""
        if a[1] != b[1]:
            return False
        far = max(1, int(math.dist(a, b) / 0.15))
        for i in range(far + 1):
            x, z = (a[k] + .5 + (b[k] - a[k]) * i / far for k in (0, 2))
            if not self.flying and not self.is_solid((math.floor(x), a[1] - 1, math.floor(z))):
                return False
            if not all(self.fits(math.floor(x + sx), a[1], math.floor(z + sz)) for sx in (-.38, .38) for sz in (-.38, .38)):
                return False
        return True

    def travel(self, goal: Cell) -> None:
        him = self.him
        him.see()
        came, path = self.ways(), [goal]
        if goal not in came:
            raise self.trouble("I built myself in. Leave a door open, or let me start on the other side.")
        while came[path[-1]]:
            path.append(came[path[-1]])
        path.reverse()
        i = 0
        while i < len(path) - 1:
            j = next(j for j in range(len(path) - 1, i, -1) if j == i + 1 or self.straight(path[i], path[j]))
            if self.flying and path[j][1] != path[i][1]:
                while j < len(path) - 1 and path[j + 1][0] == path[i][0] and path[j + 1][2] == path[i][2]:
                    j += 1                                    # all the way up or down at once
                self.height(self.air(path[j]))
            elif self.flying:
                self.height(self.air(path[j]))
                self.glide(path[j][0] + .5, path[j][2] + .5)
            else:
                him.go(path[j][0] + .5, path[j][2] + .5, near=0.25, seconds=20)
            i = j
        if not self.flying:
            him.landed()

    @staticmethod
    def air(at: Cell) -> float:
        """How high he hovers there: touching the ground would end the flight."""
        return at[1] + 0.45

    # -- working it out ------------------------------------------------------------------------------------------------------
    def is_solid(self, c: Cell) -> bool:
        return c in self.solid or c[1] < self.ground

    def clear(self, eye: tuple[float, float, float], to: tuple[float, float, float], last: Cell) -> bool:
        """Is there nothing between his eyes and that spot?"""
        far = math.dist(eye, to)
        for i in range(1, int(far / 0.12)):
            k = i * 0.12 / far
            c = tuple(math.floor(a + (b - a) * k) for a, b in zip(eye, to))
            if c != last and self.is_solid(c):
                return False
        return True

    def face(self, cell: Cell, feet: tuple[float, float, float]) -> tuple[Cell, tuple[float, float, float]] | None:
        """The block to click on so that a new one appears in this place, and where on it."""
        eye = (feet[0], feet[1] + EYES, feet[2])
        if abs(cell[0] + .5 - feet[0]) < .82 and abs(cell[2] + .5 - feet[2]) < .82 and feet[1] - 1 < cell[1] < feet[1] + 1.85:
            return None                                       # he is standing in it
        for side in SIDES:
            on = tuple(c + s for c, s in zip(cell, side))
            if not self.is_solid(on) or (on, side) in self.wrong:
                continue
            spot = tuple(c + .5 + s * .5 for c, s in zip(cell, side))
            facing = sum((e - p) * -s for e, p, s in zip(eye, spot, side))
            if facing > 0.12 * max(1.0, math.dist(eye, spot)) and math.dist(eye, spot) <= REACH and self.clear(eye, spot, on):
                return on, spot
        return None

    def order(self, cells: list[Cell], feet: tuple[float, float, float]) -> list[Cell]:
        """Everything he can do from there, far ones first so he doesn't build in front of himself."""
        eye, done, left = (feet[0], feet[1] + EYES, feet[2]), [], sorted(cells, key=lambda c: -math.dist((c[0] + .5, c[1] + .5, c[2] + .5), feet))
        left = [c for c in left if math.dist((c[0] + .5, c[1] + .5, c[2] + .5), eye) < REACH + 0.9]
        known, more = set(self.solid), True
        while more and left:
            more = False
            for c in list(left):
                if self.face(c, feet):
                    left.remove(c)
                    done.append(c)
                    self.solid.add(c)
                    more = True
                    if len(done) % 6 == 0:
                        break                                 # start again at the far end now and then
        self.solid = known
        return done

    def spot(self, layer: list[Cell]) -> tuple[Cell, Cell, list[Cell]] | None:
        """Where to stand for as many of these as possible: the place, where the way there ends, and what he can do from it."""
        look = self.him.last
        if can := [c for c in self.order(layer, (look.x, look.y, look.z)) if (c, self.here()) not in self.bad]:
            return self.here(), self.here(), can              # some more from right where he is
        on_it = self.here()[1] > self.ground + 1 and any(self.is_solid((x, h - 1, z)) and h >= self.here()[1] - 1 for x, h, z in self.steps(self.here()))
        if not self.flying and (on_it or not self.tower) and (found := self.best(layer)):
            return found
        if self.flying:
            return self.best(layer)
        self.back_down()
        if found := self.best(layer):
            return found
        return self.best(layer) if self.get_on(layer) else None

    def best(self, layer: list[Cell]) -> tuple[Cell, Cell, list[Cell]] | None:
        look, ways, best = self.him.last, self.ways(), None
        near = min(layer, key=lambda c: math.dist((c[0] + .5, c[2] + .5), (look.x, look.z)))
        lows: dict[tuple[int, int], list[int]] = {}
        for x, h, z in ways:
            if abs(x - near[0]) < 5 and abs(z - near[2]) < 5 and (24 if self.spare else 6) > near[1] - h > -6:
                lows.setdefault((x, z), []).append(h)
        for (x, z), heights in lows.items():
            tries = {(h, h) for h in heights}
            if self.spare and not self.flying and not self.tower:      # up on blocks of his own, which mustn't be where others belong
                for h in heights:
                    for feet in range(h + 1, near[1] + 2):
                        if self.is_solid((x, feet + 1, z)) or (x, feet - 1, z) in self.cells:
                            break
                        tries.add((h, feet))
            for h, feet in tries:
                if not -3 < feet - near[1] < 3 and feet != h:
                    continue
                at = (x, feet, z)
                can = [c for c in self.order(layer, self.feet(at)) if (c, at) not in self.bad]
                if can:
                    worth = min(len(can), 16) - 0.4 * math.dist((x + .5, z + .5), (look.x, look.z)) - 0.3 * abs(feet - look.y) - 1.5 * (feet - h)
                    if best is None or worth > best[0]:
                        best = (worth, at, (x, h, z), can)
        return best and best[1:]

    def get_on(self, layer: list[Cell]) -> bool:
        """A wide roof can only be done from on top of it: a little tower beside it, and then step across."""
        if not self.spare or self.tower:
            return False
        look, y, best = self.him.last, layer[0][1], None
        for x, h, z in self.ways():
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                for top in (y, y - 1, y + 1, y - 2):
                    if top <= h or not self.is_solid((x + dx, top - 1, z + dz)) or not self.fits(x + dx, top, z + dz):
                        continue
                    if any((x, k, z) in self.cells or self.is_solid((x, k, z)) for k in range(h, top + 2)) or (x, h, z, top) in self.climbed:
                        continue
                    cost = math.dist((x, z), (look.x, look.z)) + 2 * (top - h)
                    if best is None or cost < best[0]:
                        best = (cost, (x, top, z), (x, h, z))
                    break
        if not best:
            return False
        _, at, foot = best
        self.climbed.add((*foot, at[1]))
        self.stand(at, foot)
        return True

    def feet(self, at: Cell) -> tuple[float, float, float]:
        return at[0] + .5, self.air(at) if self.flying else float(at[1]), at[2] + .5

    # -- getting there -----------------------------------------------------------------------------------------------------------
    def take_off(self) -> bool:
        """Only creative can fly. Hearts on the screen mean it isn't that."""
        him = self.him
        if him.last.health is not None:
            return False
        for _ in range(2):
            him.tap("jump", 0.08)
            him.game.sleep(0.08)
        him.game.sleep(0.8)
        return not self.grounded()

    def grounded(self) -> bool:
        """Did he touch the ground? That ends flying."""
        look = self.him.see()
        return abs(look.y - round(look.y)) < 0.01 and any(self.is_solid((math.floor(look.x + dx), round(look.y) - 1, math.floor(look.z + dz))) for dx in (-.3, .3) for dz in (-.3, .3))

    def glide(self, x: float, z: float) -> None:
        """Fly there at this height. He slides a long way after letting go, so he brakes with the other key in time."""
        him, game, push = self.him, self.him.game, 20.6                  # how fast flying speeds up, in blocks per second, per second
        for _ in range(8):
            look = him.see()
            away = math.hypot(x - look.x, z - look.z)
            if away < 0.25:
                return
            yaw = math.degrees(math.atan2(-(x - look.x), z - look.z))
            way = (x - look.x) / away, (z - look.z) / away
            if away > 0.6 or abs(math.cos(math.radians(yaw - look.yaw))) < 0.9:
                him.turn(yaw, 20, close=1.5)
                back = 1
            else:
                back = 1 if math.cos(math.radians(yaw - look.yaw)) > 0 else -1       # just a bit, so without turning around
            speed, seen, key, ends, stuck = 0.0, [], "", game.now() + 1.5 + away / 3, game.now() + 0.6
            try:
                while (now := game.now()) < ends:
                    look = him.see()
                    left = (x - look.x) * way[0] + (z - look.z) * way[1]
                    seen = [s for s in seen if now - s[0] < 0.13] + [(now, left)]
                    speed = (seen[0][1] - left) / (now - seen[0][0]) if now - seen[0][0] > 0.03 else 0.0
                    if abs(speed) > 0.7:
                        stuck = now + 0.4
                    if abs(speed) < 1.2 and abs(left - speed / 1.89) < 0.12 or now > stuck:
                        break                                 # he will slide to a stop right there, or he is against a wall
                    want = math.copysign(min(10.0, math.sqrt(1.1 * push * max(0.0, abs(left) - 0.05))), left)
                    pull = want - speed
                    new = "" if abs(pull) < 0.7 else "forward" if pull * back > 0 else "back"
                    if new != key:
                        if key:
                            game.hold(key, False)
                        if new:
                            game.hold(new, True)
                        key = new
                        if key:
                            game.sleep(0.045)                 # the game looks at the keys 20 times a second
                    game.sleep(0.006)
            finally:
                for what in ("forward", "back"):
                    game.hold(what, False)
            game.sleep(0.12 + min(0.4, abs(speed) * 0.35))
            if self.grounded():
                self.take_off()
                self.height(self.air(self.here()))

    def height(self, y: float) -> None:
        him, game = self.him, self.him.game
        for _ in range(8):
            off = y - him.see().y
            if abs(off) < 0.35:
                return
            key, ends, before = ("jump" if off > 0 else "sneak"), game.now() + max(0.8, abs(off) / 4), him.last.y
            game.hold(key, True)
            try:
                while abs(y - him.see().y) > min(0.9, abs(y - before) * 0.4) and (y - him.last.y) * off > 0 and game.now() < ends:
                    game.sleep(0.01)
            finally:
                game.hold(key, False)
            game.sleep(0.2)
            if off > 0.6 and self.grounded():
                self.take_off()
            elif abs(him.see().y - before) < 0.1:
                return                                        # something is in the way

    def centre(self, x: float, z: float) -> None:
        """Sneak to the very middle, so his head doesn't bump into something beside him."""
        him, game, best = self.him, self.him.game, math.inf
        him.see()
        if math.hypot(x - him.last.x, z - him.last.z) < 0.12:
            return
        him.turn(math.degrees(math.atan2(-(x - him.last.x), z - him.last.z)), 60)
        ends = game.now() + 1.2
        for what in ("sneak", "forward"):
            game.hold(what, True)
        try:
            while (away := math.hypot(x - him.see().x, z - him.last.z)) > 0.06 and away < best + 0.02 and game.now() < ends:
                best = min(best, away)
                game.sleep(0.01)
        finally:
            for what in ("forward", "sneak"):
                game.hold(what, False)

    def climb(self, feet: int) -> None:
        """Jump, and put a block under himself."""
        him, game = self.him, self.him.game
        self.hold(self.spare)
        while (base := math.floor(him.landed().y + .01)) < feet:
            him.turn(him.last.yaw, 89.5)
            under = (math.floor(him.last.x), base, math.floor(him.last.z))
            for _ in range(3):
                game.hold("jump", True)
                ends = game.now() + 0.7
                while him.see().y < base + 1.02 and game.now() < ends:
                    game.sleep(0.004)
                game.hold("jump", False)
                him.tap("use", 0.04)
                if him.landed().y > base + 0.9:
                    break
            else:
                raise self.trouble(f"I can't get higher here. Are there blocks to climb on in slot {self.spare}?")
            self.solid.add(under)
            self.tower.append(under)

    def back_down(self) -> None:
        """Dig away what he climbed on, standing on it. From a roof he goes back to it first."""
        him = self.him
        if not self.tower:
            return
        x, y, z = self.tower[-1]
        him.see()
        if self.here() != (x, y + 1, z):
            if (x, y + 1, z) not in self.ways():              # he jumped off, so that one is for later
                self.towers.append(self.tower)
                self.tower = []
                return
            self.travel((x, y + 1, z))
        self.centre(x + .5, z + .5)                           # or a roof beside him would hold him up
        while self.tower:
            block = self.tower.pop()
            him.turn(him.last.yaw, 89.5)
            if him.last.block == block:
                him.mine(*block, maybe=True)
                him.landed()
                self.solid.discard(block)

    def tidy_up(self) -> None:
        """Towers he jumped off: from the ground, the top block first."""
        him = self.him
        for tower in self.towers:
            for block in tower[::-1]:
                middle = tuple(v + .5 for v in block)
                him.see()
                near = sorted((w for w in self.ways() if math.dist(middle, (w[0] + .5, w[1] + EYES, w[2] + .5)) < REACH), key=lambda w: math.dist(w, self.here()))
                for place in near:
                    if self.clear((place[0] + .5, place[1] + EYES, place[2] + .5), middle, block) and place[:1] + place[2:] != block[:1] + block[2:]:
                        self.travel(place)
                        if him.look_at(*middle).block == block:
                            him.mine(*block, maybe=True)
                            self.solid.discard(block)
                        break
        self.towers = []

    def stand(self, at: Cell, foot: Cell) -> None:
        look, (x, y, z) = self.him.see(), self.feet(at)
        if math.hypot(x - look.x, z - look.z) < 0.4 and abs(y - look.y) < (0.42 if self.flying else 0.3):
            return
        self.travel(foot)
        if self.flying:
            self.glide(x, z)
            self.height(y)
        elif at[1] > foot[1]:
            self.centre(x, z)
            self.climb(at[1])

    # -- one block ----------------------------------------------------------------------------------------------------------------
    def hold(self, slot: int) -> None:
        if slot != self.slot:
            self.him.tap(f"hotbar.{slot}")
            self.slot = slot

    def lands(self, on: Cell) -> Cell | None:
        """Where a block would appear if he clicked now: it depends on which side of the other one he really looks at."""
        look = self.him.last
        yaw, pitch = math.radians(look.yaw), math.radians(look.pitch)
        way = -math.sin(yaw) * math.cos(pitch), -math.sin(pitch), math.cos(yaw) * math.cos(pitch)
        enter, leave, side = 0.0, math.inf, None
        for k, (e, d) in enumerate(zip((look.x, look.y + EYES, look.z), way)):
            if abs(d) < 1e-6:
                if not on[k] <= e <= on[k] + 1:
                    return None
                continue
            a, b = sorted(((on[k] - e) / d, (on[k] + 1 - e) / d))
            if a > enter:
                enter, side = a, tuple((-1 if d > 0 else 1) * (n == k) for n in range(3))
            leave = min(leave, b)
        return tuple(o + s for o, s in zip(on, side)) if side and enter < leave else None

    def put(self, cell: Cell, slot: int) -> bool:
        him = self.him
        self.hold(slot)
        for _ in range(4):
            look = him.last
            found = self.face(cell, (look.x, look.y, look.z))
            if not found:
                return False
            on, spot = found
            look = him.look_at(*spot)
            if look.block == cell:
                if not self.soft(look.name):
                    return True                               # there is something already
                him.mine(*cell, maybe=True)                   # grass or a flower
                continue
            if look.block != on:
                if look.block and look.block != on:
                    self.solid.add(look.block)
                self.wrong.add((on, tuple(o - c for o, c in zip(on, cell))))
                continue
            if self.lands(on) != cell:
                him.turn(*him.toward(*spot), close=0.15)
                if self.lands(on) != cell or him.last.block != on:
                    self.wrong.add((on, tuple(o - c for o, c in zip(on, cell))))
                    continue
            him.tap("use", 0.05)
            ends = him.game.now() + 0.35
            while him.game.now() < ends:
                if him.see().block == cell:
                    return True
                him.game.sleep(0.01)
            if (odd := him.last.block) and odd != on and odd not in self.solid and odd[1] >= self.ground and sum(abs(a - b) for a, b in zip(odd, on)) == 1:
                him.mine(*odd, maybe=True)                    # it went to the wrong place
        return False

    @staticmethod
    def soft(name: str) -> bool:
        from .minecraft import SOFT
        return bool(SOFT.search(name)) and not name.endswith("_leaves")

    @staticmethod
    def trouble(text: str) -> Exception:
        from .minecraft import Trouble
        return Trouble(text)

    def build(self, text: str, seconds: float) -> str:
        him = self.him
        try:
            cells = self.cells = plan(text)
        except ValueError as exc:
            raise self.trouble(str(exc)) from None
        look = him.landed()
        self.ground = min(math.floor(look.y + 0.01), min(c[1] for c in cells))
        if min(c[1] for c in cells) > math.floor(look.y + 0.01) + 1:
            raise self.trouble(f"Nothing holds the lowest blocks up: they start at {min(c[1] for c in cells)} and the ground is at {math.floor(look.y + 0.01)}.")
        if max(c[1] for c in cells) > self.ground + 1:
            self.flying = self.take_off()
        ends, done, failed, gave_up = him.game.now() + seconds, 0, [], ""
        try:
            for y in sorted({c[1] for c in cells}):
                layer = [c for c in cells if c[1] == y]
                tries = 0
                while layer:
                    him.now = f"building by hand: {done} of {len(cells)} blocks are up"
                    if him.game.now() > ends:
                        gave_up = "The time was up."
                    elif him.heard and him.heard():
                        gave_up = "Stopped here because the user said something."
                    if gave_up:
                        break
                    him.see()
                    if not (found := self.spot(layer)):
                        break
                    at, foot, can = found
                    if at != self.here():
                        self.stand(at, foot)
                    before = len(layer)
                    for cell in can:
                        if self.put(cell, cells[cell]):
                            self.solid.add(cell)
                            layer.remove(cell)
                            done += 1
                        else:
                            self.bad.add((cell, at))
                            self.wrong.clear()                # from somewhere else that side may be fine
                        if him.heard and him.heard() or him.game.now() > ends:
                            break
                    tries = 0 if len(layer) < before else tries + 1
                    if tries > 12:
                        break
                failed += layer
                if gave_up:
                    failed += [c for c in cells if c[1] > y]
                    break
        finally:
            him.now = ""
        self.back_down()
        self.tidy_up()
        if self.flying:
            for _ in range(2):
                him.tap("jump", 0.06)
                him.game.sleep(0.07)
        said = f"built {done} of {len(cells)} blocks by hand"
        if failed:
            higher = max(c[1] for c in failed) > self.ground + 1 and not self.flying and not self.spare and not gave_up
            said += f". {gave_up or 'I could not reach the rest.'} Missing: " + ", ".join(" ".join(map(str, c)) for c in failed[:12]) + (" and more" if len(failed) > 12 else "")
            said += ". Give n, a slot with blocks to climb on, for the high parts" if higher else ""
        return said
