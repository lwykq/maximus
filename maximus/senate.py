"""The Senate: three senators argue your question from different sides, then the Consul decides."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from claude_agent_sdk import ResultMessage, query
from claude_agent_sdk.types import StreamEvent

from .claude import friendly_error, give_up_on, quick

if TYPE_CHECKING:
    from .app import App

SENATORS = [
    ("cato", "Cato", "the sceptic", "You look for what could go wrong: hidden costs, weak evidence, wishful thinking. "
     "You are blunt but fair, and you admit it when an idea is good."),
    ("livia", "Livia", "the strategist", "You think several moves ahead: second-order effects, timing, what this makes "
     "possible or closes off."),
    ("gaius", "Gaius", "the doer", "You care about the simplest thing that works today: concrete steps, real effort, "
     "what an ordinary person would actually follow through on."),
]


class Senate:
    def __init__(self, app: "App"):
        self.app = app
        self.task: asyncio.Task | None = None

    def start(self, chat_id: str | None, question: str) -> str:
        if self.task and not self.task.done():
            raise ValueError("The Senate is already in session")
        store = self.app.store
        if not chat_id or not store.chat(chat_id):
            chat_id = store.new_chat("Senate: " + question.strip()[:50])
        blocks = [{"type": "text", "text": question}]
        store.add_message(chat_id, "user", blocks)
        self.app.bus.publish("user", chat=chat_id, blocks=blocks)
        self.task = asyncio.create_task(self._debate(chat_id, question))
        return chat_id

    def stop(self) -> None:
        if self.task:
            self.task.cancel()

    async def _speak(self, chat_id: str, who: str, system: str, prompt: str) -> str:
        words = ""
        model = self.app.store.get("model")
        model = "sonnet" if model == "grok" else model
        async for m in query(prompt=prompt, options=quick(model, system, effort="low" if who != "consul" else "medium",
                                                          verbatim_prompts=True, **self.app.budget())):
            give_up_on(m)
            if isinstance(m, StreamEvent):
                delta = m.event.get("delta") or {}
                if delta.get("type") == "text_delta":
                    words += delta["text"]
                    self.app.bus.publish("senate", chat=chat_id, who=who, text=words, done=False)
            elif isinstance(m, ResultMessage):
                self.app.spend(model, "senate", m)
                if m.is_error:
                    raise RuntimeError(m.result or m.subtype or "The Senate walked out")
        self.app.bus.publish("senate", chat=chat_id, who=who, text=words, done=True)
        return words

    async def _debate(self, chat_id: str, question: str) -> None:
        bus, error, speeches, verdict = self.app.bus, "", [], ""
        bus.publish("turn_start", chat=chat_id)
        bus.publish("senate_open", chat=chat_id)
        try:
            speeches = await asyncio.gather(*(self._speak(
                chat_id, key, f"You are {name}, {role}, a senator advising one person. {style} Take a clear position. "
                "Plain modern English, at most 90 words, no headings.", question) for key, name, role, style in SENATORS))
            record = "\n\n".join(f"{name} ({role}): {speech}" for (_, name, role, _), speech in zip(SENATORS, speeches))
            verdict = await self._speak(
                chat_id, "consul", "You are the Consul. Three senators have argued a question for one person. Weigh them, "
                "make the call, and say what to do next. Start with the decision in bold. Say which argument moved you and "
                "what would change your mind. Plain modern English, at most 130 words.",
                f"The question: {question}\n\n{record}")
            self.app.brain.carry(chat_id, f"In this chat the Senate just debated: {question}\n{record}\nVerdict: {verdict}")
        except asyncio.CancelledError:
            error = "The Senate was dismissed."
        except Exception as exc:
            error = friendly_error(str(exc))
        block = {"type": "senate", "speeches": {k[0]: s for k, s in zip(SENATORS, speeches)}, "verdict": verdict}
        blocks = ([block] if speeches else []) + ([{"type": "error", "text": error}] if error else [])
        self.app.store.add_message(chat_id, "assistant", blocks)
        bus.publish("turn_end", chat=chat_id, error=error, senate=True)
        bus.publish("changed", what="chats")
