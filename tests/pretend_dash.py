"""A pretend Geometry Dash for testing: the real map, but its own physics (a bit heavier, with the real, smaller hitboxes), its own
delays, a crash that stops the screen, and pictures that are drawn a moment late, like on a real monitor. Its clock only runs
while the player waits."""

import numpy as np

from maximus import dashmap

STEP, SPEED, GRAVITY, JUMP, PAD, FALL = 1 / 240, 311.58, 2794.1, 603.7, 864.0, -810.0
SOLID = {i: dashmap.SOLID[i] for i in (1, 2, 3, 4, 6, 7, 40)}
KNOWN = {*SOLID, 8, 39, 103, 9, 12, 13, 35}

TRUE = {8: (6, 12), 39: (6, 6), 103: (4, 8), 9: (9, 10)}


class Pretend:
    def __init__(self, things, size=(640, 360), late=2, press=0.018, delay=0.12, heavier=1.004, stutter=0.0, seed=1):
        self.size, self.s, self.late, self.press_takes, self.delay = size, size[1] / 320, late, press, delay
        self.gravity, self.rng, self.stutter = GRAVITY * heavier, np.random.default_rng(seed), stutter
        self.solid, self.spikes, self.pads, self.portals = {}, {}, {}, []
        for i, x, y in things:
            for kinds, into in ((SOLID, self.solid), (TRUE, self.spikes), ({35: (25, 5)}, self.pads)):
                if i in kinds:
                    w, h = kinds[i]
                    for c in range(int((x - w / 2 - 16) // 30), int((x + w / 2 + 16) // 30) + 1):
                        into.setdefault(c, []).append((x - w / 2, x + w / 2, y - h / 2, y + h / 2))
            if i in (12, 13):
                self.portals.append((x, y, "cube" if i == 12 else "ship"))
        self.end = max([x for i, x, _ in things if i in KNOWN] or [0]) + 100
        self.t, self.ticks, self.stop, self.in_front, self.done = 0.0, 0, False, True, False
        self.want, self.keys, self.holding, self.presses, self.deaths = False, [], False, 0, []
        self.n, self.shown, self.queue = 0, None, []
        high, wide = size[1], size[0]
        self.sky = np.zeros((high, wide * 2, 3), np.uint8)
        self.sky[:] = np.linspace((160, 40, 20), (90, 20, 10), high)[:, None]
        for a in range(0, wide * 2, int(60 * self.s)):        # soft squares that go by slowly
            self.sky[:, a:a + 2] += 12
        self.begin()

    def begin(self):
        self.x, self.y, self.vy, self.mode, self.ground, self.dead, self.waiting = 0.0, 15.0, 0.0, "cube", True, 0.0, self.delay
        self.floor, self.camera, self.passed = 0.0, -90.0, set()

    # -- what a Game does ----------------------------------------------------------------------------------------------------
    def now(self): return self.t
    def let_go(self): return self.stop
    def front(self): return self.in_front
    def frame(self): return self.shown if self.shown is not None else self.draw(), self.n

    def hold(self, down):
        if down != self.want:
            self.want = down
            self.presses += down
            self.keys.append((self.t + self.press_takes, down))

    def sleep(self, seconds):
        self.t += seconds
        while self.ticks * STEP < self.t:
            self.ticks += 1
            self.tick()
            if self.ticks % 4 == 0:                           # 60 pictures a second
                self.queue.append(self.draw())
                if len(self.queue) > self.late and self.rng.random() >= self.stutter:
                    self.shown = self.queue.pop(0)
                    del self.queue[:-self.late]
                    self.n += 1

    # -- the game ------------------------------------------------------------------------------------------------------------
    def tick(self):
        while self.keys and self.keys[0][0] <= self.ticks * STEP:
            self.holding = self.keys.pop(0)[1]
        if self.dead:
            self.dead -= STEP
            if self.dead <= 0:
                self.begin()
            return
        if self.waiting > 0 or self.done:
            self.waiting -= STEP
            return
        self.x += SPEED * STEP
        if self.x > self.end:
            self.done = True
            return
        for p in self.portals:
            if p not in self.passed and abs(self.x - p[0]) < 17 and abs(self.y - p[1]) < 58:
                self.passed.add(p)
                if p[2] != self.mode:
                    self.mode, self.vy, self.ground = p[2], self.vy / 2, False
                    self.floor = max(0.0, (p[1] - 150) // 30 * 30)
        near = lambda what: [b for b in what.get(int(self.x // 30), ()) if b[0] < self.x + 15 and b[1] > self.x - 15]
        if self.mode == "ship":
            pull = (0.5 if self.vy < 0 else 0.4) if self.holding else (-0.48 if self.vy > 0 else -0.32)
            self.vy = min(432.0, max(-345.6, self.vy + pull * self.gravity * STEP))
        else:
            if self.ground and self.holding:
                self.vy, self.ground = JUMP, False
            elif not self.ground:
                self.vy = max(FALL, self.vy - self.gravity * STEP)
            else:
                self.vy = 0.0
        self.y += self.vy * STEP
        for left, right, low, high in near(self.pads):
            if low < self.y + 15 and high > self.y - 15 and self.vy < 700:
                self.vy, self.ground = PAD, False
        tops = [b[3] for b in near(self.solid) if self.y - 15 <= b[3] <= self.y - 5]
        bottom = self.floor if self.mode == "ship" else 0.0
        if self.vy <= 0 and (tops or self.y - 15 <= bottom):
            self.y, self.vy, self.ground = max([*tops, bottom] if self.y - 15 <= bottom else tops) + 15, 0.0, True
        else:
            self.ground = False
        if self.mode == "ship":
            roof = min([b[2] for b in near(self.solid) if self.y + 5 <= b[2] <= self.y + 15] + [self.floor + 300])
            if self.y + 15 >= roof:
                self.y, self.vy = roof - 15, min(0.0, self.vy)
        hit = any(b[2] < self.y + 15 and b[3] > self.y - 15 for b in near(self.spikes)) or \
            any(b[0] < self.x + 4.5 and b[1] > self.x - 4.5 and b[2] < self.y + 4.5 and b[3] > self.y - 4.5 for b in near(self.solid))
        if hit:
            self.dead = 1.0
            self.deaths.append(round(self.x))
        aim = self.floor - 10 if self.mode == "ship" else max(-90.0, self.y - 190)
        self.camera += (aim - self.camera) * 0.03

    # -- the picture -----------------------------------------------------------------------------------------------------------
    def draw(self):
        wide, high = self.size
        s, eye = self.s, max(0.0, self.x - 220)
        slow = int(eye * 0.1 * s) % wide
        out = self.sky[:, slow:slow + wide].copy()
        row = lambda y: int(high - (y - self.camera) * s)
        ground = max(0, min(high, row(0)))
        out[ground:] = (110, 30, 10)
        for a in range(int(-(eye % 60) * s), wide, int(60 * s)):
            out[ground:, max(0, a):max(0, a + 2)] = (150, 60, 40)
        for what, colour in ((self.solid, (0, 0, 0)), (self.spikes, (20, 20, 20))):
            for c in range(int(eye // 30), int((eye + wide / s) // 30) + 1):
                for left, right, low, top in what.get(c, ()):
                    a, b, d, e = int((left - eye) * s), int((right - eye) * s), row(top), row(low)
                    if b > 0 and a < wide and e > 0 and d < high:
                        out[max(0, d):e, max(0, a):b] = (255, 255, 255)
                        out[max(0, d + 1):e - 1, max(0, a + 1):b - 1] = colour
        a, b = int((self.x - eye) * s), row(self.y)
        r = int(15 * s) if self.mode == "cube" else int(9 * s)
        if not self.dead:
            out[max(0, b - r):max(0, b + r), a - int(15 * s):a + int(15 * s)] = (0, 255, 125)
            out[max(0, b - r // 2):max(0, b + r // 2), a - r // 2:a + r // 2] = (255, 255, 0)
        return out


class PretendAny(Pretend):
    """The same screen and the same delays, but it knows every kind of part. The rules are `dashmap`'s, a bit heavier and with the
    real, smaller hitboxes, so his own copy is never exactly right."""

    def __init__(self, things, **how):
        from maximus import dashmap
        self.d, self.map = dashmap, dashmap.Map(things, care=0.0)
        heavier = how.get("heavier", 1.004)
        super().__init__([(o[0], o[1], o[2]) for o in things if o[0] not in (12, 13)], **how)
        self.heavy = heavier
        self.solid, self.spikes = {}, {}
        for o in things:
            for kinds, into in ((dashmap.SOLID, self.solid), (dashmap.SPIKE, self.spikes), ({i: (2 * r, 2 * r) for i, r in dashmap.SAW.items()}, self.spikes)):
                if o[0] in kinds:
                    w, h = kinds[o[0]]
                    into.setdefault(int(o[1] // 30), []).append((o[1] - w / 2, o[1] + w / 2, o[2] - h / 2, o[2] + h / 2))

    def begin(self):
        super().begin()
        self.him, self.at = self.d.begin(), 0

    def tick(self):
        while self.keys and self.keys[0][0] <= self.ticks * self.d.DT:
            self.holding = self.keys.pop(0)[1]
        if self.dead:
            self.dead -= self.d.DT
            if self.dead <= 0:
                self.begin()
            return
        if self.waiting > 0 or self.done:
            self.waiting -= self.d.DT
            return
        if self.at >= self.map.steps - 1:
            self.done = True
            return
        self.him, dead, _ = self.d.step(self.map, self.at, self.him, np.array([self.holding]), heavy=self.heavy)
        self.at += 1
        self.x, self.y = float(self.map.xs[self.at]), float(self.him["y"][0])
        kind = int(self.map.mode_of[self.him["gate"][0]])
        self.mode = "cube" if kind == 0 else "ship"
        if dead[0]:
            self.dead = 1.0
            self.deaths.append(round(self.x))
        floor, room = float(self.map.floor_of[self.him["gate"][0]]), self.d.ROOM[kind]
        self.camera += ((floor - (320 - room) / 2 if kind else max(-90.0, self.y - 190)) - self.camera) * 0.03

    def draw(self):
        out = super().draw()
        return out[:, ::-1].copy() if self.map.mirrored(self.at) else out
