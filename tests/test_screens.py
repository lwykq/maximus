"""Both monitors at once: the right picture for the right screen, and two tasks taking turns with one mouse. Nothing is really clicked."""

import asyncio
import types

import numpy as np
import pytest

from maximus import eye, pc, tools
from maximus.brain import Chat

pytestmark = pytest.mark.skipif(not pc.WINDOWS, reason="Hands is Windows only")
MONS = [{"left": 0, "top": 0, "width": 2560, "height": 1440}, {"left": -1080, "top": -708, "width": 1080, "height": 1920}]


@pytest.fixture
def desk(app, monkeypatch):
    out = types.SimpleNamespace(done=[], front=11, spot=(100, 100), under="notepad.exe", app=app)
    exe = {11: ("Notes", "notepad.exe"), 22: ("Music", "spotify.exe")}
    monkeypatch.setattr(eye.SCREEN, "ask", lambda area=None: [dict(m) for m in MONS] if area is None else np.zeros((area["height"], area["width"], 3), np.uint8))
    monkeypatch.setattr(pc, "foreground", lambda: (out.front, *exe[out.front]))
    monkeypatch.setattr(pc, "front_spot", lambda: out.spot)
    monkeypatch.setattr(pc, "window_at", lambda x, y: ("Window", out.under))
    for name in ("click", "type_text", "press", "scroll", "drag"):
        monkeypatch.setattr(pc, name, lambda *a, name=name: out.done.append((name, *a[:2], out.front)))
    monkeypatch.setattr(pc.user32, "IsWindow", lambda h: True)

    def to_front(h):
        out.front = h
    monkeypatch.setattr(pc.user32, "SetForegroundWindow", to_front)
    monkeypatch.setattr(app.hand, "windows", lambda: [(11, "Notes", "notepad.exe"), (22, "Music", "spotify.exe")])
    monkeypatch.setattr(pc, "middle", lambda h: (100, 100) if h == 11 else (-500, 0))

    async def name_at(x, y):
        return "", ""
    monkeypatch.setattr(app.hand, "name_at", name_at)
    app.change_settings({"hands": True})

    def kit(chat):
        made = []
        monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
        app.brain.chats[chat] = Chat(chat)
        tools.build(app, chat, True)
        return types.SimpleNamespace(**{t.name: t.handler for t in made}, chat=app.brain.chats[chat])
    out.kit = kit
    yield out
    pc.let_go.clear()


def shown(result):
    return [b["text"].split(" right now")[0] for b in result["content"] if b["type"] == "text" and b["text"].startswith(("Screen", "The screen"))]


def test_he_starts_with_the_screen_you_are_on_and_can_see_all(desk, run):
    him = desk.kit("a")
    assert shown(run(lambda: him.look_at_screen({}))) == ["Screen 1 of 2"]
    desk.spot = (-500, 300)
    assert shown(run(lambda: him.look_at_screen({}))) == ["Screen 2 of 2"]
    assert shown(run(lambda: him.look_at_screen({"screen": 0}))) == ["Screen 1 of 2", "Screen 2 of 2"]
    desk.app.change_settings({"monitor": 0})
    assert shown(run(lambda: him.look_at_screen({}))) == ["Screen 1 of 2"]
    assert run(lambda: him.look_at_screen({"screen": 3}))["is_error"]


def test_one_list_of_steps_works_on_both_screens(desk, run):
    him = desk.kit("a")
    run(lambda: him.look_at_screen({"screen": 0}))
    got = run(lambda: him.do_steps({"steps": [{"do": "click", "x": 0, "y": 0, "screen": 1}, {"do": "click", "x": 0, "y": 0, "screen": 2}, {"do": "click", "x": 784, "y": 0, "screen": 1}]}))
    assert [d[1:3] for d in desk.done] == [(0, 0), (-1080, -708), (1280, 0)] and shown(got) == ["Screen 1 of 2", "Screen 2 of 2"]


def test_positions_without_a_screen_belong_to_the_last_picture(desk, run):
    him = desk.kit("a")
    run(lambda: him.look_at_screen({"screen": 2}))
    assert shown(run(lambda: him.click({"x": 0, "y": 0}))) == ["Screen 2 of 2"] and desk.done[0][1:3] == (-1080, -708)
    assert "Look at screen 1 first" in run(lambda: him.click({"x": 0, "y": 0, "screen": 1}))["content"][0]["text"]


def test_one_task_looking_doesnt_move_where_the_other_clicks(desk, run):
    a, b = desk.kit("a"), desk.kit("b")
    run(lambda: a.look_at_screen({"screen": 1})), run(lambda: b.look_at_screen({"screen": 2}))
    run(lambda: a.click({"x": 0, "y": 0}))
    assert desk.done[0][1:3] == (0, 0)


def test_two_tasks_share_the_mouse_and_each_types_in_its_own_window(desk, run):
    a, b = desk.kit("a"), desk.kit("b")
    click = pc.click

    def clicking(x, y, *more):                                   # a click brings the window of that screen to the front
        desk.front = 11 if x >= 0 else 22
        click(x, y)
    pc.click = clicking
    try:
        async def go():
            await a.look_at_screen({"screen": 1}), await b.look_at_screen({"screen": 2})
            await asyncio.gather(*(who.do_steps({"steps": [{"do": "click", "x": 5, "y": 5}, *[{"do": "type", "text": f"{name}{i}"} for i in range(3)]]})
                                   for name, who in (("a", a), ("b", b))))
        run(go)
    finally:
        pc.click = click
    typed = [(d[1], d[-1]) for d in desk.done if d[0] == "type_text"]
    assert len(typed) == 6 and all(front == (11 if words[0] == "a" else 22) for words, front in typed)
    assert {words[0] for words, _ in typed[:3]} == {"a", "b"}     # really side by side, not one after the other


def test_esc_stops_both_and_one_finishing_leaves_the_other_working(desk, run):
    a, b, app = desk.kit("a"), desk.kit("b"), desk.app

    async def go():
        for who in (a, b):
            await who.look_at_screen({})
            await who.click({"x": 1, "y": 1})
        assert app.control == "a" and set(app.sharing) == {"a", "b"}
        app.release_control("a")
        assert app.control == "b"
        await a.click({"x": 1, "y": 1})
        app.esc_pressed()
        assert pc.let_go.is_set() and a.chat.let_go and b.chat.let_go
        await asyncio.sleep(0.05)
        done = len(desk.done)
        for who in (a, b):
            assert "took the mouse and keyboard back" in (await who.click({"x": 1, "y": 1}))["content"][0]["text"]
        assert len(desk.done) == done and not app.control
    run(go)


def test_stopping_one_task_lets_the_other_go_on(desk, run):
    a, b, app = desk.kit("a"), desk.kit("b"), desk.app

    async def go():
        for who in (a, b):
            await who.look_at_screen({})
            await who.click({"x": 1, "y": 1})
        app.hands_off("a")
        assert not pc.let_go.is_set()
        assert "is_error" not in await b.click({"x": 1, "y": 1}) or len(desk.done) == 3
        assert "took the mouse" in (await a.click({"x": 1, "y": 1}))["content"][0]["text"] and len(desk.done) == 3
    run(go)


def test_an_online_game_on_the_other_screen_is_never_clicked(desk, run):
    him = desk.kit("a")
    run(lambda: him.look_at_screen({"screen": 2}))
    desk.under = "FortniteClient-Win64-Shipping.exe"
    assert "anti-cheat" in run(lambda: him.click({"x": 5, "y": 5}))["content"][0]["text"] and not desk.done


def test_he_is_told_what_is_on_which_screen(desk):
    assert desk.app.what_is_where() == "their screens: 1 (2560x1440) has Notes | 2 (1080x1920) has Music"


def test_no_waiting_for_the_overlay_while_he_works(app):
    calls = []
    app.eye.hide_overlay = calls.append
    app.brain.chats["a"] = Chat("a")
    app.take_control("a"), app.take_control("a")
    app.release_control("a")
    assert calls == [True, False]
