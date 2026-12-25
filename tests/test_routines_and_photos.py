from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLLM, make_brain, make_settings
from server.main import create_app
from server.schedule.routines import Calendar, Routine
from server.schedule.store import ReminderStore


def block(**changes):
    spec = dict(title="Reading", first="2026-12-11", start="08:00", end="09:00",
                repeat="Daily", place="Activity")
    return Routine(**(spec | changes))


@pytest.mark.parametrize("repeat,at,expected", [
    ("Once", "2026-12-11T08:00", "2026-12-11"),
    ("Once", "2026-12-12T08:00", None),
    ("Daily", "2026-12-12T08:59", "2026-12-12"),
    ("Daily", "2026-12-11T09:00", None),
    ("Weekly", "2026-12-18T08:00", "2026-12-18"),
    ("Weekly", "2026-12-12T08:00", None),
    ("Weekly", "2026-12-04T08:00", None),
])
def test_calendar_window(repeat, at, expected):
    assert block(repeat=repeat).occurrence(datetime.fromisoformat(at)) == expected


def test_overnight_is_part_of_the_previous_day():
    routine = block(start="23:00", end="01:00", repeat="Once")
    assert routine.occurrence(datetime.fromisoformat("2026-12-12T00:59")) == "2026-12-11"


def test_schedule_and_photo_require_login_and_use_the_supplied_photo(tmp_path):
    settings = make_settings(data_dir=str(tmp_path), ui_username="tester", ui_password_hash="configured")
    app = create_app(settings, brain=make_brain(FakeLLM()))
    with TestClient(app) as client:
        assert client.get("/api/routines").status_code == 401
        body = {"image": "/9j/", "question": "What color is the mug?"}
        assert client.post("/api/photos/ask", json=body).status_code == 401
        client.cookies.set("deskmate_session", app.state.sessions.create())
        response = client.post("/api/routines", json=block().model_dump(mode="json"))
        assert response.status_code == 201
        number = response.json()["id"]
        assert client.get("/api/routines").json()[0]["title"] == "Reading"
        assert "Reading" in str(app.state.brain._context("What's my schedule?"))
        assert client.delete(f"/api/routines/{number}").status_code == 200
        assert client.post("/api/photos/ask", json=body).status_code == 503  # the window on the PC isn't open
        assert client.post("/api/photos/ask", json=body | {"image":"aaaa"}).status_code == 415
