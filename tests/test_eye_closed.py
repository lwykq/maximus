"""With the Eye closed no picture of the screen reaches Claude, whichever way he tries. Nothing is really clicked."""

import types

import numpy as np
import pytest
from starlette.testclient import TestClient
from test_screens import desk  # noqa: F401

from maximus import eye, geometry, minecraft, pc
from maximus.server import create

pytestmark = pytest.mark.skipif(not pc.WINDOWS, reason="Hands is Windows only")


def pictures(result):
    return [b for b in result["content"] if b["type"] == "image"]


def words(result):
    return " ".join(b["text"] for b in result["content"] if b["type"] == "text")


@pytest.fixture
def closed(desk, run, monkeypatch):  # noqa: F811
    """He has already seen the screen once, so he knows positions. Then the Eye closes and every camera is a trap."""
    him = desk.kit("a")
    assert pictures(run(lambda: him.look_at_screen({"screen": 1})))
    desk.app.change_settings({"eye": "off"})
    ask = eye.SCREEN.ask
    monkeypatch.setattr(eye.SCREEN, "ask", lambda area=None: ask() if area is None else pytest.fail("took a picture"))
    monkeypatch.setattr(eye.Quick, "on", lambda area: pytest.fail("filmed the screen"))
    return types.SimpleNamespace(him=him, app=desk.app, done=desk.done)


@pytest.mark.parametrize("tool,args", [
    ("click", {"x": 1, "y": 1}), ("type_text", {"text": "hi"}), ("press_keys", {"keys": "tab"}), ("scroll", {"x": 1, "y": 1, "amount": 2}),
    ("do_steps", {"steps": [{"do": "click", "x": 1, "y": 1}, {"do": "wait", "seconds": 1.1}]})])
def test_hands_work_without_a_picture(closed, run, tool, args):
    got = run(lambda: getattr(closed.him, tool)(args))
    assert len(closed.done) == 1 and not pictures(got) and "closed the Eye" in words(got)


def test_a_message_halfway_brings_no_picture(closed, run):
    closed.him.chat.queue.append({"text": "no, the other one", "images": [], "spoken": False})
    got = run(lambda: closed.him.click({"x": 1, "y": 1}))
    assert not closed.done and not pictures(got) and "no, the other one" in words(got)


def test_looking_and_zooming(closed, run):
    for args in ({}, {"screen": 0}, {"box": [0, 0, .5, .5]}):
        got = run(lambda: closed.him.look_at_screen(args))
        assert got["is_error"] and not pictures(got)
    assert run(lambda: closed.him.what_just_happened({}))["is_error"]


def test_a_window_and_his_browser_only_give_words(closed, run, monkeypatch):
    async def says(*_):
        return "[1] button Send"
    monkeypatch.setattr(closed.app.hand, "look", says)
    monkeypatch.setattr(closed.app.hand, "picture", lambda chat: pytest.fail("took a picture"))
    monkeypatch.setattr(closed.app.browser, "look", says)
    monkeypatch.setattr(closed.app.browser, "picture", lambda chat: pytest.fail("took a picture"))
    for got in (run(lambda: closed.him.app_look({"window": "Notes", "picture": True})), run(lambda: closed.him.web_look({"picture": True}))):
        assert not pictures(got) and "button Send" in words(got) and "closed the Eye" in words(got)


def test_he_cannot_play_blind(closed, run, monkeypatch):
    monkeypatch.setattr(minecraft, "player", lambda *a: pytest.fail("started playing"))
    monkeypatch.setattr(geometry, "go", lambda *a: pytest.fail("started playing"))
    for got in (run(lambda: closed.him.minecraft({"steps": [{"do": "status"}]})), run(lambda: closed.him.geometry_dash({"level": "1"}))):
        assert got["is_error"] and not pictures(got) and "Eye" in words(got)
    assert not closed.app.sharing                              # and he didn't take the mouse for it either


def test_closing_it_during_a_game_ends_the_game(desk, run, monkeypatch):  # noqa: F811
    him = desk.kit("a")

    def go(level, minutes, memory, wanted):
        assert not wanted()
        desk.app.change_settings({"eye": "off"})
        assert wanted()
        return "Stopped.", np.zeros((90, 160, 3), np.uint8)
    monkeypatch.setattr(geometry, "go", go)
    got = run(lambda: him.geometry_dash({"level": "1"}))
    assert not pictures(got) and "Stopped." in words(got)


def test_what_he_filmed_is_forgotten(desk):  # noqa: F811
    e = desk.app.eye
    for i in range(6):
        e.push(eye.Frame(np.full((90, 160, 3), i * 40, np.uint8)))
    assert e.moments() is not None and e.filmstrip() is not None and e.latest() is not None
    desk.app.change_settings({"eye": "off"})
    assert e.moments() is None and e.filmstrip() is None and e.latest() is None
    desk.app.change_settings({"eye": "ask"})
    assert e.moments() is None and e.latest() is None          # opening it again doesn't bring the old pictures back


def test_the_snapshot_itself_refuses(closed):
    for args in ({}, {"box": [0, 0, .5, .5]}, {"screen": 2}):
        with pytest.raises(ValueError, match="Eye is closed"):
            closed.app.eye.snapshot(**args)
    closed.app.change_settings({"eye": "ask"})
    assert not closed.app.eye.closed


def test_the_screenshot_key_says_why_not(closed):
    page = TestClient(create(closed.app), base_url="http://127.0.0.1:8427")
    got = page.post("/api/snap", json={})
    assert got.status_code == 400 and "Eye is closed" in got.json()["error"]


def test_it_stays_closed_after_a_restart(closed):
    from maximus.app import App
    assert App(closed.app.store).eye.closed


@pytest.mark.parametrize("command,fine", [
    ("Add-Type -A System.Drawing; $g.CopyFromScreen(0,0,0,0,$s)", False), ("python shot.py", False), ("screencapture -x a.png", False),
    ("python -c \"from PIL import ImageGrab; ImageGrab.grab()\"", False), ("move screenshot.png Pictures", True), ("dir", True)])
def test_no_screenshot_by_command(closed, run, tmp_path, monkeypatch, command, fine):
    (tmp_path / "shot.py").write_text("import mss\nmss.mss().shot()")
    chat = closed.him.chat
    monkeypatch.setattr(closed.app.brain, "_cwd", lambda chat: str(tmp_path))
    closed.app.change_settings({"mode": "all"})
    ctx = types.SimpleNamespace(suggestions=[], decision_reason="")
    got = run(lambda: closed.app.brain._can_use(chat, "PowerShell", {"command": command}, ctx))
    assert (got.behavior == "allow") is fine
    closed.app.change_settings({"eye": "ask"})
    assert run(lambda: closed.app.brain._can_use(chat, "PowerShell", {"command": command}, ctx)).behavior == "allow"
