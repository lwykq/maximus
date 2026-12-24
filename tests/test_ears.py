"""When he wakes up, listens and stops listening. The words come from a pretend speech model, so no sound is needed."""
import threading
import time
import types

import numpy as np
import pytest

from maximus import ears

QUIET = np.zeros(960, "<i2").tobytes()
LOUD = (np.random.default_rng(0).normal(0, 3000, 960)).astype("<i2").tobytes()


@pytest.fixture
def ear():
    out, words = [], []
    hearing = types.SimpleNamespace(available=lambda: True, warm=lambda: None, text=lambda sound: words[0])
    app = types.SimpleNamespace(hearing=hearing, bus=types.SimpleNamespace(
        publish_threadsafe=lambda kind, state, **d: out.append((state, d))))
    e = ears.Ears(app, inline=True)
    e.on, e.out, e.apps, e.words = True, out, ["Voicemod", "Spotify", "Google Chrome"], words

    def wait(seconds):
        for _ in range(round(seconds / 0.06)):
            e.feed(QUIET)

    def say(text, seconds=1.0, then=2.5):
        words[:] = [text]
        for _ in range(round(seconds / 0.06)):
            e.feed(LOUD)
        wait(then)
    e.wait, e.say = wait, say
    e.states = lambda: [s for s, _ in out]
    wait(1)
    return e


@pytest.mark.parametrize("text", [
    "The maximum is ten.", "I told Maximus yesterday.", "Makes sense to me.", "Maximus is really good at this.",
    "Maximus Decimus Meridius.", "Maximum speed ahead.", "Max, come here.", "Circus Maximus is in Rome.", "Close the door.", "So loud in here.", "Santa Claus is coming.", ""])
def test_ordinary_talk_does_not_wake_him(ear, text):
    ear.say(text)
    ear.say(text, seconds=3)
    assert ear.out == [] and ear.mode == "waiting"


@pytest.mark.parametrize("name", ["Maximus, ", "Hey Maximus, ", "Maximus ", "Okay, Maximus. ", "Emaximus ", "Maximum, ", "A Maximus ",
                                  "Oh my god. Maximus, "])
def test_name_and_question_in_one_breath(ear, name):
    ear.say(name + "what is the capital of France?")
    assert ear.states() == ["woke", "heard"] and ear.out[1][1]["text"] == "What is the capital of France?"


def test_his_name_can_come_last(ear):
    ear.say("What time is it, Maximus?")
    assert ear.out[-1][1]["text"] == "What time is it"


def test_name_then_question(ear):
    ear.say("Maximus?", then=1)
    assert ear.out == [("woke", {"more": True, "soft": False})] and ear.mode == "listening"
    ear.say("Open voice mod.")
    assert ear.out[-1] == ("heard", {"text": "Open Voicemod", "also": [], "cut": False}) and ear.mode == "waiting"


def test_name_then_nothing_goes_back_to_waiting(ear):
    ear.say("Maximus.", then=ears.WAIT + 1)
    assert ear.states() == ["woke", "quiet"]


def test_he_looks_up_while_you_are_still_talking(ear):
    ear.say("Maximus, tell me about", seconds=2, then=0)
    assert ear.states() == ["woke"]
    ear.say("Maximus, tell me about the Roman empire.", seconds=1)
    assert ear.states() == ["woke", "heard"] and ear.out[-1][1]["text"] == "Tell me about the Roman empire"


def test_he_lets_you_think_in_the_middle_of_a_sentence(ear):
    ear.say("Maximus, write a story about a dog and", then=1.5)
    assert ear.states() == ["woke"]
    ear.say("Maximus, write a story about a dog and a dragon.")
    assert ear.states() == ["woke", "heard"] and ear.out[-1][1]["text"].endswith("a dragon")


def test_opened_means_open(ear):
    ear.say("Maximus opened Discord and then opened Spotify.")
    assert ear.out[-1][1]["text"] == "Open Discord and then open Spotify"


STOPS = ["Stop listening.", "Stopped listening.", "Okay, you can stop listening now.", "Don't listen to me.", "That's all.",
         "Leave me alone.", "Mute yourself.", "Please stop listening to me.", "I'm not talking to you.", "Stop listening until I say your name."]


@pytest.mark.parametrize("words", STOPS)
def test_stop_listening_means_until_his_name(ear, words):
    for start in ("Maximus, " + words, None):
        ear.out.clear()
        if start:
            ear.say(start)
        else:
            ear.say("Maximus?", then=1)
            ear.say(words)
        assert ear.states()[-1] == "away" and "heard" not in ear.states() and ear.mode == "waiting"
        assert ear.listen() is False      # not even to hear the answer to his own question
        ear.say("What's the weather like?")
        assert ear.states()[-1] == "away"
    ear.say("Maximus, what's the weather like?")
    assert ear.states()[-2:] == ["woke", "heard"] and ear.listen() is True


@pytest.mark.parametrize("text", ["Maximus, stop listening to music and open Spotify.", "Maximus, that's all wrong, try again."])
def test_requests_that_only_start_that_way_still_count(ear, text):
    ear.say(text)
    assert ear.states() == ["woke", "heard"]


@pytest.mark.parametrize("words,state", [("Never mind.", "quiet"), ("Go to sleep.", "sleep"), ("Cancel that.", "quiet")])
def test_calling_it_off(ear, words, state):
    ear.say("Maximus.", then=1)
    ear.say(words)
    assert ear.states() == ["woke", state] and ear.mode == "waiting"


def test_unclear_words_are_asked_about_once(ear):
    ear.say("Maximus.", then=1)
    ear.say("", then=1.5)
    ear.say("", then=1.5)
    assert ear.states() == ["woke", "unclear"] and ear.mode == "listening"
    ear.say("What time is it?")
    assert ear.states()[-1] == "heard"


def test_his_own_voice_is_ignored_but_you_can_hush_him(ear):
    ear.speaking(True)
    ear.say("Maximus, the empire was large. Maximus is my name.", seconds=4)
    assert ear.out == []
    ear.say("and then Rome fell. Maximus, stop.", seconds=4, then=0)
    assert set(ear.states()) == {"hush"}
    ear.speaking(False)
    ear.wait(1)
    ear.out.clear()
    ear.say("Maximus, what now?")
    assert ear.states() == ["woke", "heard"]


def test_he_can_be_muted_while_he_talks_even_without_his_name(ear):
    ear.speaking(True)
    ear.say("the legions marched on. Stop listening.", seconds=2, then=1)
    assert ear.states()[:2] == ["hush", "away"] and ear.mode == "waiting" and not ear.listen()


SPEECH = "The Roman empire was very large. It reached from Britain to Egypt, and it lasted for hundreds of years."


@pytest.mark.parametrize("text,sent", [
    ("No wait, I meant the other one.", "No wait, I meant the other one"),
    ("Can you open Discord instead?", "Can you open Discord instead?"),
    ("Maximus, open Discord.", "Open Discord"),
    ("It reached from Britain to Egypt, and actually, skip to the ending.", "Actually, skip to the ending")])
def test_you_can_talk_over_him(ear, text, sent):
    ear.speaking(True, SPEECH)
    ear.say(text, seconds=1.5)
    assert ear.states() == ["woke", "heard"] and ear.out[0][1]["more"] is False
    assert ear.out[1][1]["text"] == sent and ear.out[1][1]["cut"] is True


@pytest.mark.parametrize("text", [SPEECH, "It reached from Britain to Egypt and", "The roaming empire was very large.", "Yeah.",
                                  "Okay, cool.", "It rich from written to each if", ""])
def test_his_own_echo_and_a_yeah_do_not_stop_him(ear, text):
    ear.speaking(True, SPEECH)
    ear.say(text, seconds=3)
    assert ear.out == []


def test_hold_on_makes_him_wait_for_the_rest(ear):
    ear.speaking(True, SPEECH)
    ear.say("Wait, hold on.")
    assert ear.states() == ["woke", "woke"] and ear.mode == "listening"
    ear.say("How large was it?")
    assert ear.states()[-1] == "heard"


@pytest.mark.parametrize("text", ["Stop.", "Wait, stop.", "No, stop.", "Stop, stop, stop.", "Okay stop talking.", "Maximus, stop.", "Maximus is stopping."])
def test_stop_shuts_him_up_without_his_name(ear, text):
    ear.speaking(True, SPEECH)
    ear.say(text)
    assert ear.states()[-1] == "hush" and "heard" not in ear.states() and ear.mode == "waiting"


def test_after_an_answer_he_keeps_an_ear_open_for_a_moment(ear):
    assert ear.listen(soft=True) and ear.out == [("woke", {"more": True, "soft": True})]
    ear.say("Okay, cool.")
    assert ear.states() == ["woke", "quiet"]        # that wasn't a new question
    ear.listen(soft=True)
    ear.say("And how old is it?")
    assert ear.states()[-1] == "heard"
    ear.listen(soft=True)
    ear.wait(ears.FOLLOW_UP + 1)
    assert ear.states()[-1] == "quiet" and ear.mode == "waiting"


def test_he_needs_his_name_again_after_a_few_follow_ups(ear):
    for _ in range(ears.FOLLOW_UPS):
        assert ear.listen()
        ear.say("Yes.")
    assert not ear.listen()
    ear.say("Maximus, hello there.")
    assert ear.listen()


def test_a_strange_spelling_gets_a_second_listen(ear):
    heard = iter(["Mixing us how many days until Christmas.", "Maximus, how many days until Christmas?"])
    ear.hearing.text = lambda sound: next(heard)
    ear.say("", seconds=1)
    assert ear.out[-1][1]["text"] == "How many days until Christmas?"


def test_a_fan_is_not_somebody_talking(ear):
    hum = (np.random.default_rng(1).normal(0, 300, 960 * 20)).astype("<i2")
    ear.hearing.text = lambda sound: pytest.fail("nobody said anything")
    ear._floor = 0.0
    for i in range(600):
        ear.feed(hum[i % 20 * 960:][:960].tobytes())
    assert ear.out == [] and ear._u is None


# -- which microphone
@pytest.fixture
def mics(ear, monkeypatch):
    """A pretend sound card: sound keeps coming until the main microphone changes, just like the real one."""
    now, opened = {"mic": ("a", "Headset")}, []
    monkeypatch.setattr(ears, "LOOK", 0.02)
    monkeypatch.setattr(ears.pc, "main_mic", lambda: now["mic"])

    def source(stop):
        if not ear.mic[0]:
            raise OSError("no microphone")
        opened.append(ear.mic[1])
        while not stop.wait(0.005):
            yield QUIET
    ear.source, ear.on, now["opened"] = source, False, opened
    yield now
    ear.stop()


def until(check, seconds=3):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


def test_he_moves_to_whatever_microphone_is_the_main_one(ear, mics):
    ear.start()
    assert until(lambda: mics["opened"] == ["Headset"])
    mics["mic"] = ("b", "Desk microphone")
    assert until(lambda: mics["opened"] == ["Headset", "Desk microphone"]) and ear.state()["mic"] == "Desk microphone"


def test_he_comes_back_as_soon_as_there_is_a_microphone_again(ear, mics):
    ear.start()
    assert until(lambda: mics["opened"])
    mics["mic"] = ("", "")
    assert until(lambda: "find a microphone" in ear.error)
    mics["mic"] = ("a", "Headset")
    assert until(lambda: len(mics["opened"]) == 2 and not ear.error)      # not after the usual fifteen seconds


def test_a_headset_that_drops_out_once_is_opened_again_without_a_word(ear, mics):
    said, tries = [], []
    ear._tell = lambda state, **data: said.append(ear.error)

    def source(stop):
        tries.append(1)
        yield QUIET
        if len(tries) == 1:
            raise ears.pc.Silent("went silent")
        while not stop.wait(0.005):
            yield QUIET
    ear.source = source
    ear.start()
    assert until(lambda: len(tries) == 2) and not until(lambda: ear.error, 0.2) and not any(said)


def test_a_headset_that_stays_silent_is_named_and_not_blamed_on_windows(ear, mics):
    def source(stop):
        raise ears.pc.Silent("went silent")
        yield
    ear.source = source
    ear.start()
    assert until(lambda: ear.error) and "Headset" in ear.error and "Privacy" not in ear.error


def test_a_microphone_that_gives_up_at_once_is_not_hammered(ear, mics):
    tried = []
    ear.source = lambda stop: (tried.append(1), (_ for _ in ()))[1]
    ear.start()
    time.sleep(0.4)
    assert tried == [1]


def test_switching_off_leaves_nothing_running(ear, mics):
    before = threading.active_count()
    ear.start()
    assert until(lambda: mics["opened"])
    ear.stop()
    assert threading.active_count() == before and ear.state()["level"] == 0


@pytest.mark.skipif(not ears.pc.WINDOWS, reason="Windows only")
def test_asking_windows_for_the_main_microphone_is_safe_to_repeat():
    first = ears.pc.main_mic()
    assert all(ears.pc.main_mic() == first for _ in range(200)) and bool(first[0]) == bool(first[1])


# -- yes and no
@pytest.mark.parametrize("text,meant", [
    ("Yes.", "yes"), ("Yeah, sure.", "yes"), ("Okay, do it.", "yes"), ("Yes, Maximus.", "yes"), ("Go ahead, man.", "yes"), ("That's fine.", "yes"),
    ("No.", "no"), ("Nah.", "no"), ("No, don't do that.", "no"), ("Not now.", "no"), ("Never mind.", "no"),
    ("Yes, always.", "always"), ("Yeah and stop asking me.", "always"), ("Don't ask again.", "always"), ("Always allow this.", "always"), ("Yeah, always allow that one.", "always"),
    ("Allow it always.", "always"), ("You can always do that from now on.", "always"), ("Don't always do that.", ""), ("Always ask me.", ""), ("Not always.", ""),
    ("Yeah, no.", ""), ("No, yeah.", ""), ("Yes but not that one.", ""), ("Okay so what does it do?", ""), ("Don't stop.", ""), ("", ""),
    ("Cool.", ""), ("Know", ""), ("I said yes to him yesterday.", "")])
def test_only_a_clear_yes_is_a_yes(text, meant):
    assert ears.verdict(text) == meant


@pytest.mark.parametrize("said,picked", [("The second one.", "Blue"), ("Option one", "Red"), ("Blue please", "Blue"), ("last one", "Yes, both"),
                                         ("Yeah.", "Yes, both"), ("Read", "Red"), ("Something green", "Something green")])
def test_picking_an_option_out_loud(said, picked):
    assert ears.choice(said, ["Red", "Blue", "Yes, both"]) == picked


ASKS = "This deletes something. Can I clear out the old screenshots?"


@pytest.fixture
def asked(ear):
    ear.app.brain = types.SimpleNamespace(asks={"1": {}})
    return ear


def test_a_yes_after_he_asked(asked):
    assert asked.listen(ask=True)
    asked.say("Yeah.")
    assert asked.out[-1][0] == "heard" and asked.out[-1][1]["text"] == "Yeah" and asked.mode == "waiting"


def test_not_now_is_a_no_and_does_not_mute_him(asked):
    asked.listen(ask=True)
    asked.say("Not now.")
    assert asked.states()[-1] == "heard" and "away" not in asked.states()


def test_a_yes_while_he_is_still_asking(asked):
    asked.speaking(True, ASKS)
    asked.say("Yes.")
    assert asked.states() == ["woke", "heard"]


def test_his_own_question_is_no_answer(asked):
    asked.speaking(True, ASKS + " Sure?")
    asked.say("Sure.")
    asked.say(ASKS, seconds=3)
    assert asked.out == []


@pytest.mark.parametrize("text", ["Maximus, yes.", "Yes, Maximus.", "Maximus, go ahead."])
def test_yes_with_his_name_works_any_time(asked, text):
    asked.say(text)
    assert asked.states()[-1] == "heard" and ears.verdict(asked.out[-1][1]["text"]) == "yes"


def test_a_yes_to_somebody_else_does_nothing(asked):
    asked.say("Yes.")
    asked.say("Yeah go ahead.")
    assert asked.out == []


def test_stop_still_stops_everything_while_he_asks(asked):
    asked.listen(ask=True)
    asked.say("Maximus, stop.")
    assert asked.states()[-1] == "hush"


def test_being_asked_does_not_use_up_the_follow_ups(asked):
    for _ in range(ears.FOLLOW_UPS + 2):
        assert asked.listen(ask=True)
        asked.say("Yes.")


@pytest.mark.parametrize("first,again,sure", [
    ("Yes.", ["Yes.", "Yeah.", ""], "Yes."), ("", ["Yes.", "Yes.", "Yes."], "Yes."), ("Yeah.", ["Nope.", "Yeah.", "Yeah."], ""),
    ("Yes.", ["Guess.", "", "Yes."], ""), ("Nine.", ["No.", "", ""], "No."), ("No.", [], "No."), ("Which one?", ["", "", ""], "Which one?")])
def test_a_short_yes_has_to_be_certain(first, again, sure):
    e = ears.Ears(types.SimpleNamespace(hearing=types.SimpleNamespace(text=lambda a: again.pop(0))), inline=True)
    assert e._sure_of(first, np.zeros(8000, np.float32)) == sure


# -- noise that never stops: a game, music, somebody talking in the background ----------------------
def noise(ear, seconds, hear):
    """Loud all the time. `hear` says which words are in the sound at that moment."""
    for _ in range(round(seconds / 0.06)):
        ear.words[:] = [hear(ear.now)]
        ear.feed(LOUD)


def test_he_answers_although_the_game_stays_loud(ear):
    start = ear.now
    noise(ear, 9, lambda now: "" if "heard" in ear.states() else
          "Maximus, coach me" if now < start + 1.8 else "Maximus, coach me in this game.")
    heard = [d["text"] for s, d in ear.out if s == "heard"]
    assert heard == ["Coach me in this game"] and ear.mode == "waiting"


def test_he_waits_while_there_are_new_words(ear):
    start = ear.now
    line = "Maximus, " + " ".join(f"word{i}" for i in range(200))
    noise(ear, 20, lambda now: " ".join(line.split()[:2 + int(2 * (now - start))]))
    assert ear.states() == ["woke"]


def test_half_a_sentence_gets_a_bit_longer_in_noise(ear):
    noise(ear, 20, lambda now: "Maximus, open the")
    assert ear.states()[:2] == ["woke", "heard"]


def test_endless_talk_ends_and_leaves_nothing_behind(ear):
    ear.inline, start = False, ear.now
    ear.words[:] = ["Maximus, one two three"]
    for i in range(round(120 / 0.06)):
        ear.feed(LOUD)
    waiting = ear._jobs.qsize()           # nobody answers at all, as if the computer were far too slow
    assert waiting < 80 and ear.mode == "waiting"


def test_only_the_newest_recording_is_worked_on(ear):
    done = []
    ear.inline, ear.hearing.text = False, lambda sound: done.append(len(sound)) or "Maximus, hello"
    for _ in range(round(30 / 0.06)):
        ear.feed(LOUD)
    most, ear._u.audio = ear._jobs.qsize(), []
    ear._jobs.put(None)
    ear._work(ear._jobs)
    assert most > 3 and len(done) <= 1


def test_he_does_not_keep_listening_to_a_game_after_only_his_name(ear):
    ear.say("Maximus?", then=1)
    noise(ear, 60, lambda now: "")
    assert ear.mode == "waiting" and ear.states().count("unclear") <= 1


def test_his_name_in_the_middle_of_a_noisy_game(ear):
    start = ear.now
    talk = "He went left and took all of it."
    noise(ear, 20, lambda now: talk)
    assert ear.out == []
    noise(ear, 8, lambda now: talk if now < start + 21 else talk + " Maximus, what should I do now?")
    assert ear.states()[:2] == ["woke", "heard"] and ear.out[1][1]["text"] == "What should I do now?"


def test_a_name_that_gets_lost_again_is_not_a_request(ear):
    noise(ear, 20, lambda now: "He went left and took all of it.")
    noise(ear, 12, lambda now: "Take it. Maximus, delete" if "woke" not in ear.states() else "Delete the whole thing.")
    assert ear.states() == ["woke", "quiet"]


def test_a_yes_in_noise_is_checked_as_carefully(ear):
    asked = []
    ear.app.brain = types.SimpleNamespace(asks={"1": 1})
    ear.hearing.text = lambda sound: asked.append(1) or ("Yes." if len(asked) < 4 else "Is that so?")
    ear.listen(ask=True)
    noise(ear, 5, lambda now: "")
    assert len(asked) >= 5 and "Yes" not in [d.get("text") for _, d in ear.out]


def test_noise_after_he_talked_does_not_block_your_answer(ear):
    ear.speaking(True, "Shall I open the browser for you?")
    noise(ear, 3, lambda now: "Shall I open the browser")
    ear.speaking(False)
    ear.listen(soft=True)
    start = ear.now
    noise(ear, 9, lambda now: "" if now < start + 2.5 else "Open the other one.")
    assert [d["text"] for s, d in ear.out if s == "heard"] == ["Open the other one"]


def test_the_coach_may_talk_again_when_the_microphone_goes_dead(ear, monkeypatch):
    ear.listen()
    assert ear.conversation()
    later = time.monotonic() + 5
    monkeypatch.setattr(ears.time, "monotonic", lambda: later)
    assert not ear.conversation()
