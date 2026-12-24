"""A tiny pretend Minecraft: blocks, gravity, digging and the F3 screen drawn with the real letters. Its clock only runs when
the player waits, so a long walk takes a moment to test."""

import math

import numpy as np

SOLID = ("stone", "dirt", "grass_block", "oak_log", "oak_leaves", "iron_ore", "bedrock", "planks", "coal_ore")
TIME = {"stone": .5, "dirt": .3, "grass_block": .3, "oak_log": .8, "oak_leaves": .25, "iron_ore": .8, "coal_ore": .8, "planks": .6, "bedrock": 1e9}


class Pretend:
    fov = 70.0

    def __init__(self, letters, icons, blocks, at=(0.5, 64.0, 0.5), size=(440, 270), scale=1, turn=0.15, real_turn=None):
        self.letters, self.icons, self.blocks = letters, icons, dict(blocks)
        self.x, self.y, self.z = at
        self.yaw, self.pitch, self.fall = 0.0, 0.0, 0.0
        self.scale, self.size, self.turn_size, self.real_turn = scale, size, turn, real_turn or turn
        self.held, self.t, self.health, self.food = set(), 0.0, 20, 20
        self.f3, self.menu, self.single, self.in_front, self.stop = True, False, True, True, False
        self.dug, self.broken, self.pressed, self.entity, self.slot_food = None, [], [], "", 3
        self.slot, self.eating, self.looks = 1, 0.0, 0
        self.mob, self.mob_health, self.hit_at, self.boxes, self.combo = None, 20, -9, False, False
        self.creative, self.flies, self.jumped, self.drift, self.hotbar, self.placed = False, False, -9.0, [0.0, 0.0], {}, []
        self.noise = np.random.default_rng(1).integers(0, 200, (size[1], size[0], 3), dtype=np.uint8)

    # -- what a Game does ------------------------------------------------------------------------------------------------
    def front(self): return self.in_front
    def let_go(self): return self.stop
    def now(self): return self.t

    def hold(self, what, down):
        if (what in self.held) == down:
            return
        (self.held.add if down else self.held.discard)(what)
        if down:
            self.pressed.append(what)
            if what == "b" and "debug.overlay" in self.held:
                self.boxes, self.combo = not self.boxes, True
            if what == "attack" and self.near_mob() and self.t - self.hit_at > 0.4:
                self.mob_health, self.hit_at = self.mob_health - 7, self.t
            if what == "use" and self.hotbar:
                self.put()
            if what == "jump" and self.creative:
                self.flies, self.jumped = (not self.flies, -9.0) if self.t - self.jumped < 0.3 else (self.flies, self.t)
            if what.startswith("hotbar."):
                self.slot = int(what[7:])
        elif what == "debug.overlay" and not self.menu:
            self.f3, self.combo = self.f3 if self.combo else not self.f3, False

    def put(self):
        last = None
        for spot, _ in self.line(4.5):
            if self.blocks.get(spot, "") in SOLID:
                if last and self.hotbar.get(self.slot):
                    self.blocks[last] = self.hotbar[self.slot]
                    if self.free(self.x, self.y, self.z):
                        self.placed.append(last)
                    else:
                        del self.blocks[last]                 # nobody can build into themselves
                return
            last = spot

    def esc(self): self.menu = not self.menu

    def move(self, dx, dy):
        if not self.menu:
            self.yaw = (self.yaw + dx * self.real_turn + 180) % 360 - 180
            self.pitch = max(-90, min(90, self.pitch + dy * self.real_turn))

    def sleep(self, seconds):
        for _ in range(max(1, round(seconds / 0.01))):
            self.tick(0.01)

    # -- the world ----------------------------------------------------------------------------------------------------------
    def at(self, x, y, z):
        return self.blocks.get((math.floor(x), math.floor(y), math.floor(z)), "")

    def free(self, x, y, z):
        return not any(self.at(x + a, y + h, z + b) in SOLID for a in (-.3, .3) for b in (-.3, .3) for h in (0, .9, 1.79))

    def line(self, far=20):
        """Every place his look goes through and how far away it starts, worked out exactly like the game does."""
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        d = (-math.sin(yaw) * math.cos(pitch), -math.sin(pitch), math.cos(yaw) * math.cos(pitch))
        eye = (self.x, self.y + 1.62, self.z)
        spot = [math.floor(v) for v in eye]
        way = [1 if v > 0 else -1 for v in d]
        each = [abs(1 / v) if v else math.inf for v in d]
        after = [((s + (w > 0)) - e) / v if v else math.inf for s, w, e, v in zip(spot, way, eye, d)]
        t = 0.0
        while t < far:
            yield tuple(spot), t
            k = after.index(min(after))
            t = after[k]
            spot[k] += way[k]
            after[k] += each[k]

    def ray(self):
        fluid = None
        for spot, far in self.line():
            name = self.blocks.get(spot, "")
            if name in ("water", "lava") and not fluid:
                fluid = (spot, name)
            if name in SOLID:
                return spot, name, far, fluid
        return None, "", 20, fluid

    def seen_mob(self):
        """Where the creature is on screen: right and up of the middle, and how far away. None if it isn't in view."""
        if not self.mob or self.mob_health <= 0:
            return None
        dx, dy, dz = self.mob[0] - self.x, self.mob[1] + 1 - self.y - 1.62, self.mob[2] - self.z
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        ahead = (-math.sin(yaw) * dx + math.cos(yaw) * dz) * math.cos(pitch) - math.sin(pitch) * dy
        right = -math.cos(yaw) * dx - math.sin(yaw) * dz
        up = (-math.sin(yaw) * dx + math.cos(yaw) * dz) * math.sin(pitch) + math.cos(pitch) * dy
        return (right / ahead, up / ahead, math.hypot(dx, dz)) if ahead > 0.2 else None

    def near_mob(self):
        seen = self.seen_mob()
        return bool(seen and seen[2] < 3 and abs(seen[0]) * seen[2] < .35 and abs(seen[1]) * seen[2] < .9)

    def tick(self, dt):
        self.t += dt
        if self.menu:
            return
        if self.flies:
            return self.fly(dt)
        wet = self.at(self.x, self.y + .4, self.z) in ("water", "lava")
        if self.at(self.x, self.y + .2, self.z) == "lava":
            self.health = max(0, self.health - 4 * dt)
        speed = (5.6 if "sprint" in self.held else 1.3 if "sneak" in self.held else 4.3) * (0.5 if wet else 1)
        way = ("forward" in self.held) - ("back" in self.held)
        yaw = math.radians(self.yaw)
        for axis, step in (("x", -math.sin(yaw) * way * speed * dt), ("z", math.cos(yaw) * way * speed * dt)):
            new = {"x": self.x, "y": self.y, "z": self.z, axis: getattr(self, axis) + step}
            if self.free(**new):
                setattr(self, axis, new[axis])
        ground = not self.free(self.x, self.y - .02, self.z)
        if "jump" in self.held and (ground or wet):
            self.fall = 3.0 if wet else 8.4
        self.fall = max(self.fall - (8 if wet else 28) * dt, -4 if wet else -40)
        if self.free(self.x, self.y + self.fall * dt, self.z):
            self.y += self.fall * dt
        else:
            if self.fall < -14:
                self.health = max(0, self.health - int((-self.fall - 11)))
            if self.fall < 0:
                self.y = math.floor(self.y) if self.free(self.x, math.floor(self.y), self.z) else self.y
            self.fall = 0.0
        if "attack" in self.held:
            spot, name, far, _ = self.ray()
            if spot and far < 4.6:
                since = self.dug[1] if self.dug and self.dug[0] == spot else 0
                self.dug = (spot, since + dt)
                if since + dt >= TIME[name]:
                    self.broken.append(self.blocks.pop(spot))
                    self.dug = None
            else:
                self.dug = None
        else:
            self.dug = None
        if "use" in self.held and self.slot == self.slot_food:
            self.eating += dt
            if self.eating > 1.6:
                self.food, self.eating = min(20, self.food + 6), 0.0
        else:
            self.eating = 0.0

    def fly(self, dt):
        yaw, way = math.radians(self.yaw), ("forward" in self.held) - ("back" in self.held)
        up = ("jump" in self.held) - ("sneak" in self.held)
        for k, want in enumerate((-math.sin(yaw) * way * 10.9, math.cos(yaw) * way * 10.9)):
            self.drift[k] += (want - self.drift[k]) * min(1, dt * 1.89)   # like the real game: 9% less speed every tick, so he slides far
        self.fall += (up * 7.5 - self.fall) * min(1, dt * 12)
        for axis, step in (("x", self.drift[0] * dt), ("z", self.drift[1] * dt), ("y", self.fall * dt)):
            new = {"x": self.x, "y": self.y, "z": self.z, axis: getattr(self, axis) + step}
            if self.free(**new):
                setattr(self, axis, new[axis])
            elif axis != "y":
                self.drift["xz".index(axis)] = 0.0
            else:
                self.flies, self.fall = self.fall > 0, 0.0    # touching the ground ends it

    # -- the screen ----------------------------------------------------------------------------------------------------------------
    def words(self):
        spot, name, _, fluid = self.ray()
        left = ["Minecraft 26.3 (26.3/vanilla)", "144 fps T: 260 vsync @144Hz", "Integrated server @ 4.1/50.0 ms, 1 tx, 14 rx" if self.single else '"Paper" server, 3 tx, 20 rx', "",
                f"XYZ: {self.x:.3f} / {self.y:.5f} / {self.z:.3f}", f"Block: {math.floor(self.x)} {math.floor(self.y)} {math.floor(self.z)}",
                f"Facing: south (Towards positive Z) ({self.yaw:.1f} / {self.pitch:.1f})", "minecraft:overworld FC: 0", "Biome: minecraft:plains"]
        right = ["Java: 25.0.1", "Mem: 21% 877/4096MB", "", "CPU: 12x \"Pretend\" (it's fine)", ""]
        if spot:
            right += [f"Targeted Block: {spot[0]}, {spot[1]}, {spot[2]}", f"minecraft:{name}", "#minecraft:mineable/pickaxe", ""]
        if fluid:
            right += [f"Targeted Fluid: {fluid[0][0]}, {fluid[0][1]}, {fluid[0][2]}", f"minecraft:{fluid[1]}", ""]
        self.entity = "zombie" if self.near_mob() else ""
        if self.entity:
            right += ["Targeted Entity", f"minecraft:{self.entity}"]
        return left, right


    def grab(self):
        self.looks += 1
        self.tick(0.012)                                      # taking a picture takes a moment too
        wide, high = self.size[0] // self.scale, self.size[1] // self.scale
        small = self.noise[:high, :wide].copy()

        def write(text, x, y):
            for ch in text:
                shape = self.letters.shapes.get(ch)
                if shape is not None:
                    small[y:y + 8, x:x + shape.shape[1]][shape] = 224
                    x += shape.shape[1] + 1
                else:
                    x += 4

        def long(text):
            return sum(4 if c == " " else self.letters.shapes[c].shape[1] + 1 for c in text)
        if self.boxes and (seen := self.seen_mob()):
            f = high / 2 / math.tan(math.radians(35))
            x, y, size = int(wide / 2 + seen[0] * f), int(high / 2 - seen[1] * f), max(6, int(f / seen[2]))
            if 0 < x < wide - 3 and 0 < y < high - 60:
                small[y:y + size, x:x + 3] = (255, 0, 0)
                small[y, max(0, x - size // 2):x + size // 2] = (0, 0, 255)
        if self.f3 and not self.menu:
            for lines, on_right in zip(self.words(), (False, True)):
                for n, text in enumerate(lines):
                    if text:
                        x, y = (wide - 2 - long(text) if on_right else 2), 2 + 9 * n
                        small[y - 1:y + 8, max(0, x - 1):x + long(text) + 1] = small[y - 1:y + 8, max(0, x - 1):x + long(text) + 1] * 0.44 + 45
                        write(text, x, y)
        if not self.menu and not self.creative:
            for kind, value in (("heart", math.ceil(self.health)), ("food", self.food)):
                for i in range(10):
                    x = wide // 2 - 91 + i * 8 if kind == "heart" else wide // 2 + 91 - i * 8 - 9
                    icon = self.icons[f"{kind}_{'full' if value >= 2 * i + 2 else 'half' if value == 2 * i + 1 else 'empty'}"]
                    seen = icon[:, :, 3] > 0
                    small[high - 39:high - 30, x:x + 9][seen] = icon[:, :, :3][seen]
        return np.repeat(np.repeat(small, self.scale, 0), self.scale, 1) if self.scale > 1 else small


def flat(size=26, ground=63):
    world = {}
    for x in range(-size, size):
        for z in range(-size, size):
            world[x, ground, z] = "grass_block"
            world[x, ground - 1, z] = "dirt"
            for y in range(ground - 9, ground - 1):
                world[x, y, z] = "stone"
            world[x, ground - 10, z] = "bedrock"
    return world


def tree(world, x, z, ground=63, tall=5):
    for y in range(ground + 1, ground + 1 + tall):
        world[x, y, z] = "oak_log"
    for a in range(-1, 2):
        for b in range(-1, 2):
            for y in (ground + tall, ground + tall + 1):
                world.setdefault((x + a, y, z + b), "oak_leaves")
