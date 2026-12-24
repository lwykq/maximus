"""How Geometry Dash moves you, and the safest way through a level.

`Map` holds a level, `step` moves many cubes, ships, balls, UFOs and waves at once by the game's own rules, and `plan` follows
everything he could do from the start to the end. From the end it then works backwards: how likely is it to survive from here
when every press comes a little too early or too late? The best way through is the one that forgives the most.
"""

from __future__ import annotations

import base64
import re
import zlib
from pathlib import Path
from typing import Any

import numpy as np

DT = 1 / 240                                                  # the game itself counts in these steps
EVERY = 2                                                     # steps between two moments he may decide in
SPEEDS = (251.16, 311.58, 387.42, 468.0, 576.0)
CUBE, SHIP, BALL, UFO, WAVE = range(5)
MODES = {12: CUBE, 13: SHIP, 47: BALL, 111: UFO, 660: WAVE}
ROOM = {CUBE: 1e6, SHIP: 300.0, BALL: 240.0, UFO: 300.0, WAVE: 300.0}  # how high the part between floor and ceiling is


def _ids(*groups: Any) -> list[int]:
    return [i for g in groups for i in (range(g[0], g[1] + 1) if isinstance(g, tuple) else (g,))]


SOLID = {i: size for size, ids in {
    (30, 30): _ids((1, 4), (6, 7), 63, (69, 72), (74, 78), (81, 83), (90, 96), (116, 119), 121, 122, 146, (160, 163), (165, 169), 173, 175,
                   (207, 210), 212, 213, (247, 250), (252, 258), 260, 261, (263, 265), (267, 272), 274, 275, 467, (469, 471)),
    (15, 15): _ids(64, 195, 206, 220, 661), (30, 14): _ids(40, 147, 215, 369, 370), (30, 21): _ids((170, 172), 174, 192),
    (30, 1.5): _ids(468, 475), (30, 16): _ids(62, 65, 66, 68), (15, 8): _ids(196, 219), (8, 15): _ids(204), (30, 15): _ids(662, 663, 664),
    (22, 22): _ids(328), (22, 21): _ids(197), (21, 21): _ids(194), (14, 21): _ids(176), (37, 23): _ids(34)}.items() for i in ids}
SPIKE = {i: size for size, ids in {
    (6, 12): (8, 144, 177, 216), (4, 7.6): (103, 145, 218), (6, 5.6): (39, 205, 217), (9, 7.2): (61, 446), (9, 6): (365, 667), (2.6, 4.8): (392, 458, 459),
    (14.1, 20): (135,), (6, 4.4): (422,), (6, 6.8): (244,), (6, 7.2): (243,), (9, 5.2): (421,), (9, 10.8): (9,), (9, 4): (368,), (6, 6.4): (178,),
    (4, 8): (179,), (5.2, 7.2): (447,), (2.4, 3.2): (720,), (4.5, 5.2): (768,)}.items() for i in ids}
SAW = {88: 32.3, 186: 32.3, 740: 32.3, 89: 21.6, 98: 12.0, 183: 15.66, 184: 20.4, 185: 2.85, 187: 21.96, 741: 21.96, 188: 12.6, 742: 12.6,
       397: 28.9, 398: 17.44, 399: 12.9, 675: 32.0, 676: 17.51, 677: 12.48, 678: 30.4, 679: 18.54, 680: 10.8}
BREAKS = 143                                                  # a block he can stand on, but that breaks when he runs into it
YELLOW, PINK, BLUE, RED, GREEN, BLACK = range(6)
PADS = {35: (YELLOW, 25, 4), 140: (PINK, 25, 5), 67: (BLUE, 25, 6), 1332: (RED, 25, 5)}
RINGS = {36: YELLOW, 141: PINK, 84: BLUE, 1333: RED, 1022: GREEN, 1330: BLACK}
RATES = {200: 0, 201: 1, 202: 2, 203: 3, 1334: 4}
WIDE = set(_ids(291, 295, 301, 307, 311, 317, 323, 327, 333, 339, 345, 351, 355, 367, 372, 484, 493, 652, 666, 674, 710, 712, 727, 729, 364, 366))
SLOPES = set(_ids(289, 294, 299, 305, 309, 315, 321, 326, 331, 337, 343, 349, 353, 371, 483, 492, 651, 665, 673, 709, 711, 726, 728, 363,
                  291, 295, 301, 307, 311, 317, 323, 327, 333, 339, 345, 351, 355, 367, 372, 484, 493, 652, 666, 674, 710, 712, 727, 729, 364, 366))
MOVERS = {901, 1346, 1347, 1049, 1268, 1814, 2067, 3016}     # move, turn, follow, toggle, spawn, scale ...
CANT = {745: "the robot", 1331: "the spider", 1933: "the swing", 286: "two cubes at once", 747: "teleports", 1704: "dash rings", 1751: "dash rings",
        1755: "ring lines", 2063: "respawn points"}
JUMP = np.array([573.48, 603.72, 616.68, 606.42, 606.42])     # at each speed
# what a ring or a pad does at normal speed: for the cube, ship, ball and UFO, normal and mini
RING = np.zeros((6, 5, 2))
RING[YELLOW] = [(603.72, 482.976), (603.72, 482.976), (422.604, 338.083), (603.72, 482.976), (0, 0)]
RING[PINK] = [(434.7, 347.76), (223.398, 178.686), (325.42, 260.329), (253.584, 202.824), (0, 0)]
RING[BLUE] = [(-241.488, -193.185), (-241.488, -193.185), (-169.042, -135.23), (-241.48, -193.185), (0, 0)]
RING[RED] = [(821.448, 654.858), (599.994, 671.814), (559.278, 446.04), (608.85, 648.648), (0, 0)]
RING[GREEN] = [(592.056, 471.312), (427.248, 343.548), (415.638, 331.074), (432.0, 474.768), (0, 0)]
RING[BLACK] = [(-810.0, -810.0)] * 4 + [(0, 0)]
PAD = np.zeros((4, 5, 2))
PAD[YELLOW] = [(864.0, 691.2), (864.0, 691.2), (518.4, 414.72), (432.0, 691.2), (0, 0)]
PAD[PINK] = [(561.6, 449.28), (302.4, 241.92), (362.88, 290.304), (345.6, 276.48), (0, 0)]
PAD[BLUE] = [(-345.6, -276.48), (-345.6, -276.48), (-207.36, -165.888), (-345.6, -276.48), (0, 0)]
PAD[RED] = [(1080.0, 864.0), (544.32, 656.64), (648.0, 518.4), (518.4, 677.376), (0, 0)]
BEND = 103.485                                                # above this speed the ship and the UFO are pulled differently


class Things(list):
    """What's in a level: (kind, x, y, turned by, upside down, mirrored, wider by, taller by, moved by something)."""
    head: dict[str, str] = {}


def unpack(raw: str) -> Things:
    raw = raw.strip()
    if not raw.startswith("kS"):
        try:
            raw = zlib.decompress(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)), 47).decode("utf-8", "replace")
        except (ValueError, zlib.error) as exc:
            raise ValueError("this level is packed in a way I can't read") from exc
    pieces = raw.split(";")
    out = Things()
    for piece in pieces[1:]:
        bits = piece.split(",")
        it = dict(zip(bits[::2], bits[1::2]))
        if "1" in it and "2" in it and "3" in it and it.get("121") != "1":  # 121: it's only there to look at
            size = float(it.get("32") or 1)
            groups = {g for g in (it.get("57") or it.get("33") or "").split(".") if g}
            out.append((int(it["1"]), float(it["2"]), float(it["3"]), float(it.get("6") or 0) % 360, it.get("5") == "1", it.get("4") == "1",
                        abs(size * float(it.get("128") or 1)), abs(size * float(it.get("129") or 1)), groups, it.get("51", "")))
    moving = {o[9] for o in out if o[0] in MOVERS}
    out[:] = sorted(((*o[:8], bool(o[8] & moving)) for o in out), key=lambda o: o[1])
    head = pieces[0].split(",")
    out.head = dict(zip(head[::2], head[1::2]))
    return out


def read(path: Path) -> Things:
    return unpack(path.read_text(encoding="utf-8", errors="replace"))


def saved(folder: Path) -> dict[str, dict]:
    """The levels you downloaded or made, by name. Only the level lists are looked at; the rest of the file is left alone."""
    out: dict[str, dict] = {}
    for file, key, own in (("CCGameManager.dat", "GLM_03", False), ("CCLocalLevels.dat", "LLM_01", True)):
        try:
            raw = (folder / file).read_bytes().translate(bytes(i ^ 11 for i in range(256))).rstrip(b"\x00\x0b\n")
            text = zlib.decompress(base64.urlsafe_b64decode(raw + b"=" * (-len(raw) % 4)), 47).decode("utf-8", "replace")
        except (OSError, ValueError, zlib.error):
            continue
        at = text.find(f"<k>{key}</k>")
        end = text.find("</d><k>GLM_", at + 10)
        for piece in text[at:end if end > 0 else None].split("<k>kCEK</k>")[1:] if at >= 0 else ():
            name, level = re.search(r"<k>k2</k><s>(.*?)</s>", piece), re.search(r"<k>k4</k><s>(.*?)</s>", piece)
            if name and level:
                out[name[1]] = {"level": level[1], "own": own}
    return out


class Map:
    """A level, with everything that can be touched sorted by when he gets there."""

    def __init__(self, things: list[tuple], care: float = 1.0):
        self.things, head = things, getattr(things, "head", {})
        things = [(*o, *(0.0, False, False, 1.0, 1.0, False)[len(o) - 3:]) for o in things]
        self.cant = sorted({CANT[o[0]] for o in things if o[0] in CANT} | {"moving blocks" for o in things if o[8] and (o[0] in SOLID or o[0] in SPIKE or o[0] in SAW)}
                           | {"a start that isn't a normal cube" for k in ("kA2", "kA3", "kA8", "kA11", "kA22") if head.get(k, "0") not in ("0", "")})
        used = [o for o in things if o[0] in SOLID or o[0] in SPIKE or o[0] == BREAKS or o[0] in SAW or o[0] in PADS or o[0] in RINGS or o[0] in MODES or o[0] in SLOPES]
        self.goal = max((o[1] for o in used), default=0.0)
        self.end = self.goal + 200
        # where he is after every step; speed changes stand in everyone's way
        rates = [(o[1], RATES[o[0]]) for o in things if o[0] in RATES]
        x, rate, xs, self.rate = 0.0, {"1": 0, "2": 2, "3": 3, "4": 4}.get(head.get("kA4", "0"), 1), [], []
        while x < self.end:
            while rates and x + 15 >= rates[0][0] - 17:
                rate = rates.pop(0)[1]
            x += SPEEDS[rate] * DT
            xs.append(x)
            self.rate.append(rate)
        self.xs, self.steps = np.array(xs), len(xs)
        self.gates = [(CUBE, 0.0, 1e6)]                       # kind of part, floor, ceiling
        self.at: list[dict[str, list]] = [{} for _ in range(self.steps)]
        self.mirror = [(o[1], o[0] == 45) for o in things if o[0] in (45, 46)]
        rows: dict[tuple, list] = {}
        for i, x, y, turn, over, back, wider, taller, _ in things:
            side = round(turn) % 180 == 90
            if i in SOLID:
                w, h = SOLID[i][0] * wider, SOLID[i][1] * taller
                w, h = (h, w) if side else (w, h)
                rows.setdefault((round(x - w / 2, 2), round(x + w / 2, 2)), []).append((y - h / 2, y + h / 2))
            elif i in SPIKE:
                w, h = SPIKE[i][0] * wider, SPIKE[i][1] * taller
                w, h = (h, w) if side else (w, h)
                self._put("spikes", x, w + care, (y - h / 2 - care, y + h / 2 + care, w / 2 + care / 2, x))
            elif i in SAW:
                self._put("saws", x, 2 * (SAW[i] * wider + care), (x, y, SAW[i] * wider + care))
            elif i in SLOPES:                                 # he never touches one: it's a stair of small spikes for him
                w, h = (60 if i in WIDE else 30) * wider, 30 * taller
                way = (round(turn / 90) + (2 if back and over else 1 if back else 3 if over else 0)) % 4
                w, h = (h, w) if side else (w, h)
                for k in range(6):
                    part, at = (k + 1) / 6, x - w / 2 + w * (k + 0.5) / 6
                    full = h * (part if way in (0, 3) else 7 / 6 - part)
                    low, high = (y - h / 2, y - h / 2 + full) if way < 2 else (y + h / 2 - full, y + h / 2)
                    self._put("spikes", at, w / 6, (low, high, w / 12, at))
            elif i in PADS:
                kind, w, h = PADS[i][0], PADS[i][1] * wider, PADS[i][2] * taller
                w, h = (h, w) if side else (w, h)
                self._put("pads", x, w, (y - h / 2, y + h / 2, kind, over or 90 < turn < 270, round(x * 7 + y) % 8191 + 1, w / 2, x))
            elif i in RINGS:
                self._put("rings", x, 36, (y - 18, y + 18, RINGS[i], round(x * 7 + y) % 8191 + 1, x))
            elif i in MODES:
                floor = max(0.0, 30 * np.ceil((y - (ROOM[MODES[i]] / 2 + 30)) / 30)) if MODES[i] != CUBE else 0.0
                self.gates.append((MODES[i], floor, floor + ROOM[MODES[i]]))
                w, h = (86, 34) if side else (34, 86)
                self._put("modes", x, w, (y - h / 2, y + h / 2, len(self.gates) - 1, x, w / 2))
            elif i in (10, 11):
                w, h = (75, 25) if side else (25, 75)
                self._put("turns", x, w, (y - h / 2, y + h / 2, i == 11, x, w / 2))
            elif i in (99, 101):
                w, h = (90, 31) if side else (31, 90)
                self._put("sizes", x, w, (y - h / 2, y + h / 2, i == 101, x, w / 2))
            elif i == BREAKS:
                self._put("breaks", x, 30, (y - 15, y + 15, x - 15, x + 15))
        for (left, right), spans in rows.items():             # blocks on top of each other are one tall block
            spans.sort()
            tall = [list(spans[0])]
            for low, high in spans[1:]:
                if low <= tall[-1][1] + 0.5:
                    tall[-1][1] = max(tall[-1][1], high)
                else:
                    tall.append([low, high])
            for low, high in tall:
                self._put("blocks", (left + right) / 2, right - left, (low, high, left, right))
        self.mode_of, self.floor_of, self.roof_of = (np.array([g[k] for g in self.gates]) for k in range(3))

    def _put(self, what: str, x: float, wide: float, thing: tuple) -> None:
        a = int(np.searchsorted(self.xs, x - wide / 2 - 15))
        b = int(np.searchsorted(self.xs, x + wide / 2 + 15, "right"))
        for n in range(a, min(b, self.steps)):
            self.at[n].setdefault(what, []).append(thing)

    def mirrored(self, step: float) -> bool:
        x, now = float(self.xs[int(min(max(step, 0), self.steps - 1))]), False
        for at, on in self.mirror:
            now = on if at <= x else now
        return now

    def percent(self, step: float) -> float:
        return max(0.0, min(100.0, 100 * float(self.xs[int(min(max(step, 0), self.steps - 1))]) / max(1.0, self.goal)))


FLAGS = ("over", "mini", "key", "held", "buffer", "late", "ground")


def begin(n: int = 1) -> dict[str, np.ndarray]:
    """n players at the start. `held` is the key as the game sees it, `buffer` a press that hasn't done anything yet."""
    s = {k: np.zeros(n, bool) for k in ("over", "mini", "key", "held", "buffer", "late", "ground")}
    s.update(y=np.full(n, 15.0), v=np.zeros(n), gate=np.zeros(n, np.int64), ring=np.zeros(n, np.int64), pad=np.zeros(n, np.int64))
    s["ground"][:] = True
    return s


def step(m: Map, n: int, s: dict[str, np.ndarray], key: np.ndarray, want_room: bool = False, heavy: Any = 1.0) -> tuple[dict, np.ndarray, np.ndarray | None]:
    """One step for all of them. Returns how they are now, who died, and how close each was to dying."""
    x, rate, here = m.xs[n], m.rate[n], m.at[n]
    y, v, gate, over, mini = s["y"].copy(), s["v"].copy(), s["gate"], s["over"], s["mini"]
    was_ground, was_held, was_buffer = s["ground"], s["held"], s["buffer"]
    changed = key != s["key"]
    held, buffer, late = np.where(changed, key, was_held), np.where(changed, key, was_buffer), s["late"]
    ring, pad = s["ring"], s["pad"]
    sign = np.where(over, -1.0, 1.0)
    half = np.where(mini, 9.0, 15.0)
    before = y
    y = y + sign * v * DT
    mode = m.mode_of[gate]
    kept = np.zeros(len(y), bool)                             # his speed was set in this step, so nothing pulls on it yet
    portal, flipped = kept, kept
    pushed = kept
    # -- portals, pads and rings
    for low, high, to, px, w in here.get("modes", ()):
        hit = (y + half > low) & (y - half < high) & (np.abs(x - px) < w + half) & (gate != to)
        if hit.any():
            new = m.mode_of[to]
            part = np.where(mode == new, 1.0, {CUBE: np.where(mode == BALL, 1.0, np.where(mode == WAVE, 0.25, 0.5)), SHIP: np.where((mode == UFO) | (mode == WAVE), 0.25, 0.5),
                                               BALL: np.where((mode == SHIP) | (mode == UFO), 0.5, 1.0), UFO: np.where(mode == SHIP, 0.25, 0.5), WAVE: 1.0}[int(new)])
            v = np.where(hit, v * part, v)
            if new in (CUBE, UFO):
                buffer = np.where(hit & (mode == SHIP) & held, True, buffer)
            if new == BALL:
                late = np.where(hit, held, late)
            gate = np.where(hit, to, gate)
            mode = m.mode_of[gate]
    for low, high, to, px, w in here.get("turns", ()):
        hit = (y + half > low) & (y - half < high) & (np.abs(x - px) < w + half) & (over != to)
        if hit.any():
            v, over, portal = np.where(hit, -v / 2, v), np.where(hit, to, over), portal | hit
    small = mini
    for low, high, to, px, w in here.get("sizes", ()):
        hit = (y + half > low) & (y - half < high) & (np.abs(x - px) < w + half)
        small = np.where(hit, to, small)
    for low, high, kind, upside, name, w, px in here.get("pads", ()):
        hit = (y + half > low) & (y - half < high) & (np.abs(x - px) < w + half) & (pad != name) & (mode != WAVE)
        if kind == BLUE:
            hit &= (over == upside) & ~flipped
        if hit.any():
            v = np.where(hit, PAD[kind][mode, mini.astype(int)], v)
            pad, pushed = np.where(hit, name, pad), pushed | hit
            if kind == BLUE:
                over, flipped = over ^ hit, flipped | hit
            portal = portal & ~hit
    for low, high, kind, name, px in here.get("rings", ()):
        near = (np.maximum(y, before) + half > low) & (np.minimum(y, before) - half < high) & (np.abs(x - px) < 18 + half)
        hit = near & (buffer | (late & (mode == BALL))) & (ring != name)
        if hit.any():
            speed = RING[kind][mode, mini.astype(int)] * (JUMP[rate] / JUMP[1] if kind != BLACK else 1)
            v = np.where(hit & (mode != WAVE), speed, v)
            ring, buffer, late, pushed = np.where(hit, name, ring), buffer & ~hit, late & ~hit, pushed | hit
            held = np.where(hit & (mode == BALL), False, held)
            if kind == GREEN:
                kept = kept | hit
            if kind in (BLUE, GREEN):
                over, flipped = over ^ hit, flipped | hit
    sign = np.where(over, -1.0, 1.0)
    # -- blocks, seen with "down" being where he falls to
    u = y * sign
    ground, dead = np.zeros(len(y), bool), np.zeros(len(y), bool)
    room = np.full(len(y), 99.0) if want_room else None
    clip = np.where((mode == SHIP) | (mode == UFO), 7.0, 10.0)
    solid = ~flipped | portal
    for low, high, left, right in here.get("breaks", ()):
        b = np.where(over, -low, high)
        up = (left < x + half) & (right > x - half) & solid & (mode != WAVE) & (v <= 0) & (b - (u - half) <= clip) & (b > u - half) & (u > b)
        u, ground = np.where(up, b + half, u), ground | up
    for low, high, left, right in here.get("blocks", ()):
        a, b = np.where(over, -high, low), np.where(over, -low, high)  # its lower and upper side for him
        beside = (left < x + half) & (right > x - half)
        touch = beside & (u + half > a) & (u - half < b) & solid
        inner = (left < x + 4.5) & (right > x - 4.5) & (u + 4.5 > a) & (u - 4.5 < b)
        hit = touch & (inner if left < x + 4.5 and right > x - 4.5 else False)
        dead |= hit
        up = touch & ~hit & (mode != WAVE) & (b - (u - half) <= clip) & ((v <= 0) | portal)
        u = np.where(up, b + half, u)
        ground |= up
        bump = touch & ~hit & ~up & (mode >= SHIP) & (mode != WAVE) & (u + half - a <= clip - 1) & (v > 0)
        u, v = np.where(bump, a - half, u), np.where(bump, 0.0, v)
        dead |= touch & (mode == WAVE) & ((left < x + half / 3) & (right > x - half / 3) & (u + half / 3 > a) & (u - half / 3 < b))
        if room is not None and left < x + 24 and right > x - 4.5:
            room = np.minimum(room, np.maximum(a - (u + 4.5), (u - 4.5) - b))
    y = u * sign
    for low, high, w, px in here.get("spikes", ()):
        if abs(x - px) < w + 15:
            side = abs(x - px) < w + half
            dead |= side & (y + half > low) & (y - half < high)
        if room is not None:
            room = np.minimum(room, np.maximum(low - (y + half), (y - half) - high))
    for px, py, r in here.get("saws", ()):
        dx = max(0.0, 1.0) * np.maximum(np.abs(x - px) - half, 0.0)
        dy = np.maximum(np.abs(y - py) - half, 0.0)
        far = np.sqrt(dx * dx + dy * dy)
        dead |= far < r
        if room is not None:
            room = np.minimum(room, far - r)
    # -- the floor and the ceiling of this part
    half = np.where(small, 9.0, 15.0)
    floor, roof = m.floor_of[gate], m.roof_of[gate]
    down, top = np.where(over, -roof, floor), np.where(over, -floor, roof)
    u = y * sign
    low = (u - half <= down) & ~kept & (v <= 0)
    u, ground = np.where(low, down + half, u), ground | low
    dead |= (y > 1476) | (over & (y - half < floor) & (mode == CUBE)) | (y < -30)
    # -- what pulls on him, and what the key does
    pull = np.zeros(len(y))
    scale = np.where(small, 0.8, 1.0)
    for kind in np.unique(mode):
        its = mode == kind
        if kind == CUBE:
            jump = its & ground & held
            v = np.where(jump, JUMP[rate] * scale, np.where(its & ground, 0.0, v))
            kept = kept | (its & ground & ~held) | (jump & was_held)
            buffer = buffer & ~(its & ground)
            pull = np.where(its, -2794.108 * heavy, pull)
            ground = ground & ~jump
        elif kind == SHIP:
            v = np.where(its & ground, 0.0, v)
            kept = kept | (its & ground & ~key)
            bend = np.where(v <= sign * BEND, 1, 0)
            push = np.where(small, np.where(bend, 1643.587, 1314.87), np.where(bend, 1397.049, 1117.643))
            sink = np.where(small, np.where(v >= sign * BEND, -1577.854, -1051.898), np.where(v >= sign * BEND, -1341.172, -894.115))
            pull = np.where(its, np.where(key, push, sink) * heavy, pull)
            buffer = buffer & ~its
        elif kind == BALL:
            late = late & held
            jump = its & ground & held & (buffer | was_buffer | late | ~was_held)
            kept = kept | (its & ground & ~jump) | (jump & (was_buffer | late))
            v = np.where(jump, -181.116 * scale * (JUMP[rate] / JUMP[1]), np.where(its & ground, 0.0, v))
            over = over ^ jump
            buffer, late, held = buffer & ~(its & ground), late & ~jump, held & ~jump
            ground = ground & ~jump
            pull = np.where(its, -1676.467 * heavy, pull)
        elif kind == UFO:
            jump = its & buffer
            v = np.where(jump, np.maximum(v, np.where(small, 358.992, 371.034)), np.where(its & ground, 0.0, v))
            kept = kept | jump | (its & ground)
            buffer = buffer & ~jump
            ground = ground & ~jump
            fast = v > sign * BEND
            pull = np.where(its, np.where(small, np.where(fast, -1969.92, -1308.96), np.where(fast, -1671.84, -1114.56)) * heavy, pull)
        else:
            v = np.where(its, np.where(key, 1.0, -1.0) * SPEEDS[rate] * np.where(small, 2.0, 1.0), v)
            buffer = buffer & ~its
    fall = pull * DT
    v = np.where(kept, v, v + fall + np.where(~ground & was_ground & (v == 0) & ~pushed, fall, 0.0))
    y = np.where(low | True, u, u) * np.where(sign < 0, -1.0, 1.0)
    # -- never faster than this, and never through the ceiling
    fly = (mode == SHIP) | (mode == UFO)
    v = np.where(fly, np.clip(v, np.where(small, -406.56, -345.6), np.where(small, 508.24, 432.0)), np.where(mode == BALL, np.clip(v, -810, 810), np.maximum(v, -810.0)))
    u = y * sign
    high = (fly | (mode == BALL) | (mode == WAVE)) & (u + half > top)
    y, v = np.where(high, (top - half) * sign, y), np.where(high & (v > 0) & (over == (sign < 0)), 0.0, v)
    new = dict(y=y, v=v, gate=gate, over=over, mini=small, key=key, held=held, buffer=buffer, late=late, ground=ground, ring=ring, pad=pad)
    return new, dead, room


# -- the plan ------------------------------------------------------------------------------------------------------------------
NOISE = np.array([0.02, 0.19, 0.58, 0.19, 0.02])              # how far off a press is likely to be, in moments of 1/120 second


class Plan:
    """Everything he can do in a level that could still end well, and how well."""

    def __init__(self, m: Map, most: int = 5000, tell: Any = None):
        self.map, self.layers = m, []
        now = begin()
        now["y"][:] = 15.0
        self.layers.append(self._keep(now))
        total = m.steps // EVERY
        links, rooms, self.reached = [], [np.full(1, 99.0)], 0
        for layer in range(total):
            count = len(now["y"])
            both = {k: np.concatenate([a, a]) for k, a in now.items()}
            key = np.concatenate([now["key"], ~now["key"]])
            dead = np.zeros(2 * count, bool)
            near = np.full(2 * count, 99.0)
            for i in range(EVERY):
                both, died, room = step(m, layer * EVERY + i, both, key, want_room=True)
                dead |= died
                near = np.minimum(near, room)
            alive = np.flatnonzero(~dead)
            to = np.full(2 * count, -1, np.int32)
            if not len(alive):
                break
            self.reached = layer + 1
            fly = m.mode_of[both["gate"][alive]]
            fly = (fly == SHIP) | (fly == UFO) | (fly == WAVE)
            rest = both["ring"][alive] % 8191 * 8 + both["pad"][alive] % 8
            for name, room_for in (("gate", 128), ("over", 2), ("mini", 2), ("key", 2), ("held", 2), ("buffer", 2), ("late", 2), ("ground", 2)):
                rest = rest * room_for + both[name][alive]
            coarse = 1.0
            while True:
                fine_y, fine_v = np.where(fly, 2.0, 1.0) * coarse, np.where(fly, 18.0, 10.0) * coarse
                code = (rest * 4096 + np.round(both["y"][alive] / fine_y).astype(np.int64) + 60) * 512 + np.round(both["v"][alive] / fine_v).astype(np.int64) + 120
                _, first, same = np.unique(code, return_index=True, return_inverse=True)
                if len(first) <= most:                        # too many ways: look a bit less closely
                    break
                coarse *= 1.3
            to[alive] = same
            pick = alive[first]
            now = {k: a[pick] for k, a in both.items()}
            links.append(to.reshape(2, count))
            rooms.append(near[pick].astype(np.float32))
            self.layers.append(self._keep(now))
            if tell and layer % 1200 == 0:
                tell(layer / total)
        self.links, self.rooms, self.size, self.bad = links, rooms, 0, {}
        self._back()

    def avoid(self, spots: list) -> None:
        """He crashed here (at this step, this high) though it looked fine, so stay away from it where there's another way."""
        for step, y in spots:
            for layer in range(max(0, int(step) // EVERY - 10), min(len(self.rooms), int(step) // EVERY + 6)):
                near = np.abs(self.layers[layer]["y"] - y) < 7
                self.bad[layer] = self.bad.get(layer, 1.0) * np.where(near, 0.75, 1.0)
        self._back()

    def change(self, layer: int, s: dict, i: int = 0) -> tuple[float, float]:
        """What it's worth to leave the key as it is and to change it now, for number i of these, going by who was about there."""
        now = self.layers[min(layer, self.reached)]
        flags = sum(int(s[k][i]) << bit for bit, k in enumerate(FLAGS))
        far = np.abs(now["y"] - s["y"][i]) / 2.0 + np.abs(now["v"] - s["v"][i]) / 25.0 + 1000.0 * (now["gate"] != s["gate"][i])
        odd = now["flags"] ^ flags
        far = far + 1000.0 * ((odd & 7) != 0) + 4.0 * ((odd & 120) != 0)  # upside down, mini and the key itself have to be the same
        near = np.argpartition(far, 5)[:6] if len(far) > 6 else np.arange(len(far))
        if far[near].min() > 900:                             # he's somewhere he never practised
            return 0.0, 0.0
        weight = np.exp(-(far[near] - far[near].min()))
        best = float(now["good"].max()) + 1e-300
        return float((weight * now["stay"][near]).sum() / weight.sum()) / best, float((weight * now["switch"][near]).sum() / weight.sum()) / best

    @staticmethod
    def _keep(s: dict) -> dict:
        flags = sum(s[k].astype(np.int64) << i for i, k in enumerate(FLAGS))
        return {"y": s["y"].astype(np.float32), "v": s["v"].astype(np.float32), "flags": flags.astype(np.uint8), "gate": s["gate"].astype(np.uint8)}

    def _back(self) -> None:
        links, rooms = self.links, self.rooms
        done = self.reached >= self.map.steps // EVERY
        good = np.full(len(self.layers[self.reached]["y"]), 1.0 if done else 0.0)
        later = [good * 0 + (1.0 if done else 0.0) for _ in NOISE]
        last = self.layers[self.reached]
        last["good"] = last["stay"] = last["switch"] = good.astype(np.float32)
        for layer in range(self.reached - 1, -1, -1):
            stay, switch = links[layer]
            now = self.layers[layer]
            after = np.append(good, 0.0)                      # the last one stands for being dead
            stays, turns = after[stay], after[switch]
            chain = [turns] + [np.append(a, 0.0)[stay] for a in later[:-1]]  # switching now, one moment later, two later ...
            mode = self.map.mode_of[now["gate"]]
            steady = sum(w * c for w, c in zip(NOISE, chain))
            steers = (mode == SHIP) | (mode == WAVE)          # these are steered by eye all the time
            steady = np.where(steers, 0.998 * (0.5 * chain[0] + 0.3 * chain[1] + 0.2 * chain[2]), 0.99 * steady)  # a tap that isn't needed can only go wrong
            good = np.maximum(stays, steady)
            now["stay"], now["switch"] = stays.astype(np.float32), steady.astype(np.float32)
            good = good * (1 - np.where(steers | (mode == UFO), 0.05 * np.exp(-np.maximum(rooms[layer], 0) / 9.0), 0.002 * np.exp(-np.maximum(rooms[layer], 0) / 3.0)))
            good = good * self.bad.get(layer, 1.0)
            now["good"], later = good.astype(np.float32), chain
        self.worth = float(self.layers[0]["good"][0])
