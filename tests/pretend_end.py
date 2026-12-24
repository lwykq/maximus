"""A tiny pretend End: ten pillars with crystals, arrows that fall the way they do in the game, and a dragon that flies, sits and breathes."""

import math

import numpy as np

from maximus import dragon as d
from pretend_minecraft import Pretend


def island(size=62, ground=63, heights=d.HEIGHTS):
    world = {(x, ground, z): "stone" for x in range(-size, size) for z in range(-size, size)}
    for (x, z), high in zip(d.pillars(), heights):
        r = d.wide(high)
        for a in range(-r, r + 1):
            for b in range(-r, r + 1):
                if a * a + b * b <= r * r + 1:
                    for y in range(ground + 1, high + 1):
                        world[x + a, y, z + b] = "stone"
    for y in range(ground + 1, ground + 5):                   # the bedrock pillar in the middle
        world[0, y, 0] = "bedrock"
    return world


class PretendEnd(Pretend):
    def __init__(self, letters, icons, heights=d.HEIGHTS, bow=2, sword=1, shaky=0.0075, seed=1, **more):
        super().__init__(letters, icons, island(heights=heights), **{"at": (30.5, 64.0, 0.5), "size": (800, 500), "scale": 1, **more})
        self.sky = (self.noise * 0.2).astype(np.uint8)
        self.crystals = {p: h for p, h in zip(d.pillars(), heights)}
        self.bow, self.sword, self.shaky, self.rng = bow, sword, shaky, np.random.default_rng(seed)
        self.drawn, self.arrows, self.flying = None, 0, []
        self.dragon, self.sits, self.since, self.hurt, self.breath = 200.0, False, 0.0, 0.0, True
        self.boxes, self.cut = False, -9.0

    def hold(self, what, down):
        was = what in self.held
        super().hold(what, down)
        if what == "use" and down and not was and self.slot == self.bow:
            self.drawn = self.t
        if what == "use" and not down and was and self.drawn is not None:
            if self.t - self.drawn >= 1.0:
                self.loose()
            self.drawn = None
        if what == "attack" and down and not was and self.near_dragon() and self.t - self.cut > 0.55:
            self.cut = self.t
            self.dragon -= 2.75 if self.slot == self.sword else 0.5
            self.hurt += 2.75

    def loose(self):
        self.arrows += 1
        yaw, up = math.radians(self.yaw + self.rng.normal(0, 57.3 * self.shaky)), -self.pitch + self.rng.normal(0, 57.3 * self.shaky)
        far, high = d.arc(up)
        for i in range(len(far) - 1):
            for part in np.linspace(0, 1, 12):
                along, y = far[i] + (far[i + 1] - far[i]) * part, high[i] + (high[i + 1] - high[i]) * part + self.y + 1.62
                x, z = self.x - math.sin(yaw) * along, self.z + math.cos(yaw) * along
                for p, h in list(self.crystals.items()):
                    if abs(x - p[0] - .5) < 1 and abs(z - p[1] - .5) < 1 and h + 1 < y < h + 3 and h not in d.CAGED:
                        self.flying.append((self.t + i / 20, p))
                        return
                if self.at(x, y, z) == "stone":
                    return

    def near_dragon(self):
        """Is a part of it in the crosshair? Its body is a big box above the middle."""
        if not self.sits or self.dragon <= 0:
            return False
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        way = (-math.sin(yaw) * math.cos(pitch), -math.sin(pitch), math.cos(yaw) * math.cos(pitch))
        return any(abs(self.x + way[0] * s - .5) < 2.5 and 67 < self.y + 1.62 + way[1] * s < 70 and abs(self.z + way[2] * s - .5) < 2.5 for s in np.arange(0, 3, 0.1))

    def near_mob(self):
        return self.near_dragon()

    def tick(self, dt):
        super().tick(dt)
        for when, p in list(self.flying):
            if self.t >= when:
                self.crystals.pop(p, None)
                self.flying.remove((when, p))
        self.since += dt
        if self.sits and (self.hurt >= 50 or self.since > 25) or not self.sits and self.since > 9:
            self.sits, self.since, self.hurt = not self.sits, 0.0, 0.0
        if self.dragon > 0:
            away = math.hypot(self.x, self.z)
            if self.sits and self.breath and self.since > 4 and 4.5 < away < 14:
                self.health = max(0, self.health - 2 * dt)
            if not self.sits and any(h not in d.CAGED for h in self.crystals.values()):
                self.dragon = min(200, self.dragon + 2 * dt)
        self.health = min(20, self.health + dt / 4) if self.food >= 18 and self.health > 0 else self.health

    def words(self):
        left, right = super().words()
        self.entity = "ender_dragon" if self.near_dragon() else ""
        right = [w.replace("minecraft:zombie", "minecraft:ender_dragon") for w in right]
        return [w.replace("minecraft:overworld", "minecraft:the_end") for w in left], right

    def grab(self):
        out = self.sky.copy()                                 # the crystals first, because the game writes over them
        hunter = d.Hunter.__new__(d.Hunter)
        hunter.game = self
        eye = type("At", (), {"x": self.x, "y": self.y, "z": self.z, "yaw": self.yaw, "pitch": self.pitch})
        for (x, z), h in self.crystals.items() if self.boxes else ():
            ends = [hunter.where(x + .5 + a, h + b, z + .5 + c, eye, out.shape) for a in (-1, 1) for b in (1, 3) for c in (-1, 1)]
            if all(ends):
                a, b = int(min(e[0] for e in ends)), int(max(e[0] for e in ends))
                c, e = int(min(e[1] for e in ends)), int(max(e[1] for e in ends))
                if a > 0 and c > 0 and b < out.shape[1] - 2 and e < out.shape[0] - 2:
                    out[c:e + 1, a:b + 1] = np.where((np.arange(c, e + 1) % 5 == 0)[:, None, None], 120, out[c:e + 1, a:b + 1])
                    out[c:c + 2, a:b + 2] = out[e:e + 2, a:b + 2] = out[c:e + 2, a:a + 2] = out[c:e + 2, b:b + 2] = 255
        self.noise = out
        out = super().grab()
        if self.dragon > 0:
            left, g = self.size[0] // self.scale // 2 - 91, self.scale
            for n, (dark, bright) in enumerate((((30, 0, 38), (58, 0, 74)), ((57, 0, 73), (184, 0, 236)), ((44, 0, 57), (144, 0, 185)), ((57, 0, 73), (109, 0, 140)), ((30, 0, 38), (58, 0, 74)))):
                out[(12 + n) * g:(13 + n) * g, left * g:(left + 182) * g] = dark
                out[(12 + n) * g:(13 + n) * g, left * g:(left + int(182 * self.dragon / 200)) * g] = bright
        return out
