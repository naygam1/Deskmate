"""Event-driven reminder scheduler.

A single asyncio task wakes on a fixed tick, asks the store for due reminders,
and (outside quiet hours) marks each fired exactly once. Message wording is the
only model involvement, and it is a single call per reminder — never a
continuous thinking loop.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from ..character import current
from ..language import say, vietnamese
from .store import Reminder, ReminderStore

log = logging.getLogger(__name__)


def parse_quiet_hours(value: str | None) -> tuple[int, int] | None:
    """Parse "HH:MM-HH:MM" into minutes-from-midnight (start, end). None if unset."""
    if not value or "-" not in value:
        return None
    start_raw, _, end_raw = value.partition("-")
    try:
        sh, sm = (int(part) for part in start_raw.strip().split(":"))
        eh, em = (int(part) for part in end_raw.strip().split(":"))
    except (ValueError, TypeError):
        log.warning("ignoring invalid DESKMATE_QUIET_HOURS=%r", value)
        return None
    if not (0 <= sh <= 23 and 0 <= eh <= 23 and 0 <= sm <= 59 and 0 <= em <= 59):
        log.warning("ignoring out-of-range DESKMATE_QUIET_HOURS=%r", value)
        return None
    return sh * 60 + sm, eh * 60 + em


def within_quiet_hours(now: float, window: tuple[int, int] | None, localtime=time.localtime) -> bool:
    if window is None:
        return False
    tm = localtime(now)
    minutes = tm.tm_hour * 60 + tm.tm_min
    start, end = window
    if start == end:
        return False
    if start < end:
        return start <= minutes < end
    return minutes >= start or minutes < end  # wraps past midnight


def reminder_message_builder(provider) -> Callable[[Reminder], str]:
    """Return a callable that phrases one reminder the way the character would."""

    rules = (
        "Write a short reminder "
        "message (one or two sentences) telling the user about the reminder below. "
        "Write in {language} only. Be natural and in character, do not invent details, do not add "
        "instructions, and do not mention that you are an AI. Output only the message."
    )

    def build(reminder: Reminder) -> str:
        prompt = f"Reminder: {reminder.title}"
        text = provider.complete(f"{current().prompt()}\n\n{rules.replace('{language}', 'Vietnamese' if vietnamese() else 'English')}", [{"role": "user", "content": prompt}])
        text = (text or "").strip()
        if not text:
            raise ValueError("empty reminder message")
        return text

    return build


class ReminderScheduler:
    def __init__(
        self,
        store: ReminderStore,
        *,
        tick_seconds: float = 30.0,
        quiet_hours: str | None = None,
        build_message: Callable[[Reminder], str] | None = None,
        clock: Callable[[], float] = time.time,
        localtime=time.localtime,
    ) -> None:
        self.store = store
        self.tick_seconds = max(1.0, float(tick_seconds))
        self._quiet = parse_quiet_hours(quiet_hours)
        self._build_message = build_message
        self._clock = clock
        self._localtime = localtime
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.running:
            return
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001 - shutting down
            pass
        self._task = None

    async def _run(self) -> None:
        while True:
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 - the loop must never die
                log.exception("reminder tick failed")
            await asyncio.sleep(self.tick_seconds)

    async def tick(self) -> int:
        """Fire all due reminders once. Returns how many were delivered."""
        now = self._clock()
        if within_quiet_hours(now, self._quiet, self._localtime):
            return 0
        fired = 0
        for reminder in self.store.due(now):
            if not self.store.fire(reminder, now):
                continue  # already fired by another tick / previous run
            message = await self._message(reminder)
            self.store.notify(reminder.id, message)
            fired += 1
        return fired

    async def _message(self, reminder: Reminder) -> str:
        fallback = say(f"Reminder: {reminder.title}")
        if self._build_message is None:
            return fallback
        try:
            text = await asyncio.to_thread(self._build_message, reminder)
            return (text or fallback).strip()
        except Exception:  # noqa: BLE001 - wording failure must not drop the reminder
            log.warning("could not generate reminder message; using fallback", exc_info=True)
            return fallback
