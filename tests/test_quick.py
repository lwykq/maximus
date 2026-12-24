"""What makes him quick: a Claude that waits for you, full speed on Windows, and one fast camera for each screen."""

import asyncio
import subprocess
import sys

import numpy as np
import pytest
from claude_agent_sdk import CLIConnectionError
from fastapi.testclient import TestClient

from maximus import brain, eye, server, speed


@pytest.fixture
def claudes(app, monkeypatch):
    """Pretend Claudes. Each one remembers what it was told."""
    made = []

    class Client:
        def __init__(self, options):
            self.prompt, self.told, self.on, self.dead = options.system_prompt, 0, False, False
            made.append(self)

        async def connect(self):
            await asyncio.sleep(0)
            self.on = True

        async def disconnect(self):
            self.on = False

        async def set_permission_mode(self, mode): ...

        async def query(self, words):
            if self.dead:
                raise CLIConnectionError("it ended")
            self.told += 1

        async def receive_response(self):
            for nothing in ():
                yield nothing
    monkeypatch.setattr(brain, "ClaudeSDKClient", Client)
    monkeypatch.setattr(brain.Brain, "_room", staticmethod(lambda: True))
    app.brain.stand_by = True
    return made


async def said(app, chat_id, text="hi"):
    chat_id = app.brain.send(chat_id, text)
    await app.brain.chats[chat_id].task
    return chat_id


def test_a_new_chat_gets_the_claude_that_was_waiting(app, run, claudes):
    async def go():
        await app.brain.have_spare()
        assert len(claudes) == 1 and claudes[0].on and not app.store.chats()     # a waiting one isn't a chat yet
        chat = await said(app, None)
        assert claudes[0].told == 1 and app.brain.chats[chat].client is claudes[0]
        await app.brain._later                                                # he gets the next one going by himself
        assert app.brain.spare and app.brain.spare.id != chat and claudes[-1] is not claudes[0]
    run(go)


def test_the_waiting_one_is_replaced_when_a_setting_changed(app, run, claudes):
    async def go():
        await app.brain.have_spare()
        await app.brain.have_spare()
        assert len(claudes) == 1
        app.change_settings({"model": "opus" if app.store.get("model") != "opus" else "haiku"})
        await app.brain.have_spare()
        assert len(claudes) == 2 and not claudes[0].on and claudes[1].on
    run(go)


def test_nobody_waits_when_memory_is_short_or_in_a_test_copy(app, run, claudes, monkeypatch):
    async def go():
        app.brain.stand_by = False
        await app.brain.have_spare()
        app.brain.stand_by = True
        monkeypatch.setattr(brain.Brain, "_room", staticmethod(lambda: False))
        await app.brain.have_spare()
        assert not claudes and not app.brain.spare
    run(go)


def test_your_message_still_gets_through_when_the_waiting_one_died(app, run, claudes):
    async def go():
        await app.brain.have_spare()
        claudes[0].dead = True
        chat = await said(app, None)
        assert claudes[0].told == 0 and app.brain.chats[chat].client.told == 1
    run(go)


def test_an_old_chat_wakes_up_once_while_you_type(app, run, claudes):
    chat = app.store.new_chat("old one")

    async def go():
        app.brain.wake_up("no such chat")
        app.brain.wake_up(chat)
        app.brain.wake_up(chat)
        await said(app, chat)
        awake = [c for c in claudes if c.told]
        assert len(awake) == 1 and app.brain.chats[chat].client is awake[0]
        assert "no such chat" not in app.brain.chats
    run(go)


def test_the_page_can_ask_him_to_get_ready(app, monkeypatch):
    asked = []
    monkeypatch.setattr(app.brain, "wake_up", asked.append)
    web = TestClient(server.create(app), base_url="http://127.0.0.1:8427")
    assert web.post("/api/ready", json={"chat": "abc"}).json() == {"ok": True}
    assert asked == ["abc"]


# -- full speed -------------------------------------------------------------------------------------------------------------------
SLOWED = ("import ctypes as c; k = c.WinDLL('kernel32'); k.GetCurrentProcess.restype = c.c_void_p; s = (c.c_uint32 * 3)(1, 0, 0); "
          "k.GetProcessInformation(c.c_void_p(k.GetCurrentProcess()), 4, s, 12); print(s[1], s[2])")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_he_and_everything_he_starts_run_at_full_speed():
    """In a program of its own, because it can't be undone. 1 0 means: decided by us, not slowed down."""
    grandchild = f"import subprocess, sys, time; time.sleep(.3); print(subprocess.run([sys.executable, '-c', {('import time; time.sleep(.3); ' + SLOWED)!r}], capture_output=True, text=True).stdout)"
    code = (f"from maximus import speed; import subprocess, sys; assert speed.family_at_full_speed(); {SLOWED}; "
            f"print(subprocess.run([sys.executable, '-c', {grandchild!r}], capture_output=True, text=True).stdout)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert out.stdout.split() == ["1", "0", "1", "0"], out.stderr


def test_a_program_that_is_gone_is_no_problem():
    assert speed.full_speed(0x7FFFFFF0) is False


# -- the fast camera ----------------------------------------------------------------------------------------------------------------
HOME = {"left": 0, "top": 0, "width": 200, "height": 100}


@pytest.fixture
def camera(monkeypatch):
    class Camera:
        new, gone, broken = None, 0, False

        def grab(self):
            if self.broken:
                raise OSError("the screen changed")
            got, self.new = self.new, None
            return got

        def release(self):
            self.gone += 1
    cam = Camera()
    monkeypatch.setattr(eye.Quick, "_cards", {})
    monkeypatch.setattr(eye.Quick, "_open", staticmethod(lambda area: cam))
    return cam


def test_everyone_who_watches_a_screen_shares_its_camera(camera):
    one, two = eye.Quick.on(HOME), eye.Quick.on(HOME)
    camera.new = np.full((100, 200, 3), 7, np.uint8)
    assert one.grab()[0, 0, 0] == 7 and two.grab()[0, 0, 0] == 7              # neither takes the picture away from the other
    assert one.grab() is None and two.grab() is None
    one.release()
    one.release()
    assert not camera.gone
    two.release()
    assert camera.gone == 1 and not eye.Quick._cards


def test_a_game_window_is_cut_out_and_a_broken_camera_is_replaced(camera, monkeypatch):
    class Screen:
        def ask(self, area=None):
            return [HOME] if area is None else np.full((area["height"], area["width"], 3), 99, np.uint8)
    monkeypatch.setattr(eye, "SCREEN", Screen())
    spot = {"left": 20, "top": 10, "width": 50, "height": 40}
    window = eye.Window(lambda: dict(spot))
    whole = np.zeros((100, 200, 3), np.uint8)
    whole[10:50, 20:70] = 5
    camera.new = whole
    first = window.grab()
    assert first.shape == (40, 50, 3) and (first == 5).all()
    n = window.n
    window.grab()
    assert window.n == n                                                     # nothing new, so it isn't counted
    camera.broken = True
    assert (window.grab() == 99).all() and window.n == n + 1 and camera.gone == 1
    camera.broken, camera.new, spot["left"] = False, whole, 0
    assert window.grab()[0, 0, 0] == 0 and window.grab()[0, 25, 0] == 5       # the window moved
    window.close()
    assert not eye.Quick._cards


# -- waiting no longer than needed ------------------------------------------------------------------------------------------------
class Shows:
    """A screen that changes at the given moments."""
    def __init__(self, *changes):
        self.changes = changes
        self.began = __import__("time").monotonic()

    def ask(self, area=None):
        if area is None:
            return [HOME]
        n = sum(__import__("time").monotonic() - self.began > c for c in self.changes)
        return np.full((100, 200, 3), 20 + 40 * n, np.uint8)


@pytest.mark.parametrize("changes, low, high", [((0.2,), 0.3, 0.9), ((0.2, 0.35, 0.5), 0.6, 1.2), ((), 1.3, 1.8)])
def test_a_wait_ends_when_the_screen_is_ready(monkeypatch, changes, low, high):
    him = eye.Eye()
    monkeypatch.setattr(him, "monitors", lambda: [HOME])
    monkeypatch.setattr(him, "_which", lambda mons, screen: 0)
    monkeypatch.setattr(eye, "SCREEN", Shows(*changes))
    assert low <= him.calm(1.4, still=0.2) <= high


def test_a_wait_ends_at_once_when_you_take_over(monkeypatch):
    him = eye.Eye()
    monkeypatch.setattr(him, "monitors", lambda: [HOME])
    monkeypatch.setattr(him, "_which", lambda mons, screen: 0)
    monkeypatch.setattr(eye, "SCREEN", Shows())
    assert him.calm(5, stop=lambda: True) < 0.3


def test_a_game_window_that_is_a_pixel_too_big_still_uses_the_fast_camera(camera, monkeypatch):
    class Screen:
        def ask(self, area=None):
            assert area is None, "took the slow way"
            return [HOME]
    monkeypatch.setattr(eye, "SCREEN", Screen())
    camera.new = np.full((100, 200, 3), 9, np.uint8)
    window = eye.Window(lambda: {"left": -1, "top": 0, "width": 202, "height": 102})
    got = window.grab()
    assert got.shape == (102, 202, 3) and not got[:, 0].any() and not got[100:].any() and (got[:100, 1:201] == 9).all()
    window.close()


def test_every_claude_can_take_a_big_photo(app):
    from maximus.claude import friendly_error, options, quick
    assert options().max_buffer_size >= 32 * 1024 * 1024 and quick("haiku", "x").max_buffer_size == options().max_buffer_size
    assert "JSON" not in friendly_error("Failed to decode JSON: JSON message exceeded maximum buffer size of 1048576 bytes...")
