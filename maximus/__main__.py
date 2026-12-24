"""Start Maximus: `python -m maximus` (add --browser to skip the overlay and use a normal browser tab)."""

from __future__ import annotations

if __name__ == "__main__":  # before anything heavy is loaded, so a busy PC doesn't make him crawl
    from .speed import family_at_full_speed
    family_at_full_speed()

import argparse
import asyncio
import faulthandler
import json
import os
import subprocess
import sys
import threading
import traceback
import urllib.error
import urllib.request

from . import pc

PORT = 8427
no_console = False


def tell(text: str) -> None:
    """Nobody sees what he prints when he was started with a double-click, so a problem gets a small window."""
    print(text)
    if no_console and pc.WINDOWS:
        pc.ctypes.windll.user32.MessageBoxW(None, text, "Maximus", 0x40030)
    elif no_console and pc.MAC:
        subprocess.Popen(["osascript", "-e", f'display alert "Maximus" message {json.dumps(text)}'])


def already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1.5) as r:
            return json.load(r).get("app") == "maximus"
    except (OSError, ValueError, urllib.error.URLError):
        return False


def main() -> int:
    global no_console
    no_console = sys.stdout is None or pc.MAC and not sys.stdout.isatty()
    if sys.stdout is None or sys.stderr is None:  # started without a console, so keep a small log instead
        from .store import DATA
        DATA.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(DATA / "maximus.log", "w", encoding="utf-8", buffering=1)
    parser = argparse.ArgumentParser(prog="maximus", description="Maximus, your overlay assistant")
    parser.add_argument("--browser", action="store_true", help="open in your browser instead of the overlay")
    parser.add_argument("--no-open", action="store_true", help="only run the server")
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--shortcut", action="store_true", help="put an icon on the desktop (Windows)")
    args = parser.parse_args()
    if args.shortcut:
        from .server import shortcut, startup_file
        shortcut()
        if startup_file().exists():  # he may have moved to another folder
            shortcut(startup_file())
        return 0
    url = f"http://127.0.0.1:{args.port}"

    if already_running(args.port):
        request = urllib.request.Request(url + "/api/overlay/show", b"{}", {"Content-Type": "application/json"})
        urllib.request.urlopen(request, timeout=5).close()
        print("Maximus is already running, so I brought him back into view.")
        return 0

    faulthandler.dump_traceback_later(25, file=sys.stderr)  # if starting gets stuck, the log says where
    if pc.WINDOWS:  # real pixels everywhere, or clicks and pictures won't line up on scaled screens
        pc.ctypes.windll.user32.SetProcessDpiAwarenessContext(pc.ctypes.c_void_p(-4))

    from .app import App
    from .server import serve

    core = App()
    started, ok = threading.Event(), []

    def ready(success: bool) -> None:
        faulthandler.cancel_dump_traceback_later()
        ok.append(success)
        started.set()

    thread = threading.Thread(target=lambda: asyncio.run(serve(core, args.port, ready)), name="server", daemon=True)

    if args.browser or args.no_open:
        thread.start()
        started.wait(20)
        if not ok or not ok[0]:
            print(f"Port {args.port} is being used by another program.")
            return 1
        print(f"Maximus is at {url}  (Ctrl+C to stop)")
        if args.browser:
            import webbrowser
            webbrowser.open(url)
        try:
            while thread.is_alive():
                thread.join(0.5)
        except KeyboardInterrupt:
            pass
    else:
        from .overlay import Overlay
        thread.start()
        started.wait(20)
        if not ok or not ok[0]:
            tell(f"Port {args.port} is being used by another program, so Maximus can't start. Restarting the computer usually helps.")
            return 1
        Overlay(core, url).run(on_exit=lambda: None)

    core.server.should_exit = True
    thread.join(12)
    return 0


def run() -> None:
    """Everything is saved and closed when main() is done, so end right there. Python would first wait for every helper
    thread, and one that is stuck in Windows kept a dead copy of him in memory."""
    try:
        code = main()
    except Exception:
        traceback.print_exc()
        from .store import DATA
        tell(f"Maximus ran into a problem and has to stop. What went wrong is in maximus.log, in {DATA.parent if pc.MAC else DATA}")
        code = 1
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    run()
