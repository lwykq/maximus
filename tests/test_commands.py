"""Commands and builds, in a pretend game that keeps a log and runs the files he writes. Also: the game's own folder, letters and size."""

import json
import re
import zipfile

import numpy as np
import pytest

from maximus import minecraft as mc
from maximus import pc
from maximus.commands import PACK, PART, Console, area


class World:
    title, version = "Minecraft* 26.3 - Singleplayer", "26.3"

    def __init__(self, folder, menu=False, slow=0, bad=""):
        self.folder, self.showing, self.chat, self.t = folder, menu, False, 0.0
        self.typed, self.ran, self.loaded, self.later, self.held = [], [], {}, [], set()
        self.slow, self.bad, self.stop, self.kept = slow, bad, False, []
        (folder / "logs").mkdir(parents=True)
        self.save = folder / "saves/Mine"
        self.save.mkdir(parents=True)
        (self.save / "level.dat").write_bytes(b"x")
        self.log("old stuff [CHAT] not new")

    def log(self, words, kind="INFO"):
        with open(self.folder / "logs/latest.log", "a", encoding="utf-8", newline="") as f:
            f.write(f"[18:00:00] [Render thread/{kind}]: {words}\r\n")

    def front(self): return True
    def let_go(self): return self.stop
    def now(self): return self.t
    def menu(self): return self.showing
    def esc(self): self.showing = False

    def hold(self, what, down):
        if what == "chat" and down and not self.showing:
            self.showing = self.chat = True

    def write(self, text):
        assert self.chat, "typed without the chat open"
        self.chat = self.showing = False
        self.typed.append(text)
        self.do(text.lstrip("/"), 0.05)

    def sleep(self, seconds):
        self.t += seconds
        for at, what in sorted((x for x in self.later if x[0] <= self.t), key=lambda x: x[0]):
            self.later.remove((at, what))
            what()

    def do(self, line, after=0.0):
        if line == "reload":
            self.log("[System] [CHAT] Reloading!")
            return self.later.append((self.t + 0.6 + self.slow, self.load))
        self.later.append((self.t + after, lambda: self.one(line)))

    def load(self):
        self.log("Loaded 1866 advancements")
        for f in self.save.glob("datapacks/*/data/*/function/*.mcfunction"):
            lines = f.read_text(encoding="utf-8").splitlines()
            wrong = next((i for i, x in enumerate(lines) if self.bad and self.bad in x), None)
            if wrong is not None:
                self.log(f"Failed to load function {f.parts[-3]}:{f.stem}", "ERROR")
                self.log(f"java.util.concurrent.CompletionException: java.lang.IllegalArgumentException: Whilst parsing command on line {wrong + 1}: Unknown block type")
            else:
                self.loaded[f"{f.parts[-3]}:{f.stem}"] = lines

    def one(self, line):
        self.ran.append(line)
        if m := re.fullmatch(r"function (\S+)", line):
            for x in self.loaded[m[1]]:
                self.one(x)
        elif m := re.search(r"schedule function (\S+) (\d+)t", line):
            waiting = any(x.startswith("execute unless loaded") for x in self.loaded[f"{PACK}:wait"]) and self.t < self.slow
            if "matches 1" in line and not waiting or "matches 0" in line and waiting:
                return
            self.later.append((self.t + int(m[2]) / 20, lambda: self.one(f"function {m[1]}")))
        elif line.startswith("say "):
            self.log(f"[System] [CHAT] [Server] {line[4:]}")
        elif line.startswith("time set"):
            self.log("[System] [CHAT] Set the time to 1000")
        elif line.startswith("forceload"):
            self.kept.append(line)
        elif line == "nonsense":
            self.log("[System] [CHAT] Unknown or incomplete command")


@pytest.fixture
def game(tmp_path):
    return World(tmp_path / "game")


def test_a_command_gets_the_games_own_answer(game):
    said = Console(game).run("/time set day\nweather clear")
    assert "Set the time to 1000" in said and "/weather clear: done" in said and "not new" not in said
    assert game.typed == ["/time set day", "/weather clear"] and game.t < 1.6
    assert "Unknown or incomplete" in Console(game).run("nonsense")


def test_an_open_menu_is_closed_first_and_a_stuck_one_is_said(tmp_path):
    game = World(tmp_path / "a", menu=True)
    assert "1000" in Console(game).run("time set day")
    game = World(tmp_path / "b", menu=True)
    game.esc = lambda: None
    with pytest.raises(mc.Trouble, match="menu is open"):
        Console(game).run("time set day")
    assert not game.typed


def test_a_big_build_runs_everything_in_order_and_waits_for_the_end(game):
    game.slow = 1.5                                           # the area takes a moment to load
    lines = [f"fill {x} -60 {z} {x} -50 {z} stone" for x in range(-130, 130) for z in range(0, 100)]
    assert len(lines) > 2 * PART
    f = game.folder / "castle.mcfunction"
    f.write_text("# a castle\n" + "\n".join(lines), encoding="utf-8")
    said = Console(game).build(str(f))
    assert said.startswith("built it, 26000 commands") and [x for x in game.ran if x.startswith("fill")] == lines
    added, gone = [x[14:] for x in game.kept if " add " in x], [x[17:] for x in game.kept if " remove " in x]
    assert sorted(added) == sorted(gone) and len(added) == 2 and game.typed == ["/reload", f"/function {PACK}:go"]
    about = json.loads((game.save / "datapacks" / PACK / "pack.mcmeta").read_text())["pack"]
    assert about["description"]
    assert "built it, 2 commands" in Console(game).build("setblock 1 2 3 stone\nsetblock 2 2 3 stone")
    assert not (game.save / "datapacks" / PACK / "data" / PACK / "function/p1.mcfunction").exists()


def test_a_build_around_you_runs_as_you(game):
    assert "built it" in Console(game).build("fill ~ ~ ~ ~5 ~ ~5 stone\nsetblock ~1 ~1 ~1 torch")
    assert not game.kept and "fill ~ ~ ~ ~5 ~ ~5 stone" in game.ran
    with pytest.raises(mc.Trouble, match="whole numbers"):
        Console(game).build("setblock ~ ~ ~ stone\n" * (PART + 1))


def test_a_mistake_in_a_build_is_shown_and_nothing_is_built(tmp_path):
    game = World(tmp_path / "g", bad="stoone")
    said = Console(game).build("fill 0 0 0 5 5 5 stone\nsetblock 1 1 1 stoone")
    assert "Nothing was built" in said and "command 2: setblock 1 1 1 stoone" in said and not any("fill" in x for x in game.ran)


def test_esc_and_talking_stop_the_waiting(game):
    game.sleep_was, n = game.sleep, []

    def sleep(s):
        game.sleep_was(s)
        n.append(1)
        game.stop = len(n) > 30
    game.sleep, game.slow = sleep, 60
    with pytest.raises(pc.LetGo):
        Console(game).build("fill 0 0 0 5 5 5 stone")
    game.sleep, game.stop, game.slow, game.later = game.sleep_was, False, 0, []
    game.loaded.clear()
    assert "Reloading" not in Console(game, lambda: True).run("time set day")


def test_where_a_build_reaches():
    assert area(["fill -1 0 -1 1 5 1 stone"]) and len(area(["fill -1 0 -1 1 5 1 stone"])) == 4
    assert area(["execute if block 1 2 3 stone run setblock 700 5 -3 dirt"]) == [(700, -3, 700, -3)]
    assert area(["time set day", "setblock ~ ~ ~ stone"]) == []
    with pytest.raises(mc.Trouble):
        area(["fill 0 0 0 9000000 0 9000000 stone"])


def test_the_player_uses_them_without_the_f3_screen(game):
    game.turn_size = 0.15
    player = mc.Player(game, None)
    assert "1000" in player.play([{"do": "command", "text": "time set day"}, {"do": "wait", "seconds": 0.2}])[0] and not player.eyes
    game.title = "Minecraft 26.3 - Multiplayer (3rd-party Server)"
    assert "single player" in player.play([{"do": "command", "text": "time set day"}])[0] and len(game.typed) == 1


# -- the game as it really is on a PC ------------------------------------------------------------------------------------------
def test_the_games_own_folder_counts(tmp_path, monkeypatch):
    import psutil
    own = tmp_path / "Launcher/clusters/MAIN"
    own.mkdir(parents=True)
    (own / "options.txt").write_text("guiScale:3\nresourcePacks:[\"vanilla\",\"file/B.zip\",\"file/A.zip\"]\n")

    class Process:
        def __init__(self, pid): ...
        def cmdline(self): return ["javaw", "--version", "26.3", "--gameDir", str(own)]
        def cwd(self): return str(tmp_path)
    monkeypatch.setattr(psutil, "Process", Process)
    monkeypatch.setattr(mc, "HOME", tmp_path / "none")
    assert mc.home_of(0) == (own, "26.3") and mc.settings(own)["guiScale"] == "3"
    for v in ("26.3-0.20.1", "26.4-0.20.1"):
        (tmp_path / "Launcher/metadata/versions" / v).mkdir(parents=True)
        (tmp_path / "Launcher/metadata/versions" / v / f"{v}.jar").write_bytes(b"")
    assert mc.jars(own, "26.3")[0].name == "26.3-0.20.1.jar" and len(mc.jars(own, "26.3")) == 2


def test_other_letters_and_another_menu_size_are_found():
    from pretend_minecraft import Pretend, flat
    try:
        letters, icons = mc.from_the_game()
    except mc.Trouble:
        pytest.skip("Minecraft isn't installed here")
    rng = np.random.default_rng(3)
    fine = np.zeros((512, 512), np.uint8)                     # a pack with four times finer letters and room in front of them
    for ch, shape in letters.shapes.items():
        wide = min(shape.shape[1], 7)
        cell = np.zeros((8, 8), bool)
        cell[:, 1:1 + wide] = shape[:, :wide]
        cell[int(rng.integers(0, 7)), 1] = True
        r, c = ord(ch) // 16 * 32, ord(ch) % 16 * 32
        fine[r:r + 32, c:c + 32] = np.kron(cell, np.ones((4, 4), bool)) * 255
    pack = mc.Letters(fine)
    game = Pretend(pack, icons, flat(), size=(1920, 1080), scale=3)
    player = mc.Player(game, mc.Reader(letters, icons, 2, [letters, pack]))
    player.begin()
    assert player.last.ok and player.reader.letters is pack and player.reader.scale == 3


def test_pack_letters_come_in_the_order_they_are_used(tmp_path):
    import io

    from PIL import Image
    (tmp_path / "resourcepacks").mkdir()
    for name, size in (("A.zip", 128), ("B.zip", 256), ("C.zip", 128)):
        sheet, out = np.zeros((size, size, 4), np.uint8), io.BytesIO()
        k = size // 128
        sheet[65 // 16 * 8 * k:65 // 16 * 8 * k + 8 * k, 65 % 16 * 8 * k:(65 % 16 * 8 + ord(name[0]) - 62) * k] = 255
        Image.fromarray(sheet).save(out, "PNG")
        with zipfile.ZipFile(tmp_path / "resourcepacks" / name, "w") as z:
            z.writestr("assets/minecraft/textures/font/ascii.png", out.getvalue())
    (tmp_path / "options.txt").write_text('resourcePacks:["vanilla","file/A.zip","file/B.zip"]\n')
    assert [x.shapes["A"].shape[1] for x in mc.pack_letters(tmp_path)] == [4, 3, 5]
