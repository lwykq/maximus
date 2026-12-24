"""Free calls to the user's iPhone, through the Maximus app instead of a phone company.

The app keeps one line open to this computer over the home network (or Tailscale). It rings like a normal call, turns
speech into text on the phone and reads out what comes back, so this computer only ever gets words, never sound. Only a
paired phone gets a line, and a locked phone can hear a message but can't give orders.
"""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import html
import re
import time
import uuid
from typing import TYPE_CHECKING, Any, Awaitable, Callable

from .calls import SPOKEN, describe, spoken
from .voice import pieces

if TYPE_CHECKING:
    from .app import App

RING_SECONDS = 35
STILL_WORKING = 20
LONGEST = 60 * 60
BYE = re.compile(r"(ok(ay)?,? |thanks,? |thank you,? )?(good ?)?bye( bye)?( maximus| claude)?[.!]?|hang up[.!]?", re.I)
UNLOCK = "Your phone is locked. Unlock it, then tell me again."


def aloud(text: str) -> str:
    return html.unescape(spoken(text))


@dataclasses.dataclass(eq=False)
class Handset:
    """One iPhone with the app connected."""
    device: dict
    send: Callable[[dict], Awaitable[None]]
    talking: bool = False
    began: float = 0.0
    unlocked: bool = False
    chat: str = ""
    message: str = ""                     # what he rang to say
    quiet: int = 0
    ask: dict | None = None               # the card he is reading out, answered with the keypad
    question: int = 0
    answers: dict[str, str] = dataclasses.field(default_factory=dict)
    task: asyncio.Task | None = None
    mouth: asyncio.Lock = dataclasses.field(default_factory=asyncio.Lock)


class Ring:
    def __init__(self, app: "App"):
        self.app = app
        self.phones: set[Handset] = set()
        self._ringing: dict[str, asyncio.Future] = {}

    # -- lines --------------------------------------------------------------------------------
    def connected(self) -> bool:
        return bool(self.phones)

    def has(self, device: dict | None) -> bool:
        return bool(device) and any(p.device["id"] == device["id"] for p in self.phones)

    def ever(self) -> bool:
        """The app has been set up for calls at some point, so promising a later call makes sense."""
        return self.connected() or bool(self.app.store.get_kv("ring_used"))

    async def serve(self, device: dict, receive: Callable[[], Awaitable[dict]], send: Callable[[dict], Awaitable[None]]) -> None:
        """Look after one phone until it goes away."""
        for old in [p for p in self.phones if p.device["id"] == device["id"]]:
            self._over(old)
            self.phones.discard(old)      # the same phone came back on a new line
        phone = Handset(device, send)
        self.phones.add(phone)
        self.app.store.put_kv("ring_used", True)
        self.app.bus.publish("changed", what="calls")
        try:
            while True:
                message = await receive()
                if not self.app.store.one("SELECT id FROM devices WHERE id=?", device["id"]):
                    return                # it was removed under Devices while the line was open
                if isinstance(message, dict):
                    await self._handle(phone, message)
        finally:
            self._over(phone)
            self.phones.discard(phone)
            self.app.bus.publish("changed", what="calls")

    # -- him calling the user --------------------------------------------------------------------
    async def call(self, message: str) -> str:
        if not message.strip():
            raise ValueError("There is nothing to say")
        phones = [p for p in self.phones if not p.talking]
        if not phones:
            raise ValueError("The user is already on a call with you" if self.phones else
                             "Their phone isn't connected for calls. They can open the Maximus app on it and switch on "
                             "free calls.")
        ring_id = uuid.uuid4().hex[:12]
        picked = self._ringing[ring_id] = asyncio.get_running_loop().create_future()
        try:
            await asyncio.gather(*(p.send({"type": "ring", "id": ring_id}) for p in phones), return_exceptions=True)
            phone = await asyncio.wait_for(picked, RING_SECONDS)
        except asyncio.TimeoutError:
            phone = None
        finally:
            self._ringing.pop(ring_id, None)
            await asyncio.gather(*(p.send({"type": "stop_ring", "id": ring_id}) for p in phones if not p.talking),
                                 return_exceptions=True)
        if phone is None:
            return "It rang, but nobody picked up."
        phone.message = message
        await self._say(phone, message)
        return "They picked up and heard your message. If they answer, their words come in as a new chat."

    # -- during a call ----------------------------------------------------------------------------
    async def _handle(self, phone: Handset, message: dict) -> None:
        kind = message.get("type")
        phone.unlocked = bool(message.get("unlocked", phone.unlocked))
        if kind == "ping":
            await phone.send({"type": "pong"})
        elif kind in ("answer", "decline"):
            waiting = self._ringing.get(str(message.get("id")))
            if waiting and not waiting.done():
                if kind == "answer":
                    self._begin(phone)
                waiting.set_result(phone if kind == "answer" else None)
            elif kind == "answer":        # another phone was faster, or he had already given up
                await phone.send({"type": "bye"})
        elif kind == "call" and not phone.talking:
            self._begin(phone)
            await self._say(phone, "Ave! What can I do for you?" if phone.unlocked else UNLOCK)
        elif not phone.talking:
            return
        elif kind == "hang":
            self._over(phone)
        elif kind == "key":
            await self._key(phone, str(message.get("digit") or ""))
        elif kind == "heard":
            await self._heard(phone, str(message.get("text") or "").strip()[:4000])
        elif kind == "quiet":
            phone.quiet += 1
            if phone.quiet >= 3:
                await self._bye(phone)
            elif not (phone.task and not phone.task.done()):
                await self._say(phone, "Are you still there?")

    def _begin(self, phone: Handset) -> None:
        phone.talking, phone.began, phone.chat, phone.quiet = True, time.time(), "", 0
        phone.message = ""
        phone.ask, phone.task = None, None

    def _over(self, phone: Handset) -> None:
        """The call has ended. Work that is under way carries on and stays in the chat."""
        phone.talking, phone.ask = False, None
        if phone.task:
            phone.task.cancel()
            phone.task = None

    async def _say(self, phone: Handset, text: str, listen: bool = True) -> None:
        """Send his own voice along where it's installed. The phone uses one of its own otherwise."""
        words, own, call = aloud(text) or "Done.", self.app.voice.available(), phone.began
        parts = (pieces(words) if own else []) or [words]
        async with phone.mouth:
            for i, part in enumerate(parts):
                message = {"type": "say", "text": part, "listen": listen and i == len(parts) - 1}
                if own:
                    message["audio"] = base64.b64encode(await self.app.voice.wav(part)).decode()
                if not phone.talking or phone.began != call:
                    return
                await phone.send(message)

    async def _bye(self, phone: Handset) -> None:
        if phone.task:
            phone.task.cancel()
        await self._say(phone, "Goodbye.", listen=False)
        self._over(phone)
        await phone.send({"type": "bye"})

    async def _heard(self, phone: Handset, words: str) -> None:
        if not words:
            return
        phone.quiet = 0
        if BYE.fullmatch(words) or time.time() - phone.began > LONGEST:
            return await self._bye(phone)
        if not phone.unlocked:
            return await self._say(phone, UNLOCK)
        if phone.ask:
            return await self._read_out(phone)
        if not phone.chat or not self.app.store.chat(phone.chat):
            phone.chat = self.app.store.new_chat(f"Call: {words[:50]}")
        if not phone.task or phone.task.done():
            phone.task = asyncio.create_task(self._follow(phone, self.app.bus.subscribe()))
        rang = f' You had just rung them to say: "{phone.message}"' if phone.message else ""
        phone.message = ""
        self.app.brain.carry(phone.chat, SPOKEN + rang)
        self.app.brain.send(phone.chat, words, spoken=True)

    async def _follow(self, phone: Handset, queue: asyncio.Queue) -> None:
        """Read his answer out when it's there, and say so now and then when it takes a while."""
        said: list[str] = []
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), STILL_WORKING)
                except asyncio.TimeoutError:
                    if not phone.ask:
                        await self._say(phone, "Still working on it.", listen=False)
                    continue
                if ev["type"] == "ask" and ev["ask"]["chat"] == phone.chat:
                    phone.ask, phone.question, phone.answers = ev["ask"], 0, {}
                    await self._read_out(phone)
                elif ev["type"] == "ask_done" and phone.ask and ev["id"] == phone.ask["id"]:
                    phone.ask = None      # answered here, on the card, or at the computer
                elif ev.get("chat") != phone.chat:
                    continue
                elif ev["type"] == "aside":
                    await self._say(phone, ev["text"])
                elif ev["type"] == "text":
                    said.append(ev["text"])
                elif ev["type"] == "turn_end":
                    await self._say(phone, ev.get("error") or (said[-1] if said else "Done."))
                    return
        finally:
            self.app.bus.unsubscribe(queue)

    # -- cards, answered on the keypad so a misheard word can never approve anything ----------------
    async def _read_out(self, phone: Handset) -> None:
        ask: Any = phone.ask
        if ask["kind"] == "question":
            q = ask["questions"][phone.question]
            words = q["question"] + " " + " ".join(f"Press {i} for {o['label']}." for i, o in enumerate(q["options"][:9], 1))
        else:
            words = describe(ask)
        await self._say(phone, words, listen=False)

    async def _key(self, phone: Handset, digit: str) -> None:
        ask = phone.ask
        if not ask:
            return
        if not phone.unlocked:
            return await self._say(phone, UNLOCK, listen=False)
        if ask["kind"] != "question":
            if digit in ("1", "2"):
                self.app.brain.answer(ask["id"], {"allow": digit == "1"})
            return
        q = ask["questions"][phone.question]
        if not digit.isdigit() or not 0 < int(digit) <= len(q["options"]):
            return await self._read_out(phone)
        phone.answers[q["question"]] = q["options"][int(digit) - 1]["label"]
        phone.question += 1
        if phone.question < len(ask["questions"]):
            return await self._read_out(phone)
        self.app.brain.answer(ask["id"], {"allow": True, "answers": dict(phone.answers)})
