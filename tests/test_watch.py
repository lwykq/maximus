"""He watches the screen the whole time, like a film, and only the last moments go along when you talk to him."""

import threading
import time
import types

import cv2
import numpy as np
import pytest

from maximus import aside, eye, tools

AREA = {"left": 0, "top": 0, "width": 128, "height": 72}


def ball(at, wide=1280, high=720):
    picture = np.full((high, wide, 3), 40, np.uint8)
    cv2.circle(picture, (int(at), high // 2), high // 5, (255, 255, 255), -1)
    return picture


def until(what, seconds=3.0):
    ends = time.monotonic() + seconds
    while not what() and time.monotonic() < ends:
        time.sleep(0.01)
    return what()


@pytest.fixture
def him(monkeypatch):
    """An eye in front of a pretend screen."""
    e = eye.Eye()
    e.screen = types.SimpleNamespace(n=0, broken=False, still=False, hidden=[])

    def grab():
        if e.screen.broken:
            raise OSError("the screen is locked")
        e.screen.n += not e.screen.still
        return ball(100 + e.screen.n * 60 % 1100)
    monkeypatch.setattr(e, "_area", lambda: dict(AREA))
    monkeypatch.setattr(eye.Quick, "on", classmethod(lambda cls, area: types.SimpleNamespace(grab=grab, release=lambda: None)))
    e.hide_overlay = e.screen.hidden.append
    yield e
    e.watch(False)
    e.stop()


def test_he_watches_slowly_all_day_and_fast_when_needed(him):
    him.watch(True)
    assert until(lambda: len(him._frames) >= 4) and him.watching and not him.live
    assert him._frames.maxlen == eye.WATCH_FPS * eye.KEEP_SECONDS     # half a minute, so the memory stays small
    assert him.screen.hidden == [] and him.screen.n < 10     # slowly, and he stays in your own screenshots
    before = len(him._frames)
    him.start(20, 5)
    time.sleep(1)
    assert him.live and len(him._frames) > before + 12 and him.screen.hidden == [True]
    him.stop()
    assert him.watching and not him.live
    n = him.screen.n
    time.sleep(1)
    assert 2 <= him.screen.n - n <= 7 and him.screen.hidden == [True, False]
    him.watch(False)
    assert not him.watching and not him._frames and him.latest() is None


def test_a_turned_screen_is_watched_the_cheap_way(him, monkeypatch):
    area, opened, asked = {"left": 0, "top": 0, "width": 72, "height": 128}, [], []
    monkeypatch.setattr(him, "_area", lambda: dict(area))
    monkeypatch.setattr(eye.Quick, "on", classmethod(lambda cls, a: opened.append(a) or types.SimpleNamespace(grab=lambda: ball(300), release=lambda: opened.append("gone"))))
    monkeypatch.setattr(eye.SCREEN, "ask", lambda a=None: asked.append(a) or ball(100 + len(asked) * 90, 720, 1280))
    him.watch(True)
    assert until(lambda: len(asked) >= 2) and not opened
    him.start(20, 5)
    assert until(lambda: opened == [area])
    n = len(asked)
    time.sleep(0.3)
    assert len(asked) <= n + 1
    him.stop()
    assert until(lambda: len(asked) >= n + 2) and opened == [area, "gone"]
    area.update(width=128, height=72)                         # you went on on the other screen
    assert until(lambda: len(opened) == 3)


def test_without_watching_everything_stops_after_the_game(him):
    him.start(20, 5)
    assert until(lambda: him.latest())
    him.stop()
    assert not him.watching and not him._frames


def test_a_locked_screen_is_only_a_pause(him, monkeypatch):
    him.watch(True)
    assert until(lambda: him.latest())
    him.screen.broken, wait = True, him._stop.wait
    monkeypatch.setattr(him._stop, "wait", lambda t=None: wait(min(t or 0.05, 0.05)))
    time.sleep(0.4)
    n, him.screen.broken = him.screen.n, False
    assert until(lambda: him.screen.n > n + 1) and him.watching and not him.error


def test_a_still_screen_costs_nothing_and_a_game_can_ask_for_quiet(him):
    him.screen.still = True
    him.watch(True)
    time.sleep(1.2)
    assert len(him._frames) == 1
    him.screen.still, him.rest = False, True
    time.sleep(0.4)
    n = him.screen.n
    time.sleep(0.6)
    assert him.screen.n == n
    him.rest = False
    assert until(lambda: him.screen.n > n)


def test_old_moments_are_packed_small(him):
    for i in range(12):
        him.push(eye.Frame(ball(100 + i * 90)))
    frames = list(him._frames)
    assert all(f._image is None and len(f._small) < 60_000 for f in frames[:-1]) and frames[-1]._image is not None
    assert frames[0].image.shape == (720, 1280, 3) and abs(int(frames[0].image[360, 100, 0]) - 255) < 6


@pytest.mark.parametrize("size, small", [((2560, 1440), (1280, 720)), ((1080, 1920), (540, 960)), ((1366, 768), (1366, 768)), ((3841, 2161), (960, 540)), ((640, 480), (640, 480))])
def test_pictures_are_made_smaller_in_whole_steps(size, small):
    assert eye.halved(np.zeros((size[1], size[0], 3), np.uint8)).shape == (small[1], small[0], 3)


def test_the_film_shows_where_something_happened(him):
    now = time.monotonic()
    for i in range(40):                                       # a still screen, and a ball that flew by between 4 and 2 seconds ago
        him.push(eye.Frame(ball(100 + 60 * min(max(i - 24, 0), 8)), now - 10 + i * 0.25))
    film = him.moments(9)
    assert film.shape == (480, 1278, 3)
    places = [int(np.argmax(film[top + 120, left:left + 426, 0] > 200)) for top in (0, 240) for left in (0, 426, 852)]
    assert places == sorted(places) and len(set(places)) >= 4   # most of the pictures are of the flight
    assert him.moments(0.5) is None                           # nothing moved since


def test_no_film_of_a_still_screen_and_one_that_stands_upright(him):
    assert him.moments() is None
    for i in range(3):
        him.push(eye.Frame(ball(300)))
    assert him.moments() is None
    for i in range(6):
        him.push(eye.Frame(ball(100 + i * 100, 720, 1280)))
    film = him.moments()
    assert film.shape[0] == 426 and film.shape[1] % 240 == 0 and film.shape[1] >= 480


def test_it_follows_the_switches(app, monkeypatch):
    seen = []
    monkeypatch.setattr(app.eye, "watch", seen.append)
    app.change_settings({"attach_screen": True})
    app.overlay = types.SimpleNamespace(refresh_capture=lambda: None, to_corner=lambda c: None)
    for change in ({"attach_screen": True}, {"eye": "off"}, {"eye": "ask"}, {"attach_screen": False}, {"model": "opus"}):
        app.change_settings(change)
    app.overlay = None
    assert seen == [False, True, False, True, False]


def test_what_goes_along_when_you_talk(app, run, monkeypatch):
    asked = []

    class Him:
        async def query(self, message):
            asked.append([m async for m in message][0]["message"]["content"])

        async def receive_response(self):
            return
            yield

        async def disconnect(self): pass

    async def ensure(chat, unattended, cwd=""):
        chat.client = Him()
        return chat.client
    monkeypatch.setattr(app.brain, "_ensure", ensure)
    monkeypatch.setattr(app.eye, "snapshot", lambda *a, **k: b"now")
    monkeypatch.setattr(type(app.eye), "watching", property(lambda self: True))
    app.change_settings({"attach_screen": True})

    async def say(text):
        app.brain.send(None, text)
        while app.brain.busy():
            import asyncio
            await asyncio.sleep(0.01)
    run(lambda: say("hi"))
    assert [p["type"] for p in asked[0]] == ["image", "text"]  # nothing moved, so no film
    for i in range(8):
        app.eye.push(eye.Frame(ball(100 + i * 120)))
    run(lambda: say("what was that?"))
    assert [p["type"] for p in asked[1]] == ["image", "image", "text"] and "the second picture shows" in asked[1][-1]["text"]
    app.change_settings({"eye": "off"})
    run(lambda: say("and now?"))
    assert [p["type"] for p in asked[2]] == ["text"]


def test_the_tool_and_the_quick_answers_see_it_too(app, run, monkeypatch):
    made = []
    monkeypatch.setattr(tools, "create_sdk_mcp_server", lambda name, tools: made.extend(tools))
    tools.build(app, "chat", True)
    tool = next(t for t in made if t.name == "what_just_happened")
    assert run(lambda: tool.handler({}))["is_error"] and app.brain.mouth._screen() == []
    monkeypatch.setattr(type(app.eye), "watching", property(lambda self: True))
    assert "Nothing moved" in run(lambda: tool.handler({"seconds": 5}))["content"][0]["text"]
    for i in range(8):
        app.eye.push(eye.Frame(ball(100 + i * 120)))
    assert run(lambda: tool.handler({}))["content"][0]["type"] == "image"
    assert len(app.brain.mouth._screen()) == 1
    app.change_settings({"eye": "off"})
    assert run(lambda: tool.handler({}))["is_error"] and app.brain.mouth._screen() == []
