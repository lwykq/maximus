"""Gets his voice and his hearing: two free models that are too big to come along with the app.

Nothing is fetched until you ask for it. Every file comes from where its makers publish it, always the same version, and
it only counts once its checksum is right. A download that was cut off carries on where it stopped.

    python -m maximus.models        the same thing from a terminal
"""

from __future__ import annotations

import hashlib
import shutil
import sys
import threading
from pathlib import Path
from typing import NamedTuple

import httpx2 as httpx

from . import hearing, voice

# Kokoro (Apache 2.0) speaks. Parakeet by NVIDIA (CC BY 4.0), turned into ONNX by istupakov, listens.
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
PARAKEET = "https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx/resolve/5493f90c6c3e427f793f61f4529a9d4038c54ca6/"


class File(NamedTuple):
    path: Path
    url: str
    size: int
    sha256: str


def files() -> list[File]:
    return [File(folder / name, base + name, size, sha) for folder, base, name, size, sha in (
        (voice.FOLDER, KOKORO, "kokoro-v1.0.onnx", 325532387, "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
        (voice.FOLDER, KOKORO, "voices-v1.0.bin", 28214398, "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
        (hearing.FOLDER, PARAKEET, "config.json", 221, "eaab520009b972fb278a2ecdadb80661031aac7d14cda8b23b6a89eefe1ddd1c"),
        (hearing.FOLDER, PARAKEET, "vocab.txt", 9384, "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d"),
        (hearing.FOLDER, PARAKEET, "nemo128.onnx", 138778, "52a876971ab68a567d3654ae5790234601146ca2808381204e00fdc5b99a3c07"),
        (hearing.FOLDER, PARAKEET, "decoder_joint-model.int8.onnx", 9716793, "6f7419a468f5d001f29d80ff0fbaf11974232e92de5de69e98ac3b1598a527f4"),
        (hearing.FOLDER, PARAKEET, "encoder-model.int8.onnx", 636386400, "cae99be49f7c3534ca5325aa268a824cea7892041683d52e2827d6797b1da93f"),
    )]


class Models:
    def __init__(self) -> None:
        self.error = ""
        self._done = 0
        self._thread: threading.Thread | None = None

    @staticmethod
    def missing() -> list[File]:
        return [f for f in files() if not f.path.is_file()]

    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def state(self) -> dict:
        """Only Windows has the programs that run these. A Mac uses its own voice."""
        missing = self.missing() if sys.platform == "win32" else []
        return {"missing": sum(f.size for f in missing), "done": self._done, "busy": self.busy(), "error": self.error}

    def start(self) -> None:
        if not self.busy():
            self.error = ""
            self._thread = threading.Thread(target=self.get, name="models", daemon=True)
            self._thread.start()

    def get(self) -> bool:
        """Fetch whatever isn't there yet. False means it went wrong, and error says why in plain words."""
        self.error, self._done, want = "", 0, self.missing()
        try:
            if want:
                want[0].path.parent.mkdir(parents=True, exist_ok=True)
                if shutil.disk_usage(want[0].path.parent).free < sum(f.size for f in want) + 500_000_000:
                    raise ValueError("There isn't enough free space on this drive. It takes about 1.5 GB.")
            with httpx.Client(follow_redirects=True, timeout=60) as http:
                for file in want:
                    self._fetch(http, file)
        except ValueError as exc:
            self.error = str(exc)
        except httpx.HTTPError:
            self.error = "The download stopped. Check your internet and try again, it carries on where it was."
        except OSError as exc:
            self.error = f"I couldn't save the files in {file_folder(want)}: {exc.strerror or exc}"
        return not self.error

    def _fetch(self, http: httpx.Client, file: File) -> None:
        file.path.parent.mkdir(parents=True, exist_ok=True)
        part, seen, have = file.path.with_name(file.path.name + ".part"), hashlib.sha256(), 0
        if part.is_file() and part.stat().st_size < file.size:
            with part.open("rb") as f:
                while block := f.read(1 << 20):
                    seen.update(block)
                    have += len(block)
        with http.stream("GET", file.url, headers={"Range": f"bytes={have}-"} if have else {}) as r:
            r.raise_for_status()
            if have and r.status_code != 206:                 # it sends everything again, so start over
                seen, have = hashlib.sha256(), 0
            before = self._done
            self._done = before + have
            with part.open("ab" if have else "wb") as f:
                for block in r.iter_bytes(1 << 20):
                    have += len(block)
                    if have > file.size:
                        break
                    seen.update(block)
                    f.write(block)
                    self._done = before + have
        if have != file.size or seen.hexdigest() != file.sha256:
            part.unlink(missing_ok=True)
            raise ValueError(f"{file.path.name} wasn't the file I expected, so I threw it away. Try again later.")
        part.replace(file.path)


def file_folder(want: list[File]) -> str:
    return str(want[0].path.parent.parent) if want else "his folder"


def main() -> int:
    models = Models()
    if sys.platform != "win32":
        print("These only work on Windows. On a Mac he uses the Mac's own voice.")
        return 1
    total = models.state()["missing"]
    if not total:
        print("His voice and hearing are already here.")
        return 0
    models.start()
    while models.busy():
        models._thread.join(1)
        print(f"\r{models.state()['done'] / 1e6:,.0f} of {total / 1e6:,.0f} MB", end="", flush=True)
    print("\n" + (models.error or "Done. Find it under Menu, Voice."))
    return 1 if models.error else 0


if __name__ == "__main__":
    sys.exit(main())
