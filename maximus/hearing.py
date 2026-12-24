"""Turns what you say into words, on this computer, with NVIDIA's Parakeet model. No sound is sent anywhere.

It needs a bit under a gigabyte while loaded, so it loads when somebody starts talking and leaves memory again once the
room has been quiet for ten minutes.
"""

from __future__ import annotations

import gc
import importlib.util
import os
import threading
from pathlib import Path
from typing import Any

from .store import ROOT

FOLDER = Path(os.environ.get("MAXIMUS_HEARING") or ROOT / "hearing")
FILES = ["config.json", "vocab.txt", "nemo128.onnx", "decoder_joint-model.int8.onnx", "encoder-model.int8.onnx"]
RATE = 16000
THREADS = 6
IDLE = 600                                # seconds without anybody talking


class Hearing:
    def __init__(self) -> None:
        self._engine: Any = None
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    @staticmethod
    def available() -> bool:
        return all((FOLDER / name).is_file() for name in FILES) and importlib.util.find_spec("onnx_asr") is not None

    def warm(self) -> None:
        """Get ready in the background, because someone just started talking."""
        if self._engine is None and not self._lock.locked():
            threading.Thread(target=self.text, args=(None,), name="hearing", daemon=True).start()

    def text(self, sound: Any) -> str:
        """The words in this sound: 16 kHz, one channel, numbers between -1 and 1."""
        import numpy as np
        with self._lock:
            engine = self._load()
            if sound is None or not len(sound):
                return ""
            quiet = np.zeros(RATE // 4, np.float32)
            sound = np.asarray(sound, np.float32)
            sound = sound / max(float(np.abs(sound).max()), 0.01) * 0.6
            return " ".join(engine.recognize(np.concatenate([quiet, sound, quiet]), sample_rate=RATE).split())

    def _load(self) -> Any:
        if self._engine is None:
            import onnx_asr
            import onnxruntime as rt
            options = rt.SessionOptions()
            options.intra_op_num_threads, options.inter_op_num_threads = THREADS, 1
            options.add_session_config_entry("session.intra_op.allow_spinning", "0")
            self._engine = onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v2", FOLDER, quantization="int8",
                                               sess_options=options, providers=["CPUExecutionProvider"])
        if self._timer:
            self._timer.cancel()
        self._timer = threading.Timer(IDLE, self.rest)
        self._timer.daemon = True
        self._timer.start()
        return self._engine

    def rest(self) -> None:
        with self._lock:
            if self._timer:
                self._timer.cancel()
            self._engine = self._timer = None
        gc.collect()
