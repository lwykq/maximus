"""What somebody gets who downloads him and starts for the first time."""

import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from starlette.testclient import TestClient

from maximus import claude, models
from maximus.network import LAN_PORT
from maximus.server import create
from maximus.store import Store


def test_nothing_risky_is_on_until_you_choose_it(tmp_path):
    fresh = Store(tmp_path / "new.db").settings()
    for key in ("hands", "wake_word", "attach_screen", "lan", "calls_in", "calls_free", "speak"):
        assert fresh[key] is False, key
    assert fresh["mode"] == "smart" and fresh["ask_money"] is True
    assert not Store(tmp_path / "new.db").all("SELECT * FROM allowed")


def test_what_you_picked_stays(tmp_path):
    Store(tmp_path / "old.db").set("hands", True)
    Store(tmp_path / "old.db").set("mode", "all")
    again = Store(tmp_path / "old.db").settings()
    assert again["hands"] is True and again["mode"] == "all"


# -- his voice and hearing ---------------------------------------------------------------------------------------
@pytest.fixture
def shop(tmp_path, monkeypatch):
    """A pretend download site with two files, and the headers it was asked with."""
    goods, asked = {"/a": b"a" * 3_000_000, "/b": b"bee"}, []

    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            data, start = goods[self.path], int((self.headers.get("Range") or "bytes=0-")[6:-1])
            asked.append((self.path, start))
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(data) - start))
            self.end_headers()
            self.wfile.write(data[start:])

        def log_message(self, *_):
            pass
    site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    want = [models.File(tmp_path / "voice" / n, f"http://127.0.0.1:{site.server_port}/{n}", len(goods["/" + n]),
                        hashlib.sha256(goods["/" + n]).hexdigest()) for n in "ab"]
    monkeypatch.setattr(models, "files", lambda: want)
    yield goods, asked, tmp_path / "voice"
    site.shutdown()


def test_download(shop):
    goods, asked, folder = shop
    m = models.Models()
    assert m.get() and not m.error and not m.missing()
    assert (folder / "a").read_bytes() == goods["/a"] and m.state()["done"] == 3_000_003
    assert m.get() and len(asked) == 2                         # there already, so nothing is fetched again


def test_download_carries_on(shop):
    goods, asked, folder = shop
    folder.mkdir()
    (folder / "a.part").write_bytes(goods["/a"][:1_000_000])
    assert models.Models().get() and asked[0] == ("/a", 1_000_000)
    assert (folder / "a").read_bytes() == goods["/a"]


def test_a_wrong_file_is_thrown_away(shop):
    goods, _, folder = shop
    goods["/a"] = b"x" + goods["/a"][1:]
    m = models.Models()
    assert not m.get() and "threw it away" in m.error
    assert not list(folder.iterdir())


def test_no_internet(shop, monkeypatch):
    lost = [f._replace(url="http://127.0.0.1:9/a") for f in models.files()]
    monkeypatch.setattr(models, "files", lambda: lost)
    m = models.Models()
    assert not m.get() and "internet" in m.error


def test_the_real_list_is_safe():
    for f in models.files():
        assert f.url.startswith(("https://github.com/thewh1teagle/kokoro-onnx/", "https://huggingface.co/istupakov/"))
        assert f.url.endswith("/" + f.path.name) and len(f.sha256) == 64 and f.size > 0
    assert {f.path for f in models.files()} == {models.voice.MODEL, models.voice.STYLES,
                                                *(models.hearing.FOLDER / n for n in models.hearing.FILES)}


def test_a_phone_cannot_start_the_download(app, monkeypatch):
    monkeypatch.setattr(models.Models, "start", lambda self: pytest.fail("it started"))
    key = {"Authorization": "Bearer " + app.network.pair(app.network.new_code()["code"], "Phone", "phone")}
    phone = TestClient(create(app), base_url=f"http://192.168.1.5:{LAN_PORT}", client=("192.168.1.9", 5000))
    assert phone.post("/api/models", json={}, headers=key).status_code == 403
    assert phone.get("/api/models", headers=key).status_code == 403
