"""Several steps in one go, his own cursor, his own browser and side tasks."""

import asyncio
import subprocess
import sys
import types
from pathlib import Path

import pytest

from maximus import browser, pc, risk, tools
from maximus.brain import WATCHED_ONLY, Chat

windows = pytest.mark.skipif(not pc.WINDOWS, reason="Windows only")


@pytest.fixture
def kit(app, monkeypatch):
    made, done, front = [], [], ["Notes", "notepad.exe"]
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
    monkeypatch.setattr(pc, "foreground", lambda: (0, *front))
    monkeypatch.setattr(pc, "window_at", lambda x, y: tuple(front))
    for name in ("click", "type_text", "press", "scroll", "drag"):
        monkeypatch.setattr(pc, name, lambda *a, name=name: done.append((name, *a)))
    monkeypatch.setattr(app.eye, "snapshot", lambda *a, **k: b"picture")

    async def name_at(x, y):
        return ("Send", "button") if x == 500 else ("", "")
    monkeypatch.setattr(app.hand, "name_at", name_at)
    app.change_settings({"hands": True})
    app.eye.last_view = (0, 0, 1.0)
    app.brain.chats["chat"] = Chat("chat")
    tools.build(app, "chat", True)
    yield types.SimpleNamespace(**{t.name: t.handler for t in made}, done=done, front=front, chat=app.brain.chats["chat"])
    pc.let_go.clear()


def words(result):
    return " ".join(b.get("text", "") for b in result["content"])


async def answering(app, work, **reply):
    """Run something that stops for a yes, and give that answer."""
    task = asyncio.ensure_future(work)
    cards = []
    while not task.done():
        await asyncio.sleep(0.01)
        for ask in list(app.brain.asks.values()):
            cards.append(ask)
            app.brain.answer(ask["id"], reply)
    return task.result(), cards


@windows
def test_many_steps_in_one_go(app, kit, run):
    result = run(lambda: kit.do_steps({"steps": [{"do": "click", "x": 5, "y": 6}, {"do": "type", "text": "hello"}, {"do": "press", "text": "enter"},
                                                {"do": "drag", "x": 1, "y": 2, "to_x": 3, "to_y": 4}, {"do": "scroll", "x": 1, "y": 1, "amount": -3}]}))
    assert [d[0] for d in kit.done] == ["click", "type_text", "press", "drag", "scroll"]
    assert result["content"][-2]["type"] == "image" and not app.brain.asks


@windows
def test_a_send_button_in_the_middle_asks_first(app, kit, run):
    steps = {"steps": [{"do": "type", "text": "hi"}, {"do": "click", "x": 500, "y": 5}, {"do": "press", "text": "tab"}]}
    result, cards = run(lambda: answering(app, kit.do_steps(steps), allow=False))
    assert [d[0] for d in kit.done] == ["type_text"] and "said no" in words(result)
    assert cards[0]["input"]["name"] == "Send" and "sends" in cards[0]["reason"]
    kit.done.clear()
    result, cards = run(lambda: answering(app, kit.do_steps(steps), allow=True))
    assert [d[0] for d in kit.done] == ["type_text", "click", "press"] and len(cards) == 1


@windows
def test_a_game_coming_to_the_front_halfway_stops_him(app, kit, run):
    real = pc.type_text
    pc.type_text = lambda *a: (real(*a), kit.front.__setitem__(slice(None), ["Fortnite", "FortniteClient-Win64-Shipping.exe"]))
    try:
        result = run(lambda: kit.do_steps({"steps": [{"do": "type", "text": "hi"}, {"do": "press", "text": "w"}]}))
    finally:
        pc.type_text = real
    assert [d[0] for d in kit.done] == ["type_text"] and "anti-cheat" in words(result)


@windows
def test_what_you_say_halfway_ends_the_list(app, kit, run):
    real = pc.type_text
    pc.type_text = lambda *a: (real(*a), kit.chat.queue.append({"text": "no, the other one", "images": [], "spoken": True}))
    try:
        result = run(lambda: kit.do_steps({"steps": [{"do": "type", "text": "hi"}, {"do": "press", "text": "tab"}]}))
    finally:
        pc.type_text = real
    assert [d[0] for d in kit.done] == ["type_text"] and "no, the other one" in words(result)


@windows
def test_open_windows_need_hands_switched_on(app, kit, run):
    app.change_settings({"hands": False})
    assert run(lambda: kit.app_do({"steps": [{"do": "click", "n": 0}]}))["is_error"]
    assert run(lambda: kit.do_steps({"steps": [{"do": "press", "text": "tab"}]}))["is_error"] and not kit.done


def test_routines_get_none_of_this():
    assert {tools.PREFIX + n for n in ("side_task", "side_tasks", "web_look", "app_look")} <= WATCHED_ONLY
    assert not {"web_open", "web_do", "app_do", "do_steps", "minecraft"} & set(tools.SAFE)


@pytest.mark.parametrize("name, kind, around, asks", [
    ("Send", "button", "", True), ("Buy now", "button", "", True), ("Place your order", "button", "", True), ("Delete", "link", "", True),
    ("Yes", "button", "Delete this file for good?", True), ("Accept all", "button", "", True), ("Create account", "link", "", True),
    ("Yes", "button", "Save your changes?", False), ("Search", "button", "", False), ("Play", "button", "", False), ("Next", "button", "", False),
    ("How to delete a file in Windows 11", "link", "", False), ("Posts", "tab", "", False), ("Add to cart", "button", "", False)])
def test_which_buttons_need_a_yes(name, kind, around, asks):
    assert bool(risk.pressing(name, kind, around)) is asks


@pytest.mark.parametrize("url, asks", [("https://www.youtube.com/watch?v=abc", False), ("en.wikipedia.org/wiki/Rome", False), ("https://a.b/logout", True),
                                       ("file:///C:/Users", True), ("chrome://settings", True), ("http://192.168.1.1/", True), ("http://127.0.0.1:8427/", True)])
def test_which_pages_his_browser_opens_by_itself(url, asks):
    assert bool(risk.opening(risk.web_address(url), "C:/", risk.Trust())) is asks


# -- side tasks ----------------------------------------------------------------------------------------------------------
@pytest.fixture
def turns(app, monkeypatch):
    seen, gate = [], asyncio.Event()

    async def turn(chat, job):
        seen.append((chat.id, job["text"]))
        if chat.side_of:
            await gate.wait()
        app.store.add_message(chat.id, "assistant", [{"type": "text", "text": f"All done with {chat.title or 'this'}."}])
    monkeypatch.setattr(app.brain, "_turn", turn)
    return types.SimpleNamespace(seen=seen, gate=gate)


def test_side_tasks_run_next_to_the_chat_and_report_back(app, turns, run):
    told = []
    app.notify = lambda title, text, **k: told.append((title, text, k))

    async def go():
        main = app.brain.send(None, "hello")
        await asyncio.sleep(0.02)
        for n in range(3):
            app.brain.start_side(main, f"job {n}", "look something up")
        await asyncio.sleep(0.02)
        assert len(app.brain.busy()) == 3 and app.brain.sides(main).count("still running") == 3
        with pytest.raises(ValueError, match="already running"):
            app.brain.start_side(main, "job 4", "x")
        with pytest.raises(ValueError, match="side task yourself"):
            app.brain.start_side(app.brain.busy()[0], "nested", "x")
        app.brain.send(main, "and meanwhile?")                # you can go on talking
        await asyncio.sleep(0.02)
        assert turns.seen[-1] == (main, "and meanwhile?")
        turns.gate.set()
        await asyncio.sleep(0.05)
        return main
    main = run(go)
    assert sorted(t[0] for t in told) == ["Finished: job 0", "Finished: job 1", "Finished: job 2"] and all(t[2]["side"] for t in told)
    assert "All done with job 1" in app.brain.sides(main) and app.brain.chats[main].carry.count("has finished") == 3


# -- his own browser, with a real hidden browser and a page of our own ---------------------------------------------------------
PAGE = """data:text/html,<title>Shop</title><main><form onsubmit="event.preventDefault();out.textContent='sent '+q.value"><input id=q aria-label=Message><button>Send</button></form>
<input type=password aria-label=Secret><button onclick="out.textContent='next'">Next</button><p id=out>nothing</p></main>"""


@windows
@pytest.mark.skipif(not browser.Browser.program(), reason="needs Chrome or Edge")
def test_his_own_browser(app, kit, tmp_path, run):
    app.browser = browser.Browser(tmp_path / "profile", headless=True)

    async def go():
        try:
            await app.browser.open("chat", PAGE.replace("\n", ""))
            assert "Shop" in words(await kit.web_look({}))
            names = [e["name"] for e in app.browser.tabs["chat"].page["els"]]
            n = names.index
            result = await kit.web_do({"steps": [{"do": "click", "n": n("Next")}]})
            assert "next" in words(result) and "All done" in words(result)
            result = await kit.web_do({"steps": [{"do": "type", "n": n("Secret"), "text": "x"}]})
            assert "password" in words(result)
            asked = {"steps": [{"do": "type", "n": n("Message"), "text": "ave", "enter": True}]}
            result, cards = await answering(app, kit.web_do(asked), allow=False)
            assert "sent ave" not in words(result) and "said no" in words(result) and "sends" in cards[0]["reason"]
            result, cards = await answering(app, kit.web_do(asked), allow=True)
            assert "sent ave" in words(result) and len(cards) == 1
        finally:
            await app.browser.close()
    run(go)


@pytest.mark.skipif(not pc.WINDOWS, reason="Windows only")
def test_looking_at_the_screen_from_short_lived_threads_never_crashes():
    """This used to take the whole program down at a random moment, so it runs in a program of its own."""
    code = ("import threading, time; from maximus.eye import Eye, SCREEN\n"
            "def look(): SCREEN.ask({**Eye.monitors()[0], 'width': 64, 'height': 64})\n"
            "for i in range(25):\n    t = threading.Thread(target=look); t.start(); t.join(); time.sleep(0.03)\n"
            "print('fine')")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=Path(__file__).parent.parent)
    assert done.returncode == 0 and "fine" in done.stdout, done.stderr[-500:]
