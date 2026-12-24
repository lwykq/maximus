"""Puts uv in uv/, for the Windows download. uv is the free tool by Astral that gets Python and his parts.

    python tools/get_uv.py

It comes from its makers' own page, and it's only used if it's exactly the file they published.
"""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

VERSION = "0.14.0"
SHA256 = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
OUT = Path(__file__).resolve().parent.parent / "uv"


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


if __name__ == "__main__":
    data = get(f"https://github.com/astral-sh/uv/releases/download/{VERSION}/uv-x86_64-pc-windows-msvc.zip")
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit("That isn't the uv it should be, so nothing was saved.")
    OUT.mkdir(exist_ok=True)
    (OUT / "uv.exe").write_bytes(zipfile.ZipFile(io.BytesIO(data)).read("uv.exe"))
    (OUT / "LICENSE-MIT").write_bytes(get(f"https://raw.githubusercontent.com/astral-sh/uv/{VERSION}/LICENSE-MIT"))
    print("uv", VERSION, "is ready. uv.exe:", hashlib.sha256((OUT / "uv.exe").read_bytes()).hexdigest())
