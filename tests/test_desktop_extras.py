"""Beats, dancing, habits, remembered position, ready-made voice lines."""

import sys
import time

import pytest

from client import desktop, pet, phrases
from client.audio import Beats, LevelMeter, TooLoud

from test_desktop_pet import companion, run  # noqa: F401 - shared fixture
from test_desktop_voice import make, wait


def test_a_jump_in_loudness_is_a_beat_but_steady_sound_is_not():
    now = [0.0]
    beats = Beats(clock=lambda: now[0])
    hits = []
    for i in range(300):
        now[0] = i * 0.033
        hits.append(beats.feed(0.6 if i % 15 == 0 else 0.2))  # a kick every half second
    assert 15 <= sum(hits) <= 21
    steady = Beats(clock=lambda: now[0])
    assert not any(steady.feed(0.3) for _ in range(100))
    assert not any(steady.feed(0.0) for _ in range(100))


def test_only_staying_loud_counts_and_she_waits_before_saying_it_again():
    now = [0.0]
    ear = TooLoud(clock=lambda: now[0])

    def hear(level, seconds):
        hits = 0
        for _ in range(int(seconds * 20)):
            now[0] += 0.05
            hits += ear.feed(level, 0.4)
        return hits

    assert hear(0.2, 10) == 0  # talking
    assert hear(1.0, 0.2) == 0  # a door slam
    hear(0.0, 2)
    assert hear(0.8, 5) == 1  # shouting
    assert 3 <= hear(0.8, 30) <= 4  # still shouting: she keeps at it
    assert hear(0.1, 30) == 0  # quiet again


@pytest.mark.skipif(sys.platform != "win32", reason="Windows audio meter")
def test_the_real_meter_reads_a_level():
    meter = LevelMeter()
    if not meter.works:
        pytest.skip("no audio output device")
    assert 0.0 <= meter.level() <= 1.0


def test_she_dances_while_music_plays_and_stops_after(companion):  # noqa: F811
    companion.set_music(True)
    run(companion, 0.2)
    assert companion.state == "dance"
    moves = set()
    for _ in range(80):
        companion.beat()
        moves.add(companion._dance)
        companion._draw()
    assert len(moves) > 1
    companion.set_music(False)
    run(companion, 0.2)
    assert companion.state == "idle"


def test_sleeping_and_habits_draw_without_moving_her(companion):  # noqa: F811
    where = (companion.x, companion.y)
    companion.asleep = True
    run(companion, 1)
    companion.asleep = False
    companion._next_quirk = 0
    run(companion, 0.1)
    assert companion._quirk in ("look", "stretch", "hop")
    companion.notice()
    companion._draw()
    assert (companion.x, companion.y) == where


def test_position_is_saved_on_landing_and_restored(companion, tmp_path):  # noqa: F811
    moved = []
    companion.on_moved = lambda x, y: moved.append((x, y))
    companion.x, companion.y = 300.0, 100.0
    companion._drop(0.0, 0.0, 100.0)
    run(companion, 3)
    assert moved == [(300, 900 - pet.BOX_H)]
    again = pet.Companion(companion.root, companion.who, lambda m: True, (),
                          roam=False, position=[300, 5])
    assert (again.x, again.y) == (300.0, 900 - pet.BOX_H)
    again.destroy()


def test_hidden_stays_hidden(companion):  # noqa: F811
    companion.toggle_hidden()
    assert companion._hidden
    companion._tick()
    assert companion._hidden
    companion.toggle_hidden()
    assert not companion._hidden


def test_common_lines_are_prepared_silently(tmp_path):
    played = []
    voice = make(tmp_path, played)
    try:
        lines = ["The first ready line.", "The second ready line."]
        assert voice.missing(lines) == lines
        voice.prepare(lines[0])
        wait(lambda: voice.missing(lines) == lines[1:])
        assert played == [] and not voice.busy
    finally:
        voice.close()
    assert len(phrases.COMMON) > 25
