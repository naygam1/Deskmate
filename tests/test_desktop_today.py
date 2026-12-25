"""The Today panel and her morning hello come from the real lists, worked out locally."""
from datetime import date, datetime

from client import today
from client.app import when_text

NOW = datetime(2026, 12, 11, 9, 0)


def routine(**changes):
    return {"title": "Class", "start": "10:00", "end": "11:30", "repeat": "Once",
            "first": "2026-12-11", **changes}


def test_routines_repeat_like_the_server():
    assert today.happens_on(routine(), date(2026, 12, 11))
    assert not today.happens_on(routine(), date(2026, 12, 12))
    assert today.happens_on(routine(repeat="Daily", first="2026-12-01"), date(2026, 12, 11))
    assert today.happens_on(routine(repeat="Weekly", first="2026-12-04"), date(2026, 12, 11))
    assert not today.happens_on(routine(repeat="Weekly", first="2026-12-05"), date(2026, 12, 11))
    assert not today.happens_on(routine(first="2026-12-20", repeat="Daily"), date(2026, 12, 11))
    assert not today.happens_on({"title": "broken"}, date(2026, 12, 11))


def test_today_keeps_only_the_rest_of_today_in_order():
    due = lambda h, m=0, d=11: datetime(2026, 12, d, h, m).timestamp()
    reminders = [{"title": "Call mom", "next_due": due(18)}, {"title": "Tomorrow", "next_due": due(9, d=12)},
                 {"title": "Coffee", "next_due": due(9, 30)}, {"bad": 1}]
    routines = [routine(), routine(title="Over", start="07:00", end="08:00")]
    assert today.todays(reminders, routines, NOW) == [
        ("09:30", "Coffee", "reminder"), ("10:00", "Class", "plan"), ("18:00", "Call mom", "reminder")]


def test_brief_is_short_and_in_character():
    assert today.brief([], NOW).startswith("Good morning.")
    line = today.brief([("09:30", "Coffee", "reminder"), ("10:00", "Class", "plan")], NOW)
    assert "Coffee at 09:30 and Class at 10:00" in line
    many = [(f"1{i}:00", f"T{i}", "plan") for i in range(6)]
    assert "plus 2 more" in today.brief(many, datetime(2026, 12, 11, 20))


def test_when_text_reads_naturally():
    now = datetime(2026, 12, 11, 23, 0).timestamp()
    assert when_text(now + 25 * 60, now) == "in 25 min · 23:25"
    assert when_text(now + 60 * 60, now) == "tomorrow 00:00"
    assert when_text(datetime(2026, 12, 11, 23, 59).timestamp() + 0, datetime(2026, 12, 11, 9).timestamp()) == "today 23:59"
    assert when_text(datetime(2026, 12, 20, 8, 0).timestamp(), now).endswith("08:00")
