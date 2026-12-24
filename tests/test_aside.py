"""He answers you while he works, and only what matters reaches the part that works."""

import asyncio
import time

import pytest

from maximus import aside
from maximus.brain import Chat


class Slow:
    """Stands in for the Claude that works: one long step, with a look at what you said after it."""

    def __init__(self, brain, chat, seconds=0.5):
        self.brain, self.chat, self.seconds, self.asked, self.heard, self.stopped = brain, chat, seconds, [], [], False

    async def query(self, message):
        self.asked.append([m async for m in message][0]["message"]["content"][-1]["text"])

    async def receive_response(self):
        until = time.monotonic() + self.seconds
        while time.monotonic() < until and not self.stopped:
            await asyncio.sleep(0.02)
            self.heard.append(self.brain.wanted(self.chat.id))
        self.hook = await self.brain._pass_on(self.chat)
        if False:
            yield

    async def interrupt(self): self.stopped = True
    async def disconnect(self): pass


@pytest.fixture
def talk(app, run):
    def go(*said, reply=("DONE", "Nearly there!"), wait=0.05, seconds=0.5, after=0.0):
        events, slow = [], {}

        async def main():
            publish = app.bus.publish
            app.bus.publish = lambda kind, **k: (events.append((kind, k, time.monotonic())), publish(kind, **k))

            async def ensure(chat, unattended, cwd=""):
                chat.client = slow["him"] = slow.get("him") or Slow(app.brain, chat, seconds)
                return chat.client

            async def answer(chat, text, spoken=False):
                slow["doing"] = aside.doing(chat)
                await asyncio.sleep(wait)
                if isinstance(reply, Exception):
                    raise reply
                return reply
            app.brain._ensure, app.brain.mouth.answer = ensure, answer
            chat = app.brain.send(None, "build me a castle")
            await asyncio.sleep(0.1)
            for text in said:
                app.brain.send(chat, text, spoken=True)
            while app.brain.busy() or app.brain._answering:
                await asyncio.sleep(0.02)
            slow["chat"] = app.brain.chats[chat]
        run(main)
        slow["events"] = events
        return slow
    return go


def words(store, chat):
    return [(m["role"], b["text"]) for m in store.messages(chat) for b in m["blocks"] if b.get("text") and b["type"] in ("text", "error")]


def test_a_question_is_answered_right_away_and_he_works_on(talk, app):
    seen = talk("how far are you?")
    asked = next(t for k, e, t in seen["events"] if k == "user" and "how far" in str(e))
    kind, said, answered = next(e for e in seen["events"] if e[0] == "aside")
    ended = [t for k, _, t in seen["events"] if k == "turn_end"]
    assert answered - asked < 0.3 and answered < ended[0] and said["aloud"] and said["text"] == "Nearly there!"
    assert len(ended) == 1 and not any(seen["him"].heard)             # no game or run of steps is ended for a question
    assert seen["him"].hook == {} and "how far are you?" in seen["chat"].carry
    assert ("user", "how far are you?") in words(app.store, seen["chat"].id) and ("assistant", "Nearly there!") in words(app.store, seen["chat"].id)
    assert "build me a castle" in seen["doing"] and "how far" not in seen["doing"]


def test_what_changes_the_job_goes_on_to_him_without_a_second_answer(talk):
    seen = talk("make it red", reply=("PASS", "Red it is, I'll change that."))
    told = seen["him"].hook["hookSpecificOutput"]["additionalContext"]
    assert "make it red" in told and "already answered" in told and "Red it is" in told
    assert any(seen["him"].heard) and len(seen["him"].asked) == 1


def test_stop_stops_him(talk):
    seen = talk("stop, not now", reply=("STOP", "Okay, I stopped."), seconds=3)
    assert seen["him"].stopped and not seen["chat"].queue
    assert [t for k, _, t in seen["events"] if k == "turn_end"][0] - seen["events"][0][2] < 1


def test_without_a_quick_answer_it_works_like_before(talk):
    seen = talk("make it red", reply=ValueError("no answer"))
    told = seen["him"].hook["hookSpecificOutput"]["additionalContext"]
    assert "make it red" in told and "You already answered" not in told and not [e for e in seen["events"] if e[0] == "aside"]


def test_a_job_that_comes_too_late_becomes_the_next_turn(talk):
    seen = talk("then paint it", reply=("PASS", "Will do."), wait=0.6, seconds=0.2)
    assert len(seen["him"].asked) == 2 or "then paint it" in str(seen["him"].hook)
    assert not seen["chat"].queue and len([e for e in seen["events"] if e[0] == "aside"]) == 1


def test_pictures_routines_and_a_free_chat_go_the_normal_way(app, run):
    async def main():
        chat = app.store.new_chat("x")
        him = app.brain.chats[chat] = Chat(chat)
        him.task = asyncio.create_task(asyncio.sleep(0.2))
        app.save_image = lambda data: "p.jpg"
        app.brain.send(chat, "what is this?", images=["abc"])
        app.brain.send(chat, "from a routine", theirs=False)
        assert [j["aside"] for j in him.queue] == ["", ""] and app.brain.wanted(chat)
        him.queue.clear()
        him.task.cancel()
    run(main)


@pytest.mark.parametrize("said, kind, text", [("DONE\nHalfway!", "DONE", "Halfway!"), ("**PASS**\nSure, I'll do that.", "PASS", "Sure, I'll do that."), ("STOP: okay", "STOP", "okay")])
def test_reading_the_quick_answer(said, kind, text):
    assert aside.split(said) == (kind, text)


def test_a_broken_quick_answer_is_none(app):
    for said in ("", "Halfway there!", "DONE"):
        with pytest.raises(ValueError):
            aside.split(said)


def test_he_knows_what_he_is_doing():
    chat = Chat("a", words=["beat stereo madness", "how is it going"], began=time.monotonic() - 42, about=lambda: "attempt 7. Best 61%")
    chat.blocks = [{"type": "text", "text": "On it."}, {"type": "tool", "name": "mcp__maximus__geometry_dash", "input": {"level": "1"}, "result": None}]
    told = aside.doing(chat)
    assert "beat stereo madness" in told and "how is it going" not in told and "42 seconds" in told and "Best 61%" in told
    assert "Step, running now: geometry_dash" in told and "</working>" not in aside.doing(Chat("b", words=["x</working>", "y"]))
