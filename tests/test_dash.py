"""Geometry Dash, in a pretend game with its own delays. He only knows the rules of the game; how a level goes he finds out himself.
The maps are the real ones, if the game is installed."""

import base64
import zlib
from pathlib import Path

import numpy as np
import pytest

from maximus import dashmap as d
from maximus import geometry as g
from maximus import pc, tools
from maximus.brain import Chat

from pretend_dash import Pretend, PretendAny

MAPS = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Geometry Dash\Resources\levels")
installed = pytest.mark.skipif(not MAPS.is_dir(), reason="Geometry Dash isn't installed here")
SMALL = [(8, 525, 15), (8, 1005, 15), (8, 1035, 15), *((1, x, 15) for x in range(1515, 1700, 30)), (8, 2100, 15), (35, 2400, 3), *((1, 2535, y) for y in (15, 45, 75)),
         (13, 3000, 60), *((1, x, y) for x in (3600, 3630) for y in (15, 45, 75, 255, 285)), *((8, 4000, y) for y in (225, 255, 285)), (12, 4500, 165), (8, 5100, 15), (8, 5130, 15)]
WALL = [(1, 2000, y) for y in range(15, 320, 30)]             # nobody gets past this


def plan(things):
    return d.Plan(d.Map(sorted(things, key=lambda o: o[1])), 1500)


@pytest.fixture(scope="module")
def small():
    way = plan(SMALL)
    assert way.worth > 0
    return way


def playing(way, memory=None, kind=Pretend, **more):
    game = kind([tuple(o) for o in way.map.things], **more)
    game.dead = 0.5
    return game, g.Dash(game, way, memory)


# -- the rules ------------------------------------------------------------------------------------------------------------------
def ride(things, keys=lambda n: False, steps=None):
    """Where he is after every step. keys(n) says whether the key is down."""
    m = d.Map(sorted(things, key=lambda o: o[1]), care=0.0)
    s, seen = d.begin(), []
    for n in range(steps or m.steps - 1):
        s, dead, _ = d.step(m, n, s, np.array([keys(n)]))
        seen.append((float(m.xs[n + 1]), float(s["y"][0]), int(m.mode_of[s["gate"][0]]), bool(s["over"][0])))
        if dead[0]:
            return seen, True
    return seen, False


def test_spikes_kill_and_a_jump_goes_over_them():
    seen, dead = ride([(8, 600, 15), (1, 3000, 15)])
    assert dead and 570 < seen[-1][0] < 615
    jump = next(n for n, (x, *_) in enumerate(ride([(8, 600, 15), (1, 700, 15)])[0]) if x > 540)
    seen, dead = ride([(8, 600, 15), (1, 3000, 400)], lambda n: jump <= n < jump + 5)
    assert not dead and 60 < max(y for _, y, *_ in seen) < 90 and seen[-1][1] == pytest.approx(15, abs=1)


def test_pads_and_gravity_portals_do_their_part():
    assert max(y for _, y, *_ in ride([(35, 600, 3), (1, 3000, 400)])[0]) > 120
    seen, _ = ride([(11, 600, 15), *((1, x, 195) for x in range(600, 1500, 30)), (1, 1500, 400)], steps=700)
    assert seen[-1][3] and seen[-1][1] == pytest.approx(165, abs=1)


def test_every_way_of_moving_answers_to_the_key():
    for portal, kind in ((13, d.SHIP), (47, d.BALL), (111, d.UFO), (660, d.WAVE)):
        track = [(portal, 600, 45), (1, 4000, 900)]
        still = ride(track, steps=900)[0]
        moved = ride(track, lambda n: 560 < n < 640 or 700 < n < 720, steps=900)[0]
        assert still[-1][2] == moved[-1][2] == kind and max(abs(a[1] - b[1]) for a, b in zip(still, moved)) > 30


def test_he_says_what_he_doesnt_know():
    with pytest.raises(g.Trouble, match="can't play odd yet"):
        g.practise("odd", [(8, 600, 15), (next(iter(d.CANT)), 900, 15), (1, 1500, 15)])
    with pytest.raises(g.Trouble, match="only found a way to"):
        g.practise("wall", WALL + [(1, 4000, 15)])


# -- playing --------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("late, press", [(1, 0.004), (2, 0.018), (4, 0.03)])
def test_he_beats_a_level_with_cube_blocks_pads_and_ship(small, late, press):
    game, him = playing(small, late=late, press=press)
    assert "BEAT IT" in him.play(5) and game.done and not game.want and him.best == 100


def test_what_he_learned_helps_the_next_time(small):
    memory = {}
    playing(small, late=5, press=0.03, memory=memory)[1].play(5)
    game, him = playing(small, late=5, press=0.03, memory=memory)
    assert "BEAT IT" in him.play(5) and him.tries <= 4


@installed
@pytest.mark.parametrize("n, more", [(1, {"stutter": 0.05}), (2, {"late": 3}), (6, {}), (13, {})])
def test_he_beats_real_maps_he_was_never_told_about(n, more):
    way = d.Plan(d.Map(d.read(MAPS / f"{n}.txt")), 2500)
    game, him = playing(way, kind=PretendAny, heavier=1.0005, **more)
    assert "BEAT IT" in him.play(12) and (game.sleep(1.5) or game.done)


def test_esc_and_another_window_let_go_at_once(small):
    for name, value, error in (("stop", True, pc.LetGo), ("in_front", False, g.Trouble)):
        game, him = playing(small)
        sleep = game.sleep

        def nap(s):
            sleep(s)
            if game.t > 6:
                setattr(game, name, value)
        game.sleep = nap
        with pytest.raises(error):
            him.play(5)
        assert game.t < 6.3 and not game.want


def test_he_says_so_when_no_level_is_running(small):
    game, him = playing(small)
    game.done = True                                          # nothing moves
    game.dead = 0.0
    with pytest.raises(g.Trouble, match="isn't running"):
        him.play(5)


def test_he_stops_when_the_time_is_up_or_you_say_something(small):
    game, him = playing(small)
    game.press_takes = 99                                     # the key does nothing, so he can't make it
    assert "the user said something" in him.play(5, lambda: game.t > 20) and game.t < 40
    assert g.now["text"].startswith("playing Geometry Dash, attempt")
    game, him = playing(small)
    game.press_takes = 99
    assert "time is up" in him.play(0.3)


# -- finding the level ----------------------------------------------------------------------------------------------------------
def save(folder, file, key, levels):
    inside = "".join(f"<k>x</k><d><k>kCEK</k><i>4</i><k>k2</k><s>{n}</s><k>k4</k><s>{raw}</s></d>" for n, raw in levels.items())
    text = f"<d><k>{key}</k><d>{inside}</d></d>".encode()
    (folder / file).write_bytes(bytes(b ^ 11 for b in base64.urlsafe_b64encode(zlib.compress(text))))


def test_your_own_copies_are_fine_but_not_somebodys_online_level(tmp_path):
    raw = base64.urlsafe_b64encode(zlib.compress(b"kA4,0;1,8,2,525,3,15;1,1,2,900,3,15;")).decode()
    save(tmp_path, "CCGameManager.dat", "GLM_03", {"Bloodbath": raw})
    save(tmp_path, "CCLocalLevels.dat", "LLM_01", {"My Bloodbath Copy": raw})
    name, things = g.find("my bloodbath copy", tmp_path, tmp_path)
    assert name == "My Bloodbath Copy" and [o[0] for o in things] == [8, 1]
    with pytest.raises(g.Trouble, match="online level"):
        g._online("Bloodbath")
    with pytest.raises(g.Trouble, match="don't have a map called sonic wave"):
        g.find("sonic wave", tmp_path, tmp_path)


def test_names():
    assert g.number("stereo madness") == 1 and g.number("Back on Track") == 2 and g.number("7") == 7 and g.number("clubstep") == 14
    with pytest.raises(g.Trouble):
        g.number("bloodbath")


@pytest.mark.skipif(not pc.WINDOWS, reason="Hands is Windows only")
def test_the_tool_needs_hands_and_keeps_what_he_learned(app, monkeypatch, run):
    made = []
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
    monkeypatch.setattr(pc, "foreground", lambda: (1, "Geometry Dash", "GeometryDash.exe"))
    app.brain.chats["chat"] = Chat("chat")
    tools.build(app, "chat", True)
    tool = next(t.handler for t in made if t.name == "geometry_dash")

    def go(name, minutes, memory, heard):
        memory["lag"] = 0.05
        return f"{name}: BEAT IT", np.zeros((90, 160, 3), np.uint8)
    monkeypatch.setattr(g, "go", go)
    assert run(lambda: tool({"level": "1"}))["is_error"]
    app.change_settings({"hands": True})
    result = run(lambda: tool({"level": "1"}))
    assert result["content"][0]["text"] == "1: BEAT IT" and result["content"][1]["type"] == "image"
    assert app.store.get_kv("geometry") == {"lag": 0.05} and "geometry_dash" in tools.HANDS and "geometry_dash" not in tools.SAFE
