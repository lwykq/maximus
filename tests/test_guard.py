"""The server can run commands, so these are the tests that matter most."""

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from maximus.network import LAN_PORT
from maximus.server import create

HOME = "http://127.0.0.1:8427"
LAN = f"http://192.168.1.5:{LAN_PORT}"


@pytest.fixture
def local(app):
    return TestClient(create(app), base_url=HOME)


@pytest.fixture
def phone(app):
    return TestClient(create(app), base_url=LAN, client=("192.168.1.9", 5000))


def test_own_page_works(local):
    assert local.get("/api/state").status_code == 200
    assert local.post("/api/todos", json={"text": "milk"}, headers={"Origin": HOME}).json()[0]["text"] == "milk"


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": "http://127.0.0.1:3000"},
    {"Host": "evil.example:8427"}, {"Host": "127.0.0.1.evil.example:8427"}, {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
])
def test_other_websites_are_refused(local, headers):
    assert local.post("/api/send", json={"text": "hi"}, headers=headers).status_code == 403
    assert local.get("/api/state", headers=headers).status_code == 403


def test_other_websites_cannot_open_the_socket(local):
    with pytest.raises(WebSocketDisconnect):
        with local.websocket_connect("/ws", headers={"Origin": "https://evil.example", "Host": "127.0.0.1:8427"}) as ws:
            ws.receive_text()


@pytest.mark.parametrize("path", ["/..%2fserver.py", "/..%5cserver.py", "/api/image/..%2f..%2fpyproject.toml"])
def test_no_reading_outside_the_web_folder(local, path):
    assert local.get(path).status_code == 404


def pair(app, client):
    return client.post("/api/pair", json={"code": app.network.new_code()["code"], "name": "iPhone", "kind": "phone"})


def test_phone_needs_pairing_first(app, phone):
    assert phone.get("/").status_code == 200
    assert phone.get("/api/state").status_code == 401
    assert phone.get("/api/screen.jpg").status_code == 401
    assert pair(app, phone).status_code == 200
    state = phone.get("/api/state")
    assert state.status_code == 200 and state.json()["remote"] is True


def test_phone_cannot_change_security_settings(app, phone):
    pair(app, phone)
    for path in ("/api/settings", "/api/keys/grok_key", "/api/devices/code", "/api/devices/link", "/api/call-test",
                 "/api/overlay/quit", "/api/widgets/clock/remove", "/api/snap"):
        assert phone.post(path, json={"hands": True}).status_code == 403, path
    assert app.store.get("hands") is False


def test_removed_phone_is_locked_out(app, phone):
    pair(app, phone)
    app.network.revoke(app.store.one("SELECT id FROM devices")["id"])
    assert phone.get("/api/state").status_code == 401


def test_code_works_once(app, phone):
    code = app.network.new_code()["code"]
    body = {"code": code, "name": "a", "kind": "phone"}
    assert phone.post("/api/pair", json=body).status_code == 200
    assert phone.post("/api/pair", json=body).status_code == 403


def test_code_dies_after_wrong_guesses(app, phone):
    code = app.network.new_code()["code"]
    wrong = f"{(int(code) + 1) % 10**6:06d}"
    for _ in range(5):
        assert phone.post("/api/pair", json={"code": wrong, "name": "x"}).status_code == 403
    assert phone.post("/api/pair", json={"code": code, "name": "x"}).status_code == 403


def test_code_runs_out(app, phone, monkeypatch):
    code = app.network.new_code()["code"]
    app.network.code_ends = 0
    assert phone.post("/api/pair", json={"code": code, "name": "x"}).status_code == 403


def test_no_code_means_no_pairing(phone):
    assert phone.post("/api/pair", json={"code": "", "name": "x"}).status_code == 403


def test_internet_addresses_are_refused(app):
    outside = TestClient(create(app), base_url=LAN, client=("8.8.8.8", 5000))
    assert outside.get("/").status_code == 403
    named = TestClient(create(app), base_url=f"http://maximus.evil.example:{LAN_PORT}", client=("192.168.1.9", 5000))
    assert named.get("/").status_code == 403


def test_linked_computers_must_be_nearby(app):
    for url in ("http://8.8.8.8:8428", "https://192.168.1.4:8428", "http://evil.example:8428"):
        with pytest.raises(ValueError):
            app.network.save_peer("x", url, "t")


def test_keys_never_come_back(app, local, monkeypatch):
    monkeypatch.setattr(app.vault, "put", lambda name, value: app.store.put_kv(f"secret_{name}", "stored"))
    r = local.post("/api/keys/grok_key", json={"value": "xai-secret-123"})
    assert r.json()["grok_key"] is True
    assert "xai-secret-123" not in r.text + local.get("/api/state").text


@pytest.mark.parametrize("bad", [{"accent": "red;}"}, {"opacity": "x"}, {"face": "x"}, {"nope": 1}, {"workspace": "Z:/no"},
                                 {"model": "gpt"}, {"phone_number": "911"}])
def test_bad_settings_are_refused(local, bad):
    assert local.post("/api/settings", json=bad).status_code == 400
