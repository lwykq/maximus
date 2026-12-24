"""The abilities Maximus gets on top of the engine's own (files, terminal, web)."""

from __future__ import annotations

import asyncio
import datetime as dt
import re
import time
from typing import TYPE_CHECKING, Any

from claude_agent_sdk import create_sdk_mcp_server, tool

from . import geometry, minecraft, pc, rules
from .eye import b64, fit, jpeg
from .hand import Stuck
from .widgets import GUIDE

if TYPE_CHECKING:
    from .app import App

PREFIX = "mcp__maximus__"

# These run without asking. Everything else shows an Allow / Deny card first.
SAFE = ["remember", "forget", "add_todo", "finish_todo", "list_todos", "remind_me", "pc_stats", "look_at_screen",
        "what_just_happened", "media_control", "style_overlay", "list_widgets", "undo_widget", "list_computers",
        "set_up_business", "business_look", "save_customer", "log_money", "save_draft", "app_look", "web_look", "side_task", "side_tasks", "ask_again", "watch_live"]
LOOSENS = {"always_allow", "when_to_ask"}  # these make him ask less, so they need your own words or a card
HANDS = ["click", "type_text", "press_keys", "scroll", "do_steps", "app_do", "web_open", "web_do", "minecraft", "geometry_dash"]
CHECK_THEMSELVES = {"do_steps", "app_do", "web_do", "minecraft", "geometry_dash"}  # many steps in one go, so each step is looked at when its turn comes

LOOKS = ("accent", "opacity", "text_size", "theme", "corner", "face")
COLOR = re.compile(r"#[0-9a-fA-F]{6}")
BLIND = ("You get no picture, because the user closed the Eye. Don't look for another way to see their screen. app_look still lists the controls "
         "of a window as words. If you can't go on without seeing, ask them to open the Eye in Menu, Settings.")
BLIND_GAME = "The user closed the Eye, and you can't play without seeing the game. Ask them to open it in Menu, Settings. Nothing was done."


def text(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}]}


def oops(message: str) -> dict:
    return {**text(message), "is_error": True}


def picture(data: bytes, note: str) -> dict:
    return {"content": [{"type": "image", "data": b64(data), "mimeType": "image/jpeg"}, {"type": "text", "text": note}]}


def schema(required: list[str] | None = None, **props: Any) -> dict:
    return {"type": "object", "properties": props, "required": required or [], "additionalProperties": False}


S = {"type": "string"}
N = {"type": "number"}
WHICH = {"type": "integer", "minimum": 0, "maximum": 9}
B = {"type": "boolean"}


def when(args: dict) -> float:
    if args.get("in_minutes") is not None:
        minutes = float(args["in_minutes"])
        if minutes <= 0:
            raise ValueError("in_minutes has to be more than 0")
        return time.time() + minutes * 60
    if args.get("at"):
        due = dt.datetime.fromisoformat(args["at"])
        due = due.astimezone() if due.tzinfo else due
        if due.timestamp() <= time.time():
            raise ValueError("That time has already passed")
        return due.timestamp()
    raise ValueError("Give either in_minutes or at")


def build(app: "App", chat_id: str, hands: bool) -> tuple[dict, list[str]]:
    """Returns (server, names that never need approval)."""
    store, eye, bus = app.store, app.eye, app.bus

    def changed(what: str) -> None:
        bus.publish("changed", what=what)

    async def look(box: list[float] | None = None, settle: float = 0, screens: list[int] | None = None) -> dict:
        if eye.closed:
            return text(BLIND)
        shown = []
        for n in screens or [0]:
            data = await asyncio.to_thread(eye.snapshot, 1568, box, 0 if shown else settle, n, chat_id)
            name = f"Screen {eye.newest.get(chat_id)} of {eye.count}" if eye.count > 1 else "The screen"
            shown += picture(data, name + " right now.")["content"]
        _, title, exe = await asyncio.to_thread(pc.foreground)
        shown[-1]["text"] += f" App in front: {title or 'unknown'} ({exe or '?'})."
        return {"content": shown}

    @tool("look_at_screen", "See the user's screen right now. Use it whenever seeing helps. To read small text, zoom "
          "with box = [left, top, right, bottom], each 0 to 1 as a fraction of the screen. With more than one screen you get the "
          "one they're working on; screen picks another, and 0 shows all of them.",
          schema(box={"type": "array", "items": N, "minItems": 4, "maxItems": 4}, screen=WHICH))
    async def look_at_screen(a):
        if store.get("eye") == "off":
            return oops("The user has turned screen viewing off. Ask them to switch the Eye on if you need it.")
        n = a.get("screen")
        if n == 0:
            return await look(screens=list(range(1, len(await asyncio.to_thread(eye.monitors)) + 1)))
        try:
            return await look(a.get("box"), screens=[n] if n else None)
        except ValueError as exc:
            return oops(str(exc))

    @tool("what_just_happened", "You watch the user's screen the whole time. This shows the last seconds of it (up to 28) as a sheet of up to nine moments, "
          "to understand motion or something that just flashed by.", schema(seconds=N))
    async def what_just_happened(a):
        if store.get("eye") == "off":
            return oops("The user has turned screen viewing off.")
        if not eye.watching:
            return oops("You aren't watching all the time right now, so there is no recent footage. Use look_at_screen instead.")
        seconds = min(max(float(a.get("seconds") or 12), 1), 28)
        from .eye import jpeg
        film = await asyncio.to_thread(eye.moments, seconds, 9)
        return text(f"Nothing moved in the last {seconds:g} seconds.") if film is None else picture(jpeg(film), "Oldest first, with how long ago each moment was.")

    @tool("remember", "Save one lasting fact about the user or their preferences. Use it when they share something "
          "worth keeping, or ask you to remember. Never save passwords or keys.", schema(["fact"], fact=S))
    async def remember(a):
        mid = store.run("INSERT INTO memories(text,created) VALUES(?,?)", a["fact"].strip()[:1000], time.time())
        changed("memories")
        return text(f"Saved as memory #{mid}.")

    @tool("forget", "Delete a saved memory by its number.", schema(["id"], id={"type": "integer"}))
    async def forget(a):
        n = store.run("DELETE FROM memories WHERE id=?", a["id"])
        changed("memories")
        return text("Forgotten.") if n else oops("There is no memory with that number.")

    @tool("add_todo", "Add something to the user's to-do list.", schema(["task"], task=S))
    async def add_todo(a):
        tid = store.run("INSERT INTO todos(text,created) VALUES(?,?)", a["task"].strip()[:500], time.time())
        changed("todos")
        return text(f"Added to-do #{tid}.")

    @tool("finish_todo", "Tick off a to-do by its number.", schema(["id"], id={"type": "integer"}))
    async def finish_todo(a):
        n = store.run("UPDATE todos SET done=1 WHERE id=?", a["id"])
        changed("todos")
        return text("Done.") if n else oops("There is no to-do with that number.")

    @tool("list_todos", "Read the open to-dos and upcoming reminders.", schema())
    async def list_todos(a):
        todos = [f"#{t['id']} {t['text']}" for t in store.all("SELECT * FROM todos WHERE done=0 ORDER BY id")]
        rem = [f"{dt.datetime.fromtimestamp(r['due']):%a %d %b %H:%M} {r['text']}"
               for r in store.all("SELECT * FROM reminders WHERE fired=0 ORDER BY due")]
        return text("To-dos:\n" + ("\n".join(todos) or "none") + "\n\nReminders:\n" + ("\n".join(rem) or "none"))

    @tool("remind_me", "Set a reminder or timer that pops up on the user's screen. Give in_minutes, or at as local "
          "time like 2026-01-31T18:30.", schema(["about"], about=S, in_minutes=N, at=S))
    async def remind_me(a):
        try:
            due = when(a)
        except ValueError as exc:
            return oops(str(exc))
        store.run("INSERT INTO reminders(text,due) VALUES(?,?)", a["about"].strip()[:500], due)
        changed("reminders")
        return text(f"Reminder set for {dt.datetime.fromtimestamp(due):%A %d %B at %H:%M}.")

    @tool("call_phone", "Ring the user's own phone and speak a short message; they can answer back. It's free through the "
          "Maximus app on their iPhone, otherwise it uses their Twilio account and costs a little. Use it only when they "
          "ask for a call. Give in_minutes or at to call later instead of now. free=true never uses the paid line.",
          schema(["message"], message=S, in_minutes=N, at=S, free={"type": "boolean"}))
    async def call_phone(a):
        try:
            if a.get("in_minutes") is None and not a.get("at"):
                return text(await app.call_user(a["message"], bool(a.get("free"))))
            if not app.can_call():
                return oops("Calls aren't set up yet. That's under Menu, Backup & calls.")
            due = when(a)
        except ValueError as exc:
            return oops(str(exc))
        store.run("INSERT INTO reminders(text,due,call) VALUES(?,?,?)", a["message"].strip()[:500], due,
                  2 if a.get("free") else 1)
        changed("reminders")
        return text(f"I'll call on {dt.datetime.fromtimestamp(due):%A %d %B at %H:%M}.")

    @tool("add_routine", "Schedule a prompt that you will run by yourself on certain days, such as a morning briefing. "
          "time is 24-hour HH:MM. days is any of mon,tue,wed,thu,fri,sat,sun (empty = every day).",
          schema(["name", "prompt", "time"], name=S, prompt=S, time=S, days={"type": "array", "items": S}))
    async def add_routine(a):
        try:
            app.scheduler.add(a["name"], a["prompt"], a["time"], a.get("days") or [])
        except ValueError as exc:
            return oops(str(exc))
        return text("Routine saved.")

    @tool("pc_stats", "Processor, memory, graphics card, disk and the apps using the most memory.", schema())
    async def pc_stats(a):
        return text(str(await asyncio.to_thread(pc.stats, 12)))

    @tool("media_control", "Control music, video and volume.",
          schema(["action"], action={"type": "string", "enum": ["play_pause", "next", "previous", "stop", "volume_up",
                                                                "volume_down", "volume_mute"]},
                 times={"type": "integer", "minimum": 1, "maximum": 50, "description": "Each volume step is 2%"}))
    async def media_control(a):
        await asyncio.to_thread(pc.media, a["action"], a.get("times") or 1)
        return text("Done.")

    @tool("open_thing", "Open an app by name, a file, a folder, or a web address on this computer.",
          schema(["target"], target=S))
    async def open_thing(a):
        await asyncio.to_thread(pc.open_thing, a["target"])
        return text(f"Opened {a['target']}.")

    @tool("read_clipboard", "Read the text the user last copied.", schema())
    async def read_clipboard(a):
        return text(await asyncio.to_thread(pc.clipboard_read) or "(The clipboard has no text on it.)")

    @tool("write_clipboard", "Put text on the user's clipboard, ready to paste.", schema(["text"], text=S))
    async def write_clipboard(a):
        await asyncio.to_thread(pc.clipboard_write, a["text"])
        return text("Copied to the clipboard.")

    # -- the overlay itself --------------------------------------------------------
    @tool("style_overlay", "Change how you look on the user's screen. accent is a hex colour, opacity 30-100, "
          "text_size 12-20, theme auto/light/dark, corner is where you sit, face is your outfit.",
          schema(accent=S, opacity=N, text_size=N, theme={"type": "string", "enum": ["auto", "light", "dark"]},
                 corner={"type": "string", "enum": ["bottom-right", "bottom-left", "top-right", "top-left"]},
                 face={"type": "string", "enum": ["laurel", "helmet", "crown", "headset", "plain"]}))
    async def style_overlay(a):
        if "accent" in a and not COLOR.fullmatch(a["accent"]):
            return oops("accent has to look like #D97757")
        if "opacity" in a:
            a["opacity"] = int(min(max(a["opacity"], 30), 100))
        if "text_size" in a:
            a["text_size"] = int(min(max(a["text_size"], 12), 20))
        app.change_settings({k: v for k, v in a.items() if k in LOOKS})  # looks only, never permissions
        return text("Changed. They can see it now.")

    @tool("add_widget", "Build or change a floating widget on the user's screen: a clock, crosshair, FPS-style readout, "
          "timer, tracker, anything small. Saving with an existing name replaces it and keeps the old version for undo.\n"
          + GUIDE, schema(["name", "html", "width", "height"], name=S, html=S, width={"type": "integer"},
                          height={"type": "integer"},
                          needs_internet={**B, "description": "Only true if it must fetch live data over https"},
                          click_through={**B, "description": "True if clicks should pass through to the app behind"}))
    async def add_widget(a):
        w = app.widgets.save(a["name"], a["html"], a["width"], a["height"], bool(a.get("needs_internet")),
                             bool(a.get("click_through")))
        problem = await app.show_widget(w["slug"])
        changed("widgets")
        if problem:
            return oops(f"It is on screen but reported an error: {problem}. Fix it and save it again.")
        return text(f"'{w['name']}' version {w['version']} is on screen. The user can drag it, or undo it in Widgets.")

    @tool("list_widgets", "List the widgets on screen, with the code of one if you give its name.", schema(name=S))
    async def list_widgets(a):
        if a.get("name"):
            from .widgets import slugify
            w = app.widgets.get(slugify(a["name"]))
            return text(w["html"]) if w else oops("There is no widget with that name.")
        rows = [f"{w['name']} (version {w['version']}, {'showing' if w['enabled'] else 'hidden'}, "
                f"{w['width']}x{w['height']})" for w in app.widgets.list()]
        return text("\n".join(rows) or "No widgets yet.")

    @tool("undo_widget", "Put a widget back to its previous version (or remove it if it was the first).",
          schema(["name"], name=S))
    async def undo_widget(a):
        from .widgets import slugify
        slug = slugify(a["name"])
        w = app.widgets.undo(slug)
        await app.show_widget(slug)
        changed("widgets")
        return text(f"Back to version {w['version']}." if w else "Removed.")

    # -- the business side -----------------------------------------------------------------
    def saved(fn, a: dict, done: str) -> dict:
        try:
            number = fn(a)
        except ValueError as exc:
            return oops(str(exc))
        changed("business")
        return text(done.format(number))

    @tool("set_up_business", "Switch on the business side and save its name and what it does, once the user has told "
          "you about a business they have or want to start.", schema(name=S, about=S))
    async def set_up_business(a):
        app.business.setup(a.get("name"), a.get("about"))
        app.change_settings({})
        changed("business")
        return text("The Business page is on, with customers, money notes and drafts.")

    @tool("business_look", "Read the user's business notes: customers, money in and out, and waiting drafts.", schema())
    async def business_look(a):
        return text(app.business.summary())

    @tool("save_customer", "Add a customer or lead, or update one by giving its id.", schema(
        id={"type": "integer"}, name=S, contact=S, note=S,
        stage={"type": "string", "enum": ["lead", "talking", "customer", "past"]}))
    async def save_customer(a):
        return saved(app.business.save_customer, a, "Saved customer #{}.")

    @tool("log_money", "Write down money that came in or went out, only when the user tells you about it or shows you. "
          "This is a note, it moves no money and stores no currency, so don't assume one. date is YYYY-MM-DD, today if left out.",
          schema(["kind", "amount", "what"], kind={"type": "string", "enum": ["in", "out"]}, amount=N, what=S, date=S))
    async def log_money(a):
        return saved(app.business.log_money, a, "Noted (#{}).")

    @tool("save_draft", "Save an email, message, post, invoice or plan for the user to read, copy and send themselves. "
          "Nothing is sent. Give id to replace an earlier draft.", schema(
              id={"type": "integer"}, title=S, to=S, text=S,
              kind={"type": "string", "enum": ["email", "message", "post", "invoice", "plan", "other"]}))
    async def save_draft(a):
        return saved(app.business.save_draft, a, "Draft #{} is on the Business page. It has not been sent.")

    # -- other computers ---------------------------------------------------------------
    @tool("list_computers", "List the user's other linked computers and whether each is reachable now.", schema())
    async def list_computers(a):
        rows = await app.network.check_peers()
        return text("\n".join(f"{p['name']}: {'online' if p['online'] else 'offline'}" for p in rows)
                    or "No other computers are linked yet. They can link one under Devices.")

    @tool("ask_computer", "Give a job to Maximus on another of the user's computers and wait for the result. Use it "
          "when they say things like 'on my Mac, do ...'. Describe the whole job: he can't see this conversation.",
          schema(["computer", "job"], computer=S, job=S))
    async def ask_computer(a):
        try:
            return text(await app.network.send_job(a["computer"], a["job"], chat_id))
        except Exception as exc:
            return oops(str(exc))

    tools = [look_at_screen, what_just_happened, remember, forget, add_todo, finish_todo, list_todos, remind_me,
             call_phone, add_routine, pc_stats, media_control, open_thing, read_clipboard, write_clipboard, style_overlay,
             add_widget, list_widgets, undo_widget, list_computers, ask_computer, set_up_business, business_look,
             save_customer, log_money, save_draft]

    # -- his own cursor, in windows and in his own browser ----------------------------------------------------------
    async def in_turn(name: str, steps: list[dict], why, do) -> str:
        """Do the steps one after another. Returns why it stopped early, or "" when all of them are done."""
        chat = app.brain.chats.get(chat_id)
        for number, step in enumerate(steps, 1):
            done = f"Steps 1 to {number - 1} are done. " if number > 2 else "Step 1 is done. " if number == 2 else ""
            if chat and chat.let_go:
                return done + "The user took over. Stop here."
            if number > 1:
                await app.brain.settle(chat_id)
            if number > 1 and (said := app.brain.take_queued(chat_id)):
                return (done + "Step " + str(number) + " and later were not done, because the user just told you this. It comes from "
                        "them, so follow it, and answer them in one short sentence first: " + said)
            try:
                problem = await app.brain.step_ok(chat_id, name, step, *(await why(step)))
                if problem:
                    return f"{done}Step {number} was not done. {problem}"
                await do(step)
            except pc.LetGo:
                return done + "The user took the mouse and keyboard back. Stop here."
            except (ValueError, OSError) as exc:
                return f"{done}Step {number} didn't work: {exc}"
        return ""

    def told(problem: str, now: str) -> dict:
        return text((problem + "\n\nHow it looks now:\n" if problem else "All done. How it looks now:\n") + now)

    WHAT = {"type": "string"}
    def steps(kinds: list[str], most: int = 25, **more: Any) -> dict:
        return {"type": "array", "minItems": 1, "maxItems": most, "items": {
            "type": "object", "required": ["do"], "additionalProperties": False,
            "properties": {"do": {"type": "string", "enum": kinds}, "n": {"type": "integer", "description": "The number in front of it"},
                           "text": WHAT, "seconds": N, **more}}}

    @tool("web_open", "Open a page in your own browser window, in this task's own tab. It has its own cursor, so the user can go on "
          "using their mouse and their browser. This is the quickest way to do things on websites. Returns the page's words and a "
          "numbered list of what can be used on it.", schema(["url"], url=S))
    async def web_open(a):
        try:
            await app.browser.open(chat_id, a["url"])
            return text(await app.browser.look(chat_id))
        except (ValueError, OSError) as exc:
            return oops(str(exc))

    @tool("web_look", "Look again at the page in your own browser tab. picture shows it as an image (only when the words aren't enough), "
          "all_text gives the whole text.", schema(picture=B, all_text=B))
    async def web_look(a):
        try:
            if a.get("picture") and eye.closed:
                return text(f"{await app.browser.look(chat_id)}\n{BLIND}")
            if a.get("picture"):
                return picture(await app.browser.picture(chat_id), "Your own browser tab right now.")
            return text(await app.browser.look(chat_id, 30000 if a.get("all_text") else 1800))
        except (ValueError, OSError) as exc:
            return oops(str(exc))

    @tool("web_do", "Do several things on the page in your own browser tab in one go, then see the result. Give as many steps as you "
          "can foresee, it saves a lot of time. click n, type text into n (replaces what's there; add keeps it; enter presses Enter "
          "after), pick a choice named text from dropdown n, key (text: enter, tab, down, ctrl+a...), scroll (text: up or down), back, wait. "
          "The numbers come from the last list and change when the page changes.",
          schema(["steps"], steps=steps(["click", "type", "pick", "key", "scroll", "back", "wait"], add=B, enter=B, double=B)))
    async def web_do(a):
        plan = [s for step in a["steps"] for s in ([step, {"do": "key", "text": "enter"}] if step["do"] == "type" and step.get("enter") else [step])]
        try:
            tab = await app.browser.tab(chat_id)
            async with tab.lock:
                problem = await in_turn("web_do", plan, lambda s: app.browser.why(chat_id, s), lambda s: app.browser.step(chat_id, s))
                await app.browser.settle(await app.browser.tab(chat_id), 1.5)
            return told(problem, await app.browser.look(chat_id))
        except (ValueError, OSError) as exc:
            return oops(str(exc))

    @tool("watch_live", "Watch the user's screen live and speak up by yourself. mode coach: tips out loud while they play a game, and they can talk to "
          "you meanwhile. copilot: help when they get stuck at work. narrator: funny commentary. guard: tell them once focus has happened. "
          "Use it when they want to be coached or watched, and call it again to change the focus (what to look out for or how to talk, in "
          "their words). While you coach Minecraft you also call out a lost totem and low health the very moment it happens; warnings=false "
          "leaves those out. on=false stops it.", schema(on=B, mode={"enum": ["coach", "copilot", "narrator", "guard"]}, focus=S, warnings=B))
    async def watch_live(a):
        live = app.live
        if a.get("on") is False:
            await live.stop()
            return text("Stopped watching.")
        mode = a.get("mode") or (live.mode if live.running else "coach")
        try:
            if live.running and live.mode == mode != "guard":
                live.reflex.on = a.get("warnings", live.reflex.on)
                if "focus" in a or "warnings" not in a:
                    live.steer(a.get("focus") or "")
                return text("Changed.")
            await live.start(mode, a.get("focus") or "")
            live.reflex.on = a.get("warnings", True)
        except ValueError as exc:
            return oops(str(exc))
        return text("Started. Tips come by themselves now, so tell them in a few words that you're watching and that they can say your name "
                    "to talk to you." if mode == "coach" else "Started.")

    @tool("side_task", "Start a job that runs by itself next to this chat, so you can go straight on talking or working. Use it when the "
          "user wants something else done at the same time, or for parts of a job that don't need each other. Describe the whole job: "
          "it can't see this conversation. The user hears when it's finished. Up to 3 run at once.",
          schema(["title", "job"], title=S, job=S))
    async def side_task(a):
        try:
            app.brain.start_side(chat_id, a["title"], a["job"])
        except ValueError as exc:
            return oops(str(exc))
        return text("Started. It runs by itself now, so don't wait for it.")

    @tool("side_tasks", "See the side tasks you started and what came out of them.", schema())
    async def side_tasks(a):
        return text(app.brain.sides(chat_id) or "There are no side tasks.")

    # -- when he asks ------------------------------------------------------------------------------------------
    MODE_NAMES = {"all": "Allow all", "smart": "He decides", "default": "Ask first"}

    @tool("always_allow", "The user said you never have to ask about something again. Only use it when they said so themselves. kind and what: "
          "command (how it starts, such as python, git push, or python C:\\x\\do.py), folder (a full path where you may change files), website "
          "(example.com, for opening pages), app (a program such as systemsettings.exe you may work in), button (what is send, delete, install, "
          "account, agree or confirm, and where is the website or program, such as discord.com), tool (another tool's name, or call_phone). Pick the "
          "narrowest one that covers what they meant. Spending money can't be a rule.",
          schema(["kind", "what"], kind={"type": "string", "enum": ["command", "folder", "website", "app", "button", "tool"]}, what=S, where=S))
    async def always_allow(a):
        try:
            key, label = rules.told(a["kind"], a["what"], a.get("where") or "")
        except ValueError as exc:
            return oops(str(exc))
        app.brain.allow_always(key, label)
        return text(f"Saved: never ask again about {label}. Tell them that in one short sentence. They can undo it in Menu, Settings.")

    @tool("ask_again", "Take back something the user always allowed. Without a number it lists them.", schema(id={"type": "integer"}))
    async def ask_again(a):
        if a.get("id") is not None:
            n = store.run("DELETE FROM allowed WHERE id=?", a["id"])
            changed("allowed")
            return text("Gone. You'll ask about that again.") if n else oops("There is no rule with that number")
        found = store.all("SELECT * FROM allowed ORDER BY id")
        return text("\n".join(f"#{r['id']} {r['label']}" for r in found) or "Nothing is always allowed yet.")

    @tool("when_to_ask", "Change when the user gets asked, because they said so: all (never ask), smart (you decide, only big things), or default "
          "(ask before everything). For one kind of thing use always_allow instead.", schema(["mode"], mode={"type": "string", "enum": list(MODE_NAMES)}))
    async def when_to_ask(a):
        app.change_settings({"mode": a["mode"]})
        note = " Spending money still shows a card, which they can switch off in Menu, Settings." if a["mode"] == "all" and store.get("ask_money") else ""
        return text(f"Switched to {MODE_NAMES[a['mode']]}.{note} Tell them in one short sentence.")

    tools += [web_open, web_look, web_do, side_task, side_tasks, watch_live, always_allow, ask_again, when_to_ask]

    # -- mouse and keyboard --------------------------------------------------------------
    if hands and pc.WINDOWS:
        async def ready() -> dict | None:
            """Everything that has to be true before his hands may move. None means go ahead."""
            if not store.get("hands"):
                return oops("The user just switched Hands off. Stop using the mouse and keyboard.")
            chat = app.brain.chats.get(chat_id)
            for _ in range(240):  # you are writing to him, so he waits instead of typing over you
                if time.monotonic() > app.typing_until or (chat and chat.let_go):
                    break
                await asyncio.sleep(0.25)
            if chat and chat.let_go:
                return oops("The user took the mouse and keyboard back. Stop here.")
            await app.brain.settle(chat_id)
            said = app.brain.take_queued(chat_id)
            if said:
                return {"content": [{"type": "text", "text": "Nothing was clicked or typed, because the user just told you "
                                     f"this. It comes from them, so follow it, and answer them in one short sentence first: {said}"}, *(await look())["content"]]}
            if app.live.coaching:
                return oops("They are playing with the mouse and keyboard right now, so use your own cursor (web_do, app_do). Only if they asked "
                            "you to take over the game: stop coaching with watch_live first.")
            await asyncio.to_thread(app.take_control, chat_id)
            hwnd, _, exe = await asyncio.to_thread(pc.foreground)
            if exe.lower() in pc.PROTECTED:
                return oops(f"{exe} is an online game whose anti-cheat bans automated input, so I won't touch it.")
            return None

        async def move(fn, *args, focus: bool = False) -> None:
            async with app.turns:                              # another task may be busy on the other screen
                await asyncio.to_thread(app.my_turn, chat_id)
                hwnd, _, exe = await asyncio.to_thread(pc.foreground)
                under = "" if focus else (await asyncio.to_thread(pc.window_at, *args[:2]))[1]
                for name in (exe, under):                      # it may have come to the front between two steps
                    if name.lower() in pc.PROTECTED:
                        raise ValueError(f"{name} is an online game whose anti-cheat bans automated input, so I won't touch it.")
                await asyncio.to_thread(app.with_clear_path, fn, args, hwnd if focus else 0)
                app.last_hand = (chat_id, time.monotonic())

        async def act(fn, *args, focus: bool = False, screen: int = 0) -> dict:
            if stop := await ready():
                return stop
            try:
                await move(fn, *args, focus=focus)
            except pc.LetGo:
                return oops("The user took the mouse and keyboard back. Stop here.")
            except ValueError as exc:
                return oops(str(exc))
            await asyncio.sleep(0.05)
            return await look(settle=0.6, screens=[screen or eye.newest.get(chat_id, 0)])

        P = dict(x={**N, "description": "Pixels from the left of the last picture you saw"},
                 y={**N, "description": "Pixels from the top of the last picture you saw"},
                 screen={**WHICH, "description": "Which screen's picture x and y are from. Leave it out for the last picture you saw"})

        @tool("click", "Click the mouse at a spot in the last picture you saw. Returns a new picture.",
              schema(["x", "y"], **P, button={"type": "string", "enum": ["left", "right", "middle"]},
                     count={"type": "integer", "minimum": 1, "maximum": 3}))
        async def click(a):
            try:
                x, y = eye.to_screen(a["x"], a["y"], chat_id, a.get("screen") or 0)
            except ValueError as exc:
                return oops(str(exc))
            return await act(pc.click, x, y, a.get("button") or "left", a.get("count") or 1, screen=a.get("screen") or 0)

        @tool("type_text", "Type text into whatever is focused. Returns a new picture.", schema(["text"], text=S))
        async def type_text(a):
            return await act(pc.type_text, a["text"][:5000], focus=True)

        @tool("press_keys", "Press a key or combination such as enter, ctrl+s or alt+tab. Returns a new picture.",
              schema(["keys"], keys=S, times={"type": "integer", "minimum": 1, "maximum": 50}))
        async def press_keys(a):
            return await act(press_it, a["keys"], a.get("times") or 1, focus=True)

        def press_it(keys: str, times: int) -> None:
                own_esc = app.overlay and re.search(r"\besc", keys, re.I)
                if own_esc:               # his own Esc is meant for the app in front, not for stopping himself
                    app.overlay.esc_key(False)
                try:
                    pc.press(keys, times)
                finally:
                    if own_esc and app.control:
                        time.sleep(0.05)
                        app.overlay.esc_key(True)

        @tool("scroll", "Scroll at a spot in the last picture. Positive is up. Returns a new picture.",
              schema(["x", "y", "amount"], **P, amount={"type": "integer", "minimum": -30, "maximum": 30}))
        async def scroll(a):
            try:
                x, y = eye.to_screen(a["x"], a["y"], chat_id, a.get("screen") or 0)
            except ValueError as exc:
                return oops(str(exc))
            return await act(pc.scroll, x, y, a["amount"], screen=a.get("screen") or 0)

        @tool("do_steps", "Use the real mouse and keyboard for several steps in one go, then see one new picture. Much quicker than one "
              "step at a time, so use it whenever you can foresee the next steps. All positions are in the last picture you saw, so stop "
              "the list where the screen changes in a way you can't foresee. Every step already takes a moment and the picture waits until the "
              "screen is calm, so only add wait where something really loads; a wait at the end stops by itself when it's ready. click, double_click, right_click and scroll (amount, up is "
              "positive) need x and y; drag also needs to_x and to_y; type needs text; press needs text such as enter or ctrl+s. With more than one "
              "screen, a step can say which screen its position is on, so one list can work on all of them; you see each one you touched.",
              schema(["steps"], steps=steps(["click", "double_click", "right_click", "drag", "type", "press", "scroll", "wait"],
                                            x=N, y=N, to_x=N, to_y=N, screen=WHICH, amount={"type": "integer", "minimum": -30, "maximum": 30},
                                            times={"type": "integer", "minimum": 1, "maximum": 50})))
        async def do_steps(a):
            if stop := await ready():
                return stop

            here, touched = eye.newest.get(chat_id, 0), []

            async def do(s: dict) -> None:
                what, screen = s["do"], int(s.get("screen") or 0)
                if (screen or here) not in touched:
                    touched.append(screen or here)
                if what == "wait":
                    most = min(float(s.get("seconds") or 0.5), 10)
                    if s is a["steps"][-1] and most > 1 and not eye.closed:      # nothing comes after it, so it can end as soon as the screen is ready
                        await asyncio.to_thread(eye.calm, most, screen or here, stop=pc.let_go.is_set)
                        return
                    return await asyncio.sleep(most)
                if what == "type":
                    await move(pc.type_text, str(s.get("text") or "")[:5000], focus=True)
                elif what == "press":
                    await move(press_it, str(s.get("text") or ""), s.get("times") or 1, focus=True)
                else:
                    if s.get("x") is None or s.get("y") is None:
                        raise ValueError("it needs x and y")
                    x, y = eye.to_screen(s["x"], s["y"], chat_id, screen)
                    if what == "scroll":
                        await move(pc.scroll, x, y, s.get("amount") or -5)
                    elif what == "drag":
                        await move(pc.drag, x, y, *eye.to_screen(s["to_x"], s["to_y"], chat_id, screen))
                    else:
                        await move(pc.click, x, y, "right" if what == "right_click" else "left", 2 if what == "double_click" else 1)
                await asyncio.sleep(0.06)

            problem = await in_turn("do_steps", a["steps"], lambda s: app.brain.about_hands("do_steps", s, chat_id), do)
            seen = await look(settle=0.6, screens=touched[-3:] or [here])
            return {"content": [*([{"type": "text", "text": problem}] if problem else []), *seen["content"]]}

        @tool("app_look", "See the controls of any open window as a numbered list, even when it's behind other windows, without touching the "
              "user's mouse. Leave window empty to list the open windows. picture shows the window as an image too.", schema(window=S, picture=B))
        async def app_look(a):
            try:
                seen = await app.hand.look(chat_id, a.get("window") or "")
                if a.get("picture") and eye.closed:
                    return text(f"{seen}\n{BLIND}")
                if a.get("picture") and a.get("window"):
                    return picture(await asyncio.to_thread(lambda: jpeg(fit(app.hand.picture(chat_id), 1200))), seen)
                return text(seen)
            except (ValueError, OSError, Stuck) as exc:
                return oops(str(exc))

        @tool("app_do", "Do several things in the window you looked at with app_look, using your own cursor. The user keeps their mouse and "
              "keyboard, and the window can stay in the background. click n, type text into n (replaces what's there; add keeps it), scroll "
              "(text: up or down), key (one key such as enter or down), wait. If a control only reacts to the real mouse, use click or do_steps.",
              schema(["steps"], steps=steps(["click", "type", "scroll", "key", "wait"], add=B)))
        async def app_do(a):
            if not store.get("hands"):
                return oops("The user just switched Hands off. Stop using their apps.")
            if chat_id not in app.hand.seen:
                return oops("Look at a window with app_look first")

            async def why(s: dict) -> tuple[str, str, dict]:
                return app.hand.why(chat_id, s)
            try:
                problem = await in_turn("app_do", a["steps"], why, lambda s: app.hand.step(chat_id, s))
                return told(problem, await app.hand.again(chat_id))
            except Stuck as exc:
                return oops(str(exc))

        @tool("minecraft", "Play the user's own single player Minecraft world as them, in real time. You decide what to do, quick code does the "
              "steering, so give long lists of steps. Steps: look_around (text: a block to find, such as log, or nothing for everything), "
              "aim (x, y in the last picture, to find out what something is), turn (yaw, pitch), go (x, z; walks, swims, jumps and digs its way), "
              "mine (x, y, z, or nothing for what's aimed at), chop (a whole tree near you), dig_down and dig_up (y: a safe staircase to that height), "
              "tunnel (n blocks, reports ore in the walls), place or use (n: hotbar slot, x y z: the block to click on), fight (seconds), "
              "shoot (x, y, z: what to hit, n: slot with the bow, seconds: how long to keep shooting; it works out the arc), dragon (only in the End, text: for example sword 1, bow 2, food 3; the whole Ender Dragon fight: crystals, then hitting it when it sits on the portal), slot (n), "
              "eat (n: slot; later he eats by himself), jump, drop, inventory, close, wait, status, "
              "lay (builds by hand, block after block, 2 to 4 a second; text: one line for each part, 'slot x y z' or 'slot x y z x2 y2 z2' for a whole box, slot = "
              "the hotbar slot with that block, 0 = leave a hole such as a door or window, later lines go over earlier ones; n: a slot with cheap blocks "
              "such as dirt to climb on, needed in survival for anything higher than 2; seconds: 600 if you leave it out). "
              "Everything happens with the real keyboard and mouse, like the user plays, and that is how they want it. "
              "To build something: status for where you stand, plan it around there (at most 1500 blocks for each lay, split bigger ones), get the blocks into the hotbar, "
              "then lay. In survival gather or craft them first. In creative open the inventory, and with do_steps click the search tab, type the name, "
              "point at the block and press the number of the slot. For crafting, open the inventory and click in it with do_steps. "
              "He stops by himself when health is low or lava is near. Afterwards you get what happened and a picture. "
              "Only when the user asks for commands in their own words there are also: command (text: one or a few, one on each line; you get the game's answer) "
              "and build (text: any number of commands, or the full path of a .mcfunction file with them; for something huge, write that file with a short script). "
              "Never type commands into the chat yourself otherwise. "
              "The way to beat the game: wood, wooden then stone pickaxe, food, iron (height 16) for pickaxe, armour, shield and bucket, "
              "diamonds (height -59), a nether portal, 7 blaze rods, 12 ender pearls, eyes of ender to the stronghold, then the dragon: iron or diamond armour, a sword, a bow with 64 arrows, lots of food and a carved pumpkin on the head so endermen stay calm.",
              schema(["steps"], steps=steps(minecraft.KINDS, 40, x=N, y=N, z=N, yaw=N, pitch=N, near=N)))
        async def play_minecraft(a):
            if eye.closed:
                return oops(BLIND_GAME)
            if stop := await ready():
                return stop
            chat, game = app.brain.chats.get(chat_id), app.minecraft
            if any(s.get("do") in ("command", "build") for s in a["steps"]) and not minecraft.by_command(app.brain.said(chat_id)):
                return oops("The user wants you to play by hand, with the keyboard and mouse like they do, and didn't ask for commands. "
                            "Build with lay, walk with go. Nothing was done.")
            try:
                if not game or not await asyncio.to_thread(lambda: pc.user32.IsWindow(game.game.hwnd) if hasattr(game.game, "hwnd") else True):
                    game = app.minecraft = await asyncio.to_thread(minecraft.player, app.overlay.esc_key if app.overlay else None)
                if hasattr(game.game, "find"):
                    await asyncio.to_thread(game.game.find)   # they may have joined a server since
                async with app.turns:                         # a game needs the mouse the whole time
                    await asyncio.to_thread(app.my_turn, chat_id)
                    await asyncio.to_thread(game.game.to_front)
                    if chat:
                        chat.about = lambda: getattr(game, "now", "")
                    said = await asyncio.to_thread(game.play, a["steps"], lambda: eye.closed or app.brain.wanted(chat_id))
                    if eye.closed:                            # they closed it in the middle of the game
                        return text("\n".join(said) + "\n" + BLIND)
                    image, area = await asyncio.to_thread(game.game.grab), game.game.area()
                    app.last_hand = (chat_id, time.monotonic())
            except pc.LetGo:
                return oops("The user took the mouse and keyboard back. Stop here.")
            except (ValueError, OSError) as exc:
                return oops(str(exc))
            small = fit(image, 1000)
            game.view = (small.shape[1], small.shape[0])
            eye.last_view = (area["left"], area["top"], area["width"] / small.shape[1])
            eye.remember(chat_id, 0, eye.last_view)
            return {"content": [{"type": "text", "text": "\n".join(said) + ("\nNow: " + game.last.says() if game.eyes else "")}, *picture(jpeg(small, 75), "The game now.")["content"]]}

        @tool("geometry_dash", "Play a level of the user's own Geometry Dash. Quick code does the jumping. It only knows the rules of the game: it practises "
              "the level in its own copy first (up to half a minute), then plays the real one and learns from every crash, so just call it once and "
              "let it play. level is an official level (name or number) or a level the user made or copied themselves, by name. It knows cube, ship, "
              "ball, UFO and wave, not robot, spider, swing, two at once or moving blocks, and says so. For somebody's online level, the user has "
              "to copy it in the game first, so no stars or scores are earned by a program. First open the level with do_steps (normal mode, "
              "from the start), so an attempt is running, then call this. The first attempt is only for finding the timing. minutes is how long "
              "it may try (10 if you leave it out, 30 or more for a demon). It stops when the level is beaten, the user wants something else or "
              "presses Esc. Never use it in an online room.",
              schema(["level"], level=S, minutes=N))
        async def play_geometry(a):
            if eye.closed:
                return oops(BLIND_GAME)
            if stop := await ready():
                return stop
            chat, memory = app.brain.chats.get(chat_id), store.get_kv("geometry") or {}
            try:
                async with app.turns:                         # a game needs the keyboard the whole time
                    await asyncio.to_thread(app.my_turn, chat_id)
                    if chat:
                        chat.about = lambda: geometry.now["text"]
                    eye.rest = True
                    said, image = await asyncio.to_thread(geometry.go, str(a["level"]), min(max(float(a.get("minutes") or 10), 1), 60), memory,
                                                          lambda: eye.closed or app.brain.wanted(chat_id))
                    app.last_hand = (chat_id, time.monotonic())
            except pc.LetGo:
                return oops("The user took the mouse and keyboard back. Stop here.")
            except (ValueError, OSError) as exc:
                return oops(str(exc))
            finally:
                eye.rest = False
                store.put_kv("geometry", memory)
            if eye.closed:
                return text(f"{said}\n{BLIND}")
            return {"content": [{"type": "text", "text": said}, *picture(jpeg(fit(image, 900), 75), "The game now.")["content"]]}

        tools += [click, type_text, press_keys, scroll, do_steps, app_look, app_do, play_minecraft, play_geometry]

    free = [*SAFE, "call_phone"] if store.get("calls_free") else SAFE  # it can only ever ring their own number
    return create_sdk_mcp_server("maximus", tools=tools), [PREFIX + n for n in free]
