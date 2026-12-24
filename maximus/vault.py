"""Keeps API keys encrypted. Windows ties them to your login (DPAPI); a Mac uses the Keychain.

Keys go in, but the app never sends them back out to any page.
"""

from __future__ import annotations

import base64
import ctypes
import subprocess
import sys

from .store import Store

NAMES = ("claude_key", "grok_key", "twilio_sid", "twilio_token", "phone_pin")
SERVICE = "Maximus"


class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_ulong), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name: str, raw: bytes) -> bytes:
    source = _Blob(len(raw), ctypes.cast(ctypes.create_string_buffer(raw, len(raw)), ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows could not unlock the saved key")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        ctypes.windll.kernel32.LocalFree(out.data)


class Vault:
    def __init__(self, store: Store):
        self.store = store

    def _check(self, name: str) -> None:
        if name not in NAMES:
            raise ValueError("Unknown key")

    def put(self, name: str, value: str) -> None:
        self._check(name)
        value = value.strip()
        if not value:
            return self.remove(name)
        if name == "phone_pin" and not (value.isascii() and value.isdigit() and 6 <= len(value) <= 10):
            raise ValueError("The PIN should be 6 to 10 digits")
        if not value.isascii() or any(c.isspace() for c in value) or len(value) > 500:
            raise ValueError("That doesn't look like a key")
        if sys.platform == "win32":
            self.store.put_kv(f"secret_{name}", base64.b64encode(_dpapi("CryptProtectData", value.encode())).decode())
        elif sys.platform == "darwin":
            subprocess.run(["security", "add-generic-password", "-U", "-s", SERVICE, "-a", name, "-w", value],
                           check=True, capture_output=True)
            self.store.put_kv(f"secret_{name}", "keychain")
        else:
            raise ValueError("Saving keys isn't supported on this system yet")

    def get(self, name: str) -> str:
        self._check(name)
        saved = self.store.get_kv(f"secret_{name}")
        if not saved:
            return ""
        if saved == "keychain":
            done = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", name, "-w"],
                                  capture_output=True, text=True)
            return done.stdout.strip()
        try:
            return _dpapi("CryptUnprotectData", base64.b64decode(saved)).decode()
        except OSError:
            return ""

    def remove(self, name: str) -> None:
        self._check(name)
        self.store.put_kv(f"secret_{name}", "")

    def have(self) -> dict[str, bool]:
        return {name: bool(self.store.get_kv(f"secret_{name}")) for name in NAMES}
