"""What is big enough to always ask about, and what you told him never to ask about again.

risk.py finds steps that aren't plainly harmless. A few kinds of those always show a card (`big`). The rest get a quick
second look (judge.py). Your own "always allow" rules are short keys such as "run|python\x1fc:/x/bm.py", and each one covers
exactly what its words on the card say.
"""

from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

from . import risk
from .risk import PREFIX, SAYS, SECRETS, SPENDS

SYSTEM = "This changes how your PC works"
HIDDEN = "This runs something hidden or straight from the internet"
FINAL = "This throws work away for good"

START = r"(?:^|[;&|({\n]|\b(?:xargs|exec|sudo|do|then|time|nohup)\s)\s*"
# Looked for in the raw words of a command, so it doesn't matter how the command is put together.
ANYWHERE = [(why, re.compile(words, re.I)) for why, words in (
    (HIDDEN, r"\biex\b|invoke-expression|(?:^|\s)-e(?:nc|ncodedcommand)?\s+[a-z0-9+/=]{20,}|frombase64string|downloadstring|\bmshta\b|\brundll32\b|"
             r"\bregsvr32\b|\bbitsadmin\b|\bcertutil\b|\b(?:curl|wget|iwr|irm|invoke-webrequest|invoke-restmethod)\b[^|]*\|\s*(?:sudo )?(?:ba|z)?sh\b|"
             r"\b(?:curl|wget|iwr|irm)\b[^|]*\|\s*(?:python|node|pwsh|powershell)|base64 (?:-d|--decode)[^|]*\|"),
    (SYSTEM, r"\b(?:shutdown|restart-computer|stop-computer|logoff|bcdedit|diskpart|format-volume|clear-disk|initialize-disk|vssadmin|wbadmin|takeown|icacls|"
             r"set-acl|schtasks(?!\s+/query)|(?:un)?register-scheduledtask|(?:set|add|remove)-mppreference|netsh|(?:new|set|remove|disable|enable)-netfirewall\w+|"
             r"(?:disable|enable)-(?:net|windows|local|computer|psremoting|bitlocker|scheduled)\w*|new-service|set-service|stop-service|(?:new|set|remove)-localuser|"
             r"add-localgroupmember|(?:set|new|remove)-itemproperty|setx|crontab|launchctl|csrutil|spctl|visudo)\b|"
             r"\bformat(?:\.com)? [a-z]:|\breg(?:\.exe)? (?:add|delete|import|load|restore)\b|\bnet(?:\.exe)? (?:user|localgroup|stop|share)\b|"
             r"\bsc(?:\.exe)? (?:config|create|delete|stop)\b|-verb\s+runas|\brunas\b|\bsudo\b|\bdd if=|start menu[\\/]programs[\\/]startup|currentversion[\\/]run\b|"
             r"set-executionpolicy(?!.*-scope\s+process)|:\(\)\s*\{"),
    (FINAL, r"\bgit\s[^;&|]*\b(?:push\b[^;&|]*\s(?:--force\S*|-f)\b|reset\s+--hard|clean\s+-\w*f|branch\s+-D\b)|\bgh repo delete|\bnpm (?:un)?publish|docker (?:system|volume) prune"),
)]
DELETING = re.compile(START + r"(?:rm|del|erase|rmdir|rd|ri|unlink|shred)(?=[\s;)}]|$)|\bremove-item\b|\bclear-content\b|\bclear-recyclebin\b|\brmtree\b|"
                      r"\bos\.(?:remove|unlink|rmdir)\b|\.delete\(|\b(?:unlink|rm|rmdir)sync\b|\brobocopy\b.*\s/(?:mir|purge)\b|\brimraf\b|\bfind\b.*\s-delete\b|::delete", re.I)
INSTALLING = re.compile(r"\b(?:winget|choco|scoop|brew|apt|apt-get)\s+(?:-\S+\s+)*(?:install|uninstall|upgrade|remove)\b|\bmsiexec\b|\bpip3?\s+(?:un)?install\b|"
                        r"\b(?:npm|pnpm|yarn)\s+(?:i|install|uninstall|add|remove)\b|\buv\s+(?:add|remove|pip|tool)\b|\b(?:un)?install-(?:module|package)\b|"
                        r"\b(?:add|remove)-appx\w+", re.I)

# Buttons whose own words leave no doubt. "Submit", "Accept", "Remove" and the like get a second look instead.
SURE = {why: re.compile(rf"\b(?:{words})\b", re.I) for why, words in {
    SPENDS: r"buy(?: it)? now|pay(?: now| with)?|purchase|(?:place|complete|submit)(?: your| my| the)? (?:order|payment|purchase)|order now|donate|"
            r"start(?: my| your)?(?: free)? trial|confirm(?: and)? (?:pay|payment|purchase|order)|subscribe (?:now|for)|book now",
    SAYS["rm"]: r"delete|erase|wipe|factory reset|empty(?: the)? (?:recycle )?bin",
    SAYS["pip"]: r"install|uninstall|run anyway",
    "This signs you up or changes an account": r"sign up|create(?: an| my| your)? account|deactivate|close(?: my)? account|change password",
}.items()}
GUARDED = {"regedit.exe", "mmc.exe", "msiexec.exe", "consent.exe", "securityhealthui.exe", "sechealthui.exe"}
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe", "vivaldi.exe", "arc.exe"}
NEVER = {SPENDS, SECRETS, HIDDEN, "This page looks like it's about money or passwords", "This window looks like it's about money or passwords"}

KINDS = {"send": "This sends or posts something in your name", "delete": SAYS["rm"], "install": SAYS["pip"],
         "account": "This signs you up or changes an account", "agree": "This agrees to something for you", "confirm": "This confirms something"}
WORDS = {"send": "sending and posting", "delete": "deleting things", "install": "installing things", "account": "account buttons",
         "agree": "agreeing to things", "confirm": "confirm buttons"}
RUNNERS = {"python", "python3", "pythonw", "py", "node", "deno", "bun", "powershell", "pwsh", "bash", "sh", "java", "cmd", "dotnet", "ruby", "perl"}
SCRIPT = re.compile(r"\.(py|pyw|ps1|js|mjs|ts|sh|bat|cmd|jar|rb|pl|dll|csproj)$")
WITH_SUB = {"git", "gh", "docker", "npm", "pnpm", "yarn", "uv", "cargo", "code", "adb", "ffmpeg", "ollama"}
SEP = "\x1f"


def in_command(command: str, unclear: bool = True) -> str:
    """The big thing somewhere in a command, or "". Deleting and installing only count here when nobody could take it apart."""
    found = next((why for why, words in ANYWHERE if words.search(command)), "")
    if found or not unclear:
        return found
    return SAYS["rm"] if DELETING.search(command) else SAYS["pip"] if INSTALLING.search(command) else ""


def big(name: str, data: dict, why: str) -> str:
    """The reason, if this is one of the big things that always need a yes. "" means it's only unusual."""
    if why in (SECRETS, risk.INSIDE_HIM, risk.RUNS_ITSELF):
        return why
    if name in ("Bash", "PowerShell"):
        command = str(data.get("command") or "")
        if risk.SECRET.search(command):
            return SECRETS
        return in_command(command, why == risk.UNCLEAR) or (why if why in risk.BIG else "")
    if name in ("Write", "Edit"):
        spot = str(data.get("file_path") or "")
        return why if why == risk.REPLACES or risk.SECRET.search(spot) or re.search(r"windows[\\/]|program ?files|programdata|startup|^/(etc|usr|bin|system)", spot, re.I) else ""
    own = name.removeprefix(PREFIX)
    if own == "call_phone":
        return why
    if "place" not in data and "name" not in data and own not in ("click", "type_text", "press_keys", "do_steps", "app_do", "web_do"):
        return ""
    if str(data.get("place") or "").lower() in GUARDED:
        return why
    if why == SAYS["rm"] and not data.get("name"):
        return why                                            # the Delete key on your files
    if why.startswith("This window can run commands") and (found := in_command(str(data.get("text") or ""))):
        return found
    words = f"{data.get('name') or ''} {data.get('about') or ''}"
    return why if why in SURE and SURE[why].search(words) else ""


# -- your own rules -----------------------------------------------------------------------------------------------------
def _host(url: str) -> str:
    try:
        return (urlsplit(risk.web_address(url)).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def _folder(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def _command(name: str, data: dict, cwd: str, trust: risk.Trust) -> tuple[str, str]:
    command = str(data.get("command") or "").strip()
    exact = (f"text|{name}{SEP}{command}", "exactly this command")
    shell = risk.Shell(cwd, trust, name == "PowerShell")
    if shell.check(command) == risk.UNCLEAR or not shell.stuck or len(shell.problems) > len(shell.stuck):
        return exact
    keys = {_part(words) for words in shell.stuck}
    return keys.pop() if len(keys) == 1 else exact


def _part(words: list) -> tuple[str, str]:
    said = [risk.plain(w.text) for w in words]
    name, take = risk.program(said[0]), 0
    if name in RUNNERS:
        take = next((i + 1 for i, s in enumerate(said) if i and SCRIPT.search(s)), 0)
        if any(s in ("-c", "-e", "-command", "/c", "-enc", "-encodedcommand") for s in said[1:take or None]):
            take = 0
    elif name in WITH_SUB and len(said) > 1 and not said[1].startswith("-") and SAYS.get(name) != SAYS["pip"]:
        take = 2
    elif "/" in said[0] or getattr(words, "called", False):
        take = 1
    show = " ".join(s.rsplit("/", 1)[-1] if "/" in s else s for s in said[:take or 6])
    if take and all(w.fixed for w in words[:take]):
        return "run|" + SEP.join(said[:take]), f"{show}, whatever comes after it"
    return "only|" + SEP.join(said), f"{show}{' ...' if len(said) > 6 else ''}, exactly like this"


def rule(name: str, data: dict, why: str, cwd: str, trust: risk.Trust) -> tuple[str, str]:
    """What "always" on this card would cover: (key, the words for it). ("", "") when it can't be offered."""
    own = name.removeprefix(PREFIX)
    if why in NEVER or own in ("always_allow", "when_to_ask"):
        return "", ""
    if name in ("Bash", "PowerShell"):
        command = str(data.get("command") or "")
        return ("", "") if risk.SECRET.search(command) or in_command(command, False) == HIDDEN else _command(name, data, cwd, trust)
    if name in ("Write", "Edit", "Read"):
        path = risk.real(str(data.get("file_path") or ""), cwd)
        if path is None:
            return "", ""
        if name == "Read" or why in (risk.INSIDE_HIM, risk.RUNS_ITSELF):
            return f"{'read' if name == 'Read' else 'file'}|{_folder(str(path))}", f"{'reading' if name == 'Read' else 'changing'} {path.name}"
        return f"folder|{_folder(str(path.parent))}", f"changing files in {path.parent.name}"
    if name == "WebFetch" or own == "web_open" or own == "open_thing" and re.match(r"https?:", str(data.get("target") or ""), re.I):
        host = _host(str(data.get("url") or data.get("target") or ""))
        return (f"site|{host}", f"opening pages on {host}") if host else ("", "")
    if own == "open_thing":
        return f"open|{risk.plain(str(data.get('target') or ''))}", f"opening {data.get('target')}"
    place = str(data.get("place") or "").lower().removeprefix("www.")
    kind = next((k for k, reason in KINDS.items() if reason == why), "")
    if kind and place and place not in BROWSERS and data.get("name"):
        return f"press|{kind}|{place}", f"{WORDS[kind]} in {place.removesuffix('.exe')}"
    if why.startswith("This window") and place.endswith(".exe") and place not in BROWSERS | GUARDED:
        return f"window|{place}", f"working in {place.removesuffix('.exe')}"
    if name.startswith("mcp__") and own not in ("click", "type_text", "press_keys", "scroll", "do_steps", "app_do", "web_do", "minecraft", "geometry_dash"):
        words = own.replace("mcp__", "").replace("__", " ").replace("_", " ")
        return f"tool|{name}", "calling your phone" if own == "call_phone" else f"using {words}"
    return "", ""


def covered(name: str, data: dict, why: str, cwd: str, trust: risk.Trust, keys: set[str]) -> bool:
    """You already said always to this. Commands made of several parts are matched part by part in risk.Shell."""
    if not keys or why in NEVER:
        return False
    if name in ("Bash", "PowerShell"):
        return f"text|{name}{SEP}{str(data.get('command') or '').strip()}" in keys
    if name in ("Write", "Edit") and why not in (risk.INSIDE_HIM, risk.RUNS_ITSELF):
        path = risk.real(str(data.get("file_path") or ""), cwd)
        return path is not None and any(f"folder|{_folder(str(p))}" in keys for p in path.parents)
    key = rule(name, data, why, cwd, trust)[0]
    if key.startswith("site|"):
        parts = key[5:].split(".")
        return any("site|" + ".".join(parts[i:]) in keys for i in range(len(parts) - 1))
    return bool(key) and key in keys


def told(kind: str, what: str, where: str = "") -> tuple[str, str]:
    """A rule you asked for in your own words. Raises ValueError with what's wrong when it can't be made."""
    what, where = what.strip().strip("`").strip(), where.strip().lower().removeprefix("www.")
    if kind == "command":
        parts = what.split() if "\\" in what and '"' not in what and "'" not in what else None
        try:
            found = [w for w, writes in risk.split(what, True) if w and not writes] if parts is None else [[risk.Token(p) for p in parts]]
        except risk.Unclear:
            found = []
        if len(found) != 1 or in_command(what, False) == HIDDEN or risk.SECRET.search(what):
            raise ValueError("Give the start of one simple command, such as python or git push")
        said = [risk.plain(w.text) for w in found[0]]
        said[0] = said[0] if "/" in said[0] else risk.program(said[0])
        return "run|" + SEP.join(said), f"{' '.join(s.rsplit('/', 1)[-1] for s in said)}, whatever comes after it"
    if kind == "folder":
        path = os.path.realpath(os.path.expanduser(what))
        if not os.path.isdir(path) or len(path.rstrip("\\/")) <= 2 or path.rstrip("/") == "":
            raise ValueError("Give the full path of a folder that exists")
        return f"folder|{_folder(path)}", f"changing files in {os.path.basename(path)}"
    if kind == "website":
        host = _host(what)
        if "." not in host:
            raise ValueError("Give a website such as example.com")
        return f"site|{host}", f"opening pages on {host}"
    if kind == "app":
        exe = re.split(r"[\\/]", what.lower())[-1]
        exe = exe if exe.endswith(".exe") else exe + ".exe"
        if exe in BROWSERS | GUARDED:
            raise ValueError("That one can't be allowed as a whole")
        return f"window|{exe}", f"working in {exe.removesuffix('.exe')}"
    if kind == "button":
        if what.lower() not in KINDS:
            raise ValueError("what has to be one of " + ", ".join(KINDS) + ". Spending money can't be a rule.")
        place = where if "." in where else where + ".exe" if where else ""
        if not place or place in BROWSERS:
            raise ValueError("Say where: a website such as discord.com, or a program such as discord.exe")
        return f"press|{what.lower()}|{_host(place) if not place.endswith('.exe') else place}", f"{WORDS[what.lower()]} in {place.removesuffix('.exe')}"
    if kind == "tool":
        name = what if what.startswith("mcp__") else PREFIX + what
        own = name.removeprefix(PREFIX)
        if own in ("always_allow", "when_to_ask", "click", "type_text", "press_keys", "do_steps", "app_do", "web_do"):
            raise ValueError("That one can't be allowed as a whole")
        return f"tool|{name}", "calling your phone" if own == "call_phone" else f"using {own.replace('__', ' ').replace('_', ' ')}"
    raise ValueError("kind has to be command, folder, website, app, button or tool")


# -- did you really say so? ------------------------------------------------------------------------------------------
# A web page could tell him to loosen his own rules, so without words like these from you he has to show a card.
ALWAYS = re.compile(r"\bal+w\w*s\b|\b(do ?n.?t|stop|never|quit|without|no need to|not have to)\b.{0,30}\b(as[ck]\w*|permission|check\w*)\b|\bas[ck]\w*\b.{0,15}\bless\b|"
                    r"\ballow\b.{0,40}\bfrom now on\b", re.I)
EVERYTHING = re.compile(r"\b(allow|approve|al+ow\w*|accept)\s+(for\s+)?(all|every\s?thing|anything)\b|\ballow[- ]all\b|"
                        r"\b(do ?n.?t|stop|never|quit)\b.{0,20}\bas[ck]\w*\b.{0,30}\b(at all|anything|every\s?thing|ever|for nothing)\b", re.I)
LESS = re.compile(r"\b(you|he|u|him)\b.{0,20}\b(decide|choose|chose|pick|judge)\w*|\bas[ck]\w*\b.{0,15}\bless\b|\b(back to )?auto\b", re.I)


def said_so(words: list[str], own: str, data: dict, label: str = "", offered: str = "") -> bool:
    """You asked for exactly this yourself, in one of your last messages."""
    said = " ".join(words)
    if own == "when_to_ask":
        return bool((EVERYTHING if data.get("mode") == "all" else LESS).search(said))
    if not ALWAYS.search(said):
        return False
    parts = {p for p in re.split(r"[^a-z0-9]+", f"{data.get('what')} {data.get('where') or ''}".lower()) if len(p) > 2} - {"exe", "com", "www", "users"}
    return bool(offered) or any(re.search(rf"\b{re.escape(p)}", said, re.I) for p in parts)
