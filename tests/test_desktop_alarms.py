"""The alarm clock of the PC: a made-up clock, a made-up model, and never a sound."""
import json
import threading
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from client.alarms import Alarms
from server.api import alarms as server

START = datetime(2026, 12, 22, 21, 0)  # a Tuesday


def think(name, data):
    """Stands in for the Rust model."""
    if name == "clock":
        return SAID.get(data["text"]) if not data["ringing"] else {"stop": {"do": "stop"}, "snooze": {"do": "snooze", "minutes": None}}.get(data["text"])
    assert name == "alarms"
    now, items = datetime.fromisoformat(data["now"]), []
    for row in data["items"]:
        times = [datetime.combine((now + timedelta(days=n)).date(), datetime.min.time()) + timedelta(minutes=row["minute"]) for n in range(8)]
        if row["date"]:
            times = [datetime.fromisoformat(row["date"]) + timedelta(minutes=row["minute"])]
        after = [at for at in times if at > now and (not row["days"] or at.weekday() in row["days"])]
        items.append({**row, "next": after[0].isoformat(timespec="minutes") if row["on"] and after else None, "in": "", "repeats": ""})
    first = min((item for item in items if item["next"]), key=lambda item: item["next"], default=None)
    return {"items": items, "next": first, "summary": f"Next alarm: {first['next']}." if first else "No alarms."}


SAID = {}


class Time:
    """The clock on the wall, and the steady one that never jumps."""

    def __init__(self):
        self.passed = 0.0
        self.wall = START.timestamp()
        self.shift = timedelta(0)  # summer time

    def local(self, at):
        return START + timedelta(seconds=at - START.timestamp()) + self.shift

    def go(self, **time):
        seconds = timedelta(**time).total_seconds()
        self.passed += seconds
        self.wall += seconds


@pytest.fixture
def time():
    return Time()


@pytest.fixture
def clock(tmp_path, time):
    return again(tmp_path / "alarms.json", time)


def again(path, time):
    """Nova starts (again)."""
    return Alarms(path, lambda: time.wall, lambda: time.passed, time.local, think)


@pytest.fixture
def swap(time, tmp_path, monkeypatch):
    """His devices swap their alarms through the real server, which has the right time."""
    monkeypatch.setattr(server, "time", SimpleNamespace(time=lambda: time.wall))
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(data_dir=tmp_path / "server"))))

    def swap(*devices):
        for device in devices:
            sent = json.loads(json.dumps(device.shared))
            device.take(sent, json.loads(json.dumps(server.swap(sent, request))))
    return swap


def live(clock, time, **long):
    """Let time pass as it does while Nova runs, and tell when it began to ring and what was missed."""
    rang, missed, last = [], [], clock.ringing
    for _ in range(int(timedelta(**long).total_seconds() // 20)):
        time.go(seconds=20)
        missed += clock.tick()
        if clock.ringing and clock.ringing is not last:
            rang.append(time.local(time.wall).strftime("%a %H:%M"))
        last = clock.ringing
        if clock.ringing:
            clock.stop()
    return rang, [call["minute"] for call in missed]


def test_an_alarm_rings_on_its_days_once_each(clock, time):
    clock.save({"minute": 450, "days": [2, 3], "label": " Class "})
    assert clock.alarms[0]["label"] == "Class" and clock.next_ring() == START.timestamp() + 10.5 * 3600
    assert live(clock, time, days=9) == (["Wed 07:30", "Thu 07:30", "Wed 07:30", "Thu 07:30"], [])


def test_without_days_it_rings_once_and_switches_itself_off(clock, time):
    alarm = clock.save({"minute": 450, "days": []})
    other = clock.save({"minute": 480, "days": [], "date": "2026-12-24"})
    assert (alarm["id"], other["id"]) == (1, 2)
    assert live(clock, time, days=4) == (["Wed 07:30", "Thu 08:00"], [])
    assert [(row["on"], row["date"]) for row in clock.alarms] == [(False, None)] * 2
    with pytest.raises(ValueError, match="passed"):
        clock.save({"minute": 480, "days": [], "date": "2026-12-24"})
    for wrong in ({"minute": 1440}, {"minute": 5, "days": [7]}, {"minute": 5, "date": "soon"}):
        with pytest.raises(ValueError):
            clock.save(wrong)
    assert len(clock.alarms) == 2


def test_two_alarms_for_one_minute_ring_once(clock, time):
    for label in ("", "Class", "Meds"):
        clock.save({"minute": 450, "days": [2] if label else [], "label": label})
    clock.save({"minute": 451, "days": []})
    assert live(clock, time, hours=11)[0] == ["Wed 07:30", "Wed 07:31"]
    time.go(days=7, minutes=-29)
    clock.tick()
    assert clock.ringing["label"] == "Class, Meds"


def test_snoozed_it_shows_as_on_and_rings_again_until_it_is_changed(clock, time):
    clock.save({"minute": 1270, "days": []})  # 21:10
    time.go(minutes=10)
    clock.tick()
    assert clock.ringing["minute"] == 1270
    clock.snooze(9)
    view = clock.shown()
    assert clock.ringing is None and view["next"]["next"] == "2026-12-22T21:19" and view["next"]["on"] and view["next"]["in"] == "9 min"
    time.go(minutes=9)
    clock.tick()
    assert clock.ringing["minute"] == 1270
    clock.snooze(9)
    clock.save({**clock.shown()["items"][0], "on": False})
    assert live(clock, time, hours=1) == ([], []) and clock.next_ring() is None


def test_nobody_comes_and_the_next_one_waits_its_turn(clock, time):
    clock.save({"minute": 1270, "days": []})
    clock.start_timer(12 * 60, "Pasta")
    time.go(minutes=10)
    assert clock.tick() == [] and clock.ringing["kind"] == "alarm"
    time.go(minutes=3)
    assert clock.tick() == [] and clock.ringing["kind"] == "alarm"
    time.go(minutes=7)
    assert [call["minute"] for call in clock.tick()] == [1270]
    assert clock.ringing["label"] == "Pasta" and clock.timers == []


def test_after_sleep_a_fresh_one_still_rings_and_older_ones_are_told_once(clock, time, tmp_path):
    clock.tick()
    for minute in (420, 450):
        clock.save({"minute": minute, "days": list(range(7))})
    time.go(hours=10, minutes=35)  # the PC slept until 7:35
    assert [call["minute"] for call in clock.tick()] == [420] and clock.ringing["minute"] == 450
    clock.stop()
    time.go(days=2)  # it was off
    clock = again(tmp_path / "alarms.json", time)
    assert sorted(call["minute"] for call in clock.tick()) == [420, 450] and clock.ringing is None
    assert clock.tick() == []


def test_a_restart_in_the_middle_rings_on(clock, time, tmp_path):
    clock.save({"minute": 1261, "days": []})
    time.go(minutes=1)
    clock.tick()
    time.go(minutes=2)
    clock = again(tmp_path / "alarms.json", time)
    clock.tick()
    assert clock.ringing["minute"] == 1261


def test_summer_time_and_a_corrected_clock_never_ring_twice_or_skip(clock, time):
    clock.save({"minute": 150, "days": list(range(7))})  # 2:30
    assert live(clock, time, hours=6)[0] == ["Wed 02:30"]
    time.shift = timedelta(hours=1)
    assert live(clock, time, hours=23)[0] == ["Thu 02:30"]
    time.go(hours=22, minutes=59)  # 1:59, and then the clock says 3:00
    clock.tick()
    time.shift = timedelta(hours=2)
    time.go(minutes=1)
    assert clock.tick() == [] and clock.ringing
    clock.stop()
    time.shift = timedelta(hours=1)  # back to 2:00: 2:30 comes once more
    assert live(clock, time, hours=20)[0] == []
    time.wall += 3 * 86400  # set by hand, days ahead
    assert clock.tick() == [] and clock.ringing is None
    time.wall -= 30 * 86400
    clock.tick()
    assert len(live(clock, time, days=2)[0]) == 2


def test_timers_wait_take_longer_and_survive_a_restart(clock, time, tmp_path):
    tea, eggs = clock.start_timer(300, "Tea"), clock.start_timer("60")
    clock.pause_timer(tea["id"])
    time.go(minutes=30)
    assert [call["id"] for call in clock.tick()] == [eggs["id"]]  # long done, and nobody was told
    assert clock.timers == [{**tea, "ends": None, "left": 300}]
    clock.more_timer(tea["id"], 60)
    clock.pause_timer(tea["id"])
    clock = again(tmp_path / "alarms.json", time)
    clock.tick()
    time.wall += 45  # the clock is put right: a timer counts real time
    clock.tick()
    time.go(seconds=350)
    clock.tick()
    assert clock.ringing is None
    time.go(seconds=10)
    clock.tick()
    assert clock.ringing == {"kind": "timer", "id": 1, "label": "Tea", "minute": None, "seconds": 360, "at": pytest.approx(time.wall)}
    for wrong in (0, -5, 10 ** 9):
        with pytest.raises(ValueError):
            clock.start_timer(wrong)
    with pytest.raises(ValueError, match="any more"):
        clock.remove_timer(99)


def test_a_broken_file_is_kept_aside(tmp_path, time, capsys):
    def one(**row):
        return json.dumps({"alarms": [{"id": 1, "minute": 450, "days": [1], **row}], "timers": [], "calls": []})

    for text in ("{", "[]", one(minute=9999), one(due="soon")):
        (tmp_path / "alarms.json").write_text(text)
        clock = again(tmp_path / "alarms.json", time)
        assert clock.lost and clock.alarms == [] and (tmp_path / "alarms.broken.json").read_text() == text
    clock.save({"minute": 450, "days": []})
    assert again(tmp_path / "alarms.json", time).alarms == clock.alarms and not again(tmp_path / "alarms.json", time).lost
    assert not list(tmp_path.glob("*.part"))


# -- the same ones on his phone (here a second Alarms plays the phone) ------------------------------


def what(clock):
    return sorted((row["minute"], row["days"], row["label"], row["on"], row["due"]) for row in clock.alarms)


@pytest.fixture
def phone(tmp_path, time):
    return again(tmp_path / "phone.json", time)


def test_what_is_set_on_one_is_on_the_other(clock, phone, time, swap):
    clock.save({"minute": 420, "days": [2], "label": "Class"})
    phone.save({"minute": 480, "days": []})
    swap(clock, phone, clock)
    assert what(clock) == what(phone) == [(420, [2], "Class", True, "2026-12-23T07:00"), (480, [], "", True, "2026-12-23T08:00")]
    time.go(seconds=5)
    mine = next(row for row in phone.alarms if row["minute"] == 420)
    phone.save({**mine, "minute": 390})
    clock.remove(next(row["id"] for row in clock.alarms if row["minute"] == 480))
    swap(phone, clock, phone)
    assert what(clock) == what(phone) == [(390, [2], "Class", True, "2026-12-23T06:30")]
    assert next(row["id"] for row in phone.alarms) == mine["id"]  # it stays the same one
    told = clock.told, phone.told
    swap(clock, phone, clock, phone)
    assert (clock.told, phone.told) == told  # they don't go on talking


def test_ringing_is_no_news_and_a_single_one_is_over_everywhere(clock, phone, time, swap, tmp_path):
    clock.save({"minute": 420, "days": []})
    clock.save({"minute": 421, "days": [2]})
    swap(clock, phone)
    told = clock.told
    time.go(hours=10)
    clock.tick()
    swap(clock, phone)  # this one rang a moment earlier
    assert clock.told == told and clock.ringing
    phone.tick()
    assert phone.ringing and [row["on"] for row in phone.alarms] == [False, True]
    time.go(hours=2)
    late = again(tmp_path / "new.json", time)
    swap(late)
    assert late.tick() == [] and late.ringing is None and what(late)[0] == (420, [], "", False, None)


def test_stopped_or_snoozed_on_one_is_on_the_other_too(clock, phone, time, swap):
    for minute in (420, 425):
        clock.save({"minute": minute, "days": []})
    swap(clock, phone)
    time.go(hours=10)
    clock.tick(), phone.tick()
    time.go(seconds=20)
    phone.snooze(9)
    swap(phone, clock)
    assert clock.tick() == [] and clock.ringing is None
    assert [row["minute"] for row in clock.shown()["items"] if row.get("snoozed")] == [420]
    time.go(minutes=5)
    clock.tick(), phone.tick()
    assert clock.ringing["minute"] == phone.ringing["minute"] == 425
    clock.stop()
    swap(clock, phone)
    phone.tick()
    assert phone.ringing is None and phone.next_ring() == clock.next_ring() == START.timestamp() + 10 * 3600 + 20 + 540  # the first one still comes back
    time.go(minutes=4)
    clock.tick(), phone.tick()
    assert clock.ringing["minute"] == phone.ringing["minute"] == 420
    time.go(seconds=5)
    phone.stop()
    swap(phone, clock)
    assert clock.tick() == [] and clock.ringing is None and clock.next_ring() is None


def test_a_snooze_he_calls_off_is_off_everywhere(clock, phone, time, swap):
    clock.save({"minute": 420, "days": []})
    swap(clock, phone)
    time.go(hours=10)
    clock.tick(), phone.tick()
    time.go(seconds=5)
    clock.snooze(9)
    swap(clock, phone)
    phone.tick()
    time.go(minutes=1)
    phone.save({**phone.alarms[0], "on": False})
    swap(phone, clock)
    clock.tick()
    assert clock.next_ring() is None and phone.next_ring() is None


def test_a_device_that_was_off_neither_rings_nor_complains_about_what_he_dealt_with(clock, phone, time, swap, tmp_path):
    clock.save({"minute": 420, "days": []})
    swap(clock, phone)
    time.go(hours=10)
    phone.tick()
    time.go(seconds=10)
    phone.stop()
    swap(phone)
    time.go(minutes=30)
    clock = again(tmp_path / "alarms.json", time)
    swap(clock)
    assert clock.tick() == [] and clock.ringing is None


def test_a_clock_that_ran_ahead_silences_nothing_to_come(clock, time):
    clock.save({"minute": 420, "days": list(range(7))})
    time.wall += 40 * 86400
    clock.tick()
    assert live(clock, time, days=1)[0]
    time.wall -= 40 * 86400
    clock.tick()
    assert len(live(clock, time, days=2)[0]) == 2


def test_the_same_one_set_on_both_becomes_one(clock, phone, time, swap):
    clock.save({"minute": 420, "days": [0, 1]})
    phone.save({"minute": 420, "days": [0, 1]})
    phone.save({"minute": 420, "days": [0, 1], "label": "School"})
    swap(clock, phone, clock, phone, clock)
    assert what(clock) == what(phone) and [row["label"] for row in clock.alarms] == ["", "School"]


def test_what_changes_while_an_answer_is_on_its_way_and_odd_rows(clock, time, swap):
    clock.save({"minute": 420, "days": []})
    sent, key = dict(clock.shared), clock.alarms[0]["key"]
    clock.save({**clock.alarms[0], "minute": 300})
    odd = {"new": {"minute": "soon", "changed": 5}, "wake": {"on": True, "changed": 5}, "mornings": {"days": [["someday", 1, ""]], "changed": 5},
           "quiet x": {"gone": True, "until": "late", "changed": 5}, "quiet y": {"gone": True, "until": "5", "changed": 5}, "old": {"gone": True, "changed": "5"}, "other": {"what": "is this", "changed": 5}, "worse": 5}
    clock.take(sent, {key: {**sent[key], "minute": 500, "changed": 10 ** 15}, **odd})
    assert [row["minute"] for row in clock.alarms] == [300] and not set(odd) & set(clock.shared)
    clock.save({"minute": 600, "days": []})
    assert not set(odd) & set(clock.shared)  # what isn't understood is never told to be gone
    for days in ([[None, 420, ""]], [["2026-12-24", "420", ""]], [["2026-12-24", 1440, ""]], [["2026-12-24", 420]], 7):
        clock.take(clock.shared, {"mornings": {"days": days, "changed": 5}, "wake": {"on": True, "skip": [], "changed": 5}})
        assert clock.tick() == [] and "mornings" not in clock.shared, days


def test_older_alarms_are_told_and_a_restart_tells_nothing_new(clock, time, tmp_path):
    clock.save({"minute": 420, "days": []})
    data = json.loads((tmp_path / "alarms.json").read_text())
    clock = again(tmp_path / "alarms.json", time)
    assert clock.told == 0 and clock.shared == data["shared"]
    for row in data["alarms"]:
        del row["key"]
    (tmp_path / "alarms.json").write_text(json.dumps({key: data[key] for key in ("alarms", "timers", "calls")}))
    clock = again(tmp_path / "alarms.json", time)
    assert clock.told == 1 and again(tmp_path / "alarms.json", time).alarms[0]["key"] == clock.alarms[0]["key"]


def test_his_calendar_wakes_him_here_too(clock, phone, time, swap, tmp_path):
    days = [["2026-12-23", 420, "Class at 08:00"], ["2026-12-24", 570, "Study group at 10:30"], ["2026-12-25", 420, "Class at 08:00"], ["2026-12-27", 480, "Nothing planned"]]
    phone._tell("wake", {"on": True, "before": 60, "free": None, "skip": []})
    phone._tell("mornings", {"days": days})
    swap(phone, clock)
    clock.save({"minute": 1000, "days": []})
    assert [(row["minute"], row["label"], row["on"]) for row in clock.alarms if row["id"] < 0] == [(420, "Class at 08:00", True), (570, "Study group at 10:30", True), (420, "Class at 08:00", True)]
    second = next(row for row in clock.shown()["items"] if row["minute"] == 570)
    clock.save({**second, "on": False})
    swap(clock, phone)
    assert phone.shared["wake"]["skip"] == ["2026-12-24"] and [row["on"] for row in phone.alarms if row["id"] < 0] == [True, False, True]
    clock.remove(-1 * datetime(2026, 12, 25).toordinal())
    clock.save({**second, "on": True})
    swap(clock, phone)
    assert phone.shared["wake"]["skip"] == ["2026-12-25"]
    time.go(hours=10)
    told = clock.told
    clock.tick()
    assert clock.ringing["label"] == "Class at 08:00" and clock.told == told  # that it rang is no news
    phone._tell("mornings", {"days": [["2026-12-23", 423, "Class at 08:03"], *days[1:]]})
    phone._quiet(["wake"], None)
    swap(phone, clock)
    assert clock.tick() == [] and clock.ringing is None
    assert live(clock, time, minutes=10) == ([], [])  # once a morning
    clock = again(tmp_path / "alarms.json", time)
    assert live(clock, time, days=5)[0] == ["Wed 16:40", "Thu 09:30", "Sun 08:00"]


# -- in Nova's window -----------------------------------------------------------------------------

from client import app, phrases, sounds, window  # noqa: E402
from client.api import DeskmateError  # noqa: E402
from client.cards import Cards  # noqa: E402

from test_desktop_talk import call  # noqa: E402,F401 - shared fixtures
from test_desktop_window import ask, nova  # noqa: E402,F401


class Corner:
    """Stands in for the cards on the screen."""

    def __init__(self):
        self.open = {}

    def show(self, key, rank, **content):
        self.open[key] = content

    def close(self, key):
        self.open.pop(key, None)

    def lift(self, key):
        pass

    redress = lift

    def press(self, key, label):
        next(action for name, action, _main in self.open[key]["buttons"] if name == label)()


@pytest.fixture
def desk(nova, time, monkeypatch):  # noqa: F811
    """Nova's window with a made-up clock. `desk.heard` is every sound that would have been made."""
    heard = []
    monkeypatch.setattr(sounds, "play", lambda path, loop=False: heard.append((path.stem, loop)))
    monkeypatch.setattr(sounds, "stop", lambda: heard.append("quiet"))
    monkeypatch.setattr(app, "Waker", lambda: type("Waker", (), {"arm": lambda self, at: setattr(self, "at", at), "hold": lambda self, on: setattr(self, "held", on)})())
    monkeypatch.setattr(app, "Alarms", lambda path: again(path, time))
    nova.root.bell = lambda: heard.append("bell")
    nova.root.after = lambda *_: "after#0"  # the test decides when time passes
    nova.client.alarms = lambda rows: (_ for _ in ()).throw(DeskmateError("away"))
    nova.cards, nova.heard = Corner(), heard
    nova._start_alarms()
    heard.clear()
    return nova


def later(desk, time, **long):
    time.go(**long)
    desk._tick_alarms()


def test_the_page_sets_alarms_and_timers(desk, time):
    alarm = ask(desk, "saveAlarm", alarm={"minute": 450, "days": [2], "label": "Class", "on": True, "date": None})
    assert alarm == {"id": 1, "minute": 450, "days": [2], "label": "Class", "on": True, "date": None}
    assert desk._known["alarms"]["next"]["label"] == "Class" and desk.waker.at == START.timestamp() + 10.5 * 3600
    with pytest.raises(ValueError):
        ask(desk, "saveAlarm", alarm={"minute": -5})
    ask(desk, "removeAlarm", id=1)
    assert desk._known["alarms"]["items"] == [] and desk.waker.at is None
    timer = ask(desk, "startTimer", seconds=600, label="Tea")
    ask(desk, "pauseTimer", id=timer["id"])
    ask(desk, "moreTimer", id=timer["id"], seconds=60)
    assert desk._known["timers"] == [{"id": 1, "label": "Tea", "seconds": 660, "ends": None, "left": 660.0}]
    ask(desk, "removeTimer", id=1)
    assert desk._known["timers"] == []
    ask(desk, "trySound", name="bells")
    assert desk.heard == [("bells", False)]
    with pytest.raises(ValueError):
        ask(desk, "trySound", name="../nope")
    values = ask(desk, "set", key="alarm_sound", value="pulse")
    assert (values["alarm_sound"], values["alarm_voice"], values["alarm_wake"], values["snooze_minutes"]) == ("pulse", True, True, 9)
    with pytest.raises(ValueError):
        ask(desk, "set", key="alarm_sound", value="siren")


def test_it_rings_is_snoozed_and_stopped_from_everywhere(desk, time):
    said = []
    desk.voice = type("Voice", (), {"busy": False, "error": None, "say": lambda _s, line: said.append(line), "hush": lambda _s: None,
                                    "missing": lambda _s, _lines: [], "prepare": lambda _s, _line: None})()
    desk.speak_var.set(False)  # muted, but this was asked for
    ask(desk, "saveAlarm", alarm={"minute": 1261, "days": [], "label": "Class"})
    later(desk, time, minutes=1)
    assert desk.heard[-1] == ("chime", True) and desk.waker.held
    assert desk.voice.volume == 100  # wherever the slider stands
    assert desk._known["ringing"] == {"kind": "alarm", "id": 1, "label": "Class", "minute": 1261, "snooze": 9}
    assert desk.cards.open[("ring",)]["big"] == "21:01" and desk.cards.open[("ring",)]["text"] == "Class"
    desk._next_line = 0
    later(desk, time, seconds=1)
    assert said == ["It's nine oh one."]
    with pytest.raises(ValueError):
        ask(desk, "trySound", name="bells")
    desk.cards.press(("ring",), "Snooze 9 min")
    assert not desk.cards.open and desk._known["ringing"] is None and desk.heard[-1] == "quiet" and not desk.waker.held
    assert desk.voice.volume == 60
    later(desk, time, minutes=9)
    ask(desk, "snoozeRinging", minutes=5)
    later(desk, time, minutes=5)
    assert desk.ask("snooze") and desk.chat.items[-1]["text"] == "Okay, 9 minutes more."
    later(desk, time, minutes=9)
    assert desk._rung and desk.ask("stop") and not desk._rung
    assert [item["who"] for item in desk.chat.items] == ["you", "mate"] * 2 and desk.client.asked == []
    ask(desk, "startTimer", seconds=60)
    later(desk, time, seconds=61)
    assert desk.cards.open[("ring",)]["big"] == "1 min" and desk._known["ringing"]["snooze"] == 1
    ask(desk, "stopRinging")
    assert not desk.cards.open and not desk._known["timers"]


def test_in_a_talk_she_waits_for_your_stop_and_hears_it(desk, time, call):  # noqa: F811
    desk.voice.missing = lambda _lines: []
    ask(desk, "startTimer", seconds=60)
    later(desk, time, seconds=61)
    desk._next_line = 0
    call(began=None)
    later(desk, time, seconds=1)
    assert desk._rung and desk.voice.lines == []  # you are speaking
    call(said="stop")
    assert desk._rung is None and desk.voice.lines == ["Got it."]
    desk.voice.speak()
    desk.voice.done()
    assert call()["state"] == "listening"


def test_a_click_on_her_is_for_the_alarm_while_it_rings(desk, time, monkeypatch):
    from test_desktop_pet import at
    monkeypatch.setattr(app.desktop, "work_area", lambda *_: (0, 0, 1600, 900))
    desk.client = None  # nothing to look at meanwhile
    desk.show_pet()
    try:
        ask(desk, "startTimer", seconds=60)
        later(desk, time, seconds=61)
        for typing in (False, True):  # the second click is an ordinary one again
            desk.pet._down(at(500, 500))
            desk.pet._up(at(500, 500))
            assert desk._rung is None and desk.pet._typing() is typing
        desk.root.update()  # now she is really there
        right, bottom = desk._card_corner(392)
        assert right < desk.pet.x + 60 and bottom == 888  # beside her, not over her
    finally:
        desk.pet.destroy()


def test_slept_through_is_told_once(desk, time, monkeypatch):
    ask(desk, "saveAlarm", alarm={"minute": 1290, "days": []})
    later(desk, time, hours=3)
    later(desk, time, seconds=1)
    assert [item["text"] for item in desk.chat.items] == [desk.cards.open[("missed",)]["text"]]
    assert desk.chat.items[0]["text"].startswith("You slept through ") and desk.heard == []
    desk.cards.press(("missed",), "Okay")
    assert not desk.cards.open


def test_closing_the_window_never_silences_an_alarm(desk):
    quits, desk.quit = [], lambda: quits.append(1)
    desk.client = None  # signed out, or the home server is off: no figure on the desktop that could stay
    ask(desk, "saveAlarm", alarm={"minute": 450, "days": []})
    desk.show_window()
    desk.close_window()
    assert not quits and desk.root.state() == "withdrawn"
    ask(desk, "removeAlarm", id=1)
    desk.close_window()
    assert quits == [1]


def test_closing_her_with_an_alarm_set_asks_first(desk, monkeypatch):
    quits, said, desk.quit = [], [], lambda: quits.append(1)
    monkeypatch.setattr(desk, "pet", SimpleNamespace(say=lambda *_words, **more: said.append(more)))
    ask(desk, "saveAlarm", alarm={"minute": 450, "days": []})
    desk.ask_quit()
    assert not quits and said[-1]["button"] == "Close anyway"
    said[-1]["on_click"]()
    ask(desk, "removeAlarm", id=1)
    desk.ask_quit()
    assert quits == [1, 1] and len(said) == 1


def test_a_file_that_is_busy_is_tried_again_and_a_broken_one_is_told(desk, time, monkeypatch, tmp_path):
    waits, busy = [], iter([OSError("busy"), OSError("busy")])

    def alarms(path):
        for error in busy:
            raise error
        return again(path, time)

    monkeypatch.setattr(app, "Alarms", alarms)
    monkeypatch.setattr(desk.root, "after", lambda wait, do, *args: waits.append((wait, do, *args)) or "after#0")
    (tmp_path / "alarms.json").write_text("{")
    desk.alarms = None
    desk._start_alarms()
    while desk.alarms is None:  # as long as it takes, less and less often
        _wait, do, *args = waits.pop()
        do(*args)
    assert "set them again" in desk.cards.open[("missed",)]["text"]


def test_an_alarm_that_only_speaks_gets_its_chime_when_nobody_hears_her(desk, time):
    said = []
    desk.voice = type("Voice", (), {"busy": True, "error": None, "say": lambda _s, line: said.append(line), "hush": lambda _s: None,
                                    "missing": lambda _s, _lines: [], "prepare": lambda _s, _line: None})()
    app.save_config(alarm_sound="voice", snooze_minutes="soon")  # and nonsense in the file must not come before the sound
    ask(desk, "startTimer", seconds=60)
    later(desk, time, seconds=61)
    assert said and ("chime", True) not in desk.heard
    desk._on_play("a line", None)
    desk._ring_on()
    assert ("chime", True) not in desk.heard  # she was heard just now
    desk._spoke -= 30  # stuck
    desk._ring_on()
    desk._ring_on()
    assert desk.heard.count(("chime", True)) == 1
    ask(desk, "stopRinging")
    ask(desk, "saveAlarm", alarm={"minute": 1262, "days": [], "label": ""})
    app.save_config(alarm_sound="siren")
    with pytest.raises(ValueError):
        later(desk, time, minutes=1)
    assert desk.heard[-1] == ("chime", True)


def test_a_sound_goes_on_trying_until_it_is_heard(tmp_path, monkeypatch):
    told, made, halt = [], [], threading.Event()

    def tell(command):
        told.append(command)
        if len([line for line in told if line.startswith("open")]) < 4:
            raise OSError("the speakers are still asleep")
        if command.startswith("play"):
            halt.set()

    monkeypatch.setattr(sounds, "_tell", tell)
    monkeypatch.setattr(sounds, "make", lambda path: made.append(path.stem))
    monkeypatch.setattr(sounds, "AGAIN", 0)
    (tmp_path / "chime.wav").write_bytes(b"broken")
    sounds._run(tmp_path / "chime.wav", False, halt)  # just a try-out: once
    assert sounds.broken and len(told) == 1 and not made
    sounds._run(tmp_path / "chime.wav", True, halt)
    assert not sounds.broken and halt.is_set() and made == ["chime"]  # made afresh once: it might have been the file
    names = [line.split()[-1] for line in told if line.startswith("open")]
    assert len(set(names[1:])) == 3  # one that couldn't be closed must not be in the way


def test_what_was_slept_through_leaves_yesterdays_chat_alone(desk, time):
    client, desk.client = desk.client, None  # not signed in yet
    ask(desk, "saveAlarm", alarm={"minute": 1261, "days": [], "label": ""})
    later(desk, time, hours=2)
    assert ("missed",) in desk.cards.open and not desk.chat.bubbles
    desk.client = client
    desk._show_history([{"role": "user", "content": "hello"}])
    assert [item["text"] for item in desk.chat.items] == ["hello"]


def test_what_he_types_about_alarms_never_reaches_the_server(desk, time):
    SAID.update({"wake me at 7:30": {"do": "alarm", "minute": 450, "days": [], "date": None, "label": "", "say": "Fine. 7:30."},
                 "10 min pasta": {"do": "timer", "seconds": 600, "label": "pasta", "say": "Ten minutes."},
                 "alarms?": {"do": "list", "what": "alarm"}, "timers?": {"do": "list", "what": "timer"},
                 "not 8": {"do": "cancel", "what": "alarm", "minute": 480, "all": False}, "no alarm": {"do": "cancel", "what": "alarm", "minute": None, "all": False},
                 "no timers": {"do": "cancel", "what": "timer", "minute": None, "all": True}})

    def told(text):
        assert desk.ask(text)
        return desk.chat.items[-1]["text"]
    assert told("wake me at 7:30") == "Fine. 7:30." == told("wake me at 7:30") and len(desk.alarms.alarms) == 1
    SAID["friday"] = {**SAID["wake me at 7:30"], "date": "2026-12-25"}
    told("friday")
    assert [row["date"] for row in desk.alarms.alarms] == [None, "2026-12-25"]  # another day is another alarm
    desk.alarms.remove(2)
    assert told("10 min pasta") == "Ten minutes." and told("timers?") == "Pasta: 10 min left."
    assert told("alarms?") == "Next alarm: 2026-12-23T07:30."
    assert told("not 8") == "There's no alarm at 8:00."
    desk.alarms.save({"minute": 1200, "days": [0]})
    assert told("not 8") == "Okay. 20:00 is off." and told("no alarm") == "Okay. 7:30 is off."
    assert told("no alarm") == "There's no alarm to turn off." and told("no timers") == "Okay. No more timers." and desk.alarms.timers == []
    assert desk.client.asked == []
    asked = []
    desk._converse = lambda message, *_, **more: asked.append(message) or True
    assert desk.ask("hey nova") and desk.ask("(wake me at 7:30)") and asked == ["hey nova", "(wake me at 7:30)"]


def test_reminders_get_cards_but_an_old_pile_is_not_read_out(desk, monkeypatch):
    import time as real
    spoken, now = [], real.time()
    desk.speak = spoken.append
    notes = [{"id": n, "reminder_id": n, "message": f"Line {n}", "created_at": now - 90000 + n} for n in range(8, 0, -1)]
    desk._show_notifications(notes)
    assert list(desk.cards.open) == [("due", 8), ("due", 7), ("due", 6), ("rest",)] and desk.cards.open[("rest",)]["title"] == "5 older reminders"
    assert spoken == [] and desk.chat.items == [] and desk.heard == []
    fresh = {"id": 9, "reminder_id": 90, "message": "Stretch, okay?", "created_at": now}
    for _ in range(2):
        desk._show_notifications([fresh, *notes])
    assert spoken == ["Stretch, okay?"] and desk.chat.items[-1]["label"] == "Nova · reminder" and desk.heard == ["bell"]
    desk.client.asked.clear()
    monkeypatch.setattr(type(desk.client), "reminder", lambda self, number: self.asked.append(("reminder", number)) or {"title": "Stretch"}, raising=False)
    desk.cards.press(("due", 9), "In 10 min")
    assert desk.client.asked == [("reminder", 90), ("add_reminder", "Stretch", 10), ("dismiss", 9)]
    desk.cards.press(("due", 8), "Done")
    assert desk.client.asked[-1] == ("dismiss", 8) and ("due", 5) in desk.cards.open
    desk._show_notifications([note for note in notes if note["id"] not in (8, 7)])  # 7 was dealt with on the phone
    assert ("due", 7) not in desk.cards.open
    desk.cards.press(("rest",), "Clear them")
    assert ("rest",) not in desk.cards.open and desk.client.asked[-1] == ("dismiss", 1)


def test_reminders_from_the_page_are_done_moved_and_repeated(desk):
    desk._reminders = [{"id": 1, "title": "Meds", "next_due": 1000.0, "interval_seconds": 86400}, {"id": 2, "title": "Mom", "next_due": 1000.0, "interval_seconds": None}]
    changes = []
    desk.client.change_reminder = lambda number, **change: changes.append((number, change))
    ask(desk, "doneReminder", id=1)
    ask(desk, "doneReminder", id=2)
    ask(desk, "moveReminder", id=2, minutes=5)
    assert changes == [(1, {"next_due": 87400.0}), (2, {"status": "done"}), (2, {"in_seconds": 300.0})]
    ask(desk, "addReminder", title="Water", minutes=10, every=3600)
    assert desk.client.asked[-1] == ("add_reminder", "Water", 10.0, 60.0)
    with pytest.raises(ValueError, match="passed"):
        ask(desk, "moveReminder", id=2, at="2020-01-01T10:00")


def test_times_in_her_words():
    assert [phrases.spoken(minute) for minute in (450, 480, 485, 0, 720, 1261, 15)] == [
        "seven thirty", "eight o'clock", "eight oh five", "midnight", "noon", "nine oh one", "twelve fifteen"]
    assert [phrases.clock(minute, False) for minute in (0, 725, 1140)] == ["12:00 am", "12:05 pm", "7:00 pm"]
    assert [phrases.span(seconds) for seconds in (40, 600, 3900, 7200)] == ["40 s", "10 min", "1 h 5 min", "2 h"]


def test_cards_draw_stack_and_answer(tmp_path):
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no display")
    root.withdraw()
    pressed = []
    cards = Cards(root, lambda _width: (-3000, -3000), lambda: tmp_path / "nobody.png")  # where nobody sees it
    try:
        cards.show("old", 1, title="Nova", text="word " * 200, buttons=[("Done", lambda: pressed.append("done"), True)], close=lambda: pressed.append("close"))
        cards.show("ring", 9, title="Alarm", big="7:30 pm", text="Class", buttons=[("Snooze", lambda: None, False), ("Stop", lambda: None, True)])
        root.update()
        old, ring = cards.open["old"], cards.open["ring"]
        assert ring.y + ring.size[1] == -3000 and old.y + old.size[1] < ring.y and old.size[1] < 200
        for tag in ("button0", "close"):
            x0, y0, x1, y1 = old.canvas.bbox(tag)
            old.canvas.event_generate("<Motion>", x=(x0 + x1) // 2, y=(y0 + y1) // 2)
            for kind in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                old.canvas.event_generate(kind, x=(x0 + x1) // 2, y=(y0 + y1) // 2)
        assert pressed == ["done", "close"]
        cards.close("ring")
        cards.redress()
        assert old.y + old.size[1] == -3000 and list(cards.open) == ["old"]
    finally:
        root.destroy()


def test_the_window_swaps_alarms_quietly(desk, time, monkeypatch):
    asked, answer = [], {}
    desk.client.alarms = lambda rows: asked.append(rows) or {**rows, **answer}
    tick, now = lambda: later(desk, time, seconds=1), [app.time.monotonic() + 100]
    monkeypatch.setattr(app.time, "monotonic", lambda: now[0])
    tick(), tick()
    assert asked == [{}] and desk.alarms_shared
    desk.do_saveAlarm({"alarm": {"minute": 1261, "days": [], "on": True}})
    tick(), tick()
    assert len(asked) == 2 and len(asked[1]) == 1  # a change goes out at once
    answer["n"] = {"minute": 1290, "days": [], "label": "Gym", "on": True, "date": "2026-12-22", "changed": 5}
    now[0] += 31
    tick()
    assert len(asked) == 3 and [row["label"] for row in desk.alarms.alarms] == ["", "Gym"]
    later(desk, time, minutes=1)
    assert desk.alarms.ringing["minute"] == 1261
    tick()
    key = desk.alarms.alarms[0]["key"]
    answer[f"quiet {key}"] = {"gone": True, "until": None, "changed": int(time.wall * 1000)}  # he stopped it on his phone
    now[0] += 2
    tick(), tick()
    assert desk.alarms.ringing is None and "ring" not in str(desk.cards.open)
    desk.client.alarms = lambda rows: (_ for _ in ()).throw(DeskmateError("away"))
    now[0] += 31
    tick()
    assert not desk.alarms_shared and len(desk.alarms.alarms) == 2
    desk.client = None
    now[0] += 31
    tick()


def test_the_library_counts_like_the_stand_in():
    """Every test above trusts `think`; the real thing has to agree, above all that `next` is never this very minute."""
    from client.native import model
    data = {"items": [{"id": n, "minute": minute, "days": days, "label": "", "on": on, "date": date} for n, (minute, days, on, date) in enumerate((
        (449, [], True, None), (450, [], True, None), (450, [1], True, None), (451, [], True, None), (460, [0, 4], True, None),
        (470, [], True, "2026-12-24"), (480, [0, 1, 2, 3, 4, 5, 6], False, None)), 1)], "now": "2026-12-22T07:30", "clock24": True}
    try:
        real = model("alarms", data)
    except (OSError, ValueError):
        pytest.skip("this library knows no alarms yet")
    assert [(item["id"], item["next"]) for item in real["items"]] == [(item["id"], item["next"]) for item in think("alarms", data)["items"]]
    assert real["next"]["id"] == 4 and real["summary"]
    said = {"now": "2026-12-22T07:30", "clock24": True, "ringing": False}
    assert model("clock", {**said, "text": "how was your day?"}) is None
    wish = model("clock", {**said, "text": "wake me up at 6:45"})
    assert (wish["do"], wish["minute"]) == ("alarm", 405) and wish["say"]
    assert model("clock", {**said, "text": "stop", "ringing": True})["do"] == "stop"
