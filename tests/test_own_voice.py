"""Voices learned from a recording: what is kept of the recording, and who speaks with one."""

import numpy as np
import pytest

pytest.importorskip("sentencepiece")

from client import voice
from client.own_voice import LONGEST, RATE, speech
from server.character import VOICE, Character


def talking(seconds, loud=.2):
    """Something like it: words of noise, .8 seconds each, with pauses of .4."""
    time = np.arange(int(seconds * RATE)) / RATE
    return np.random.default_rng(1).normal(0, loud, len(time)) * (time % 1.2 < .8)


def test_only_the_talking_is_kept_and_always_as_loud():
    nothing = np.zeros(5 * RATE)
    said = speech(np.r_[nothing, talking(12), nothing])
    assert 10 < len(said) / RATE < 12
    assert np.allclose(speech(talking(12, .01)), speech(talking(12, .3)))


def test_a_long_recording_ends_in_a_pause():
    said = speech(talking(90))
    assert LONGEST / 2 < len(said) / RATE <= LONGEST and not said[-RATE // 50:].any()


@pytest.mark.parametrize("sound", [np.zeros(0), np.zeros(20 * RATE), talking(3)])
def test_too_little_talking_is_said_in_words(sound):
    with pytest.raises(ValueError, match="at least 4 seconds"):
        speech(sound)


def test_the_character_speaks_with_what_was_learned(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "current", lambda: Character("zoe", tmp_path, "Zoe", voice="own"))
    monkeypatch.setattr(voice, "voices", lambda: [["kristin", "a woman"]])
    assert voice.sound().voice == "kristin"  # what was learned is gone
    (tmp_path / VOICE).write_bytes(b"1")
    assert voice.sound().voice.startswith(f"{tmp_path / VOICE}|")
