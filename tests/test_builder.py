"""Building by hand: does everything end up in its place in the pretend world, and nothing else?"""

import collections

import pytest

from maximus import minecraft as mc, pc
from maximus.builder import plan
from pretend_minecraft import Pretend, flat

def installed() -> bool:
    try:
        return bool(mc.from_the_game()[0])
    except mc.Trouble:
        return False


pytestmark = pytest.mark.skipif(not installed(), reason="Minecraft isn't installed here")
HUT = "1 3 64 3 7 66 7\n0 4 64 4 6 66 6\n0 5 64 3 5 65 3   # the door\n2 3 67 3 7 67 7"
NAMES = {1: "planks", 2: "oak_log", 9: "dirt"}


def lay(text, creative=False, **more):
    letters, icons = mc.from_the_game()
    game = Pretend(letters, icons, flat(), at=(0.5, 64.0, 0.5))
    game.creative, game.hotbar = creative, dict(NAMES)
    player = mc.Player(game, mc.Reader(letters, icons, 1))
    player.begin()
    return game, player.play([{"do": "lay", "text": text, **more}])[0]


@pytest.mark.parametrize("creative", [False, True])
@pytest.mark.parametrize("text", ["1 3 64 3 7 65 3", HUT, "1 4 64 4 5 70 5"], ids=["wall", "hut", "tower"])
def test_he_builds_it_by_hand_and_cleans_up(text, creative):
    game, said = lay(text, creative, n=0 if creative else 9)
    cells = plan(text)
    assert said == f"lay: built {len(cells)} of {len(cells)} blocks by hand"
    assert {c: game.blocks.get(c) for c in cells} == {c: NAMES[slot] for c, slot in cells.items()}
    assert [c for c in game.placed if c in game.blocks and c not in cells] == []        # what he climbed on is gone
    assert not set(collections.Counter(game.broken)) - {"dirt"} and not game.held and game.health == 20
    assert len(cells) / game.t > 0.5                          # not slower than a person


def test_what_is_wrong_with_a_plan():
    assert plan("1 0 0 0 2 0 0; 0 1 0 0") == {(0, 0, 0): 1, (2, 0, 0): 1}
    for text, why in (("oak 1 2 3", "numbers"), ("1 2 3", "slot x y z"), ("12 1 2 3", "from 1 to 9"), ("", "what goes where"), ("1 0 0 0 99 0 99", "at most"), ("1 0 0 0 999 99 999", "too big")):
        with pytest.raises(ValueError, match=why):
            plan(text)


def test_he_says_what_he_could_not_do():
    assert "ground is at 64" in lay("1 3 80 3")[1]
    said = lay("1 4 64 4 4 72 4")[1]                          # survival, and nothing to climb on
    assert "Missing: 4 66 4" in said and "Give n" in said


@pytest.mark.parametrize("words, yes", [
    (["build me a castle"], False), (["build a castle with commands"], True), (["use /fill for it"], True), (["dont use commands"], False),
    (["build it with commands", "no, without commands please"], False), (["use commands", "make it bigger"], True), ([], False),
    (["dont make him use a mod to play make him actually play using like my keyboard"], False), (["turn cheats on and give me diamonds"], True)])
def test_commands_only_when_you_ask_for_them(words, yes):
    assert mc.by_command(words) is yes


def test_the_tool_refuses_commands_nobody_asked_for(app, monkeypatch, run):
    from maximus import tools
    from maximus.brain import Chat
    made, ran = [], []
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
    monkeypatch.setattr(mc, "player", lambda esc=None: ran.append(1) or (_ for _ in ()).throw(ValueError("got this far")))
    monkeypatch.setattr(pc, "foreground", lambda: (1, "Minecraft 26.3 - Singleplayer", "javaw.exe"))
    app.change_settings({"hands": True})
    app.brain.chats["chat"], app.brain.chats["side"] = Chat("chat", words=["build me a house"]), Chat("side", words=["build it with commands"], side_of="chat")
    tools.build(app, "chat", True)
    tool = next(t for t in made if t.name == "minecraft")
    for steps in ([{"do": "build", "text": "fill 0 64 0 9 70 9 stone"}], [{"do": "status"}, {"do": "command", "text": "give @s diamond"}]):
        said = run(lambda: tool.handler({"steps": steps}))
        assert said["is_error"] and "by hand" in said["content"][0]["text"] and not ran
    made.clear()
    tools.build(app, "side", True)
    side = next(t for t in made if t.name == "minecraft")
    assert "by hand" in run(lambda: side.handler({"steps": [{"do": "command", "text": "time set day"}]}))["content"][0]["text"] and not ran   # his own notes to himself don't count
    app.brain.chats["chat"].words.append("ok use commands")
    assert "got this far" in run(lambda: tool.handler({"steps": [{"do": "command", "text": "time set day"}]}))["content"][0]["text"]
    app.release_control()
