"""Makes the two downloads for everybody: Maximus-Windows.zip and Maximus-Mac.zip.

    python tools/pack_public.py [folder]     the folder is ../publish/maximus if you leave it out

Run tools/get_uv.py first. GitHub does all of this by itself, see .github/workflows/release.yml.

Only files named here go in. A file in maximus/ that isn't named stops the packing, so nothing slips in or gets forgotten.
README.md is left out for as long as it has a {{gap}} to fill in.
"""

import getpass
import re
import socket
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "publish" / "maximus"

CODE = """__init__ __main__ app aside brain browser builder bus business calls claude commands cursor dashmap dragon ears eye
geometry grok hand hearing judge live minecraft models network overlay pc phone reflex ring risk rules scheduler senate
server speed store tools vault voice widgets""".split()
WEB = """app.js face.js icon.ico icon.png index.html manifest.json md.js style.css widget.css widget.html widget.js""".split()
BOTH = [*(f"maximus/{n}.py" for n in CODE), *(f"maximus/web/{n}" for n in WEB), ".python-version", "LICENSE", "pyproject.toml", "uv.lock"]
PACKAGES = {
    "Maximus for Windows": ["Start Maximus.cmd", "How to start.txt", "uv/uv.exe", "uv/LICENSE-MIT", *BOTH],
    "Maximus for Mac": ["Install on Mac.command", "mac/Info.plist", "mac/maximus", *BOTH],
}
RUNNABLE = {"Install on Mac.command", "mac/maximus"}
PICTURES = (".png", ".ico", ".exe")  # nothing to read in these

PRIVATE = {
    "a key or token": r"sk-ant-[\w-]{8}|sk-[A-Za-z0-9]{20}|xai-[A-Za-z0-9]{16}|gh[pousr]_[A-Za-z0-9]{20}|github_pat_|AKIA[0-9A-Z]{16}|\bAC[0-9a-f]{32}\b|-----BEGIN [A-Z ]*PRIVATE",
    "an email address": r"[\w.+-]+@(?!example\.)[\w-]+\.(?:com|net|org|me|io|dev)\b",
    "a home folder": r"[A-Za-z]:[\\/]+Users[\\/]+(?!me\b)\w+|/Users/(?!me\b)\w+|/home/(?!me\b)\w+",
    "this computer or its user": rf"(?i)\b(?:{re.escape(getpass.getuser())}|{re.escape(socket.gethostname())})\b",
}


def check() -> list[str]:
    wrong = []
    for file in sorted((ROOT / "maximus").rglob("*")):
        name = file.relative_to(ROOT).as_posix()
        if file.is_file() and "__pycache__" not in name and name not in BOTH:
            wrong.append(f"{name} isn't in the list")
    for name in sorted({n for names in PACKAGES.values() for n in names}):
        if not (ROOT / name).is_file():
            wrong.append(f"{name} is missing")
        elif not name.endswith(PICTURES):
            wrong += private(name, (ROOT / name).read_text("utf-8"))
    return wrong


def private(name: str, text: str) -> list[str]:
    """Where something personal seems to be. Never says what it is."""
    return [f"{name}:{n} looks like {what}" for n, line in enumerate(text.splitlines(), 1)
            for what, pattern in PRIVATE.items() if re.search(pattern, line)]


def content(name: str) -> bytes:
    data = (ROOT / name).read_bytes()
    if name.endswith(PICTURES):
        return data
    data = data.replace(b"\r\n", b"\n")  # a Mac can't run Windows line endings
    return data.replace(b"\n", b"\r\n") if name.endswith((".cmd", ".txt")) else data


def pack(title: str, names: list[str], readme: Path | None) -> Path:
    out = OUT / f"{title.replace(' for ', '-')}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted([*names, "README.md"] if readme else names):
            info = zipfile.ZipInfo(f"{title}/{name}", (2026, 1, 1, 0, 0, 0))
            info.create_system = 3  # Unix, so the Mac keeps the "can be run" mark
            info.external_attr = (0o100755 if name in RUNNABLE else 0o100644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, readme.read_bytes() if name == "README.md" else content(name))
    return out


if __name__ == "__main__":
    readme = ROOT / "README.md"
    words = readme.read_text("utf-8") if readme.is_file() else ""
    problems = check() + private("README.md", words)
    if problems:
        sys.exit("Nothing was packed:\n  " + "\n  ".join(problems))
    OUT.mkdir(parents=True, exist_ok=True)
    for title, names in PACKAGES.items():
        made = pack(title, names, readme if words and "{{" not in words else None)
        print(f"Made {made} ({made.stat().st_size / 1024:.0f} KB)")
    if not words or "{{" in words:
        print(f"{readme} isn't finished, so the zips came out without it. Run this again when it is.")
