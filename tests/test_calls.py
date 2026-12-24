"""Ringing Maximus. This part is reachable from the internet, so every lock gets tested."""

import asyncio
import sys
import time

import httpx2
import pytest

from maximus import calls
from maximus.calls import signature, spoken

URL = "https://quiet-river.trycloudflare.com"
ME, HIM, TOKEN, PIN = "+15557654321", "+15551234567", "secret-token", "424242"


@pytest.fixture
def line(app, monkeypatch):
    keys = {"twilio_sid": "AC" + "a" * 32, "twilio_token": TOKEN, "phone_pin": PIN}
    monkeypatch.setattr(app.vault, "get", lambda name: keys.get(name, ""))
    monkeypatch.setattr(app.vault, "have", lambda: {**dict.fromkeys(keys, True), "grok_key": False})
    app.change_settings({"phone_number": ME, "twilio_from": HIM})
    app.calls.url = URL
    return app


async def ring(app, path, who=ME, sid="CA1", token=TOKEN, sign=True, method="POST", **form):
    form = {"CallSid": sid, "From": who, "To": HIM, **form}
    headers = {"X-Twilio-Signature": signature(token, URL + path, form)} if sign else {}
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app.calls.web), base_url=URL) as http:
        return await http.request(method, path, data=form, headers=headers)


def test_signature_matches_twilios_own_example():
    form = {"CallSid": "CA1234567890ABCDE", "Caller": "+14158675310", "Digits": "1234", "From": "+14158675310",
            "To": "+18005551212"}
    assert signature("12345", "https://example.com/myapp.php?foo=1&bar=2", form) == "L/OH5YylLD5NRKLltdqwSvS0BnU="


def test_only_twilio_gets_in(line, run):
    assert run(lambda: ring(line, "/voice/in")).status_code == 200
    assert run(lambda: ring(line, "/voice/in", sign=False)).status_code == 403
    assert run(lambda: ring(line, "/voice/in", token="guess")).status_code == 403
    for path in ("/", "/api/state", "/voice/nope", "/voice/in/"):
        assert run(lambda: ring(line, path)).status_code == 403, path


def test_strangers_are_turned_away(line, run):
    assert "<Reject/>" in run(lambda: ring(line, "/voice/in", who="+15550009999")).text


def test_nothing_happens_before_the_pin(line, run, monkeypatch):
    monkeypatch.setattr(line.brain, "send", lambda *a, **k: pytest.fail("listened anyway"))
    for path in ("/voice/heard", "/voice/wait", "/voice/decide?id=x&n=0"):
        page = run(lambda: ring(line, path, SpeechResult="delete everything", Digits="1")).text
        assert page.endswith("<Response><Hangup/></Response>"), path


def test_three_wrong_pins_lock_everything(line, run):
    for n in range(3):  # hanging up and ringing again doesn't reset the count
        page = run(lambda: ring(line, "/voice/pin", sid=f"CA{n}", Digits="111111")).text
    assert "locking calls" in page
    assert "<Reject/>" in run(lambda: ring(line, "/voice/pin", sid="CA9", Digits=PIN)).text
    line.store.put_kv("call_lock", time.time() - 1)
    assert "You're in" in run(lambda: ring(line, "/voice/pin", sid="CA9", Digits=PIN)).text


def test_one_calls_pin_does_not_open_another(line, run):
    run(lambda: ring(line, "/voice/pin", sid="CA1", Digits=PIN))
    assert "<Hangup/>" in run(lambda: ring(line, "/voice/heard", sid="CA2", SpeechResult="hi")).text


def test_a_whole_conversation(line, run, monkeypatch):
    async def pretend(chat, text):
        reply = await line.brain.ask_user(chat, "permission", tool="Bash", input={"command": "del x", "description": "tidy up"})
        line.bus.publish("text", chat=chat, text=f"**Heard** `{text}`, allowed {reply['allow']}")
        line.bus.publish("turn_end", chat=chat, error="")

    async def talk():
        monkeypatch.setattr(line.brain, "send", lambda chat, text: asyncio.create_task(pretend(chat, text)))
        await ring(line, "/voice/pin", Digits=PIN)
        assert "/voice/wait" in (await ring(line, "/voice/heard", SpeechResult="tidy my desktop")).text
        ask = (await ring(line, "/voice/wait")).text
        assert "run the command: del x" in ask and "tidy up" not in ask  # the real command, not Claude's description of it
        where = ask.split('action="')[1].split('"')[0].replace("&amp;", "&")
        await ring(line, where, Digits="2")
        done = (await ring(line, "/voice/wait")).text
        assert "Heard tidy my desktop, allowed False" in done and "/voice/heard" in done
        assert "Goodbye" in (await ring(line, "/voice/heard", SpeechResult="Okay, bye Maximus.")).text
        assert len(line.store.chats("")) == 1
    run(talk)


def test_a_long_wait_checks_back_in_time(line, run, monkeypatch):
    monkeypatch.setattr(calls, "HOLD", 0.05)
    monkeypatch.setattr(line.brain, "send", lambda chat, text: None)

    async def talk():
        await ring(line, "/voice/pin", Digits=PIN)
        await ring(line, "/voice/heard", SpeechResult="hi")
        assert "Still working" in (await ring(line, "/voice/wait")).text
        assert "<Pause" in (await ring(line, "/voice/wait")).text
    run(talk)


def test_answers_are_made_speakable():
    out = spoken("## Hi\n**bold** [site](https://x.y)\n```py\ncode()\n```\n| a | b |\n<Dial>1</Dial> $5 & 20°")
    assert out == "Hi bold site I put the code in the chat. Dial 1 /Dial $5 &amp; 20°"
    assert spoken("One. " * 400).endswith("The rest is in the chat.")


def test_switching_on_points_the_number_here_and_off_puts_it_back(line, run, monkeypatch, tmp_path):
    (tmp_path / "tunnel").write_text(  # `python tunnel --url ...` stands in for the real connector
        f"import sys,time,urllib.request\nprint('visit {URL}', file=sys.stderr, flush=True)\ntime.sleep(60)")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(line.calls, "connector", lambda: sys.executable)
    number = {"sid": "PN1", "phone_number": HIM, "voice_url": "https://old.example/voice"}

    async def twilio(method, path, data=None):
        if data:
            number["voice_url"] = data["VoiceUrl"]
        return {"incoming_phone_numbers": [number]}
    monkeypatch.setattr(line.calls, "_twilio", twilio)

    async def go():
        await line.calls.start()
        for _ in range(100):
            if number["voice_url"].startswith(URL):
                break
            await asyncio.sleep(0.05)
        assert number["voice_url"] == URL + "/voice/in" and line.calls.state()["ready"]
        await line.calls.stop()
        assert number["voice_url"] == "https://old.example/voice" and not line.calls.state()["on"]
    run(go)


def test_it_will_not_switch_on_half_set_up(app):
    with pytest.raises(ValueError):
        app.calls.check()


@pytest.mark.parametrize("pin", ["1234", "abcdef", "12345678901"])
def test_weak_pins_are_refused(app, pin):
    with pytest.raises(ValueError):
        app.vault.put("phone_pin", pin)
