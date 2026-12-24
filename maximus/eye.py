"""The Eye: grabs the screen fast, notices change, and packs motion into one picture.

Nothing here is written to disk. Live frames sit in memory for half a minute and are then gone.
"""

from __future__ import annotations

import base64
import collections
import queue
import threading
import time
from typing import Any, Callable

import cv2
import mss
import numpy as np

from . import pc

LIVE_FPS = 20
KEEP_SECONDS = 30
REFLEX_FPS = 20
WATCH_FPS = 4                             # all day long, so it has to be so little that nobody notices


def tiny(image: np.ndarray) -> np.ndarray:
    """64 x 36, in a whole step first: other sizes wake up every core of the processor, and he does this all day."""
    h, wd = image.shape[:2]
    if h % 36 or wd % 64:
        y, x = max(1, h // 36), max(1, wd // 64)
        image = cv2.resize(image[:h - h % y, :wd - wd % x], (wd // x, h // y), interpolation=cv2.INTER_AREA)
        return cv2.resize(image, (64, 36), interpolation=cv2.INTER_LINEAR)
    return cv2.resize(image, (64, 36), interpolation=cv2.INTER_AREA)


class Frame:
    __slots__ = ("t", "_image", "_small", "thumb")

    def __init__(self, image: np.ndarray, t: float | None = None):
        self.t = t or time.monotonic()
        self._image: np.ndarray | None = image
        self._small: bytes | None = None
        self.thumb = cv2.cvtColor(tiny(image), cv2.COLOR_BGR2GRAY)

    @property
    def image(self) -> np.ndarray:
        image = self._image
        return image if image is not None else cv2.imdecode(np.frombuffer(self._small, np.uint8), cv2.IMREAD_COLOR)

    def pack(self) -> None:
        """Older moments take twenty times less memory this way."""
        if self._small is None:
            self._small = jpeg(self._image, 80)
            self._image = None


def fit(image: np.ndarray, longest: int) -> np.ndarray:
    h, wd = image.shape[:2]
    scale = longest / max(h, wd)
    if scale >= 1:
        return image
    return cv2.resize(image, (round(wd * scale), round(h * scale)), interpolation=cv2.INTER_AREA)


def halved(image: np.ndarray) -> np.ndarray:
    """Half, a third or a quarter of the size, but at least 960 long. Whole steps are many times cheaper than any other size."""
    h, wd = image.shape[:2]
    k = max(h, wd) // 960
    return cv2.resize(image[:h - h % k, :wd - wd % k], (wd // k, h // k), interpolation=cv2.INTER_AREA) if k > 1 else image


def jpeg(image: np.ndarray, quality: int = 78) -> bytes:
    ok, buf = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Could not encode the screenshot")
    return buf.tobytes()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def difference(a: Frame | None, b: Frame | None) -> float:
    """0 = identical. Averages overall change with the busiest patch, so a small popup still counts."""
    if a is None or b is None:
        return 255.0
    d = cv2.absdiff(a.thumb, b.thumb)
    patches = d.reshape(4, 9, 8, 8).mean(axis=(1, 3))
    return float((d.mean() + patches.max()) / 2)


class Screen:
    """Takes the plain pictures of the screen, all on one thread that lives as long as he does. The library behind it
    damages memory when a thread that used it ends, and that could take him down at a random moment."""

    def __init__(self) -> None:
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def ask(self, area: dict | None = None) -> Any:
        """The picture of an area. Without one, the list of monitors."""
        with self._lock:
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="screen", daemon=True)
                self._thread.start()
        back: queue.SimpleQueue = queue.SimpleQueue()
        self._jobs.put((area, back))
        got = back.get()
        if isinstance(got, Exception):
            raise got
        return got

    def _work(self) -> None:
        kept = None
        while True:
            area, back = self._jobs.get()
            try:
                if area is None:
                    with mss.MSS() as s:                      # a fresh one, so a screen you just plugged in counts
                        back.put([{k: m[k] for k in ("left", "top", "width", "height")} for m in s.monitors[1:]])
                else:
                    kept = kept or mss.MSS()
                    back.put(np.asarray(kept.grab(area))[:, :, :3])
            except Exception as exc:
                kept = None                                   # start fresh next time
                back.put(exc)


SCREEN = Screen()


class Quick:
    """The graphics card's own copy of a screen: about 2 ms a picture instead of 25, and it knows when nothing has changed.
    Windows gives out one per screen, so everything that watches the same screen shares it."""

    _cards: dict[tuple, dict] = {}
    _lock = threading.RLock()

    def __init__(self, key: tuple, card: dict):
        self._key, self._card, self._seen = key, card, 0

    @classmethod
    def on(cls, area: dict) -> "Quick | None":
        """None when this screen can't be watched like that, such as one that is turned on its side."""
        key = tuple(area[k] for k in ("left", "top", "width", "height"))
        with cls._lock:
            if key not in cls._cards:
                if not (cam := cls._open(area)):
                    return None
                cls._cards[key] = {"cam": cam, "picture": None, "n": 0, "users": 0}
            cls._cards[key]["users"] += 1
            return cls(key, cls._cards[key])

    @staticmethod
    def _open(area: dict):
        try:
            import dxcam
            factory = dxcam.__dict__.get("__factory") or getattr(dxcam, "_get_factory", lambda: None)()
            outputs = factory.outputs if factory else [[None]]
            for d, outs in enumerate(outputs):
                for o, out in enumerate(outs):
                    rect = out.desc.DesktopCoordinates if out else None
                    if rect is None or (rect.left == area["left"] and rect.top == area["top"]):
                        cam = dxcam.create(device_idx=d, output_idx=o, output_color="BGR")
                        if cam and (cam.width, cam.height) == (area["width"], area["height"]):
                            return cam
                        if cam:
                            cam.release()
        except Exception:
            pass
        return None

    def latest(self) -> tuple[np.ndarray | None, int]:
        """The newest picture and its number, which goes up with every change on the screen."""
        with self._lock:
            got = self._card["cam"].grab()
            if got is not None:
                self._card["picture"], self._card["n"] = got, self._card["n"] + 1
            return self._card["picture"], self._card["n"]

    def grab(self) -> np.ndarray | None:
        """Only what this watcher hasn't had yet."""
        picture, n = self.latest()
        if n == self._seen:
            return None
        self._seen = n
        return picture

    def release(self) -> None:
        with self._lock:
            if self._card:
                self._card["users"] -= 1
                if self._card["users"] <= 0 and self._cards.pop(self._key, None):
                    self._card["cam"].release()
                self._card = {}


class Window:
    """Quick pictures of one window, for playing a game in it."""

    def __init__(self, area: Callable[[], dict]):
        self.area, self._screen, self._spot = area, None, None
        self.n = 0                                            # goes up with every new picture

    def grab(self) -> np.ndarray:
        a = self.area()
        spot = tuple(a.values())
        if spot != self._spot:                                # it was moved, or went fullscreen
            self.close()
            self._spot = spot
            home = next((m for m in SCREEN.ask() if m["left"] <= a["left"] + 8 and m["top"] <= a["top"] + 8 and a["left"] + a["width"] <= m["left"]
                         + m["width"] + 8 and a["top"] + a["height"] <= m["top"] + m["height"] + 8), None)  # some games make it a pixel too big
            self._screen = (Quick.on(home), home) if home else None
        if self._screen and self._screen[0]:
            try:
                picture, self.n = self._screen[0].latest()
                if picture is not None:
                    x, y = a["left"] - self._screen[1]["left"], a["top"] - self._screen[1]["top"]
                    part = picture[max(y, 0):max(y + a["height"], 0), max(x, 0):max(x + a["width"], 0)]
                    if part.shape[:2] != (a["height"], a["width"]):  # black where it sticks out
                        up, left = max(-y, 0), max(-x, 0)
                        part = cv2.copyMakeBorder(part, up, a["height"] - part.shape[0] - up, left, a["width"] - part.shape[1] - left, cv2.BORDER_CONSTANT)
                    return part
            except Exception:                                 # the screen's mode changed, so set it up again next time
                self.close()
        self.n += 1
        return SCREEN.ask(a)

    def close(self) -> None:
        if self._screen and self._screen[0]:
            self._screen[0].release()
        self._screen = self._spot = None


class Closed(ValueError):
    def __init__(self) -> None:
        super().__init__("The Eye is closed, so nobody can look at the screen. You can open it in Menu, Settings.")


class Eye:
    def __init__(self) -> None:
        self.closed = False               # the user's choice: no picture leaves this class while it is on
        self.monitor = -1                 # the screen he looks at by himself; -1 is the one you're working on
        self.count = 1
        self.error = ""
        self.fps = 0.0
        self.last_view: tuple[int, int, float] | None = None  # left, top, screen pixels per image pixel
        self.views: dict[str, dict[int, tuple[int, int, float]]] = {}  # the same for each task and each screen, so two tasks can't mix up
        self.newest: dict[str, int] = {}  # which screen each task saw last
        self.hide_overlay: Callable[[bool], bool | None] = lambda hidden: None
        self._frames: collections.deque[Frame] = collections.deque(maxlen=LIVE_FPS * KEEP_SECONDS)
        self._latest: Frame | None = None
        self._pace = LIVE_FPS
        self._stop = threading.Event()
        self._poke = threading.Event()
        self._thread: threading.Thread | None = None
        self._live = False                # somebody needs it fast, such as the coach
        self._watch = False               # always on, slowly, so he knows what just happened when you talk to him
        self.rest = False                 # a game needs every millisecond right now
        self._new = threading.Condition()
        self.reflex: Callable[[np.ndarray, dict], bool] | None = None    # sees every picture in full, and says if it wants more of them

    # -- monitors -----------------------------------------------------------------
    @staticmethod
    def monitors() -> list[dict]:
        return SCREEN.ask()

    def _which(self, mons: list[dict], screen: int = 0) -> int:
        """Screens count from 1. Without a number it's the one from the settings, or else the one you're working on."""
        self.count = len(mons)
        if screen:
            if not 1 <= screen <= len(mons):
                raise ValueError(f"There is no screen {screen}, only {len(mons)}")
            return screen - 1
        if 0 <= self.monitor < len(mons):
            return self.monitor
        return self.on(mons, pc.front_spot()) if len(mons) > 1 else 0

    @staticmethod
    def on(mons: list[dict], spot: tuple[int, int] | None) -> int:
        return next((i for i, m in enumerate(mons) if spot and 0 <= spot[0] - m["left"] < m["width"] and 0 <= spot[1] - m["top"] < m["height"]), 0)

    def _area(self) -> dict:
        mons = self.monitors()
        return mons[self._which(mons)]

    # -- one-off looks ---------------------------------------------------------------
    def snapshot(self, longest: int = 1568, box: list[float] | None = None, settle: float = 0, screen: int = 0, who: str = "") -> bytes:
        """A crisp picture right now. box = [left, top, right, bottom] in 0..1 to zoom in. With settle, wait up to that
        many seconds for the screen to stop moving first, so a quick app costs a moment and a slow one still gets time."""
        if self.closed:
            raise Closed
        mons = self.monitors()
        which = self._which(mons, screen)
        area = dict(mons[which])
        if box:
            x0, y0, x1, y1 = [min(max(float(v), 0.0), 1.0) for v in box]
            if x1 - x0 < 0.02 or y1 - y0 < 0.02:
                raise ValueError("That zoom box is too small")
            area = {"left": area["left"] + round(x0 * area["width"]), "top": area["top"] + round(y0 * area["height"]),
                    "width": round((x1 - x0) * area["width"]), "height": round((y1 - y0) * area["height"])}
        already = self.hide_overlay(True) is False
        try:
            if not already:
                time.sleep(0.05)  # let Windows redraw without our own window in the shot
            image = SCREEN.ask(area)
            ends, still = time.monotonic() + settle, 0
            while still < 2 and time.monotonic() < ends:
                time.sleep(0.035)
                now = SCREEN.ask(area)
                still = still + 1 if difference(Frame(image), Frame(now)) < 0.6 else 0
                image = now
        finally:
            self.hide_overlay(False)
        if self.closed:                   # it was closed while he looked
            raise Closed
        small = fit(image, longest)
        if who:
            self.remember(who, which + 1, (area["left"], area["top"], area["width"] / small.shape[1]))
        return jpeg(small, 82)

    def calm(self, seconds: float, screen: int = 0, still: float = 0.8, stop: Callable[[], bool] = lambda: False) -> float:
        """Wait up to that long, but not longer than until the screen has changed and then stopped moving. Returns how long it was."""
        mons = self.monitors()
        area = mons[self._which(mons, screen)]
        began = quiet = time.monotonic()
        last, changed = Frame(SCREEN.ask(area)), False
        while (now := time.monotonic()) - began < seconds and not stop():
            if changed and now - quiet >= still:
                break
            time.sleep(min(0.08, max(0.0, began + seconds - now)))
            new = Frame(SCREEN.ask(area))
            if difference(last, new) >= 0.6:
                changed, quiet = True, time.monotonic()
            last = new
        return time.monotonic() - began

    def remember(self, who: str, screen: int, view: tuple[int, int, float]) -> None:
        self.views.setdefault(who, {})[screen] = view
        self.newest[who] = screen

    def to_screen(self, x: float, y: float, who: str = "", screen: int = 0) -> tuple[int, int]:
        """Turn a point in the last picture this task saw (of that screen) into a real position."""
        seen = self.views.get(who)
        view = seen.get(int(screen) or self.newest.get(who, 0)) if seen else self.last_view
        if not view:
            raise ValueError(f"Look at screen {screen} first, then use positions from that picture" if screen else
                             "Look at the screen first, then use positions from that picture")
        left, top, scale = view
        return round(left + x * scale), round(top + y * scale)

    # -- watching ------------------------------------------------------------------------
    @property
    def watching(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    @property
    def live(self) -> bool:
        return self._live and self.watching

    def watch(self, on: bool) -> None:
        """Keep an eye on the screen the whole time, like a film of the last half minute. It never leaves the memory by itself."""
        self._watch = on
        if on:
            if not self._live:
                self._slow()
            self._go()
        elif not self._live:
            self._end()

    def start(self, fps: int = LIVE_FPS, keep: int = KEEP_SECONDS) -> None:
        if self.live:
            return
        self.error, self._pace = "", fps
        with self._new:
            self._frames = collections.deque(self._frames, maxlen=fps * keep)
            self._latest = None
        self._live = True
        self._go()

    def stop(self) -> None:
        """Back to the slow watching, if that is on."""
        self._live = False
        if not self._watch:
            return self._end()
        self._slow()
        self._go()

    def _slow(self) -> None:
        with self._new:
            self._frames = collections.deque(self._frames, maxlen=WATCH_FPS * KEEP_SECONDS)

    def _go(self) -> None:
        self._poke.set()
        if not self.watching:
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="eye", daemon=True)
            self._thread.start()

    def _end(self) -> None:
        self._stop.set()
        self._poke.set()
        if self._thread:
            self._thread.join(timeout=2)
        self._thread = None
        self._frames.clear()
        self._latest = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._film()
            except Exception as exc:                          # the screen is locked, or a game went fullscreen
                if self._live:
                    self.error = f"Screen capture stopped: {exc}"
                if not self._watch:
                    return
                self._stop.wait(2)

    def _film(self) -> None:
        hidden, camera, tried = False, None, False
        count, since, pushed = 0, time.monotonic(), 0.0
        try:
            area = self._area()
            while not self._stop.is_set():
                began, live = time.monotonic(), self._live
                quick = live or area["width"] >= area["height"]     # on a turned screen the driver works 20 times harder for it
                if quick and not camera and not tried:
                    camera, tried = Quick.on(area), True
                elif not quick:
                    if camera:
                        camera.release()
                    camera, tried = None, False
                if live != hidden:
                    self.hide_overlay(live)                   # all day long you'd miss him in your own screenshots
                    hidden = live
                pace = keep = self._pace if live else WATCH_FPS if camera else WATCH_FPS / 2
                image = None if self.rest and not live else camera.grab() if camera else SCREEN.ask(area)
                if image is not None:
                    if self.reflex and self.reflex(image, area):
                        pace = max(pace, REFLEX_FPS)
                    if began - pushed > 0.9 / keep:           # the extra pictures are only for the reflex
                        frame = Frame(halved(image))
                        if live or difference(self._latest, frame) > 0.05:
                            self.push(frame)
                        pushed = began
                        count += 1
                if began - since >= 1:
                    self.fps, count, since = round(count / (began - since), 1), 0, began
                    if self.monitor < 0 and (now := self._area()) != area:  # you went on on your other screen
                        if camera:
                            camera.release()
                        area, camera, tried = now, None, False
                self._poke.wait(max(0.0, 1 / pace - (time.monotonic() - began)))
                self._poke.clear()
        finally:
            self.fps = 0.0
            if camera:
                camera.release()
            if hidden:
                self.hide_overlay(False)

    def push(self, frame: Frame) -> None:
        with self._new:
            before, self._latest = self._latest, frame
            self._frames.append(frame)
            self._new.notify_all()
        if before:
            before.pack()

    def moments(self, seconds: float = 12, most: int = 6) -> np.ndarray | None:
        """What went on in the last seconds as one sheet, oldest first, with more pictures where more happened. None if nothing moved."""
        now, frames = time.monotonic(), [] if self.closed else list(self._frames)
        recent = [f for f in frames if now - f.t <= seconds]
        frames = frames[max(0, len(frames) - len(recent) - 1):]                 # and how it looked just before that
        if len(frames) < 2 or max(difference(f, frames[-1]) for f in frames[:-1]) < 3:
            return None
        steps = np.cumsum([0.0, *(difference(a, b) for a, b in zip(frames, frames[1:]))])
        times = np.array([max(f.t, now - seconds) for f in frames])
        times -= times[0]
        part = steps / max(steps[-1], 1e-6) + times / max(times[-1], 1e-6)
        chosen = sorted({int(np.abs(part - 2 * i / (most - 1)).argmin()) for i in range(most)})
        tall = np.greater(*frames[-1].image.shape[:2])
        wide, high, across = (240, 426, most) if tall else (426, 240, 3)
        sheet = np.zeros((high * -(-len(chosen) // across), wide * min(across, len(chosen)), 3), np.uint8)
        for n, i in enumerate(chosen):
            picture = frames[i].image
            scale = min(wide / picture.shape[1], high / picture.shape[0])
            tile = cv2.resize(picture, (max(1, int(picture.shape[1] * scale)), max(1, int(picture.shape[0] * scale))), interpolation=cv2.INTER_AREA)
            top, left = n // across * high, n % across * wide
            sheet[top:top + tile.shape[0], left:left + tile.shape[1]] = tile
            cv2.rectangle(sheet, (left, top), (left + 70, top + 20), (0, 0, 0), -1)
            cv2.putText(sheet, f"-{min(now - frames[i].t, seconds):.1f}s", (left + 5, top + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (255, 255, 255), 1, cv2.LINE_AA)
        return sheet

    def latest(self) -> Frame | None:
        return None if self.closed else self._latest

    def wait_change(self, since: Frame | None, threshold: float, timeout: float) -> Frame | None:
        """Block until the screen differs enough from `since`. None means it timed out."""
        deadline = time.monotonic() + timeout
        with self._new:
            while True:
                if self._latest is not None and difference(since, self._latest) >= threshold:
                    return self._latest
                left = deadline - time.monotonic()
                if left <= 0 or self._stop.is_set():
                    return None
                self._new.wait(left)

    def filmstrip(self, seconds: float = 1.5) -> np.ndarray | None:
        """Newest frame large, with three earlier moments beside it, so motion shows in one picture."""
        frames = [] if self.closed else list(self._frames)
        if not frames:
            return None
        now = frames[-1]
        big = fit(now.image, 960)
        h, wd = big.shape[:2]
        if h > wd:  # a portrait monitor has no room for a strip
            return big
        sw, sh = round(wd / 3), h // 3
        canvas = np.zeros((h, wd + sw, 3), np.uint8)
        canvas[:, :wd] = big
        for i in range(3):
            ago = seconds * (3 - i) / 3
            past = min(frames, key=lambda f: abs((now.t - f.t) - ago))
            tile = cv2.resize(past.image, (sw, sh), interpolation=cv2.INTER_AREA)
            cv2.rectangle(tile, (0, 0), (92, 22), (0, 0, 0), -1)
            cv2.putText(tile, f"-{now.t - past.t:.1f}s", (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1,
                        cv2.LINE_AA)
            canvas[i * sh:(i + 1) * sh, wd:] = tile
        return canvas
