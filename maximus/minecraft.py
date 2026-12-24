"""Plays your own Minecraft world as you, in real time.

Claude is far too slow to steer a game, so Claude only says what to do ("go there", "chop that tree") and the quick loop in
here does it. It reads the numbers on Minecraft's own F3 screen on every frame (where you are, where you look, which
block you aim at) and works the keys and mouse. Only single player: on servers this would be cheating.
"""

from __future__ import annotations

import ctypes
import io
import json
import math
import os
import re
import time
import zipfile
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from . import dragon, pc

HOME = Path(os.environ.get("APPDATA", "")) / ".minecraft"
EYES, REACH, TEXT_LINES = 1.62, 4.4, 44
DANGER = 7                                                    # health at which he stops and thinks instead of carrying on
SOFT = re.compile(r"(air|water|lava|grass|fern|flower|dandelion|poppy|bush|snow|vine|torch|sapling|mushroom|carpet|_leaves)$")
KINDS = ["status", "look_around", "aim", "turn", "go", "mine", "chop", "dig_down", "dig_up", "tunnel", "place", "use", "fight", "shoot", "dragon",
         "slot", "eat", "jump", "drop", "inventory", "close", "wait", "lay", "command", "build"]


SAID = re.compile(r"\b(commands?|cheat\w*|data ?packs?|world ?edit|op powers?)\b|(?<!\S)/(?:fill|give|setblock|tp|summon|clone|effect|time|gamemode)\b", re.I)
NOT = re.compile(r"\b(no|not|never|without|dont|don't|don’t|stop|instead of)\b[^.!?]{0,40}$", re.I)
BLIND = ("command", "build", "wait")                       # these don't need the F3 screen


class Trouble(ValueError):
    """Something in the game that Claude has to think about."""


# -- reading ------------------------------------------------------------------------------------------------------------
class Letters:
    """Minecraft's own letters, taken from your copy of the game, so text on the F3 screen can be read exactly."""

    def __init__(self, sheet: np.ndarray):
        self.chars: dict[tuple[int, ...], str] = {}
        self.shapes: dict[str, np.ndarray] = {}
        if (fine := max(1, sheet.shape[0] // 128)) > 1:       # a texture pack with finer letters: only what one game pixel shows of them
            sheet = np.where(sheet[fine // 2::fine, fine // 2::fine] > 215, 255, 0)
        for code in range(33, 127):
            cell = sheet[code // 16 * 8:code // 16 * 8 + 8, code % 16 * 8:code % 16 * 8 + 8] > 0
            cell = cell[:, int(cell.any(0).argmax()):]        # some packs leave room in front of a letter
            wide = int(np.flatnonzero(cell.any(0)).max(initial=-1)) + 1
            if wide:
                self.shapes[chr(code)] = cell[:, :wide]
                self.chars[tuple(int(b) for b in (cell[:, :wide] * (1 << np.arange(8))[:, None]).sum(0))] = chr(code)

    def line(self, columns: list[int]) -> str:
        out, x, blank = [], 0, 0
        while x < len(columns):
            if not columns[x]:
                blank, x = blank + 1, x + 1
                if blank == 4:
                    out.append(" ")
                    blank = 0
                    if not any(columns[x:x + 12]):
                        break
                continue
            blank = 0
            for wide in range(8, 0, -1):
                if (ch := self.chars.get(tuple(columns[x:x + wide]))) and (x + wide >= len(columns) or not columns[x + wide]):
                    out.append(ch)
                    x += wide + 1
                    break
            else:
                x += 1
        return "".join(out).strip()


class Look:
    """What one frame of the game says."""

    def __init__(self) -> None:
        self.x = self.y = self.z = self.yaw = self.pitch = 0.0
        self.ok = self.single = False
        self.block: tuple[int, int, int] | None = None
        self.name = self.fluid = self.entity = self.biome = self.world = ""
        self.health: int | None = None
        self.food: int | None = None

    def says(self) -> str:
        aim = f"{self.name} at {self.block[0]} {self.block[1]} {self.block[2]}" if self.block else "nothing within 20 blocks"
        parts = [f"position {self.x:.1f} {self.y:.1f} {self.z:.1f}", f"facing yaw {self.yaw:.0f} pitch {self.pitch:.0f}", f"aiming at {aim}"]
        parts += [f"{self.fluid} in view"] if self.fluid else []
        parts += [f"creature in the crosshair: {self.entity}"] if self.entity else []
        parts += [f"health {self.health}/20"] if self.health is not None else []
        parts += [f"food {self.food}/20"] if self.food is not None else []
        return ", ".join(parts + [p for p in (self.biome, self.world) if p])


class Reader:
    def __init__(self, letters: Letters, icons: dict[str, np.ndarray], scale: int, others: list[Letters] | None = None):
        self.letters, self.scale, self.others = letters, scale, others or []
        self.icons = {name: (icon[:, :, :3][icon[:, :, 3] > 127].astype(np.int16), icon[:, :, 3] > 127) for name, icon in icons.items()}

    def lines(self, small: np.ndarray) -> tuple[list[str], list[str]]:
        """The left and right column of the F3 screen. `small` has one pixel per game pixel."""
        high, wide = small.shape[:2]
        count = min((high - 9) // 9, TEXT_LINES)
        top = small[2:2 + 9 * count]
        bright = (top[:, :, 0] > 200) & (top[:, :, 1] > 200) & (top[:, :, 2] > 200)
        rows = np.packbits(bright.reshape(count, 9, wide)[:, :8], axis=1, bitorder="little")[:, 0]
        left, right = [], []
        for row in rows:
            used = np.flatnonzero(row)
            if not len(used):
                left.append("")
                right.append("")
                continue
            gaps = np.flatnonzero(np.diff(used) > 10)         # words are closer together than this, the two columns aren't
            a = used[gaps[0]] if len(gaps) else used[-1]
            b = used[gaps[-1] + 1] if len(gaps) else used[0]
            left.append(self.letters.line(row[2:a + 1].tolist()) if used[0] < 16 else "")
            right.append(self.letters.line(row[b:wide - 1].tolist()) if used[-1] > wide - 16 else "")
        return left, right

    def strip(self, image: np.ndarray) -> np.ndarray:
        """The bottom of the screen with one pixel per game pixel, each the average of what is there, so fine texture packs work too."""
        g, (high, wide) = self.scale, image.shape[:2]
        rows, columns = -(-high // g), -(-wide // g)          # the game rounds up, and counts from the middle of that
        top = max(0, rows - 60)
        part = image[top * g:, :, :3]
        if rows * g != high or columns * g != wide:
            part = cv2.copyMakeBorder(part, 0, rows * g - high, 0, columns * g - wide, cv2.BORDER_REPLICATE)
        return cv2.resize(part, (columns, rows - top), interpolation=cv2.INTER_AREA) if g > 1 else part

    def bar(self, small: np.ndarray, kind: str) -> int | None:
        """Hearts or food, 0 to 20. None if they aren't on screen."""
        for wobble in ((0,), (0, -1, 1, -2)):                 # they wobble when you're nearly dead
            if (got := self._bar(small, kind, wobble)) is not None:
                return got
        return None

    def _bar(self, small: np.ndarray, kind: str, wobble: tuple) -> int | None:
        high, wide = small.shape[:2]
        total, sure = 0, 0
        for i in range(10):
            x = wide // 2 - 91 + i * 8 if kind == "heart" else wide // 2 + 91 - i * 8 - 9
            best = (1e9, 0)
            for dy in wobble:
                spot = small[high - 39 + dy:high - 30 + dy, x:x + 9].astype(np.int16)
                if spot.shape != (9, 9, 3):
                    return None
                for worth, name in ((2, "full"), (1, "half"), (0, "empty")):
                    colours, seen = self.icons[f"{kind}_{name}"]
                    best = min(best, (float(np.abs(spot[seen] - colours).mean()), worth))
            sure += best[0] < 26
            total += best[1]
        return total if sure >= 7 else None

    def find(self, image: np.ndarray) -> Look:
        """The same as read, but when it can't, try the other letters and menu sizes. A texture pack or a setting may have changed."""
        before = self.letters, self.scale
        most = max(1, min(image.shape[1] // 320, image.shape[0] // 240))
        for self.letters in [before[0], *(o for o in self.others if o is not before[0])]:
            for self.scale in [before[1], *(g for g in range(most, 0, -1) if g != before[1])]:
                if (look := self.read(image)).ok:
                    return look
        self.letters, self.scale = before
        return look

    def read(self, image: np.ndarray) -> Look:
        g, look = self.scale, Look()
        small = image[g // 2::g, g // 2::g]
        left, right = self.lines(small)
        place = way = False
        for text in left:
            if m := re.match(r"XYZ: (-?[\d.]+) / (-?[\d.]+) / (-?[\d.]+)", text):
                look.x, look.y, look.z = map(float, m.groups())
                place = True
            elif re.match(r"Fac.ng:", text) and (m := re.search(r"\((-?[\d.]+) / (-?[\d.]+)\)", text)):
                look.yaw, look.pitch = float(m[1]), float(m[2])
                way = True
            elif text.startswith("Integrated server"):
                look.single = True
            elif re.match(r"B.ome:", text):
                look.biome = text[6:].strip().removeprefix("minecraft:")
            elif m := re.match(r"minecraft:(overworld|the_nether|the_end)", text):
                look.world = m[1]
        look.ok = place and way                               # one without the other would send him the wrong way
        for n, text in enumerate(left + [""] + right):
            both = left + [""] + right
            after = both[n + 1].removeprefix("minecraft:") if n + 1 < len(both) else ""
            if m := re.match(r"Targeted Block: (-?\d+), (-?\d+), (-?\d+)", text):
                look.block, look.name = (int(m[1]), int(m[2]), int(m[3])), after
            elif text.startswith("Targeted Fluid:"):
                look.fluid = after
            elif text.startswith("Targeted Entity"):
                look.entity = after or "something"
        low = self.strip(image)
        look.health, look.food = self.bar(low, "heart"), self.bar(low, "food")
        return look


def home_of(hwnd: int) -> tuple[Path, str]:
    """The folder and version this game really runs from. Launchers such as OneClient or Prism keep their own."""
    try:
        import psutil
        pid = ctypes.c_ulong()
        pc.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        game = psutil.Process(pid.value)
        said = game.cmdline()
        told = {a: b for a, b in zip(said, said[1:]) if a in ("--gameDir", "--version")}
        for folder in (told.get("--gameDir"), game.cwd()):
            if folder and (Path(folder) / "options.txt").is_file():
                return Path(folder), told.get("--version", "")
    except (OSError, ValueError, psutil.Error):
        pass
    return HOME, ""


def settings(folder: Path | None = None) -> dict[str, str]:
    try:
        rows = ((folder or HOME) / "options.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    return dict(r.split(":", 1) for r in rows if ":" in r)


def jars(folder: Path, version: str = "") -> list[Path]:
    """Copies of the game itself, the right version first."""
    found = list((HOME / "versions").glob("*/*.jar"))
    for up in list(folder.parents)[:3]:                       # launchers keep them next to the game's folder
        found += [*up.glob("versions/*/*.jar"), *up.glob("metadata/versions/*/*.jar"), *up.glob("libraries/com/mojang/minecraft/*/*client.jar")]
    right = lambda p: bool(version) and (p.parent.name == version or p.parent.name.startswith(version + "-"))
    return sorted(found, key=lambda p: (right(p), p.stat().st_mtime), reverse=True)


def pack_letters(folder: Path) -> list[Letters]:
    """The letters of the texture packs, the ones in use first."""
    try:
        using = [str(p).removeprefix("file/") for p in json.loads(settings(folder).get("resourcePacks", "[]"))][::-1]
        packs = sorted((folder / "resourcepacks").iterdir(), key=lambda p: using.index(p.name) if p.name in using else 99)
    except (OSError, ValueError):
        return []
    out, name = [], "assets/minecraft/textures/font/ascii.png"
    for pack in packs[:40]:
        try:
            if pack.is_dir():
                data = (pack / name).read_bytes()
            else:
                with zipfile.ZipFile(pack) as z:
                    data = z.read(name)
            from PIL import Image
            sheet = np.array(Image.open(io.BytesIO(data)).convert("RGBA"))[:, :, 3]
            if sheet.shape[0] == sheet.shape[1] and sheet.shape[0] % 128 == 0:
                out.append(Letters(sheet))
        except (KeyError, OSError, zipfile.BadZipFile):
            continue
    return out


def packs(folder: Path) -> list[Path]:
    """The texture packs that are switched on, the one that wins first."""
    try:
        using = json.loads(settings(folder).get("resourcePacks", "[]"))
    except ValueError:
        return []
    return [p for name in using[::-1] if str(name).startswith("file/") and (p := folder / "resourcepacks" / name[5:]).exists()]


def sized(icon: np.ndarray, wide: int, high: int) -> np.ndarray:
    """A finer picture brought back to the game's own pixels, without see-through parts colouring the rest."""
    if icon.shape[:2] == (high, wide):
        return icon
    alpha = icon[:, :, 3:].astype(np.float32) / 255
    small = cv2.resize(np.dstack([icon[:, :, :3] * alpha, alpha]), (wide, high), interpolation=cv2.INTER_AREA)
    small[:, :, :3] /= np.maximum(small[:, :, 3:], 1e-3)
    return np.dstack([small[:, :, :3].clip(0, 255), small[:, :, 3] * 255]).round().astype(np.uint8)


def pictures(names: dict[str, tuple[int, int]], folder: Path, version: str = "") -> dict[str, list[np.ndarray]]:
    """How these look on this very screen: out of the packs that are switched on, or else out of the game. More than one when it moves."""
    from PIL import Image
    found: dict[str, list[np.ndarray]] = {}
    for home in [*packs(folder), *jars(folder, version)]:
        try:
            box = None if home.is_dir() else zipfile.ZipFile(home)
        except (OSError, zipfile.BadZipFile):
            continue
        for name, (wide, high) in names.items():
            path = f"assets/minecraft/textures/{name}.png"
            if name in found:
                continue
            try:
                icon = np.array(Image.open(io.BytesIO(box.read(path) if box else (home / path).read_bytes())).convert("RGBA"))
            except (KeyError, OSError, ValueError):
                continue
            tall = max(1, round(icon.shape[0] * wide / icon.shape[1] / high))                  # moving pictures are stacked
            step = icon.shape[0] // tall
            found[name] = [sized(icon[i * step:(i + 1) * step], wide, high) for i in range(0, tall, max(1, tall // 24))]
        if box:
            box.close()
        if len(found) == len(names):
            return found
    raise Trouble("I need Minecraft Java Edition on this PC, started at least once")


def from_the_game(folder: Path | None = None, version: str = "") -> tuple[Letters, dict[str, np.ndarray]]:
    """Letters and hearts come out of the Minecraft on this PC."""
    folder, kinds = folder or HOME, (("heart", "heart/container", "heart/full", "heart/half"), ("food", "food_empty", "food_full", "food_half"))
    art = pictures({"gui/sprites/hud/" + n: (9, 9) for _, *names in kinds for n in names}, folder, version)
    icons = {}
    for kind, empty, full, half in kinds:
        for name, over in (("empty", None), ("full", full), ("half", half)):
            icon = art["gui/sprites/hud/" + empty][0].copy()
            if over:
                top = art["gui/sprites/hud/" + over][0]
                icon[top[:, :, 3] > 127] = top[top[:, :, 3] > 127]
            icons[f"{kind}_{name}"] = icon[:, :, [2, 1, 0, 3]]
    from PIL import Image
    for jar in jars(folder, version):
        try:
            with zipfile.ZipFile(jar) as z:
                return Letters(np.array(Image.open(io.BytesIO(z.read("assets/minecraft/textures/font/ascii.png"))).convert("RGBA"))[:, :, 3]), icons
        except (KeyError, OSError, zipfile.BadZipFile):
            continue
    raise Trouble("I need Minecraft Java Edition on this PC, started at least once")


# -- the real window, keys and mouse ------------------------------------------------------------------------------------------
class Game:
    """The only part that touches the real computer. Tests swap it for a pretend world."""

    def __init__(self, own_esc: Any = None):
        self.options, self.own_esc = {}, own_esc
        self.hwnd, self.title, self.held = 0, "", set()
        self.folder, self.version = HOME, ""
        from .eye import Window
        self.window = Window(self.area)

    def find(self) -> None:
        from .hand import Hand
        rows = [r for r in Hand.windows() if r[2].lower() in ("javaw.exe", "java.exe") and re.search(r"minecraft|lunar", r[1], re.I)]
        if not rows:
            raise Trouble("Minecraft isn't open. Ask the user to open their single player world.")
        if re.search(r"multiplayer|realms", rows[0][1], re.I):
            raise Trouble("They're on a multiplayer server. I only play in their own single player world, because bots get people banned.")
        self.hwnd, self.title = rows[0][0], rows[0][1]
        self.folder, self.version = home_of(self.hwnd)
        self.options = settings(self.folder)                  # they may have changed something since

    def area(self) -> dict:
        return pc.inside(self.hwnd)

    def to_front(self) -> None:
        if not pc.to_front(self.hwnd):
            raise Trouble("I can't bring Minecraft to the front. Ask the user to click on it once.")

    def front(self) -> bool:
        return pc.user32.GetForegroundWindow() == self.hwnd

    def grab(self) -> np.ndarray:
        area = self.area()
        if area["width"] < 300 or area["height"] < 200:
            raise Trouble("The Minecraft window is minimised or too small")
        return self.window.grab()

    @property
    def scale(self) -> int:
        area, want = self.area(), int(self.options.get("guiScale", "0") or 0)
        most = max(1, min(area["width"] // 320, area["height"] // 240))
        return min(want, most) if want else most

    @property
    def turn_size(self) -> float:
        """Degrees one mouse step turns you, by Minecraft's own formula."""
        return (float(self.options.get("mouseSensitivity", "0.5")) * 0.6 + 0.2) ** 3 * 8 * 0.15

    @property
    def fov(self) -> float:
        return 70 + 40 * float(self.options.get("fov", "0") or 0)

    def bound(self, what: str) -> str:
        return self.options.get(f"key_key.{what}", {
            "forward": "key.keyboard.w", "back": "key.keyboard.s", "left": "key.keyboard.a", "right": "key.keyboard.d", "jump": "key.keyboard.space",
            "sneak": "key.keyboard.left.shift", "sprint": "key.keyboard.left.control", "attack": "key.mouse.left", "use": "key.mouse.right",
            "inventory": "key.keyboard.e", "drop": "key.keyboard.q", "chat": "key.keyboard.t", "debug.overlay": "key.keyboard.f3"}.get(what, "key.keyboard." + what.removeprefix("hotbar.")))

    def hold(self, what: str, down: bool) -> None:
        if (what in self.held) == down:
            return
        where, key = self.bound(what).removeprefix("key.").split(".", 1)
        if where == "mouse":
            pc._mouse(pc.BUTTONS.get(key, pc.BUTTONS["left"])[0 if down else 1])
        else:
            vk = pc._vk({"left.shift": "shift", "left.control": "ctrl", "left.alt": "alt"}.get(key, key))
            pc._send(pc._key(vk, pc.user32.MapVirtualKeyW(vk, 0), 0 if down else 2))
        (self.held.add if down else self.held.discard)(what)

    def esc(self) -> None:
        if self.own_esc:
            self.own_esc(False)                               # this Esc is for the game, not for stopping him
        pc._send(pc._key(0x1B, 1), pc._key(0x1B, 1, 2))
        time.sleep(0.08)
        if self.own_esc:
            self.own_esc(True)

    def move(self, dx: int, dy: int) -> None:
        pc._mouse(0x0001, dx, dy)

    def menu(self) -> bool:
        return pc.pointer_shown()

    def write(self, text: str) -> None:
        pc.type_text(text)
        pc.press("enter")

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def now(self) -> float:
        return time.monotonic()

    def let_go(self) -> bool:
        return pc.let_go.is_set()


# -- playing ---------------------------------------------------------------------------------------------------------------------
def angle(a: float) -> float:
    return (a + 180) % 360 - 180


class Player:
    def __init__(self, game: Any, reader: Reader):
        self.game, self.reader = game, reader
        self.last = Look()
        self.per_step = game.turn_size
        self.food_slot = 0
        self.heard: Any = None
        self.now = ""                                         # for when they ask how it's going
        self.brave = False                                    # in the dragon fight he looks after his health himself
        self.eyes = False                                     # whether these steps need the F3 screen
        self.view = (1, 1)                                    # size of the last picture Claude saw, for aiming in it
        self.seen: dict[tuple[int, int, int], str] = {}       # blocks he has looked at, so he can find them again

    # -- the fast part ------------------------------------------------------------------------------------------------
    def see(self, careful: bool = True) -> Look:
        """One look at the numbers. Lets go of everything the moment something isn't right."""
        if self.game.let_go():
            raise pc.LetGo
        if not self.game.front():
            raise Trouble("Minecraft isn't in front any more, so I let go of the keys")
        for _ in range(24):
            look = self.reader.read(self.game.grab())
            if look.ok:
                break
            self.game.sleep(0.015)                            # a frame can be caught half drawn
        else:
            raise Trouble("I can't read the F3 screen. A menu may be open, or you died. Look at the picture.")
        if look.block:
            self.seen[look.block] = look.name
        return self.check(look, careful)

    def check(self, look: Look, careful: bool = True) -> Look:
        hurt = self.last.health is not None and look.health is not None and look.health < self.last.health
        self.last = look
        if careful and hurt and look.health <= DANGER and not self.brave:
            raise Trouble(f"Health is down to {look.health}/20, so I stopped. Get away, block yourself in or eat first.")
        return look

    def let_go_of_all(self) -> None:
        for what in list(self.game.held):
            self.game.hold(what, False)

    def tap(self, what: str, seconds: float = 0.05) -> None:
        self.game.hold(what, True)
        self.game.sleep(seconds)
        self.game.hold(what, False)

    def begin(self) -> None:
        """Get to a readable F3 screen in a single player world, from wherever the game is."""
        for fix in (None, "f3", "esc", "f3"):
            if fix == "esc":
                self.game.esc()
            elif fix:
                self.tap("debug.overlay")
            if fix:
                self.game.sleep(0.35)
            for go in range(3):
                look = (self.reader.find if go == 2 else self.reader.read)(self.game.grab())
                if look.ok:
                    if not look.single and "singleplayer" not in getattr(self.game, "title", "").lower():
                        raise Trouble("This doesn't look like their own single player world, and that's the only place I play.")
                    self.check(look)
                    return
                self.game.sleep(0.05)
        raise Trouble("I can't see the F3 screen. Ask the user to open their world, so you can see the game and no menu.")

    def turn(self, yaw: float, pitch: float, close: float = 0.6, most: float = 2.5) -> Look:
        """Look in a direction, checking the real angle after every nudge."""
        ends, before, moved = self.game.now() + most, None, 0
        pitch = max(-89.5, min(89.5, pitch))
        while True:
            look = self.see()
            dy, dp = angle(yaw - look.yaw), pitch - look.pitch
            if before is not None and abs(moved) > 12:        # learn how far a mouse step really turns on this PC
                real = abs(angle(look.yaw - before)) / abs(moved)
                if 0.3 < real / self.per_step < 3:
                    self.per_step = self.per_step * 0.2 + real * 0.8
            if abs(dy) * math.cos(math.radians(look.pitch)) < close and abs(dp) < close:
                return look
            if self.game.now() > ends:
                raise Trouble("I can't turn the view. Is the mouse caught by a menu?")
            before, moved = look.yaw, max(-520, min(520, round(dy / self.per_step)))
            self.game.move(moved, max(-600, min(600, round(dp / self.per_step))))
            shown = self.game.now() + 0.09
            while (look.yaw, look.pitch) == (self.last.yaw, self.last.pitch) and self.game.now() < shown:
                self.game.sleep(0.004)                        # go on the moment the game shows the turn, instead of waiting a fixed time
                self.see()

    def toward(self, x: float, y: float, z: float) -> tuple[float, float]:
        dx, dy, dz = x - self.last.x, y - self.last.y - EYES, z - self.last.z
        return math.degrees(math.atan2(-dx, dz)), -math.degrees(math.atan2(dy, math.hypot(dx, dz)))

    def look_at(self, x: float, y: float, z: float) -> Look:
        self.see()
        return self.turn(*self.toward(x, y, z))

    # -- walking -----------------------------------------------------------------------------------------------------------
    def go(self, x: float, z: float, near: float = 0.7, seconds: float = 60) -> str:
        """Walk or swim there, jumping up steps, digging through what's in the way and stopping at cliffs and lava."""
        look = self.see()
        ends, path, stuck, dodge, best = self.game.now() + seconds, [], 0, 0.0, math.inf
        better = self.game.now()
        try:
            while True:
                look, now = self.see(), self.game.now()
                away = math.hypot(x - look.x, z - look.z)
                if away <= near:
                    return f"got there ({look.x:.0f} {look.y:.0f} {look.z:.0f})"
                if away < best - 0.5:
                    best, better = away, now
                if now > ends or now - better > 14:
                    raise Trouble(f"Couldn't get closer than {best:.0f} blocks to {x:.0f} {z:.0f}. I'm at {look.x:.0f} {look.y:.0f} {look.z:.0f}.")
                yaw = math.degrees(math.atan2(-(x - look.x), z - look.z)) + dodge
                self.nudge(yaw, 38, look)
                facing = abs(angle(yaw - look.yaw)) < 25
                self.game.hold("forward", facing)
                self.game.hold("sprint", facing and away > 4 and (look.food is None or look.food > 6))
                ahead = look.block if look.block and math.hypot(look.block[0] + .5 - look.x, look.block[2] + .5 - look.z) < 5 else None
                swimming = look.fluid == "water" and look.y - math.floor(look.y) not in (0.0, 0.5)
                if look.fluid == "lava" and look.world != "the_end" or facing and (ahead is None and not swimming and look.pitch > 30 and look.block is None
                                                                                 or ahead and ahead[1] < look.y - 5):
                    self.game.hold("forward", False)
                    self.game.hold("back", True)
                    self.game.sleep(0.25)
                    self.game.hold("back", False)
                    dodge = (abs(dodge) + 35) * (1 if dodge <= 0 else -1)  # try a little left, a little right, further left...
                    if abs(dodge) > 160:
                        raise Trouble(f"There is {'lava' if look.fluid == 'lava' else 'a deep drop'} in every direction here. I'm at {look.x:.0f} {look.y:.0f} {look.z:.0f}.")
                    continue
                path = [p for p in path if now - p[0] < 0.6] + [(now, away)]
                slow = facing and now - path[0][0] > 0.45 and path[0][1] - away < 0.7 * abs(math.cos(math.radians(dodge)))
                step = ahead and math.floor(look.y + 0.01) <= ahead[1] and math.hypot(ahead[0] + .5 - look.x, ahead[2] + .5 - look.z) < 1.7
                self.game.hold("jump", bool(swimming or slow or facing and step))
                if slow:
                    stuck += 1
                    if stuck > 28:                            # jumping didn't help, so make a way through
                        self.game.hold("forward", False)
                        self.game.hold("jump", False)
                        self.clear_ahead(math.degrees(math.atan2(-(x - look.x), z - look.z)))
                        stuck, path = 0, []
                else:
                    stuck = max(0, stuck - 1)
                    if dodge and now - better < 0.3:
                        dodge = 0.0
                self.game.sleep(0.02)
        finally:
            for what in ("forward", "sprint", "jump", "back"):
                self.game.hold(what, False)

    def nudge(self, yaw: float, pitch: float, look: Look) -> None:
        """Part of the way there, without waiting, so he can turn while he walks."""
        self.game.move(max(-260, min(260, round(angle(yaw - look.yaw) * 0.3 / self.per_step))),
                       max(-160, min(160, round((pitch - look.pitch) * 0.3 / self.per_step))))

    def landed(self) -> Look:
        """Wait until he stands still, because aiming in the middle of a jump misses."""
        ends, look = self.game.now() + 1, self.see()
        while self.game.now() < ends:
            before = look.y
            self.game.sleep(0.04)
            look = self.see()
            if abs(look.y - before) < 0.005:
                break
        return look

    def clear_ahead(self, yaw: float) -> None:
        look = self.landed()
        for up in (1, 0):
            x, y, z = look.x - math.sin(math.radians(yaw)) * 0.9, math.floor(look.y + 0.01) + up, look.z + math.cos(math.radians(yaw)) * 0.9
            self.mine(math.floor(x), y, math.floor(z), maybe=True)

    # -- blocks ----------------------------------------------------------------------------------------------------------------
    def mine(self, x: int | None = None, y: int | None = None, z: int | None = None, maybe: bool = False, seconds: float = 25) -> str:
        """Break a block (or whatever he aims at), and first whatever is in front of it."""
        look = self.see() if x is None else self.look_at(x + .5, y + .5, z + .5)
        want = look.block if x is None else (int(x), int(y), int(z))
        broke, ends = [], self.game.now() + seconds
        while look.block:
            at, name = look.block, look.name
            if math.dist((at[0] + .5, at[1] + .5, at[2] + .5), (look.x, look.y + EYES, look.z)) > REACH + 0.6:
                if maybe or broke:
                    break
                raise Trouble(f"{name} at {at[0]} {at[1]} {at[2]} is too far away to reach. Go closer first.")
            if at != want and (math.dist(at, want) > 6 or math.dist((at[0] + .5, at[1] + .5, at[2] + .5), (look.x, look.y + EYES, look.z))
                               > math.dist((want[0] + .5, want[1] + .5, want[2] + .5), (look.x, look.y + EYES, look.z)) + 0.5):
                break                                         # he sees past the spot, so it is already empty
            if name == "bedrock":
                raise Trouble("That's bedrock. It can't be broken.")
            self.game.hold("attack", True)
            try:
                while look.block == at:
                    if self.game.now() > ends:
                        raise Trouble(f"{name} takes too long to break. A better tool may be needed.")
                    self.game.sleep(0.02)
                    look = self.see()
                    if look.fluid == "lava":
                        raise Trouble("There's lava right there, so I stopped digging.")
            finally:
                self.game.hold("attack", False)
            self.seen.pop(at, None)
            broke.append(name)
            if at == want:
                break
            look = self.look_at(want[0] + .5, want[1] + .5, want[2] + .5)
        if not broke and not maybe:
            raise Trouble("There is no block to break there")
        return "broke " + ", ".join(broke) if broke else "nothing in the way"

    def chop(self) -> str:
        """Fell the tree he aims at: every log above and below it that he can reach, then pick up the wood."""
        look = self.see()
        if not re.search(r"_(log|stem)$", look.name):
            spot = min((b for b, n in self.seen.items() if re.search(r"_(log|stem)$", n)), key=lambda b: math.dist(b, (look.x, look.y, look.z)), default=None)
            if not spot:
                raise Trouble("I don't know a tree here. Use look_around with text log, or aim at a trunk in the picture.")
        else:
            spot = look.block
        x, _, z = spot
        if math.hypot(x + .5 - look.x, z + .5 - look.z) > 2.6:
            self.go(x + .5, z + .5, near=2.3)
        feet, got, gaps = math.floor(self.see().y + 0.01), 0, 0
        for y in range(feet, feet + 7):
            look = self.look_at(x + .5, y + .5, z + .5)
            if look.block and look.block[1] == y and re.search(r"_leaves$", look.name):
                self.mine(*look.block, maybe=True)
                look = self.look_at(x + .5, y + .5, z + .5)
            if look.block == (x, y, z) and re.search(r"_(log|stem)$", look.name):
                if math.dist((x + .5, y + .5, z + .5), (look.x, look.y + EYES, look.z)) > REACH + 0.6:
                    break
                self.mine(x, y, z)
                got += 1
            elif got and (gaps := gaps + 1) > 1:
                break
        if not got:
            raise Trouble("That trunk isn't there any more, or something is in the way")
        try:
            self.go(x + .5, z + .5, near=0.4, seconds=5)      # walk over the spot to pick the wood up
        except Trouble as exc:
            if "Health" in str(exc) or "front" in str(exc):
                raise
        return f"chopped {got} logs"

    def dig(self, to: int, way: int) -> str:
        """A staircase down or up, never straight down, so there's always a way back and no falling into lava."""
        look = self.see()
        yaw = round(look.yaw / 90) * 90
        sx, sz = -round(math.sin(math.radians(yaw))), round(math.cos(math.radians(yaw)))
        for _ in range(400):
            look = self.see()
            feet = math.floor(look.y + 0.01)
            if (feet <= to) if way < 0 else (feet >= to) if way > 0 else False:
                return f"at height {feet}"
            x, z = math.floor(look.x) + sx, math.floor(look.z) + sz
            if way > 0:
                self.mine(math.floor(look.x), feet + 2, math.floor(look.z), maybe=True)
            for y in ((feet + 1, feet, feet - 1) if way < 0 else (feet + 2, feet + 1)):
                self.mine(x, y, z, maybe=True)
            if way < 0:                                       # is there ground to land on?
                down = self.look_at(x + .5, feet - 2, z + .5)
                if down.fluid == "lava" or not down.block or down.block[1] < feet - 5:
                    raise Trouble(f"There's {'lava' if down.fluid == 'lava' else 'a cave or drop'} ahead at height {feet - 2}, so I stopped.")
            self.go(x + .5, z + .5, near=0.35, seconds=6)
        return f"at height {math.floor(self.last.y)}"

    def tunnel(self, far: int) -> str:
        look = self.see()
        yaw = round(look.yaw / 90) * 90
        sx, sz, found = -round(math.sin(math.radians(yaw))), round(math.cos(math.radians(yaw))), []
        for n in range(max(1, min(far, 64))):
            look = self.see()
            feet, x, z = math.floor(look.y + 0.01), math.floor(look.x) + sx, math.floor(look.z) + sz
            for y in (feet + 1, feet):
                self.mine(x, y, z, maybe=True)
            under = self.look_at(x + .5, feet - .5, z + .5)
            if under.fluid == "lava" or not under.block or under.block[1] < feet - 3:
                raise Trouble(f"Dug {n} blocks, then found {'lava' if under.fluid == 'lava' else 'a hole'} ahead. {self.ores(found)}")
            self.go(x + .5, z + .5, near=0.35, seconds=6)
            for side in (90, -90):                            # a glance at the walls, for ore
                look = self.turn(yaw + side, 20, close=6)
                if look.block and "_ore" in look.name and look.block not in found:
                    found.append(look.block)
        return f"dug {far} blocks. {self.ores(found)}"

    def ores(self, found: list) -> str:
        return "Ore in the walls: " + ", ".join(f"{self.seen.get(b, 'ore')} at {b[0]} {b[1]} {b[2]}" for b in found) if found else "No ore in the walls."

    def look_around(self, want: str = "") -> str:
        """Turn once around and note every block he can aim at. With `want`, stop at the first one that fits."""
        look, start = self.see(), self.see().yaw
        found: dict[tuple[int, int, int], str] = {}
        for pitch in (8, -14, 30):
            for step in range(0, 360, 12):
                look = self.turn(start + step, pitch, close=5)
                if look.block:
                    found[look.block] = look.name
                    if want and want.lower().replace(" ", "_") in look.name:
                        return f"found {look.name} at {look.block[0]} {look.block[1]} {look.block[2]}, {math.dist(look.block, (look.x, look.y, look.z)):.0f} blocks away"
        if want:
            raise Trouble(f"No {want} within 20 blocks. Go somewhere else and look again.")
        kinds: dict[str, list] = {}
        for at, name in found.items():
            kinds.setdefault(name, []).append(at)
        rows = sorted(kinds.items(), key=lambda k: len(k[1]))
        return "around here: " + "; ".join(f"{name} ({len(at)}), nearest {' '.join(map(str, min(at, key=lambda b: math.dist(b, (look.x, look.y, look.z)))))}" for name, at in rows[:16])

    # -- everything else -----------------------------------------------------------------------------------------------------------
    def aim(self, px: float, py: float, wide: float, high: float) -> str:
        """Look at a spot in the last picture."""
        f = high / 2 / math.tan(math.radians(self.game.fov) / 2)
        right, up = (px - wide / 2) / f, (high / 2 - py) / f
        look = self.see()
        yaw, pitch = math.radians(look.yaw), math.radians(look.pitch)
        fx, fy, fz = -math.sin(yaw) * math.cos(pitch), -math.sin(pitch), math.cos(yaw) * math.cos(pitch)
        ux, uy, uz = -math.sin(yaw) * math.sin(pitch), math.cos(pitch), math.cos(yaw) * math.sin(pitch)
        rx, rz = -math.cos(yaw), -math.sin(yaw)
        x, y, z = fx + rx * right + ux * up, fy + uy * up, fz + rz * right + uz * up
        self.turn(math.degrees(math.atan2(-x, z)), -math.degrees(math.atan2(y, math.hypot(x, z))))
        self.game.sleep(0.06)
        return "now " + self.see().says()

    def target(self, image: np.ndarray) -> tuple[float, float] | None:
        """Where the nearest creature is on screen, going by the blue and red lines Minecraft draws with hitboxes on (F3+B)."""
        b, g, r = (image[:, :, i].astype(int) for i in range(3))
        marks = ((b > 235) & (g < 25) & (r < 25) | (r > 235) & (g < 25) & (b < 25)).astype(np.uint8)
        high, wide = marks.shape
        marks[high - high // 6:] = 0                          # hearts are red too
        n, _, stats, middle = cv2.connectedComponentsWithStats(cv2.dilate(marks, np.ones((9, 9), np.uint8)))
        spots = [(math.hypot(middle[i][0] - wide / 2, middle[i][1] - high / 2) / math.sqrt(stats[i][4]), middle[i]) for i in range(1, n) if stats[i][4] > 60]
        return tuple(min(spots, key=lambda s: s[0])[1]) if spots else None

    def fight(self, seconds: float = 15) -> str:
        """Hit whatever creature is near, keeping it in the crosshair, until nothing is left or time is up."""
        ends, hits, quiet, last, marked = self.game.now() + max(2, min(seconds, 60)), 0, 0, 0.0, False
        self.combo("debug.overlay", "b")
        try:
            while self.game.now() < ends and quiet < 14:
                look = self.see()
                if look.entity:
                    quiet = 0
                    if self.game.now() - last > 0.62:         # a full swing hits hardest
                        self.tap("attack", 0.03)
                        hits, last = hits + 1, self.game.now()
                    self.game.hold("forward", False)
                    self.game.sleep(0.02)
                    continue
                image = self.game.grab()
                spot = self.target(image)
                if spot:
                    quiet, marked = 0, True
                    f = image.shape[0] / 2 / math.tan(math.radians(self.game.fov) / 2)
                    yaw = math.degrees(math.atan((spot[0] - image.shape[1] / 2) / f))
                    self.nudge(look.yaw + yaw, look.pitch + math.degrees(math.atan((spot[1] - image.shape[0] / 2) / f)), look)
                    self.game.hold("forward", abs(yaw) < 20)
                    self.game.sleep(0.03)
                else:
                    quiet += 1
                    if quiet == 9 and not marked and not hits:  # the outlines were on already, so that switched them off
                        self.combo("debug.overlay", "b")
                        quiet, marked = 0, True
                    self.game.hold("forward", False)
                    self.turn(look.yaw + 45, 5, close=6)
        finally:
            for what in ("forward", "attack"):
                self.game.hold(what, False)
            self.combo("debug.overlay", "b")
        return f"swung {hits} times" + (", nothing is close any more" if quiet >= 14 else "")

    def combo(self, what: str, key: str) -> None:
        self.game.hold(what, True)
        self.tap(key)
        self.game.hold(what, False)
        self.game.sleep(0.1)

    def eat(self, slot: int = 0) -> str:
        slot = slot or self.food_slot
        if not slot:
            raise Trouble("Which hotbar slot has food? Give n.")
        before = self.see(False).food
        self.tap(f"hotbar.{slot}")
        self.tap("use", 1.85)
        self.game.sleep(0.15)
        after = self.see(False).food
        if before is not None and after is not None and after <= before and before < 20:
            raise Trouble(f"Slot {slot} doesn't seem to have food in it")
        self.food_slot = slot
        return f"ate, food is {after}/20"

    def do(self, s: dict) -> str:
        what = s["do"]
        n = int(s.get("n") or 0)
        if what == "status":
            return self.see(False).says()
        if what == "look_around":
            return self.look_around(str(s.get("text") or ""))
        if what == "turn":
            return "now " + self.turn(float(s.get("yaw", self.last.yaw)), float(s.get("pitch", self.last.pitch))).says()
        if what == "go":
            if s.get("x") is None or s.get("z") is None:
                raise Trouble("go needs x and z")
            return self.go(float(s["x"]), float(s["z"]), max(0.4, float(s.get("near") or 0.8)), min(float(s.get("seconds") or 60), 180))
        if what == "mine":
            whole = all(s.get(k) is not None for k in "xyz")
            return self.mine(*(math.floor(s[k]) for k in "xyz")) if whole else self.mine()
        if what == "chop":
            return self.chop()
        if what in ("dig_down", "dig_up"):
            if s.get("y") is None:
                raise Trouble(f"{what} needs y, the height to get to")
            return self.dig(max(-59, int(s["y"])), -1 if what == "dig_down" else 1)
        if what == "tunnel":
            return self.tunnel(n or 8)
        if what in ("place", "use"):
            if s.get("x") is not None and s.get("y") is not None and s.get("z") is not None:
                self.look_at(s["x"] + .5, s["y"] + .5, s["z"] + .5)
            if n:
                self.tap(f"hotbar.{min(n, 9)}")
            self.tap("use", min(float(s.get("seconds") or 0.05), 10))
            self.game.sleep(0.12)
            return "used it"
        if what == "fight":
            return self.fight(float(s.get("seconds") or 15))
        if what == "shoot":
            if any(s.get(k) is None for k in "xyz") or not n:
                raise Trouble("shoot needs x, y, z and n, the hotbar slot with the bow")
            hunter = dragon.Hunter(self, n, n)
            times = max(1, min(int(float(s.get("seconds") or 1) / 1.3), 40))
            for _ in range(times):
                hunter.shoot(float(s["x"]), float(s["y"]), float(s["z"]))
                self.game.sleep(0.15)
            return f"shot {hunter.shots} arrow{'s' * (hunter.shots > 1)}"
        if what == "dragon":
            return dragon.fight(self, str(s.get("text") or ""), min(float(s.get("seconds") or 600), 1800))
        if what == "slot":
            self.tap(f"hotbar.{max(1, min(n, 9))}")
            return f"holding slot {max(1, min(n, 9))}"
        if what == "eat":
            return self.eat(min(n, 9))
        if what == "jump":
            self.tap("jump", 0.1)
            return "jumped"
        if what == "drop":
            self.tap("drop")
            return "dropped one"
        if what == "inventory":
            self.tap("inventory")
            self.game.sleep(0.3)
            return "opened the inventory. Click in it with do_steps, using this picture, then use close"
        if what == "close":
            self.game.esc()
            self.game.sleep(0.25)
            return "closed it"
        if what == "lay":
            from .builder import Builder
            return Builder(self, n if 1 <= n <= 9 else 0).build(str(s.get("text") or ""), min(float(s.get("seconds") or 600), 1800))
        if what == "command":
            return self.console().run(str(s.get("text") or ""), float(s.get("seconds") or 0))
        if what == "build":
            return self.console().build(str(s.get("text") or ""), min(float(s.get("seconds") or 300), 900))
        if what == "wait":
            ends = self.game.now() + min(float(s.get("seconds") or 1), 30)
            while self.game.now() < ends:
                if self.eyes:
                    self.see()
                elif self.game.let_go():
                    raise pc.LetGo
                self.game.sleep(0.05)
            return "waited"
        raise Trouble(f"I don't know '{what}'")

    def console(self) -> Any:
        from .commands import Console
        if "singleplayer" not in getattr(self.game, "title", "").lower():
            raise Trouble("This doesn't look like their own single player world, and that's the only place I use commands.")
        return Console(self.game, lambda: bool(self.heard and self.heard()))

    def play(self, steps: list[dict], heard: Any = None) -> list[str]:
        """Run the steps in order. `heard` says whether the user just spoke, which ends the run after the current step."""
        said, s = [], steps[0]
        self.heard, self.eyes = heard, any(s["do"] not in BLIND for s in steps)
        try:
            if self.eyes and steps[0]["do"] != "close":
                self.begin()
            for i, s in enumerate(steps):
                self.now = f"playing Minecraft, step {i + 1} of {len(steps)}: {s['do']}. Before that: {' | '.join(said[-3:]) or 'nothing yet'}"
                if i and heard and heard():
                    said.append("Stopped here because the user said something.")
                    break
                if s["do"] not in ("status", "close", "inventory", "eat", *BLIND) and self.food_slot and self.last.food is not None and self.last.food <= 12:
                    said.append(self.eat())
                if s["do"] == "aim":
                    said.append("aim: " + self.aim(float(s.get("x") or 0), float(s.get("y") or 0), *self.view))
                else:
                    said.append(f"{s['do']}: {self.do(s)}")
        except Trouble as exc:
            said.append(f"Stopped at {s['do']}: {exc}")
        finally:
            self.let_go_of_all()
        return said


def by_command(words: list[str]) -> bool:
    """Did the user ask for commands themselves? Otherwise he plays by hand, like they do. What they said last counts."""
    for text in reversed(words):
        if found := list(SAID.finditer(text)):
            return not NOT.search(text[:found[-1].start()])
    return False


def player(own_esc: Any = None) -> Player:
    game = Game(own_esc)
    game.find()
    letters, icons = from_the_game(game.folder, game.version)
    packs = pack_letters(game.folder)
    return Player(game, Reader(letters, icons, game.scale, [letters, *packs]))
