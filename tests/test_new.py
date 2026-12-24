"""Taking the mouse and keyboard, Esc, talking to him meanwhile, and the business notes."""
import asyncio
import time
import types

import pytest
from starlette.testclient import TestClient

from maximus import brain, pc, risk, tools
from maximus.brain import Chat
from maximus.server import create
from test_parts import handlers

windows = pytest.mark.skipif(not pc.WINDOWS, reason="Hands is Windows only")


@pytest.fixture
def hands(app, monkeypatch):
    done = []
    monkeypatch.setattr(pc, "foreground", lambda: (0, "Notes", "notepad.exe"))
    monkeypatch.setattr(pc, "click", lambda *a: done.append(a))
    monkeypatch.setattr(app.eye, "snapshot", lambda *a, **k: b"picture")
    app.change_settings({"hands": True})
    app.eye.last_view = (0, 0, 1.0)
    keys = []
    app.overlay = types.SimpleNamespace(esc_key=keys.append, esc_works=True, pass_through=lambda on: None)
    app.brain.chats["chat"] = Chat("chat")
    click = handlers(app, monkeypatch, hands=True)["click"].handler
    yield types.SimpleNamespace(done=done, keys=keys, click=lambda: click({"x": 1, "y": 1}), chat=app.brain.chats["chat"])
    app.overlay = None
    pc.let_go.clear()


def words(result):
    return " ".join(b.get("text", "") for b in result["content"])


@windows
def test_esc_belongs_to_him_only_while_he_is_in_control(app, hands, run):
    run(hands.click)
    assert hands.keys == [True] and app.control == "chat" and len(hands.done) == 1
    app.release_control("chat")
    assert hands.keys == [True, False] and app.control == ""


@windows
def test_esc_stops_him_at_once(app, hands, run):
    async def go():
        await hands.click()
        app.esc_pressed()
        assert pc.let_go.is_set()         # at once, without waiting for anything else
        await asyncio.sleep(0.05)
        assert "took the mouse and keyboard back" in words(await hands.click())
    run(go)
    assert len(hands.done) == 1 and app.control == ""


def test_esc_does_nothing_when_he_is_not_in_control(app):
    pc.let_go.clear()
    app.esc_pressed()
    assert not pc.let_go.is_set()


@windows
def test_long_typing_ends_mid_word(monkeypatch):
    sent = []

    def send(*events):
        sent.append(events)
        if len(sent) == 5:
            pc.let_go.set()
    monkeypatch.setattr(pc, "_send", send)
    pc.let_go.clear()
    with pytest.raises(pc.LetGo):
        pc.type_text("a" * 500)
    pc.let_go.clear()
    assert len(sent) == 5


@windows
def test_what_you_say_meanwhile_reaches_him_before_the_next_click(app, hands, run):
    hands.chat.queue.append({"text": "use the blue one", "images": [], "unattended": False, "spoken": True, "also": []})
    result = run(hands.click)
    assert "use the blue one" in words(result) and hands.done == [] and hands.chat.queue == []


@windows
def test_he_holds_still_while_you_type(app, hands, run):
    async def go():
        app.typing_until = time.monotonic() + 30
        waiting = asyncio.create_task(hands.click())
        await asyncio.sleep(0.4)
        assert hands.done == []
        app.typing_until = 0
        await waiting
    run(go)
    assert len(hands.done) == 1


def test_taking_over_is_agreed_once_per_task(app, run, monkeypatch):
    app.change_settings({"mode": "default"})                  # "Ask first"

    async def go():
        chat, asked = Chat("c"), []
        app.brain.chats["c"] = chat

        async def answer():
            while True:
                for ask in list(app.brain.asks.values()):
                    asked.append(ask)
                    app.brain.answer(ask["id"], {"allow": True})
                await asyncio.sleep(0.01)
        helper = asyncio.create_task(answer())
        ctx = types.SimpleNamespace(suggestions=[], decision_reason=None, tool_use_id="t", signal=None, agent_id=None)
        for _ in range(3):
            got = await app.brain._can_use(chat, tools.PREFIX + "click", {"x": 1, "y": 1}, ctx)
            assert got.behavior == "allow"
        assert len(asked) == 1
        chat.let_go = True
        assert (await app.brain._can_use(chat, tools.PREFIX + "click", {"x": 1, "y": 1}, ctx)).behavior == "deny"
        helper.cancel()
    run(go)


def test_in_auto_he_asks_only_in_windows_that_matter(app, run, monkeypatch):
    window, asked = ["Chess.com", "chrome.exe"], []
    monkeypatch.setattr(pc, "foreground", lambda: (0, *window))

    async def yes(chat, kind, **info):
        asked.append(info["reason"])
        return {"allow": True}
    monkeypatch.setattr(app.brain, "ask_user", yes)
    ctx = types.SimpleNamespace(suggestions=[], decision_reason=None)

    async def go():
        chat = Chat("c")
        press = lambda: app.brain._can_use(chat, tools.PREFIX + "type_text", {"text": "x"}, ctx)
        assert (await press()).behavior == "allow" and asked == []
        window[:] = ["Checkout", "chrome.exe"]
        await press()
        await press()
        assert len(asked) == 1 and "money" in asked[0]        # one yes covers that window
        window[:] = ["Terminal", "WindowsTerminal.exe"]
        await press()
        assert len(asked) == 2
        chat.let_go = True
        assert (await press()).behavior == "deny"
    run(go)


def test_your_files_are_copied_before_he_changes_them(app, run, monkeypatch, tmp_path):
    ctx, asked = types.SimpleNamespace(suggestions=[], decision_reason=None), []
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(brain, "KEPT", tmp_path / "kept")
    (tmp_path / "Desktop").mkdir()
    mine = tmp_path / "Desktop" / "list.txt"
    mine.write_text("eggs")

    async def no(*a, **k):
        asked.append(k)
        return {"allow": False}
    monkeypatch.setattr(app.brain, "ask_user", no)

    async def go():
        edit = lambda: app.brain._can_use(Chat("c"), "Edit", {"file_path": str(mine)}, ctx)
        assert (await edit()).behavior == "allow" and not asked
        assert next((tmp_path / "kept").iterdir()).joinpath("list.txt").read_text() == "eggs"
        monkeypatch.setattr(risk, "keep_copy", lambda *a: False)
        assert (await edit()).behavior == "deny" and asked      # no copy, so he asks
    run(go)


@pytest.mark.parametrize("said,state,allow", [("Yes.", "yes", True), ("Yeah, go ahead.", "yes", True), ("No.", "no", False),
                                              ("Pictures?", "again", None), ("No, use the other folder.", "told", False),
                                              ("Yes but leave the new ones alone.", "told", False)])
def test_answering_a_card_out_loud(app, run, said, state, allow):
    async def go():
        asking = asyncio.create_task(app.brain.ask_user("c", "permission", tool="Bash", input={}, always="", reason=""))
        await asyncio.sleep(0)
        card = next(iter(app.brain.asks))
        assert app.brain.answer_aloud(card, said)["state"] == state
        if allow is None:                                      # one more try, and then he takes it as something else
            assert app.brain.answer_aloud(card, "Pictures?")["state"] == "told"
        assert (await asking)["allow"] is bool(allow)
        assert app.brain.answer_aloud(card, "yes")["state"] == "gone"
    run(go)


@pytest.mark.parametrize("reason,cards", [("This command requires approval", 0), ("Path is outside allowed working directories", 0),
                                          ("Something Claude Code is really worried about", 1)])
def test_claude_codes_standard_note_is_no_reason_to_ask(app, run, monkeypatch, reason, cards):
    asked = []

    async def no(*a, **k):
        asked.append(k)
        return {"allow": False}
    monkeypatch.setattr(app.brain, "ask_user", no)
    ctx = types.SimpleNamespace(suggestions=[], decision_reason=reason)
    run(lambda: app.brain._can_use(Chat("c"), "PowerShell", {"command": "Get-Date"}, ctx))
    assert len(asked) == cards


def test_answering_his_questions_out_loud(app, run):
    questions = [{"question": "Which?", "options": [{"label": "Red one"}, {"label": "Blue one"}]}, {"question": "Sure?", "options": []}]

    async def go():
        asking = asyncio.create_task(app.brain.ask_user("c", "question", questions=questions))
        await asyncio.sleep(0)
        card = next(iter(app.brain.asks))
        assert app.brain.answer_aloud(card, "The blue one please.") == {"state": "next", "question": questions[1]}
        assert app.brain.answer_aloud(card, "Only on Mondays")["state"] == "yes"
        assert (await asking)["answers"] == {"Which?": "Blue one", "Sure?": "Only on Mondays"}
    run(go)


def test_words_said_during_a_task_reach_him_after_the_next_step(app, run):
    chat = app.brain.chats["c"] = Chat("c")

    async def go():
        assert await app.brain._pass_on(chat) == {}
        chat.queue.append({"text": "use the blue one", "images": [], "spoken": True, "also": [], "cut": False})
        told = (await app.brain._pass_on(chat))["hookSpecificOutput"]
        assert "use the blue one" in told["additionalContext"] and told["hookEventName"] == "PostToolUse"
        assert chat.aloud and not chat.queue and await app.brain._pass_on(chat) == {}
    run(go)


def test_a_free_call_needs_no_card(app, run, monkeypatch):
    ctx = types.SimpleNamespace(suggestions=[], decision_reason=None)
    monkeypatch.setattr(app.brain, "ask_user", lambda *a, **k: asyncio.sleep(0, {"allow": False}))

    async def go():
        ask = lambda: app.brain._can_use(Chat("c"), tools.PREFIX + "call_phone", {"message": "hi"}, ctx)
        assert (await ask()).behavior == "deny"                # through Twilio it costs money, so it asked
        app.ring.phones.add(object())
        allowed = await ask()
        assert allowed.behavior == "allow" and allowed.updated_input["free"] is True
    run(go)


# -- business
def test_business_page(app):
    c = TestClient(create(app), base_url="http://127.0.0.1:8427", client=("127.0.0.1", 5000))
    assert c.post("/api/business/setup", json={"name": "Lawns", "about": "mowing"}).is_success
    assert c.post("/api/business/customers", json={"name": "Sam", "stage": "lead"}).is_success
    assert c.post("/api/business/money", json={"kind": "in", "amount": 40, "what": "mowing"}).is_success
    assert c.post("/api/business/money", json={"kind": "out", "amount": 12.5, "what": "fuel"}).is_success
    assert c.post("/api/business/drafts", json={"title": "Hi", "text": "Hello Sam", "kind": "email"}).is_success
    for bad in ({"kind": "in", "amount": -5, "what": "x"}, {"kind": "in", "amount": "lots", "what": "x"},
                {"kind": "in", "amount": 1e12, "what": "x"}, {"kind": "gift", "amount": 5, "what": "x"}):
        assert c.post("/api/business/money", json=bad).status_code == 400, bad
    assert c.post("/api/business/customers", json={"name": ""}).status_code == 400
    data = c.get("/api/business").json()
    assert data["customers"][0]["name"] == "Sam" and len(data["money"]) == 2 and len(data["drafts"]) == 1
    assert "27.5" in str(data["totals"]) and app.store.settings()["business"]
    left = c.delete(f"/api/business/customers/{data['customers'][0]['id']}").json()
    assert left["customers"] == []


def test_business_tools_only_take_notes(app, monkeypatch, run):
    found = handlers(app, monkeypatch)
    draft = {"title": "Invoice", "text": "40", "kind": "invoice"}
    assert "not been sent" in words(run(lambda: found["save_draft"].handler(draft)))
    assert run(lambda: found["log_money"].handler({"kind": "in", "amount": 0, "what": ""})).get("is_error")


# -- his voice
def test_he_talks_sentence_by_sentence():
    from maximus.voice import pieces
    assert pieces("Done. It cost 3.50 today!\n\nWant more?") == ["Done.", "It cost 3.50 today! Want more?"]
    assert pieces("...") == [] and pieces("") == []
    long = pieces("One sentence here. " * 60)
    assert max(map(len, long)) < 240 and " ".join(long).count("sentence") == 60


def test_without_his_voice_the_page_is_told(app):
    c = TestClient(create(app), base_url="http://127.0.0.1:8427", client=("127.0.0.1", 5000))
    assert c.get("/api/state").json()["voice_ready"] is False
    assert c.post("/api/speech", json={"text": "hi"}).status_code == 404


def test_no_name_is_used_twice_in_the_page():
    """A clash stops the whole page from loading, and nothing else here would notice."""
    import re
    from maximus.server import WEB
    for file in WEB.glob("*.js"):
        names = re.findall(r"^(?:export )?(?:async )?(?:function|const|let|class) (\w+)", file.read_text("utf-8"), re.M)
        assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]


def test_he_really_ends_even_when_a_helper_is_stuck():
    import subprocess
    import sys
    from pathlib import Path
    code = ("import threading, concurrent.futures as c, maximus.__main__ as m\n"
            "def main():\n    c.ThreadPoolExecutor(1).submit(threading.Event().wait)\n    print('closed')\n    return 0\n"
            "m.main = main; m.run()")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30, cwd=Path(__file__).parent.parent)
    assert done.returncode == 0 and "closed" in done.stdout
