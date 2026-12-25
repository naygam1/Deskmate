"""Authenticated CRUD for reminders plus the notification feed.

Timing is decided here, deterministically; the model never schedules anything.
`in_seconds`, an ISO `at`, or an epoch `next_due` are all accepted.
"""

from __future__ import annotations

import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.api import require_session
from ..schedule.store import ReminderStore

router = APIRouter(
    prefix="/api/reminders", tags=["reminders"], dependencies=[Depends(require_session)]
)
notifications_router = APIRouter(
    prefix="/api/notifications",
    tags=["reminders"],
    dependencies=[Depends(require_session)],
)


class ReminderCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=500)
    in_seconds: float | None = Field(None, gt=0, le=10 * 365 * 24 * 3600)
    at: str | None = Field(None, max_length=100)
    next_due: float | None = None
    interval_seconds: float | None = Field(None, ge=60)  # same floor as "remind me every ..."


class ReminderUpdate(BaseModel):
    in_seconds: float | None = Field(None, gt=0, le=10 * 365 * 24 * 3600)
    at: str | None = Field(None, max_length=100)
    next_due: float | None = None
    status: str | None = Field(None, max_length=40)


def get_reminder_store(request: Request) -> ReminderStore:
    store = getattr(request.app.state, "reminder_store", None)
    if store is None:
        raise HTTPException(status_code=503, detail="reminders are disabled")
    return store


def _user_zone(request: Request):
    """DESKMATE_TIMEZONE as the brain uses it; None means the server's own."""
    brain = getattr(request.app.state, "brain", None)
    return brain.now().tzinfo if brain is not None else None


def _parse_at(value: str, zone=None) -> float:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(status_code=422, detail="invalid 'at' datetime")
    if parsed.tzinfo is None:  # naive input means the user's local time
        parsed = parsed.replace(tzinfo=zone) if zone else parsed.astimezone()
    return parsed.timestamp()


def _resolve_when(in_seconds, at, next_due, zone=None) -> float:
    if in_seconds is not None:
        return time.time() + float(in_seconds)
    if next_due is not None:
        return float(next_due)
    if at:
        return _parse_at(at, zone)
    raise HTTPException(status_code=422, detail="provide 'in_seconds', 'at' or 'next_due'")


@router.get("", summary="List reminders")
def list_reminders(
    status: str | None = None,
    store: ReminderStore = Depends(get_reminder_store),
) -> list[dict]:
    return [r.as_dict() for r in store.list(status=status)]


@router.post("", summary="Create a reminder", status_code=201)
def create_reminder(
    payload: ReminderCreate,
    request: Request,
    store: ReminderStore = Depends(get_reminder_store),
) -> dict:
    next_due = _resolve_when(payload.in_seconds, payload.at, payload.next_due, _user_zone(request))
    reminder = store.add(payload.title, next_due, payload.interval_seconds)
    return reminder.as_dict()


@router.get("/{reminder_id}", summary="Inspect a reminder")
def get_reminder(
    reminder_id: int, store: ReminderStore = Depends(get_reminder_store)
) -> dict:
    reminder = store.get(reminder_id)
    if reminder is None:
        raise HTTPException(status_code=404, detail="reminder not found")
    return reminder.as_dict()


@router.patch("/{reminder_id}", summary="Reschedule or change a reminder")
def update_reminder(
    reminder_id: int,
    payload: ReminderUpdate,
    request: Request,
    store: ReminderStore = Depends(get_reminder_store),
) -> dict:
    if store.get(reminder_id) is None:
        raise HTTPException(status_code=404, detail="reminder not found")
    if payload.status is not None:
        if payload.status not in {"pending", "done", "cancelled"}:
            raise HTTPException(status_code=422, detail="invalid status")
        return store.set_status(reminder_id, payload.status).as_dict()
    if payload.in_seconds is not None or payload.at is not None or payload.next_due is not None:
        next_due = _resolve_when(payload.in_seconds, payload.at, payload.next_due, _user_zone(request))
        rescheduled = store.reschedule(reminder_id, next_due)
        if rescheduled is None:
            raise HTTPException(status_code=409, detail="a cancelled reminder cannot be rescheduled")
        return rescheduled.as_dict()
    raise HTTPException(status_code=422, detail="nothing to update")


@router.delete("/{reminder_id}", summary="Delete a reminder")
def delete_reminder(
    reminder_id: int, store: ReminderStore = Depends(get_reminder_store)
) -> dict:
    if not store.delete(reminder_id):
        raise HTTPException(status_code=404, detail="reminder not found")
    return {"status": "ok"}


@notifications_router.get("", summary="Recent reminder notifications")
def list_notifications(
    limit: int = 50, store: ReminderStore = Depends(get_reminder_store)
) -> list[dict]:
    return [n.as_dict() for n in store.notifications(limit=limit)]


@notifications_router.delete("/{notification_id}", summary="Dismiss a notification")
def delete_notification(
    notification_id: int, store: ReminderStore = Depends(get_reminder_store)
) -> dict:
    if not store.delete_notification(notification_id):
        raise HTTPException(status_code=404, detail="notification not found")
    return {"status": "ok"}
