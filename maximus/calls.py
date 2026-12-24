"""Lets the user ring Maximus and talk to him, and talk back when he rings them.

Twilio has to reach this computer, so a small separate server is shared through a Cloudflare tunnel. It holds nothing but
this phone conversation: the rest of the app is never on the internet. Four locks guard it:
1. every request must carry Twilio's signature, made with the user's own secret token
2. the call must be between the user's phone and their Twilio number; everyone else is turned away
3. caller ID can be faked, so nothing happens until the PIN is typed
4. three wrong PINs lock calls for an hour
"""

from __future__ import annotations

import asyncio
import base64
import dataclasses
import hashlib
import hmac
import re
import shutil
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import parse_qsl, quote
from xml.sax.saxutils import escape

import httpx2 as httpx
import uvicorn

if TYPE_CHECKING:
    from .app import App

VOICE = "Polly.Matthew"
TRIES, LOCK_SECONDS = 3, 3600
LONGEST_CALL = 30 * 60
HOLD = 8  # Twilio gives up on a slow answer after 15 seconds, so check in well before that
SPOKEN = ("The user is talking to you on the phone. Answer in one to three short sentences that sound natural out loud: "
          "no lists, code, links or symbols. Their words come from speech recognition, so expect small mistakes.")
TUNNEL = re.compile(r"https://[-a-z0-9]+\.trycloudflare\.com")


def signature(token: str, url: str, form: dict[str, str]) -> str:
    raw = url + "".join(k + form[k] for k in sorted(form))
    return base64.b64encode(hmac.new(token.encode(), raw.encode(), hashlib.sha1).digest()).decode()


def spoken(text: str, limit: int = 900) -> str:
    """Turn a written answer into words that are fine to read out, safe to put in Twilio's XML."""
    text = re.sub(r"```.*?(```|$)", " I put the code in the chat. ", text, flags=re.S)
    text = re.sub(r"^\s*\|.*$", "", text, flags=re.M)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "a link", text)
    text = re.sub(r"[^\w\s.,:;!?'\"%&()/+$€£°=-]", " ", text.replace("_", " "))
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r" ([.,:;!?])", r"\1", text)
    if len(text) > limit:
        cut = text[:limit]
        text = cut[:max(cut.rfind(". ") + 1, limit // 2)] + " The rest is in the chat."
    return escape(text)


def say(text: str) -> str:
    words = spoken(text)
    return f'<Say voice="{VOICE}">{words}</Say>' if words else ""


def reply(*parts: str) -> str:
    return '<?xml version="1.0" encoding="UTF-8"?><Response>' + "".join(parts) + "</Response>"


def ask_pin(text: str, base: str = "") -> str:
    return (f'<Gather input="dtmf" finishOnKey="#" timeout="12" action="{base}/voice/pin">{say(text)}</Gather>'
            f'{say("I did not hear a PIN. Goodbye.")}<Hangup/>')


def listen(text: str) -> str:
    return (f'<Gather input="speech" speechTimeout="auto" timeout="8" action="/voice/heard">{say(text)}</Gather>'
            '<Redirect>/voice/quiet</Redirect>')


WAIT = "<Redirect>/voice/wait</Redirect>"
BYE = say("Goodbye.") + "<Hangup/>"


def describe(ask: dict) -> str:
    """Say what is really about to happen, using the actual details and not a summary Claude wrote."""
    i, name = ask.get("input") or {}, str(ask.get("tool", "")).replace("mcp__maximus__", "")
    where = f" on {ask['computer']}" if ask.get("computer") else ""
    details = {
        "Bash": f"run the command: {i.get('command')}", "PowerShell": f"run the command: {i.get('command')}",
        "Write": f"write the file {Path(str(i.get('file_path'))).name}",
        "Edit": f"change the file {Path(str(i.get('file_path'))).name}", "Read": f"read the file {i.get('file_path')}",
        "WebFetch": f"open the web page {str(i.get('url')).split('://')[-1]}", "open_thing": f"open {i.get('target')}",
        "ask_computer": f"send this job to {i.get('computer')}: {i.get('job')}",
        "add_widget": f"put a widget called {i.get('name')} on your screen",
        "add_routine": f"add a routine called {i.get('name')} at {i.get('time')}",
        "type_text": f"type: {i.get('text')}", "press_keys": f"press {i.get('keys')}", "click": "click the mouse",
        "read_clipboard": "read your clipboard", "write_clipboard": "replace what is on your clipboard",
    }.get(name, f"use {name.replace('__', ' ')}")
    return f"I need your OK{where} to {details[:300]}. Press 1 to allow it, or 2 to say no."


@dataclasses.dataclass
class Line:
    """One phone call."""
    began: float
    ok: bool = False
    chat: str = ""
    queue: asyncio.Queue | None = None
    said: list[str] = dataclasses.field(default_factory=list)
    quiet: int = 0
    waits: int = 0
    answers: dict[str, str] = dataclasses.field(default_factory=dict)


class Calls:
    def __init__(self, app: "App"):
        self.app = app
        self.url = ""
        self.error = ""
        self.lines: dict[str, Line] = {}
        self._task: asyncio.Task | None = None

    # -- switching it on and off -------------------------------------------------------------------
    @staticmethod
    def connector() -> str | None:
        places = ("C:/Program Files (x86)/cloudflared/cloudflared.exe", "C:/Program Files/cloudflared/cloudflared.exe",
                  Path.home() / "AppData/Local/Microsoft/WinGet/Links/cloudflared.exe",
                  "/opt/homebrew/bin/cloudflared", "/usr/local/bin/cloudflared")
        return shutil.which("cloudflared") or next((str(p) for p in places if Path(p).is_file()), None)

    def state(self) -> dict:
        return {"on": bool(self._task and not self._task.done()), "ready": bool(self.url), "error": self.error,
                "connector": bool(self.connector())}

    def check(self) -> None:
        if not self.app.phone.ready():
            raise ValueError("Add your Twilio keys and both phone numbers first")
        if not self.app.vault.have()["phone_pin"]:
            raise ValueError("Choose a PIN first, so nobody else can use your number to reach me")
        if not self.connector():
            raise ValueError("Install the free Cloudflare connector first. The command is shown below.")

    async def start(self) -> None:
        self.check()
        await self.stop()
        self.error = ""
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.url = ""
        for line in self.lines.values():
            if line.queue:
                self.app.bus.unsubscribe(line.queue)
        self.lines.clear()

    def _changed(self) -> None:
        self.app.bus.publish("changed", what="calls")

    async def _run(self) -> None:
        server = uvicorn.Server(uvicorn.Config(self.web, host="127.0.0.1", port=0, log_level="warning", lifespan="off",
                                               timeout_graceful_shutdown=1))
        serving = asyncio.create_task(server.serve())
        pointed, delay = False, 5
        try:
            while not server.started:
                await asyncio.sleep(0.05)
            port = server.servers[0].sockets[0].getsockname()[1]
            while True:
                hidden = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
                tunnel = await asyncio.create_subprocess_exec(
                    self.connector(), "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}",
                    stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.PIPE, **hidden)
                try:
                    self.url = await asyncio.wait_for(self._address(tunnel), 45)
                    await self._point(self.url + "/voice/in")
                    pointed, delay, self.error = True, 5, ""
                    self._changed()
                    while await tunnel.stderr.readline():  # keep reading, or it would stall once the pipe fills up
                        pass
                    self.error = "The connection dropped. Reconnecting."
                except asyncio.TimeoutError:
                    self.error = "Cloudflare didn't answer. Trying again soon."
                except ValueError as exc:
                    self.error = str(exc)
                finally:
                    self.url = ""
                    if tunnel.returncode is None:
                        tunnel.terminate()
                        await tunnel.wait()
                self._changed()
                await asyncio.sleep(delay)
                delay = min(delay * 2, 300)
        finally:
            server.should_exit = True
            await asyncio.gather(serving, return_exceptions=True)
            if pointed:
                await asyncio.gather(self._put_back(), return_exceptions=True)

    @staticmethod
    async def _address(tunnel: asyncio.subprocess.Process) -> str:
        while line := await tunnel.stderr.readline():
            found = TUNNEL.search(line.decode(errors="replace"))
            if found and "api." not in found[0]:
                return found[0]
        raise ValueError("The Cloudflare connector stopped straight away. Try switching this off and on.")

    # -- telling Twilio where to send calls ------------------------------------------------------------
    async def _twilio(self, method: str, path: str, **kw) -> dict:
        sid, token = self.app.vault.get("twilio_sid"), self.app.vault.get("twilio_token")
        try:
            async with httpx.AsyncClient(timeout=20) as http:
                r = await http.request(method, f"https://api.twilio.com/2010-04-01/Accounts/{sid}/{path}",
                                       auth=(sid, token), **kw)
        except httpx.HTTPError as exc:
            raise ValueError("I couldn't reach Twilio. Trying again soon.") from exc
        if r.status_code == 401:
            raise ValueError("Twilio didn't accept your keys. Check them and try again.")
        if r.status_code >= 300:
            raise ValueError(f"Twilio said no ({r.status_code}).")
        return r.json()

    async def _number(self) -> dict:
        mine = self.app.store.get("twilio_from")
        found = await self._twilio("GET", f"IncomingPhoneNumbers.json?PhoneNumber={quote(mine)}")
        row = next((n for n in found.get("incoming_phone_numbers", []) if n.get("phone_number") == mine), None)
        if not row:
            raise ValueError(f"{mine} isn't one of the numbers in your Twilio account.")
        if row.get("voice_application_sid") or row.get("trunk_sid"):
            raise ValueError("That Twilio number is already handled by a Twilio app or trunk. Remove it there first.")
        return row

    async def _point(self, url: str) -> None:
        row = await self._number()
        if not TUNNEL.match(row.get("voice_url") or ""):
            self.app.store.put_kv("old_voice_url", row.get("voice_url") or "")
        await self._twilio("POST", f"IncomingPhoneNumbers/{row['sid']}.json", data={"VoiceUrl": url, "VoiceMethod": "POST"})

    async def _put_back(self) -> None:
        """Leave the user's Twilio number the way it was found."""
        row = await self._number()
        await self._twilio("POST", f"IncomingPhoneNumbers/{row['sid']}.json",
                           data={"VoiceUrl": self.app.store.get_kv("old_voice_url") or ""})

    # -- the only thing on the internet ---------------------------------------------------------------------
    async def web(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return
        body = b""
        while len(body) < 65536:
            part = await receive()
            body += part.get("body", b"")
            if not part.get("more_body"):
                break
        status, page = 403, "No"
        step = {"/voice/in": self._in, "/voice/pin": self._pin, "/voice/heard": self._heard, "/voice/wait": self._wait,
                "/voice/quiet": self._quiet, "/voice/decide": self._decide}.get(scope["path"])
        if step and scope["method"] == "POST" and self.url:
            form = dict(parse_qsl(body.decode("utf-8", "replace"), keep_blank_values=True))
            query = scope["query_string"].decode()
            given = dict(scope["headers"]).get(b"x-twilio-signature", b"")
            right = signature(self.app.vault.get("twilio_token"), self.url + scope["path"] + (f"?{query}" if query else ""), form)
            if hmac.compare_digest(given, right.encode()):
                status, page = 200, await self._answer(step, form, dict(parse_qsl(query)))
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"text/xml")]})
        await send({"type": "http.response.body", "body": page.encode()})

    async def _answer(self, step, form: dict, query: dict) -> str:
        store = self.app.store
        if {form.get("From"), form.get("To")} != {store.get("phone_number"), store.get("twilio_from")} or self.locked():
            return reply("<Reject/>")
        now, sid = time.time(), form.get("CallSid", "")
        line = self.lines.setdefault(sid, Line(now))
        for old in [k for k, v in self.lines.items() if now - v.began > 2 * LONGEST_CALL]:
            gone = self.lines.pop(old)
            if gone.queue:
                self.app.bus.unsubscribe(gone.queue)
        if step not in (self._in, self._pin):
            if not line.ok:
                return reply("<Hangup/>")
            if now - line.began > LONGEST_CALL:
                return reply(say("We've talked for half an hour, so I'll hang up to protect your bill."), BYE)
        return await step(line, form, query)

    def locked(self) -> bool:
        return time.time() < (self.app.store.get_kv("call_lock") or 0)

    # -- the conversation --------------------------------------------------------------------------------------
    async def _in(self, line: Line, form: dict, query: dict) -> str:
        return reply(ask_pin("Ave! Maximus here. Type your PIN, then press the hash key."))

    async def _pin(self, line: Line, form: dict, query: dict) -> str:
        store, pin = self.app.store, self.app.vault.get("phone_pin")
        if pin and hmac.compare_digest(form.get("Digits", "").encode(), pin.encode()):
            store.put_kv("call_wrong", 0)
            line.ok = True
            return reply(listen("You're in. What can I do for you?"))
        wrong = (store.get_kv("call_wrong") or 0) + 1
        store.put_kv("call_wrong", wrong % TRIES)
        if wrong >= TRIES:
            store.put_kv("call_lock", time.time() + LOCK_SECONDS)
            self.app.notify("Phone calls locked", "Someone typed the wrong PIN three times. Calls open again in an hour.")
            return reply(say("That's three wrong tries, so I'm locking calls for an hour."), BYE)
        return reply(ask_pin("That's not it. Try again, then press the hash key."))

    async def _heard(self, line: Line, form: dict, query: dict) -> str:
        words = form.get("SpeechResult", "").strip()[:4000]
        if not words:
            return await self._quiet(line, form, query)
        if re.fullmatch(r"(ok(ay)?,? |thanks,? |thank you,? )?(good ?)?bye( bye)?( maximus)?[.!]?|hang up[.!]?", words, re.I):
            return reply(BYE)
        line.quiet = line.waits = 0
        line.said.clear()
        if not line.chat or not self.app.store.chat(line.chat):
            line.chat = self.app.store.new_chat(f"Phone: {words[:50]}")
        if line.queue:
            self.app.bus.unsubscribe(line.queue)
        line.queue = self.app.bus.subscribe()
        self.app.brain.carry(line.chat, SPOKEN)
        self.app.brain.send(line.chat, words)
        return reply(WAIT)

    async def _quiet(self, line: Line, form: dict, query: dict) -> str:
        line.quiet += 1
        return reply(listen("Are you still there?") if line.quiet < 3 else BYE)

    async def _wait(self, line: Line, form: dict, query: dict) -> str:
        """Hold the line until there is something to say, checking back before Twilio loses patience."""
        if not line.queue:
            return reply(listen("What can I do for you?"))
        until = time.monotonic() + HOLD
        while (left := until - time.monotonic()) > 0:
            try:
                ev = await asyncio.wait_for(line.queue.get(), left)
            except asyncio.TimeoutError:
                break
            if ev["type"] == "ask" and ev["ask"]["chat"] == line.chat:
                line.answers = {}
                return reply(self._ask(ev["ask"], 0))
            if ev.get("chat") != line.chat:
                continue
            if ev["type"] == "text":
                line.said.append(ev["text"])
            elif ev["type"] == "turn_end":
                self.app.bus.unsubscribe(line.queue)
                line.queue = None
                return reply(listen(ev.get("error") or (line.said[-1] if line.said else "Done.")))
        line.waits += 1
        return reply(say("Still working on it.") if line.waits % 3 == 1 else '<Pause length="1"/>', WAIT)

    def _ask(self, ask: dict, n: int) -> str:
        action = f"/voice/decide?id={ask['id']}&amp;n={n}"
        if ask["kind"] == "question":
            q = ask["questions"][n]
            words = q["question"] + " " + " ".join(f"Press {i} for {o['label']}." for i, o in enumerate(q["options"][:9], 1))
        else:
            words = describe(ask)
        return (f'<Gather input="dtmf" numDigits="1" timeout="12" action="{action}">{say(words)}</Gather>'
                f"<Redirect>{action}</Redirect>")

    async def _decide(self, line: Line, form: dict, query: dict) -> str:
        ask, digit = self.app.brain.asks.get(query.get("id", "")), form.get("Digits", "")
        if not ask or ask["chat"] != line.chat:
            return reply(say("That was already answered."), WAIT)
        if ask["kind"] != "question":
            self.app.brain.answer(ask["id"], {"allow": digit == "1"})
            return reply("" if digit in ("1", "2") else say("I'll take that as a no."), WAIT)
        n = int(query.get("n") or 0)
        q = ask["questions"][n]
        picked = q["options"][int(digit) - 1]["label"] if digit.isdigit() and 0 < int(digit) <= len(q["options"]) else "No preference"
        line.answers[q["question"]] = picked
        if n + 1 < len(ask["questions"]):
            return reply(self._ask(ask, n + 1))
        self.app.brain.answer(ask["id"], {"allow": True, "answers": dict(line.answers)})
        return reply(WAIT)
