"""Calendar writes, legacy snapshots, and the date rules used for arrival lights."""
import sqlite3
from contextlib import closing
from datetime import date, datetime
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from client.api import Client, DeskmateError
from client.today import happens_on, todays
from conftest import FakeLLM, make_brain, make_settings
from server.main import create_app
from server.schedule.calendar_words import parse_plan
from server.schedule.routines import Routine
from server.schedule.store import ReminderStore


LEGACY = dict(title="Evening class", first="2026-12-11", start="18:00", end="19:00",
              repeat="Weekly", place="School", door="", light="")


@pytest.mark.parametrize("changes,day,expected", [
    ({}, "2026-12-18", True),
    ({"weekdays": [0, 2]}, "2026-12-09", False),
    ({"weekdays": [0, 2]}, "2026-12-11", False),
    ({"weekdays": [0, 2]}, "2026-12-14", True),
    ({"weekdays": [0, 2]}, "2026-12-16", True),
    ({"repeat": "Monthly", "first": "2028-01-31"}, "2028-02-29", False),
    ({"repeat": "Monthly", "first": "2028-01-31"}, "2028-03-31", True),
    ({"all_day": True}, "2026-12-11", True),
])
def test_desktop_and_arrival_agree(changes, day, expected):
    spec = LEGACY | changes
    assert happens_on(spec, date.fromisoformat(day)) == expected
    block = Routine(**spec)
    for clock in (("00:00", "23:59") if spec.get("all_day") else ("18:00", "18:59")):
        assert bool(block.occurrence(datetime.fromisoformat(f"{day}T{clock}"))) == expected


def test_overnight_weekday_and_all_day_in_today():
    spec = LEGACY | dict(weekdays=[0, 2], start="23:00", end="01:00")
    now = datetime.fromisoformat("2026-12-15T00:30")
    assert Routine(**spec).occurrence(now) == "2026-12-14"
    all_day = LEGACY | dict(title="School trip", repeat="Daily", all_day=True)
    assert todays([], [spec, all_day], now) == [
        ("All day", "School trip", "plan"), ("00:00", "Evening class", "plan")]


def test_edit_preserves_id_marks_and_old_database(tmp_path):
    path = tmp_path / "reminders.db"
    with closing(ReminderStore(path)) as store:
        number = store.add_routine(LEGACY)
        store.routine_notice(number, "arrival", "2026-12-11", "Welcome home")
        reminder = store.add("Bring notebook", 12345678)
        other = store.add_routine(LEGACY | {"title": "Later class"})
        assert store.update_routine(number, Routine(**(LEGACY | {"color": "Class"})).model_dump(mode="json"))
        backup = path.with_name("reminders.before-calendar.db")
        before = backup.read_bytes()
        assert store.routine_marked(number, "arrival", "2026-12-11")
        assert [r["id"] for r in store.routines()] == [number, other]
        assert store.routines()[0]["color"] == "Class"
        assert not store.update_routine(999, LEGACY)
        assert backup.read_bytes() == before
    with closing(sqlite3.connect(backup)) as saved:
        assert saved.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert saved.execute("SELECT COUNT(*) FROM routines").fetchone() == (2,)
        assert '"color"' not in saved.execute("SELECT spec FROM routines WHERE id=?", (number,)).fetchone()[0]
        assert saved.execute("SELECT title FROM reminders WHERE id=?", (reminder.id,)).fetchone() == ("Bring notebook",)


def test_failed_backup_leaves_existing_event_untouched(tmp_path, monkeypatch):
    with closing(ReminderStore(tmp_path / "r.db")) as store:
        number = store.add_routine(LEGACY)
        monkeypatch.setattr(store, "_backup_before_calendar", Mock(side_effect=OSError("No space")))
        with pytest.raises(OSError):
            store.update_routine(number, LEGACY | {"title": "Changed"})
        assert store.routines() == [LEGACY | {"id": number}]


def test_calendar_api_and_both_chat_endpoints(tmp_path):
    brain = make_brain(FakeLLM())
    app = create_app(make_settings(data_dir=str(tmp_path), ui_username="tester", ui_password_hash="configured"), brain=brain)
    with TestClient(app) as client:
        assert client.put("/api/routines/1", json=LEGACY).status_code == 401
        assert client.post("/api/chat", json={"message": "add gym every Monday 6pm"}).status_code == 401
        client.cookies.set("deskmate_session", app.state.sessions.create())
        number = client.post("/api/routines", json=LEGACY).json()["id"]
        spec = LEGACY | {"weekday": 0, "color": "Gym", "all_day": True, "weekdays": [2, 3]}
        assert client.put(f"/api/routines/{number}", json=spec).json() == {"id": number}
        assert client.put("/api/routines/999", json=spec).status_code == 404
        assert client.post("/api/routines/calendar", json=spec | {"weekdays": [7]}).status_code == 422
        assert client.post("/api/routines/calendar", json=spec | {"color": "unknown"}).status_code == 422
        response = client.post("/api/chat", json={"message": "add gym every Monday 6pm"}).json()
        assert response["model"] == "calendar" and "18:00–19:00" in response["response"]
        response = client.post("/api/chat/stream", json={"message": "schedule laundry tomorrow at 08:15"})
        assert "Added laundry" in response.text and "event: done" in response.text
        rows = client.get("/api/routines").json()
        assert [r["title"] for r in rows] == ["Evening class", "gym", "laundry"]
        assert rows[0]["weekdays"] == [2, 3] and rows[0]["all_day"]
        assert rows[1]["repeat"] == "Weekly" and date.fromisoformat(rows[1]["first"]).weekday() == 0
        assert brain.provider.calls == []


def test_calendar_requests_are_explicit_and_unambiguous():
    monday = datetime(2026, 12, 14, 20, 30)
    assert parse_plan("please add gym every Monday 6pm", monday).first == date(2026, 12, 21)
    assert parse_plan("add packing on 2026-12-24 at 23:30", monday).end == "00:30"
    assert parse_plan("add new speakers", monday) is None
    assert parse_plan("remind me to call at 6pm", monday) is None
    assert parse_plan("add gym every Monday at 6", monday) == "unclear"
    for said, first, start in (("schedule dinner for 7pm tomorrow", date(2026, 12, 15), "19:00"), ("add a movie to my calendar tonight at 9pm", date(2026, 12, 14), "21:00"),
                               ("add the dentist on friday at 10am", date(2026, 12, 18), "10:00"), ("add a party on 5 January at 7pm", date(2027, 1, 5), "19:00")):
        plan = parse_plan(said, monday)
        assert (plan.first, plan.start, plan.repeat) == (first, start, "Once") and "calendar" not in plan.title
    assert parse_plan("add gym on 2026-02-31 7pm", monday) == "unclear"


def test_new_desktop_never_sends_extended_data_to_legacy_create(monkeypatch):
    client = Client("http://localhost")
    wire = Mock(side_effect=DeskmateError("Method Not Allowed", status=405))
    monkeypatch.setattr(client, "_json", wire)
    changes = LEGACY | {"weekdays": [0, 2]}
    with pytest.raises(DeskmateError, match="can't save that"):
        client.add_routine(changes)
    wire.assert_called_once_with("POST", "/api/routines/calendar", changes)
    wire.side_effect = None
    client.add_routine(LEGACY)
    wire.assert_called_with("POST", "/api/routines", LEGACY)
