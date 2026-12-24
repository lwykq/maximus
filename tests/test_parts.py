import datetime as dt
import json
import sys
import time

import httpx2
import numpy as np
import pytest

from maximus import eye, grok, phone, pc, tools
from maximus.brain import UNATTENDED, patch_lines
from maximus.scheduler import is_due


def handlers(app, monkeypatch, hands=False):
    """The tools Claude gets, by name."""
    found = {}
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: found.update({t.name: t for t in tools}))
    tools.build(app, "chat", hands)
    return found


# -- routines and reminders
def routine(**kw):
    return {"enabled": 1, "days": "", "at": "08:00", "last_run": 0, **kw}


def test_routine_times():
    monday = dt.datetime(2026, 1, 5, 8, 1)
    assert is_due(routine(), monday)
    assert is_due(routine(), monday.replace(hour=9, minute=55))  # computer was off at 8
    assert not is_due(routine(), monday.replace(hour=10, minute=1))
    assert not is_due(routine(), monday.replace(hour=7, minute=59))
    assert not is_due(routine(days="tue"), monday) and is_due(routine(days="mon,tue"), monday)
    assert not is_due(routine(enabled=0), monday)
    assert not is_due(routine(last_run=monday.timestamp()), monday)


def test_new_routine_waits_for_next_time(app):
    now = dt.datetime.now()
    app.scheduler.add("x", "y", now.strftime("%H:%M"), [])
    assert not is_due(app.store.one("SELECT * FROM routines"), now)


@pytest.mark.parametrize("args", [("a", "b", "25:00", []), ("a", "b", "08:00", ["noday"]), ("", "b", "08:00", [])])
def test_bad_routines(app, args):
    with pytest.raises(ValueError):
        app.scheduler.add(*args)


def test_reminder_fires_once(app, run):
    async def go():
        q = app.bus.subscribe()
        app.store.run("INSERT INTO reminders(text,due) VALUES(?,?)", "stretch", time.time() - 1)
        app.scheduler.tick()
        app.scheduler.tick()
        return [e for e in iter(lambda: q.get_nowait() if not q.empty() else None, None) if e["type"] == "notify"]
    assert [e["text"] for e in run(go)] == ["stretch"]


def test_nothing_risky_runs_while_away():
    assert not {"Bash", "PowerShell", "Write", "Edit", "WebFetch"} & set(UNATTENDED)


# -- widgets
def test_widget_versions_and_undo(app):
    w = app.widgets
    w.save("My Clock!", "<b>1</b>")
    w.save("My Clock!", "<b>2</b>", internet=True)
    assert w.get("my-clock")["version"] == 2
    assert "connect-src https:" in w.page("my-clock", "#D97757")[1]
    assert w.undo("my-clock")["html"] == "<b>1</b>"
    page, policy = w.page("my-clock", "#D97757")
    assert "<b>1</b>" in page and "connect-src 'none'" in policy and "sandbox allow-scripts;" in policy
    assert w.undo("my-clock") is None and w.list() == []


def test_widget_state_cannot_break_out(app):
    app.widgets.save("t", "x")
    app.widgets.save_state("t", {"a": "</script><script>alert(1)</script>"})
    assert "</script><script>alert" not in app.widgets.page("t", "#D97757")[0]


# -- the tools Claude can use
def test_restyling_cannot_turn_on_permissions(app, monkeypatch, run):
    style = handlers(app, monkeypatch)["style_overlay"]
    run(lambda: style.handler({"accent": "#112233", "hands": True, "mode": "acceptEdits", "phone_number": "+15550001111"}))
    s = app.store.settings()
    assert s["accent"] == "#112233" and s["hands"] is False and s["mode"] == "smart" and s["phone_number"] == ""


def test_risky_tools_always_ask():
    assert not {"open_thing", "read_clipboard", "write_clipboard", "add_widget", "add_routine", "call_phone", "ask_computer",
                *tools.HANDS} & set(tools.SAFE)


def test_closed_eye_stays_closed(app, monkeypatch, run):
    app.change_settings({"eye": "off"})
    monkeypatch.setattr(app.eye, "snapshot", lambda *a: pytest.fail("looked anyway"))
    assert run(lambda: handlers(app, monkeypatch)["look_at_screen"].handler({}))["is_error"]
    with pytest.raises(ValueError):
        run(lambda: app.live.start("coach"))


@pytest.mark.skipif(not pc.WINDOWS, reason="Hands is Windows only")
def test_hands_refuses_online_games_and_when_off(app, monkeypatch, run):
    monkeypatch.setattr(pc, "click", lambda *a: pytest.fail("clicked anyway"))
    monkeypatch.setattr(pc, "foreground", lambda: (1, "Fortnite", "FortniteClient-Win64-Shipping.exe"))
    app.eye.last_view = (0, 0, 1.0)
    click = handlers(app, monkeypatch, hands=True)["click"]
    assert run(lambda: click.handler({"x": 1, "y": 1}))["is_error"]
    app.change_settings({"hands": True})
    assert "anti-cheat" in run(lambda: click.handler({"x": 1, "y": 1}))["content"][0]["text"]


# -- the eye
def test_positions_map_back_to_the_real_screen():
    e = eye.Eye()
    e.last_view = (-1080, -708, 2.0)
    assert e.to_screen(100, 50) == (-880, -608)


def test_change_and_filmstrip():
    e = eye.Eye()
    still = eye.Frame(np.zeros((720, 1280, 3), np.uint8))
    moved = np.zeros((720, 1280, 3), np.uint8)
    moved[0:160, 0:160] = 255
    assert eye.difference(still, still) == 0 and eye.difference(still, eye.Frame(moved)) > 5
    e.push(still)
    assert e.filmstrip().shape == (540, 1280, 3)
    assert e.wait_change(still, 5, 0.05) is None


# -- Grok and phone calls, against a pretend server
class Fake:
    def __init__(self, monkeypatch, module, respond):
        self.seen = []

        def handle(request):
            request.read()
            self.seen.append(request)
            return respond(request)
        real = httpx2.AsyncClient
        monkeypatch.setattr(module.httpx, "AsyncClient", lambda **kw: real(transport=httpx2.MockTransport(handle)))


def test_grok_streams_and_sends_the_picture(app, run, monkeypatch):
    lines = [{"type": "response.output_text.delta", "delta": "Ave"}, {"type": "response.output_text.delta", "delta": "!"},
             {"type": "response.completed", "response": {"usage": {"input_tokens": 5, "output_tokens": 2}}}]
    fake = Fake(monkeypatch, grok, lambda r: httpx2.Response(200, text="".join(f"data: {json.dumps(x)}\n\n" for x in lines)))
    monkeypatch.setattr(app.vault, "get", lambda name: "key")
    chat = app.store.new_chat("t")
    words, usage = run(lambda: grok.reply(app, chat, "hi", ["QUJD"]))
    body = json.loads(fake.seen[0].content)
    assert words == "Ave!" and usage["output_tokens"] == 2 and body["store"] is False
    assert body["input"][-1]["content"][0]["image_url"] == "data:image/jpeg;base64,QUJD"


def test_grok_bad_key_is_explained(app, run, monkeypatch):
    Fake(monkeypatch, grok, lambda r: httpx2.Response(401, text="{}"))
    monkeypatch.setattr(app.vault, "get", lambda name: "key")
    with pytest.raises(ValueError, match="didn't accept that key"):
        run(lambda: grok.reply(app, app.store.new_chat("t"), "hi", []))


def test_phone_only_rings_the_saved_number(app, run, monkeypatch):
    fake = Fake(monkeypatch, phone, lambda r: httpx2.Response(201, json={"sid": "CA1"}))
    with pytest.raises(ValueError):
        run(lambda: app.phone.call("hi"))
    monkeypatch.setattr(app.vault, "have", lambda: dict.fromkeys(("grok_key", "twilio_sid", "twilio_token"), True))
    monkeypatch.setattr(app.vault, "get", lambda name: "AC" + "a" * 32)
    app.change_settings({"phone_number": "+15557654321", "twilio_from": "+15551234567"})
    run(lambda: app.phone.call("Dinner </Say><Dial>+19005550000</Dial>"))
    sent = dict(httpx2.QueryParams(fake.seen[0].content.decode()))
    assert sent["To"] == "+15557654321" and "<Dial>" not in sent["Twiml"]
    for _ in range(phone.CALLS_PER_DAY - 1):
        run(lambda: app.phone.call("hi"))
    with pytest.raises(ValueError, match="calls in one day"):
        run(lambda: app.phone.call("hi"))


@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows key store")
def test_keys_are_encrypted_on_disk(app):
    app.vault.put("grok_key", "xai-abc123")
    assert app.vault.get("grok_key") == "xai-abc123"
    assert "xai-abc123" not in str(app.store.get_kv("secret_grok_key"))
    app.vault.put("grok_key", "")
    assert app.vault.have()["grok_key"] is False


# -- chats
def test_messages_survive_and_search(app):
    chat = app.store.new_chat("Dinner ideas")
    app.store.add_message(chat, "user", [{"type": "text", "text": "pizza?"}])
    assert app.store.messages(chat)[0]["blocks"][0]["text"] == "pizza?"
    assert [c["id"] for c in app.store.chats("pizza")] == [chat] and app.store.chats("100%_") == []


def test_edit_becomes_a_diff():
    assert patch_lines({"structuredPatch": [{"lines": ["-a", "+b"]}]}) == ["-a", "+b"]
    assert patch_lines({"type": "create", "content": "x\ny"}) == ["+x", "+y"]


def test_pictures(app):
    good = eye.b64(eye.jpeg(np.zeros((3000, 4000, 3), np.uint8)))
    assert app.clean_image("data:image/jpeg;base64," + good)
    for bad in ("", "nope", "data:image/png;base64,AAAA"):
        with pytest.raises(ValueError):
            app.clean_image(bad)
