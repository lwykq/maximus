"""The little blue cursor that shows where Maximus is working. It is only a picture: clicks go straight through it."""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from ctypes import wintypes as w

import numpy as np

from . import pc

SIZE, SHOWN_FOR = 34, 2.5


def arrow(pressed: bool = False) -> np.ndarray:
    """A blue pointer with a light edge, as see-through pixels in the order Windows wants them."""
    import cv2
    big = np.zeros((SIZE * 4, SIZE * 4, 4), np.uint8)
    if pressed:
        cv2.circle(big, (24, 24), 44, (110, 70, 40, 110), 8, cv2.LINE_AA)
    shape = np.array([[18, 14], [18, 98], [40, 78], [54, 110], [70, 103], [56, 72], [86, 70]], np.int32)
    cv2.fillPoly(big, [shape], (150, 108, 62, 255), cv2.LINE_AA)
    cv2.polylines(big, [shape], True, (255, 253, 251, 255), 7, cv2.LINE_AA)
    small = cv2.resize(big, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    small[:, :, :3] = (small[:, :, :3].astype(np.uint16) * small[:, :, 3:] // 255).astype(np.uint8)
    return small


class Cursor:
    def __init__(self) -> None:
        self.at: tuple[int, int] | None = None
        self._jobs: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self.hwnd = 0

    def go(self, x: int, y: int, press: bool = False) -> None:
        """Glide there. Never raises: a missing picture must not stop the work."""
        if not pc.WINDOWS:
            return
        if not self._thread or not self._thread.is_alive():
            self._ready.clear()
            self._thread = threading.Thread(target=self._run, name="cursor", daemon=True)
            self._thread.start()
            self._ready.wait(1)
        self._jobs.put((x, y, press))
        time.sleep(0.12)

    def _run(self) -> None:
        try:
            u, g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
            u.CreateWindowExW.restype = u.GetDC.restype = g.CreateCompatibleDC.restype = g.CreateDIBSection.restype = ctypes.c_void_p
            u.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, *[ctypes.c_void_p] * 4]
            # layered, click-through, always on top, not in the taskbar, never takes focus
            self.hwnd = u.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x8000000, "Static", "", 0x80000000, 0, 0, SIZE, SIZE, None, None, None, None)
            hwnd = w.HWND(self.hwnd)
            u.SetWindowDisplayAffinity(hwnd, 0x11)            # he shouldn't see his own cursor in his pictures
            dc = ctypes.c_void_p(u.GetDC(None))
            looks = []
            for pressed in (False, True):
                bits = ctypes.c_void_p()
                head = (ctypes.c_uint32 * 10)(40, SIZE, (-SIZE) & 0xFFFFFFFF, 1 | 32 << 16)
                mem = ctypes.c_void_p(g.CreateCompatibleDC(dc))
                bmp = ctypes.c_void_p(g.CreateDIBSection(dc, ctypes.byref(head), 0, ctypes.byref(bits), None, 0))
                g.SelectObject(mem, bmp)
                pixels = arrow(pressed).tobytes()
                ctypes.memmove(bits, pixels, len(pixels))
                looks.append(mem)

            def draw(x: float, y: float, pressed: bool) -> None:
                u.UpdateLayeredWindow(hwnd, None, ctypes.byref(w.POINT(round(x) - 5, round(y) - 4)), ctypes.byref(w.SIZE(SIZE, SIZE)),
                                      looks[pressed], ctypes.byref(w.POINT(0, 0)), 0, ctypes.byref(ctypes.c_uint32(0x01FF0000)), 2)

            self._ready.set()
            msg, shown, last = w.MSG(), False, 0.0
            while True:
                try:
                    x, y, press = self._jobs.get(timeout=0.05)
                    fx, fy = self.at or (x + 60, y + 60)
                    for i in range(1, 8):
                        t = 1 - (1 - i / 7) ** 3
                        draw(fx + (x - fx) * t, fy + (y - fy) * t, False)
                        if not shown:
                            u.ShowWindow(hwnd, 4)
                            shown = True
                        time.sleep(0.012)
                    draw(x, y, press)
                    self.at, last = (x, y), time.monotonic()
                except queue.Empty:
                    if shown and time.monotonic() - last > SHOWN_FOR:
                        u.ShowWindow(hwnd, 0)
                        shown = False
                while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    u.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            print("cursor:", exc)
            self._ready.set()
