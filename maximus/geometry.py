"""Plays Geometry Dash: the official levels, and levels you downloaded or made yourself.

Nothing about a single level is written down here. He only knows the basic rules of the game (`dashmap`). He practises a new level
in his own copy of it, thousands of runs at once, and picks the way that forgives the most. Then he plays the real one. Next to
the real run he keeps 153 copies of himself going, each with another reaction time and a slightly different weight. When he
crashes, he sees which copies crashed at the same spot, so every crash tells him how late his presses really are and how the game
really pulls. A place that kills him although his copies say it's fine is one he goes around from then on.
"""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import dashmap, pc
from .dashmap import DT, EVERY, SHIP, UFO, WAVE, Map, Plan

SHIFTS = (0.0, 0.004, -0.004, 0.008, -0.008, 0.012, -0.012)      # how much earlier he tries it at a place that keeps killing him
WINDOW, NEAR = 300, 60                                        # how long before that place, and what still counts as the same one, in steps
ASK = 12                                                      # copies of him that have a say in every decision
LAYER = EVERY * DT                                            # moments he may decide in
now = {"text": ""}                                            # for when they ask how it's going
NAMES = ["Stereo Madness", "Back On Track", "Polargeist", "Dry Out", "Base After Base", "Cant Let Go", "Jumper", "Time Machine", "Cycles",
         "xStep", "Clutterfunk", "Theory of Everything", "Electroman Adventures", "Clubstep", "Electrodynamix", "Hexagon Force",
         "Blast Processing", "Theory of Everything 2", "Geometrical Dominator", "Deadlocked", "Fingerdash", "Dash"]


class Trouble(ValueError):
    """Something Claude or the user has to sort out."""


def number(name: str) -> int:
    want = re.sub(r"\W", "", name.lower())
    if want.isdigit() and 1 <= int(want) <= len(NAMES):
        return int(want)
    for i, known in enumerate(NAMES, 1):
        if want and want in re.sub(r"\W", "", known.lower()):
            return i
    raise Trouble(f"I only know the maps of the official levels: {', '.join(NAMES)}")


# -- the real window and key ---------------------------------------------------------------------------------------------------
class Game:
    """The only part that touches the real computer. Tests swap it for a pretend one."""

    def __init__(self) -> None:
        from .eye import Window
        from .hand import Hand
        self.hwnd = next((h for h, _, exe in Hand.windows() if exe.lower() == "geometrydash.exe"), 0)
        if not self.hwnd:
            raise Trouble("Geometry Dash isn't open. Open it, start the level and try again.")
        self.window, self.down, self.swap = Window(self.area), False, sys.getswitchinterval()
        try:
            import psutil
            pid = pc.w.DWORD()
            pc.user32.GetWindowThreadProcessId(pc.w.HWND(self.hwnd), pc.ctypes.byref(pid))
            self.maps = Path(psutil.Process(pid.value).exe()).parent / "Resources" / "levels"
        except Exception as exc:
            raise Trouble("I can't find the level maps in the game's folder") from exc

    def area(self) -> dict:
        return pc.inside(self.hwnd)

    def to_front(self) -> None:
        if not pc.to_front(self.hwnd):
            raise Trouble("I can't bring Geometry Dash to the front. Ask the user to click on it once.")

    def front(self) -> bool:
        return pc.user32.GetForegroundWindow() == self.hwnd

    def frame(self) -> tuple[np.ndarray, int]:
        return self.window.grab(), self.window.n

    def hold(self, down: bool) -> None:
        if down != self.down:
            pc._send(pc._key(0x20, 0x39, 0 if down else 2))   # the space bar
            self.down = down

    def now(self) -> float:
        return time.perf_counter()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def let_go(self) -> bool:
        return pc.let_go.is_set()

    def close(self) -> None:
        self.hold(False)
        self.window.close()
        sys.setswitchinterval(self.swap)


# -- playing -------------------------------------------------------------------------------------------------------------------
class Dash:
    TIMES, PULLS = np.arange(0.0, 0.1501, 0.002), np.array([1.0, 0.998, 1.002])
    LAGS, HEAVY = np.tile(TIMES, len(PULLS)), np.repeat(PULLS, len(TIMES))

    def __init__(self, game: Any, plan: Plan, memory: dict | None = None):
        self.game, self.plan, self.memory = game, plan, memory if memory is not None else {}
        self.map = Map(plan.map.things, care=0.0)            # he plans with everything a bit bigger, but judges by how big it really is
        self.odds = np.exp(-((self.LAGS - self.memory.get("lag", 0.055)) / (max(0.008, 1.5 * self.memory.get("unsure", 0.0)) if "lag" in self.memory else 0.04)) ** 2
                           - ((self.HEAVY - self.memory.get("heavy", 1.0)) / 0.0015) ** 2) + 1e-5
        self.delay: float | None = None                       # from the first new picture until the level's clock starts
        self.look: tuple | None = None                        # where he is on the screen, and his colours
        self.best, self.best_time, self.tries, self.said = 0.0, 0.0, 0, []
        self.past: list[tuple] = []                           # what the beginning of the level looked like, and when
        self.hard = self.memory.setdefault("hard", [])        # places he has to press a bit earlier or later: [step, how often each shift worked, failed]
        if spots := self.memory.get("spots"):
            plan.avoid(spots)
        alone, n = dashmap.begin(), 0                         # when would he die without a single jump?
        dead = np.zeros(1, bool)
        while not dead[0] and n < min(self.map.steps, 30 / DT):
            alone, dead, _ = dashmap.step(self.map, n, alone, np.zeros(1, bool))
            n += 1
        self.idle = n * DT if dead[0] else None

    @property
    def likely(self) -> int:
        """The copy in the middle of all that can be right. When a crash only says "slower than you thought", that halves what is left."""
        rows = self.odds.reshape(len(self.PULLS), -1)
        times, pull = rows.sum(axis=0), int(np.argmax(rows.sum(axis=1)))
        middle = int(np.searchsorted(np.cumsum(times), times.sum() / 2))
        fine = np.flatnonzero(times > 0.3 * times.max())
        return pull * len(self.TIMES) + int(fine[np.argmin(np.abs(fine - middle))])

    @property
    def unsure(self) -> float:
        """How many seconds his guess of his own reaction time may be off."""
        share = self.odds / self.odds.sum()
        return float(np.sqrt((share * (self.LAGS - (share * self.LAGS).sum()) ** 2).sum()))

    def nearly(self, which: np.ndarray) -> np.ndarray:
        """1 for these copies, and a bit less for their neighbours: some places only work for a few thousandths of a second."""
        rows = np.pad(which.astype(float).reshape(len(self.PULLS), -1), ((0, 0), (2, 2)))
        return np.maximum.reduce([rows[:, 2:-2], 0.6 * rows[:, 1:-3], 0.6 * rows[:, 3:-1], 0.3 * rows[:, :-4], 0.3 * rows[:, 4:]]).ravel()

    def ask(self, best: int, crashed: np.ndarray) -> np.ndarray:
        """The copies that have a say in what he does: the best one, and a fair choice of all the others that can be right."""
        share = np.where(np.isinf(crashed) & (self.odds > 0.03 * self.odds.max()), self.odds, 0.0)
        if not share.any():
            return np.array([best])
        order = np.argsort(self.LAGS, kind="stable")
        picks = np.searchsorted(np.cumsum(share[order]), (np.arange(ASK) + 0.5) / ASK * share.sum())
        return np.concatenate([[best], order[np.minimum(picks, len(order) - 1)]])

    @property
    def lag(self) -> float:
        """From pressing the key until it shows on the screen."""
        return float(self.LAGS[self.likely])

    def early(self, step: float) -> float:
        """How much earlier than planned he presses here."""
        here = [h for h in self.hard if h[0] - WINDOW < step < h[0] + NEAR]
        return SHIFTS[self.choice(min(here, key=lambda h: h[0]))] if here else 0.0

    @staticmethod
    def choice(place: list) -> int:
        _, good, bad = place
        return max(range(len(SHIFTS)), key=lambda i: ((good[i] + 0.5) / (good[i] + bad[i] + 1), good[i], -i))

    def try_another(self, step: int) -> bool:
        """He crashed here. Whatever he did at the hard places before it was right. False when nothing at all works at this one."""
        here = None
        for place in self.hard:
            if place[0] + NEAR <= step:
                place[1][self.choice(place)] += 1
            elif place[0] - WINDOW < step and (here is None or place[0] < here[0]):
                here = place
        if here is None:
            here = [step, [0] * len(SHIFTS), [0] * len(SHIFTS)]
            self.hard.append(here)
            self.hard[:] = self.hard[-60:]
        here[2][self.choice(here)] += 1
        best = self.choice(here)
        if any(here[1]):                                      # something works sometimes, but is that often enough?
            fine = sum(here[1]) + sum(here[2]) < 9 or here[1][best] > 0.4 * (here[1][best] + here[2][best])
        else:
            fine = not all(here[2])                           # there is still something to try
        if fine:
            return True
        self.hard.remove(here)
        return False

    def remember(self) -> None:
        self.memory.update(lag=self.lag, heavy=float(self.HEAVY[self.likely]), unsure=self.unsure)  # a rough guess stays a rough guess

    def percent(self, t: float) -> float:
        return self.map.percent(t / DT)

    # -- what the screen says ------------------------------------------------------------------------------------------------
    def moved(self, image: np.ndarray) -> bool:
        """Is the level still going by? Seen on the right, away from him and from the big letters in the middle."""
        high, wide = image.shape[:2]
        step = max(1, high // 180)
        part = image[high // 20:high - high // 20:step, int(wide * 0.78):int(wide * 0.985):step].astype(np.int16)
        before, self.strip = self.strip, part
        return before is None or before.shape != part.shape or float((np.abs(part - before).max(axis=2) > 4).mean()) > 0.0006

    def learn_look(self, image: np.ndarray) -> None:
        """While he rolls over the empty start, he's the only thing above the ground."""
        high = image.shape[0]
        s = high / 320
        band = image[int(high - 116 * s):int(high - 94 * s), int(100 * s):int(300 * s)].astype(np.int16)
        odd = np.abs(band - np.median(band, axis=1, keepdims=True)).max(axis=2) > 40
        full = np.flatnonzero(odd.mean(axis=0) > 0.35)
        if not len(full):
            return
        runs = np.split(full, np.flatnonzero(np.diff(full) > 4 * s) + 1)
        him = next((r for r in runs if 16 * s < r[-1] - r[0] < 48 * s), None)
        if him is None:
            return
        middle = int((him[0] + him[-1]) / 2)
        around = slice(max(0, middle - int(12 * s)), middle + int(12 * s))
        inside = band[:, around][odd[:, around]]              # only what isn't the background
        bright = inside[(inside.max(axis=1) - inside.min(axis=1)) > 50]
        if len(bright) < 30:
            bright = inside
        colours, count = np.unique(bright // 24, axis=0, return_counts=True)
        most = [i for i in np.argsort(-count)[:3] if count[i] > 0.12 * count.sum()]
        self.look = (middle + 100 * s, colours[most] * 24 + 12)

    def height(self, image: np.ndarray, floor: float, guess: float) -> float | None:
        """How high the ship is, going by his colours in the narrow strip where he always is."""
        if not self.look:
            return None
        high = image.shape[0]
        s, (x, colours) = high / 320, self.look
        step = max(1, int(s // 2))
        low, top = high - (guess - floor + 10 - 55) * s, high - (guess - floor + 10 + 55) * s
        a = max(0, int(top))
        strip = image[a:max(a + 1, min(high, int(low))):step, int(x - 13 * s):int(x + 13 * s):step].astype(np.int16)
        hits = np.zeros(strip.shape[:2], bool)
        for c in colours:
            hits |= np.abs(strip - c).max(axis=2) < 26
        rows = hits.sum(axis=1).astype(float)
        if rows.sum() < 12:
            return None
        width = max(1, int(26 * s / step))
        at = int(np.argmax(np.convolve(rows, np.ones(width), "same")))
        part = rows[max(0, at - width // 2):at + width // 2 + 1]
        if part.sum() < 0.7 * rows.sum():                     # something else has his colours too, so this says nothing
            return None
        middle = max(0, at - width // 2) + float((part * np.arange(len(part))).sum() / max(1.0, part.sum()))
        return floor - 10 + (high - (a + middle * step)) / s

    def edges(self, image: np.ndarray) -> np.ndarray:
        """Where the upright edges are, in the part of the level that is still coming."""
        high, wide = image.shape[:2]
        part = image[int(high * 0.3):int(high * 0.715):max(1, high // 120), int(wide * 0.45):int(wide * 0.98)].astype(np.int16).sum(axis=2)
        return np.abs(np.diff(part, axis=1)).mean(axis=0)

    def off_by(self, since: float) -> float | None:
        """A start is only seen to the nearest picture. But the level goes by the same way every time, so next to what it looked like in
        the first attempt he sees how many seconds too late he noticed this one."""
        when, then = min(self.past, key=lambda p: abs(p[0] - since))
        if abs(since - when) > 0.02:
            return None
        now, s = self.edges(self.image), self.image.shape[0] / 320
        pace = dashmap.SPEEDS[self.map.rate[0]] * s           # how many pixels go by in a second
        most = int(0.045 * pace)
        if len(now) != len(then) or min(now.std(), then.std()) < 0.3:
            return None
        mid = now[most:-most] - now[most:-most].mean()
        fits = []
        for k in range(-most, most + 1):
            old = then[most + k:len(then) - most + k]
            old = old - old.mean()
            fits.append(float((mid * old).sum() / (np.sqrt((mid ** 2).sum() * (old ** 2).sum()) + 1e-9)))
        best = int(np.argmax(fits))
        if fits[best] < 0.6 or not 0 < best < len(fits) - 1:
            return None
        a, b, c = fits[best - 1:best + 2]
        return (best - most + 0.5 * (a - c) / (a - 2 * b + c + 1e-9)) / pace - (since - when)

    # -- one attempt ------------------------------------------------------------------------------------------------------------
    def watch(self) -> tuple[bool, bool]:
        """(a new picture came, the level is moving). Also stops everything when you want it to."""
        now = self.game.now()
        if self.game.let_go():
            raise pc.LetGo
        if now - self.checked > 0.1:
            self.checked = now
            if not self.game.front():
                raise Trouble("Geometry Dash isn't in front any more, so I let go")
        self.image, n = self.game.frame()
        if n == self.n:
            if now - self.changed > 0.06 and self.still is None:
                self._stands(self.changed)
            return False, self.still is None
        self.n, self.changed = n, now
        if self.moved(self.image):
            if self.still is not None:
                self.still, self.since = None, self.since if now - self.still < 0.15 else now  # a single quiet picture isn't a stop
        elif self.still is None:
            self._stands(now)
        return True, self.still is None

    def _stands(self, when: float) -> None:
        self.still, self.ran = when, None if self.since is None else when - self.since

    def wait_for_start(self) -> float:
        """After a crash the screen stands still, and jumps back to the beginning a moment later. There the camera waits as well,
        until he has rolled to his place, so a picture that only moved for a blink before standing still is a beginning, not a crash."""
        begun, stood = self.game.now(), None
        while True:
            fresh, moving = self.watch()
            now = self.game.now()
            if moving and fresh and stood and now - stood > 0.25 and self.ran is not None:
                return now if self.ran > 0.06 else stood
            stood = None if moving else self.still
            if stood and now - stood > 8:
                raise Trouble("The level isn't running. Start it (press play, or unpause) and call this again.")
            if now - begun > self.map.steps * DT + 15:
                raise Trouble("I don't see a level running. Open it and press play, then call this again.")
            self.game.sleep(0.001)

    def attempt(self, start: float, jump: bool) -> tuple[bool, float]:
        """Play once. (made it, how far in seconds)."""
        m, zero = self.map, start + (self.delay if self.delay is not None else 0.0)
        count, goal = len(self.LAGS), m.steps * DT - 0.3
        cloud, n = dashmap.begin(count), 0                    # every copy of him, as it is on the screen now
        crashed = np.full(count, np.inf)                      # when each copy crashed
        self.keys = [False]                                   # what the key does from each of these moments on
        self.when = np.array([-9.0])
        best, lead, at, asked, trail, offs, moved = -1, None, 0, -1, {}, [], 0.0
        if not jump:
            self.past = []
        while True:
            fresh, moving = self.watch()
            now = self.game.now()
            t = now - zero                                    # the moment of the level that is on the screen now
            if self.still is not None and now - self.still > 0.25 and self.still - start > 0.4:
                self.game.hold(False)
                far = self.still - (start if self.delay is None else zero)
                if jump:
                    self.learn(cloud, crashed, far)
                return False, far
            if t > goal:
                self.game.hold(False)
                return True, t
            if fresh and moving and 0.7 < now - start < 2.0:
                if not jump:
                    self.past.append((now - start, self.edges(self.image)))
                elif self.past and len(offs) < 9 and (off := self.off_by(now - start)) is not None:
                    offs.append(off)
                    if len(offs) in (3, 6, 9):                # put the clock right, and with it everything that went by that clock
                        shift, moved = float(np.median(offs)) - moved, float(np.median(offs))
                        zero, t = zero - shift, t + shift
                        self.when[1:] += shift
                        lead = None
            if fresh and self.look is None and 1.0 < t < (self.idle or 9) - 0.35:
                self.learn_look(self.image)
            if jump and t > 0:
                while n < m.steps - 1 and (n + 1) * DT <= t:
                    cloud, dead, _ = dashmap.step(m, n, cloud, self.held(n * DT - self.LAGS), heavy=self.HEAVY)
                    n += 1
                    if dead.any():
                        crashed = np.where(dead & np.isinf(crashed), n * DT, crashed)
                seen = t if self.still is None else self.still - zero  # when he was surely still going
                late = crashed < seen - 0.12                  # these crashed, but he went on, so they had it wrong
                if late.any() and not late.all():
                    self.odds[late] = np.maximum((self.odds * np.maximum(self.nearly(~late), 0.2))[late], 1e-6)
                    twin = int(np.argmax(np.where(np.isinf(crashed), self.odds, -1.0)))
                    if np.isinf(crashed[twin]):
                        for a in cloud.values():
                            a[late] = a[twin]
                        crashed[late] = np.inf
                if fresh and self.correct(cloud, t, best):
                    lead = None
                pick = self.likely
                if pick != best or lead is None:              # go on from the copy that fits best
                    best, at, trail = pick, n, {}
                    who = self.ask(best, crashed)
                    gone, waits = ~np.isinf(crashed[who]), self.LAGS[who]
                    lead = {k: a[who] for k, a in cloud.items()}
                while at < m.steps - 1 and (not trail or at * DT <= t + waits.max() + SHIFTS[-2] + 2 * LAYER):  # as far ahead as a press now can matter
                    if at % EVERY == 0:
                        trail[at // EVERY] = lead, gone
                    lead, dead, _ = dashmap.step(m, at, lead, self.held(at * DT - waits), heavy=self.HEAVY[who])
                    gone = gone | dead
                    at += 1
                if int((t + waits[0]) / LAYER) > asked:       # the moments he practised, going by when a press would show
                    asked = int((t + waits[0]) / LAYER)
                    if self.decide(trail, asked * LAYER + waits - waits[0] + self.early(asked * EVERY)):
                        self.press(not self.keys[-1], t)
                        lead = None
                    else:
                        trail = {k: v for k, v in trail.items() if k * LAYER >= t - LAYER}
            self.game.sleep(0.001)

    def held(self, when: np.ndarray) -> np.ndarray:
        return np.array(self.keys)[np.searchsorted(self.when, when, "right") - 1]

    def press(self, down: bool, when: float) -> None:
        self.game.hold(down)
        self.keys.append(down)
        self.when = np.append(self.when, max(when, self.when[-1] + 1e-4))

    def decide(self, trail: dict, due: np.ndarray) -> bool:
        """Should the key change right now? He asks all the copies that could be right, and for each of them it would arrive at another
        moment (due). Jumps are aimed at the middle of the time they work in, two moments after deciding."""
        stay = switch = 0.0
        first, last = min(trail), max(trail)
        for i, when in enumerate(due[1:] if len(due) > 1 else due, len(due) > 1):
            layer = when / LAYER
            state, _ = trail[min(max(int(layer), first), last)]
            if int(self.map.mode_of[state["gate"][i]]) not in (SHIP, WAVE):
                layer -= 2
            low = int(layer // 1)
            for at, weight in ((low, 1 - layer % 1), (low + 1, layer % 1)):
                at = min(max(at, first), last)
                state, gone = trail[at]
                if weight > 0.02 and not gone[i] and bool(state["key"][i]) == self.keys[-1]:  # not before the last change has arrived
                    a, b = self.plan.change(at, state, i)
                    stay, switch = stay + weight * a, switch + weight * b
        return switch > stay

    def correct(self, cloud: dict, t: float, best: int) -> bool:
        """While he flies, his height on the screen puts his copies right."""
        mode = int(self.map.mode_of[cloud["gate"][best]])
        if mode not in (SHIP, UFO, WAVE) or best < 0:
            self.flying = t
            return False
        if t - self.flying < 0.6:                             # the camera is still moving to its new place
            return False
        floor, y = float(self.map.floor_of[cloud["gate"][best]]), float(cloud["y"][best])
        image = self.image[:, ::-1] if self.map.mirrored(t / DT) else self.image
        seen = self.height(image, floor, y)
        if seen is None or abs(wrong := seen - y) > 50:
            return False
        cloud["y"] += 0.3 * wrong
        if mode != WAVE:
            cloud["v"] += np.where(cloud["over"], -1.0, 1.0) * (3.0 if mode == SHIP else 1.0) * wrong
        return abs(wrong) > 0.5

    # -- learning -----------------------------------------------------------------------------------------------------------------
    def learn(self, cloud: dict, crashed: np.ndarray, far: float) -> None:
        """Which of his copies crashed where he did? Their reaction time is probably his."""
        same = np.abs(crashed - far) < 0.09
        known = float(self.odds[same].sum() / self.odds.sum())
        if same.any():
            self.odds = np.maximum(self.odds * np.maximum(self.nearly(same), 0.12), 1e-6)
        best = self.likely
        step = int(far / DT)
        if (self.unsure < 0.01 or self.tries > 6) and not self.try_another(step):  # nothing helps here, so look for another way
            spot = [step, float(cloud["y"][best])]
            self.memory.setdefault("spots", []).append(spot)
            self.memory["spots"] = self.memory["spots"][-40:]
            self.plan.avoid([spot])
        rows = (self.odds / self.odds.max()).reshape(len(self.PULLS), -1)
        self.odds = np.concatenate([np.convolve(np.pad(row, 1, mode="edge"), [0.04, 0.92, 0.04], "valid") for row in rows]) + 1e-6
        self.remember()

    def play(self, minutes: float = 10, heard: Any = None) -> str:
        self.n, self.strip, self.still, self.image, self.flying, self.since, self.ran = -1, None, None, None, 0.0, None, None
        self.changed = self.checked = begun = self.game.now()
        try:
            while True:
                start = self.wait_for_start()
                self.tries += 1
                now["text"] = f"playing Geometry Dash, attempt {self.tries}. {self.report()}"
                jump = self.delay is not None
                self.flying = 0.0
                made_it, far = self.attempt(start, jump)
                if not jump:                                  # the first time he only finds out when the clock starts
                    wait = far - self.idle if self.idle else 0.0
                    if -0.03 < wait < 0.8 and not made_it:     # otherwise he joined in the middle, so he looks once more
                        self.delay = wait
                    elif self.tries >= 5:
                        raise Trouble("This doesn't look like the start of that level. Is it the right one, in normal mode and from the beginning?")
                    continue
                if made_it:
                    self.best = 100.0
                    self.remember()
                    return f"BEAT IT on attempt {self.tries}!"
                self.best_time = max(self.best_time, far)
                self.best = self.percent(self.best_time)
                self.said.append(round(self.percent(far)))
                why = "time is up" if self.game.now() - begun > minutes * 60 else "the user said something" if heard and heard() else ""
                if why:
                    return f"stopped because {why}. {self.report()}"
        finally:
            self.game.hold(False)

    def report(self) -> str:
        return f"Best {self.best:.0f}% in {self.tries} attempts. The last ones got to {', '.join(f'{p}%' for p in self.said[-12:]) or 'nowhere'}."


def find(name: str, maps: Path, saves: Path) -> tuple[str, dashmap.Things]:
    """The map of an official level, or of one that was downloaded or made in the game."""
    try:
        which = number(name)
        return NAMES[which - 1], dashmap.read(maps / f"{which}.txt")
    except Trouble:
        mine = dashmap.saved(saves)
        want = re.sub(r"\W", "", name.lower())
        hits = sorted((n for n in mine if want and want in re.sub(r"\W", "", n.lower())), key=len)
        if not hits:
            raise Trouble(f"I don't have a map called {name}. I know the official levels ({', '.join(NAMES)}) and what's saved on this PC "
                          f"({', '.join(mine) or 'nothing yet'}). For another one: download it in the game, close the game once so it's saved, and copy it "
                          "with the copy button on its page if there is one.") from None
        return hits[0], dashmap.unpack(mine[hits[0]]["level"]) if mine[hits[0]]["own"] else _online(hits[0])


def _online(name: str) -> dashmap.Things:
    raise Trouble(f"{name} is somebody's online level, and beating it with a program would put stars and a score on the user's account that they "
                  "didn't earn. Ask them to copy it in the game (the copy button on the level's page), then I can play the copy.")


PLANS: dict[str, Plan] = {}


def practise(name: str, things: dashmap.Things) -> Plan:
    """Go through a level in his own copy first. The last two are kept, so playing again starts right away."""
    if name in PLANS and PLANS[name].size == len(things):
        return PLANS[name]
    level = Map(things)
    if level.cant:
        raise Trouble(f"I can't play {name} yet, because it has {' and '.join(level.cant)}. I know the cube, ship, ball, UFO and wave, all rings and "
                      "pads, gravity, sizes and speeds.")
    plan = Plan(level)
    if not plan.worth:
        raise Trouble(f"I practised {name} in my copy, but only found a way to {level.percent(plan.reached * EVERY):.0f}%, so I can't beat it yet.")
    plan.size = len(things)
    while len(PLANS) > 1:
        PLANS.pop(next(iter(PLANS)))
    PLANS[name] = plan
    return plan


def go(name: str, minutes: float, memory: dict, heard: Any = None) -> tuple[str, np.ndarray]:
    """Play a level in the real game. (what came out of it, the last picture)."""
    game = Game()
    try:
        name, things = find(name, game.maps, Path(os.environ.get("LOCALAPPDATA", "")) / "GeometryDash")
        began = time.perf_counter()
        now["text"] = f"practising {name} in your own copy before the first real attempt"
        plan = practise(name, things)
        ready = f"I practised it in my own copy for {time.perf_counter() - began:.0f} seconds first. "
        mine = memory.setdefault(name, {})
        for key in ("lag", "heavy", "unsure"):                          # these are the same for every level
            if key in memory:
                mine.setdefault(key, memory[key])
        game.to_front()
        sys.setswitchinterval(0.0005)                         # nothing else of his may hold up a jump
        if pc.WINDOWS:
            pc.ctypes.windll.kernel32.SetThreadPriority(pc.ctypes.c_void_p(-2), 2)
        him = Dash(game, plan, mine)
        try:
            said = him.play(minutes, heard)
        except Trouble as exc:
            said = f"Stopped: {exc}" + (f" {him.report()}" if him.said else "")
        finally:
            if him.delay is not None:
                him.remember()
                memory.update({key: mine[key] for key in ("lag", "heavy", "unsure")})
            if pc.WINDOWS:
                pc.ctypes.windll.kernel32.SetThreadPriority(pc.ctypes.c_void_p(-2), 0)
        return f"{name}: {ready}{said}", game.frame()[0]
    finally:
        game.close()
