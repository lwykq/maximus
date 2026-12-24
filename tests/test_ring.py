"""Free calls through the iPhone app. A small pretend phone takes the app's place."""
import asyncio

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from maximus import ring
from maximus.brain import Brain
from maximus.server import create
from test_guard import LAN

LINE = LAN.replace("http", "ws") + "/ws/call"


class PretendPhone:
    def __init__(self, app, name="iPhone"):
        self.app, self.got, self.out = app, [], asyncio.Queue()
        self.id = app.store.run("INSERT INTO devices(name,kind,token_hash,created,seen) VALUES(?,?,?,1,1)", name, "phone", name)
        self.task = None

    async def __aenter__(self):
        async def send(message):
            self.got.append(message)
        self.task = asyncio.create_task(self.app.ring.serve({"id": self.id, "kind": "phone"}, self.out.get, send))
        await asyncio.sleep(0.02)
        return self

    async def __aexit__(self, *_):
        self.task.cancel()
        await asyncio.gather(self.task, return_exceptions=True)

    async def do(self, type_, **data):
        await self.out.put({"type": type_, "unlocked": True, **data})
        await asyncio.sleep(0.05)

    def said(self):
        return [m["text"] for m in self.got if m["type"] == "say"]


@pytest.fixture
def brain(app, monkeypatch):
    """Claude's part is played by the test."""
    sent = []
    monkeypatch.setattr(Brain, "send", lambda self, chat, text, **k: sent.append((chat, text)) or chat)
    return sent


def test_he_rings_and_you_talk(app, run, brain):
    async def go():
        async with PretendPhone(app) as phone:
            calling = asyncio.create_task(app.call_user("Your download is done"))
            await asyncio.sleep(0.05)
            assert [m["type"] for m in phone.got] == ["ring"]
            await phone.do("answer", id=phone.got[0]["id"])
            assert "picked up" in await calling and phone.said() == ["Your download is done"]
            await phone.do("heard", text="great, open the folder")
            chat, words = brain[0]
            assert words == "great, open the folder" and "Your download is done" in app.brain.chats[chat].carry
            app.bus.publish("text", chat="another", text="not for the phone")
            app.bus.publish("text", chat=chat, text="**Done**, the folder is open.")
            app.bus.publish("turn_end", chat=chat, error="")
            await asyncio.sleep(0.05)
            assert phone.got[-1] == {"type": "say", "text": "Done, the folder is open.", "listen": True}
            await phone.do("heard", text="Thanks, bye")
            assert phone.got[-1] == {"type": "bye"} and len(brain) == 1
    run(go)


def test_nobody_picks_up(app, run, monkeypatch):
    monkeypatch.setattr(ring, "RING_SECONDS", 0.1)

    async def go():
        async with PretendPhone(app) as phone:
            assert "nobody picked up" in await app.call_user("hello")
            assert [m["type"] for m in phone.got] == ["ring", "stop_ring"]
            await phone.do("answer", id=phone.got[0]["id"])   # too late
            assert phone.got[-1] == {"type": "bye"} and phone.said() == []
    run(go)


def test_declining_stops_it(app, run):
    async def go():
        async with PretendPhone(app) as phone:
            calling = asyncio.create_task(app.call_user("hello"))
            await asyncio.sleep(0.05)
            await phone.do("decline", id=phone.got[0]["id"])
            assert "nobody" in await asyncio.wait_for(calling, 1)
    run(go)


def test_a_locked_phone_cannot_give_orders(app, run, brain):
    async def go():
        async with PretendPhone(app) as phone:
            await phone.do("call", unlocked=False)
            await phone.do("heard", text="delete my files", unlocked=False)
            assert phone.said() == [ring.UNLOCK, ring.UNLOCK] and brain == []
            await phone.do("heard", text="what time is it")
            assert len(brain) == 1
    run(go)


def test_cards_need_a_key_press_not_words(app, run, brain):
    async def go():
        async with PretendPhone(app) as phone:
            await phone.do("call")
            await phone.do("heard", text="clean up my desktop")
            chat = brain[0][0]
            card = asyncio.create_task(app.brain.ask_user(chat, "permission", tool="Bash", input={"command": "del old.txt"}))
            await asyncio.sleep(0.05)
            assert "del old.txt" in phone.said()[-1] and "Press 1" in phone.said()[-1]
            await phone.do("heard", text="yes, allow it")
            await phone.do("key", digit="7")
            await phone.do("key", digit="1", unlocked=False)
            assert not card.done() and len(brain) == 1
            await phone.do("key", digit="1")
            assert (await card)["allow"] is True
            pick = asyncio.create_task(app.brain.ask_user(chat, "question", questions=[
                {"question": "Which colour?", "options": [{"label": "Red"}, {"label": "Blue"}]}]))
            await asyncio.sleep(0.05)
            await phone.do("key", digit="2")
            assert (await pick)["answers"] == {"Which colour?": "Blue"}
    run(go)


def test_silence_ends_the_call(app, run):
    async def go():
        async with PretendPhone(app) as phone:
            await phone.do("call")
            for _ in range(3):
                await phone.do("quiet")
            assert phone.got[-1] == {"type": "bye"}
    run(go)


def test_never_falls_back_to_the_paid_line_when_told_free(app, run, monkeypatch):
    monkeypatch.setattr(app.phone, "ready", lambda: True)
    monkeypatch.setattr(app.phone, "call", lambda *a: pytest.fail("spent money"))
    with pytest.raises(ValueError, match="isn't connected"):
        run(lambda: app.call_user("hello", free=True))


def test_a_removed_phone_loses_its_line(app, run):
    async def go():
        async with PretendPhone(app) as phone:
            app.network.revoke(phone.id)
            await phone.do("call")
            assert phone.got == [] and not app.ring.connected()
    run(go)


def test_only_paired_phones_get_a_line(app):
    phone = TestClient(create(app), base_url=LAN, client=("192.168.1.9", 5000))
    with pytest.raises(WebSocketDisconnect):
        with phone.websocket_connect(LINE) as ws:
            ws.receive_text()
    token = app.network.pair(app.network.new_code()["code"], "iPhone", "phone")
    with phone.websocket_connect(LINE, headers={"Authorization": f"Bearer {token}"}) as ws:
        ws.send_text('{"type": "ping"}')
        assert ws.receive_json() == {"type": "pong"} and app.ring.connected()
        ws.send_text("not json")
        ws.send_text('[1, 2]')
        ws.send_text('{"type": "call", "unlocked": true}')
        assert ws.receive_json()["type"] == "say"
    mac = app.network.pair(app.network.new_code()["code"], "Mac", "computer")
    with pytest.raises(WebSocketDisconnect):
        with phone.websocket_connect(LINE, headers={"Authorization": f"Bearer {mac}"}) as ws:
            ws.receive_text()
