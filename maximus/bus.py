"""A tiny event bus: anything in the app can publish, every open window hears it."""

from __future__ import annotations

import asyncio
from typing import Any


class Bus:
    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self._queues: set[asyncio.Queue] = set()
        self.last: dict[str, dict] = {}  # latest value of "sticky" events, replayed to new windows

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=5000)
        self._queues.add(q)
        for event in self.last.values():
            q.put_nowait(event)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._queues.discard(q)

    def publish(self, type_: str, sticky: bool = False, **data: Any) -> None:
        event = {"type": type_, **data}
        if sticky:
            self.last[type_] = event
        for q in list(self._queues):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:  # a stuck window must never stall the assistant
                self._queues.discard(q)

    def publish_threadsafe(self, type_: str, sticky: bool = False, **data: Any) -> None:
        if self.loop and not self.loop.is_closed():
            self.loop.call_soon_threadsafe(lambda: self.publish(type_, sticky, **data))
