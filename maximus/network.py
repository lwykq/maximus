"""Phone access and linked computers.

Off until switched on. Each device pairs once with a short-lived code and gets its own key, which you can revoke.
Traffic stays on your own network but is not encrypted, so use it on Wi-Fi you trust (or over Tailscale).
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import platform
import secrets
import socket
import time
from typing import TYPE_CHECKING

import httpx2 as httpx

if TYPE_CHECKING:
    from .app import App

LAN_PORT = int(os.environ.get("MAXIMUS_LAN_PORT") or 8428)
CODE_SECONDS = 180
CODE_TRIES = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT, token_hash TEXT UNIQUE,
  created REAL, seen REAL);
CREATE TABLE IF NOT EXISTS peers(name TEXT PRIMARY KEY, url TEXT, token TEXT, created REAL);
"""


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def my_name() -> str:
    return socket.gethostname().split(".")[0] or platform.system()


def my_ip() -> str:
    """The address other devices at home can reach. No data is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def near(host: str) -> bool:
    """Home networks and Tailscale only."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_private or ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")


class Network:
    def __init__(self, app: "App"):
        self.app = app
        self.code = ""
        self.code_ends = 0.0
        self.tries = 0
        self.online = False
        with app.store._lock:
            app.store.db.executescript(SCHEMA)
            app.store.db.commit()

    # -- pairing ----------------------------------------------------------------------
    def new_code(self) -> dict:
        self.code, self.code_ends, self.tries = f"{secrets.randbelow(10**6):06d}", time.time() + CODE_SECONDS, 0
        return {"code": self.code, "ends": self.code_ends, "address": f"http://{my_ip()}:{LAN_PORT}"}

    def pair(self, code: str, name: str, kind: str) -> str:
        """Swap a valid code for a device key. A code works once and dies after a few wrong guesses."""
        self.tries += 1
        ok = bool(self.code) and time.time() < self.code_ends and self.tries <= CODE_TRIES and \
            hmac.compare_digest(code.strip().encode(), self.code.encode())
        if not ok:
            if self.tries >= CODE_TRIES:
                self.code = ""
            raise PermissionError("That code is wrong or has run out. Make a new one on the computer.")
        self.code = ""
        token = secrets.token_urlsafe(32)
        name = (name or "Device").strip()[:40]
        self.app.store.run("INSERT INTO devices(name,kind,token_hash,created,seen) VALUES(?,?,?,?,?)",
                           name, kind, digest(token), time.time(), time.time())
        self.app.bus.publish("changed", what="devices")
        self.app.notify("Device linked", f"{name} can now control this computer.")
        return token

    def allowed(self, token: str) -> dict | None:
        if not token:
            return None
        row = self.app.store.one("SELECT * FROM devices WHERE token_hash=?", digest(token))
        if row and time.time() - row["seen"] > 60:
            self.app.store.run("UPDATE devices SET seen=? WHERE id=?", time.time(), row["id"])
        return row

    def revoke(self, device_id: int) -> None:
        self.app.store.run("DELETE FROM devices WHERE id=?", device_id)
        self.app.bus.publish("changed", what="devices")

    # -- other computers ----------------------------------------------------------------
    def peers(self) -> list[dict]:
        return self.app.store.all("SELECT name,url,created FROM peers ORDER BY name")

    def save_peer(self, name: str, url: str, token: str) -> str:
        host = httpx.URL(url).host
        if not url.startswith("http://") or not near(host):
            raise ValueError("Only computers on your own network can be linked")
        name = name.strip()[:40] or host
        self.app.store.run("INSERT OR REPLACE INTO peers VALUES(?,?,?,?)", name, url.rstrip("/"), token, time.time())
        self.app.bus.publish("changed", what="devices")
        return name

    async def link(self, address: str, code: str) -> str:
        """Join another computer using the code on its screen. Both can then give each other jobs."""
        address = address.strip().rstrip("/")
        if "://" not in address:
            address = "http://" + address
        if httpx.URL(address).port is None:
            address += f":{LAN_PORT}"
        if not near(httpx.URL(address).host):
            raise ValueError("Type the address exactly as the other computer shows it, like 192.168.1.20")
        back = secrets.token_urlsafe(32)
        async with httpx.AsyncClient(timeout=10, trust_env=False) as http:
            r = await http.post(f"{address}/api/pair", json={
                "code": code, "name": my_name(), "kind": "computer",
                "back": {"url": f"http://{my_ip()}:{LAN_PORT}", "token": back}})
        if r.status_code != 200:
            raise ValueError(r.json().get("error", "The other computer said no"))
        info = r.json()
        name = self.save_peer(info["name"], address, info["token"])
        self.app.store.run("INSERT INTO devices(name,kind,token_hash,created,seen) VALUES(?,?,?,?,?)",
                           name, "computer", digest(back), time.time(), time.time())
        return name

    def unlink(self, name: str) -> None:
        self.app.store.run("DELETE FROM peers WHERE name=?", name)
        self.app.store.run("DELETE FROM devices WHERE name=? AND kind='computer'", name)
        self.app.bus.publish("changed", what="devices")

    async def check_peers(self) -> list[dict]:
        rows = self.app.store.all("SELECT * FROM peers ORDER BY name")

        async def ping(p: dict) -> dict:
            try:
                async with httpx.AsyncClient(timeout=2.5, trust_env=False) as http:
                    r = await http.get(p["url"] + "/api/ping", headers={"Authorization": f"Bearer {p['token']}"})
                up = r.status_code == 200
            except httpx.HTTPError:
                up = False
            return {"name": p["name"], "url": p["url"], "online": up}
        return list(await asyncio.gather(*(ping(p) for p in rows)))

    async def send_job(self, computer: str, job: str, chat_id: str) -> str:
        """Run a job on a linked computer. Its Allow/Deny cards show up here, in this chat."""
        rows = self.app.store.all("SELECT * FROM peers")
        want = computer.strip().lower()
        match = [p for p in rows if p["name"].lower() == want] or [p for p in rows if want in p["name"].lower()]
        if not match and len(rows) == 1:
            match = rows  # "my Mac" when only one other computer is linked
        if len(match) != 1:
            names = ", ".join(p["name"] for p in rows) or "none yet"
            raise ValueError(f"I'm not sure which computer you mean. Linked computers: {names}")
        peer = match[0]
        headers = {"Authorization": f"Bearer {peer['token']}"}
        said, error = [], ""
        waiting: dict[str, asyncio.Task] = {}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(10, read=None), trust_env=False) as http:

                async def relay(ask: dict) -> None:
                    info = {k: v for k, v in ask.items() if k not in ("id", "chat", "kind", "computer")}
                    reply = await self.app.brain.ask_user(chat_id, ask["kind"], computer=peer["name"], **info)
                    await http.post(f"{peer['url']}/api/answer", headers=headers, json={"id": ask["id"], "reply": reply})

                async with http.stream("POST", f"{peer['url']}/api/job", headers=headers,
                                       json={"job": job, "from": my_name()}) as r:
                    if r.status_code != 200:
                        raise ValueError(f"{peer['name']} refused the job. Try linking it again.")
                    async for line in r.aiter_lines():
                        if not line.strip():
                            continue
                        ev = json.loads(line)
                        if ev["type"] == "ask":
                            waiting[ev["ask"]["id"]] = asyncio.create_task(relay(ev["ask"]))
                        elif ev["type"] == "ask_done" and ev["id"] in waiting:
                            waiting.pop(ev["id"]).cancel()  # it was answered over there instead
                        elif ev["type"] == "text":
                            said.append(ev["text"])
                            self.app.bus.publish("remote", chat=chat_id, computer=peer["name"], text=ev["text"])
                        elif ev["type"] == "turn_end":
                            error = ev.get("error") or ""
                            break
        except httpx.HTTPError as exc:
            raise ValueError(f"I can't reach {peer['name']}. Is it awake, with Maximus running?") from exc
        finally:
            for task in waiting.values():
                task.cancel()
        if error:
            raise ValueError(f"{peer['name']} ran into a problem: {error}")
        return f"{peer['name']} replied:\n" + ("\n".join(said) or "(finished without saying anything)")
