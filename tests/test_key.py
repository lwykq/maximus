"""His own key, the money it costs, and nothing else. The real engine runs here, against a pretend Anthropic."""

import asyncio
import os
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parent / "e2e"))
from pretend import GOOD, Pretend  # noqa: E402

from maximus import claude  # noqa: E402
from maximus.__main__ import PORT  # noqa: E402
from maximus.server import create  # noqa: E402


@pytest.fixture
def anthropic(monkeypatch):
    server = Pretend()
    monkeypatch.setattr(claude, "API", server.url)
    # Things that are on many computers, and that he must never use.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-somebody-elses")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "a-login")
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "sk-ant-oat01-a-login")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9")
    yield server
    server.close()


def page(app):
    return TestClient(create(app), base_url=f"http://127.0.0.1:{PORT}")


def ask(app, text, chat=None):
    async def go():
        cid = app.brain.send(chat, text)
        await asyncio.wait_for(app.brain.chats[cid].task, 60)
        await app.brain.close()
        return cid
    return go


def test_first_start_without_a_key(app, run, anthropic):
    claude.use_key("")
    assert page(app).get("/api/state").json()["claude"] is False
    cid = run(ask(app, "hello"))
    last = app.store.messages(cid)[-1]["blocks"][-1]
    assert last == {"type": "error", "text": claude.NO_KEY} and not anthropic.seen


def test_a_key_is_checked_before_it_is_saved(app, anthropic):
    claude.use_key("")
    web = page(app)
    for bad, why in (("hello", "sk-ant-"), ("sk-ant-wrong", "doesn't work")):
        r = web.post("/api/keys/claude_key", json={"value": bad})
        assert r.status_code == 400 and why in r.json()["error"]
        assert not claude.has_key() and not app.vault.have()["claude_key"]
    r = web.post("/api/keys/claude_key", json={"value": f"  {GOOD}\n"})
    assert r.status_code == 200 and r.json()["claude_key"] and claude.has_key() and app.vault.get("claude_key") == GOOD
    assert GOOD not in web.get("/api/state").text and web.get("/api/state").json()["claude"] is True
    web.post("/api/keys/claude_key", json={"value": ""})
    assert not claude.has_key() and not app.vault.get("claude_key")


def test_no_internet_is_not_a_wrong_key(monkeypatch):
    monkeypatch.setattr(claude, "API", "http://127.0.0.1:9")
    with pytest.raises(ValueError, match="internet"):
        claude.check_key(GOOD)


def test_he_answers_with_your_key_and_counts_the_money(app, run, anthropic):
    claude.use_key(GOOD)
    cid = run(ask(app, "hello"))
    assert app.store.messages(cid)[-1]["blocks"] == [{"type": "text", "text": "Ave! Everything works."}]
    talked = [s for s in anthropic.seen if s["path"].startswith("/v1/messages")]
    assert talked and all(s["key"] == GOOD and not s["login"] for s in anthropic.seen)
    first = app.store.spent_today()
    assert 0 < first < 0.2
    run(ask(app, "and again", cid))                            # carries on in the same chat, with a new engine
    assert app.store.spent_today() == pytest.approx(2 * first, rel=0.05)
    assert app.bus.last["costs"]["today"] == pytest.approx(app.store.spent_today(), abs=1e-3)


def test_two_answers_from_one_engine_are_counted_once_each(app, run, anthropic):
    claude.use_key(GOOD)

    async def go():
        cid, spent = None, []
        for text in ("one", "two", "three"):
            cid = app.brain.send(cid, text)
            await asyncio.wait_for(app.brain.chats[cid].task, 60)
            spent.append(app.store.spent_today())
        await app.brain.close()
        return spent
    a, b, c = run(go)
    assert b - a == pytest.approx(a, rel=0.05) and c - b == pytest.approx(a, rel=0.05)


def tool(name, **data):
    return [{"type": "tool_use", "id": f"toolu_{name}", "name": name, "input": data}]


def test_he_has_his_tools_and_commands_really_run(app, run, anthropic, tmp_path):
    """With a key the engine leaves out some tools unless it is told to. And no command may ever see the key."""
    claude.use_key(GOOD)
    app.change_settings({"mode": "all"})
    shell, look = ("PowerShell", 'Write-Output "key:[$env:ANTHROPIC_API_KEY]"; 6 * 7') if sys.platform == "win32" else ("Bash", 'echo "key:[$ANTHROPIC_API_KEY]"; echo $((6 * 7))')

    def answer(body):
        back = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
        if not back:
            return tool(shell, command=look, description="Do a sum")
        if len(back) == 1:
            return tool("Write", file_path=str(tmp_path / "note.txt"), content="ave")
        return "Finished."
    anthropic.answer = answer
    cid = run(ask(app, "try your tools"))
    has = {t["name"] for s in anthropic.seen for t in s["body"].get("tools", [])}
    assert {shell, "Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch", "AskUserQuestion", "mcp__maximus__look_at_screen"} <= has
    first, second, last = app.store.messages(cid)[-1]["blocks"]
    assert not first["error"] and "42" in first["result"] and "key:[]" in first["result"], first["result"]
    assert not second["error"] and (tmp_path / "note.txt").read_text() == "ave" and last["text"] == "Finished."


def test_the_limit_for_today(app, run, anthropic):
    claude.use_key(GOOD)
    app.store.add_usage("sonnet", "chat", {}, 5)
    cid = run(ask(app, "hello"))
    assert app.store.messages(cid)[-1]["blocks"][-1]["text"] == claude.OVER and not anthropic.seen
    app.change_settings({"day_limit": 0})
    run(ask(app, "hello", cid))
    assert app.store.messages(cid)[-1]["blocks"][-1]["text"] == "Ave! Everything works."


def test_he_stops_in_the_middle_when_the_money_is_gone(app, run, anthropic):
    claude.use_key(GOOD)
    app.change_settings({"mode": "all"})
    app.store.add_usage("sonnet", "chat", {}, app.store.get("day_limit") - 0.02)
    anthropic.answer = lambda body: [{"type": "tool_use", "id": f"toolu_{len(anthropic.seen)}", "name": "Glob", "input": {"pattern": "*.nothing"}}]
    cid = run(ask(app, "never stop"))
    assert app.store.messages(cid)[-1]["blocks"][-1]["text"] == claude.OVER and len(anthropic.seen) < 20


@pytest.mark.parametrize("reply, says", [
    ((400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits."}}), "out of credit"),
    ((401, {"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}), "didn't accept your API key"),
])
def test_errors_say_what_to_do(app, run, anthropic, reply, says):
    claude.use_key(GOOD)
    anthropic.answer = lambda body: reply
    cid = run(ask(app, "hello"))
    assert says in app.store.messages(cid)[-1]["blocks"][-1]["text"]


def test_the_engine_never_sees_a_login(app):
    env = claude.options().env
    assert all(env[name] == "" for name in claude.NOT_THESE) and env["ANTHROPIC_API_KEY"].startswith("sk-ant-not-a-real")
    assert ".claude" not in env["CLAUDE_CONFIG_DIR"] and env["CLAUDE_CODE_SUBPROCESS_ENV_SCRUB"] == "1"
    assert claude.options().cli_path is None and claude.options().setting_sources == [] and "ANTHROPIC_BASE_URL" in env
    assert os.path.basename(env["CLAUDE_CONFIG_DIR"]) == "engine"
