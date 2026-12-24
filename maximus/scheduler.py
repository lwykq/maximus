"""Reminders that pop up, and routines Maximus runs by himself."""

from __future__ import annotations

import asyncio
import datetime as dt
import time
from typing import TYPE_CHECKING

from . import risk
from .brain import KEPT

if TYPE_CHECKING:
    from .app import App

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CATCH_UP = 2 * 3600  # a routine missed because the computer was off still runs within two hours


def is_due(routine: dict, now: dt.datetime) -> bool:
    if not routine["enabled"]:
        return False
    days = [d for d in (routine["days"] or "").split(",") if d]
    if days and DAYS[now.weekday()] not in days:
        return False
    hour, minute = map(int, routine["at"].split(":"))
    planned = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return 0 <= (now - planned).total_seconds() < CATCH_UP and routine["last_run"] < planned.timestamp()


class Scheduler:
    def __init__(self, app: "App"):
        self.app = app

    def add(self, name: str, prompt: str, at: str, days: list[str]) -> int:
        try:
            at = dt.datetime.strptime(at.strip(), "%H:%M").strftime("%H:%M")
        except ValueError:
            raise ValueError("The time should look like 08:30") from None
        days = [d.strip().lower()[:3] for d in days]
        if any(d not in DAYS for d in days):
            raise ValueError("Days should be mon, tue, wed, thu, fri, sat or sun")
        if not name.strip() or not prompt.strip():
            raise ValueError("A routine needs a name and something to do")
        # Setting up an 08:00 routine at 09:00 should mean tomorrow, not right now.
        rid = self.app.store.run("INSERT INTO routines(name,prompt,at,days,last_run) VALUES(?,?,?,?,?)",
                                 name.strip()[:80], prompt.strip()[:4000], at, ",".join(days), time.time())
        self.app.bus.publish("changed", what="routines")
        return rid

    def run_now(self, rid: int) -> str:
        r = self.app.store.one("SELECT * FROM routines WHERE id=?", rid)
        if not r:
            raise ValueError("That routine no longer exists")
        title = f"{r['name']}, {dt.datetime.now():%d %b}"
        chat = self.app.brain.send(None, r["prompt"], unattended=True, title=title)
        self.app.store.run("UPDATE routines SET last_run=?, chat_id=? WHERE id=?", time.time(), chat, rid)
        self.app.bus.publish("changed", what="routines")
        return chat

    async def _ring(self, text: str, free: bool) -> None:
        try:
            result = await self.app.call_user(f"You asked me to remind you: {text}", free)
            if "nobody" in result:
                self.app.notify("You missed my call", text)
        except ValueError as exc:
            self.app.notify("I couldn't call you", str(exc))

    def tick(self) -> None:
        store = self.app.store
        for r in store.all("SELECT * FROM reminders WHERE fired=0 AND due<=?", time.time()):
            store.run("UPDATE reminders SET fired=1 WHERE id=?", r["id"])
            self.app.notify("Reminder", r["text"])
            if r["call"]:
                asyncio.create_task(self._ring(r["text"], r["call"] == 2))
            self.app.bus.publish("changed", what="reminders")
        now = dt.datetime.now()
        for r in store.all("SELECT * FROM routines WHERE enabled=1"):
            if is_due(r, now):
                chat = self.run_now(r["id"])
                self.app.notify("Routine", f"Running {r['name']}", chat=chat)

    async def loop(self) -> None:
        beat = 0
        while True:
            try:
                self.tick()
                if beat % 20 == 0:
                    await self.app.brain.reap()
                if beat % 28_800 == 0:  # about once a day
                    await asyncio.to_thread(risk.tidy_copies, KEPT)
            except Exception as exc:  # one bad row must not stop every later reminder
                print("scheduler:", exc)
            beat += 1
            await asyncio.sleep(3)
