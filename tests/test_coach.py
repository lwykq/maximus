"""The coach: tips out loud while you play, and you can talk to him in the middle of it. Claude, the screen and the game are pretend."""

import asyncio
import time
import types

import numpy as np
import pytest
from claude_agent_sdk import ResultMessage
from claude_agent_sdk.types import StreamEvent

from maximus import eye, live, pc, tools
from maximus.brain import Chat


@pytest.fixture
def game(app, monkeypatch):
    out = types.SimpleNamespace(app=app, asked=[], prompts=[], says=[], heard=[], notes=[], studied=[], front=("Geometry Dash", "GeometryDash.exe"), talking=False, slow=0.0)

    class Claude:
        def __init__(self, options):
            self.thinks = options.system_prompt in (live.STUDY, live.LESSON)      # his own notes, not a look at the screen
            if not self.thinks:
                out.prompts.append(options.system_prompt)

        async def connect(self): pass
        async def disconnect(self): pass

        async def query(self, stream):
            async for m in stream:
                (out.studied if self.thinks else out.asked).append(m["message"]["content"][-1]["text"])

        async def receive_response(self):
            await asyncio.sleep(out.slow)
            said = out.notes if self.thinks else out.says
            words = said.pop(0) if said else live.QUIET
            yield StreamEvent(uuid="u", session_id="s", event={"delta": {"type": "text_delta", "text": words}})
            yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1, session_id="s", usage={})
    monkeypatch.setattr(live, "ClaudeSDKClient", Claude)
    monkeypatch.setattr(app.eye, "start", lambda *a: out.__dict__.update(pace=a))
    monkeypatch.setattr(app.eye, "stop", lambda: None)
    monkeypatch.setattr(app.eye, "wait_change", lambda *a: time.sleep(0.01) or eye.Frame(np.zeros((72, 128, 3), np.uint8)))
    monkeypatch.setattr(app.eye, "filmstrip", lambda s: np.zeros((72, 128, 3), np.uint8))
    monkeypatch.setattr(app.eye, "snapshot", lambda *a, **k: b"picture")
    monkeypatch.setattr(pc, "foreground", lambda: (1, *out.front))
    monkeypatch.setattr(app.ears, "conversation", lambda: out.talking)
    monkeypatch.setitem(live.MODES["coach"], "gap", 0.02)
    real = app.bus.publish
    monkeypatch.setattr(app.bus, "publish", lambda kind, **k: (out.heard.append(k) if kind == "live_words" and k.get("done") else None, real(kind, **k))[1])
    return out


async def until(what, seconds=5):
    ends = time.monotonic() + seconds
    while not what() and time.monotonic() < ends:
        await asyncio.sleep(0.01)
    assert what()


def test_tips_are_spoken_even_when_reading_aloud_is_off(game, run):
    game.app.change_settings({"speak": False})
    game.says = ["Jump now!"]

    async def go():
        await game.app.live.start("coach")
        await until(lambda: game.heard)
        await game.app.live.stop()
    run(go)
    assert game.heard[0] == {"text": "Jump now!", "done": True, "aloud": True} and "Geometry Dash" in game.asked[0]
    assert game.pace == (live.COACH_FPS, live.COACH_KEEP)


def test_quiet_coach_only_writes(game, run):
    game.app.change_settings({"coach_aloud": False})
    game.says = ["Jump now!"]

    async def go():
        await game.app.live.start("coach")
        await until(lambda: game.heard)
        await game.app.live.stop()
    run(go)
    assert game.heard[0]["aloud"] is False


def test_he_holds_his_tips_while_you_talk(game, run):
    game.talking = True

    async def go():
        await game.app.live.start("coach")
        await asyncio.sleep(0.4)
        assert not game.asked
        game.talking, game.says = False, ["Go left."]
        await until(lambda: game.heard)
        await game.app.live.stop()
    run(go)


def test_a_late_tip_is_not_spoken(game, run, monkeypatch):
    monkeypatch.setattr(live, "LATE", 0.1)
    game.slow, game.says = 0.2, ["Duck!"]

    async def go():
        await game.app.live.start("coach")
        await until(lambda: game.heard)
        await game.app.live.stop()
    run(go)
    assert game.heard[0]["aloud"] is False


def test_what_you_say_reaches_the_coach_and_what_he_sees_reaches_the_chat(game, run):
    him = game.app.live
    game.says = ["Watch the spikes."]

    async def go():
        assert him.about() == ""
        await him.start("coach")
        await until(lambda: game.heard)
        about = him.about()
        assert "Geometry Dash" in about and "Watch the spikes." in about and "watch_live" in about
        him.heard("tell me when to jump", "Sure, I'll count you in.")
        await until(lambda: any("tell me when to jump" in a for a in game.asked))
        him.steer("only the ship parts")
        await until(lambda: any("only the ship parts" in a for a in game.asked))
        await until(lambda: len(game.prompts) > 1)             # a fresh session still knows it all
        await him.stop()
    run(go)
    assert "only the ship parts" in game.prompts[1] and "tell me when to jump" in game.prompts[1] and "Geometry Dash" in game.prompts[1]


def test_he_never_helps_cheat_against_a_real_person():
    assert "real person online" in live.MODES["coach"]["prompt"] and "cheating" in live.MODES["coach"]["prompt"]


def test_he_looks_less_often_while_there_is_nothing_to_say(app):
    him, rule = app.live, {"gap": 1.5}
    him.mode = "coach"
    gaps = [him._pause(rule, False) for _ in range(12)]
    assert gaps[0] == 1.5 and gaps[-1] == 3.5 and him._pause(rule, True) == 2.5 and him._pause(rule, False) == 1.5
    app.store.add_usage("sonnet", "live", {}, 0.75 * app.store.get("day_limit"))      # little left for today, so he takes it easy
    assert him._pause(rule, True) == 5.0


def handlers(app, monkeypatch):
    made = []
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
    app.brain.chats["chat"] = Chat("chat")
    tools.build(app, "chat", True)
    return {t.name: t.handler for t in made}


def test_you_can_start_change_and_stop_him_by_asking(game, run, monkeypatch):
    him, tool = game.app.live, handlers(game.app, monkeypatch)["watch_live"]

    async def go():
        await tool({"mode": "coach", "focus": "jumps"})
        assert him.coaching and him.goal == "jumps"
        task = him.task
        await tool({"focus": "coins"})
        assert him.goal == "coins" and him.task is task       # without starting over
        await tool({"on": False})
        assert not him.running
        assert (await tool({"mode": "guard"}))["is_error"]
    run(go)
    assert "watch_live" in tools.SAFE


@pytest.mark.skipif(not pc.WINDOWS, reason="Hands is Windows only")
def test_he_leaves_your_mouse_alone_while_he_coaches(game, run, monkeypatch):
    monkeypatch.setattr(pc, "click", lambda *a: pytest.fail("clicked in the middle of a game"))
    game.app.change_settings({"hands": True})
    kit = handlers(game.app, monkeypatch)
    game.app.eye.last_view = (0, 0, 1.0)

    async def go():
        await game.app.live.start("coach")
        assert "playing" in (await kit["click"]({"x": 1, "y": 1}))["content"][0]["text"]
        await game.app.live.stop()
    run(go)


def test_the_ears_know_when_you_two_are_talking(app):
    ears = app.ears
    assert not ears.conversation()
    ears.on, ears._fed = True, time.monotonic()
    ears.speaking(True, "hello")
    assert ears.conversation()
    ears.speaking(False)
    ears._speaking = -1.0
    ears.mode, ears._soft = "listening", True
    assert not ears.conversation()                            # only keeping an ear open, so tips may go on
    ears._soft = False
    assert ears.conversation()


# -- getting to know the game ----------------------------------------------------------------------------------------------
def test_he_studies_the_game_once_and_remembers_you(game, run, monkeypatch):
    him = game.app.live
    monkeypatch.setattr(him, "_pause", lambda *a: 0.02)
    game.front = ("Minecraft 1.21.8 - Multiplayer", "javaw.exe")
    game.notes = ["Watch the off hand.", "Keeps forgetting to eat."]

    async def go():
        await him.start("coach", "crystal pvp")
        await until(lambda: any("Watch the off hand." in a for a in game.asked))
        assert "crystal pvp" in game.studied[0] and "Minecraft" in game.studied[0]
        game.says = ["Eat!", "Eat now!", "Reload.", "Eat!"]
        await until(lambda: len(game.heard) >= 4)
        await him.stop()
        await until(lambda: him._known().get("lessons"))
        assert "Eat now!" in game.studied[1] and "Eat now!" in him.lately() and "forgetting to eat" in him.lately()
        game.asked.clear()
        game.front = ("Minecraft 26.4 - Singleplayer", "javaw.exe")          # another version is still the same game
        await him.start("coach", "crystal pvp")
        await until(lambda: any("Watch the off hand." in a and "forgetting to eat" in a for a in game.asked))
        assert len(game.studied) == 2 and him.lately() == ""
        await him.stop()
    run(go)


def test_another_wish_gets_new_notes_and_short_games_teach_nothing(game, run):
    him = game.app.live
    game.notes = ["Notes one.", "Notes two."]

    async def go():
        for goal in ("jumps", "coins"):
            await him.start("coach", goal)
            await until(lambda: him._known().get("goal") == goal)
            await him.stop()
        await him.close()
    run(go)
    assert len(game.studied) == 2 and him._known()["plan"] == "Notes two." and "lessons" not in him._known()


def test_a_warning_comes_at_once_and_claude_hears_about_it(game, run):
    him = game.app.live

    async def go():
        await him.start("coach")
        await until(lambda: game.asked)
        him.hold = time.monotonic() + 3                                       # he is in the middle of a tip
        await asyncio.to_thread(him._shout, "Re-totem!")                      # from the camera's thread
        await until(lambda: game.heard)
        assert game.heard[0] == {"text": "Re-totem!", "done": True, "aloud": True, "now": True} and him.hold > time.monotonic()
        him.hold = 0.0
        await until(lambda: any("Re-totem!" in a for a in game.asked))
        assert game.app.eye.reflex == him.reflex.see
        await him.stop()
        assert game.app.eye.reflex is None
        him._warn("Re-totem!")
        assert len(game.heard) == 1
    run(go)


def test_you_can_leave_the_warnings_out(game, run, monkeypatch):
    him, tool = game.app.live, handlers(game.app, monkeypatch)["watch_live"]

    async def go():
        await tool({"mode": "coach", "focus": "jumps"})
        await tool({"warnings": False})
        assert him.reflex.on is False and him.goal == "jumps"
        await him.stop()
        await tool({"mode": "coach"})
        assert him.reflex.on
        await him.stop()
    run(go)
