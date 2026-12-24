import asyncio
import os
import tempfile

import pytest

os.environ["MAXIMUS_DATA"] = tempfile.mkdtemp(prefix="maximus-tests-")  # never touch real chats

from maximus import claude  # noqa: E402
from maximus.app import App  # noqa: E402
from maximus.store import Store  # noqa: E402


@pytest.fixture
def app(tmp_path):
    core = App(Store(tmp_path / "test.db"))
    core.images = tmp_path / "images"
    core.voice.available = lambda: False  # tests don't need half a gigabyte of voice

    async def ask_me(words, name, data, why, *rest):          # no second look by the real Claude in tests
        return why
    core.judge.look = ask_me
    core.change_settings({"workspace": str(tmp_path)})
    claude.use_key("sk-ant-not-a-real-key")                    # nothing in the tests ever sends it anywhere
    yield core
    claude.use_key("")


@pytest.fixture
def run(app):
    """Run a coroutine with the app's event bus attached to that loop."""
    def go(make):
        async def main():
            app.bus.loop = asyncio.get_running_loop()
            return await make()
        return asyncio.run(main())
    return go
