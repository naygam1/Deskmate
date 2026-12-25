"""The voice controller, driven by a stand-in generator (no model, no sound)."""

import sys
import textwrap
import time
import wave
from array import array

from client import voice as voices
from client.voice import MAX_CHARS, LocalVoice, sentences

FAKE = textwrap.dedent("""
    import json, sys, time
    print("library noise")
    print("@@" + json.dumps({"ready": True}), flush=True)
    for line in sys.stdin:
        request = json.loads(line)
        if "hang" in request["text"]:
            time.sleep(60)
        if "boom" in request["text"]:
            print("@@" + json.dumps({"ok": False, "error": "kaboom"}), flush=True)
            continue
        open(request["out"], "w", encoding="utf-8").write(request["text"])
        print("@@" + json.dumps({"ok": True}), flush=True)
""")


def make(tmp_path, played, **extra):
    script = tmp_path / "fake.py"
    script.write_text(FAKE, encoding="utf-8")
    return LocalVoice([sys.executable, str(script)], tmp_path / "cache",
                      play=lambda path: played.append(path.read_text(encoding="utf-8")), **extra)


def wait(condition):
    end = time.time() + 10
    while not condition():
        assert time.time() < end, "timed out"
        time.sleep(0.02)


def test_replies_are_split_and_cleaned():
    assert sentences("Hah? Ya finally showed up. *looks away* Not that I care \U0001F633.") == [
        "Hah? Ya finally showed up.", "Not that I care ."]
    assert sentences("...") == []
    assert len(" ".join(sentences("word " * 500))) <= MAX_CHARS


def test_speaks_in_order_and_reuses_saved_lines(tmp_path):
    played = []
    voice = make(tmp_path, played)
    try:
        voice.say("This is the first line. And this is the second.")
        wait(lambda: len(played) == 2)
        assert played == ["This is the first line.", "And this is the second."]
        made = sorted(p.name for p in (tmp_path / "cache").iterdir())

        voice.say("This is the first line.")
        wait(lambda: len(played) == 3)
        assert sorted(p.name for p in (tmp_path / "cache").iterdir()) == made
    finally:
        voice.close()


def test_the_volume_changes_what_is_heard_and_not_the_kept_line(tmp_path):
    def steps(path):
        with wave.open(str(path)) as line:
            return array("h", line.readframes(line.getnframes())).tolist()

    heard, voice = [], None
    try:
        voice = LocalVoice([], tmp_path, play=lambda path: heard.append(steps(path)))
        kept = voice.path_for("Hello there.")
        with wave.open(str(kept), "wb") as line:
            line.setparams((1, 2, 24000, 0, "NONE", ""))
            line.writeframes(array("h", [0, 8000, -32768, 32767]).tobytes())
        for volume in (100, 50, 0):
            voice.volume = volume
            voice.say("Hello there.")
            wait(lambda: not voice.busy)
        assert heard == [[0, 8000, -32768, 32767], [0, 2000, -8192, 8191], [0, 0, 0, 0]]
        assert steps(kept) == heard[0] and not voice.error
    finally:
        voice.close()


def test_a_newer_reply_does_not_cut_off_the_earlier_one(tmp_path):
    played = []
    voice = make(tmp_path, played)
    try:
        voice.say("The first answer is here.")
        voice.say("The second answer follows.")
        assert voice.busy
        wait(lambda: len(played) == 2 and not voice.busy)
        assert played == ["The first answer is here.", "The second answer follows."]
        voice.say("Something to be silenced now.")
        voice.hush()
        assert not voice.busy
    finally:
        voice.close()


def test_failure_is_reported_and_the_next_line_still_works(tmp_path):
    played = []
    voice = make(tmp_path, played)
    try:
        voice.say("Please go boom right now.")
        wait(lambda: voice.error == "kaboom")
        voice.say("Everything is fine again.")
        wait(lambda: played == ["Everything is fine again."])
        assert voice.error is None
    finally:
        voice.close()


def test_a_generator_that_hangs_is_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(voices, "STUCK", 2)
    played = []
    voice = make(tmp_path, played)
    try:
        voice.say("Now please hang for good.")  # a graphics driver that restarted, for one
        wait(lambda: voice.error and not voice.busy)
        voice.say("Everything is fine again.")
        wait(lambda: played == ["Everything is fine again."])
    finally:
        voice.close()


def test_generator_is_closed_after_a_quiet_spell_and_on_close(tmp_path):
    played = []
    voice = make(tmp_path, played, idle_seconds=0.3)
    voice.say("Say one thing for me.")
    wait(lambda: len(played) == 1)
    wait(lambda: voice._process is None)
    voice.say("And now another thing.")  # it starts again by itself
    wait(lambda: len(played) == 2)
    process = voice._process
    voice.close()
    wait(lambda: process is None or process.poll() is not None)
