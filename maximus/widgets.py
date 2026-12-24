"""Widgets Maximus writes himself.

Each widget is one HTML page that runs in a locked frame: it cannot reach the app, your files,
or (unless it was made to show live things) the internet. Every version is kept, so any change can be undone.
"""

from __future__ import annotations

import json
import re
import time

from .store import Store

SCHEMA = """
CREATE TABLE IF NOT EXISTS widgets(
  slug TEXT PRIMARY KEY, name TEXT, version INTEGER, enabled INTEGER DEFAULT 1, state TEXT DEFAULT '{}',
  x INTEGER, y INTEGER, width INTEGER, height INTEGER, click_through INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS widget_versions(
  slug TEXT, version INTEGER, html TEXT, internet INTEGER, created REAL, PRIMARY KEY(slug, version));
"""

MAX_HTML = 200_000
MAX_STATE = 64_000

GUIDE = """Write one self-contained HTML fragment (markup, <style>, <script>). It is shown in a small, see-through,
always-on-top window, so keep the page background transparent and give text a dark backing or shadow to stay readable
over anything. It must fill its window: use 100vw/100vh, no scrollbars. No external files or libraries.
Available to scripts:
- maximus.onStats(fn): fn({cpu, ram, gpu, gpu_temp, disk_free_gb, app}) about every 2 seconds
- maximus.state: an object saved between runs; call maximus.save() after changing it
- CSS variables --accent (the user's colour) and --font
Prefer requestAnimationFrame only for real animation; use setInterval of 250ms or slower otherwise, to stay light."""

RUNTIME = """<!doctype html><meta charset=utf-8><style>
:root{--accent:%(accent)s;--font:ui-sans-serif,"Segoe UI Variable","Segoe UI",sans-serif}
html,body{margin:0;height:100%%;background:transparent;overflow:hidden;color:#fff;font-family:var(--font)}
</style><script>
const maximus={state:%(state)s,_f:[],onStats(f){this._f.push(f);parent.postMessage({want:'stats'},'*')},save(){parent.postMessage({save:this.state},'*')}};
addEventListener('message',e=>{if(e.source===parent&&e.data&&e.data.stats)maximus._f.forEach(f=>{try{f(e.data.stats)}catch(x){fail(x.message)}})});
function fail(m){parent.postMessage({error:String(m).slice(0,300)},'*')}
addEventListener('error',e=>fail(e.message));addEventListener('unhandledrejection',e=>fail(e.reason));
</script>
%(html)s"""


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
    if not slug:
        raise ValueError("Give the widget a name with letters or numbers")
    return slug


class Widgets:
    def __init__(self, store: Store):
        self.store = store
        with store._lock:
            store.db.executescript(SCHEMA)
            store.db.commit()

    def list(self) -> list[dict]:
        return self.store.all(
            "SELECT w.*, v.internet FROM widgets w JOIN widget_versions v ON v.slug=w.slug AND v.version=w.version "
            "ORDER BY w.name")

    def get(self, slug: str) -> dict | None:
        return self.store.one(
            "SELECT w.*, v.html, v.internet FROM widgets w JOIN widget_versions v "
            "ON v.slug=w.slug AND v.version=w.version WHERE w.slug=?", slug)

    def save(self, name: str, html: str, width: int = 240, height: int = 120, internet: bool = False,
             click_through: bool = False) -> dict:
        if not html.strip():
            raise ValueError("The widget is empty")
        if len(html) > MAX_HTML:
            raise ValueError("That widget is too big")
        slug = slugify(name)
        width, height = min(max(int(width), 40), 1600), min(max(int(height), 30), 1200)
        newest = self.store.one("SELECT MAX(version) v FROM widget_versions WHERE slug=?", slug)["v"] or 0
        version = newest + 1
        self.store.run("INSERT INTO widget_versions VALUES(?,?,?,?,?)", slug, version, html, int(internet), time.time())
        if self.store.one("SELECT 1 FROM widgets WHERE slug=?", slug):
            self.store.run("UPDATE widgets SET name=?,version=?,enabled=1,width=?,height=?,click_through=? WHERE slug=?",
                           name, version, width, height, int(click_through), slug)
        else:
            self.store.run("INSERT INTO widgets(slug,name,version,width,height,click_through) VALUES(?,?,?,?,?,?)",
                           slug, name, version, width, height, int(click_through))
        return self.get(slug)

    def undo(self, slug: str) -> dict | None:
        """Step back one version. Undoing the first version removes the widget."""
        w = self.get(slug)
        if not w:
            raise ValueError("There is no widget with that name")
        prev = self.store.one("SELECT MAX(version) v FROM widget_versions WHERE slug=? AND version<?",
                              slug, w["version"])["v"]
        if prev is None:
            self.remove(slug)
            return None
        self.store.run("UPDATE widgets SET version=? WHERE slug=?", prev, slug)
        self.store.run("DELETE FROM widget_versions WHERE slug=? AND version>?", slug, prev)
        return self.get(slug)

    def remove(self, slug: str) -> None:
        self.store.run("DELETE FROM widgets WHERE slug=?", slug)
        self.store.run("DELETE FROM widget_versions WHERE slug=?", slug)

    def update(self, slug: str, **fields) -> None:
        for key, value in fields.items():
            if key not in ("x", "y", "width", "height", "enabled", "click_through"):
                raise KeyError(key)
            self.store.run(f"UPDATE widgets SET {key}=? WHERE slug=?", int(value), slug)

    def save_state(self, slug: str, state: dict) -> None:
        raw = json.dumps(state)
        if len(raw) > MAX_STATE:
            raise ValueError("That widget is trying to save too much")
        self.store.run("UPDATE widgets SET state=? WHERE slug=?", raw, slug)

    def page(self, slug: str, accent: str) -> tuple[str, str] | None:
        """(html, content-security-policy) for the locked frame."""
        w = self.get(slug)
        if not w:
            return None
        net = "https:" if w["internet"] else ""
        policy = (f"sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                  f"img-src data: blob: {net}; connect-src {net or chr(39) + 'none' + chr(39)}; font-src data:; "
                  f"frame-ancestors 'self'")
        state = (w["state"] or "{}").replace("<", "\\u003c")
        return RUNTIME % {"accent": accent, "state": state, "html": w["html"]}, policy
