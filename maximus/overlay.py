"""The see-through, always-on-top window, its widgets and the global hotkeys.

Per-pixel transparency, click-through and hiding from screenshots are Windows features used directly.
On a Mac the same window works through pywebview's own calls.
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import wintypes as w
from typing import TYPE_CHECKING, Callable

import webview

from . import pc
from .store import DATA

if TYPE_CHECKING:
    from .app import App

SIZES = {"buddy": (112, 112), "bubble": (340, 230), "panel": (430, 700), "hud": (640, 120)}
MARGIN = 14

HOTKEYS = {  # id: (key, action, what it says in the app)
    1: ("C", "toggle", "Show or hide Maximus"),
    2: ("S", "snap", "Ask about my screen"),
    3: ("L", "live", "Start or stop Live"),
    4: ("V", "voice", "Talk to Maximus"),
    5: ("H", "hud", "Live captions while you play"),
    6: ("X", "halt", "Stop everything right now"),
}

ESC_ID, ESC_ON, ESC_OFF = 99, 0x8001, 0x8002  # Esc is only taken over while Maximus holds the mouse and keyboard

GWL_EXSTYLE = -20
LAYERED, CLICK_THROUGH, TOOLWINDOW, APPWINDOW = 0x80000, 0x20, 0x80, 0x40000

if pc.WINDOWS:
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT]
    u.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
    u.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    u.SetWindowLongW.argtypes = [w.HWND, ctypes.c_int, ctypes.c_long]
    u.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [w.HWND]
    u.SetWindowDisplayAffinity.argtypes = [w.HWND, w.DWORD]
    u.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, ctypes.c_byte, w.DWORD]
    u.GetDpiForWindow.argtypes = [w.HWND]
    u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [w.HWND, w.DWORD], w.HMONITOR
    u.IsWindowVisible.argtypes = [w.HWND]
    u.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]

    class _MON(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("full", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]

    u.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(_MON)]

    class _ACCENT(ctypes.Structure):
        _fields_ = [("state", ctypes.c_int), ("flags", ctypes.c_int), ("color", ctypes.c_uint), ("anim", ctypes.c_int)]

    class _ATTR(ctypes.Structure):
        _fields_ = [("attribute", ctypes.c_int), ("data", ctypes.POINTER(_ACCENT)), ("size", ctypes.c_size_t)]


class Glass:
    """One floating window."""

    def __init__(self, window: webview.Window):
        self.window = window
        self.hwnd = 0
        self.visible = True

    def prepare(self) -> None:
        """Runs once the window exists: make it truly see-through and keep it out of the taskbar."""
        if not pc.WINDOWS:
            return
        from System import Action
        from System.Drawing import Color
        form = self.window.native
        self.hwnd = form.Handle.ToInt64()

        def on_ui_thread() -> None:
            form.BackColor = Color.Black
            accent = _ACCENT(2, 2, 0, 0)  # see-through, per pixel
            u.SetWindowCompositionAttribute(w.HWND(self.hwnd),
                                            ctypes.byref(_ATTR(19, ctypes.pointer(accent), ctypes.sizeof(accent))))
        form.Invoke(Action(on_ui_thread))
        u.ShowWindow(self.hwnd, 0)
        style = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, (style | TOOLWINDOW) & ~APPWINDOW)

    def place(self, x: int, y: int, width: int, height: int) -> None:
        if pc.WINDOWS:
            u.SetWindowPos(self.hwnd, -1, x, y, width, height, 0x0010)  # stay on top, don't take focus
        else:
            self.window.resize(width, height)
            self.window.move(x, y)

    def rect(self) -> tuple[int, int, int, int]:
        if pc.WINDOWS:
            r = w.RECT()
            u.GetWindowRect(self.hwnd, ctypes.byref(r))
            return r.left, r.top, r.right, r.bottom
        x, y = self.window.x, self.window.y
        return x, y, x + self.window.width, y + self.window.height

    def scale(self) -> float:
        return (u.GetDpiForWindow(self.hwnd) or 96) / 96 if pc.WINDOWS else 1.0

    def work_area(self) -> tuple[int, int, int, int]:
        if pc.WINDOWS:
            info = _MON(size=ctypes.sizeof(_MON))
            u.GetMonitorInfoW(u.MonitorFromWindow(self.hwnd, 2), ctypes.byref(info))
            return info.work.left, info.work.top, info.work.right, info.work.bottom
        s = webview.screens[0]
        return s.x, s.y + 28, s.x + s.width, s.y + s.height

    def show(self, focus: bool = False) -> None:
        self.visible = True
        if pc.WINDOWS:
            u.ShowWindow(self.hwnd, 5 if focus else 4)
            u.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x0013)
            if focus:
                u.SetForegroundWindow(self.hwnd)
        else:
            self.window.show()

    def hide(self) -> None:
        self.visible = False
        if pc.WINDOWS:
            u.ShowWindow(self.hwnd, 0)
        else:
            self.window.hide()

    def click_through(self, on: bool) -> None:
        if not pc.WINDOWS:
            return
        style = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        if on:
            u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | LAYERED | CLICK_THROUGH)
            u.SetLayeredWindowAttributes(self.hwnd, 0, -1, 2)
        else:
            u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style & ~(LAYERED | CLICK_THROUGH))

    def capture(self, hidden: bool) -> None:
        if pc.WINDOWS and self.hwnd:
            u.SetWindowDisplayAffinity(self.hwnd, 0x11 if hidden else 0)


class Overlay:
    def __init__(self, app: "App", url: str):
        self.app, self.url = app, url
        self.shape = "buddy"
        self.failed_hotkeys: list[str] = []
        self.widgets: dict[str, Glass] = {}
        self._capture_hidden = 0
        self._lock = threading.RLock()
        self._ready = threading.Event()
        self._hotkey_thread = 0
        self._esc_done = threading.Event()
        self.esc_works = False
        self._saved = app.store.get_kv("overlay") or {}
        width, height = SIZES["buddy"]
        self.main = Glass(webview.create_window(
            "Maximus", url + "/?overlay=1", width=width, height=height, frameless=True, easy_drag=False,
            on_top=True, transparent=True, shadow=False, resizable=True, min_size=(60, 40), text_select=True))
        app.overlay = self
        app.eye.hide_overlay = self._hide_for_capture

    def run(self, on_exit: Callable[[], None]) -> None:
        self.main.window.events.closed += lambda: on_exit()
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        # Without this the browser part stays silent until it has been clicked, so he couldn't answer someone who only talks.
        os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
        webview.start(self._started, private_mode=False, storage_path=str(DATA / "webview"))

    def _started(self) -> None:
        self.main.window.events.loaded.wait(20)
        self.main.prepare()
        self._first_place()
        self.main.show()
        self._ready.set()
        self.refresh_capture()
        for row in self.app.widgets.list():
            if row["enabled"]:
                self.show_widget(row["slug"])
        self.app.watch()
        if self.app.store.get("wake_word"):
            self.app.ears.start()
        if pc.WINDOWS:
            threading.Thread(target=self._hotkeys, name="hotkeys", daemon=True).start()

    # -- size and place --------------------------------------------------------------------
    def _first_place(self) -> None:
        width, height = [round(v * self.main.scale()) for v in SIZES["buddy"]]
        spot = self._saved.get("spot")
        if spot and pc.WINDOWS and u.MonitorFromPoint(w.POINT(spot[0] + width // 2, spot[1] + height // 2), 0):
            self.main.place(spot[0], spot[1], width, height)
        else:  # first run, or that monitor is gone
            self.to_corner(self.app.store.get("corner"), (width, height))

    def to_corner(self, corner: str, size: tuple[int, int] | None = None) -> None:
        left, top, right, bottom = self.main.work_area()
        x0, y0, x1, y1 = self.main.rect()
        width, height = size or (x1 - x0, y1 - y0)
        self.main.place(right - width - MARGIN if "right" in corner else left + MARGIN,
                        bottom - height - MARGIN if "bottom" in corner else top + MARGIN, width, height)
        self.save_spot()

    def set_shape(self, shape: str, width: int = 0, height: int = 0) -> dict:
        """Grow or shrink away from the nearest screen corner, so Maximus seems to stay put."""
        if shape not in SIZES:
            raise ValueError("Unknown shape")
        with self._lock:
            self._ready.wait(10)
            k = self.main.scale()
            if shape == "panel":
                default = self._saved.get("panel") or SIZES["panel"]
            else:
                default = SIZES[shape]
            width, height = round((width or default[0]) * k), round((height or default[1]) * k)
            left, top, right, bottom = self.main.work_area()
            width, height = min(width, right - left), min(height, bottom - top)
            was, self.shape = self.shape, shape
            if shape == "hud":
                if was != "hud":
                    self._saved["before_hud"] = self.main.rect()
                x, y = left + (right - left - width) // 2, top + 24
            else:
                x0, y0, x1, y1 = self._saved.pop("before_hud", None) or self.main.rect()
                side_right, side_bottom = (x0 + x1) > (left + right), (y0 + y1) > (top + bottom)
                x = x1 - width if side_right else x0
                y = y1 - height if side_bottom else y0
            x, y = min(max(x, left), right - width), min(max(y, top), bottom - height)
            self.main.place(x, y, width, height)
            if (shape == "hud") != (was == "hud"):
                self.main.click_through(shape == "hud")
            return {"right": x + width / 2 > (left + right) / 2, "bottom": y + height / 2 > (top + bottom) / 2}

    def resize_panel(self, width: int, height: int) -> None:
        self._saved["panel"] = [min(max(width, 340), 1000), min(max(height, 420), 1600)]
        self.app.store.put_kv("overlay", {k: v for k, v in self._saved.items() if k != "before_hud"})
        self.set_shape("panel")

    def save_spot(self) -> None:
        """Remember where the character sits, measured from whichever corner he is nearest."""
        x0, y0, x1, y1 = self.main.rect()
        left, top, right, bottom = self.main.work_area()
        width, height = [round(v * self.main.scale()) for v in SIZES["buddy"]]
        self._saved["spot"] = [x1 - width if x0 + x1 > left + right else x0, y1 - height if y0 + y1 > top + bottom else y0]
        self.app.store.put_kv("overlay", {k: v for k, v in self._saved.items() if k != "before_hud"})

    # -- showing and hiding --------------------------------------------------------------------
    def reveal(self) -> None:
        """Come into view without stealing the keyboard from whatever the user is doing."""
        if self._ready.is_set() and not self.main.visible:
            self.main.show()

    def focus(self) -> None:
        self.main.show(focus=True)

    def hide(self) -> None:
        self.main.hide()

    def pass_through(self, on: bool) -> None:
        if self.shape != "hud":
            self.main.click_through(on)

    def _hide_for_capture(self, hidden: bool) -> bool:
        """False means nothing had to change, so there is no need to wait for Windows to redraw."""
        with self._lock:
            before, self._capture_hidden = self._capture_hidden, max(0, self._capture_hidden + (1 if hidden else -1))
            if (before > 0) == (self._capture_hidden > 0):
                return False
        self.refresh_capture()
        return not self.app.store.get("hide_from_capture")

    def refresh_capture(self) -> None:
        hidden = self._capture_hidden > 0 or self.app.store.get("hide_from_capture")
        for glass in [self.main, *self.widgets.values()]:
            glass.capture(hidden)

    def pick_folder(self) -> str:
        picked = self.main.window.create_file_dialog(webview.FileDialog.FOLDER)
        return picked[0] if picked else ""

    def quit(self) -> None:
        self.app.ears.stop()
        self.app.eye.watch(False)
        for glass in [*self.widgets.values(), self.main]:
            glass.window.destroy()

    # -- widgets -----------------------------------------------------------------------------------
    def show_widget(self, slug: str) -> None:
        """Create, refresh or close the window for a widget so it matches what is saved."""
        self._ready.wait(10)
        row, glass = self.app.widgets.get(slug), self.widgets.get(slug)
        if not row or not row["enabled"]:
            if glass:
                self.widgets.pop(slug)
                glass.window.destroy()
            return
        url = f"{self.url}/widget.html?slug={slug}&v={row['version']}-{int(time.time())}"
        if glass:
            glass.window.load_url(url)
        else:
            glass = Glass(webview.create_window(
                f"Maximus widget {slug}", url, width=row["width"], height=row["height"], frameless=True,
                easy_drag=False, on_top=True, transparent=True, shadow=False, min_size=(30, 20), focus=False))
            glass.window.events.loaded.wait(10)
            glass.prepare()
            self.widgets[slug] = glass
        k = glass.scale()
        width, height = round(row["width"] * k), round(row["height"] * k)
        x, y = row["x"], row["y"]
        if x is None or (pc.WINDOWS and not u.MonitorFromPoint(w.POINT(x + 20, y + 20), 0)):
            left, top, right, bottom = self.main.work_area()
            step = 24 * (len(self.widgets) - 1)
            x, y = left + (right - left - width) // 2 + step, top + 60 + step
        glass.place(x, y, width, height)
        glass.click_through(bool(row["click_through"]))
        glass.show()
        self.refresh_capture()

    def widget_moved(self, slug: str) -> None:
        if slug in self.widgets:
            x0, y0, _, _ = self.widgets[slug].rect()
            self.app.widgets.update(slug, x=x0, y=y0)

    # -- voice typing and hotkeys -------------------------------------------------------------------------
    def dictate(self, stop: bool = False) -> None:
        """Windows' own voice typing (Win+H) types into the message box, so nothing extra is installed."""
        if stop:
            pc.press("win+h")
            return
        self.focus()
        time.sleep(0.25)
        pc.press("win+h")

    def esc_key(self, on: bool) -> None:
        """Windows ties a hotkey to the thread that asked for it, so pass the request over and wait a moment for it."""
        if not self._hotkey_thread:
            return
        self._esc_done.clear()
        if u.PostThreadMessageW(self._hotkey_thread, ESC_ON if on else ESC_OFF, 0, 0) and \
                threading.get_ident() != self._hotkey_thread:
            self._esc_done.wait(0.5)

    def _hotkeys(self) -> None:
        self._hotkey_thread = threading.get_ident()
        self.failed_hotkeys = [f"Ctrl+Alt+{key}" for i, (key, _, _) in HOTKEYS.items()
                               if not u.RegisterHotKey(None, i, 0x4003, ord(key))]  # ctrl+alt, no auto-repeat
        if self.failed_hotkeys:
            print("Hotkeys already used by another program:", ", ".join(self.failed_hotkeys))
        msg = w.MSG()
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == ESC_ON:
                self.esc_works = bool(u.RegisterHotKey(None, ESC_ID, 0x4000, 0x1B)) or self.esc_works
                self._esc_done.set()
            elif msg.message == ESC_OFF:
                u.UnregisterHotKey(None, ESC_ID)
                self.esc_works = False
                self._esc_done.set()
            elif msg.message == 0x0312 and msg.wParam == ESC_ID:
                self.app.esc_pressed()
            if msg.message == 0x0312 and msg.wParam in HOTKEYS:
                action = HOTKEYS[msg.wParam][1]
                pc.foreground()  # note which app the user came from
                if action == "toggle":
                    if self.main.visible and self.shape == "panel":
                        self.hide()
                        continue
                    self.focus()
                elif action in ("snap", "voice"):
                    pass  # the page takes its picture first, then asks for focus
                else:
                    self.reveal()
                self.app.bus.publish_threadsafe("hotkey", action=action)
