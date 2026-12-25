"""Tests for reminders: store, scheduler (at-most-once, quiet hours), and API."""

from __future__ import annotations

import asyncio
import time

from conftest import FakeLLM, make_client
from server.auth.security import hash_password
from server.schedule.scheduler import ReminderScheduler, within_quiet_hours
from server.schedule.store import ReminderStore


# --- Store -------------------------------------------------------------------


def test_store_crud_and_persistence(tmp_path):
    path = tmp_path / "reminders.db"
    store = ReminderStore(path)
    rem = store.add("Take a break", time.time() + 60)
    assert rem.status == "pending"
    store.close()

    reopened = ReminderStore(path)
    assert reopened.get(rem.id).title == "Take a break"
    assert [r.id for r in reopened.list()] == [rem.id]


def test_fire_one_shot_is_at_most_once(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    rem = store.add("Ping", time.time() - 1)
    assert [r.id for r in store.due()] == [rem.id]
    assert store.fire(rem) is True
    assert store.fire(rem) is False  # already done
    assert store.get(rem.id).status == "done"
    assert store.due() == []


def test_recurring_reminder_advances_and_stays_pending(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    rem = store.add("Hourly", time.time() - 1, interval_seconds=3600)
    assert store.fire(rem) is True
    after = store.get(rem.id)
    assert after.status == "pending"
    assert after.next_due > time.time()
    assert store.fire(rem) is False  # its stale next_due no longer matches


def test_notifications_crud(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    note = store.notify(1, "hello")
    assert [n.id for n in store.notifications()] == [note.id]
    assert store.delete_notification(note.id) is True
    assert store.notifications() == []


# --- Scheduler ---------------------------------------------------------------


def test_scheduler_fires_due_once(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    store.add("Drink water", time.time() - 1)
    scheduler = ReminderScheduler(store, build_message=lambda r: f"Nova says: {r.title}")

    fired = asyncio.run(scheduler.tick())
    assert fired == 1
    notes = store.notifications()
    assert notes[0].message == "Nova says: Drink water"

    # A second tick delivers nothing (at most once).
    assert asyncio.run(scheduler.tick()) == 0
    assert len(store.notifications()) == 1


def test_scheduler_falls_back_when_message_builder_fails(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    store.add("Stand up", time.time() - 1)

    def boom(_reminder):
        raise RuntimeError("model down")

    scheduler = ReminderScheduler(store, build_message=boom)
    assert asyncio.run(scheduler.tick()) == 1
    assert store.notifications()[0].message == "Reminder: Stand up"


def test_scheduler_respects_quiet_hours(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    store.add("Late reminder", time.time() - 1)
    scheduler = ReminderScheduler(
        store,
        quiet_hours="22:00-08:00",
        localtime=lambda _t: time.struct_time((2026, 1, 1, 23, 30, 0, 0, 0, -1)),
    )
    assert asyncio.run(scheduler.tick()) == 0
    assert store.due()  # still pending, will fire after quiet hours


def test_within_quiet_hours_wraps_midnight():
    night = lambda _t: time.struct_time((2026, 1, 1, 23, 0, 0, 0, 0, -1))
    day = lambda _t: time.struct_time((2026, 1, 1, 12, 0, 0, 0, 0, -1))
    window = (22 * 60, 8 * 60)
    assert within_quiet_hours(0, window, night) is True
    assert within_quiet_hours(0, window, day) is False
    assert within_quiet_hours(0, None, night) is False


def test_missed_reminder_fires_after_reopen(tmp_path):
    path = tmp_path / "r.db"
    store = ReminderStore(path)
    store.add("Missed while down", time.time() - 3600)
    store.close()

    reopened = ReminderStore(path)
    scheduler = ReminderScheduler(reopened, build_message=lambda r: r.title)
    assert asyncio.run(scheduler.tick()) == 1
    assert reopened.notifications()[0].message == "Missed while down"


# --- API ---------------------------------------------------------------------


def test_reminder_api_crud():
    with make_client(FakeLLM()) as client:
        created = client.post("/api/reminders", json={"title": "Call mum", "in_seconds": 3600})
        assert created.status_code == 201
        rem_id = created.json()["id"]
        assert created.json()["status"] == "pending"

        assert client.get("/api/reminders").json()[0]["title"] == "Call mum"
        assert client.get(f"/api/reminders/{rem_id}").json()["id"] == rem_id

        rescheduled = client.patch(f"/api/reminders/{rem_id}", json={"in_seconds": 60})
        assert rescheduled.json()["next_due"] < created.json()["next_due"] + 1

        cancelled = client.patch(f"/api/reminders/{rem_id}", json={"status": "cancelled"})
        assert cancelled.json()["status"] == "cancelled"

        assert client.delete(f"/api/reminders/{rem_id}").status_code == 200
        assert client.get(f"/api/reminders/{rem_id}").status_code == 404


def test_reminder_api_validation():
    with make_client(FakeLLM()) as client:
        assert client.post("/api/reminders", json={"title": "no time"}).status_code == 422
        assert client.post(
            "/api/reminders", json={"title": "bad", "at": "not-a-date"}
        ).status_code == 422
        assert client.patch("/api/reminders/999", json={"in_seconds": 1}).status_code == 404


def test_rescheduling_a_cancelled_reminder_is_rejected_cleanly():
    with make_client(FakeLLM()) as client:
        rem_id = client.post(
            "/api/reminders", json={"title": "Later", "in_seconds": 3600}
        ).json()["id"]
        client.patch(f"/api/reminders/{rem_id}", json={"status": "cancelled"})
        # Previously crashed with a 500; must be a clear client error.
        response = client.patch(f"/api/reminders/{rem_id}", json={"in_seconds": 60})
        assert response.status_code == 409


def test_reminder_api_requires_session_when_configured():
    settings = dict(ui_username="mate", ui_password_hash=hash_password("pw"))
    with make_client(FakeLLM(), **settings) as client:
        assert client.get("/api/reminders").status_code == 401
        assert client.get("/api/notifications").status_code == 401


def test_due_reminder_surfaces_as_notification():
    # Keep the background tick far away so the manual tick is deterministic.
    with make_client(FakeLLM(), scheduler_tick_seconds=3600) as client:
        store: ReminderStore = client.app.state.reminder_store
        rem = store.add("Check the oven", time.time() - 1)
        scheduler: ReminderScheduler = client.app.state.scheduler
        assert asyncio.run(scheduler.tick()) == 1

        notes = client.get("/api/notifications").json()
        assert notes and notes[-1]["reminder_id"] == rem.id
        assert notes[-1]["message"]
        assert client.delete(f"/api/notifications/{notes[-1]['id']}").status_code == 200


def test_a_tiny_repeat_far_in_the_past_advances_in_one_step(tmp_path):
    store = ReminderStore(tmp_path / "r.db")
    now = time.time()
    rem = store.add("spam", now - 86400, 0.001)  # 86 million steps the old way
    started = time.perf_counter()
    assert store.fire(rem, now)
    assert time.perf_counter() - started < 1
    assert now < store.get(rem.id).next_due <= now + 0.001 + 1e-6


def test_api_refuses_repeats_under_a_minute():
    with make_client(FakeLLM()) as client:
        body = {"title": "x", "in_seconds": 60, "interval_seconds": 1}
        assert client.post("/api/reminders", json=body).status_code == 422


def test_typed_times_and_quiet_hours_follow_the_time_zone():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from fastapi.testclient import TestClient

    from conftest import make_settings
    from server.main import create_app

    try:
        zone = ZoneInfo("America/New_York")
    except Exception:  # Windows without the tzdata package
        import pytest

        pytest.skip("no time zone database here")
    app = create_app(make_settings(timezone="America/New_York", quiet_hours="22:00-07:00"))
    with TestClient(app) as client:
        made = client.post("/api/reminders", json={"title": "x", "at": "2030-01-01T09:00"}).json()
        assert made["next_due"] == datetime(2030, 1, 1, 9, tzinfo=zone).timestamp()
        night = datetime(2030, 1, 1, 23, tzinfo=zone).timestamp()
        noon = datetime(2030, 1, 1, 12, tzinfo=zone).timestamp()
        window = (22 * 60, 7 * 60)
        assert within_quiet_hours(night, window, app.state.scheduler._localtime)
        assert not within_quiet_hours(noon, window, app.state.scheduler._localtime)
