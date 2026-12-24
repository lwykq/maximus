"""Decides what Maximus may do by himself in Auto mode, and what still needs a yes.

The rules here only let something through when it is clearly harmless or easy to undo, never the other way round. What they
stop isn't always worth a card: rules.py knows the big things that always are, and judge.py takes a quick second look at
the rest.
"""

from __future__ import annotations

import dataclasses
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from .store import ROOT

PREFIX = "mcp__maximus__"

PRIVATE = re.compile(
    r"(\.ssh|\.gnupg|\.aws|\.azure|\.kube|\.docker|\.env\b|\.netrc|\.npmrc|\.git-credentials|\.credentials|\.claude\b|"
    r"credential|passw|secret|token|api.?key|private.?key|id_rsa|id_ed25519|\.pem\b|\.pfx\b|\.p12\b|\.kdbx?\b|"
    r"login data|cookies|local state|wallet|microsoft[\\/]protect|maximus\.db|recovery.?(code|key)|seed.?phrase|env:$)", re.I)

# Out of those, the places where passwords and keys really are.
SECRET = re.compile(
    r"(\.ssh\b|\.gnupg|\.aws\b|\.azure\b|\.kube\b|\.netrc|\.npmrc|\.git-credentials|\.credentials|credentials\.(json|xml|db)|id_rsa|id_ed25519|"
    r"\.(pem|pfx|p12|kdbx?)\b|(^|[\s\\/'\"])\.env\b|login data|local state|[\\/]cookies\b|wallet\.dat|microsoft[\\/]protect|maximus\.db|"
    r"recovery.?(code|key)|seed.?phrase|passwords?\.\w{2,5}\b|cmdkey|vaultcmd|get-credential|env:$)", re.I)
SECRETS = "This touches your passwords or keys"
UNCLEAR = "I can't be sure what this command does"
INSIDE_HIM = "This is inside Maximus himself"
RUNS_ITSELF = "This kind of file can run or change things by itself"
TIDIES = "This deletes temporary files"

# Creating one of these is how a program sneaks in or starts itself, so it is never automatic.
RISKY_FILES = {".exe", ".com", ".scr", ".dll", ".msi", ".cpl", ".hta", ".reg", ".vbs", ".vbe", ".wsf", ".lnk", ".url",
               ".jar", ".pif", ".sys", ".inf", ".library-ms", ".settingcontent-ms"}
SAFE_TO_OPEN = {".txt", ".md", ".log", ".csv", ".json", ".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".png", ".jpg",
                ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".mp3", ".wav", ".flac", ".m4a", ".ogg", ".mp4", ".mkv",
                ".mov", ".avi", ".webm"}
KNOWN_APPS = {"notepad", "calc", "mspaint", "explorer", "taskmgr", "write", "snippingtool", "charmap", "magnify", "osk",
              "chrome", "msedge", "firefox", "code", "winword", "excel", "powerpnt", "spotify", "steam", "discord"}
SETTINGS_LINKS = ("ms-settings:", "ms-clock:", "spotify:", "calculator:", "steam://rungameid/", "steam://open/", "minecraft:", "xbox:")
REPLACES = "This replaces something that's already there"

# Big sites whose visitor logs nobody else can read, so an address can't be used to pass your data to a stranger.
KNOWN_SITES = {"google.com", "maps.google.com", "mail.google.com", "youtube.com", "wikipedia.org", "en.wikipedia.org",
               "github.com", "stackoverflow.com", "reddit.com", "old.reddit.com", "learn.microsoft.com",
               "support.microsoft.com", "microsoft.com", "support.apple.com", "apple.com", "docs.python.org",
               "developer.mozilla.org", "bbc.com", "bbc.co.uk", "weather.com", "wttr.in", "api.open-meteo.com",
               "amazon.com", "netflix.com", "twitch.tv", "open.spotify.com", "store.steampowered.com", "x.com",
               "roblox.com", "discord.com"}
URL = re.compile(r"https?://[^\s\"'<>\\)\]}]+", re.I)


@dataclasses.dataclass
class Trust:
    """What one chat has earned so far."""
    made: set[str] = dataclasses.field(default_factory=set)   # files Maximus made here, so he may change them
    seen: set[str] = dataclasses.field(default_factory=set)   # addresses you typed or a web search returned
    sites: set[str] = dataclasses.field(default_factory=set)  # websites you said yes to
    agreed: set[str] = dataclasses.field(default_factory=set) # exact commands and windows you said yes to
    always: set[str] = dataclasses.field(default_factory=set) # what you told him never to ask about again (see rules.py)
    replaces: list[str] = dataclasses.field(default_factory=list)  # files the last command would write over
    matched: bool = False                                     # the last command was let through by one of your own rules
    moved: bool = False                                       # a command changed folder, so short paths are unclear

    def agree(self, name: str, data: dict, why: str) -> None:
        """One yes is enough for the same thing in this chat. Deleting and installing are asked about every time."""
        if why in (LONG_LINK, ODD_SITE):
            text = " ".join(str(data.get(k) or "") for k in ("url", "target", "command"))
            self.sites |= {host for u in URL.findall(text) if (host := urlsplit(u).hostname or "")}
        elif name in ("Bash", "PowerShell") and why not in (SAYS["rm"], SAYS["pip"], REPLACES):
            self.agreed.add(f"{name} {data.get('command')}")

    def note_links(self, text: str) -> None:
        self.seen |= {same_link(u) for u in URL.findall(text or "")[:200]}

    def note_command(self, command: str) -> None:
        if re.search(r"(?<![\w-])(cd|chdir|pushd|popd|sl|set-location|push-location|pop-location)\b", command, re.I):
            self.moved = True


def same_link(url: str) -> str:
    return url.split("#", 1)[0].rstrip("/.,;:!?")


# -- files ---------------------------------------------------------------------------------------
def real(path: str, cwd: str) -> Path | None:
    """The true location of a path, or None if it can't be known for certain."""
    path = path.strip()
    if not path or path.startswith(("\\\\", "//")) or re.search(r"[*?\[\]<>|\x00-\x1f]", path):
        return None
    path = os.path.expanduser(path)
    if re.match(r"^/tmp(/|$)", path) and os.name == "nt":
        path = tempfile.gettempdir() + path[4:]
    if re.match(r"^/[a-z]/", path) and os.name == "nt":       # Git Bash writes C:\ as /c/
        path = f"{path[1]}:{path[2:]}"
    if ":" in path[2:] or (os.name == "nt" and re.match(r"^([a-zA-Z]:)?[^\\/]*$", path) and ":" in path):
        return None
    if os.name == "nt" and path.startswith(("/", "\\")):
        return None
    if any(part != part.rstrip(". ") and part not in (".", "..") for part in re.split(r"[\\/]", path)):
        return None                                           # Windows quietly drops these endings
    return Path(os.path.realpath(os.path.join(cwd, path)))


def scratch(path: Path) -> bool:
    """Somewhere inside the folder for temporary files."""
    folder = Path(os.path.realpath(tempfile.gettempdir()))
    return path != folder and path.is_relative_to(folder)


def place(path: Path | None, cwd: str) -> str:
    """Why this spot isn't an ordinary place for your files, or "" if it is."""
    if path is None:
        return "I can't tell exactly which file this is"
    home, folder = Path(os.path.realpath(Path.home())), Path(os.path.realpath(cwd))
    if path.is_relative_to(ROOT):
        return INSIDE_HIM
    if scratch(path):
        return ""
    if path.is_relative_to(home):
        inside = path.relative_to(home).parts
    elif len(folder.parts) > 2 and path.is_relative_to(folder) and not re.search(
            r"windows|program ?files|programdata", str(folder), re.I):
        inside = path.relative_to(folder).parts
    else:
        return "This is outside your own files"
    if inside and (any(p.startswith(".") for p in inside) or inside[0].lower() in ("appdata", "library")):
        return "This is a settings folder that programs use"
    return ""


def new_file(raw: str, cwd: str, trust: Trust) -> tuple[str, str]:
    """(why to ask, the file) for something about to be written."""
    path = real(raw, cwd)
    problem = place(path, cwd)
    if problem and (path is None or problem == INSIDE_HIM or path.suffix.lower() not in RISKY_FILES):
        return problem, ""
    key = os.path.normcase(str(path))
    if path.suffix.lower() in RISKY_FILES or path.name.lower() in ("claude.md", "desktop.ini", "autorun.inf"):
        return RUNS_ITSELF, ""
    if os.path.lexists(path) and key not in trust.made:
        return REPLACES, ""
    return "", key


def keep_copy(raw: str, cwd: str, folder: Path) -> bool:
    """Put the version you had somewhere safe before he changes it. False means there is no copy, so he has to ask."""
    path = real(raw, cwd)
    try:
        if path is None or not path.is_file() or path.stat().st_size > 20_000_000:
            return False
        box = folder / f"{time.strftime('%Y-%m-%d %H.%M.%S')} {time.time_ns() % 1_000_000:06d}"
        box.mkdir(parents=True)
        shutil.copy2(path, box / path.name)
        (box / "where it was.txt").write_text(str(path), encoding="utf-8")
        return (box / path.name).stat().st_size == path.stat().st_size
    except OSError:
        return False


def tidy_copies(folder: Path, days: int = 30) -> None:
    """Copies older than a month go. Only folders with the marker this file writes are touched."""
    for box in folder.iterdir() if folder.is_dir() else []:
        try:
            if (box / "where it was.txt").is_file() and time.time() - box.stat().st_mtime > days * 86400:
                shutil.rmtree(box)
        except OSError:
            pass


# -- links and apps ----------------------------------------------------------------------------------
LONG_LINK = "This address is very long, and opening it could pass information on"
ODD_SITE = "This address looks like a copy of a well-known site"
DOES_SOMETHING = re.compile(r"[/?&=](log-?out|sign-?out|delete|remove|unsubscribe|confirm|authori[sz]e|oauth\w*|pay|payment|checkout|buy|"
                            r"purchase|transfer|donate|subscribe)(?:[/?&=.]|$)", re.I)
AT_HOME = re.compile(r"[\d.]+|0x.*|localhost|[^.]*|.*\.(local|lan|home|internal|localhost|arpa|test)", re.I)


def link(url: str, trust: Trust, extra: str = "") -> str:
    """`extra` is what a command would send along with it."""
    if same_link(url) in trust.seen and not extra:
        return ""
    try:
        u = urlsplit(url)
        host = (u.hostname or "").lower()
        odd = u.username or u.password or u.port
    except ValueError:
        return "This address looks odd"
    if u.scheme.lower() not in ("http", "https") or odd or "\\" in url or not re.fullmatch(r"[a-z0-9.-]+", host):
        return "This address looks odd"
    bare = host.removeprefix("www.")
    if bare in KNOWN_SITES and not re.match(r"/(url|redirect|amp)\b", u.path, re.I):
        return ""
    if u.path in ("", "/") and not u.query and not u.fragment and bare.count(".") == 1 and len(bare) <= 30:
        return ""                                             # just a site's front page
    if AT_HOME.fullmatch(host):
        return "This reaches a device in your own network"
    if bare in KNOWN_SITES or DOES_SOMETHING.search(f"{u.path}?{u.query}{extra}"):
        return "Opening this address could do something in your name"
    if host in trust.sites:
        return ""
    if any(site in bare and not bare.endswith("." + site) for site in KNOWN_SITES if len(site) > 6):
        return ODD_SITE
    # Reading a normal web page is fine. A very long address could carry something private to a stranger.
    return LONG_LINK if len(host) > 45 or len(u.path + u.query + u.fragment + extra) > 160 else ""


def installed(path: Path, trust: Trust) -> bool:
    """Something you put on this PC yourself: a program where programs live, or a shortcut on your desktop."""
    if re.search(r"unins|install|setup|update|regedit|powershell|cmd", path.name, re.I) or not path.is_file():
        return False
    if os.path.normcase(str(path)) in trust.made:
        return False
    def under(*names: str) -> bool:
        return any(path.is_relative_to(os.path.realpath(os.environ[n])) for n in names if os.environ.get(n))
    if path.suffix.lower() == ".exe":
        return under("ProgramFiles", "ProgramFiles(x86)")
    return path.suffix.lower() in (".lnk", ".url") and path.parent == Path(os.path.realpath(Path.home() / "Desktop"))


def web_address(url: str) -> str:
    """What a browser would make of it: "youtube.com/feed" means https."""
    url = url.strip()
    return url if re.match(r"[a-z][a-z0-9+.-]*:(?!\d)", url, re.I) else "https://" + url


def opening(target: str, cwd: str, trust: Trust) -> str:
    target = target.strip().strip('"').strip()
    if re.match(r"https?:", target, re.I):
        return link(target, trust)
    if target.lower().startswith(SETTINGS_LINKS):
        return ""
    if target.startswith(("\\\\", "//")) or re.match(r"[a-z][a-z0-9+.-]+:", target, re.I):
        return "This opens something unusual"
    looks_like_path = bool(re.search(r"[\\/]", target)) or os.path.lexists(os.path.join(cwd, target)) or os.path.lexists(target)
    if looks_like_path:
        path = real(target, cwd)
        if path is None:
            return "I can't tell exactly what this opens"
        if path.is_dir():
            return ""
        return "" if path.suffix.lower() in SAFE_TO_OPEN or installed(path, trust) else "This could start a program"
    if re.fullmatch(r"[\w-]+(\.[\w-]+)*\.(com|org|net|io|tv|gg|co|uk|app|dev)", target, re.I):
        return link("https://" + target, trust)
    name = target.lower().removesuffix(".exe")
    if name in KNOWN_APPS:
        return ""
    if not re.fullmatch(r"[\w .&'+-]{1,60}", target) or shutil.which(target) or re.search(
            r"install|setup|reset|registry|shell|command prompt|terminal|recovery|log ?off|shut ?down|sign ?out|restart", name):
        return "This starts a system tool"
    return ""


# -- commands ---------------------------------------------------------------------------------------------
POWER = set("""
get-childitem gci ls dir get-item gi get-itemproperty gp get-content gc cat type get-process gps ps get-service gsv
get-date get-location gl pwd get-psdrive get-volume get-disk get-physicaldisk get-partition get-computerinfo
get-ciminstance gcim get-wmiobject gwmi get-counter get-netadapter get-netipaddress get-netipconfiguration get-command
gcm get-help get-host get-random get-member gm get-unique get-filehash get-hotfix get-startapps get-appxpackage
get-scheduledtask get-printer get-culture get-timezone get-uptime get-winevent get-eventlog get-mpcomputerstatus
get-pnpdevice test-path resolve-path join-path split-path select-object select select-string sls where-object where ?
sort-object sort measure-object measure group-object group compare-object format-table ft format-list fl format-wide fw
out-string out-null out-host write-output write-host echo convertto-json convertfrom-json convertto-csv convertfrom-csv
start-sleep sleep whoami hostname systeminfo tasklist nvidia-smi
""".split())
BASH = set("""
ls dir cat head tail wc grep egrep fgrep uniq cut tr stat basename dirname realpath readlink uname whoami hostname
printf echo true false test df du date sleep pwd systeminfo tasklist nvidia-smi
""".split())
KEYWORDS = {"if", "else", "elseif", "try", "catch", "finally", "foreach", "while"}
EACH = {"foreach-object", "%", "foreach"}                     # with a word after it, this runs a method on every item
READS_TEXT = {"get-content", "gc", "cat", "type", "head", "tail", "grep", "egrep", "fgrep", "select-string", "sls"}
KNOWN_VARS = {"home": "~", "env:userprofile": "~", "userprofile": "~"}
TEMP_VARS = ("env:temp", "env:tmp", "temp", "tmp")
METHODS = {"tostring", "trim", "trimstart", "trimend", "split", "replace", "toupper", "tolower", "substring",
           "startswith", "endswith", "contains", "adddays", "addhours", "addminutes", "padleft", "padright", "indexof"}


class Unclear(Exception):
    pass


@dataclasses.dataclass
class Token:
    text: str
    quoted: bool = False
    fixed: bool = True                                        # False when part of it is only known once it runs


class Words(list):
    """One simple command. `piped` means it is fed by the one before it, `called` that it began with a & and runs a program."""
    piped = called = False


def plain(text: str) -> str:
    """One word of a command the way it's compared with your own rules."""
    return re.sub(r"^/([a-z])/", r"\1:/", text.strip().replace("\\", "/").lower())


def program(text: str) -> str:
    return plain(text).rsplit("/", 1)[-1].removesuffix(".exe")


def split(command: str, power: bool) -> list[tuple[list[Token], list[Token]]]:
    """Break a command line into simple commands: [(words, files it writes to), ...]. Raises Unclear if in doubt."""
    if len(command) > 6000 or re.search("[\u2018-\u201f`]|<|\\$[({'\"]|@[\"']|\r(?!\n)", command):
        raise Unclear
    parts: list[tuple[list[Token], list[Token]]] = [(Words(), [])]
    now: Token | None = None
    writing = False
    i, n = 0, len(command)

    def push() -> None:
        nonlocal now, writing
        if now is not None:
            parts[-1][1 if writing else 0].append(now)
            now, writing = None, False

    def variable(at: int) -> int:
        """Handle $name starting at `at`; returns where it ends."""
        nonlocal now
        m = re.compile(r"\$(env:\w+|\w+|\?)", re.I).match(command, at)
        now = now or Token("")
        if not m:
            now.text += "$"
            return at + 1
        known = tempfile.gettempdir() if m[1].lower() in TEMP_VARS else KNOWN_VARS.get(m[1].lower())
        if known and not now.text:
            now.text += os.path.expanduser(known)
        else:
            now.text += m[0]
            now.fixed = now.fixed and m[1].lower() in ("null", "true", "false")
        return m.end()

    while i < n:
        c = command[i]
        if c == "'":
            end = command.find("'", i + 1)
            if end < 0:
                raise Unclear
            now = now or Token("")
            now.text, now.quoted, i = now.text + command[i + 1:end], True, end + 1
        elif c == '"':
            now = now or Token("")
            now.quoted, i = True, i + 1
            while i < n and command[i] != '"':
                if command[i] == "\\" and not power and command[i + 1:i + 2] in ('"', "\\", "$", "\n"):
                    raise Unclear
                if command[i] == "$":
                    i = variable(i)
                else:
                    now.text, i = now.text + command[i], i + 1
            if i >= n:
                raise Unclear
            i += 1
        elif c == "#" and now is None:
            end = command.find("\n", i)
            i = n if end < 0 else end
        elif c == "$":
            i = variable(i)
        elif c == ">":
            if now is not None and not now.quoted and re.fullmatch(r"[\d*]", now.text):
                now = None                                    # the 2 of 2>
            push()
            if writing:
                raise Unclear
            i += 2 if command[i + 1:i + 2] == ">" else 1
            m = re.compile(r"&\d").match(command, i)
            if m:
                i = m.end()
            else:
                writing = True
        elif c in " \t":
            push()
            i += 1
        elif c in ";|\r\n&(){}":
            if c == "&" and command[i:i + 2] != "&&":
                if not power or now is not None or parts[-1][0] or writing:
                    raise Unclear                             # in the background, or something clever
                parts[-1][0].called, i = True, i + 1          # runs the program that comes next
                continue
            if not power and c in "(){}":
                raise Unclear
            if c == "(" and i and re.match(r"[\w'\"\]]", command[i - 1]):
                if now and not now.quoted and now.text.lower() in KEYWORDS:
                    push()
                    parts.append(([], []))
                    i += 1
                    continue
                called = re.search(r"(?:\.(\w+)|(\[math\]::\w+))$", now.text if now and not now.quoted else "", re.I)
                if not called or (called[1] and called[1].lower() not in METHODS):
                    raise Unclear                             # a method that could do anything
            if writing and now is None:
                raise Unclear
            push()
            double = command[i:i + 2] in ("&&", "||")
            parts.append((Words(), []))
            parts[-1][0].piped = c == "|" and not double
            i += 2 if double else 1
        elif c == "\\" and not power:
            raise Unclear
        elif c == "=" and power and now and not now.quoted and re.match(r"\$|\w+$", now.text):
            push()
            now, i = Token("="), i + 1
            push()
        elif c == "@" and power and command[i + 1:i + 2] in ("{", "("):
            i += 1
        else:
            now = now or Token("")
            now.text, i = now.text + c, i + 1
    if writing and now is None:
        raise Unclear
    push()
    return parts


class Shell:
    """Checks one command line, remembering what it would create."""

    def __init__(self, cwd: str, trust: Trust, power: bool):
        self.cwd, self.trust, self.power = cwd, trust, power
        self.moved = trust.moved
        self.stuck: list[Words] = []                          # the parts that need a yes
        self.problems: list[str] = []
        self.replaces: list[str] = []
        self.matched = False
        self.creates: set[str] = set()
        self.taken: set[str] = set()                          # where your own files end up, so those aren't his to touch

    def check(self, command: str) -> str:
        try:
            before: list[Token] = []
            for words, writes in split(command, self.power):
                if words and words.piped and not words.called and self.power and words[0].text.lower() in MOVES:
                    words.insert(1, self.listed(before))      # Get-ChildItem *.pdf | Move-Item -Destination there
                before = words
                problem = self.simple(words)
                if problem:
                    self.stuck.append(words)
                self.problems += filter(None, (problem, *(self.write(w) for w in writes)))
        except Unclear:
            return UNCLEAR
        return next((p for p in self.problems if p in BIG), "") or (self.problems or [""])[0]

    def yours(self, words: Words) -> bool:
        """You told him never to ask about this one again."""
        said = [plain(w.text) for w in words]
        for key in self.trust.always:
            kind, _, rest = key.partition("|")
            want = rest.split("\x1f")
            if kind not in ("run", "only") or not all(w.fixed for w in words[:len(want)]):
                continue
            got = said if kind == "only" else said[:len(want)]
            if got[1:] == want[1:] and got and (got[0] == want[0] or program(got[0]) == want[0]):
                self.matched = True
                return True
        return False

    def listed(self, words: list[Token]) -> Token:
        """The files a Get-ChildItem hands on, written as one path with a star. Raises Unclear if that can't be done."""
        folder, pattern, i = None, None, 1
        if not words or words[0].text.lower() not in ("get-childitem", "gci", "ls", "dir"):
            raise Unclear
        while i < len(words):
            word = words[i].text.lower()
            if word in ("-path", "-literalpath", "-filter") and i + 1 < len(words):
                i += 1
                if word == "-filter":
                    pattern = words[i]
                else:
                    folder = words[i]
            elif not word.startswith("-"):
                if folder:
                    raise Unclear
                folder = words[i]
            elif word not in ("-file", "-force"):
                raise Unclear
            i += 1
        folder = folder or Token(".")
        if "*" in folder.text:
            if pattern:
                raise Unclear
            return folder
        end = pattern or Token("*")
        return Token(os.path.join(folder.text, end.text), True, folder.fixed and end.fixed)

    def write(self, token: Token, folder: bool = False) -> str:
        if token.text.lower() in ("$null", "/dev/null", "nul"):
            return ""
        full = os.path.isabs(os.path.expanduser(token.text)) or re.match(r"^/[a-z]/", token.text)
        if not token.fixed or (self.moved and not full):
            return "I can't tell exactly which file this is"
        if folder:
            return place(real(token.text, self.cwd), self.cwd)
        trust = Trust(made=self.trust.made | self.creates)
        problem, key = new_file(token.text, self.cwd, trust)
        if key in self.taken:
            return REPLACES
        if key:
            self.creates.add(key)
        if problem == REPLACES:
            self.replaces.append(str(real(token.text, self.cwd)))
        return problem

    def simple(self, words: list[Token]) -> str:
        while self.power and len(words) > 1 and words[1].text == "=" and re.fullmatch(
                r"\$\w+|n|e|l|name|label|expression", words[0].text, re.I):
            words = Words(words[2:])                          # $x = something, or a column in a table
        if not words:
            return ""
        first, rest = words[0], words[1:]
        name = first.text.lower()
        texts = [w.text for w in words]
        if any(t.startswith(("\\\\", "//")) for t in texts):
            return "This reaches out to another computer"
        if any(SECRET.search(t) for t in texts):
            return SECRETS
        if self.yours(words):
            return ""
        if any(PRIVATE.search(t) for t in texts):
            return "This touches something private"
        if words.called:
            return SAYS["python"] if first.fixed and self.power else UNCLEAR
        if any("::" in w.text and not w.quoted and not re.match(r"\[(math|datetime)\]::\w+$", w.text, re.I) for w in words):
            return UNCLEAR
        if self.power and (first.quoted or re.match(r"\$|\[|-\w+$|\.\w+$|\d+(\.\d+)?(kb|mb|gb|tb)?([,/*+-]|$)", name)):
            if any(re.fullmatch(r"[-+*/%]?=", w.text) for w in rest):
                return UNCLEAR
            return ""                                         # a value being shown or compared, not a program
        if not first.fixed:
            return UNCLEAR
        if self.power and name in KEYWORDS | EACH and all(
                w.text.lower() in ("if", "-process", "-begin", "-end") for w in rest):
            return ""
        if name in ("cd", "set-location", "sl", "chdir"):
            target = real(rest[0].text, self.cwd) if len(rest) == 1 and rest[0].fixed else None
            if target is None or (self.moved and not os.path.isabs(os.path.expanduser(rest[0].text))):
                self.moved = True
            else:
                self.cwd = str(target)
            return ""
        if name in MOVES and (self.power or name in ("mv", "cp")):
            return self.move(name, rest)
        if name in ("curl", "curl.exe", "irm", "iwr", "invoke-restmethod", "invoke-webrequest"):
            return self.online(name, rest)
        if name in DELETES and rest and all(self.made_here(w) for w in rest):
            return ""                                         # tidying up what he made himself
        if name in DELETES | {"rmdir", "rd"} and self.only_scratch(rest):
            return TIDIES
        if name == "taskkill" and [w.text.lower() for w in rest[:1]] == ["/im"] and len(rest) == 2 and re.fullmatch(
                r"[\w .-]+\.exe", rest[1].text) and rest[1].fixed and rest[1].text.lower() not in KEEP_OPEN:
            return ""                                         # asks the program to close, so it can still offer to save
        if name in VERSIONS and [w.text for w in rest] == ["--version"]:
            return ""
        if name in ("ping", "test-connection", "tracert", "nslookup") and rest and all(
                w.fixed and (re.fullmatch(r"-(n|c|w|count|quiet)|\d{1,2}|1\.1\.1\.1|8\.8\.8\.8", w.text, re.I)
                             or w.text.lower().removeprefix("www.") in KNOWN_SITES) for w in rest):
            return ""
        if name in ("mkdir", "md", "touch", "ni", "new-item", "set-content", "add-content", "ac", "out-file", "tee",
                    "tee-object"):
            return self.create(name, rest)
        if name in ("start-process", "start", "saps", "explorer", "explorer.exe"):
            if len(rest) == 2 and rest[0].text.lower() == "-filepath":
                rest = rest[1:]
            if len(rest) != 1 or not rest[0].fixed:
                return "This starts a program"
            return opening(rest[0].text, self.cwd, self.trust)
        if name == "ipconfig":
            return "" if not rest or [w.text.lower() for w in rest] == ["/all"] else "This changes a PC setting"
        if SAYS.get(name) == SAYS["pip"]:
            sub = next((w.text.lower() for w in rest if not w.text.startswith("-")), "")
            if sub in ("list", "show", "search", "freeze", "info", "view", "outdated", "ls", "why", "source"):
                return ""
            return SAYS["python"] if name == "npx" or sub in ("run", "test", "start", "exec", "x", "tree") else SAYS["pip"]
        if name not in (POWER if self.power else BASH):
            return SAYS.get(name) or "This isn't one of the everyday commands I run by myself"
        if name in ("systeminfo", "tasklist") and rest or name == "nvidia-smi" and any(
                not re.match(r"--(query|format)", w.text) for w in rest):
            return UNCLEAR
        if self.power and any(re.match(r"-(c|cn|co|com\w*|cim\w*|session\w*|asjob)$", w.text, re.I) for w in rest):
            return "This reaches out to another computer"
        if not self.power and name in ("date", "hostname") and any(not w.text.startswith("+") for w in rest):
            return "This changes a PC setting"
        if not self.power and name == "uniq" and sum(not w.text.startswith("-") for w in rest) > 1:
            return "This writes to a file"
        if self.power and name == "hostname" and rest:
            return "This changes a PC setting"
        if name in READS_TEXT and any(re.search(r"[*?\[]", w.text) and re.search(r"(^|[\\/])\.", w.text) for w in rest):
            return "This could read hidden settings files"
        return ""

    def made_here(self, token: Token) -> bool:
        full = os.path.isabs(os.path.expanduser(token.text))
        path = real(token.text, self.cwd) if token.fixed and (full or not self.moved) else None
        return path is not None and os.path.normcase(str(path)) in (self.trust.made | self.creates) - self.taken \
            and path.is_file()

    def only_scratch(self, rest: list[Token]) -> bool:
        """Every single thing it deletes is a temporary file."""
        names = [w for w in rest if not re.fullmatch(r"-(path|literalpath|force|recurse|r|f|rf|fr|fo|erroraction|confirm:\$false)|/[sq]|silentlycontinue",
                                                     w.text, re.I)]
        paths = [real(w.text, self.cwd) if w.fixed and (os.path.isabs(w.text) or w.text.startswith("/tmp/") or not self.moved) else None for w in names]
        return bool(paths) and all(p is not None and scratch(p) for p in paths)

    def spot(self, token: Token, many: bool = False) -> Path | None:
        """Where a file is that would be moved, or None if that isn't an ordinary, certain place inside your folders."""
        text = token.text
        if not token.fixed or (self.moved and not os.path.isabs(os.path.expanduser(text))):
            return None
        head, tail = os.path.split(text.rstrip("\\/"))
        wild = many and "*" in tail
        path = real(head or "." if wild else text, self.cwd)
        if path is None or place(path, self.cwd):
            return None
        home = Path(os.path.realpath(Path.home()))
        deep = len(path.relative_to(home).parts) if path.is_relative_to(home) else 9
        return None if deep < (1 if wild else 2) else path / tail if wild else path

    def move(self, name: str, rest: list[Token]) -> str:
        """Moving, renaming and copying inside your own folders is easy to undo, as long as nothing gets replaced."""
        why, copy, rename = SAYS[name], name in COPIES, name in ("ren", "rename", "rni", "rename-item")
        spots, named, i = [], {}, 0
        while i < len(rest):
            word = rest[i].text.lower()
            if word.startswith("-") and not rest[i].quoted:
                if self.power and word in ("-path", "-literalpath", "-destination", "-newname") and i + 1 < len(rest):
                    named["to" if word in ("-destination", "-newname") else "from"] = rest[i + 1]
                    i += 2
                    continue
                if self.power and word == "-erroraction" and i + 1 < len(rest):
                    i += 1                                    # nothing gets replaced either way, so -Force is fine too
                elif word not in (("-recurse", "-force", "-passthru", "-verbose") if self.power else ("-n", "-v", "-r", "-a", "-f")):
                    return why
            else:
                spots.append(rest[i])
            i += 1
        to = named.get("to") or (spots.pop() if spots else None)
        sources = ([named["from"]] if "from" in named else []) + spots
        if not to or not sources or (self.power and len(sources) > 1):
            return why
        places = [self.spot(s, many=not rename) for s in sources]
        if None in places:
            return why
        if rename:
            if re.search(r"[\\/:]", to.text) or not to.fixed or real(to.text, self.cwd) is None:
                return why
            goal = places[0].parent / to.text
        else:
            goal = self.spot(Token(os.path.join(to.text, "x"), to.quoted, to.fixed))
            if goal is None:
                return why
            goal = goal.parent
        inside = goal.is_dir() or len(sources) > 1 or any("*" in p.name for p in places)
        for path in places:
            if inside:
                found = [f.name for f in path.parent.glob(path.name)] if "*" in path.name else [path.name]
                ends = [goal / f for f in found]
            else:
                ends = [goal]
            keys = {os.path.normcase(str(e)) for e in ends}
            if any(os.path.lexists(e) for e in ends) or keys & (self.taken | self.creates):
                return REPLACES
            self.taken |= keys
            if inside:
                continue
            if goal.suffix.lower() in RISKY_FILES and goal.suffix.lower() != path.suffix.lower():
                return why
        return ""

    def online(self, name: str, rest: list[Token]) -> str:
        """Fetching a page or a picture is fine. Sending, or saving something that can run, isn't."""
        why, curl = SAYS["curl"], name == "curl.exe" or not self.power
        alone = CURL_ALONE if curl else {"-usebasicparsing"}
        pairs = CURL_PAIRS if curl else {"-uri": "url", "-outfile": "file", "-timeoutsec": "", "-method": "get"}
        urls, sent, asks_only, i = [], [], not curl, 0
        while i < len(rest):
            word = rest[i].text if curl else rest[i].text.lower()
            if not rest[i].fixed:
                return why
            if not word.startswith("-"):
                urls.append(rest[i].text)
            elif word in alone or curl and re.fullmatch(r"-[sSLfG]+", word):
                asks_only = asks_only or word == "--get" or curl and not word.startswith("--") and "G" in word
            elif word in pairs and i + 1 < len(rest) and rest[i + 1].fixed:
                i, kind, value = i + 1, pairs[word], rest[i + 1]
                if kind == "url":
                    urls.append(value.text)
                elif kind == "file":
                    if os.path.splitext(value.text)[1].lower() not in SAFE_TO_OPEN and value.text != "/dev/null":
                        return "This downloads a file that isn't a normal document, picture or song"
                    problem = self.write(value)
                    if problem:
                        return problem
                elif kind == "data":
                    sent.append(value.text)
                elif kind == "get" and value.text.lower() != "get" or kind == "format" and re.search("@|output", value.text):
                    return why
                elif kind == "header" and not re.match(r"(accept|user-agent)[\w-]*:", value.text, re.I):
                    return why
            else:
                return why
            i += 1
        if len(urls) != 1 or not re.match(r"https?://", urls[0], re.I) or re.search(r"[{}\[\]]", urls[0]):
            return why
        if sent and (not asks_only or any("@" in s for s in sent)):
            return why
        return link(urls[0], self.trust, "&".join(sent))

    def create(self, name: str, rest: list[Token]) -> str:
        if not self.power:
            if name not in ("mkdir", "touch", "tee"):
                return "This isn't one of the everyday commands I run by myself"
            flags = [w.text for w in rest if w.text.startswith("-")]
            if set(flags) - {"-p"}:
                return UNCLEAR
            files = [w for w in rest if not w.text.startswith("-")]
            return next(filter(None, (self.write(w, folder=name == "mkdir") for w in files)), "")
        paths, loose, kind, i = [], [], "", 0
        while i < len(rest):
            word = rest[i].text.lower()
            if word.startswith("-") and not rest[i].quoted:
                if word in ("-force", "-append", "-nonewline"):
                    i += 1
                    continue
                if word not in ("-path", "-literalpath", "-filepath", "-itemtype", "-value", "-encoding") or i + 1 >= len(rest):
                    return UNCLEAR
                if word in ("-path", "-literalpath", "-filepath"):
                    paths.append(rest[i + 1])
                elif word == "-itemtype":
                    kind = rest[i + 1].text.lower()
                i += 2
            else:
                loose.append(rest[i])
                i += 1
        if not paths:
            if not loose:
                return "I can't tell exactly which file this is"
            paths.append(loose[0])
        if kind not in ("", "file", "directory"):
            return UNCLEAR
        return self.write(paths[0], folder=kind == "directory" or name in ("mkdir", "md"))


COPIES = {"cp", "copy", "cpi", "copy-item"}
MOVES = COPIES | {"mv", "move", "mi", "ren", "rename", "rni", "move-item", "rename-item"}
DELETES = {"rm", "del", "erase", "ri", "remove-item"}
VERSIONS = {"python", "python3", "py", "node", "npm", "git", "dotnet", "uv", "pip", "ffmpeg", "cargo", "claude", "java"}
KEEP_OPEN = {"explorer.exe", "python.exe", "pythonw.exe", "claude.exe", "winlogon.exe", "csrss.exe", "dwm.exe", "svchost.exe"}
CURL_ALONE = {"--silent", "--show-error", "--location", "--fail", "--compressed", "--get"}
CURL_PAIRS = {"-m": "", "--max-time": "", "--connect-timeout": "", "--retry": "", "-o": "file", "--output": "file",
              "-d": "data", "--data": "data", "--data-urlencode": "data", "-H": "header", "--header": "header",
              "-A": "", "--user-agent": "", "-w": "format", "--write-out": "format", "--url": "url", "-X": "get", "--request": "get"}

# Plainer words for the cards people will see most.
SAYS = {word: why for why, words in {
    "This deletes something": "rm del erase rd rmdir ri unlink remove-item clear-content clear-recyclebin",
    "This copies something in a way I'm not sure about": "cp copy cpi copy-item",
    "This moves or renames something you already had": "mv move mi ren rename rni move-item rename-item",
    "This closes a running program": "kill taskkill spps stop-process",
    "This installs or removes programs": "winget choco scoop msiexec pip pip3 npm npx uv brew install-module install-package",
    "This goes online": "curl wget iwr irm invoke-webrequest invoke-restmethod ssh scp ftp",
    "This runs a program": "python python3 py node powershell pwsh cmd bash sh java dotnet",
}.items() for word in words.split()}


# Whatever else is in a command, these come first on the card.
BIG = (SECRETS, SAYS["rm"], SAYS["pip"], REPLACES)


# -- mouse and keyboard ------------------------------------------------------------------------------------------
RUNS_THINGS = {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "openconsole.exe", "wsl.exe",
               "mintty.exe", "regedit.exe", "mmc.exe", "powershell_ise.exe", "taskmgr.exe", "msiexec.exe", "consent.exe"}
CHANGES_PC = {"systemsettings.exe", "control.exe", "securityhealthui.exe", "sechealthui.exe"}
MONEY = re.compile(r"\b(bank(ing)?|paypal|venmo|cash app|checkout|payments?|billing|wallet|crypto|coinbase|binance|robinhood|"
                   r"credit cards?|place (your )?order|passwords?|passkeys?|2fa|two-factor|authenticator|bitwarden|1password|"
                   r"keepass\w*|lastpass)\b", re.I)


def hands(name: str, data: dict, title: str, exe: str) -> tuple[str, str]:
    """(why to ask first, what a yes covers for the rest of the chat). Everyday windows need no yes."""
    exe, keys = exe.lower(), re.sub(r"\s", "", str(data.get("keys") or "").lower())
    if name.endswith("press_keys"):
        if exe == "explorer.exe" and re.search(r"(^|\+)del(ete)?$", keys):
            return SAYS["rm"], ""
        if re.search(r"(^|\+)(win|windows|super|meta|cmd)\+(r|x)$", keys):
            return "This opens a box that can run commands", ""
    if exe in RUNS_THINGS:
        return "This window can run commands or change your PC", "window " + exe
    if exe in CHANGES_PC:
        return "This window changes your PC's settings", "window " + exe
    if MONEY.search(title):
        return "This window looks like it's about money or passwords", "window " + title
    return "", ""


SECRET_BOX = re.compile(r"\b(password|passwort|passcode|pin( code)?|cvv|cvc|security code|card number|cardholder|expir(y|ation)|iban|sort code|"
                        r"account number|routing number|social security|ssn|one[- ]time code|verification code|2fa|seed phrase|api key)\b", re.I)
SPENDS = "This spends money"
PRESSES = [(why, re.compile(rf"\b(?:{words})\b", re.I)) for why, words in (
    (SPENDS, r"buy|pay|purchase|(?:place|complete|submit)(?: your| my)? order|order now|check ?out|donate|transfer|withdraw|deposit|bid|"
                          r"start(?: my| your)?(?: free)? trial|upgrade now|book now|reserve"),
    ("This sends or posts something in your name", r"send|post|publish|tweet|reply|submit|share now|go live|apply now"),
    ("This deletes something", r"delete|remove|erase|discard|wipe|format|factory reset|empty(?: the)? (?:recycle )?bin|clear (?:all|history|data)"),
    ("This installs or removes programs", r"install|uninstall|update now|run anyway"),
    ("This signs you up or changes an account", r"sign up|create(?: an| my| your)? account|register|subscribe|unsubscribe|deactivate|close account|"
                                               r"sign out|log ?out|change password|join now"),
    ("This agrees to something for you", r"i agree|agree|accept|authori[sz]e|grant|allow|consent"))]


def pressing(name: str, kind: str, around: str = "") -> str:
    """Why a button needs a yes, going by its own words. `around` is what a small dialog says next to its Yes or OK."""
    name = name.strip()
    for why, words in PRESSES:
        hit = words.search(name)
        # A link or list row is usually a title, like "How to delete a file", so there only a short command counts.
        if hit and (kind not in ("link", "item", "cell", "tab", "tree item", "text") or (hit.start() == 0 and len(name) <= 28)):
            return why
    if around and re.fullmatch(r"(yes|ok(ay)?|continue|proceed|confirm|do it|sure)( anyway)?[.!]?", name, re.I):
        return next((why for why, words in PRESSES if words.search(around)), "")
    return "This confirms something" if re.match(r"(yes, )?confirm\b", name, re.I) else ""


# -- the one question everything else asks ----------------------------------------------------------------------
def check(name: str, data: dict, cwd: str, trust: Trust) -> str:
    """Why this needs a yes, in words for the card, or "" when he may go ahead by himself."""
    own = name.removeprefix(PREFIX)
    if own != name:
        if own in ("add_routine", "read_clipboard", "write_clipboard", "ask_computer", "scroll"):
            return ""
        if own == "open_thing":
            return opening(str(data.get("target") or ""), cwd, trust)
        if own == "add_widget":
            return ""                                         # it runs in a locked box, away from your files
        if own == "call_phone":
            return "A call costs a little money"
        if own in ("app_look", "side_task", "web_look"):
            return ""
        return "This uses your mouse and keyboard"
    if name in ("Bash", "PowerShell"):
        trust.replaces, trust.matched = [], False
        if data.get("dangerouslyDisableSandbox"):
            return UNCLEAR
        if f"{name} {data.get('command')}" in trust.agreed:
            return ""
        shell = Shell(cwd, trust, name == "PowerShell")
        problem = shell.check(str(data.get("command") or ""))
        trust.replaces = shell.replaces if set(shell.problems) == {REPLACES} == {problem} else []
        trust.matched = shell.matched and not problem
        if not problem:
            trust.made |= shell.creates
            trust.made = {m for m in trust.made if not any(m == t or m.startswith(t + os.sep) for t in shell.taken)}
        return problem
    if name == "Write":
        problem, key = new_file(str(data.get("file_path") or ""), cwd, trust)
        if key:
            trust.made.add(key)
        return problem
    if name == "Edit":
        return new_file(str(data.get("file_path") or ""), cwd, trust)[0]
    if name in ("Read", "Glob", "Grep"):
        where = " ".join(str(data.get(k) or "") for k in ("file_path", "path", "pattern" if name == "Glob" else "glob"))
        if re.search(r"(^|\s)(\\\\|//)", where):
            return "This reaches out to another computer"
        return SECRETS if SECRET.search(where) else "This looks at something private" if PRIVATE.search(where) else ""
    if name == "WebFetch":
        return link(str(data.get("url") or ""), trust)
    if name == "WebSearch":
        return ""
    return "This comes from one of your other tools"
