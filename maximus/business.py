"""The business side: customers, money notes and drafts. Maximus keeps the books tidy; he never sends or pays anything."""

from __future__ import annotations

import datetime as dt
import math
import time
from typing import Any

from .store import Store

STAGES = ("lead", "talking", "customer", "past")
DRAFTS = ("email", "message", "post", "invoice", "plan", "other")


def words(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


class Business:
    def __init__(self, store: Store):
        self.store = store

    def setup(self, name: Any = None, about: Any = None) -> None:
        if name is not None:
            self.store.set("business_name", words(name, 80))
        if about is not None:
            self.store.set("business_about", words(about, 1500))
        self.store.set("business", True)

    # -- customers -----------------------------------------------------------------------
    def save_customer(self, data: dict) -> int:
        """Add someone, or change only what was given about someone already there."""
        old = self._row("customers", data.get("id"))
        name = words(data.get("name", old and old["name"]), 120)
        if not name:
            raise ValueError("A customer needs a name")
        stage = data.get("stage") or (old["stage"] if old else "lead")
        if stage not in STAGES:
            raise ValueError("stage should be one of " + ", ".join(STAGES))
        contact = words(data.get("contact", old and old["contact"]), 200)
        note = words(data.get("note", old and old["note"]), 2000)
        if old:
            self.store.run("UPDATE customers SET name=?,contact=?,stage=?,note=?,updated=? WHERE id=?",
                           name, contact, stage, note, time.time(), old["id"])
            return old["id"]
        return self.store.run("INSERT INTO customers(name,contact,stage,note,updated) VALUES(?,?,?,?,?)",
                              name, contact, stage, note, time.time())

    # -- money ------------------------------------------------------------------------------
    def log_money(self, data: dict) -> int:
        kind = data.get("kind")
        if kind not in ("in", "out"):
            raise ValueError("kind should be in or out")
        try:
            amount = float(data.get("amount"))
        except (TypeError, ValueError):
            raise ValueError("The amount should be a number") from None
        if not math.isfinite(amount) or not 0 < amount < 1e9:
            raise ValueError("The amount should be more than 0")
        what = words(data.get("what"), 200)
        if not what:
            raise ValueError("Say what the money was for")
        try:
            day = dt.date.fromisoformat(data["date"]) if data.get("date") else dt.date.today()
        except (TypeError, ValueError):
            raise ValueError("The date should look like 2026-01-31") from None
        return self.store.run("INSERT INTO money(day,kind,cents,what) VALUES(?,?,?,?)",
                              day.isoformat(), kind, round(amount * 100), what)

    def totals(self) -> dict:
        def add(since: str) -> dict:
            got = {r["kind"]: r["c"] for r in self.store.all(
                "SELECT kind, SUM(cents) c FROM money WHERE day>=? GROUP BY kind", since)}
            came, went = got.get("in", 0) / 100, got.get("out", 0) / 100
            return {"in": came, "out": went, "left": round(came - went, 2)}
        return {"month": add(dt.date.today().replace(day=1).isoformat()), "all": add("")}

    # -- drafts --------------------------------------------------------------------------------
    def save_draft(self, data: dict) -> int:
        old = self._row("drafts", data.get("id"))
        kind = data.get("kind") or (old["kind"] if old else "other")
        if kind not in DRAFTS:
            raise ValueError("kind should be one of " + ", ".join(DRAFTS))
        title = words(data.get("title", old and old["title"]), 160)
        text = words(data.get("text", old and old["text"]), 20_000)
        to = words(data.get("to", old and old["person"]), 200)
        if not title or not text:
            raise ValueError("A draft needs a title and some text")
        if old:
            self.store.run("UPDATE drafts SET kind=?,title=?,person=?,text=?,updated=? WHERE id=?",
                           kind, title, to, text, time.time(), old["id"])
            return old["id"]
        return self.store.run("INSERT INTO drafts(kind,title,person,text,updated) VALUES(?,?,?,?,?)",
                              kind, title, to, text, time.time())

    # -- everything -------------------------------------------------------------------------------
    def _row(self, table: str, item: Any) -> dict | None:
        if item is None:
            return None
        row = self.store.one(f"SELECT * FROM {table} WHERE id=?", item)
        if not row:
            raise ValueError("There is nothing with that number")
        return row

    def remove(self, what: str, item: int) -> None:
        if what not in ("customers", "money", "drafts"):
            raise ValueError("There is no such list")
        self.store.run(f"DELETE FROM {what} WHERE id=?", item)

    def everything(self) -> dict:
        s = self.store.settings()
        return {"on": s["business"], "name": s["business_name"], "about": s["business_about"], "totals": self.totals(),
                "customers": self.store.all("SELECT * FROM customers ORDER BY updated DESC LIMIT 500"),
                "money": self.store.all("SELECT * FROM money ORDER BY day DESC, id DESC LIMIT 200"),
                "drafts": self.store.all("SELECT * FROM drafts ORDER BY updated DESC LIMIT 100")}

    def summary(self) -> str:
        """The same thing in plain words, for Claude."""
        e, t = self.everything(), self.totals()
        lines = [f"Business: {e['name'] or 'no name yet'}. {e['about']}",
                 f"This month: {t['month']['in']:.2f} in, {t['month']['out']:.2f} out, {t['month']['left']:.2f} left. "
                 f"All time: {t['all']['in']:.2f} in, {t['all']['out']:.2f} out.", "Customers:"]
        lines += [f"#{c['id']} {c['name']} ({c['stage']}) {c['contact']} {c['note']}".rstrip() for c in e["customers"][:100]] or ["none"]
        lines.append("Latest money notes:")
        lines += [f"{m['day']} {m['kind']} {m['cents'] / 100:.2f} {m['what']}" for m in e["money"][:30]] or ["none"]
        lines.append("Drafts waiting for the user:")
        lines += [f"#{d['id']} {d['kind']}: {d['title']}" + (f" (to {d['person']})" if d["person"] else "") for d in e["drafts"][:40]] or ["none"]
        return "\n".join(lines)
