"""Computer helpers: stats, media, clipboard, opening things, and (Windows, when allowed) mouse and keyboard."""

from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from ctypes import wintypes as w
from typing import Any, Iterator

import psutil

WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
NO_WINDOW = 0x08000000


def _run(*args: str, stdin: str | None = None) -> str:
    """Small Mac command-line helpers. Arguments are passed directly, never through a shell."""
    try:
        return subprocess.run(args, input=stdin, capture_output=True, text=True, timeout=8).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main_mic() -> tuple[str, str]:
    """The microphone picked as the main input in Windows' sound settings, as (id, name). Empty when there is none."""
    if not WINDOWS:
        return "", ""
    ole, held = ctypes.windll.ole32, []

    def guid(text: str) -> Any:
        return ctypes.pointer((ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le))

    def ask(thing: Any, slot: int, *args: Any) -> None:
        table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
        ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *map(type, args))(table[slot])(thing, *args)

    def new() -> Any:
        held.append(ctypes.c_void_p())
        return ctypes.pointer(held[-1])

    began = ole.CoInitializeEx(None, 0)
    ident, value = ctypes.c_void_p(), (ctypes.c_uint64 * 3)()
    try:
        if ole.CoCreateInstance(guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                                guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), new()) < 0:
            return "", ""
        ask(held[0], 4, ctypes.c_int(1), ctypes.c_int(0), new())        # the default recording device
        ask(held[1], 5, ctypes.pointer(ident))
        mic = ctypes.wstring_at(ident.value)
        try:
            ask(held[1], 4, ctypes.c_uint(0), new())                    # its properties, and there its friendly name
            key = (ctypes.c_byte * 20).from_buffer_copy(uuid.UUID("a45c254e-df1c-4efd-8020-67d146a850e0").bytes_le +
                                                        (14).to_bytes(4, "little"))
            ask(held[2], 5, ctypes.pointer(key), ctypes.pointer(value))
            return mic, ctypes.wstring_at(value[1]) if value[0] & 0xFFFF == 31 and value[1] else ""
        except OSError:
            return mic, ""
    except OSError:
        return "", ""                     # nothing is plugged in
    finally:
        ole.PropVariantClear(ctypes.pointer(value))
        ole.CoTaskMemFree(ident)
        for thing in reversed(held):
            if thing.value:
                ask(thing, 2)
        if began >= 0:
            ole.CoUninitialize()


class _Format(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tag", ctypes.c_ushort), ("channels", ctypes.c_ushort), ("rate", ctypes.c_uint), ("bytes", ctypes.c_uint),
                ("align", ctypes.c_ushort), ("bits", ctypes.c_ushort), ("extra", ctypes.c_ushort)]


class _Buffer(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("size", ctypes.c_uint), ("used", ctypes.c_uint), ("user", ctypes.c_void_p),
                ("flags", ctypes.c_uint), ("loops", ctypes.c_uint), ("next", ctypes.c_void_p), ("reserved", ctypes.c_void_p)]


class Silent(OSError):
    """The microphone was working and stopped, like Bluetooth headphones that jump to a phone."""


def microphone(stop: threading.Event, block: int = 960, buffers: int = 50) -> Iterator[bytes]:
    """Sound from the main microphone, 60 thousandths of a second at a time: 16 kHz, 16 bit, one channel."""
    mm, kernel = ctypes.windll.winmm, ctypes.windll.kernel32
    kernel.CreateEventW.restype = ctypes.c_void_p
    ready, handle = ctypes.c_void_p(kernel.CreateEventW(None, False, False, None)), ctypes.c_void_p()
    store = [ctypes.create_string_buffer(block * 2) for _ in range(buffers)]
    heads = [_Buffer(ctypes.addressof(s), block * 2) for s in store]
    size = ctypes.sizeof(_Buffer)
    try:
        how = _Format(1, 1, 16000, 32000, 2, 16, 0)
        if failed := mm.waveInOpen(ctypes.byref(handle), 0xFFFFFFFF, ctypes.byref(how), ready, None, 0x50000):
            raise OSError(f"the microphone would not open ({failed})")
        for head in heads:
            if mm.waveInPrepareHeader(handle, ctypes.byref(head), size) or mm.waveInAddBuffer(handle, ctypes.byref(head), size):
                raise OSError("the microphone would not take a buffer")
        if failed := mm.waveInStart(handle):
            raise OSError(f"the microphone would not start ({failed})")
        turn, last = 0, time.monotonic()
        while not stop.is_set():
            if not heads[turn].flags & 1:                                   # not filled yet
                if time.monotonic() - last > 4:
                    raise Silent("the microphone went silent")
                kernel.WaitForSingleObject(ready, 250)
                continue
            sound, last = store[turn].raw[:heads[turn].used], time.monotonic()
            heads[turn].flags &= ~1
            if mm.waveInAddBuffer(handle, ctypes.byref(heads[turn]), size):
                raise Silent("the microphone was unplugged")
            turn = (turn + 1) % buffers
            if sound:
                yield sound
    finally:
        if handle.value:
            mm.waveInReset(handle)
            for head in heads:
                mm.waveInUnprepareHeader(handle, ctypes.byref(head), size)
            mm.waveInClose(handle)
        kernel.CloseHandle(ready)


# Online games whose anti-cheat bans automated input. Hands always refuses while one is in front.
PROTECTED = {n.lower() for n in (
    "FortniteClient-Win64-Shipping.exe", "VALORANT-Win64-Shipping.exe", "cs2.exe", "csgo.exe", "r5apex.exe",
    "r5apex_dx12.exe", "cod.exe", "cod_hq.exe", "RainbowSix.exe", "RainbowSix_Vulkan.exe", "RobloxPlayerBeta.exe",
    "TslGame.exe", "Overwatch.exe", "RustClient.exe", "EscapeFromTarkov.exe", "League of Legends.exe",
    "RocketLeague.exe", "dota2.exe", "GTA5.exe", "GTA5_Enhanced.exe", "destiny2.exe", "Marvel-Win64-Shipping.exe",
    "DeadByDaylight-Win64-Shipping.exe", "bf6.exe", "bf2042.exe", "FC26.exe", "Discovery.exe", "PioneerGame.exe",
)}

if WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.GetForegroundWindow.restype = w.HWND
    user32.SetForegroundWindow.argtypes = [w.HWND]
    user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user32.IsWindow.argtypes = [w.HWND]
    for fn, res, args in (
        ("OpenClipboard", w.BOOL, [w.HWND]), ("GetClipboardData", w.HANDLE, [w.UINT]),
        ("SetClipboardData", w.HANDLE, [w.UINT, w.HANDLE]),
    ):
        getattr(user32, fn).restype, getattr(user32, fn).argtypes = res, args
    for fn, res, args in (
        ("GlobalAlloc", w.HGLOBAL, [w.UINT, ctypes.c_size_t]), ("GlobalLock", w.LPVOID, [w.HGLOBAL]),
        ("GlobalUnlock", w.BOOL, [w.HGLOBAL]),
    ):
        getattr(kernel32, fn).restype, getattr(kernel32, fn).argtypes = res, args


# -- which window is the user in? --------------------------------------------
_last_other: int = 0


def foreground() -> tuple[int, str, str]:
    """(handle, title, exe) of the window the user is really in, skipping our own overlay."""
    global _last_other
    if MAC:
        front = _run("lsappinfo", "front")
        found = re.search(r'"LSDisplayName"="(.*)"', _run("lsappinfo", "info", "-only", "name", front)) if front else None
        return 0, "", found[1] if found else ""
    if not WINDOWS:
        return 0, "", ""
    hwnd = user32.GetForegroundWindow() or 0
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        hwnd = _last_other if _last_other and user32.IsWindow(_last_other) else 0
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    elif hwnd:
        _last_other = hwnd
    return (hwnd, *_about(hwnd, pid.value)) if hwnd else (0, "", "")


def middle(hwnd: int) -> tuple[int, int] | None:
    """Where a window is. None when it's minimised."""
    r = w.RECT()
    if not hwnd or user32.IsIconic(w.HWND(hwnd)) or not user32.GetWindowRect(w.HWND(hwnd), ctypes.byref(r)):
        return None
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def inside(hwnd: int) -> dict:
    """The part of a window without its frame, in screen positions."""
    r, p = w.RECT(), w.POINT()
    user32.GetClientRect(w.HWND(hwnd), ctypes.byref(r))
    user32.ClientToScreen(w.HWND(hwnd), ctypes.byref(p))
    return {"left": p.x, "top": p.y, "width": r.right, "height": r.bottom}


def to_front(hwnd: int) -> bool:
    if user32.GetForegroundWindow() != hwnd:
        me, other = ctypes.windll.kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(w.HWND(user32.GetForegroundWindow()), None)
        user32.ShowWindow(w.HWND(hwnd), 9 if user32.IsIconic(w.HWND(hwnd)) else 5)
        user32.AttachThreadInput(me, other, True)
        user32.SetForegroundWindow(hwnd)
        user32.AttachThreadInput(me, other, False)
        time.sleep(0.4)
    return user32.GetForegroundWindow() == hwnd


def front_spot() -> tuple[int, int] | None:
    return middle(foreground()[0]) if WINDOWS else None


def _about(hwnd: int, pid: int) -> tuple[str, str]:
    buf = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(hwnd, buf, 300)
    try:
        return buf.value, psutil.Process(pid).name()
    except psutil.Error:
        return buf.value, ""


def window_at(x: int, y: int) -> tuple[str, str]:
    """(title, exe) of the window under a spot on the screen, which isn't always the one you're in."""
    if WINDOWS:
        user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
        user32.GetAncestor.argtypes, user32.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
        hwnd, pid = user32.GetAncestor(user32.WindowFromPoint(w.POINT(x, y)), 2), w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if hwnd and pid.value != os.getpid():
            return _about(hwnd, pid.value)
    return foreground()[1:]


# -- stats ---------------------------------------------------------------------
_gpu_cache: tuple[float, dict | None] = (0.0, None)
_nvml = None  # NVIDIA's own library: thousands of times cheaper than starting nvidia-smi each time


def _nvidia() -> dict | None:
    global _nvml
    if _nvml is None:
        lib = ctypes.CDLL("nvml.dll" if WINDOWS else "libnvidia-ml.so.1")
        card = ctypes.c_void_p()
        if lib.nvmlInit_v2() or lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)):
            raise OSError("no NVIDIA card")
        name = ctypes.create_string_buffer(96)
        lib.nvmlDeviceGetName(card, name, 96)
        _nvml = lib, card, name.value.decode(errors="replace")
    lib, card, name = _nvml
    use, mem, temp = (ctypes.c_uint * 2)(), (ctypes.c_ulonglong * 3)(), ctypes.c_uint()
    if lib.nvmlDeviceGetUtilizationRates(card, use) or lib.nvmlDeviceGetMemoryInfo(card, mem) or \
            lib.nvmlDeviceGetTemperature(card, 0, ctypes.byref(temp)):
        raise OSError("the graphics driver is busy")
    return {"name": name, "percent": float(use[0]), "used_gb": round(mem[2] / 2**30, 1),
            "total_gb": round(mem[0] / 2**30, 1), "temp_c": float(temp.value)}


def gpu() -> dict | None:
    global _gpu_cache
    if time.time() - _gpu_cache[0] < 2:
        return _gpu_cache[1]
    try:
        info = _nvidia()
    except (OSError, AttributeError):
        info = None
    _gpu_cache = (time.time(), info)
    return info


def stats(processes: int = 6) -> dict:
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if WINDOWS else "/")
    out = {
        "cpu": psutil.cpu_percent(interval=None),
        "ram": {"percent": mem.percent, "used_gb": round(mem.used / 2**30, 1), "total_gb": round(mem.total / 2**30, 1)},
        "disk": {"percent": disk.percent, "free_gb": round(disk.free / 2**30), "total_gb": round(disk.total / 2**30)},
        "gpu": gpu(),
        "uptime_h": round((time.time() - psutil.boot_time()) / 3600, 1),
    }
    if processes:
        groups: dict[str, dict] = {}
        for p in psutil.process_iter(["name", "memory_info"]):
            name, info = p.info["name"], p.info["memory_info"]
            if name and info and name != "System Idle Process":
                g = groups.setdefault(name, {"name": name, "mb": 0, "count": 0})
                g["mb"] += info.rss / 2**20
                g["count"] += 1
        top = sorted(groups.values(), key=lambda g: -g["mb"])[:processes]
        out["top"] = [{**g, "mb": round(g["mb"])} for g in top]
    return out


# -- clipboard -------------------------------------------------------------------
def _open_clipboard() -> None:
    for _ in range(20):
        if user32.OpenClipboard(None):
            return
        time.sleep(0.02)
    raise OSError("Another program is using the clipboard. Try again.")


def clipboard_read() -> str:
    if MAC:
        return _run("pbpaste")
    _open_clipboard()
    try:
        handle = user32.GetClipboardData(13)  # CF_UNICODETEXT
        if not handle:
            return ""
        ptr = kernel32.GlobalLock(handle)
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def clipboard_write(text: str) -> None:
    if MAC:
        _run("pbcopy", stdin=text)
        return
    raw = text.encode("utf-16-le") + b"\0\0"
    handle = kernel32.GlobalAlloc(0x0002, len(raw))
    ptr = kernel32.GlobalLock(handle)
    ctypes.memmove(ptr, raw, len(raw))
    kernel32.GlobalUnlock(handle)
    _open_clipboard()
    try:
        user32.EmptyClipboard()
        user32.SetClipboardData(13, handle)
    finally:
        user32.CloseClipboard()


# -- keyboard and mouse ------------------------------------------------------------
class _KI(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class _MI(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("extra", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", _KI), ("mi", _MI)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("u", _U)]


let_go = threading.Event()  # set when the user presses Esc: whatever is being typed or clicked ends at once


class LetGo(Exception):
    """The user took the mouse and keyboard back."""


def _send(*events: _INPUT) -> None:
    arr = (_INPUT * len(events))(*events)
    if user32.SendInput(len(events), arr, ctypes.sizeof(_INPUT)) != len(events):
        raise OSError("Windows blocked the input. The app in front may be running as administrator.")


def _key(vk: int = 0, scan: int = 0, flags: int = 0) -> _INPUT:
    return _INPUT(1, _U(ki=_KI(vk, scan, flags, 0, 0)))


VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "return": 0x0D,
    "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF, "next": 0xB0, "previous": 0xB1, "stop": 0xB2,
    "play_pause": 0xB3, **{f"f{i}": 0x6F + i for i in range(1, 13)},
}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, *range(0xAD, 0xB4)}


def _vk(name: str) -> int:
    name = name.strip().lower()
    if name in VK:
        return VK[name]
    if len(name) == 1 and name.isalnum() and name.isascii():
        return ord(name.upper())
    if len(name) == 1:
        code = user32.VkKeyScanW(ctypes.c_wchar(name))
        if code != -1:
            return code & 0xFF
    raise ValueError(f"I don't know a key called '{name}'")


class _Pointer(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("cursor", ctypes.c_void_p), ("x", ctypes.c_int32), ("y", ctypes.c_int32)]


def pointer_shown() -> bool:
    """Games hide the mouse pointer while you play and show it in menus."""
    now = _Pointer(ctypes.sizeof(_Pointer))
    return not user32.GetCursorInfo(ctypes.byref(now)) or bool(now.flags & 1 and now.cursor)


def press(combo: str, times: int = 1) -> None:
    keys = [_vk(k) for k in combo.split("+")]
    for _ in range(max(1, min(times, 50))):
        if let_go.is_set():
            raise LetGo
        for down in (True, False):
            _send(*[_key(k, user32.MapVirtualKeyW(k, 0), (0 if down else 2) | (1 if k in EXTENDED else 0))
                    for k in (keys if down else reversed(keys))])
        time.sleep(0.01)


def type_text(text: str) -> None:
    for n, line in enumerate(text.split("\n")):
        if n:
            press("enter")
        raw = line.encode("utf-16-le")
        units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
        for at in range(0, len(units), 16):                   # a handful at a time is quick, and Esc still stops it at once
            if let_go.is_set():
                raise LetGo
            _send(*[_key(scan=unit, flags=4 | up) for unit in units[at:at + 16] for up in (0, 2)])
            time.sleep(0.006)


BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010), "middle": (0x0020, 0x0040)}


def click(x: int, y: int, button: str = "left", count: int = 1) -> None:
    down, up = BUTTONS[button]
    if let_go.is_set():
        raise LetGo
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.02)
    for n in range(max(1, min(count, 3))):
        if n:
            time.sleep(0.04)
        _send(_INPUT(0, _U(mi=_MI(0, 0, 0, down, 0, 0))), _INPUT(0, _U(mi=_MI(0, 0, 0, up, 0, 0))))
    time.sleep(0.01)


def _mouse(flags: int, dx: int = 0, dy: int = 0) -> None:
    _send(_INPUT(0, _U(mi=_MI(dx, dy, 0, flags, 0, 0))))


def drag(x: int, y: int, to_x: int, to_y: int) -> None:
    """Pick something up at one spot and drop it at another."""
    if let_go.is_set():
        raise LetGo
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.03)
    _mouse(BUTTONS["left"][0])
    try:
        for i in range(1, 13):
            if let_go.is_set():
                raise LetGo
            user32.SetCursorPos(round(x + (to_x - x) * i / 12), round(y + (to_y - y) * i / 12))
            _mouse(0x0001)                                    # a real move, so the app sees the drag
            time.sleep(0.012)
    finally:
        _mouse(BUTTONS["left"][1])


def scroll(x: int, y: int, clicks: int) -> None:
    user32.SetCursorPos(int(x), int(y))
    _send(_INPUT(0, _U(mi=_MI(0, 0, ctypes.c_ulong(clicks * 120).value, 0x0800, 0, 0))))


def media(action: str, times: int = 1) -> None:
    if action not in ("volume_mute", "volume_down", "volume_up", "next", "previous", "stop", "play_pause"):
        raise ValueError(f"Unknown media action '{action}'")
    if MAC:
        return _mac_media(action, times)
    press(action, times)


def _mac_media(action: str, times: int) -> None:
    step = 2 * times
    if action == "volume_mute":
        script = "set volume output muted not (output muted of (get volume settings))"
    elif action.startswith("volume"):
        sign = "+" if action == "volume_up" else "-"
        script = f"set volume output volume ((output volume of (get volume settings)) {sign} {step})"
    else:
        word = {"play_pause": "playpause", "next": "next track", "previous": "previous track", "stop": "pause"}[action]
        script = (f'if application "Spotify" is running then\ntell application "Spotify" to {word}\n'
                  f'else\ntell application "Music" to {word}\nend if')
    _run("osascript", "-e", script)


def open_thing(target: str) -> None:
    """Open an app, file, folder or web address the way double-clicking or Win+R would."""
    target = target.strip().strip('"')
    if not target:
        raise ValueError("Nothing to open")
    if MAC:
        path = os.path.expanduser(target)
        ways = [["open", "--", path]] if os.path.exists(path) or re.match(r"[a-z][a-z0-9+.-]*:", target, re.I) else [
            ["open", "-a", target], ["open", f"https://{target}"]] if "." in target else [["open", "-a", target]]
        if not any(subprocess.run(way, capture_output=True, timeout=20).returncode == 0 for way in ways):
            raise ValueError(f"I couldn't find anything called '{target}' to open")
        return
    try:
        os.startfile(target)
        return
    except OSError:
        pass
    # Not a path or registered program: look for a Start menu app with that name.
    script = ("$n=$env:MAXIMUS_APP; $a=Get-StartApps | Where-Object {$_.Name -like \"*$n*\"} | "
              "Sort-Object {$_.Name.Length} | Select-Object -First 1; "
              "if($a){Start-Process ('shell:AppsFolder\\'+$a.AppID); $a.Name}else{exit 3}")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True,
                          timeout=20, creationflags=NO_WINDOW, env={**os.environ, "MAXIMUS_APP": target})
    if done.returncode:
        raise ValueError(f"I couldn't find anything called '{target}' to open")
