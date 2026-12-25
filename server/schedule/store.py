"""Event-driven reminders and their persisted execution state.

Two small SQLite tables: `reminders` (schedule + lifecycle) and `notifications`
(the delivered messages the web interface shows). Firing is a single guarded
UPDATE, so a reminder fires at most once per occurrence even across restarts or
concurrent ticks.
"""

from __future__ import annotations

import json
import math
import os
import sqlite3
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path

STATUSES = {"pending", "done", "cancelled"}


@dataclass(frozen=True)
class Reminder:
    id: int
    title: str
    next_due: float
    interval_seconds: float | None
    status: str
    created_at: float
    updated_at: float
    last_fired_at: float | None

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "next_due": self.next_due,
            "interval_seconds": self.interval_seconds,
            "status": self.status,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_fired_at": self.last_fired_at,
        }


@dataclass(frozen=True)
class Notification:
    id: int
    reminder_id: int | None
    message: str
    created_at: float

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "reminder_id": self.reminder_id,
            "message": self.message,
            "created_at": self.created_at,
        }


class ReminderStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    next_due REAL NOT NULL,
                    interval_seconds REAL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    last_fired_at REAL
                )
                """
            )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, next_due)"
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    reminder_id INTEGER,
                    message TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            self._conn.execute("""CREATE TABLE IF NOT EXISTS routines (
                id INTEGER PRIMARY KEY AUTOINCREMENT, spec TEXT NOT NULL, reminded TEXT, arrival TEXT)""")
            self._conn.commit()

    def routines(self):
        with self._lock:
            return [dict(json.loads(row["spec"]), id=row["id"])
                    for row in self._conn.execute("SELECT id, spec FROM routines ORDER BY id")]

    def add_routine(self, spec):
        with self._lock, self._conn:
            if "all_day" in spec:
                self._backup_before_calendar()
            return self._conn.execute("INSERT INTO routines(spec) VALUES (?)", (json.dumps(spec),)).lastrowid

    def _backup_before_calendar(self):
        """Snapshot the WAL as well as the database before writing the extended format."""
        backup = self.path.with_name(f"{self.path.stem}.before-calendar.db")
        if backup.is_file():
            return
        with tempfile.NamedTemporaryFile(dir=self.path.parent, suffix=".db", delete=False) as temp:
            staging = Path(temp.name)
        try:
            target = sqlite3.connect(staging)
            try:
                self._conn.backup(target)
                if target.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise sqlite3.DatabaseError("Calendar backup did not pass its integrity check")
            finally:
                target.close()
            try:
                if os.name == "nt":
                    staging.rename(backup)  # Windows refuses to replace an existing destination.
                else:
                    os.link(staging, backup)
            except FileExistsError:
                pass
        finally:
            staging.unlink(missing_ok=True)

    def update_routine(self, number, spec):
        with self._lock, self._conn:
            self._backup_before_calendar()
            # Keep the ID and delivery markers so an edit cannot deliver the same arrival again.
            changed = self._conn.execute("UPDATE routines SET spec=? WHERE id=?", (json.dumps(spec), number))
            return bool(changed.rowcount)

    def remove_routine(self, number):
        with self._lock, self._conn:
            return bool(self._conn.execute("DELETE FROM routines WHERE id=?", (number,)).rowcount)

    def routine_marked(self, number, kind, day):
        assert kind in {"arrival", "reminded"}
        with self._lock:
            return self._conn.execute(f"SELECT 1 FROM routines WHERE id=? AND {kind}=?",
                                      (number, day)).fetchone() is not None

    def routine_notice(self, number, kind, day, message):
        assert kind in {"arrival", "reminded"}
        with self._lock, self._conn:
            changed = self._conn.execute(f"UPDATE routines SET {kind}=? WHERE id=? AND {kind} IS NOT ?",
                                         (day, number, day))
            if changed.rowcount:
                self._conn.execute("INSERT INTO notifications(message, created_at) VALUES (?, ?)",
                                   (message, time.time()))

    # -- reminders ---------------------------------------------------------

    def add(
        self, title: str, next_due: float, interval_seconds: float | None = None
    ) -> Reminder:
        title = (title or "").strip()
        if not title:
            raise ValueError("reminder title must not be empty")
        if interval_seconds is not None and interval_seconds <= 0:
            raise ValueError("interval_seconds must be positive")
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO reminders (title, next_due, interval_seconds, status, "
                "created_at, updated_at) VALUES (?, ?, ?, 'pending', ?, ?)",
                (title, float(next_due), interval_seconds, now, now),
            )
            self._conn.commit()
            new_id = cur.lastrowid
        return self.get(new_id)

    def get(self, reminder_id: int) -> Reminder | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM reminders WHERE id = ?", (reminder_id,)
            ).fetchone()
        return self._row(row)

    def list(self, status: str | None = None, limit: int = 200) -> list[Reminder]:
        with self._lock:
            if status:
                rows = self._conn.execute(
                    "SELECT * FROM reminders WHERE status = ? ORDER BY next_due ASC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM reminders ORDER BY next_due ASC LIMIT ?", (limit,)
                ).fetchall()
        return [self._row(r) for r in rows]

    def due(self, now: float | None = None) -> list[Reminder]:
        now = time.time() if now is None else now
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM reminders WHERE status = 'pending' AND next_due <= ? "
                "ORDER BY next_due ASC",
                (now,),
            ).fetchall()
        return [self._row(r) for r in rows]

    def reschedule(self, reminder_id: int, next_due: float) -> Reminder | None:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE reminders SET next_due = ?, status = 'pending', updated_at = ? "
                "WHERE id = ? AND status != 'cancelled'",
                (float(next_due), time.time(), reminder_id),
            )
            self._conn.commit()
        return self.get(reminder_id) if cur.rowcount else None

    def set_status(self, reminder_id: int, status: str) -> Reminder | None:
        if status not in STATUSES:
            raise ValueError(f"invalid status: {status}")
        with self._lock:
            cur = self._conn.execute(
                "UPDATE reminders SET status = ?, updated_at = ? WHERE id = ?",
                (status, time.time(), reminder_id),
            )
            self._conn.commit()
        return self.get(reminder_id) if cur.rowcount else None

    def delete(self, reminder_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM reminders WHERE id = ?", (reminder_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def fire(self, reminder: Reminder, now: float | None = None) -> bool:
        """Atomically mark a due reminder as fired. True exactly once per occurrence."""
        now = time.time() if now is None else now
        with self._lock:
            if reminder.interval_seconds and reminder.interval_seconds > 0:
                nxt, step = reminder.next_due, reminder.interval_seconds
                if nxt <= now:  # skip missed repeats in one step, however many
                    nxt += (math.floor((now - nxt) / step) + 1) * step
                cur = self._conn.execute(
                    "UPDATE reminders SET next_due = ?, last_fired_at = ?, updated_at = ? "
                    "WHERE id = ? AND status = 'pending' AND next_due = ?",
                    (nxt, now, now, reminder.id, reminder.next_due),
                )
            else:
                cur = self._conn.execute(
                    "UPDATE reminders SET status = 'done', last_fired_at = ?, updated_at = ? "
                    "WHERE id = ? AND status = 'pending' AND next_due = ?",
                    (now, now, reminder.id, reminder.next_due),
                )
            self._conn.commit()
            return cur.rowcount > 0

    # -- notifications -----------------------------------------------------

    def notify(self, reminder_id: int | None, message: str) -> Notification:
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO notifications (reminder_id, message, created_at) VALUES (?, ?, ?)",
                (reminder_id, message, now),
            )
            self._conn.commit()
            new_id = cur.lastrowid
        return Notification(new_id, reminder_id, message, now)

    def notifications(self, limit: int = 50) -> list[Notification]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM notifications ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._notification(r) for r in rows]

    def delete_notification(self, notification_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM notifications WHERE id = ?", (notification_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @staticmethod
    def _row(row) -> Reminder | None:
        if row is None:
            return None
        return Reminder(
            id=row["id"],
            title=row["title"],
            next_due=row["next_due"],
            interval_seconds=row["interval_seconds"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_fired_at=row["last_fired_at"],
        )

    @staticmethod
    def _notification(row) -> Notification:
        return Notification(
            id=row["id"],
            reminder_id=row["reminder_id"],
            message=row["message"],
            created_at=row["created_at"],
        )
