"""The warnings that can't wait for Claude, on drawn pictures of Minecraft's bar."""

import types

import numpy as np
import pytest

from maximus import eye, minecraft, reflex

W, H = 480, 270                           # game pixels
rng = np.random.default_rng(3)


def icon(high, wide, solid=0.8, seed=1):
    r = np.random.default_rng(seed)
    out = r.integers(0, 255, (high, wide, 4), np.uint8)
    out[:, :, 3] = np.where(r.random((high, wide)) < solid, 255, 0)
    return out


def drawn():
    icons = {f"{k}_{n}": icon(9, 9, seed=10 * a + b) for a, k in enumerate(("heart", "food")) for b, n in enumerate(("empty", "full", "half"))}
    boxes = []
    for seed, x in ((71, 0), (72, 7)):    # a frame around the item, like the real one
        box = icon(24, 29, 0, seed)
        box[1:23, x:x + 22, 3] = 255
        box[4:20, x + 3:x + 19, 3] = 186
        boxes.append(box)
    return icons, [icon(16, 16, seed=70)], *([b] for b in boxes)


def real():
    try:
        return reflex.art(minecraft.HOME, "")
    except minecraft.Trouble:
        pytest.skip("no Minecraft on this computer")


@pytest.fixture(params=["drawn", "the real game's pictures"])
def fight(request, monkeypatch):
    icons, (totem, *_), (left, *_), (right, *_) = art = drawn() if request.param == "drawn" else real()
    said = []
    r = reflex.Reflex(said.append, lambda *a: art)
    monkeypatch.setattr(minecraft, "home_of", lambda hwnd: (minecraft.HOME, ""))
    monkeypatch.setattr(minecraft, "settings", lambda folder: {"guiScale": "2"})
    f = types.SimpleNamespace(r=r, said=said, now=100.0, size=(W, H), scale=2, night=False, dy=0)
    monkeypatch.setattr(reflex.pc, "inside", lambda hwnd: {"left": 0, "top": 0, "width": f.size[0] * f.scale, "height": f.size[1] * f.scale})
    f.area = reflex.pc.inside(1)
    r._window = 1
    r._prepare(1)
    r._game = True

    def put(small, what, x, y):
        what = what[:small.shape[0] - y]
        a = what[:, :, 3:] / 255
        part = small[y:y + what.shape[0], x:x + what.shape[1]]
        part[:] = part * (1 - a) + what[:, :, :3] * a

    def show(health=20, off="", bar=(), menu=False, times=1, right_hand=False):
        for _ in range(times):
            wide, high = f.size
            small = rng.integers(0, 25 if f.night else 255, (high, wide, 3), np.uint8)
            if not menu:
                for i in range(10):
                    put(small, icons[f"heart_{'full' if health >= 2 * i + 2 else 'half' if health == 2 * i + 1 else 'empty'}"],
                        wide // 2 - 91 + 8 * i, high - 39 + (f.dy if health <= 4 else 0) * (i % 2))
                    put(small, icons["food_full"], wide // 2 + 82 - 8 * i, high - 39)
                if off:
                    put(small, left if not right_hand else right, wide // 2 + (91 if right_hand else -120), high - 23)
                    put(small, totem if off == "totem" else icon(16, 16, seed=99), wide // 2 + (101 if right_hand else -117), high - 19)
                for n in bar:
                    put(small, totem, wide // 2 - 88 + 20 * n, high - 19)
            picture = np.repeat(np.repeat(small, f.scale, 0), f.scale, 1)
            r.read(picture, f.now)
            f.now += 0.05
    f.show = show
    return f


@pytest.mark.parametrize("night", [False, True])
@pytest.mark.parametrize("right_hand", [False, True])
def test_a_popped_totem_is_called_within_two_pictures(fight, night, right_hand):
    fight.night = night
    fight.show(20, "totem", bar=(3,), times=10, right_hand=right_hand)
    assert fight.said == []
    fight.show(6, "", bar=(3,), times=2)
    assert fight.said == [reflex.POPPED]
    fight.show(6, "", bar=(3,), times=30)
    assert fight.said == [reflex.POPPED]                       # and low health right after a pop is no news


def test_the_last_totem_sounds_different(fight):
    fight.show(20, "totem", times=10)
    fight.show(12, "", times=3)
    assert fight.said == [reflex.LAST]


def test_swapping_on_purpose_is_fine(fight):
    fight.show(20, "totem", bar=(3,), times=10)
    fight.show(20, "crystal", bar=(3,), times=10)
    assert fight.said == []


def test_a_menu_or_a_flash_is_no_lost_totem(fight):
    fight.show(20, "totem", bar=(1,), times=10)
    fight.show(menu=True, times=15)
    fight.show(20, "totem", bar=(1,), times=5)
    assert fight.said == []


def test_low_health_once_until_you_are_better(fight):
    for health in (20, 16, 11, 8, 7, 6, 5, 6, 7, 9, 8, 7):
        fight.show(health, times=4)
    assert fight.said == [reflex.LOW_LIFE]
    fight.now += 10
    fight.show(16, times=4)
    fight.show(5, times=4)
    assert fight.said == [reflex.LOW_LIFE] * 2


def test_low_with_totems_left_on_the_bar(fight):
    fight.show(20, bar=(2, 5), times=5)
    fight.show(7, bar=(2, 5), times=5)
    assert fight.said == [reflex.LOW_BARE] and fight.r.about() == "health 7/20, food 20/20, no totem in the off hand, 2 totems on the bar"


def test_hearts_that_wobble_and_dying(fight):
    fight.dy = -1
    fight.show(12, times=3)
    fight.show(3, times=5)
    fight.show(0, times=5)
    fight.show(20, times=5)
    assert fight.said == [reflex.LOW_LIFE]


def test_he_finds_another_menu_size_by_himself(fight):
    fight.scale, fight.size = 3, (640, 360)
    fight.r._scales = [2, 3, 1]
    fight.show(20, "totem", bar=(0,), times=50)
    assert fight.r.reader.scale == 3 and fight.r.off and fight.r.spare == 1


def test_only_minecraft_and_only_on_this_screen(fight, monkeypatch):
    r, seen = fight.r, []
    monkeypatch.setattr(r, "read", lambda picture, now=None: seen.append(picture.shape))
    monkeypatch.setattr(reflex.pc, "WINDOWS", True)
    front = types.SimpleNamespace(hwnd=5, title="Lunar Client 1.21.8", exe="javaw.exe")
    monkeypatch.setattr(reflex.pc, "user32", types.SimpleNamespace(GetForegroundWindow=lambda: front.hwnd), raising=False)
    monkeypatch.setattr(reflex.pc, "foreground", lambda: (front.hwnd, front.title, front.exe))
    screen, wide, high = {"left": 0, "top": 0, "width": W * 2, "height": H * 2}, W * 2, H * 2
    picture = np.zeros((high, wide, 3), np.uint8)
    assert r.see(picture, screen) and seen == [(high, wide, 3)]
    assert not r.see(picture, {**screen, "left": 2560})        # the camera is on the other screen
    monkeypatch.setattr(reflex.pc, "inside", lambda hwnd: {"left": 0, "top": 0, "width": wide + 1, "height": high + 1})
    assert r.see(picture, screen) and seen[-1] == (high + 1, wide + 1, 3)
    front.hwnd, front.title, front.exe = 6, "minecraft wiki", "chrome.exe"
    assert not r.see(picture, screen)
    r.on = False
    front.hwnd = 5
    assert not r.see(picture, screen) and len(seen) == 2


def test_the_camera_goes_faster_only_for_the_reflex(monkeypatch):
    him, seen, pushed = eye.Eye(), [], []
    monkeypatch.setattr(him, "_area", lambda: {"left": 0, "top": 0, "width": 64, "height": 36})
    monkeypatch.setattr(eye.Quick, "on", classmethod(lambda cls, area: types.SimpleNamespace(
        grab=lambda: np.zeros((36, 64, 3), np.uint8), release=lambda: None)))
    monkeypatch.setattr(him, "push", pushed.append)
    him.reflex = lambda image, area: seen.append(1) or True
    him.start(8, 2)
    import time
    time.sleep(1.5)
    him.stop()
    assert len(seen) >= 20 and 9 <= len(pushed) <= 14 and not him.error


def test_a_reflex_line_is_ready_to_play(run):
    from maximus.voice import Voice
    v, made = Voice(), []
    v._make = lambda text: made.append(text) or b"sound"
    v.available = lambda: True

    async def go():
        await v.keep(reflex.LINES)
        await v.keep(reflex.LINES)
        assert await v.wav(reflex.POPPED) == b"sound"
        await v.wav("something else")
    run(go)
    assert made == [*reflex.LINES, "something else"]


def test_a_pack_that_hides_the_box(fight):
    fight.r._left = fight.r._right = [(c, seen & False) for c, seen in fight.r._left]
    fight.show(20, "totem", bar=(3,), times=10)
    fight.show(20, "crystal", bar=(3,), times=5)
    fight.show(20, "totem", bar=(3,), times=5)
    assert fight.said == []
    fight.show(5, "", bar=(3,), times=5)
    assert fight.said == [reflex.POPPED]


def test_a_screen_that_does_not_divide_evenly():
    """2560 pixels at menu size 3 is 853 and a third, and the game counts the middle from 854."""
    icons = drawn()[0]
    small = np.full((480, 854, 3), 90, np.uint8)
    for i in range(10):
        for kind, x in (("heart", 427 - 91 + 8 * i), ("food", 427 + 82 - 8 * i)):
            icon, seen = icons[f"{kind}_full"][:, :, :3], icons[f"{kind}_full"][:, :, 3] > 0
            small[441:450, x:x + 9][seen] = icon[seen]
    r = minecraft.Reader(None, icons, 3)
    low = r.strip(np.repeat(np.repeat(small, 3, 0), 3, 1)[:1440, :2560])
    assert low.shape == (60, 854, 3) and r.bar(low, "heart") == 20 and r.bar(low, "food") == 20


def test_pictures_come_from_the_pack_that_wins(tmp_path):
    import io
    import json
    import zipfile
    from PIL import Image

    def png(colour, wide, high):
        out = io.BytesIO()
        Image.new("RGBA", (wide, high), colour).save(out, "PNG")
        return out.getvalue()
    path = "assets/minecraft/textures/item/totem_of_undying.png"
    (tmp_path / "resourcepacks").mkdir()
    for name, data in (("low.zip", png((255, 0, 0, 255), 16, 16)), ("top.zip", png((0, 0, 255, 255), 516, 516)), ("off.zip", png((9, 9, 9, 255), 16, 16)),
                       ("moving.zip", png((0, 255, 0, 255), 32, 96))):
        with zipfile.ZipFile(tmp_path / "resourcepacks" / name, "w") as z:
            z.writestr(path, data)

    def look(*using):
        (tmp_path / "options.txt").write_text("resourcePacks:" + json.dumps(["vanilla", *("file/" + u for u in using)]) + "\n", encoding="utf-8")
        return minecraft.pictures({"item/totem_of_undying": (16, 16)}, tmp_path)["item/totem_of_undying"]
    got = look("low.zip", "top.zip")
    assert len(got) == 1 and got[0].shape == (16, 16, 4) and tuple(got[0][8, 8]) == (0, 0, 255, 255)
    assert tuple(look("low.zip", "gone.zip")[0][8, 8]) == (255, 0, 0, 255)
    assert len(look("moving.zip")) == 3
