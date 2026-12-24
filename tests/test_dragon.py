"""Bows and the Ender Dragon, in a pretend End."""

import math
import random

import pytest

from maximus import dragon as d
from maximus import minecraft as mc
from maximus import pc

from pretend_end import PretendEnd

try:
    LETTERS, ICONS = mc.from_the_game()
except mc.Trouble:
    pytest.skip("Minecraft isn't installed here", allow_module_level=True)


def end(**more):
    game = PretendEnd(LETTERS, ICONS, **more)
    player = mc.Player(game, mc.Reader(LETTERS, ICONS, game.scale))
    player.begin()
    return game, player


def test_arrows_land_where_he_wants():
    for far, high in ((10, 0), (30, 5), (60, 30), (45, -12)):
        up, seconds = d.aim(far, high)
        xs, ys = d.arc(up)
        assert min(math.hypot(x - far, y - high) for x, y in zip(xs, ys)) < 1.7 and 0.1 < seconds < 3
    assert d.aim(400, 0) is None


def test_from_where_he_stands_the_arrow_clears_the_edge():
    for height in d.HEIGHTS:
        x, z, far = d.stand(42.5, 0.5, height, 65.6)
        up, _ = d.aim(far, height + 2 - 65.6, d.wide(height) + 0.5)
        xs, ys = d.arc(up)
        over = [y for a, y in zip(xs, ys) if far - d.wide(height) - 3 < a < far - 1]
        assert min(over) + 65.6 > height - 2.5 and math.hypot(x, z) < 34


def test_he_sees_which_crystals_are_left_and_how_the_dragon_is():
    game, player = end(at=(0.5, 64.0, 6.5))
    hunter = d.Hunter(player, 1, 2)
    game.boxes = True
    for p, height in list(game.crystals.items())[:4]:
        assert hunter.crystal(*p) == height
    gone = d.pillars()[0]
    del game.crystals[gone]
    assert hunter.crystal(*gone) == 0
    game.dragon = 90
    assert hunter.bar() == pytest.approx(0.45, abs=0.02)
    game.dragon = 0
    assert hunter.bar() is None


@pytest.mark.parametrize("seed", [1, 2])
def test_he_beats_the_dragon(seed):
    heights = list(d.HEIGHTS)
    random.Random(seed).shuffle(heights)
    game, player = end(heights=heights, seed=seed)
    said = player.play([{"do": "dragon", "text": "sword 1, bow 2, food 3", "seconds": 900}])
    assert "THE ENDER DRAGON IS DEAD" in said[0], said
    assert set(game.crystals.values()) <= set(d.CAGED) and game.health > 4 and game.arrows < 45 and not game.held and not game.boxes


def test_he_stops_for_you_and_needs_the_right_things():
    game, player = end()
    assert "the user said something" in player.play([{"do": "dragon", "text": "sword 1 bow 2", "seconds": 300}], lambda: game.t > 15)[0] and game.t < 60
    assert not game.held
    assert "which hotbar slots" in player.play([{"do": "dragon"}])[0]
    game.words = lambda: ([w.replace("the_end", "overworld") for w in PretendEnd.words(game)[0]], PretendEnd.words(game)[1])
    assert "aren't there yet" in player.play([{"do": "dragon", "text": "sword 1 bow 2"}])[0]


def test_esc_lets_go_of_the_bow():
    game, player = end()
    sleep = game.sleep

    def nap(seconds):
        sleep(seconds)
        game.stop = game.stop or game.drawn is not None
    game.sleep = nap
    with pytest.raises(pc.LetGo):
        player.play([{"do": "dragon", "text": "sword 1 bow 2", "seconds": 300}])
    assert not game.held


def test_shooting_at_a_spot():
    game, player = end()
    assert "shot 3 arrows" in player.play([{"do": "shoot", "x": 10, "y": 66, "z": 10, "n": 2, "seconds": 4}])[0] and game.arrows == 3
    assert "too far away" in player.play([{"do": "shoot", "x": 900, "y": 66, "z": 10, "n": 2}])[0]
