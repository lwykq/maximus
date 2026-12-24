"""Commands and big builds in your own single player Minecraft world.

The game writes what it answers into its own log, so he knows the moment something is done instead of guessing how long
to wait. A build of any size goes in as a small data pack in the world's folder, which is Minecraft's own way to do it.
"""

from __future__ import annotations

import json
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Any, Callable

from . import pc
from .minecraft import Trouble, jars

SAID = re.compile(r"\[CHAT\] (.*)")
LOADED = re.compile(r"Loaded \d+ advancements")
BROKEN = re.compile(r"Failed to load function (\S+)")
WHY = re.compile(r"(?:parsing command )?on line (\d+): (.{1,200})")
SPOT = r"(-?\d+)\s+(-?\d+)\s+(-?\d+)"
PLACES = re.compile(rf"\b(?:fill|clone)\s+{SPOT}\s+{SPOT}|\b(?:setblock|summon\s+\S+|place\s+\w+\s+\S+)\s+{SPOT}")
PART, TILE, MOST_TILES = 12000, 256, 36                       # commands in one go; blocks along one side of what forceload takes at once
PACK = "maximus_quick"


class Console:
    def __init__(self, game: Any, heard: Callable[[], bool] = lambda: False):
        self.game, self.heard = game, heard
        self.log = Path(game.folder) / "logs/latest.log"
        self.at, self.rest = self._size(), ""

    # -- what the game says ----------------------------------------------------------------------------------------------
    def _size(self) -> int:
        try:
            return self.log.stat().st_size
        except OSError:
            return 0

    def fresh(self) -> list[str]:
        """The lines the game wrote since the last look."""
        size = self._size()
        if size < self.at:                                    # a new log began
            self.at, self.rest = 0, ""
        if size == self.at:
            return []
        with open(self.log, "rb") as f:
            f.seek(self.at)
            data = f.read(4_000_000)
        self.at += len(data)
        *lines, self.rest = (self.rest + data.decode("utf-8", "replace")).split("\n")
        return [x.rstrip("\r") for x in lines]

    def pause(self, seconds: float) -> None:
        if self.game.let_go():
            raise pc.LetGo
        self.game.sleep(seconds)

    def until(self, done: Callable[[], bool], seconds: float) -> bool:
        ends = self.game.now() + seconds
        while not done():
            if self.game.now() > ends:
                return False
            self.pause(0.02)
        return True

    # -- typing ------------------------------------------------------------------------------------------------------------
    def tell(self, line: str) -> None:
        """Type one command in the chat. The mouse pointer shows whether a menu or the chat is open."""
        if self.game.menu():
            self.game.esc()
            if not self.until(lambda: not self.game.menu(), 0.8):
                raise Trouble("A menu is open that doesn't close with Esc. Look at the picture and close it first.")
            self.pause(0.05)
        if not self.game.front():
            raise Trouble("Minecraft isn't in front any more")
        self.game.hold("chat", True)
        self.pause(0.03)
        self.game.hold("chat", False)
        if not self.until(self.game.menu, 1.5):
            raise Trouble("The chat didn't open. Look at the picture to see what is in the way.")
        self.pause(0.03)
        self.game.write("/" + line)
        self.until(lambda: not self.game.menu(), 0.8)

    def ask(self, line: str, seconds: float = 0) -> list[str]:
        """Run one command and return what the game answered. Nothing for up to 0.7 seconds means it had nothing to say."""
        self.fresh()
        self.tell(line)
        said: list[str] = []
        ends, quiet = self.game.now() + (seconds or 0.7), 0
        while self.game.now() < ends and quiet < 4:
            new = [m[1].strip() for x in self.fresh() if (m := SAID.search(x))]
            said += new
            quiet = 0 if new or not said else quiet + 1
            self.pause(0.03)
        return said

    def run(self, text: str, seconds: float = 0) -> str:
        lines = [x.strip().lstrip("/") for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]
        if not lines:
            raise Trouble("command needs text, such as time set day")
        if len(lines) > 12 or any(len(x) > 250 for x in lines):
            return self.build(text, seconds or 300)
        out = []
        for line in lines:
            if self.heard() and out:
                out.append("stopped here, because the user said something")
                break
            if line == "reload":
                broken = self.reload()
                out.append("/reload: " + ("; ".join(broken) or "done"))
                continue
            said = self.ask(line, min(seconds, 60))
            out.append(f"/{line[:70]}: " + ("; ".join(said)[:400] or ("no answer. Answers are off in this world: command gamerule send_command_feedback true switches them on"
                                             if line.startswith(("data get", "locate", "seed", "time query")) else "done, the game said nothing")))
        return "\n".join(out)

    def reload(self) -> list[str]:
        """Load the data packs again. Returns what the game couldn't read in them."""
        self.fresh()
        self.tell("reload")
        seen: list[str] = []

        def loaded() -> bool:
            seen.extend(self.fresh())
            return any(LOADED.search(x) for x in seen)
        if not self.until(loaded, 90):
            raise Trouble("The game didn't load the commands again. Cheats may be off in this world, or the log is somewhere else.")
        for _ in range(12):                                   # problems come a moment later
            self.pause(0.03)
            seen.extend(self.fresh())
        out = []
        for i, x in enumerate(seen):
            if m := BROKEN.search(x):
                why = next((w for y in seen[i:i + 12] if (w := WHY.search(y))), None)
                out.append(f"{m[1]} has a mistake" + (f" on line {why[1]}: {why[2]}" if why else ""))
        return out

    # -- building ------------------------------------------------------------------------------------------------------------
    def world(self) -> Path:
        """The folder of the world that is open. The game keeps its lock file locked while you play in it."""
        worlds = [w for w in (Path(self.game.folder) / "saves").glob("*") if (w / "level.dat").is_file()]
        for w in worlds:
            try:
                (w / "session.lock").read_bytes()
            except PermissionError:
                return w
            except OSError:
                pass
        if not worlds:
            raise Trouble("I can't find the world's folder")
        return max(worlds, key=lambda w: (w / "level.dat").stat().st_mtime)

    def format(self) -> int:
        """Which kind of data pack this version wants."""
        for jar in jars(Path(self.game.folder), self.game.version):
            try:
                with zipfile.ZipFile(jar) as z:
                    kind = json.loads(z.read("version.json"))["pack_version"]
                return int(kind if isinstance(kind, int) else kind.get("data_major", kind.get("data", 0)))
            except (KeyError, OSError, ValueError, zipfile.BadZipFile):
                continue
        return 90

    def pack(self, files: dict[str, list[str]]) -> None:
        home, kind = self.world() / "datapacks" / PACK, self.format()
        if home.is_dir():
            shutil.rmtree(home)                               # only ever his own last build
        place = home / "data" / PACK / ("function" if kind >= 45 else "functions")
        place.mkdir(parents=True)
        about: dict[str, Any] = {"description": "Maximus builds"}
        about.update({"min_format": 90, "max_format": 999} if kind >= 90 else {"pack_format": kind, "min_format": kind, "max_format": kind}
                     if kind >= 82 else {"pack_format": kind})
        (home / "pack.mcmeta").write_text(json.dumps({"pack": about}), encoding="utf-8")
        for name, lines in files.items():
            (place / f"{name}.mcfunction").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def build(self, text: str, seconds: float = 300) -> str:
        """Run any number of commands, as fast as the game can. `text` is the commands, or a file with them."""
        if "\n" not in text.strip() and re.search(r"\.(mcfunction|txt)\"?$", text.strip()):
            try:
                text = Path(text.strip().strip('"')).read_text(encoding="utf-8-sig")
            except OSError:
                raise Trouble(f"I can't read {text.strip()}") from None
        lines = [x.strip().lstrip("/") for x in text.splitlines() if x.strip() and not x.strip().startswith("#")]
        if not lines:
            raise Trouble("build needs commands, or a file with commands")
        began, mark, tiles = self.game.now(), uuid.uuid4().hex[:4], area(lines)
        done = f"say Built it, {len(lines)} commands ({mark})"
        far = bool(tiles)
        if any(re.search(r"(?:^|\s)[~^]", x) for x in lines):
            if len(lines) > PART:
                raise Trouble(f"With more than {PART} commands, every position has to be whole numbers, not ~ or ^")
            far = False                                       # it's about where you stand, so it's loaded already
        if len(tiles) > MOST_TILES:
            raise Trouble("That's too big an area for one build. Split it into parts of at most 1500 by 1500 blocks.")
        if not far:
            files = {"go": [*lines[:PART], done]}
        else:
            hold = [f"forceload %s {x0} {z0} {x1} {z1}" for x0, z0, x1, z1 in tiles]
            points = [(x, z) for x0, z0, x1, z1 in tiles for x in {*range(x0, x1, 32), x1} for z in {*range(z0, z1, 32), z1}]
            parts = [lines[i:i + PART] for i in range(0, len(lines), PART)]
            files = {"go": [*(h % "add" for h in hold), f"schedule function {PACK}:wait 2t"],
                     "wait": [f"execute unless loaded {x} 64 {z} run scoreboard players set waiting {PACK} 1" for x, z in points]}
            files["go"].insert(0, f"scoreboard objectives add {PACK} dummy")
            files["wait"] = [f"scoreboard players set waiting {PACK} 0", *files["wait"],
                             f"execute if score waiting {PACK} matches 1 run schedule function {PACK}:wait 5t",
                             f"execute if score waiting {PACK} matches 0 run schedule function {PACK}:p0 1t"]
            for i, part in enumerate(parts):
                last = i == len(parts) - 1
                files[f"p{i}"] = [*part, *([*(h % "remove" for h in hold), done] if last else [f"schedule function {PACK}:p{i + 1} 1t"])]
        self.pack(files)
        broken = self.reload()
        if broken:
            return self._where(broken, lines) + ". Nothing was built. Fix it and build again."
        self.fresh()
        self.tell(f"function {PACK}:go")
        seen: list[str] = []

        def built() -> bool:
            seen.extend(self.fresh())
            return any(mark in x for x in seen) or self.heard()
        ok = self.until(built, seconds)
        took = self.game.now() - began
        if any(mark in x for x in seen):
            return f"built it, {len(lines)} commands in {took:.0f} s"
        said = "; ".join(m[1] for x in seen if (m := SAID.search(x)))[:300]
        return (f"it goes on building by itself ({len(lines)} commands), but the user said something" if ok else
                f"not finished after {took:.0f} s" + (f". The game said: {said}" if said else ""))

    @staticmethod
    def _where(broken: list[str], lines: list[str]) -> str:
        """Show the wrong command itself, not only its number in a part."""
        out = []
        for x in broken[:6]:
            if m := re.search(r":(go|p(\d+)) .*on line (\d+)", x):
                at = int(m[2] or 0) * PART + int(m[3]) - 1
                x += f" (command {at + 1}: {lines[at][:120]})" if at < len(lines) else ""
            out.append(x)
        return "; ".join(out)


def area(lines: list[str]) -> list[tuple[int, int, int, int]]:
    """The parts of the map these commands reach, in pieces the game can keep loaded."""
    tiles: dict[tuple[int, int], list[int]] = {}
    for line in lines:
        m = PLACES.search(line)
        if not m:
            continue
        v = [int(g) for g in m.groups() if g is not None]
        xs, zs = sorted(v[0::3]), sorted(v[2::3])
        for tx in range(xs[0] // TILE, xs[-1] // TILE + 1):
            for tz in range(zs[0] // TILE, zs[-1] // TILE + 1):
                if len(tiles) > 4000:
                    raise Trouble("Those positions are too far apart for one build")
                x0, z0, x1, z1 = max(xs[0], tx * TILE), max(zs[0], tz * TILE), min(xs[-1], tx * TILE + TILE - 1), min(zs[-1], tz * TILE + TILE - 1)
                b = tiles.setdefault((tx, tz), [x0, z0, x1, z1])
                b[:] = min(b[0], x0), min(b[1], z0), max(b[2], x1), max(b[3], z1)
    return [tuple(b) for b in tiles.values()]
