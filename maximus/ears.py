"""Always listening for his name, and then to what you say. All of it happens on this computer.

A very cheap check notices when somebody starts and stops talking. Only then does the speech model turn those few seconds
into words. If they don't begin with his name they are thrown away on the spot: never saved, logged or sent. After his
name, the words he hears go to Claude as an ordinary text message.
"""

from __future__ import annotations

import difflib
import re
import subprocess
import threading
import time
from collections import deque
from contextlib import closing
from queue import SimpleQueue
from typing import TYPE_CHECKING, Any, Callable, Iterable

from . import pc

if TYPE_CHECKING:
    from .app import App

# Different ears spell his name differently. The doubtful ones only count when said the way you call someone.
FIRM = r"[ea]?maximus|maximas|maximos|maximous|maxmus|maximis"
DOUBTFUL = r"maximum|maximums|maximize|maximise|maxima|maxims"
LEAD = r"(?:(?:hey|hay|he|a|tay|pay|hi|hello|okay|ok|yo|oh|so|um|uh|well|and|but|alright|please|no|yes|yeah),? +)*"
ABOUT = r"(?! *(?:'s|is|was|isn't|wasn't|has|hasn't|had|said|says|does|doesn't|didn't|and|or|decimus|meridius)\b)"
CALLED = re.compile(rf"(?:^|(?<=[.!?] )){LEAD}(?:(?:{FIRM})\b(?:[,.!?:;]+|{ABOUT})|(?:{DOUBTFUL})\b(?:[,.!?:;]+|$)) *", re.I)
# Other things his name turns into. They are worth listening to a second time, a little slower and a little faster.
SOUNDS_LIKE = re.compile(r"(?:(?:hey|hay|he|hi|okay|ok|a),? )?(?:e?[mn][aeiou](?:x|cks|ks|gs)\w*|\w*xim\w*)\b", re.I)
CALLED_LAST = re.compile(rf", (?:{FIRM})\b[.!?]*$", re.I)

HUSH = re.compile(r"(?:(?:please|wait|no|okay|ok|hey|oh|just|alright|stop) )*"
                  r"(?:stop(?: it| that| him| talking| now| please)?|stopp?in'?g?|stopped|stump|stuff|staub|tomp|star(?:p|pe|pet)|be quiet|quiet|"
                  r"shut up|shush|hush)")
CANCEL = re.compile(r"never ?mind(?: that)?|cancel(?: that| it)?|nothing|forget (?:it|that|about it)")
SLEEP = re.compile(r"(?:go (?:back )?to )?sleep(?: now)?|good ?night")
_SOFTLY = r"(?:(?:please|okay|ok|now|just|you can|can you|could you|hey|no|yeah|well|alright) )*"
_FOR_NOW = r"(?: (?:now|please|for now|for a (?:bit|while|minute|second)|right now|(?:until|till|unless) i (?:say|call) .*))*"
AWAY = re.compile(rf"{_SOFTLY}(?:(?:stop|quit|don't|do not) (?:listen|listening|hearing)(?: in)?(?: to (?:me|us|this|that))?|"
                  r"that's (?:all it|all|it|enough)(?: thanks| thank you| folks)?|(?:go on )?mute(?: yourself| your (?:mic|microphone|ears)| him| me)|go mute|that is all|that(?:'ll| will) be all|leave me alone|go away|not now|"
                  r"i'm (?:done|done talking|good|not talking to you)|i (?:wasn't|was not|am not) talking to you|"
                  rf"ignore (?:me|that|this|us)|dismissed|you can go){_FOR_NOW}")
MUTE_LAST = re.compile(r"\b(?:(?:stop|quit) listening(?: to me)?|mute yourself)(?: now| please)?[.!]*$", re.I)
# "Maximus, open Discord" and "Maximus opened Discord" sound the same, and only one of them is something to ask for.
ASKED = {"opened": "open", "made": "make", "stopped": "stop", "closed": "close", "turned": "turn", "played": "play",
         "started": "start", "showed": "show", "called": "call", "looked": "look", "searched": "search", "added": "add",
         "wrote": "write", "paused": "pause", "deleted": "delete", "moved": "move", "changed": "change"}
# Things people say along with someone who is talking. They are no reason to stop.
ALONG = {"yeah", "yes", "yep", "ok", "okay", "right", "cool", "nice", "lol", "haha", "ha", "mhm", "wow", "good", "great", "sure",
         "thanks", "thank", "you", "alright", "really", "uh", "huh", "um", "mm", "hm", "hmm", "ah", "oh", "god", "true", "perfect"}
CUTS_IN = {"stop", "wait", "maximus", "hey", "no", "hold", "hang", "actually", "sorry", "listen", "shush", "pause"}
GO_ON = re.compile(r"(?:(?:no|hey|wait|hold on|hang on|hold up|sorry|excuse me|actually|listen|maximus|just|okay|one|a|"
                   r"sec|second|minute|moment)(?: |$))+")
# Answers to "Can I ...?". Both in one breath, or anything else, is not a yes.
_YES = (r"yes|yeah(?: (?:i|who|her|you) do it)?|yep|yup|yah?|yaha|yahoo|sure|okay|ok|go ahead|go for it|do it|do that|allow(?: it| that)?|(?:that's |it's |that is )?(?:fine|okay|ok|good)|"
        r"of course|approved?|i approve|you can|you may|please do|absolutely|definitely|alright|all right|sounds good")
_NO = (r"no|nope|nah|nai|nigh|nye|not|no way|don't(?: he| it)|don't|do not|don't do (?:it|that)|do not do (?:it|that)|not now|cancel(?: it| that)?|never ?mind|deny|denied|"
       r"don't allow(?: it| that)?|absolutely not|definitely not|of course not|you can't|you may not|not okay|not ok|not that")
_ASIDE = r"please|sir|thanks|thank you|bro|man|dude|buddy|maximus|um|uh|oh|well|just|hey|for sure|this time"
YES = re.compile(rf"(?:(?:{_ASIDE}) )*(?:{_YES})(?: (?:{_YES}|{_ASIDE}))*")
NO = re.compile(rf"(?:(?:{_ASIDE}) )*(?:{_NO})(?: (?:{_NO}|{_ASIDE}))*")
ALWAYS = re.compile(rf"(?:(?:{_YES}|{_ASIDE}) )*(?:(?:you can |you may )?(?:always|all ways)(?: (?:allow|do|run|open|say yes|yes)(?: to)?)?(?: (?:it|that|this|these|those|them))?(?: (?:one|ones|command|app|program|website|site|thing|kind|button))?(?: from now on)?|allow (?:(?:it|that|this) )?always|(?:and )?don't ask (?:me )?(?:again|anymore)|"
                    rf"(?:and )?stop asking(?: me)?|(?:every|all the) time)(?: (?:{_YES}|{_ASIDE}))*")
NUMBERS = ("first|one", "second|two", "third|three", "fourth|four")
FILLER = {"", "um", "uh", "hm", "hmm", "mm", "mhm", "mm hmm", "ah", "er", "oh"}
UNFINISHED = {"and", "the", "a", "an", "my", "your", "of", "with", "for", "or", "but", "because", "then", "if", "to", "from",
              "into", "um", "uh"}

RATE = 16000
SETTLE = 0.35     # this much quiet and he looks at what was said so far
HUSHED = 0.6      # "Maximus, stop" on its own, and not the start of "Maximus, stop the music"
PAUSE = 0.9       # a silence this long means you've finished
THINKING = 2.0    # unless you stopped at "and the..."
WAIT = 8.0        # how long he waits for you to start talking
PEEK = 1.3        # long enough to hear his name, so he can look up while you're still talking
LONGEST = 30.0    # nobody's question is longer than this; a television's is
NOISY = 1.0       # sound that goes on without a break: this often he checks whether there are still new words in it
AMID = 3.0        # and this often whether somebody said his name in the middle of it
KEEP = 15.0       # while waiting for his name, only the last bit matters
LOOK = 2.0        # how often he checks which microphone is the main one
FOLLOW_UP = 6.0   # how long he keeps an ear open after answering, in case there's more
ANSWER = 12.0     # how long he waits for your yes or no
FOLLOW_UPS = 6    # times in a row he may listen without having heard his name
FAINTEST = 20.0   # below this it's an empty room, however quiet that room is


def tidy(text: str) -> str:
    return re.sub(r" +", " ", re.sub(r"[^a-z' ]", " ", text.lower().replace("\u2019", "'"))).strip()


def called(text: str) -> str | None:
    """What was said to him after his name, or None if this wasn't meant for him."""
    found = CALLED.search(text)
    if found:
        rest = text[found.end():]
        return called(rest) or "" if CALLED.match(rest) else rest.strip()      # "Maximus... Maximus?" is only his name
    found = CALLED_LAST.search(text)
    return re.split(r"(?<=[.!?]) ", text[:found.start()])[-1].strip() if found else None


def verdict(text: str) -> str:
    """"yes", "no" or "always" if that's clearly what was said, and otherwise ""."""
    words = tidy(text)
    if ALWAYS.fullmatch(words):
        return "always"
    yes, no = YES.fullmatch(words), NO.fullmatch(words)
    return "" if bool(yes) == bool(no) else "yes" if yes else "no"


def choice(said: str, options: list[str], several: bool = False) -> str:
    """Which of the options that was. Your own words, if it was none of them."""
    words, plain = tidy(said), [tidy(o) for o in options]
    for n, number in enumerate(NUMBERS[:len(options)]):
        if re.fullmatch(rf"(?:the |option |number |um |uh )*(?:{number}|{n + 1})(?: one| option)?(?: please)?", words):
            return options[n]
    if len(options) > 1 and re.fullmatch(r"(?:the )?last(?: one)?(?: please)?", words):
        return options[-1]
    inside = [o for o, p in zip(options, plain) if p and re.search(rf"\b{re.escape(p)}\b", words)]
    if inside and (several or len(inside) == 1):
        return ", ".join(inside)
    answer = verdict(said)
    same = [o for o, p in zip(options, plain) if answer and p.split()[:1] == ["yes" if answer == "always" else answer]]
    if len(same) == 1:
        return same[0]
    near = sorted(((difflib.SequenceMatcher(None, p, words, False).ratio(), o) for o, p in zip(options, plain)), reverse=True)
    return near[0][1] if near and near[0][0] > 0.75 else said


def alike(part: str, whole: str) -> float:
    """How much a few words sound like any stretch of a longer text, from 0 to 1."""
    words, n, best = whole.split(), max(1, len(part.split())), 0.0
    for i in range(max(1, len(words) - n + 1)):
        best = max(best, difflib.SequenceMatcher(None, part, " ".join(words[i:i + n]), False).ratio())
    return best


def new_words(text: str, saying: str, least: int = 2) -> list[str]:
    """The stretches of what he heard that aren't his own voice coming back from the speakers."""
    said, heard = tidy(saying).split(), [w for w in text.split() if tidy(w)]
    spare, runs = set(range(len(heard))), []
    for block in difflib.SequenceMatcher(None, said, [tidy(w) for w in heard], False).get_matching_blocks():
        if block.size >= least or block.size == len(heard):
            spare -= set(range(block.b, block.b + block.size))
    for i in sorted(spare):
        if runs and i - 1 in spare:
            runs[-1].append(heard[i])
        else:
            runs.append([heard[i]])
    return [run for run in map(" ".join, runs) if (set(tidy(run).split()) & CUTS_IN) - set(said)
            or alike(tidy(run), " ".join(said)) < (0.6 if len(run) > 9 else 0.75)]


def cuts_in(text: str, saying: str) -> int:
    """Is that somebody talking over him, and not just "yeah" or his own echo? 2 means there's no doubt about it."""
    sure = 0
    for run in new_words(text, saying) if saying else []:
        words = tidy(run).split()
        if set(words) <= ALONG:
            continue
        sure = max(sure, 2 if (set(words) & CUTS_IN) - set(tidy(saying).split()) else 1 if len(words) >= 3 else 0)
    return sure


def request(text: str) -> str:
    text = re.sub(r"(^|\bthen )(\w+)", lambda m: m[1] + (ASKED.get(m[2].lower()) or m[2]), text.strip(" ,.;:-"))
    return text[:1].upper() + text[1:]


def app_names() -> list[str]:
    """What's in the Start menu, so "open Spotify" is heard as Spotify."""
    try:
        done = subprocess.run(["powershell", "-NoProfile", "-Command", "(Get-StartApps).Name"], capture_output=True,
                              text=True, encoding="utf-8", errors="ignore", timeout=15, creationflags=pc.NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return []
    names = {re.sub(r"\s+", " ", re.sub(r"[^A-Za-z0-9' ]", " ", n)).strip() for n in done.stdout.splitlines()}
    return sorted(n for n in names if 2 <= len(n) <= 32 and not re.search(r"uninstall|readme|manual|website", n, re.I))[:250]


class Utterance:
    """One stretch of talking, from the first sound to the silence after it."""

    def __init__(self, audio: list, began: float, own: bool, woken: bool):
        self.audio, self.began, self.voice = audio, began, began
        self.own = own                    # it began while he was talking himself
        self.woken = woken                # it is meant for him
        self.named = False                # it has his name in it
        self.doubt = False                # it may be somebody talking over him, or his echo misheard
        self.cut = False                  # somebody talked over him with it
        self.hinted = False               # his name was heard in the first second of it
        self.asked = self.peeked = self.known = -1.0
        self.since = began                # when he started to listen to it, which can be long after the noise began
        self.over = False                 # that was all of it, however loud it still is
        self.late = False                 # his name came in the middle of a lot of noise
        self.words: str | None = None     # what he had made of it at the last check
        self.waited = False               # you stopped in the middle of a sentence, so he waited a bit longer
        self.text = ""


class Ears:
    """Turns sound into: woke, heard "...", unclear, quiet, hush, away or sleep."""

    def __init__(self, app: "App", source: Callable[[threading.Event], Iterable[bytes]] | None = None, inline: bool = False):
        self.app = app
        self.hearing = getattr(app, "hearing", None)
        self.source = source or pc.microphone
        self.inline = inline              # tests want every answer at once instead of from the other thread
        self.on = False
        self.error = ""
        self._silent = 0                  # how many times in a row the microphone sent nothing
        self.mic = ("", "")               # the main microphone in Windows: its id and its name
        self.woke_at = 0.0
        self.mode = "waiting"             # waiting (for his name) | listening (to you)
        self.now = 0.0                    # seconds of sound so far, which is the only clock used in here
        self._fed = 0.0                   # when the last sound came in, by the real clock
        self.level = 0
        self._floor = 0.0                 # how loud this room is when nobody talks
        self._before: deque = deque(maxlen=10)
        self._loud = 0
        self._u: Utterance | None = None
        self._patience = 0.0              # when he gives up if you say nothing
        self._speaking = -1.0             # he is talking until this moment, so ignore his own voice
        self._echo = False                # his voice comes back through the microphone, so he isn't on headphones
        self._saying = ""                 # what he is saying, to know his own voice when it comes back
        self._asked_again = False
        self._soft = False                # listening without having been asked to, so not everything is for him
        self._follow = 0
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._jobs: SimpleQueue = SimpleQueue()
        self._threads: list[threading.Thread] = []
        self.apps: list[str] | None = None

    # -- switching on and off ----------------------------------------------------------
    def available(self) -> bool:
        return pc.WINDOWS and self.hearing is not None and self.hearing.available()

    def state(self) -> dict:
        return {"available": self.available(), "on": self.on, "error": self.error, "level": self.level if self.on else 0,
                "mic": self.mic[1], "mode": self.mode, "woke_at": self.woke_at}

    def start(self) -> None:
        if self.on or not self.available():
            return
        self.on, self.error, self._stop, self._jobs = True, "", threading.Event(), SimpleQueue()
        self._threads = [threading.Thread(target=self._run, args=(self._stop,), name="ears", daemon=True),
                         threading.Thread(target=self._work, args=(self._jobs,), name="words", daemon=True)]
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self.on = False
        self._stop.set()
        self._jobs.put(None)
        self._quiet("")
        for t in self._threads:
            if t is not threading.current_thread():
                t.join(4)
        self._threads = []

    def _tell(self, state: str, **data: Any) -> None:
        self.app.bus.publish_threadsafe("ears", state=state, **data)

    # -- the microphone ------------------------------------------------------------------
    def _run(self, stop: threading.Event) -> None:
        if self.apps is None:
            self.apps = app_names()
        while not stop.is_set():
            began, self.mic = time.monotonic(), pc.main_mic()
            try:
                self._session(stop)
                if time.monotonic() - began < 2 and self._same_mic():
                    stop.wait(2)          # the microphone gave up straight away, so don't rush back to it
            except Exception as exc:
                print("Listening stopped:", str(exc)[:200])
                self._silent = self._silent + 1 if isinstance(exc, pc.Silent) else 0
                if self._silent == 1 and self.mic[0]:
                    continue              # usually opening it again is all it takes
                self.error = ("I can't find a microphone. Plug one in and I'll try again."
                              if not self.mic[0] else
                              f"{self.mic[1] or 'Your microphone'} isn't sending me any sound. If it's a wireless headset, it may have jumped "
                              "to your phone or Mac: connect it to this PC again. Or pick another microphone in Windows under Settings, "
                              "System, Sound, Input."
                              if self._silent else
                              "Windows wouldn't let me listen. Check that the microphone is allowed under Settings, "
                              "Privacy & security, Microphone.")
                self._tell("status")
                if self.mode == "listening":
                    self._quiet("quiet")  # you may have been cut off, and nobody can answer him now
                end = time.monotonic() + (4 if self._silent else 15)
                while time.monotonic() < end and self._same_mic() and not stop.wait(LOOK):
                    pass

    def _same_mic(self) -> bool:
        """He always uses the main microphone, so a change in Windows' sound settings means moving over to it."""
        return pc.main_mic()[0] == self.mic[0]

    def _session(self, stop: threading.Event) -> None:
        looked, first = time.monotonic(), True
        with self._lock:                  # a new microphone, so forget the old one's room and half a sentence
            self._u, self._floor, self._loud = None, 0.0, 0
            self._before.clear()
        with closing(self.source(stop)) as blocks:
            for block in blocks:
                if stop.is_set():
                    return
                if first:
                    first, self.error, self._silent = False, "", 0
                    self._tell("status")
                self.feed(block)
                if time.monotonic() - looked > LOOK:
                    looked = time.monotonic()
                    if not self._same_mic():
                        return

    # -- who is talking, and until when ----------------------------------------------------
    def _is_loud(self, sound: Any) -> bool:
        """Compares with the quietest this room has been lately, and leaves out hums and rumbles."""
        import numpy as np
        self.level = max(0, min(100, int(2 * (20 * np.log10(max(1.0, float(np.sqrt(np.mean(sound * sound)))) / 32768) + 60))))
        crisp = sound[1:] - 0.95 * sound[:-1]
        now = float(np.sqrt(np.mean(crisp * crisp)))
        if not self._floor:
            self._floor = max(now, 1.0)
        self._floor = max(1.0, self._floor + (now - self._floor) * 0.3 if now < self._floor else self._floor * 1.0025)
        return now > max(FAINTEST, self._floor * (1.5 if self._u else 2.0))

    def feed(self, block: bytes) -> None:
        import numpy as np
        sound = np.frombuffer(block, "<i2").astype(np.float32)
        with self._lock:
            self.now += len(sound) / RATE
            self._fed = time.monotonic()
            loud, u = self._is_loud(sound), self._u
            if u is None:
                self._before.append(sound)
                self._loud = self._loud + 1 if loud else 0
                if self.mode == "listening" and self.now > self._patience:
                    self._quiet("quiet")  # also when it's noisy, or he would go on listening to a game for ever
                if self._loud >= 2:
                    self._u = Utterance(list(self._before), self.now, self.now < self._speaking, self.mode == "listening")
                    self._before.clear()
                    self.hearing.warm()
                return
            if u.own and self.now > self._speaking + NOISY:
                self._u = u = Utterance(u.audio[-17:], self.now, False, self.mode == "listening")   # he is done, the noise isn't
            if not u.over:
                u.audio.append(sound)
                if loud:
                    u.voice = self.now
                if u.woken and self.now - u.since > LONGEST:
                    u.over, u.voice = True, min(u.voice, self.now - THINKING)
                elif not u.woken and len(u.audio) * len(sound) > KEEP * RATE:
                    u.audio = u.audio[-int(KEEP * RATE / len(sound)):]
            gap, length = self.now - u.voice, self.now - u.began
            if gap >= SETTLE:
                if u.asked < u.voice:
                    self._ask(u)
                if self._u is u and u.known >= u.voice and gap >= self._enough(u):
                    self._done(u)
            elif u.own and self.now - max(u.peeked, u.began) > 0.8:
                self._ask(u, peek=True)   # you can talk over him in the middle of a long answer
            elif not u.woken and (u.peeked < 0 and length > PEEK or u.peeked > 0 and self.now - u.peeked > AMID):
                self._ask(u, peek=True)
            elif u.woken and self.now - max(u.peeked, u.asked, u.since) > NOISY:
                self._ask(u, peek=True)   # a game or music never goes quiet, so he goes by the words instead

    def _enough(self, u: Utterance) -> float:
        words = tidy(u.text)
        if u.own or HUSH.fullmatch(words) or AWAY.fullmatch(words):
            return HUSHED
        return THINKING if words.split(" ")[-1] in UNFINISHED or u.text.endswith(",") else PAUSE

    # -- from sound to words ----------------------------------------------------------------
    def _ask(self, u: Utterance, peek: bool = False) -> None:
        import numpy as np
        audio = u.audio[-70:] if peek and u.own else u.audio[-100:] if peek and not u.woken else u.audio
        if peek:
            u.peeked = self.now
        else:
            u.asked = u.voice
        job = (u, np.concatenate(audio) / 32768, u.voice, peek)
        if self.inline:
            self._answer(job)
        else:
            self._jobs.put(job)

    def _work(self, jobs: SimpleQueue) -> None:
        while (job := jobs.get()) is not None:
            while not jobs.empty():       # he fell behind, and the newest has everything the older ones had
                if (job := jobs.get()) is None:
                    return
            if self._u is job[0]:
                self._answer(job)
                del job                   # a recording is big, so don't hold on to it until the next one

    def _answer(self, job: tuple) -> None:
        u, audio, voice, peek = job
        try:
            text = self.hearing.text(audio)
            if self._asking() and not peek and (len(audio) < 2 * RATE or u.over) and len(text.split()) < 4 and (
                    u.woken or u.own or verdict(text)):
                text = self._sure_of(text, audio)
            if not (u.own or u.woken or u.hinted) and called(text) is None and SOUNDS_LIKE.match(text) \
                    and len(audio) < 8 * RATE:
                text = self._listen_closer(audio) or text
        except Exception as exc:
            text = ""
            print("Hearing failed:", str(exc)[:200])
        with self._lock:
            if self._u is u:
                self._got(u, text, voice, peek)

    def _sure_of(self, text: str, audio: Any) -> str:
        """One short word is hard to hear, and a wrong yes could delete something. So he listens again in three more
        ways: a yes needs three out of four and nothing that sounds like a no."""
        import numpy as np
        if verdict(text) == "no":
            return text
        more, texts = np.random.default_rng(1).normal(0, 0.0015, RATE * 3 // 4).astype(np.float32), [text]
        for speed, room in ((1, more), (0.85, more), (1.12, more[:RATE // 4])):
            again = np.interp(np.arange(0, len(audio), speed), np.arange(len(audio)), audio).astype(np.float32)
            texts.append(self.hearing.text(np.concatenate([room, again, room])))
        yes, no = [t for t in texts if verdict(t) in ("yes", "always")], [t for t in texts if verdict(t) == "no"]
        if len(yes) >= 3 and not no:
            return yes[0]
        if no and not yes:
            return no[0]
        return "" if verdict(text) else text

    def _listen_closer(self, audio: Any) -> str:
        import numpy as np
        for speed in (0.9, 1.12):
            text = self.hearing.text(np.interp(np.arange(0, len(audio), speed), np.arange(len(audio)), audio))
            if called(text) is not None:
                return text
        return ""

    def _got(self, u: Utterance, text: str, voice: float, peek: bool) -> None:
        rest = called(text)
        if u.own:
            text = re.sub(rf"\b({FIRM})(?:'s| is) (?=stop|quiet|shush)", r"\1, ", text, flags=re.I)   # "Maximus, stop" often sounds like it
            end = re.search(rf"\b(?:{FIRM})\b[,.!]* ([a-z ]+)[.!]*$", text, re.I)
            words = tidy(end[1]) if end else "stop listening" if MUTE_LAST.search(text) else ""
            self._note_echo(text)
            answered = not peek and self._asking() and verdict(text) and not set(tidy(text).split()) <= set(tidy(self._saying).split())
            sure = cuts_in(text, self._saying)
            if HUSH.fullmatch(words) or AWAY.fullmatch(words):
                self._u, self._speaking = None, -1.0
                self._tell("hush")
                if AWAY.fullmatch(words):
                    self._away()
            elif answered:                # a yes before he has finished asking
                u.own, u.woken, u.known, u.text, u.since, self._speaking = False, True, voice, text, self.now, -1.0
                self._listen(more=False)
                return
            elif sure == 2 or sure and (u.doubt or not self._echo):
                u.own, u.woken, u.cut, u.asked, u.known, u.since, self._speaking = False, True, True, -1.0, -1.0, self.now, -1.0
                self._listen(more=False)  # he stops talking and hears you out
            elif not peek:
                u.known = voice
            u.doubt = bool(sure)
            return
        if peek and u.woken:
            now, before = tidy(rest if rest is not None else "" if u.late else text), u.words
            u.words = now
            if before is None or len(now.split()) > len(before.split()) or alike(now, before) < 0.8:
                return                    # still talking
            if now.split(" ")[-1] in UNFINISHED and now and not u.waited:
                u.waited = True           # "open the..." gets one more round
                return
            u.over, u.voice, u.asked = True, voice - THINKING, voice      # nothing but noise since the last check
            if self._asking():
                u.asked = -1.0            # that may be a yes, so he listens to it once more and properly
                return
            peek = False
        if u.cut and not peek:
            fresh, name = new_words(text, self._saying, 3), re.search(rf"\b(?:{FIRM})\b[,.!?]+ *", text, re.I)
            if name:
                text = "Maximus, " + text[name.end():]
            elif (self._echo or new_words(text, self._saying) != [text]) and \
                    (not fresh or alike(tidy(" ".join(fresh)), tidy(self._saying)) > 0.5):
                text = "Hold on"          # both voices at once make a mess, so he waits for you to say it again
            elif fresh and fresh[0] in text:
                text = text[text.find(fresh[0]):]
            rest = called(text)
        if peek:
            late = self.now - u.began > 2 * PEEK
            u.hinted = u.hinted or rest is not None and not late
            if rest and not self._calls_it_off(request(rest)):
                u.late, u.audio, u.words = late, u.audio[-120:] if late else u.audio, tidy(rest)
                self._wake(u, more=False)
            return
        if u.late and rest is None:
            self._quiet("quiet")          # his name got lost again, so this could be anybody talking
            return
        if rest is not None and tidy(rest) in FILLER and self._asking() and verdict(text):
            rest = text                   # "Yes, Maximus" answers him, it doesn't just call him
        if rest is None and u.hinted:     # he did hear it at first, so the first word is his name written strangely
            rest = re.sub(rf"^{LEAD}[\w']+\b[,.!?]* *", "", text, flags=re.I)
        if rest is not None:
            u.named, text = True, rest
        u.known, u.text = voice, request(text)
        if u.woken:
            return                        # it is finished once the silence has lasted long enough
        if rest is None:
            if u.voice == voice:
                self._u = None            # not for him, so it is gone
            return
        if not self._calls_it_off(u.text):
            self._wake(u, more=tidy(rest) in FILLER)
            if tidy(rest) in FILLER and u.voice == voice:
                self._u = None            # only his name: the question is still to come

    def _note_echo(self, text: str) -> None:
        said, heard = tidy(self._saying).split(), tidy(text).split()
        if len(heard) >= 3 and sum(b.size for b in difflib.SequenceMatcher(None, said, heard, False).get_matching_blocks()
                                   if b.size >= 3) >= len(heard) / 2:
            self._echo = True

    @staticmethod
    def _calls_it_off(text: str) -> bool:
        words = tidy(text)
        return any(p.fullmatch(words) for p in (HUSH, CANCEL, SLEEP, AWAY))

    # -- making sense of it ----------------------------------------------------------------
    def _wake(self, u: Utterance, more: bool) -> None:
        u.woken, u.since, self.woke_at, self._follow = True, self.now, time.time(), 0
        self._listen(more)

    def _listen(self, more: bool, soft: bool = False) -> None:
        self.mode, self._asked_again, self._soft = "listening", False, soft
        self._patience = self.now + (FOLLOW_UP if soft else WAIT)
        self._tell("woke", more=more, soft=soft)

    def _done(self, u: Utterance) -> None:
        self._u, words = None, tidy(u.text)
        if u.own:
            self._patience = max(self._patience, self.now + WAIT / 2)
        elif u.cut and GO_ON.fullmatch(words):
            self._listen(more=True)       # "wait, hold on": he waits for the rest
        elif self._asking() and verdict(u.text):
            self._quiet("")
            self._tell("heard", text=u.text, also=[], cut=False)
        elif HUSH.fullmatch(words) or CANCEL.fullmatch(words):
            self._quiet("hush" if u.named or u.cut else "quiet")
        elif self._soft and not u.named and set(words.split()) <= ALONG:
            self._quiet("quiet")          # "okay, cool" after his answer isn't a new question
        elif AWAY.fullmatch(words):
            self._away()
        elif SLEEP.fullmatch(words):
            self._follow = FOLLOW_UPS
            self._quiet("sleep")
        elif words in FILLER and not re.search(r"\w", u.text):
            if not u.named and u.voice - u.began > 0.7 and not self._asked_again:
                self._asked_again, self._patience = True, self.now + WAIT
                self._tell("unclear")     # that was somebody talking, but not a word of it came through
        elif words not in FILLER or re.search(r"\d", u.text):
            self._quiet("")
            text, also = self._known_app(u.text)
            self._tell("heard", text=text, also=also, cut=u.cut)

    def _known_app(self, text: str) -> tuple[str, list[str]]:
        """Speech has no idea that "voice mod" is a program called Voicemod."""
        found = re.fullmatch(r"((?:can you |could you |please )*(?:open|launch|start|close)(?: up)? )([\w' .-]{2,32}?)[.?!]?", text, re.I)
        if not found or not self.apps:
            return text, []
        plain = {re.sub(r"\W", "", a.lower()): a for a in self.apps}
        near = difflib.get_close_matches(re.sub(r"\W", "", found[2].lower()), plain, 1, 0.75)
        if not near:
            return text, []
        right = found[1] + plain[near[0]]
        return (right, []) if near[0] == re.sub(r"\W", "", found[2].lower()) else (text, [right])

    def _asking(self) -> bool:
        """Is he waiting for a yes or no, or for the answer to a question?"""
        return bool(getattr(getattr(self.app, "brain", None), "asks", None))

    def listen(self, soft: bool = False, ask: bool = False) -> bool:
        """Listen without his name first. He uses it after asking you something, and softly after any answer."""
        with self._lock:
            if not self.on or self.mode == "listening" or self._follow >= FOLLOW_UPS:
                return False
            self._follow += not ask
            self._listen(True, soft or ask)
            self._soft, self._patience = soft, self.now + (ANSWER if ask else FOLLOW_UP if soft else WAIT)
            if self._u and not self._u.own:
                self._u.woken, self._u.since = True, self.now      # you were quicker than he was
            return True

    def conversation(self) -> bool:
        """Is one of you talking right now? Then the coach keeps his tips to himself."""
        return self.on and time.monotonic() - self._fed < 2 and (      # no sound at all: his clock stands still
            self.now < self._speaking or self.mode == "listening" and (not self._soft or self._u is not None))

    def speaking(self, on: bool, words: str = "") -> None:
        """He is about to talk, or has just finished. The limit covers a window that never says it finished."""
        with self._lock:
            self._saying = words or self._saying
            self._echo = self._echo and not on
            self._speaking = self.now + (120 if on else 0.35)

    def _away(self) -> None:
        """You told him to stop listening, so nothing but his name gets his attention now."""
        self._follow = FOLLOW_UPS
        self._quiet("away")

    def _quiet(self, state: str) -> None:
        with self._lock:
            self.mode, self._u = "waiting", None
            if state:
                self._tell(state)
