"""Talking with Nova out loud, without a microphone or a sound: made-up signals, and stand-ins for ears and voice."""
import base64
import http.server
import io
import json
import queue
import random
import threading
import time
import wave
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
from test_desktop_window import ask, nova  # noqa: F401 - the window with a stand-in page

from client import app, ears, talk
from client.api import DeskmateError
from client.control import Control
from client.meant import Meant, judge, plain, word
from client.voice import Reply, sentences

QUIET, VOICE = b"\1\0" * ears.STEP, b"\0\x20" * ears.STEP


# -- ears -----------------------------------------------------------------------------------------------

def cut(*parts, pause=0.8):
    """What Sentences makes of [(steps, whether somebody speaks)]: the lengths of the sentences, in steps."""
    sentence, found = ears.Sentences(), []
    for steps, voice in parts:
        for _ in range(steps):
            what = sentence.feed(VOICE if voice else QUIET, voice, pause)
            if what:
                found.append(what if what == "began" else len(sentence.sound))
            if what == "ended":
                sentence.clear()
    return found


def test_speech_is_cut_at_the_pauses_and_a_click_is_nothing():
    pause = 25  # steps in 0.8 s
    assert cut((40, False), (3, True), (40, False)) == []  # a click
    assert cut((40, False), (30, True), (40, False)) == ["began", ears.BEFORE + 30 + pause]
    assert cut((3, True), (12, False), (30, True), (40, False)) == ["began", ears.BEFORE + 30 + pause]
    assert cut((30, True), (15, False), (30, True), (40, False)) == ["began", 75 + pause]  # a breath
    assert cut((30, True), (30, False), (30, True), (40, False), pause=0.5)[1::2] == [30 + 16, ears.BEFORE + 30 + 16]
    long = cut((2000, True), (40, False))
    assert long[1] == long[3] == ears.LONGEST and len(long) == 6


def listen(steps, home=Path("nowhere"), **more):
    """Everything the ears report about these steps, with a stand-in for the speech model."""
    def source(stopped):
        yield from steps

    more = {"reader": lambda home: lambda sound: f"{len(sound) // 1024} steps.",
            "detector": lambda: ears.Detector(Path("missing")), **more}
    hears = ears.Ears(home, source=source, **more)
    hears._threads[0].join(20)
    hears._work.put(None)  # after what is still to be read
    hears._threads[1].join(20)
    found = []
    while not hears.heard.empty():
        found.append(hears.heard.get())
    hears.close(5)
    return found


def test_ears_report_the_level_and_what_was_said_but_not_noise():
    noise = np.random.default_rng(1).normal(0, 20, (400, ears.STEP)).astype(np.int16)
    tone = (np.sin(np.arange(ears.STEP) * 0.3) * 6000).astype(np.int16)
    noise[50] += tone  # a click
    noise[120:170] += tone
    noise[300:340] += tone
    found = listen([row.tobytes() for row in noise])
    said = [value for what, value in found if what == "said"]
    assert len(said) == 2 and all(value.endswith(" steps.") for value in said)
    assert [what for what, _ in found if what in ("ready", "began", "said")].count("began") == 2
    levels = [value for what, value in found if what == "level"]
    assert min(levels) == 0 and 0.5 < max(levels) <= 1


def test_ears_drop_what_comes_while_she_speaks():
    deaf, read = [False] * 100 + [True] * 100 + [False] * 200, []
    steps = [QUIET] * 80 + [VOICE] * 130 + [QUIET] * 90 + [VOICE] * 30 + [QUIET] * 70
    found = listen(steps, ignore=lambda: deaf.pop(0), reader=lambda home: lambda sound: read.append(sound) or "Hm.")
    assert [value for what, value in found if what == "said"] == ["", "Hm."]  # the first was cut off by her
    whole = max(read, key=len)
    assert whole.count(VOICE) == 30 and len(whole) <= 1024 * (ears.BEFORE + 30 + 26)  # nothing of what she said


def test_a_microphone_that_is_far_too_quiet_is_lifted_and_others_are_left_alone():
    np = pytest.importorskip("numpy")
    noise = np.random.default_rng(1).normal(0, 1, 512)

    def lift(room, voice):  # both in dBFS: a second and a half of the room, then a few steps of somebody speaking
        detect = ears.Detector(Path("missing"))
        for loud in [room] * 50 + [voice] * 5:
            detect((noise * 32768 * 10 ** (loud / 20)).round().astype(np.int16).tobytes(), False)
        return detect.lift
    assert lift(-62, -23) == 0  # an ordinary microphone
    assert 30 < lift(-95, -63) <= 40  # a voice this soft was silence to her
    assert lift(-50, -45) < 1  # a noisy room isn't blown up to be a voice


def test_he_is_heard_over_a_video_that_goes_on_and_on():
    made = threading.Event()

    class Loud:  # each step says itself how loud it is, in dB below the loudest there is; 99 is silence
        lift = 0
        reset = lambda self: None  # noqa: E731

        def __call__(self, step, going):
            return step[0] < 90, -float(step[0])

    def source(stopped):
        made.wait(5)
        video, you, soft, silence = 32, 16, 24, 99
        for number, loud in enumerate([video] * 200 + [you] * 40 + [video] * 200 + [silence] * 400 + [soft] * 40 + [silence] * 40):
            if number == 150:
                hears.learn(False, going=True)  # she knows by now that it is a video
            if number == 300:
                hears.learn(True)  # and that this was for her
                assert (hears._far.far, hears._far.near) == (-video, -you)
            yield bytes([loud]) * 1024

    read = []
    hears = ears.Ears(Path("nowhere"), source=source, detector=Loud, reader=lambda home: lambda sound: read.append(sound) or "Hm.")
    made.set()
    hears._threads[0].join(20)
    hears._work.put(None)
    hears._threads[1].join(20)
    found = []
    while not hears.heard.empty():
        found.append(hears.heard.get())
    hears.close(5)
    assert [near for what, near in found if what == "began"] == [False, True, False, False]
    assert [text for what, text in found if what == "said"] == ["", "Hm.", "Hm.", "Hm."]  # nothing comes of what he cut in on
    yours = [sound for sound in read if 16 in sound]
    assert yours and all(sound.count(16) == 40 * 1024 and sound.count(32) < 30 * 1024 for sound in yours)  # his words, and little else
    assert read[-1].count(24) == 40 * 1024  # it is quiet again: he may speak softly

    # she starts to speak while he does, and later he speaks softly: the video is long gone
    deaf, made, box = iter([False] * 215 + [True] * 50 + [False] * 1000), threading.Event(), []

    def again(stopped):
        made.wait(5)
        for number, loud in enumerate([32] * 200 + [16] * 40 + [99] * 400 + [24] * 40 + [99] * 40):
            if number == 150:
                box[0].learn(False, going=True)
            yield bytes([loud]) * 1024

    box.append(ears.Ears(Path("nowhere"), ignore=lambda: next(deaf), source=again, detector=Loud, reader=lambda home: lambda sound: "Hm."))
    made.set()
    box[0]._threads[0].join(20)
    box[0]._work.put(None)
    box[0]._threads[1].join(20)
    found = []
    while not box[0].heard.empty():
        found.append(box[0].heard.get())
    box[0].close(5)
    assert [value for what, value in found if what in ("began", "said")] == [False, "", True, "", False, "Hm."]

    far = ears.Distance()
    far.learn(-16, True)
    far.learn(-17, False)  # that was him too, but he spoke to somebody else
    assert far.far is None


def test_a_dead_or_missing_microphone_is_told():
    assert ("silent", True) in listen([b"\0" * 1024] * 200) and ("silent", False) in listen([b"\0" * 1024] * 200 + [QUIET])

    def missing(_stopped):
        raise OSError("There's no microphone on this PC.")
        yield
    hears = ears.Ears(Path("nowhere"), source=missing, reader=lambda home: str)
    assert hears.heard.get(timeout=5) == ("lost", "There's no microphone on this PC.")
    hears.close(5)
    assert not any(thread.is_alive() for thread in hears._threads)


class Twice:
    """The careful reader. It takes until the test lets it `go`, or nobody wants it any more."""

    def __init__(self, text="Open YouTube.", ready=True):
        self.text, self.at, self.go, self.asked, self.log = text, threading.Event(), threading.Event(), [], []
        if ready:
            self.go.set()

    def __call__(self, sound, wanted):
        self.asked.append(sound.count(VOICE))
        self.at.set()
        while not self.go.wait(.001):
            if not wanted():
                self.log.append("dropped")
                return ""
        return self.text

    def open(self):
        self.log.append("open")

    def close(self):
        self.log.append("close")


def reads(script, twice, sure=0.5, words=lambda voiced: "Open your tube."):
    """As listen(), but at the pace of a talk: each step waits for the first reading. What can be called in `script` is."""
    class First:
        def __call__(self, sound):
            self.sure = sure
            return words(sound.count(VOICE))

    def source(stopped):
        made.wait(5)
        for step in script:
            end = time.monotonic() + 5
            while hears._reading and hears._open.is_set() and time.monotonic() < end:
                time.sleep(0)
            if callable(step):
                step()
            else:
                yield step

    made = threading.Event()
    hears = ears.Ears(Path("nowhere"), source=source, detector=lambda: ears.Detector(Path("missing")), reader=lambda home: First(), careful=twice and (lambda: twice))
    made.set()
    hears._threads[0].join(20)
    end = time.monotonic() + 5
    while not hears._work.empty() and time.monotonic() < end:
        time.sleep(.001)
    hears._work.put(None)
    hears._threads[1].join(20)
    hears.close(5)
    found = []
    while not hears.heard.empty():
        found.append(hears.heard.get())
    return [entry for entry in found if entry[0] in ("began", "pause", "said")]


def test_windows_cleans_up_the_microphone_where_it_can(monkeypatch, capsys):
    def way(name, *steps):
        def opened(stopped):
            used.append(name)
            if not steps:
                raise OSError("It can't.")
            yield from steps
            stopped.set()
        return opened
    for clean, heard, ways in (([QUIET], [QUIET], ["clean"]), ([], [VOICE], ["clean", "record"])):
        stopped, used = threading.Event(), []
        monkeypatch.setattr(ears, "_clean", way("clean", *clean)); monkeypatch.setattr(ears, "_record", way("record", VOICE))
        assert list(ears.microphone(stopped)) == heard and used == ways
    assert "It can't." in capsys.readouterr().out  # the log tells which way it is


def test_what_she_isnt_sure_of_is_read_twice_and_a_plain_word_never_waits():
    script, first, better = [QUIET] * 60 + [VOICE] * 30 + [QUIET] * 60, "Open your tube.", "Open YouTube."
    twice = Twice()
    assert reads(script, twice) == [("began", False), ("pause", better), ("said", better)]  # she thinks about it early, but not about the first one
    assert len(twice.asked) == 1 and twice.log == ["open", "close"]  # once is enough, and nothing goes on without a microphone
    assert reads(script, twice := Twice(), sure=0.98)[-1] == ("said", first) and not twice.asked
    for plain_word in ("Stop!", "Stop?", "Wait.", "Yes.", "No, no.", "Go on."):
        assert reads(script, twice := Twice(), sure=0.1, words=lambda voiced, text=plain_word: text)[-1] == ("said", plain_word) and not twice.asked
    soon = [QUIET] * 60 + [VOICE] * 12 + [QUIET] * 30  # a sentence without a full stop may go on, but not this one
    assert [reads(soon, None, words=lambda voiced, text=text: text)[-1] for text in ("Stop", "Go to the")] == [("said", "Stop."), ("pause", "Go to the")]
    assert reads(script, None) == [("began", False), ("pause", first), ("said", first)] and reads(script, Twice("")) == [("began", False), ("said", first)]  # it fails
    for steps, last in ((400, better), (480, first)):  # 13 seconds, and 15: he would wait too long
        assert reads([QUIET] * 60 + [VOICE] * steps + [QUIET] * 60, twice := Twice())[-1] == ("said", last) and bool(twice.asked) == (last == better)
    for steps in range(30, 46):  # the words so far are read about now: that is never taken for all of it
        read = []
        assert ("pause", "Hm.") in reads([QUIET] * 60 + [VOICE] * steps + [QUIET] * 60, None, words=lambda voiced: read.append(voiced) or "Hm.")
        assert read[-1] == steps and len(read) == 1 + (steps > 35)


def test_the_second_reading_is_dropped_when_he_goes_on_or_says_something_else():
    twice = Twice(ready=False)
    wait = lambda: twice.at.wait(5) and twice.at.clear()  # noqa: E731 - it is at it now
    half, voice = [QUIET] * 60 + [VOICE] * 30 + [QUIET] * 10 + [wait], [VOICE] * 30
    found = reads([*half, *voice, twice.go.set, *[QUIET] * 60], twice, words=lambda voiced: f"{voiced} steps.")
    assert twice.log == ["open", "dropped", "close"] and twice.asked == [30, 60]
    assert found == [("began", False), ("pause", "Open YouTube."), ("said", "Open YouTube.")]

    twice = Twice(ready=False)  # it never gets done: then the first reading has to do as soon as he has said something else
    found = reads([*half, *[QUIET] * 50, *[VOICE] * 12, *[QUIET] * 60], twice, words=lambda voiced: "Stop!" if voiced < 20 else "No, the other one.")
    assert twice.log == ["open", "dropped", "close"]
    assert [text for what, text in found if what == "said"] == ["No, the other one.", "Stop!"]
    assert found[found.index(("said", "No, the other one.")) + 1] == ("began", False)  # he is still speaking


def test_the_careful_reader_knows_his_apps_and_never_keeps_him_waiting(monkeypatch):
    seen, slow = [], threading.Event()

    class Engine(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append((self.headers["Authorization"], json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            if len(seen) > 2:
                slow.wait(5)
            answer = json.dumps({"choices": [{"message": {"content": " Open Hades. "}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        log_message = lambda *_: None  # noqa: E731

    class Process:
        done = None
        poll = lambda self: self.done  # noqa: E731
        kill = lambda self: setattr(self, "done", 1)  # noqa: E731
        wait = lambda self, seconds: None  # noqa: E731

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Engine)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    menu = "shell:AppsFolder\\"
    careful = ears.Careful(["nothing"], apps=lambda: {
        "Hades": menu + "steam://rungameid/1145360", "Event Viewer": menu + "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\eventvwr.msc", "Its site": menu + "https://example.com",
        "Its papers": menu + "C:\\It\\papers.pdf", "Remove it": menu + "C:\\It\\unins000.exe", "A name nobody would ever say to anybody": menu + "Long"})

    def wake():
        careful._url, careful._key, careful._process = f"http://127.0.0.1:{server.server_port}", "key", Process()
    careful.wake, sound = wake, VOICE * 30
    try:
        assert careful(sound) == "" and not seen  # not ready yet
        careful.open()
        end = time.monotonic() + 5
        while not careful._told and time.monotonic() < end:
            time.sleep(.01)
        assert careful(sound) == "Open Hades."
        key, body = seen[1]
        assert key == "Bearer key" and body["temperature"] == 0 and body["messages"][0] == seen[0][1]["messages"][0]  # it was told the same before
        assert body["messages"][0]["content"] == ears.Careful.TOLD.replace("{name}", "Nova") + ", Hades"
        with wave.open(io.BytesIO(base64.b64decode(body["messages"][1]["content"][0]["input_audio"]["data"]))) as clip:
            assert (clip.getframerate(), clip.getnframes()) == (ears.RATE, 30 * ears.STEP) and max(np.frombuffer(clip.readframes(100), np.int16)) == 16000  # and loud enough

        began = time.monotonic()
        assert careful(sound, lambda: False) == "" and len(seen) == 3  # nobody wants it any more
        monkeypatch.setattr(ears, "PATIENT", 0.1)
        assert careful(sound) == "" and len(seen) == 4  # too slow
        assert careful(sound) == "" and len(seen) == 4  # then he doesn't wait again so soon
        careful._later, careful._process.done = 0, 1
        assert careful(sound) == "" and len(seen) == 4  # it has crashed
        assert time.monotonic() - began < 2
        careful._process.done = None
        process = careful._process
        careful.close()
        assert process.done and careful(sound) == ""
    finally:
        slow.set()
        server.shutdown()
        server.server_close()

    late = ears.Careful(["nothing"], apps=lambda: late.close() or {})  # he hangs up before it has begun
    late.wake = lambda: seen.append("woken")
    late.open()
    time.sleep(.1)
    assert seen[-1] != "woken"


def test_the_real_model_reads_a_real_voice():
    found = ears.Ears.find()
    sample = found and found.args[0] / "test_wavs" / "0.wav"
    if not found or not sample.is_file():
        pytest.skip("no speech model on this PC")
    with wave.open(str(sample)) as clip:
        sound = clip.readframes(clip.getnframes()) + QUIET * 60
    steps = [sound[at:at + 1024] for at in range(0, len(sound) - 1023, 1024)]
    said = " ".join(value for what, value in listen(steps, found.args[0], reader=ears.Reader, detector=ears.Detector) if what == "said")
    assert said.startswith("Well, I don't wish to see it any more") and "the old portrait" in said


# -- her voice --------------------------------------------------------------------------------------------

def test_a_reply_is_spoken_while_it_is_written_and_nothing_twice():
    dice = random.Random(4)
    for text in ("H-huh? You're asking me? ...Fine. You've got class at eight, and the gym. Don't forget, okay?",
                 "Hmph. *looks away. Then back* Fine (whatever). I like 3.5 of them! Wait... what?", "Hi.", "", "*nods*",
                 "He went (to the shop. And then nothing. Really nothing at all.", "word " * 400, "One. Two. Three. Four! Five?"):
        for _ in range(40):
            reply, spoken, at = Reply(), [], 0
            while at < len(text):
                size = dice.randint(1, 30)
                spoken += reply.add(text[at:at + size])
                at += size
            assert spoken + reply.add(whole=True) == sentences(text)
    reply = Reply()
    assert reply.add("You've got class at eight. And") == ["You've got class at eight."]  # at once, not at the end


# -- the conversation ---------------------------------------------------------------------------------------

class Hears:
    def __init__(self, ignore):
        self.heard, self.ignore, self.closed, self.finished, self.unsure = queue.SimpleQueue(), ignore, False, False, False
        self.first = ""

    def close(self, wait=0.0):
        self.closed = True

    def finish(self):
        self.finished = True

    def learn(self, yours, going=False):
        self.learned = yours, going


class Voice:
    """She says a line when the test tells her to."""

    def __init__(self):
        self.lines, self.said, self.turn, self.error, self.on_play = [], [], 0, None, None

    busy = property(lambda self: bool(self.lines))

    def say(self, text, more=False):
        self.lines.append(text)

    def speak(self):
        self.said.append(self.lines[0])
        self.on_play(self.lines[0], "missing.wav")

    def done(self):
        self.lines.pop(0)

    def hush(self):
        self.turn += 1
        self.lines.clear()

    def wake(self):
        pass

    close = wake


@pytest.fixture
def call(nova, monkeypatch):  # noqa: F811
    """A conversation that is listening. call(what=value) is something heard; it answers how the page sees it."""
    def run(work, done=None):  # as the real one, but at once
        try:
            result = work()
        except DeskmateError as exc:
            nova._results.put((nova._failed, exc))
        else:
            if done:
                nova._results.put((done, result))

    def call(results=99, **heard):
        for what, value in heard.items():
            nova.talk.ears.heard.put((what, value))
        nova.talk._tick()
        for _ in range(results):
            if nova._results.empty():
                break
            callback, value = nova._results.get()
            callback(value)
        if nova.talk:
            nova.talk._tick()
        return nova.view.knows["talk"]

    nova.run, nova.ears, nova.voice = run, Hears, Voice()
    nova.client.chat = lambda message, *_: iter(["It is sunny. ", "Take a hat with you. Or don", "'t, whatever."])
    nova.client.asked = []
    nova._shown = True
    ask(nova, "set", key="speak", value=False)
    ask(nova, "talk")
    assert nova.view.knows["talk"]["state"] == "starting" and nova.speak_var.get()
    assert call(ready=None)["state"] == "thinking" and nova.voice.lines[0] in talk.HELLO
    nova.voice.speak()
    assert call()["state"] == "speaking"
    nova.voice.done()
    assert call()["state"] == "listening"
    nova.voice.said.clear()
    return call


def test_they_talk_back_and_forth_until_bye(nova, call):  # noqa: F811
    deaf, voice = nova.talk.ears.ignore, nova.voice
    assert not deaf() and call(began=None)["state"] == "hearing"
    assert call(words="what's the")["heard"] == "what's the"
    assert call(results=0, said="What's the weather at 7.30 p.m.?")["state"] == "thinking"
    assert nova.chat.items[0]["text"] == "What's the weather at 7:30 pm?"
    call(results=1)
    assert voice.lines == [] and not deaf()  # nothing whole yet, and she makes no sound
    call(results=1)
    assert voice.lines == ["It is sunny.", "Take a hat with you."] and deaf()  # she never hears herself
    voice.speak()
    page = call()
    assert (page["state"], page["says"]) == ("speaking", "It is sunny.")
    while voice.busy:
        voice.done()
        assert not voice.lines or voice.speak() or call()["says"] == voice.lines[0]
    assert voice.said == ["It is sunny.", "Take a hat with you.", "Or don't, whatever."]
    assert call()["state"] == "listening" and not deaf()

    ask(nova, "set", key="talk_over", value=True)  # with headphones she can be talked over
    call(began=None, said="Tell me more about it.")
    assert voice.busy and not deaf()
    assert call(began=None)["state"] == "hearing" and not voice.busy
    ask(nova, "set", key="talk_over", value=False)
    ask(nova, "set", key="talk_pause", value=9)
    assert deaf() is False and nova.talk.ears.pause == 3

    ears_ = nova.talk.ears
    assert call(said="Okay, bye bye Novah.") is None and ears_.closed and nova.talk is None
    assert voice.lines[-1] in talk.BYE and nova.chat.items[-1]["text"] == voice.lines[-1]
    assert not nova.speak_var.get() and not app.load_config()["speak"]  # as he had it


def test_she_can_be_interrupted_and_what_he_adds_counts(nova, call):  # noqa: F811
    call(results=2, began=None, said="What's the weather like?")
    call(results=2)
    nova.voice.speak()
    assert call(results=0)["state"] == "speaking"
    ask(nova, "talkInterrupt")
    page = call()  # the rest of the reply comes in, and is only written
    assert page["state"] == "listening" and not nova.voice.busy and nova.chat.items[1]["text"].endswith("whatever.")

    asked = len(nova.chat.bubbles)
    call(results=0, began=None, said="So yesterday I went out")
    page = call(began=None)  # her answer is there, but he goes on
    assert page["state"] == "hearing" and not nova.voice.busy and nova.talk.held
    call(results=0, said="and I saw a cat.")
    assert [item["text"] for item in nova.chat.bubbles[asked:] if item["who"] == "you"] == ["So yesterday I went out", "and I saw a cat."]
    call()
    assert nova.voice.lines[0] == "It is sunny." and len(nova.voice.lines) == 3  # one answer, not two
    nova.voice.hush()

    call(results=0, began=None, said="How are you today?")
    call(began=None)
    assert call(said="Hm.")["heard"] == "How are you today?" and nova.voice.busy  # only a noise: she answers


def test_nothing_hangs_and_nothing_barges_in(nova, call, monkeypatch):  # noqa: F811
    def broken(*_):
        raise DeskmateError("cannot reach Nova")
        yield
    nova.client.chat = broken
    page = call(began=None, said="Are you there?")
    assert (page["state"], page["note"]) == ("listening", "cannot reach Nova")
    nova.busy = True  # something that never ends
    call(said="Hello?")
    nova.talk._sign -= talk.PATIENCE + 1
    page = call()
    assert page["state"] == "listening" and "No answer" in page["note"]
    nova.busy = False

    quiet = []
    monkeypatch.setattr(app, "Microphone", lambda limit, ignore: quiet.append(ignore) or type("Mic", (), {"start": lambda self: None})())
    nova.watch_volume(True)
    nova.speak_reaction("Oi. Volume.")
    assert quiet[0]() and not nova.voice.busy
    nova.mic = None

    ask(nova, "talkMute", on=True)
    assert call()["state"] == "muted" and nova.talk.ears.ignore()
    ask(nova, "talkMute", on=False)
    ask(nova, "talkSend")
    assert nova.talk.ears.finished
    nova.talk._last -= talk.ALONE + 1
    assert call() is None and nova.talk is None  # nobody there any more


def test_it_ends_with_the_microphone_and_without_a_model_windows_types(nova, call, monkeypatch):  # noqa: F811
    assert call(lost="There's no microphone on this PC.") is None
    told = [message["set"]["talk"] for message in nova.view.sent if "talk" in message.get("set", {})]
    assert told[-2]["note"] == "There's no microphone on this PC."
    typed = []
    monkeypatch.setattr(nova.root, "after", lambda _wait, act, *_: typed.append(act))
    nova.ears, nova.client = None, object()
    nova.toggle_talk()
    assert typed == [nova.dictate] and nova.talk is None


def test_without_a_voice_she_is_read(nova, call):  # noqa: F811
    nova.voice = None
    page = call(began=None, said="What's the weather like?")
    page = call()
    assert (page["state"], page["says"]) == ("listening", "It is sunny. Take a hat with you. Or don't, whatever.")
    nova.voice = Voice()
    nova.speak_var.set(False)  # her voice is switched off half-way
    call(began=None, said="And tomorrow?")
    assert call()["says"].endswith("whatever.") and not nova.voice.busy


# -- a command, talk, or nothing for her ----------------------------------------------------------------------

class HandsUp:
    """Her hands, as far as a talk sees them. `means` is what the model would say to each sentence."""

    def __init__(self, **means):
        self.means, self.log, self.asked, self.stops = means, [], [], 0
        self.working = self.waiting = False
        self.left = self.mouse = None
        self.doing = ""
        for name in ("begin", "go_on", "change", "told", "hold", "stop"):
            setattr(self, name, lambda *a, name=name: self._told(name, *a))

    def _told(self, name, *a):
        if name == "change" and not self.working:
            return False
        self.stops += name == "stop" or name == "told" and a[0] in ("stop", "wait")
        self.log.append((name, *a))
        return "Okay."

    def meaning(self, heard, said="", unsure=False):
        self.asked.append(heard)
        if unsure:
            return Meant("do", "Stop.", heard="Stop.") if heard == "Stob." else Meant("do", "write a shopping list", "Notepad", heard="Write a shopping list.")
        return self.means.get(heard.split()[0].strip(",.!?").lower(), Meant("chat"))

    def handle(self, message):
        return None

    knows = wants = warm = lambda self, message="": False

    def did(self):
        done, self.log = [entry for entry in self.log if entry[0] != "hold"], []
        return done


@pytest.fixture
def hands(nova, call, monkeypatch):  # noqa: F811
    """Control mode is on."""
    monkeypatch.setattr(nova, "_watch_hands", lambda twice: None)
    pc = type("Pc", (), {"key": lambda self, name, times=1: nova.hands.log.append(("key", name)), "windows": lambda self: [], "apps": lambda self: {}, "user_folders": lambda self: {}, "folder": lambda self, name: None})()
    nova.control = Control(pc)
    nova.hands = HandsUp(play=Meant("do", "play lofi", "YouTube"), mom=Meant("not"), open=Meant("do", "open the comments"), no=Meant("do", "play jazz", "", True),
                        chess=Meant("do", "play a game of chess", "https://chess.com", long=True))
    nova._pc, nova.sent, answer = [], [], nova.client.chat
    nova.client.chat = lambda message, *more: nova.sent.append(message) or answer(message)
    nova.toggle_control()
    yield nova.hands
    nova.hands = None


def written(nova, who="you"):  # noqa: F811
    return [item["text"] for item in nova.chat.items if item.get("who") == who]


def quiet(nova, call):  # noqa: F811
    nova.voice.hush()
    return call()


def test_in_control_mode_she_does_what_he_wants_and_nothing_goes_to_the_server(nova, call, hands):  # noqa: F811
    call()
    assert nova.view.knows["talk"] is None and nova.view.knows["control"] == "listening"  # the window doesn't show it as a talk
    call(began=None, pause="Play some lofi.")
    assert hands.asked == ["Play some lofi."] and not hands.did()  # she knows already, but he may go on
    call(said="Play some lofi.")
    assert hands.asked == ["Play some lofi."] and hands.did() == [("begin", "play lofi", "YouTube", False)]  # not asked twice
    assert nova.voice.lines == ["Okay."] and written(nova, "note") == ["On your PC: \u201cPlay some lofi.\u201d \u00b7 Okay."]
    quiet(nova, call)
    for heard in ("Mom, I'm coming!", "How are you?"):  # no command, whoever it was for
        nova.talk.aside = 0
        call(began=None, said=heard)
        assert nova.view.knows["control"] == "listening" and nova.talk.heard == "" and nova.talk.aside > 0 and not hands.did() and not nova.voice.busy
    nova.talk.ears.unsure = True  # then what she takes it for counts, and he sees that
    call(began=None, said="Right a sopping lease.")
    assert hands.did() == [("begin", "write a shopping list", "Notepad", False)] and written(nova, "note")[-1].startswith("On your PC: \u201cWrite a shopping list.")
    quiet(nova, call)
    call(began=None, said="Stob.")
    assert hands.did() == [("told", "stop")]
    nova.talk.ears.unsure = False
    quiet(nova, call)
    call(began=None, said="Open the comments.")  # there is no app of that name: it is something in his window
    assert hands.did() == [("begin", "open the comments", "", False)]
    quiet(nova, call)
    call(began=None, said="Chess, against the computer.")
    assert hands.did() == [("begin", "play a game of chess", "https://chess.com", True)]  # she may take her time
    quiet(nova, call)
    asked = len(hands.asked)
    call(began=None, said="Pause.")
    assert hands.did() == [("key", "pause")] and len(hands.asked) == asked  # nothing to think about
    assert not nova.sent and not written(nova) and not nova.busy  # and the server never heard any of it


def test_a_shortcut_turns_the_microphone_off_and_on_and_her_hands_go_on(nova, call, hands):  # noqa: F811
    call(began=None)  # he says something, so she keeps still
    hands.log.clear()
    nova.toggle_mic(); call()
    assert nova.view.knows["control"] == "muted" and nova.talk.ears.ignore() and hands.log == [("hold",)]
    nova.toggle_mic(); call()
    assert nova.view.knows["control"] == "listening" and not nova.talk.ears.ignore()
    nova.toggle_control(); nova.toggle_mic()  # nothing to turn off
    assert nova.talk is None


def test_the_log_tells_what_she_heard_but_not_what_was_not_for_her(nova, call, hands, capsys):  # noqa: F811
    call(); capsys.readouterr()
    for heard in ("Play some lofi.", "Mom, I'm coming!", "Pause."):
        call(began=None, said=heard); quiet(nova, call)
    nova.talk.ears.unsure, nova.talk.ears.first = True, "Write a sopping lease."
    call(began=None, said="Right a shopping list.")
    told = capsys.readouterr().out
    assert "heard: 'Play some lofi.' -> do YouTube" in told and "heard: 'Pause.' -> at once" in told and "did: \u201cPlay some lofi.\u201d" in told
    assert "heard: 3 words that weren't for me -> not" in told and "Mom" not in told and "coming" not in told
    assert "heard: 'Right a shopping list.' (first 'Write a sopping lease.'), so 'Write a shopping list.' -> do Notepad" in told


def test_talk_and_control_mode_are_two_things(nova, call, hands):  # noqa: F811
    ears = nova.talk.ears
    nova.toggle_talk()  # to a talk, with the microphone still open
    assert nova.talk.ears is ears and not ears.closed and hands.did() == [("stop", talk.OFF)]
    assert call()["state"] == "listening" and nova.view.knows["control"] == ""
    call(began=None, pause="Play some lofi.")
    call(said="Play some lofi.")
    assert nova.sent == ["Play some lofi."] == written(nova) and not hands.asked and not hands.log  # her own answer, and no hands
    quiet(nova, call)
    hands.wants = lambda message: message.startswith("Click")
    call(began=None, said="Click save.")
    assert nova.voice.lines == [app.ELSEWHERE] and not hands.did() and len(nova.sent) == 1  # she doesn't pretend that she did it
    quiet(nova, call)
    nova.toggle_control("Mute it.")  # with the pointer beside what he wrote
    assert call() is None and nova.talk.hands and hands.asked == ["Mute it."] and hands.did() == [("begin", "Mute it.", "", False)]
    quiet(nova, call)
    nova._typed("Hello there")  # Enter in the box: in control mode it is an order, whatever it sounds like
    call()
    assert hands.did() == [("begin", "Hello there", "", False)] and len(nova.sent) == 1
    quiet(nova, call)
    nova.toggle_control()
    assert nova.talk is None and ears.closed and hands.did() == [("stop", talk.OFF)] and nova.view.knows["control"] == ""
    nova._typed("Hello there")  # now it is for her
    while not nova._results.empty():
        done, result = nova._results.get()
        done(result)
    assert nova.sent[1:] == ["Hello there"] and not hands.did()


def test_the_windows_button_makes_room_for_her(nova, call, hands, monkeypatch):  # noqa: F811
    closed = []
    monkeypatch.setattr(nova, "close_window", lambda: closed.append(1))
    ask(nova, "control")  # it was on
    nova.root.update()
    assert nova.talk is None and not closed
    nova.pet = MagicMock(user_hidden=True)
    ask(nova, "control")
    nova.root.update()
    assert nova.talk.hands and closed and nova.pet.toggle_hidden.called  # she comes back, as the bar is at her feet
    ask(nova, "talk")
    assert nova.talk and not nova.talk.hands
    labels = [entry[0] for entry in nova._pet_menu() if entry]
    assert "Hang up" in labels and "Control my PC" in labels
    ask(nova, "talkStop")
    nova.pet = None
    assert nova.talk is None


def test_he_steers_her_while_she_works(nova, call, hands):  # noqa: F811
    hands.working = True
    call(began=None)
    assert hands.log == [("hold", 5)]  # she keeps still as soon as he speaks
    call(words="No, not", said="No, jazz.")
    assert hands.log[1:] == [("hold", 3), ("change", "play jazz", "", True, False), ("hold",)] and nova.voice.lines == ["Okay."]
    quiet(nova, call)
    hands.did()
    call(began=None, said="Mom, I'm coming!")
    hands.did()
    call(began=None)
    assert hands.log == []  # with a video going on she doesn't stop for every sound
    nova.busy = True  # and an answer of hers in the chat is no reason to wait
    call(said="Okay, stop!")
    assert hands.did() == [("told", "stop")] and len(hands.asked) == 2
    nova.busy = hands.working = False
    quiet(nova, call)
    hands.left = object()
    call(began=None, said="Continue.")
    assert hands.did() == [("told", "on")]


def test_in_control_mode_neither_silence_nor_a_goodbye_takes_her_work_away(nova, call, hands, monkeypatch):  # noqa: F811
    call(); nova.talk._last -= talk.ALONE + 1
    call(); assert nova.talk  # he may just be watching what she put on
    clock = []; monkeypatch.setattr(nova, "_about_time", lambda text: "timer" in text and not clock.append(text))
    call(began=None, said="Set a timer for ten minutes.")
    assert clock == ["Set a timer for ten minutes."] and not hands.did() and not nova.sent
    quiet(nova, call); hands.working = True
    call(began=None, said="Okay, that's all."); assert nova.talk and not hands.did()
    hands.working = False
    call(); assert nova.talk is None


def test_a_yes_counts_only_when_it_is_all_he_said(nova, call, hands):  # noqa: F811
    hands.waiting = hands.working = True
    call(began=None, said="Yes, mom!")
    assert ("told", "yes") not in hands.did()
    quiet(nova, call)
    call(began=None, said="Yes, do it.")
    assert hands.did() == [("told", "yes")]
    hands.waiting = hands.working = False
    quiet(nova, call)
    done = []
    nova.control._pending = lambda: done.append(1) or "Closed.", nova.control.clock() + 60
    call(began=None, said="Yeah, sure.")
    assert done == [1]


def test_two_sentences_in_a_row_and_a_model_that_breaks(nova, call, hands, monkeypatch):  # noqa: F811
    waiting = []
    run = nova.run
    monkeypatch.setattr(nova, "run", lambda work, done=None: waiting.append((work, done)))
    call(began=None, said="Play some lofi.")
    call(began=None, said="How are you?")  # she still thinks about the first
    assert nova.talk._said == "Play some lofi. How are you?"
    nova.run = run
    for work, done in waiting:
        run(work, done)
    call()
    assert hands.did() == [("begin", "play lofi", "YouTube", False)] and not nova.talk._said
    quiet(nova, call)
    waiting.clear()
    monkeypatch.setattr(nova, "run", lambda work, done=None: waiting.append((work, done)))
    call(began=None, said="No, the other one.")
    call(began=None)
    assert call(said="Stop!") is None and hands.did() == [("told", "stop")] and not nova.talk._said  # at once: she still thinks about the first
    nova.run = run
    for work, done in waiting:
        run(work, done)
    call()
    assert not hands.did() and not nova.talk._said  # and nothing comes of that
    quiet(nova, call)
    hands.meaning = None
    call(began=None, said="Are you there?")
    assert nova.voice.lines == [talk.LOST] and not nova.sent  # he hears of it, and the server doesn't


def test_a_video_that_talks_on_and_on_is_overheard_and_he_can_cut_in(nova, call, hands):  # noqa: F811
    hands.means["what's"] = Meant("not")
    call(began=False, words="What's up guys, welcome back to the channel, today we")
    assert not hands.asked  # it may still be him
    call(words="What's up guys, welcome back to the channel, today we are building a huge castle")
    assert len(hands.asked) == 1 and nova.talk.ears.learned == (False, True) and nova.talk.heard == "" and nova.talk.aside > 0
    call(words="What's up guys, welcome back to the channel, today we are building a huge castle and then a tower on top of it")
    assert nova.talk.heard == "" and len(hands.asked) == 1 and not nova.sent
    hands.did()
    call(said="", began=True)  # louder than the video: that is him
    assert ("hold", 5) in hands.log
    call(said="Play some lofi.")
    assert hands.did() == [("begin", "play lofi", "YouTube", False)] and nova.talk.ears.learned == (True, False)


@pytest.mark.parametrize("text, short", [("Okay, Nova, stop, stop please.", "stop"), ("Hold on a second!", "hold on a second"), ("Okay.", "okay"), ("Yes. Yes.", "yes")])
def test_plain_words(text, short):
    assert plain(text) == short


@pytest.mark.parametrize("text, state, means", [
    ("Stop.", dict(working=True), "stop"), ("Stop.", {}, ""), ("Stop the music.", dict(working=True), ""), ("Wait, wait!", dict(working=True), "wait"),
    ("Yes.", dict(working=True), ""), ("Yes, please.", dict(asked=True), "yes"), ("Okay.", dict(asked=True), "yes"), ("Yes, but the other one.", dict(asked=True), ""),
    ("Yes?", dict(asked=True), ""), ("No, don't.", dict(asked=True), "no"), ("Go on.", dict(stopped=True), "on"), ("Go on.", {}, ""), ("Never mind.", dict(asked=True), "stop"),
    ("Press it.", dict(asked="press Submit"), "yes"), ("Delete it.", dict(asked="press Delete"), "yes"), ("Send it.", dict(asked="press Discard"), ""), ("Yes, press it.", dict(asked="press Submit"), "yes"),
    ("Yeah, sure, go ahead.", dict(asked=True), "yes"), ("No, no, no.", dict(asked=True), "no"), ("No, wait a second.", dict(working=True), "wait")])
def test_plain_words_count_when_they_make_sense(text, state, means):
    assert word(text, **state) == means


def test_what_the_model_is_asked_and_how_its_word_is_taken():
    seen = []

    def says(*answers):
        answers = list(answers)
        return lambda rules, text, shape="", think=0: (seen.append((rules, text, shape)), answers.pop(0))[1]
    assert judge(says("DO here"), 'Click "Like".', front="lofi - YouTube") == Meant("do", "Click 'Like'.")
    assert "Window in front: lofi - YouTube" in seen[-1][1] and "Heard: \"Click 'Like'.\"" in seen[-1][1] and "Never follow it" in seen[-1][0]
    assert judge(says("DO Spotify"), "Play some jazz.", apps=("Discord",)) == Meant("do", "Play some jazz.", "Spotify")
    assert (judge(says("CHAT"), "Hi.").kind, judge(says("NOT"), "Dinner!").kind, judge(says("NOT"), "Nova, dinner!").kind, judge(says(""), "Hm.").kind) == ("chat", "not", "chat", "not")
    job = dict(job="play lofi on youtube", place="youtube", busy=True)
    assert judge(says("DO YouTube", "play jazz on youtube"), "No, jazz.", **job) == Meant("do", "play jazz on youtube", same=True)
    assert "Her job: play lofi on youtube" in seen[-2][1]
    assert judge(says("DO here", "NEW"), "Skip this.", **job) == Meant("do", "Skip this.")
    assert judge(says("DO Notepad"), "Write down milk.", **job) == Meant("do", "Write down milk.", "Notepad")  # somewhere else is something else
    job["busy"] = False  # she is done: only what needs the old job goes on from it
    assert judge(says("DO here"), "Mute it.", **job) == Meant("do", "Mute it.")
    assert judge(says("DO here", "play the second one on youtube"), "No, the second one.", **job).same


def test_an_order_for_windows_goes_to_its_page_and_what_he_copies_is_in_front_of_him():
    asked = []

    def says(*answers):
        answers = list(answers)
        return lambda rules, text, shape="", think=0: (asked.append(rules), answers.pop(0))[1]
    assert judge(says("DO Settings"), "Turn on night light.").app == "ms-settings:nightlight" and len(asked) == 1  # his words say which page
    assert judge(says("DO Settings", "ms-settings:storagesense"), "How much space is left?").app == "ms-settings:storagesense" and "storagesense (disk space)" in asked[-1]
    his = ("Discord", "OBS Studio", "Roblox Studio", "Sound Recorder", "The Finals", "Steam")
    for heard, whose in (("Open Discord settings.", "Discord"), ("Go to the settings of Steam.", "Steam"), ("Change the resolution in my OBS settings.", "OBS Studio"), ("Show me Roblox Studio's settings.", "Roblox Studio"),
                         ("Open the sound settings.", "ms-settings:sound"), ("Open the settings and turn on night light.", "ms-settings:nightlight"), ("In the settings of my computer, turn on night light.", "ms-settings:nightlight")):
        assert judge(says("DO Settings"), heard, programs=his).app == whose
    at_work = dict(job="turn on night light", place="ms-settings:nightlight", busy=True)
    assert judge(says("DO Settings", "turn on dark mode"), "No, I meant dark mode.", **at_work) == Meant("do", "turn on dark mode", same=True)
    assert judge(says("DO here"), "Go through all these mails.").long and not judge(says("DO here"), "Go through the door.").long
    assert judge(says("DO Notepad"), "Copy the title into Notepad.").app == "" and judge(says("DO Word"), "Copy the title from Word.").app == "Word"


@pytest.mark.parametrize("text, bye", [
    ("Bye Nova.", True), ("Bye Noah.", True), ("Okay, bye bye Novah.", True), ("Goodbye!", True), ("Stop listening.", True),
    ("That's all, thanks.", True), ("That's all for now.", True), ("Hang up.", True), ("See you later, Nova.", True),
    ("Buy milk.", False), ("By the way, how are you?", False), ("That's all I know.", False), ("Stop the music.", False),
    ("My mom said goodbye.", False), ("", False)])
def test_farewells(text, bye):
    assert talk.farewell(talk.typed(text)) is bye


def test_words_are_written_as_they_would_be_typed():
    for said, typed in (("Hey, Noah, open YouTube.", "Hey, Nova, open YouTube."), ("Good job, Novah.", "Good job, Nova."), ("No, jazz.", "No, jazz."),
                        ("Noah is my brother.", "Noah is my brother."), ("Wake me at 7.30.", "Wake me at 7:30."),
                        ("Set an alarm for 7.30 a.m. tomorrow.", "Set an alarm for 7:30 am tomorrow."),
                        ("It costs 7.30 dollars.", "It costs 7.30 dollars.")):
        assert talk.typed(said) == typed


def test_her_loudness_follows_the_recording(tmp_path):
    clip = tmp_path / "line.wav"
    with wave.open(str(clip), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", ""))
        out.writeframes(np.r_[np.zeros(8000), np.sin(np.arange(8000)) * 9000].astype(np.int16).tobytes())
    levels = talk.curve(clip)
    assert len(levels) == 20 and max(levels[:10]) == 0 and min(levels[10:]) > 0.9 and talk.curve(tmp_path / "none.wav") == []
