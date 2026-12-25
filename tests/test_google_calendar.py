"""Google calendars through their secret address: what a real file holds, linking one, and being without internet."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLLM, make_brain, make_settings
from server.main import create_app
from server.schedule import google_calendar
from server.schedule.google_calendar import GoogleCalendar, events_of

NOW = datetime(2026, 3, 2, 8)
HEAD = b"""BEGIN:VCALENDAR
PRODID:-//Google Inc//Google Calendar 70.9054//EN
VERSION:2.0
X-WR-CALNAME:Nina\\, private
X-WR-TIMEZONE:Europe/Berlin
BEGIN:VTIMEZONE
TZID:Europe/Berlin
BEGIN:STANDARD
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
END:STANDARD
END:VTIMEZONE
"""


def calendar(*events: bytes) -> bytes:
    """As Google sends it, with Windows line ends."""
    body = b"".join(b"BEGIN:VEVENT\n" + event.strip() + b"\nEND:VEVENT\n" for event in events)
    return (HEAD + body + b"END:VCALENDAR\n").replace(b"\n", b"\r\n")


def berlin(*at) -> tuple[str, str]:
    """That time in Berlin, by the clock of the PC this runs on."""
    here = datetime(*at, tzinfo=ZoneInfo("Europe/Berlin")).astimezone()
    return here.date().isoformat(), here.strftime("%H:%M")


SERIES = (b"""DTSTART;TZID=Europe/Berlin:20260105T090000
DTEND;TZID=Europe/Berlin:20260105T103000
RRULE:FREQ=WEEKLY;UNTIL=20260406T215959Z;BYDAY=MO
EXDATE;TZID=Europe/Berlin:20260309T090000
UID:math@google.com
SUMMARY:Math
BEGIN:VALARM
TRIGGER:-P0DT0H10M0S
DTSTART:19990101T000000Z
SUMMARY:Alarm notification
END:VALARM""", b"""DTSTART;TZID=Europe/Berlin:20260317T140000
DTEND;TZID=Europe/Berlin:20260317T150000
RECURRENCE-ID;TZID=Europe/Berlin:20260316T090000
UID:math@google.com
SUMMARY:Math\\, moved""", b"""DTSTART;TZID=Europe/Berlin:20260323T090000
DTEND;TZID=Europe/Berlin:20260323T103000
RECURRENCE-ID:20260323T080000Z
STATUS:CANCELLED
UID:math@google.com
SUMMARY:Math""")


def test_a_series_with_changes_shows_on_the_right_days_and_clocks():
    found = events_of(calendar(*SERIES), NOW)
    assert sorted((row["title"], row["first"], row["start"]) for row in found) == sorted([
        *(("Math", *berlin(2026, *day, 9)) for day in ((2, 2), (2, 9), (2, 16), (2, 23), (3, 2), (3, 30), (4, 6))),  # summer time began in between
        ("Math, moved", *berlin(2026, 3, 17, 14))])
    assert all(row["source"] == "google" and row["id"] == 0 and row["repeat"] == "Once" and not row["all_day"] for row in found)


def test_whole_days_nights_and_months():
    trip = events_of(calendar(b"DTSTART;VALUE=DATE:20260306\nDTEND;VALUE=DATE:20260308\nUID:1\nSUMMARY:Trip"), NOW)
    assert [(row["first"], row["start"], row["end"], row["all_day"]) for row in trip] == [("2026-03-06", "00:00", "23:59", True), ("2026-03-07", "00:00", "23:59", True)]
    party = events_of(calendar(b"DTSTART:20260303T220000\nDURATION:PT4H30M\nUID:2\nSUMMARY:Party"), NOW)  # no time zone: the clock on the wall
    assert [(row["first"], row["start"], row["end"]) for row in party] == [("2026-03-03", "22:00", "00:00"), ("2026-03-04", "00:00", "02:30")]
    rent = events_of(calendar(b"DTSTART;VALUE=DATE:20250131\nRRULE:FREQ=MONTHLY;BYDAY=-1FR\nUID:3\nSUMMARY:Rent"), NOW)
    assert [row["first"] for row in rent] == ["2026-01-30", "2026-02-27", "2026-03-27", "2026-04-24", "2026-05-29", "2026-06-26", "2026-07-31", "2026-08-28"]
    flight = events_of(calendar(b"DTSTART;TZID=Europe/Berlin:20260310T100000\nDTEND;TZID=America/New_York:20260310T130000\nUID:4"), NOW)
    assert (flight[0]["title"], flight[0]["first"], flight[0]["start"]) == ("Untitled event", *berlin(2026, 3, 10, 10))
    begin = datetime(2026, 3, 10, 10, tzinfo=ZoneInfo("Europe/Berlin"))
    assert flight[-1]["end"] == (begin + timedelta(hours=8)).astimezone().strftime("%H:%M")


def test_one_odd_event_costs_only_itself():
    found = events_of(calendar(b"DTSTART:tomorrow\nUID:1\nSUMMARY:Broken", b"UID:2\nSUMMARY:No time", b"DTSTART:20260303T100000\nDTEND:20260303T090000\nUID:3\nSUMMARY:Backwards",
                               b"DTSTART:20260303T100000\nRRULE:FREQ=SECONDLY\nUID:4\nSUMMARY:Too often", b"DTSTART;TZID=Somewhere:20260304T100000\nUID:5\nSUMMARY:Gr\xc3\n \xbc\xc3\x9fe\\;\\nmehr"), NOW)
    assert [row["title"] for row in found] == ["Too often", "Gr\u00fc\u00dfe; mehr"]
    assert (found[1]["first"], found[1]["start"]) == berlin(2026, 3, 4, 10)  # an unknown time zone is taken for the calendar's own
    assert events_of(b"", NOW) == []


def test_it_is_linked_shown_everywhere_and_taken_out_again(tmp_path):
    held = {"https://calendar.google.com/calendar/ical/a/private-1/basic.ics": calendar(*SERIES)}
    lost = []

    def read(url):
        if lost:
            raise ValueError(lost[0])
        return held[url]

    app = create_app(make_settings(data_dir=str(tmp_path), ui_username="tester", ui_password_hash="configured"), brain=make_brain(FakeLLM()))
    app.state.google_calendar = google = GoogleCalendar(tmp_path / "google", read, lambda: NOW)
    with TestClient(app) as client:
        assert client.get("/api/google").status_code == 401 == client.post("/api/google", json={"url": "https://x/y.ics"}).status_code
        client.cookies.set("deskmate_session", app.state.sessions.create())
        assert client.get("/api/google").json() == []
        for wrong in ("", "calendar.google.com/basic.ics", "file:///C:/secret.ics", "http://192.168.0.20/x.ics"):
            assert "https://" in client.post("/api/google", json={"url": wrong}).json()["detail"]
        linked = client.post("/api/google", json={"url": f" {next(iter(held))}\n"})
        assert linked.status_code == 201 and [(one["name"], one["trouble"]) for one in linked.json()] == [("Nina, private", "")]
        assert "private-1" not in linked.text  # whoever has the link can read the calendar
        own = client.post("/api/routines", json={"title": "Gym", "first": "2026-03-02", "start": "18:00", "end": "19:00", "repeat": "Once", "place": "Activity"}).json()["id"]
        shown = client.get("/api/routines").json()
        assert [row["title"] for row in shown if row["id"] == own] == ["Gym"] and sum(row.get("source") == "google" for row in shown) == 8
        lost.append("I can't reach Google. Is this PC online?")
        google.refresh()
        assert client.get("/api/google").json()[0]["trouble"] == lost[0] and len(google.rows) == 8
        again = GoogleCalendar(tmp_path / "google", read, lambda: NOW + timedelta(days=60))  # a start without internet, two months later
        assert again.state()[0]["name"] == "Nina, private" and [row["title"] for row in again.rows] == ["Math"]
        assert client.delete(f"/api/google/{linked.json()[0]['id']}").json() == [] == google.rows
        assert [row["title"] for row in client.get("/api/routines").json()] == ["Gym"]
        assert not list((tmp_path / "google").glob("*.ics"))


def test_the_character_knows_what_is_in_it(tmp_path):
    app = create_app(make_settings(data_dir=str(tmp_path), ui_username="tester", ui_password_hash="configured"), brain=make_brain(FakeLLM()))
    tomorrow = datetime.now() + timedelta(days=1)
    app.state.google_calendar = google = GoogleCalendar(tmp_path / "google", lambda _url: calendar(f"DTSTART;VALUE=DATE:{tomorrow:%Y%m%d}\nUID:1\nSUMMARY:Dentist".encode()))
    google.add("https://calendar.google.com/calendar/ical/a/private-1/basic.ics")
    with TestClient(app):
        told = app.state.brain.schedule_context("what's on my calendar tomorrow?")
    assert '"Dentist"' in told and "Google Calendar" in told and f"{tomorrow:%Y-%m-%d}" in told


@pytest.mark.parametrize("answer,words", [(b"<!doctype html><title>Google Calendar</title>", "Secret address in iCal format"), (404, "Copy it once more"), (429, "later"), (OSError(), "online")])
def test_what_goes_wrong_is_said_in_words(monkeypatch, answer, words):
    class Page:
        read = staticmethod(lambda _most: answer)
        __enter__, __exit__ = lambda self: self, lambda *_: None

    def urlopen(request, timeout):
        if isinstance(answer, int):
            raise google_calendar.urllib.error.HTTPError(request.full_url, answer, "", {}, None)
        if isinstance(answer, OSError):
            raise answer
        return Page()

    monkeypatch.setattr(google_calendar.urllib.request, "urlopen", urlopen)
    with pytest.raises(ValueError, match=words):
        google_calendar.fetch("https://calendar.google.com/x.ics")
