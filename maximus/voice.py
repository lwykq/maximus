"""His voice: one natural male voice, made on this computer by Kokoro. Nothing he says is sent anywhere.

The model takes about half a second to load and half a gigabyte while loaded, so it leaves memory again when he's quiet.
"""

from __future__ import annotations

import asyncio
import gc
import importlib.util
import io
import os
import re
import threading
import wave
from pathlib import Path
from typing import Any

from .store import ROOT

FOLDER = Path(os.environ.get("MAXIMUS_VOICE") or ROOT / "voice")
MODEL, STYLES = FOLDER / "kokoro-v1.0.onnx", FOLDER / "voices-v1.0.bin"
NAME, ACCENT = "bm_lewis", "en-gb"        # deep, calm and a little British, like a small emperor should be
THREADS = 4                               # quick enough to answer in about a second, and leaves the rest for your game
IDLE = 180
LONGEST = 1200


def pieces(text: str) -> list[str]:
    """Sentence by sentence, so he can start talking before the whole answer has been made."""
    out: list[str] = []
    for part in re.split(r"(?<=[.!?])\s+|\n+", text):
        if not re.search(r"\w", part):
            continue
        if len(out) > 1 and len(out[-1]) + len(part) < 220:
            out[-1] += " " + part
        else:
            out.append(part.strip())
    return out


class Voice:
    def __init__(self) -> None:
        self._engine: Any = None
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None
        self._kept: dict[str, bytes] = {}                    # short calls that have to come out the very moment they are needed

    @staticmethod
    def available() -> bool:
        return MODEL.is_file() and STYLES.is_file() and importlib.util.find_spec("kokoro_onnx") is not None

    async def wav(self, text: str) -> bytes:
        return self._kept.get(text.strip()) or await asyncio.to_thread(self._make, text.strip()[:LONGEST])

    async def keep(self, lines: tuple[str, ...]) -> None:
        """Make these ahead of time."""
        for line in lines:
            if self.available() and line not in self._kept:
                self._kept[line] = await asyncio.to_thread(self._make, line)

    def _load(self) -> Any:
        if self._engine is None:
            import onnxruntime as rt
            from kokoro_onnx import Kokoro
            options = rt.SessionOptions()
            options.intra_op_num_threads, options.inter_op_num_threads = THREADS, 1
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # don't burn power between words
            session = rt.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])
            self._engine = Kokoro.from_session(session, str(STYLES))
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(IDLE, self.rest)
        self._timer.daemon = True
        self._timer.start()
        return self._engine

    def _make(self, text: str) -> bytes:
        import numpy as np
        with self._lock:
            engine = self._load()
            if not text:                  # only getting ready, because someone just said his name
                return b""
            sound, rate = engine.create(text, NAME, speed=1.0, lang=ACCENT)
        sound = np.concatenate([sound / max(float(np.abs(sound).max(initial=0)), 0.05) * 0.85, np.zeros(rate // 8)])
        out = io.BytesIO()
        with wave.open(out, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((sound * 32767).astype("<i2").tobytes())
        return out.getvalue()

    def rest(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._engine = self._timer = None
        gc.collect()
