"""Ties the parts together. One App exists per running Maximus."""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import time
from typing import TYPE_CHECKING, Any, Callable

import cv2
import numpy as np

from . import eye as eyes
from . import pc
from .brain import Brain
from .bus import Bus
from .browser import Browser
from .business import Business
from .calls import Calls
from .claude import OVER, cost, use_key
from .ears import Ears
from .hand import Hand
from .hearing import Hearing
from .judge import Judge
from .live import Live
from .models import Models
from .network import Network
from .phone import Phone
from .ring import Ring
from .scheduler import Scheduler
from .senate import Senate
from .store import DATA, Store
from .vault import Vault
from .voice import Voice
from .widgets import Widgets

if TYPE_CHECKING:
    from .overlay import Overlay


class App:
    def __init__(self, store: Store | None = None):
        self.store = store or Store()
        self.bus = Bus()
        self.eye = eyes.Eye()
        self.eye.monitor = self.store.get("monitor")
        self.eye.closed = self.store.get("eye") == "off"
        self.widgets = Widgets(self.store)
        self.brain = Brain(self)
        self.live = Live(self)
        self.senate = Senate(self)
        self.scheduler = Scheduler(self)
        self.network = Network(self)
        self.vault = Vault(self.store)
        use_key(self.vault.get("claude_key"))
        self.phone = Phone(self)
        self.calls = Calls(self)
        self.ring = Ring(self)
        self.voice = Voice()
        self.business = Business(self.store)
        self.hearing = Hearing()
        self.models = Models()
        self.ears = Ears(self)
        self.hand = Hand()
        self.judge = Judge(self)
        self.minecraft: Any = None                            # set once he has played
        self.browser = Browser(DATA / "browser")
        self.overlay: "Overlay | None" = None
        self.port = 0
        self._reports: dict[str, asyncio.Future] = {}
        self.control = ""  # the chat that is using the mouse and keyboard right now
        self.sharing: dict[str, int] = {}  # every task that uses them, and the window it was in
        self.last_hand = ("", 0.0)  # who moved them last, and when
        self.turns = asyncio.Lock()  # one movement at a time
        self.typing_until = 0.0  # the user is writing to him, so his hands wait
        self.images = DATA / "images"
        self.tell_costs()

    # -- settings and status ------------------------------------------------------------
    def change_settings(self, changes: dict[str, Any]) -> dict:
        for key, value in changes.items():
            self.store.set(key, value)
        settings = self.store.settings()
        if "monitor" in changes:
            self.eye.monitor = settings["monitor"]
        if self.overlay:
            if "corner" in changes:
                self.overlay.to_corner(settings["corner"])
            if "hide_from_capture" in changes:
                self.overlay.refresh_capture()
        if "eye" in changes:
            self.eye.closed = settings["eye"] == "off"
            if self.eye.closed:
                self.eye.stop()                               # Live ends too, and the last half minute is forgotten
        if {"eye", "attach_screen"} & set(changes):
            self.watch()
        if "wake_word" in changes and self.overlay:
            (self.ears.start if settings["wake_word"] else self.ears.stop)()
        self.bus.publish("settings", settings=settings)
        return settings

    def watch(self) -> None:
        """With "always watch" on, he sees the screen like a film, all the time. The pictures stay in the PC's memory until you talk to him."""
        self.eye.watch(bool(self.overlay and self.store.get("attach_screen") and self.store.get("eye") != "off"))

    # -- what it costs ------------------------------------------------------------------
    def spend(self, model: str, kind: str, result: Any, client: Any = None) -> None:
        """Every answer costs you money, so every one of them is counted."""
        self.store.add_usage(model, kind, result.usage, cost(client, result))
        self.tell_costs()

    def tell_costs(self) -> None:
        self.bus.publish("costs", sticky=True, today=round(self.store.spent_today(), 4))

    def left_today(self) -> float | None:
        """Dollars until your daily limit, or None if you have none."""
        limit = self.store.get("day_limit")
        return max(0.0, limit - self.store.spent_today()) if limit else None

    def budget(self) -> dict[str, float]:
        """For a new conversation: the engine stops by itself when this much is gone. Raises when nothing is left."""
        left = self.left_today()
        if left is None:
            return {}
        if left < 0.005:
            raise ValueError(OVER)
        return {"max_budget_usd": round(left, 4)}

    def can_call(self) -> bool:
        return self.ring.ever() or self.phone.ready()

    async def call_user(self, message: str, free: bool = False) -> str:
        """Ring the user: through the app on their iPhone if it's there, which costs nothing, else through Twilio."""
        if self.ring.connected() or free or not self.phone.ready():
            return await self.ring.call(message)
        return await self.phone.call(message)

    # -- getting the user's attention ------------------------------------------------------
    def notify(self, title: str, text: str, **extra: Any) -> None:
        self.bus.publish("notify", title=title, text=text, **extra)
        self.attention()

    def attention(self) -> None:
        if self.overlay:
            self.overlay.reveal()

    async def halt(self) -> None:
        """The panic button: stop every chat, Live and Hands at once."""
        for chat in list(self.sharing):
            self.hands_off(chat)
        self.release_control()
        self.change_settings({"hands": False})
        self.senate.stop()
        await self.live.stop()
        await self.brain.stop_all()
        self.bus.publish("halted")

    # -- pictures -----------------------------------------------------------------------------
    @staticmethod
    def clean_image(data: str) -> str:
        """Whatever was pasted becomes a sensibly sized JPEG (base64)."""
        try:
            raw = base64.b64decode(data.split(",", 1)[-1], validate=True)
            image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        except (binascii.Error, cv2.error, ValueError):
            image = None
        if image is None:
            raise ValueError("I couldn't read that picture")
        return eyes.b64(eyes.jpeg(eyes.fit(image, 1568), 85))

    def save_image(self, data: str) -> str:
        raw = base64.b64decode(data)
        name = hashlib.sha256(raw).hexdigest()[:24] + ".jpg"
        self.images.mkdir(parents=True, exist_ok=True)
        (self.images / name).write_bytes(raw)
        return name

    # -- widgets ----------------------------------------------------------------------------------
    async def show_widget(self, slug: str) -> str:
        """Put a widget on screen (or refresh it) and report any script error it hits straight away."""
        if not self.overlay:
            return ""
        waiter = self._reports[slug] = asyncio.get_running_loop().create_future()
        await asyncio.to_thread(self.overlay.show_widget, slug)
        try:
            return await asyncio.wait_for(waiter, 6) if self.widgets.get(slug) else ""
        except asyncio.TimeoutError:
            return ""
        finally:
            self._reports.pop(slug, None)

    def widget_report(self, slug: str, error: str) -> None:
        waiter = self._reports.get(slug)
        if waiter and not waiter.done():
            waiter.set_result(error)

    # -- mouse and keyboard ---------------------------------------------------------------------------
    def what_is_where(self) -> str:
        """With more than one screen: which windows are on which, so he goes to the right one without looking first."""
        mons = self.eye.monitors() if pc.WINDOWS else []
        if len(mons) < 2:
            return ""
        on: list[list[str]] = [[] for _ in mons]
        for hwnd, title, _ in self.hand.windows():
            if spot := pc.middle(hwnd):
                on[self.eye.on(mons, spot)].append(title if len(title) < 45 else title[:42] + "...")
        return "their screens: " + " | ".join(f"{i} ({m['width']}x{m['height']}) has {', '.join(on[i - 1][:5]) or 'nothing open'}"
                                               for i, m in enumerate(mons, 1))

    def take_control(self, chat_id: str) -> None:
        """Only while this lasts does Esc belong to Maximus. Two of his tasks can have the mouse at once and take turns with it."""
        if chat_id in self.sharing:
            return
        self.sharing[chat_id] = 0
        if self.control:
            return
        self.control = chat_id
        pc.let_go.clear()
        self.eye.hide_overlay(True)       # once for the whole job, instead of again for every picture
        if self.overlay:
            self.overlay.esc_key(True)
        self.bus.publish("control", sticky=True, chat=chat_id, esc=bool(self.overlay and self.overlay.esc_works))

    def my_turn(self, chat_id: str) -> None:
        """Right before each movement. If another task had the mouse in between, go back to the window this one was in."""
        pc.let_go.clear()
        chat = self.brain.chats.get(chat_id)
        if chat and chat.let_go:
            raise pc.LetGo
        last, when = self.last_hand
        if last != chat_id and last in self.sharing:
            time.sleep(max(0.0, 0.25 - (time.monotonic() - when)))  # something it just opened may still be coming to the front
            self.sharing[last] = pc.foreground()[0]
            mine = self.sharing.get(chat_id)
            if mine and pc.user32.IsWindow(mine):
                pc.user32.SetForegroundWindow(mine)
                time.sleep(0.12)
        self.last_hand = (chat_id, time.monotonic())

    def hands_off(self, chat_id: str) -> None:
        """Stop mid-word if need be, and refuse anything more until the next thing the user asks for."""
        if chat_id in self.sharing:
            if chat := self.brain.chats.get(chat_id):
                chat.let_go = True
            if len(self.sharing) == 1 or self.last_hand[0] == chat_id:  # another task's typing goes on
                pc.let_go.set()

    def release_control(self, chat_id: str = "") -> None:
        if not self.sharing or (chat_id and chat_id not in self.sharing):
            return
        if chat_id:
            self.sharing.pop(chat_id)
        else:
            self.sharing.clear()
        if self.control in self.sharing:
            return
        self.control = next(iter(self.sharing), "")
        if not self.control:
            self.eye.hide_overlay(False)
            if self.overlay:
                self.overlay.esc_key(False)
        self.bus.publish("control", sticky=True, chat=self.control)

    def esc_pressed(self) -> None:
        """Runs on the hotkey thread, so his hands stop even if everything else is busy."""
        chats = list(self.sharing)
        if not chats:
            return
        for chat in chats:
            self.hands_off(chat)
        pc.let_go.set()

        async def stop() -> None:
            for chat in chats:
                self.release_control(chat)
                self.bus.publish("let_go", chat=chat)
                await self.brain.stop(chat)
        if self.bus.loop:
            asyncio.run_coroutine_threadsafe(stop(), self.bus.loop)

    def with_clear_path(self, fn: Callable, args: tuple, focus: int) -> None:
        """Let input reach the app behind the overlay, then put things back."""
        if self.overlay:
            self.overlay.pass_through(True)
        try:
            if focus:
                if pc.user32.GetForegroundWindow() != focus:  # only wait when the window really has to change
                    pc.user32.SetForegroundWindow(focus)
                    pc.time.sleep(0.12)
            fn(*args)
        finally:
            if self.overlay:
                pc.time.sleep(0.03)
                self.overlay.pass_through(False)
