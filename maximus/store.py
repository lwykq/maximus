"""Everything Maximus remembers, in one SQLite file under data/."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("MAXIMUS_DATA") or ROOT / "data")

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
  id TEXT PRIMARY KEY, title TEXT, session_id TEXT, cwd TEXT, created REAL, updated REAL, pinned INTEGER DEFAULT 0,
  paid REAL DEFAULT 0);  -- what this chat cost so far, because the engine starts counting from there when it is reopened
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id TEXT, role TEXT, blocks TEXT, created REAL);
CREATE INDEX IF NOT EXISTS messages_chat ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS memories(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, created REAL);
CREATE TABLE IF NOT EXISTS todos(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, done INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS reminders(id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT, due REAL, fired INTEGER DEFAULT 0, call INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS routines(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, prompt TEXT, at TEXT, days TEXT,
  enabled INTEGER DEFAULT 1, last_run REAL DEFAULT 0, chat_id TEXT);
CREATE TABLE IF NOT EXISTS prompts(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, text TEXT);
CREATE TABLE IF NOT EXISTS usage(day TEXT, model TEXT, kind TEXT, turns INTEGER, tokens_in INTEGER, tokens_out INTEGER,
  cost REAL DEFAULT 0, PRIMARY KEY(day, model, kind));
CREATE TABLE IF NOT EXISTS customers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, contact TEXT, stage TEXT, note TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS money(id INTEGER PRIMARY KEY AUTOINCREMENT, day TEXT, kind TEXT, cents INTEGER, what TEXT);
CREATE TABLE IF NOT EXISTS drafts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, title TEXT, person TEXT, text TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS allowed(id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, label TEXT, created REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""

DEFAULTS: dict[str, Any] = {
    "model": "sonnet",
    "effort": "medium",
    "day_limit": 2,  # dollars a day, 0 = no limit
    "mode": "smart",  # all: never ask | smart: he decides what needs asking | default: always ask | acceptEdits | plan
    "ask_money": True,  # still ask before spending money when the mode is "all"
    "theme": "auto",
    "eye": "ask",  # off | ask: may Maximus look at the screen when it is useful
    "attach_screen": False,  # send a fresh screenshot with every message
    "hands": False,  # may Maximus use mouse and keyboard (asks before each task)
    "speak": False,
    "speak_back": True,  # answer out loud when spoken to
    "wake_word": False,  # listen for his name all the time (on this computer only)
    "sleep_after": 3,  # minutes without talking to him before he dozes off, 0 = never
    "accent": "#3E6C96",
    "opacity": 100,
    "text_size": 14,
    "corner": "bottom-right",
    "face": "laurel",  # outfit: laurel | helmet | crown | headset | plain
    "sound": True,
    "lan": False,  # let paired phones and computers connect
    "hide_from_capture": False,
    "live_minutes": 10,
    "coach_minutes": 120,  # a game takes longer than the other kinds of watching
    "coach_aloud": True,  # you can't read while you play
    "live_model": "haiku",
    "monitor": -1,  # -1 is every screen
    "workspace": str(Path.home() / "Desktop"),
    "name": "",
    "business": False,
    "business_name": "",
    "business_about": "",
    "grok_auto": True,  # only matters once a Grok key is saved
    "grok_model": "grok-4.7",
    "phone_number": "",
    "twilio_from": "",
    "calls_in": False,  # let the user ring Maximus
    "calls_free": False,  # may he ring them without asking first
}

MODELS = ("haiku", "sonnet", "opus", "fable")  # the engine always maps these to the newest version
CHOICES: dict[str, tuple] = {
    "model": (*MODELS, "grok"), "live_model": MODELS, "effort": ("low", "medium", "high", "xhigh", "max"),
    "mode": ("all", "smart", "default", "acceptEdits", "plan"), "theme": ("auto", "light", "dark"), "eye": ("off", "ask"),
    "corner": ("bottom-right", "bottom-left", "top-right", "top-left"),
    "face": ("laurel", "helmet", "crown", "headset", "plain"),
}
RANGES: dict[str, tuple] = {
    "day_limit": (0, 500), "opacity": (30, 100), "text_size": (12, 20), "live_minutes": (1, 120), "coach_minutes": (5, 240), "sleep_after": (0, 240), "monitor": (-1, 8)}

STARTER_PROMPTS = [
    ("explain", "Explain what is on my screen right now in simple words."),
    ("fix", "Look at my screen, find the error or problem, and tell me exactly how to fix it."),
    ("rewrite", "Read my clipboard, rewrite the text so it is clear and friendly, and put the result back on my clipboard."),
    ("translate", "Read my clipboard and translate it into English."),
    ("brief", "Give me a quick briefing: my open to-dos, upcoming reminders, how my PC is doing, and the weather and top news for where I am (ask me where once and remember it)."),
    ("slow", "Check my PC stats and tell me what is slowing it down and what I could safely close."),
]


class Store:
    def __init__(self, path: Path | str | None = None):
        if path is None:
            DATA.mkdir(parents=True, exist_ok=True)
            path = DATA / "maximus.db"
        self._lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.executescript(SCHEMA)
            if not self.db.execute("SELECT 1 FROM settings WHERE key='seeded'").fetchone():
                self.db.executemany("INSERT OR IGNORE INTO prompts(name,text) VALUES(?,?)", STARTER_PROMPTS)
                self.db.execute("INSERT INTO settings VALUES('seeded','true')")
            self.db.commit()

    # -- plumbing ---------------------------------------------------------
    def run(self, sql: str, *args: Any) -> int:
        with self._lock:
            cur = self.db.execute(sql, args)
            self.db.commit()
            return cur.lastrowid if sql.lstrip()[:6].upper() == "INSERT" else cur.rowcount

    def all(self, sql: str, *args: Any) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def one(self, sql: str, *args: Any) -> dict | None:
        rows = self.all(sql, *args)
        return rows[0] if rows else None

    # -- settings ---------------------------------------------------------
    def settings(self) -> dict[str, Any]:
        saved = {r["key"]: json.loads(r["value"]) for r in self.all("SELECT * FROM settings")}
        return {k: saved.get(k, v) for k, v in DEFAULTS.items()}

    def get(self, key: str) -> Any:
        return self.settings()[key]

    def set(self, key: str, value: Any) -> None:
        if key not in DEFAULTS:
            raise KeyError(key)
        kind = type(DEFAULTS[key])
        if kind in (int, float) and type(value) in (int, float):
            value = kind(value)
        if type(value) is not kind:
            raise ValueError(f"{key} should be a {kind.__name__}")
        if key in CHOICES and value not in CHOICES[key]:
            raise ValueError(f"{key} can't be '{value}'")
        if key in RANGES:
            low, high = RANGES[key]
            value = min(max(value, low), high)
        if key in ("phone_number", "twilio_from") and value:
            value = re.sub(r"[\s().-]", "", value)
            if not re.fullmatch(r"\+[1-9]\d{7,14}", value):
                raise ValueError("Write phone numbers with + and the country code, like +15551234567")
        if key == "accent" and not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            raise ValueError("The colour should look like #D97757")
        self.run("INSERT OR REPLACE INTO settings VALUES(?,?)", key, json.dumps(value))

    def put_kv(self, key: str, value: Any) -> None:
        """Small internal state that is not a user setting."""
        self.run("INSERT OR REPLACE INTO settings VALUES(?,?)", f"_{key}", json.dumps(value))

    def get_kv(self, key: str) -> Any:
        row = self.one("SELECT value FROM settings WHERE key=?", f"_{key}")
        return json.loads(row["value"]) if row else None

    # -- chats ------------------------------------------------------------
    def new_chat(self, title: str = "New chat", cid: str = "") -> str:
        # the engine files sessions by folder, so a chat keeps the folder it started in.
        cid, now = cid or uuid.uuid4().hex[:12], time.time()
        self.run("INSERT INTO chats(id,title,cwd,created,updated) VALUES(?,?,?,?,?)",
                 cid, title, self.get("workspace"), now, now)
        return cid

    def chat(self, cid: str) -> dict | None:
        return self.one("SELECT * FROM chats WHERE id=?", cid)

    def chats(self, query: str = "") -> list[dict]:
        if query:
            safe = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            like = f"%{safe}%"
            return self.all(
                "SELECT * FROM chats WHERE title LIKE ? ESCAPE '\\' OR id IN "
                "(SELECT chat_id FROM messages WHERE blocks LIKE ? ESCAPE '\\') "
                "ORDER BY pinned DESC, updated DESC LIMIT 200", like, like)
        return self.all("SELECT * FROM chats ORDER BY pinned DESC, updated DESC LIMIT 200")

    def add_message(self, cid: str, role: str, blocks: list[dict]) -> int:
        now = time.time()
        self.run("UPDATE chats SET updated=? WHERE id=?", now, cid)
        return self.run("INSERT INTO messages(chat_id,role,blocks,created) VALUES(?,?,?,?)",
                        cid, role, json.dumps(blocks, ensure_ascii=False), now)

    def messages(self, cid: str) -> list[dict]:
        rows = self.all("SELECT * FROM messages WHERE chat_id=? ORDER BY id", cid)
        for r in rows:
            r["blocks"] = json.loads(r["blocks"])
        return rows

    def delete_chat(self, cid: str) -> None:
        self.run("DELETE FROM messages WHERE chat_id=?", cid)
        self.run("DELETE FROM chats WHERE id=?", cid)

    # -- usage ------------------------------------------------------------
    def add_usage(self, model: str, kind: str, usage: dict | None, cost: float = 0) -> None:
        u = usage or {}
        tokens_in = sum(u.get(k) or 0 for k in
                        ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        self.run(
            "INSERT INTO usage VALUES(?,?,?,1,?,?,?) ON CONFLICT(day,model,kind) DO UPDATE SET cost=cost+excluded.cost, "
            "turns=turns+1, tokens_in=tokens_in+excluded.tokens_in, tokens_out=tokens_out+excluded.tokens_out",
            time.strftime("%Y-%m-%d"), model, kind, tokens_in, u.get("output_tokens") or 0, cost)

    def spent_today(self) -> float:
        """What Anthropic charged today, in dollars, as far as the app can tell. Grok and Twilio are billed elsewhere."""
        row = self.one("SELECT SUM(cost) total FROM usage WHERE day=?", time.strftime("%Y-%m-%d"))
        return (row or {}).get("total") or 0.0
