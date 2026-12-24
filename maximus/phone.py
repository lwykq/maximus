"""Rings the user's own phone and speaks a message, through their Twilio account.

The number comes only from Settings. Claude can choose the words but never who gets called.
"""

from __future__ import annotations

import re
import time
from typing import TYPE_CHECKING

import httpx2 as httpx

from .calls import ask_pin, say

if TYPE_CHECKING:
    from .app import App

NUMBER = re.compile(r"\+[1-9]\d{7,14}")
CALLS_PER_DAY = 10


def script(message: str, talk: str = "") -> str:
    """What he says when they pick up. With `talk` (our public address) they can type their PIN and answer back."""
    words = say(message)
    after = ask_pin("To talk to me, type your PIN, then press the hash key.", talk) if talk else say("Once more.") + words
    return f'<Response><Pause length="1"/>{say("Ave! This is Maximus.")}{words}<Pause length="1"/>{after}</Response>'


class Phone:
    def __init__(self, app: "App"):
        self.app = app

    def ready(self) -> bool:
        have = self.app.vault.have()
        s = self.app.store.settings()
        return bool(have["twilio_sid"] and have["twilio_token"] and NUMBER.fullmatch(s["phone_number"])
                    and NUMBER.fullmatch(s["twilio_from"]))

    async def call(self, message: str) -> str:
        if not self.ready():
            raise ValueError("Phone calls aren't set up yet. The user can add Twilio under Backup & calls.")
        if not message.strip():
            raise ValueError("There is nothing to say")
        recent = [t for t in self.app.store.get_kv("calls") or [] if time.time() - t < 86400]
        if len(recent) >= CALLS_PER_DAY:
            raise ValueError(f"That's {CALLS_PER_DAY} calls in one day, so I'm holding off to protect your bill.")
        sid, token = self.app.vault.get("twilio_sid"), self.app.vault.get("twilio_token")
        if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid):
            raise ValueError("The Twilio Account SID should start with AC and be 34 characters long")
        s = self.app.store.settings()
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json", auth=(sid, token),
                                    data={"To": s["phone_number"], "From": s["twilio_from"], "Twiml": script(message, self.app.calls.url)})
        except httpx.HTTPError as exc:
            raise ValueError("I couldn't reach Twilio. Check your internet connection.") from exc
        if r.status_code >= 300:
            try:
                detail = r.json().get("message", "")
            except ValueError:
                detail = ""
            raise ValueError(f"Twilio didn't place the call: {detail or r.status_code}")
        self.app.store.put_kv("calls", [*recent, time.time()])
        return "Ringing your phone now."
