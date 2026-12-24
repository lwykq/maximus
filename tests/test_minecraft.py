import math

import pytest

from maximus import minecraft as mc
from maximus import pc

from pretend_minecraft import Pretend, flat, tree

try:
    LETTERS, ICONS = mc.from_the_game()
except mc.Trouble:
    pytest.skip("Minecraft isn't installed here", allow_module_level=True)


def world(blocks=None, **more):
    game = Pretend(LETTERS, ICONS, flat() if blocks is None else blocks, **more)
    player = mc.Player(game, mc.Reader(LETTERS, ICONS, game.scale))
    player.begin()
    return game, player


@pytest.mark.parametrize("size, scale", [((1080, 1920), 2), ((1920, 1080), 3), ((2560, 1440), 4)])
def test_he_reads_the_screen_exactly(size, scale):
    game, player = world(size=size, scale=scale, at=(-12.345, 64.0, 7.875))
    game.yaw, game.pitch, game.health, game.food = -123.4, 41.2, 13, 7
    look = player.see()
    assert (look.x, look.y, look.z, look.yaw, look.pitch) == (-12.345, 64.0, 7.875, -123.4, 41.2)
    assert look.single and (look.health, look.food) == (13, 7) and look.world == "the_overworld".removeprefix("the_") and look.biome == "plains"
    assert look.block[1] == 63 and look.name == "grass_block"


def test_he_turns_exactly_even_if_the_mouse_is_faster_than_he_thinks():
    for real in (0.15, 0.09, 0.3):
        game, player = world(real_turn=real)
        look = player.turn(171, -33)
        assert abs(mc.angle(look.yaw - 171)) < 0.7 and abs(look.pitch + 33) < 0.7 and game.t < 1.5


def test_he_walks_there_over_steps_and_through_walls():
    blocks = flat()
    for x in range(-26, 26):
        blocks[x, 64, 6] = "dirt"                             # a step to jump
        for y in (64, 65, 66):
            blocks[x, y, 12] = "planks"                       # a wall to dig through
    game, player = world(blocks)
    player.go(3.5, 18.5)
    assert math.hypot(game.x - 3.5, game.z - 18.5) < 1 and "planks" in game.broken and not game.held and game.t < 25


def test_he_does_not_walk_off_a_cliff_or_into_lava():
    cliff = {k: v for k, v in flat().items() if k[2] < 8}
    game, player = world(cliff)
    with pytest.raises(mc.Trouble):
        player.go(0.5, 20.5, seconds=30)
    assert game.y > 63 and game.health == 20 and not game.held
    pool = flat()
    for x in range(-26, 26):
        for z in range(8, 13):
            pool[x, 63, z] = "lava"
    game, player = world(pool)
    with pytest.raises(mc.Trouble):
        player.go(0.5, 20.5, seconds=30)
    assert game.health == 20 and not game.held


def test_he_finds_and_chops_a_tree():
    blocks = flat()
    tree(blocks, 7, -9)
    game, player = world(blocks)
    said = player.play([{"do": "look_around", "text": "log"}, {"do": "chop"}])
    assert "found oak_log" in said[0] and "chopped" in said[1], said
    assert game.broken.count("oak_log") >= 4 and not game.held


def test_he_digs_a_staircase_down_and_back_up():
    game, player = world()
    said = player.play([{"do": "dig_down", "y": 58}])
    assert math.floor(game.y) == 58 and game.health == 20, said
    said = player.play([{"do": "turn", "yaw": 180, "pitch": 0}, {"do": "tunnel", "n": 3}])
    assert "dug" in said[-1], said


def test_ore_in_the_walls_is_noticed():
    blocks = flat()
    game, player = world(blocks)
    player.play([{"do": "dig_down", "y": 58}])
    x, y, z = math.floor(game.x), math.floor(game.y), math.floor(game.z)
    for dz in range(1, 5):
        game.blocks[x + 1, y + 1, z + dz] = "iron_ore"
    said = player.play([{"do": "turn", "yaw": 0, "pitch": 0}, {"do": "tunnel", "n": 3}])
    assert "iron_ore" in said[-1], said


def test_he_stops_when_hurt_and_lets_go_of_everything():
    game, player = world()
    game.health = 9
    player.see()
    game.health = 5
    said = player.play([{"do": "go", "x": 10, "z": 10}])
    assert "Health is down to 5" in said[-1] and not game.held


def test_esc_and_another_window_let_go_at_once():
    game, player = world()
    game.stop = True
    with pytest.raises(pc.LetGo):
        player.play([{"do": "go", "x": 10, "z": 10}])
    assert not game.held
    game.stop, game.in_front = False, False
    assert "isn't in front" in player.play([{"do": "go", "x": 10, "z": 10}])[-1] and not game.held


def test_he_only_plays_in_your_own_world():
    game = Pretend(LETTERS, ICONS, flat())
    game.single = False
    with pytest.raises(mc.Trouble, match="single player"):
        mc.Player(game, mc.Reader(LETTERS, ICONS, 1)).begin()


@pytest.mark.parametrize("f3, menu", [(True, False), (False, False), (True, True), (False, True)])
def test_he_gets_to_the_f3_screen_from_anywhere(f3, menu):
    game = Pretend(LETTERS, ICONS, flat())
    game.f3, game.menu = f3, menu
    mc.Player(game, mc.Reader(LETTERS, ICONS, 1)).begin()
    assert game.f3 and not game.menu


def test_he_eats_when_he_gets_hungry():
    game, player = world()
    game.food = 11
    assert "food is 17" in player.play([{"do": "eat", "n": 3}])[-1]
    game.food = 10
    said = player.play([{"do": "status"}, {"do": "turn", "yaw": 5, "pitch": 5}])
    assert any("ate" in s for s in said) and game.food == 16


def test_aiming_at_a_spot_in_the_picture():
    blocks = flat()
    blocks[3, 66, 9] = "iron_ore"
    game, player = world(blocks)
    high, wide = game.size[1], game.size[0]
    f = high / 2 / math.tan(math.radians(35))
    dx, dy, dz = 3.5 - game.x, 66.5 - game.y - 1.62, 9.5 - game.z
    player.view = (wide, high)
    said = player.play([{"do": "aim", "x": wide / 2 - dx / dz * f, "y": high / 2 - dy / dz * f}])
    assert "iron_ore at 3 66 9" in said[0], said


@pytest.mark.parametrize("already_on", [False, True])
def test_he_finds_and_beats_a_zombie(already_on):
    game, player = world()
    game.mob, game.boxes = (-6.5, 64, -5.5), already_on
    said = player.play([{"do": "fight", "seconds": 25}])
    assert game.mob_health <= 0 and "nothing is close" in said[-1] and not game.held, said


def test_the_tool_plays_shows_the_picture_and_only_with_hands(app, monkeypatch, run):
    from maximus import tools
    game, player = world()
    monkeypatch.setattr(mc, "player", lambda esc=None: player)
    monkeypatch.setattr(game, "to_front", lambda: None, raising=False)
    monkeypatch.setattr(game, "area", lambda: {"left": 100, "top": 50, "width": 440, "height": 270}, raising=False)
    monkeypatch.setattr(pc, "foreground", lambda: (1, "Minecraft 26.3 - Singleplayer", "javaw.exe"))
    made = []
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
    tools.build(app, "chat", True)
    tool = next(t for t in made if t.name == "minecraft")
    assert run(lambda: tool.handler({"steps": [{"do": "status"}]}))["is_error"]
    app.change_settings({"hands": True})
    said = run(lambda: tool.handler({"steps": [{"do": "go", "x": 3, "z": 4}, {"do": "status"}]}))
    assert "got there" in said["content"][0]["text"] and said["content"][1]["type"] == "image"
    assert app.eye.to_screen(10, 10) == (110, 60)             # so clicks in the inventory land where they should
    app.release_control()


@pytest.mark.parametrize("title, plays", [("Minecraft 26.3 - Singleplayer", True), ("Minecraft 26.3", False)])
def test_the_window_title_can_prove_its_their_own_world(title, plays):
    game, player = world()
    game.title, real = title, player.reader.read

    def without_the_server_line(image):
        look = real(image)
        look.single = False
        return look
    player.reader.read = without_the_server_line
    if plays:
        player.begin()
    else:
        with pytest.raises(mc.Trouble, match="single player"):
            player.begin()


@pytest.mark.parametrize("title", ["Minecraft 26.3 - Multiplayer (3rd-party Server)", "Minecraft 26.3 - Multiplayer (Realms)"])
def test_never_on_a_server(title, monkeypatch):
    from maximus.hand import Hand
    monkeypatch.setattr(Hand, "windows", staticmethod(lambda: [(7, title, "javaw.exe")]))
    with pytest.raises(mc.Trouble, match="single player"):
        mc.Game.find(mc.Game.__new__(mc.Game))
