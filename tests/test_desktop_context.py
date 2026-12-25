"""Activity context, check-ins and moving files."""

import random
from datetime import datetime

from client import remarks
from client.checkins import GAPS, LINES, CheckIns, in_quiet_hours
from client.context import Context, kind_of, thing
from client.control import Control

from test_desktop_control import Fake


def test_websites_from_tab_titles():
    from client.context import site_of

    assert kind_of("brave.exe", "lofi beats - YouTube - Brave") == "watching videos"
    assert site_of("brave.exe", "r/anime - Reddit - Brave") == "Reddit"
    assert site_of("brave.exe", "My YouTube notes.txt - Notepad") == ""
    assert site_of("notepad.exe", "YouTube - Notepad") == ""


def test_kinds():
    assert kind_of("Code.exe", "main.py") == "coding"
    assert kind_of("brave.exe", "lofi - YouTube") == "watching videos"
    assert kind_of("Zoom.exe", "Zoom Meeting") == "call"


def make(at=datetime(2026, 11, 30, 14, 0)):
    now = [1000.0]
    ctx = Context(clock=lambda: now[0])
    checks = CheckIns(clock=lambda: now[0], today=lambda: at)

    def tick(seconds=30, app="Code.exe", title="main.py", idle=10, busy=False):
        now[0] += seconds
        ctx.update(app, title, idle, busy)
        return checks.consider(ctx)

    return now, ctx, checks, tick


def test_excluded_and_private_windows_are_invisible():
    _, ctx, _, tick = make()
    ctx.excluded = {"secret.exe"}
    tick(app="secret.exe")
    assert ctx.note() == ""
    tick(app="brave.exe", title="My Bank - Log in")
    assert ctx.note() == "" and "brave" not in ctx.usage


def test_comments_on_new_things_and_less_on_old_ones(monkeypatch):
    monkeypatch.setattr(random, "uniform", lambda low, high: 1.0)  # the average pace
    now, ctx, checks, tick = make()
    assert tick() is None
    same = [tick(60) for _ in range(60)]
    assert 2 <= sum(map(bool, same)) <= 7 and {x for x in same if x} == {"coding", "break"}
    new = [tick(60, app="Spotify.exe", title=f"song {'abcdefghij'[n // 6]}") for n in range(60)]
    assert sum(map(bool, new)) > sum(map(bool, same))  # something new catches her eye sooner


def test_never_while_typing_in_calls_games_or_away():
    _, ctx, checks, tick = make()
    tick()
    checks._last -= 10 * GAPS["normal"]
    assert tick(idle=1) is None and tick(busy=True) is None
    assert tick(app="Zoom.exe", title="Zoom Meeting") is None
    assert tick(app="brave.exe", title="My Bank - Log in") is None
    assert tick(app="explorer.exe", title="Documents") is None
    assert tick(idle=600) is None and ctx.away
    checks.level = "off"
    assert tick() is None


def test_watching_a_video_is_not_being_away():
    _, ctx, checks, tick = make()
    video = dict(app="brave.exe", title="(2) Restoring a rusty katana - YouTube - Brave")
    tick(**video)
    said = [tick(60, idle=60 * n, **video) for n in range(1, 19)]
    assert any(said) and not ctx.away
    tick(60, idle=1300, **video)
    assert ctx.away


def test_welcome_back():
    _, _, checks, tick = make()
    tick()
    tick(1500, idle=1500)
    assert tick(idle=1) == "back"
    assert checks.line("back") in LINES["back"] and checks.line("chatting") == ""
    assert checks.line("shopping") in LINES["shopping"]


def test_story_tells_what_came_before_and_hides_private_things():
    _, ctx, _, tick = make()
    assert thing("brave.exe", "(2) lofi beats - YouTube - Brave") == "YouTube: 'lofi beats'"
    tick(app="blender.exe", title="donut.blend - Blender")
    tick(600, app="blender.exe", title="* donut.blend - Blender")  # unsaved now, still the same thing
    tick(app="brave.exe", title="My Bank - Log in")
    assert ctx.story() == ""
    tick(app="brave.exe", title="lofi beats - YouTube - Brave")
    assert ctx.story().startswith("Right now: YouTube: 'lofi beats', just opened.\nBefore that: blender")
    assert "Bank" not in ctx.story()


def test_dull_remarks_are_thought_over():
    class Model:
        answers = ["Hmph. Still on that donut, are ya?", "How's it going?", "Sprinkles next, right?", "Donuts for hours? Drink some water.",
                   '"That glaze looks good enough to eat."']

        def complete(self, system, turns, **options):
            self.last = turns[-1]["content"]
            return self.answers.pop(0)

    model = Model()
    past = [("Right now: blender.", "Sprinkles are the hard part, ya know.")]
    said = remarks.think(model, "Right now: blender: 'donut.blend', for 9 minutes.", "making art", past)
    assert said == "That glaze looks good enough to eat." and "donut.blend" in model.last
    model.answers = ["Still on it?"] * remarks.TRIES
    assert remarks.think(model, "", "late", past) == "" and "bedtime" in model.last


def test_quiet_hours():
    assert in_quiet_hours("00:30-08:00", datetime(2026, 1, 1, 1, 0))
    assert in_quiet_hours("22:00-07:00", datetime(2026, 1, 1, 23, 0))
    assert not in_quiet_hours("00:30-08:00", datetime(2026, 1, 1, 12, 0))
    assert not in_quiet_hours("nonsense", datetime(2026, 1, 1, 12, 0))


def test_move_asks_and_never_overwrites(tmp_path):
    fake = Fake(tmp_path)
    control = Control(fake)
    docs, desk = fake.folders["documents"], fake.folders["desktop"]
    (desk / "essay.txt").write_text("a")
    (docs / "School").mkdir()
    asked = control.handle("move essay.txt to School folder in documents")
    assert asked.confirm and (desk / "essay.txt").exists()
    control.handle("yes")
    assert (docs / "School" / "essay.txt").read_text() == "a"
    (desk / "essay.txt").write_text("b")
    reply = control.handle("move essay.txt to documents")
    assert reply is not None and (docs / "School" / "essay.txt").read_text() == "a"
