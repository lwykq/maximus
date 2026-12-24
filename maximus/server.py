"""The local web server behind the overlay, plus the guard that decides who may talk to it."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import subprocess
import time
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse

from . import __version__, eye, pc
from .app import App
from .claude import check_key, has_key, use_key
from .network import LAN_PORT, my_ip, my_name, near
from .store import DEFAULTS, ROOT

WEB = Path(__file__).parent / "web"
PUBLIC = {"/", "/app.js", "/face.js", "/md.js", "/style.css", "/icon.png", "/manifest.json", "/api/pair", "/favicon.ico"}

# What a paired phone or computer may use. Security settings, linking and window controls stay on this computer.
REMOTE = ("/ws", "/api/ping", "/api/state", "/api/chats", "/api/chat/", "/api/send", "/api/ready", "/api/stop", "/api/answer",
          "/api/halt", "/api/senate", "/api/live", "/api/job", "/api/image/", "/api/screen.jpg", "/api/stats",
          "/api/todos", "/api/reminders", "/api/memories", "/api/routines", "/api/prompts", "/api/usage", "/api/typing", "/api/business")

POLICY = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
          "connect-src 'self'; frame-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; "
          "frame-ancestors 'none'")


class Guard:
    """Checks every request and socket before anything else sees it.

    This server can run commands, so a random website must never be able to reach it: the Host header has to be this
    computer, and the Origin has to be our own page. Requests from the network also need a paired device key.
    """

    def __init__(self, inner, core: App):
        self.inner, self.core = inner, core

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            return await self.inner(scope, receive, send)
        problem = self.check(scope)
        if not problem:
            return await self.inner(scope, receive, send)
        status, message = problem
        if scope["type"] == "websocket":
            await receive()
            return await send({"type": "websocket.close", "code": 4000 + status % 1000, "reason": message})
        await JSONResponse({"error": message}, status)(scope, receive, send)

    def check(self, scope) -> tuple[int, str] | None:
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
        host, origin = headers.get("host", ""), headers.get("origin")
        port, path = scope["server"][1], scope["path"]
        name = host.rsplit(":", 1)[0]
        if origin is not None and origin != f"http://{host}":
            return 403, "This page isn't allowed to talk to Maximus"
        if headers.get("sec-fetch-site") in ("cross-site", "same-site") and path.startswith("/api/"):
            return 403, "This page isn't allowed to talk to Maximus"  # another website embedding our pictures or data
        scope.setdefault("state", {})["device"] = None
        if port != LAN_PORT:
            return None if host in (f"127.0.0.1:{port}", f"localhost:{port}") else (403, "Wrong address")
        if not near(name) or not near((scope.get("client") or [""])[0]):
            return 403, "Only devices on your own network can connect"
        if path in PUBLIC:
            return None
        auth = headers.get("authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        if not token:
            jar = SimpleCookie()
            with contextlib.suppress(Exception):
                jar.load(headers.get("cookie", ""))
            token = jar["maximus"].value if "maximus" in jar else ""
        device = self.core.network.allowed(token)
        if not device:
            return 401, "Pair this device first"
        if not any(path == p or (p.endswith("/") and path.startswith(p)) or path.startswith(p + "/") for p in REMOTE):
            return 403, "That can only be changed on the computer itself"
        scope["state"]["device"] = device
        return None


def create(core: App) -> Guard:
    api = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    store = core.store

    @api.exception_handler(ValueError)
    async def bad_value(_: Request, exc: ValueError):
        return JSONResponse({"error": str(exc)}, 400)

    @api.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, exc.status_code)

    @api.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("Content-Security-Policy", POLICY)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers.setdefault("Cache-Control", "no-cache")
        return response

    # -- pages ---------------------------------------------------------------------------
    @api.get("/")
    async def index():
        return FileResponse(WEB / "index.html")

    @api.get("/widget-frame/{slug}")
    async def widget_frame(slug: str):
        page = core.widgets.page(slug, store.get("accent"))
        if not page:
            raise HTTPException(404, "No such widget")
        return HTMLResponse(page[0], headers={"Content-Security-Policy": page[1]})

    # -- status ------------------------------------------------------------------------------
    @api.get("/api/ping")
    async def ping():
        return {"app": "maximus", "version": __version__, "name": my_name()}

    @api.get("/api/state")
    async def state(request: Request):
        remote = bool(request.state.device)
        from .overlay import HOTKEYS
        return {
            "version": __version__, "name": my_name(), "remote": remote, "windows": pc.WINDOWS,
            "settings": store.settings(), "busy": core.brain.busy(), "asks": list(core.brain.asks.values()),
            "live": core.live.state(), "monitors": len(eye.Eye.monitors()), "overlay": core.overlay is not None,
            "claude": has_key(), "keys": core.vault.have(), "phone_ready": core.phone.ready(),
            "voice_ready": core.voice.available() and not remote, "can_call": core.can_call(), "app_line": core.ring.has(request.state.device) if remote else core.ring.connected(),
            "iphone_app": (ROOT / "ios").is_dir(),            # the public download comes without it
            "control": core.control, "calls": core.calls.state(), "ears": core.ears.state(),
            "hotkeys": [[f"Ctrl+Alt+{k}", what] for k, _, what in HOTKEYS.values()] if pc.WINDOWS else [],
            "failed_hotkeys": core.overlay.failed_hotkeys if core.overlay else [],
        }

    @api.get("/api/stats")
    async def stats(light: bool = False):
        out = await asyncio.to_thread(pc.stats, 0 if light else 8)
        out["app"] = (await asyncio.to_thread(pc.foreground))[2]
        return out

    @api.get("/api/usage")
    async def usage():
        return store.all("SELECT day, kind, SUM(turns) turns, SUM(tokens_in) tokens_in, SUM(tokens_out) tokens_out, SUM(cost) cost "
                         "FROM usage GROUP BY day, kind ORDER BY day DESC LIMIT 120")

    @api.get("/api/screen.jpg")
    async def screen():
        if store.get("eye") == "off":
            raise HTTPException(403, "The Eye is off on the computer")
        return Response(await asyncio.to_thread(core.eye.snapshot, 1600), media_type="image/jpeg",
                        headers={"Cache-Control": "no-store"})

    @api.post("/api/settings")
    async def settings(changes: dict[str, Any] = Body(...)):
        if set(changes) - set(DEFAULTS):
            raise HTTPException(400, "Unknown setting")
        if "workspace" in changes and not Path(str(changes["workspace"])).is_dir():
            raise HTTPException(400, "That folder doesn't exist")
        turn_lan = "lan" in changes and changes["lan"] != store.get("lan")
        turn_calls = "calls_in" in changes and changes["calls_in"] != store.get("calls_in")
        if turn_calls and changes["calls_in"]:
            core.calls.check()
        result = core.change_settings(changes)
        if turn_lan:
            await lan_switch(core, result["lan"])
        if turn_calls:
            await (core.calls.start() if result["calls_in"] else core.calls.stop())
        return result

    @api.post("/api/keys/{name}")
    async def keys(name: str, body: dict = Body(...)):
        value = str(body.get("value") or "").strip()
        if name == "claude_key" and value:
            await asyncio.to_thread(check_key, value)
        await asyncio.to_thread(core.vault.put, name, value)
        if name == "claude_key":
            use_key(value)
            await core.brain.new_key()
        return core.vault.have()

    @api.post("/api/call-test")
    async def call_test():
        return {"message": await core.phone.call("This is a test call. Everything works.")}

    @api.post("/api/ring-test")
    async def ring_test():
        if not core.ring.connected():
            raise ValueError("Your iPhone isn't connected. Open the app on it and switch on calls.")
        asyncio.create_task(core.ring.call("This is a test call. It's free. Ask me anything."))
        return {"ok": True}

    # -- chatting ----------------------------------------------------------------------------------
    @api.get("/api/chats")
    async def chats(q: str = ""):
        return store.chats(q.strip()[:100])

    @api.get("/api/chat/{cid}")
    async def chat(cid: str):
        row = store.chat(cid)
        if not row:
            raise HTTPException(404, "That chat was deleted")
        return {**row, "messages": store.messages(cid), "busy": cid in core.brain.busy()}

    @api.post("/api/chat/{cid}")
    async def edit_chat(cid: str, body: dict = Body(...)):
        if "title" in body:
            store.run("UPDATE chats SET title=? WHERE id=?", str(body["title"]).strip()[:80] or "Chat", cid)
        if "pinned" in body:
            store.run("UPDATE chats SET pinned=? WHERE id=?", int(bool(body["pinned"])), cid)
        core.bus.publish("changed", what="chats")
        return {"ok": True}

    @api.delete("/api/chat/{cid}")
    async def delete_chat(cid: str):
        await core.brain.stop(cid)
        store.delete_chat(cid)
        core.bus.publish("changed", what="chats")
        return {"ok": True}

    @api.post("/api/send")
    async def send(body: dict = Body(...)):
        text = str(body.get("text") or "").strip()[:100_000]
        images = [core.clean_image(i) for i in (body.get("images") or [])[:8]]
        if not text and not images:
            raise HTTPException(400, "Type something first")
        return {"chat": core.brain.send(body.get("chat"), text, images, spoken=bool(body.get("spoken")),
                                        also=[str(x)[:200] for x in list(body.get("also") or [])[:5]],
                                        cut=bool(body.get("cut")))}

    @api.post("/api/ready")
    async def get_ready(body: dict = Body(...)):
        core.brain.wake_up(str(body.get("chat") or ""))
        return {"ok": True}

    @api.post("/api/typing")
    async def typing(body: dict = Body(...)):
        """You are writing to him, so he keeps his hands still until you send it (or stop for a while)."""
        core.typing_until = time.monotonic() + 12 if body.get("on") else 0.0
        return {"ok": True}

    @api.post("/api/speech")
    async def speech(body: dict = Body(...)):
        """One piece of what he says, as sound. Without text he only gets his voice ready."""
        if not core.voice.available():
            raise HTTPException(404, "His voice isn't installed")
        return Response(await core.voice.wav(str(body.get("text") or "")), media_type="audio/wav")

    @api.get("/api/models")
    async def models():
        return core.models.state()

    @api.post("/api/models")
    async def get_models():
        """The big files for his voice and hearing. Only this computer can ask for them."""
        core.models.start()
        return core.models.state()

    @api.get("/api/ears")
    async def ears():
        return core.ears.state()

    @api.post("/api/ears")
    async def ears_change(body: dict = Body(...)):
        """The overlay says when he is talking (so he ignores himself) or wants to hear an answer."""
        if "speaking" in body:
            core.ears.speaking(bool(body["speaking"]), str(body.get("words") or "")[:1200])
        return {"listening": core.ears.listen(bool(body.get("soft")), bool(body.get("ask"))) if body.get("listen") else False}

    @api.post("/api/stop")
    async def stop(body: dict = Body(...)):
        core.senate.stop()
        await core.brain.stop(str(body.get("chat")))
        return {"ok": True}

    @api.post("/api/halt")
    async def halt():
        await core.halt()
        return {"ok": True}

    @api.post("/api/answer")
    async def answer(body: dict = Body(...)):
        if "said" in body:
            return core.brain.answer_aloud(str(body.get("id")), str(body["said"])[:2000])
        return {"ok": core.brain.answer(str(body.get("id")), dict(body.get("reply") or {}))}

    @api.post("/api/senate")
    async def senate(body: dict = Body(...)):
        question = str(body.get("text") or "").strip()[:4000]
        if not question:
            raise HTTPException(400, "Ask the Senate a question first")
        return {"chat": core.senate.start(body.get("chat"), question)}

    @api.post("/api/live")
    async def live(body: dict = Body(...)):
        if body.get("on"):
            await core.live.start(str(body.get("mode") or "copilot"), str(body.get("goal") or ""))
        else:
            await core.live.stop()
        return core.live.state()

    @api.get("/api/image/{name}")
    async def image(name: str):
        path = core.images / name
        if path.parent != core.images or path.suffix != ".jpg" or not path.is_file():
            raise HTTPException(404, "That picture is gone")
        return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000, immutable"})

    @api.post("/api/snap")
    async def snap():
        return {"image": eye.b64(await asyncio.to_thread(core.eye.snapshot))}

    # -- lists: to-dos, reminders, memories, routines, saved prompts ----------------------------------
    LISTS = {"todos": "done, id", "reminders": "due", "memories": "id DESC", "routines": "at", "prompts": "name"}

    def listing(what: str):
        where = " WHERE fired=0" if what == "reminders" else ""
        return store.all(f"SELECT * FROM {what}{where} ORDER BY {LISTS[what]}")

    def add_list(what: str) -> None:
        async def read():
            return listing(what)

        async def add(body: dict = Body(...)):
            text, now = str(body.get("text") or "").strip()[:4000], time.time()
            if what != "routines" and not text:
                raise HTTPException(400, "Type something first")
            if what == "todos":
                store.run("INSERT INTO todos(text,created) VALUES(?,?)", text, now)
            elif what == "memories":
                store.run("INSERT INTO memories(text,created) VALUES(?,?)", text, now)
            elif what == "reminders":
                from .tools import when
                store.run("INSERT INTO reminders(text,due,call) VALUES(?,?,?)", text, when(body), int(bool(body.get("call"))))
            elif what == "prompts":
                name = "".join(c for c in str(body.get("name") or "").lower() if c.isalnum() or c == "-")[:24]
                if not name:
                    raise HTTPException(400, "Give it a short name")
                store.run("INSERT OR REPLACE INTO prompts(name,text) VALUES(?,?)", name, text)
            else:
                core.scheduler.add(str(body.get("name") or ""), str(body.get("prompt") or ""), str(body.get("at") or ""),
                                   list(body.get("days") or []))
            core.bus.publish("changed", what=what)
            return listing(what)

        async def edit(item: int, body: dict = Body(...)):
            if what == "todos" and "done" in body:
                store.run("UPDATE todos SET done=? WHERE id=?", int(bool(body["done"])), item)
            elif what == "memories" and "text" in body:
                store.run("UPDATE memories SET text=? WHERE id=?", str(body["text"]).strip()[:1000], item)
            elif what == "routines" and "enabled" in body:
                store.run("UPDATE routines SET enabled=? WHERE id=?", int(bool(body["enabled"])), item)
            elif what == "routines" and body.get("run"):
                return {"chat": core.scheduler.run_now(item)}
            core.bus.publish("changed", what=what)
            return listing(what)

        async def remove(item: int):
            store.run(f"DELETE FROM {what} WHERE id=?", item)
            core.bus.publish("changed", what=what)
            return listing(what)

        api.get(f"/api/{what}")(read)
        api.post(f"/api/{what}")(add)
        api.post(f"/api/{what}/{{item}}")(edit)
        api.delete(f"/api/{what}/{{item}}")(remove)

    for name in LISTS:
        add_list(name)

    # -- what you told him never to ask about again (only on this computer, like the other settings) ---------------------
    @api.get("/api/allowed")
    async def allowed():
        return store.all("SELECT id, label, created FROM allowed ORDER BY id DESC")

    @api.delete("/api/allowed/{item}")
    async def ask_again(item: int):
        store.run("DELETE FROM allowed WHERE id=?", item)
        core.bus.publish("changed", what="allowed")
        return await allowed()

    # -- the business side -------------------------------------------------------------------------------------
    @api.get("/api/business")
    async def business():
        return core.business.everything()

    @api.post("/api/business/{what}")
    async def business_save(what: str, body: dict = Body(...)):
        save = {"setup": lambda d: core.business.setup(d.get("name"), d.get("about")),
                "customers": core.business.save_customer, "money": core.business.log_money,
                "drafts": core.business.save_draft}.get(what)
        if not save:
            raise HTTPException(404, "There is no such list")
        save(body)
        if what == "setup":
            core.change_settings({})
        core.bus.publish("changed", what="business")
        return core.business.everything()

    @api.delete("/api/business/{what}/{item}")
    async def business_remove(what: str, item: int):
        core.business.remove(what, item)
        core.bus.publish("changed", what="business")
        return core.business.everything()

    # -- widgets ---------------------------------------------------------------------------------------------
    @api.get("/api/widgets")
    async def widgets():
        return core.widgets.list()

    @api.post("/api/widgets/{slug}/{action}")
    async def widget_action(slug: str, action: str, body: dict = Body(default={})):
        if not core.widgets.get(slug):
            raise HTTPException(404, "That widget is gone")
        if action == "report":
            core.widget_report(slug, str(body.get("error") or "")[:300])
        elif action == "state":
            core.widgets.save_state(slug, dict(body.get("state") or {}))
        elif action == "moved":
            if core.overlay:
                core.overlay.widget_moved(slug)
        elif action in ("show", "hide", "undo", "remove", "ghost"):
            if action == "undo":
                core.widgets.undo(slug)
            elif action == "remove":
                core.widgets.remove(slug)
            elif action == "ghost":
                core.widgets.update(slug, click_through=bool(body.get("on")))
            else:
                core.widgets.update(slug, enabled=action == "show")
            await core.show_widget(slug)
            core.bus.publish("changed", what="widgets")
        else:
            raise HTTPException(404, "Unknown action")
        return core.widgets.list()

    # -- the overlay window --------------------------------------------------------------------------------------
    @api.post("/api/overlay/{action}")
    async def overlay(action: str, body: dict = Body(default={})):
        o = core.overlay
        if action == "autostart":
            return {"on": await asyncio.to_thread(autostart, body.get("on"))}
        if action == "shortcut" and pc.WINDOWS:
            await asyncio.to_thread(shortcut)
            return {"ok": True}
        if not o:
            return {"overlay": False}
        if action == "shape":
            return await asyncio.to_thread(o.set_shape, str(body["shape"]), int(body.get("w") or 0), int(body.get("h") or 0))
        if action == "resize":
            await asyncio.to_thread(o.resize_panel, int(body["w"]), int(body["h"]))
        elif action == "moved":
            o.save_spot()
        elif action == "hide":
            o.hide()
        elif action in ("show", "focus"):
            await asyncio.to_thread(o.focus)
        elif action == "dictate":
            await asyncio.to_thread(o.dictate, bool(body.get("stop")))
        elif action == "folder":
            return {"folder": await asyncio.to_thread(o.pick_folder)}
        elif action == "quit":
            asyncio.get_running_loop().call_later(0.2, lambda: asyncio.get_running_loop().run_in_executor(None, o.quit))
        else:
            raise HTTPException(404, "Unknown action")
        return {"ok": True}

    # -- phones and other computers ----------------------------------------------------------------------------------
    @api.get("/api/devices")
    async def devices():
        return {"on": core.network.online, "address": f"http://{my_ip()}:{LAN_PORT}",
                "devices": store.all("SELECT id,name,kind,created,seen FROM devices ORDER BY name"),
                "computers": await core.network.check_peers()}

    @api.post("/api/devices/code")
    async def code():
        if not core.network.online:
            raise HTTPException(400, "Switch on phone and computer access first")
        return core.network.new_code()

    @api.post("/api/devices/link")
    async def link(body: dict = Body(...)):
        if not core.network.online:
            raise HTTPException(400, "Switch on phone and computer access first")
        return {"name": await core.network.link(str(body.get("address") or ""), str(body.get("code") or ""))}

    @api.delete("/api/devices/{item}")
    async def revoke(item: int):
        row = store.one("SELECT * FROM devices WHERE id=?", item)
        if row and row["kind"] == "computer":
            core.network.unlink(row["name"])
        core.network.revoke(item)
        return {"ok": True}

    @api.post("/api/pair")
    async def pair(body: dict = Body(...)):
        kind = "computer" if body.get("kind") == "computer" else "phone"
        try:
            token = core.network.pair(str(body.get("code") or ""), str(body.get("name") or ""), kind)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from None
        back = body.get("back")
        if kind == "computer" and isinstance(back, dict):
            core.network.save_peer(str(body.get("name") or "Computer"), str(back.get("url")), str(back.get("token")))
        response = JSONResponse({"name": my_name(), **({"token": token} if kind == "computer" else {})})
        if kind == "phone":
            response.set_cookie("maximus", token, max_age=400 * 86400, httponly=True, samesite="strict")
        return response

    @api.post("/api/job")
    async def job(request: Request, body: dict = Body(...)):
        """A linked computer hands over a job. Replies stream back one JSON object per line."""
        text = str(body.get("job") or "").strip()[:20_000]
        if not text:
            raise HTTPException(400, "Empty job")
        sender = str(body.get("from") or "another computer")[:40]
        queue = core.bus.subscribe()
        chat = core.brain.send(None, text, title=f"From {sender}: {text[:40]}", theirs=False)

        async def lines():
            finished = False
            try:
                while True:
                    ev = await queue.get()
                    kind = ev["type"]
                    mine = ev.get("chat") == chat or (kind == "ask" and ev["ask"]["chat"] == chat)
                    if mine and kind in ("ask", "ask_done", "text", "turn_end"):
                        yield json.dumps(ev, default=str) + "\n"
                        if kind == "turn_end":
                            finished = True
                            return
            finally:
                core.bus.unsubscribe(queue)
                if not finished:  # the other computer hung up, so don't keep working unsupervised
                    asyncio.create_task(core.brain.stop(chat))
        return StreamingResponse(lines(), media_type="application/x-ndjson")

    # -- live updates ----------------------------------------------------------------------------------------------------
    @api.websocket("/ws")
    async def ws(socket: WebSocket):
        await socket.accept()
        queue = core.bus.subscribe()

        async def push():
            while True:
                await socket.send_text(json.dumps(await queue.get(), default=str))
        sender = asyncio.create_task(push())
        try:
            while True:
                await socket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            sender.cancel()
            core.bus.unsubscribe(queue)

    @api.websocket("/ws/call")
    async def call_line(socket: WebSocket):
        """The iPhone app keeps this open so he can ring it."""
        device = socket.state.device
        if not device or device["kind"] != "phone":
            return await socket.close(4003, "Only a paired phone can have a call line")
        await socket.accept()

        async def receive() -> dict:
            text = await socket.receive_text()
            try:
                return json.loads(text) if len(text) < 20_000 else {}
            except ValueError:
                return {}
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await core.ring.serve(device, receive, socket.send_json)
            await socket.close()

    @api.get("/{name}")
    async def asset(name: str):
        path = WEB / name
        if path.parent != WEB or not path.is_file():
            raise HTTPException(404, "Not found")
        return FileResponse(path)

    return Guard(api, core)


def startup_file() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Maximus.lnk"


def shortcut(path: Path | None = None) -> None:
    """A normal Windows shortcut that starts him, on the desktop if you don't say where."""
    root = Path(__file__).resolve().parent.parent
    quoted = lambda text: "'" + str(text).replace("'", "''") + "'"
    where = quoted(path) if path else "(Join-Path ([Environment]::GetFolderPath('Desktop')) 'Maximus.lnk')"
    script = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({where}); $s.TargetPath = {quoted(root / '.venv/Scripts/pythonw.exe')}; "
              f"$s.Arguments = '-m maximus'; $s.WorkingDirectory = {quoted(root)}; $s.IconLocation = {quoted(WEB / 'icon.ico')}; "
              "$s.Description = 'Maximus'; $s.Save()")
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script.replace("/", "\\")], capture_output=True, creationflags=0x08000000)
    if done.returncode:
        raise ValueError("Windows didn't let me make the icon.")


def autostart(on: bool | None) -> bool:
    """Start with Windows by placing one shortcut in the user's Startup folder."""
    if not pc.WINDOWS:
        return False
    if on is True:
        shortcut(startup_file())
    elif on is False:
        startup_file().unlink(missing_ok=True)
    return startup_file().exists()


# -- running ------------------------------------------------------------------------------------------------------------------
_lan: dict[str, Any] = {}


def _server(guard: Guard, host: str, port: int) -> uvicorn.Server:
    return uvicorn.Server(uvicorn.Config(guard, host=host, port=port, log_level="warning", lifespan="off",
                                         ws_max_size=2**22, timeout_graceful_shutdown=2))


async def lan_switch(core: App, on: bool) -> None:
    """Open or close the door for paired devices."""
    old: uvicorn.Server | None = _lan.pop("server", None)
    if old:
        old.should_exit = True
        await asyncio.gather(_lan.pop("task"), return_exceptions=True)
    core.network.online = False
    if on:
        server = _server(_lan["guard"], "0.0.0.0", LAN_PORT)
        server.install_signal_handlers = lambda: None  # type: ignore[attr-defined]
        task = asyncio.create_task(_quiet_serve(server))
        for _ in range(60):
            if server.started or task.done():
                break
            await asyncio.sleep(0.05)
        if not server.started:
            core.change_settings({"lan": False})
            raise ValueError(f"Port {LAN_PORT} is being used by another program")
        _lan.update(server=server, task=task)
        core.network.online = True
    core.bus.publish("changed", what="devices")


async def _quiet_serve(server: uvicorn.Server) -> None:
    with contextlib.suppress(SystemExit, asyncio.CancelledError):
        await server.serve()


async def serve(core: App, port: int, ready) -> None:
    core.port = port
    core.bus.loop = asyncio.get_running_loop()
    guard = _lan["guard"] = create(core)
    server = _server(guard, "127.0.0.1", port)
    core.server = server  # type: ignore[attr-defined]
    core.brain.stand_by = True
    timer = asyncio.create_task(core.scheduler.loop())
    main = asyncio.create_task(_quiet_serve(server))
    while not server.started and not main.done():
        await asyncio.sleep(0.02)
    if core.store.get("lan"):
        with contextlib.suppress(ValueError):
            await lan_switch(core, True)
    if core.store.get("calls_in"):
        with contextlib.suppress(ValueError):
            await core.calls.start()
    ready(server.started)
    await main
    timer.cancel()
    await core.live.close()
    await core.calls.stop()
    await core.brain.close()
    with contextlib.suppress(Exception):
        await core.browser.close()
    if "server" in _lan:
        _lan["server"].should_exit = True
        await asyncio.gather(_lan["task"], return_exceptions=True)
