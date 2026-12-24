"""His own hand: works a window's buttons and boxes through Windows' accessibility system, so your mouse stays yours.

Nothing here moves the real mouse, types on the real keyboard or brings a window to the front.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import _ctypes
import ctypes
import re
import sys
import threading
import time
from ctypes import wintypes as w
from typing import Any, Callable

import numpy as np

from . import pc, risk
from .cursor import Cursor

KINDS = {50000: "button", 50002: "checkbox", 50003: "dropdown", 50004: "text box", 50005: "link", 50007: "item", 50008: "list",
         50009: "menu", 50010: "menu bar", 50011: "menu item", 50013: "option", 50015: "slider", 50016: "number box",
         50018: "tabs", 50019: "tab", 50020: "text", 50024: "tree item", 50029: "cell", 50030: "document", 50031: "split button"}
PRESSABLE = {50000, 50002, 50003, 50005, 50007, 50011, 50013, 50019, 50024, 50029, 50031}
WRITABLE = {50004, 50003, 50030, 50016}
MOST = 140
FRAME = {"Line up", "Line down", "Page up", "Page down", "System", "Minimize", "Maximize", "Restore"}  # window edges, just noise
NAME, KIND, RECT, ENABLED, OFFSCREEN, PASSWORD, WINDOW, VALUE, TOGGLE, SELECTED, READONLY = (
    30005, 30003, 30001, 30010, 30022, 30019, 30020, 30045, 30086, 30079, 30046)


class Stuck(Exception):
    """A window didn't answer. Its app may be busy or showing a dialog."""


class Hand:
    def __init__(self) -> None:
        self.cursor = Cursor()
        self._pool: concurrent.futures.ThreadPoolExecutor | None = None
        self._local = threading.local()
        self.seen: dict[str, dict] = {}                       # chat: the window it looked at last, with its numbered controls

    # -- one thread talks to Windows, and is swapped for a fresh one if an app hangs ----------------------------
    def _begin(self) -> None:
        if "comtypes" not in sys.modules:
            sys.coinit_flags = 0
        import comtypes
        import comtypes.client
        try:
            comtypes.CoInitializeEx(0)
        except OSError:
            pass
        self._local.mod = comtypes.client.GetModule("UIAutomationCore.dll")
        self._local.uia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}",
                                                       interface=self._local.mod.IUIAutomation)

    async def _do(self, fn: Callable, *args: Any, seconds: float = 8) -> Any:
        if not self._pool:
            self._pool = concurrent.futures.ThreadPoolExecutor(1, "hand", self._begin)
        pool = self._pool
        try:
            return await asyncio.wait_for(asyncio.wrap_future(pool.submit(fn, *args)), seconds)
        except (asyncio.TimeoutError, concurrent.futures.BrokenExecutor):
            if self._pool is pool:
                self._pool = None
            pool.shutdown(wait=False, cancel_futures=True)
            raise Stuck("That window isn't answering. It may be busy, or waiting for someone to close a message.") from None
        except _ctypes.COMError:
            raise ValueError("That control didn't accept it. The window may have changed, so look at it again.") from None

    # -- windows -----------------------------------------------------------------------------------------------
    @staticmethod
    def windows() -> list[tuple[int, str, str]]:
        found: list[tuple[int, str, str]] = []
        cloaked, pid = ctypes.c_int(), w.DWORD()

        @ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
        def each(hwnd, _):
            if pc.user32.IsWindowVisible(w.HWND(hwnd)) and pc.user32.GetWindowTextLengthW(w.HWND(hwnd)):
                ctypes.windll.dwmapi.DwmGetWindowAttribute(w.HWND(hwnd), 14, ctypes.byref(cloaked), 4)
                pc.user32.GetWindowThreadProcessId(w.HWND(hwnd), ctypes.byref(pid))
                if not cloaked.value:
                    title, exe = pc._about(hwnd, pid.value)
                    if exe and title not in ("Program Manager", "Maximus", "Maximus"):
                        found.append((hwnd, title, exe))
            return True
        pc.user32.EnumWindows(each, 0)
        return found

    @classmethod
    def find(cls, words: str) -> tuple[int, str, str]:
        rows, want = cls.windows(), words.strip().lower()
        for test in (lambda r: r[1].lower() == want, lambda r: want in r[1].lower(),
                     lambda r: want.removesuffix(".exe") in r[2].lower()):
            if hits := [r for r in rows if test(r)]:
                return hits[0]
        raise ValueError(f"No open window matches '{words}'. Open now: " + ", ".join(f"{t} ({e})" for _, t, e in rows[:25]))

    # -- looking -------------------------------------------------------------------------------------------------
    def _read(self, hwnd: int) -> list[dict]:
        uia, mod = self._local.uia, self._local.mod
        ask = uia.CreateCacheRequest()
        for prop in (NAME, KIND, RECT, ENABLED, OFFSCREEN, PASSWORD, WINDOW, VALUE, TOGGLE, SELECTED, READONLY):
            ask.AddProperty(prop)
        rule = uia.CreateAndCondition(uia.ControlViewCondition, uia.CreatePropertyCondition(OFFSCREEN, False))
        found = uia.ElementFromHandle(w.HWND(hwnd)).FindAllBuildCache(mod.TreeScope_Descendants, rule, ask)
        rows = []
        for i in range(min(found.Length, 2500)):
            el = found.GetElement(i)
            kind = el.CachedControlType
            name = re.sub(r"\s+", " ", el.CachedName or "").strip()
            if kind not in KINDS or not (name or kind in WRITABLE) or (kind in (50008, 50009, 50010, 50018)):
                continue
            if name in FRAME:
                continue
            r = el.CachedBoundingRectangle
            if r.right - r.left < 2 or r.bottom - r.top < 2:
                continue
            secret = bool(el.CachedIsPassword)
            value = "" if secret else str(el.GetCachedPropertyValue(VALUE) or "")
            rows.append({"el": el, "kind": kind, "name": name[:110], "value": value, "secret": secret, "on": bool(el.CachedIsEnabled),
                         "hwnd": el.CachedNativeWindowHandle, "window": hwnd, "locked": bool(el.GetCachedPropertyValue(READONLY)), "at": ((r.left + r.right) // 2, (r.top + r.bottom) // 2),
                         "ticked": el.GetCachedPropertyValue(TOGGLE) == 1 if kind == 50002 else None})
        return rows

    @staticmethod
    def describe(title: str, exe: str, rows: list[dict]) -> str:
        lines = []
        for n, r in enumerate(rows[:MOST]):
            if r["kind"] == 50020:
                lines.append(r["name"])
                continue
            extra = " (password, leave it to the user)" if r["secret"] else f' = "{r["value"][:80]}"' if r["value"] and r["value"] != r["name"] else ""
            extra += {True: " (ticked)", False: " (not ticked)", None: ""}[r["ticked"]] + ("" if r["on"] else " (greyed out)")
            lines.append(f'[{n}] {KINDS[r["kind"]]} "{r["name"]}"{extra}')
        more = f"\n({len(rows) - MOST} more not listed)" if len(rows) > MOST else ""
        return f"{title} ({exe}):\n" + ("\n".join(lines) or "This window doesn't describe its controls. Use the real mouse for it.") + more

    async def look(self, chat: str, window: str = "") -> str:
        if not window:
            rows = await asyncio.to_thread(self.windows)
            return "Open windows:\n" + "\n".join(f"{t} ({e})" for _, t, e in rows[:40])
        hwnd, title, exe = await asyncio.to_thread(self.find, window)
        if exe.lower() in pc.PROTECTED:
            raise ValueError(f"{exe} is an online game whose anti-cheat bans automated input, so I won't touch it.")
        rows = await self._do(self._read, hwnd)
        self.seen[chat] = {"hwnd": hwnd, "title": title, "exe": exe, "rows": rows}
        return self.describe(title, exe, rows)

    async def again(self, chat: str) -> str:
        """The same window after something changed, once it has stopped changing."""
        s, last = self.seen[chat], None
        for _ in range(6):
            await asyncio.sleep(0.08)
            if not pc.user32.IsWindow(w.HWND(s["hwnd"])):
                self.seen.pop(chat, None)
                return "That window has closed."
            rows = await self._do(self._read, s["hwnd"])
            now = [(r["name"], r["value"], r["on"], r["ticked"]) for r in rows]
            if now == last:
                break
            last = now
        s["title"] = pc._about(s["hwnd"], 0)[0] or s["title"]
        s["rows"] = rows
        return self.describe(s["title"], s["exe"], rows)

    def picture(self, chat: str) -> np.ndarray:
        """What a window looks like, even when other windows are on top of it."""
        hwnd, r = w.HWND(self.seen[chat]["hwnd"]), w.RECT()
        user, gdi = ctypes.windll.user32, ctypes.windll.gdi32
        for fn in (user.GetWindowDC, gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap, gdi.SelectObject):
            fn.restype = ctypes.c_void_p
        pc.user32.GetWindowRect(hwnd, ctypes.byref(r))
        wide, high = r.right - r.left, r.bottom - r.top
        if pc.user32.IsIconic(hwnd) or wide < 2 or high < 2:
            raise ValueError("That window is minimised, so there is nothing to see")
        dc = ctypes.c_void_p(user.GetWindowDC(hwnd))
        mem = ctypes.c_void_p(gdi.CreateCompatibleDC(dc))
        bmp = ctypes.c_void_p(gdi.CreateCompatibleBitmap(dc, wide, high))
        try:
            gdi.SelectObject(mem, bmp)
            user.PrintWindow(hwnd, mem, 2)
            head = (ctypes.c_uint32 * 10)(40, wide, (-high) & 0xFFFFFFFF, 1 | 32 << 16)
            pixels = np.zeros((high, wide, 4), np.uint8)
            gdi.GetDIBits(mem, bmp, 0, high, pixels.ctypes.data_as(ctypes.c_void_p), ctypes.byref(head), 0)
            return pixels[:, :, :3]
        finally:
            gdi.DeleteObject(bmp)
            gdi.DeleteDC(mem)
            user.ReleaseDC(hwnd, dc)

    def _name_at(self, x: int, y: int) -> tuple[str, str]:
        el = self._local.uia.ElementFromPoint(w.POINT(x, y))
        return re.sub(r"\s+", " ", el.CurrentName or "").strip()[:110], KINDS.get(el.CurrentControlType, "")

    async def name_at(self, x: int, y: int) -> tuple[str, str]:
        """What the real mouse would press there, so a Send or Buy button can be noticed. Unknown is ("", "")."""
        try:
            return await self._do(self._name_at, x, y, seconds=0.7)
        except Exception:
            return "", ""

    # -- doing -----------------------------------------------------------------------------------------------------
    def why(self, chat: str, step: dict) -> tuple[str, str, dict]:
        """Why this step needs a yes first, what the yes would cover, and words for the card."""
        s = self.seen[chat]
        where, row = {"where": s["title"], "place": s["exe"].lower()}, None
        if step["do"] == "click":
            row = self._row(chat, step)
            small = " ".join(r["name"] for r in s["rows"]) if len(s["rows"]) <= 18 else ""
            where |= {"name": row["name"], "about": small[:300]}
            if why := risk.pressing(row["name"], KINDS[row["kind"]], small):
                return why, "", where
        why, agreed = risk.hands("click", {}, s["title"], s["exe"])
        if why or step["do"] != "key":
            return why, agreed, where
        return ("This deletes something" if step.get("text", "").lower() in ("delete", "del") and s["exe"].lower() == "explorer.exe" else ""), "", where

    def _row(self, chat: str, step: dict) -> dict:
        rows = self.seen[chat]["rows"]
        if not isinstance(step.get("n"), int) or not 0 <= step["n"] < min(len(rows), MOST):
            raise ValueError("Give n, the number in front of the control you mean")
        return rows[step["n"]]

    def _press(self, row: dict) -> None:
        mod, el, own = self._local.mod, row["el"], row["hwnd"]
        if own and own != row["window"] and row["kind"] in (50000, 50002, 50013):
            # A classic control with a window of its own: tell it directly, because Windows would pull it to the front.
            r = w.RECT()
            pc.user32.GetClientRect(w.HWND(own), ctypes.byref(r))
            spot = (r.bottom // 2) << 16 | (r.right // 2 if row["kind"] == 50000 else min(8, r.right // 2))
            pc.user32.PostMessageW(w.HWND(own), 0x0201, 1, spot)
            pc.user32.PostMessageW(w.HWND(own), 0x0202, 0, spot)
            return
        for pid, face, act in ((10000, "Invoke", "Invoke"), (10015, "Toggle", "Toggle"), (10010, "SelectionItem", "Select"),
                               (10005, "ExpandCollapse", "Expand"), (10018, "LegacyIAccessible", "DoDefaultAction")):
            if pattern := el.GetCurrentPattern(pid):
                getattr(pattern.QueryInterface(getattr(mod, f"IUIAutomation{face}Pattern")), act)()
                return
        raise ValueError(f'"{row["name"]}" only reacts to the real mouse')

    def _write(self, row: dict, words: str, add: bool) -> None:
        el, mod, own = row["el"], self._local.mod, row["hwnd"]
        if own and own != row["window"] and not row["locked"]:
            full = (row["value"] + words if add else words).replace("\r\n", "\n").replace("\n", "\r\n")
            if pc.user32.SendMessageTimeoutW(w.HWND(own), 0x000C, 0, ctypes.c_wchar_p(full), 2, 2000, None) and (
                    el.GetCurrentPropertyValue(VALUE) or "").replace("\r\n", "\n") == full.replace("\r\n", "\n"):
                pc.user32.PostMessageW(w.HWND(pc.user32.GetParent(w.HWND(own))), 0x0111, 0x0300 << 16 | pc.user32.GetDlgCtrlID(w.HWND(own)) & 0xFFFF, own)
                return
        if pattern := el.GetCurrentPattern(10002):
            value = pattern.QueryInterface(mod.IUIAutomationValuePattern)
            if not value.CurrentIsReadOnly:
                value.SetValue((value.CurrentValue or "") + words if add else words)
                return
        if not row["hwnd"]:
            raise ValueError(f'"{row["name"]}" can only be typed in with the real keyboard')
        if not add:
            pc.user32.SendMessageTimeoutW(w.HWND(row["hwnd"]), 0x00B1, 0, -1, 2, 1000, None)  # select what's there, to replace it
        for ch in words.replace("\n", "\r"):
            pc.user32.PostMessageW(w.HWND(row["hwnd"]), 0x0102, ord(ch), 0)

    def _scroll(self, row: dict | None, hwnd: int, down: bool) -> None:
        uia, mod = self._local.uia, self._local.mod
        el, walker = (row["el"] if row else None), uia.ControlViewWalker
        for _ in range(12):                                   # the thing that scrolls is usually a few levels further out
            if not el:
                break
            if pattern := el.GetCurrentPattern(10004):
                scroll = pattern.QueryInterface(mod.IUIAutomationScrollPattern)
                if scroll.CurrentVerticallyScrollable:
                    scroll.Scroll(2, 3 if down else 0)
                    return
            el = walker.GetParentElement(el)
        found = uia.ElementFromHandle(w.HWND(hwnd)).FindFirst(mod.TreeScope_Subtree, uia.CreatePropertyCondition(30034, True))
        if not found:
            raise ValueError("Nothing in this window scrolls")
        found.GetCurrentPattern(10004).QueryInterface(mod.IUIAutomationScrollPattern).Scroll(2, 3 if down else 0)

    def _key(self, hwnd: int, name: str) -> None:
        if "+" in name:
            raise ValueError("Only single keys work here, such as enter, tab or down. Shortcuts need the real keyboard.")
        vk = pc._vk(name)
        scan = pc.user32.MapVirtualKeyW(vk, 0) << 16 | (0x1000000 if vk in pc.EXTENDED else 0) | 1
        pc.user32.PostMessageW(w.HWND(hwnd), 0x0100, vk, scan)
        pc.user32.PostMessageW(w.HWND(hwnd), 0x0101, vk, scan | 0xC0000000)

    async def step(self, chat: str, step: dict) -> None:
        s, front = self.seen[chat], pc.user32.GetForegroundWindow()
        try:
            await self._step(chat, s, step["do"], step)
        finally:
            if front and front != s["hwnd"] and step["do"] != "wait":
                await asyncio.to_thread(self._hand_back, front, s["hwnd"])

    async def _step(self, chat: str, s: dict, what: str, step: dict) -> None:
        if what in ("click", "type"):
            row = self._row(chat, step)
            if not row["on"]:
                raise ValueError(f'"{row["name"]}" is greyed out')
            if what == "type" and (row["secret"] or risk.SECRET_BOX.search(row["name"])):
                raise ValueError("That box is for a password or payment details. The user types those themself.")
            await asyncio.to_thread(self.cursor.go, *row["at"], what == "click")
            await self._do(self._press, row) if what == "click" else await self._do(self._write, row, str(step.get("text") or "")[:20000],
                                                                                  bool(step.get("add")))
        elif what == "scroll":
            await self._do(self._scroll, self._row(chat, step) if isinstance(step.get("n"), int) else None, s["hwnd"],
                           step.get("text") != "up")
        elif what == "key":
            await asyncio.to_thread(self._key, s["hwnd"], str(step.get("text") or ""))
        elif what == "wait":
            await asyncio.sleep(min(float(step.get("seconds") or 0.5), 10))
        else:
            raise ValueError(f"I don't know the step '{what}'")

    @staticmethod
    def _hand_back(front: int, grabbed_by: int) -> None:
        """Some apps jump to the front when something is pressed. Give the front back to what you were using."""
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        for _ in range(4):
            if pc.user32.GetForegroundWindow() == grabbed_by:
                other = pc.user32.GetWindowThreadProcessId(w.HWND(grabbed_by), None)
                pc.user32.AttachThreadInput(me, other, True)
                pc.user32.SetForegroundWindow(front)
                pc.user32.AttachThreadInput(me, other, False)
                if pc.user32.GetForegroundWindow() == front:
                    return
            time.sleep(0.03)
