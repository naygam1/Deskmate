"""Short, explicit calendar requests. Their text never becomes a device command."""
import re
from datetime import datetime, timedelta

from .natural import NAMED_DAY, WEEKDAYS, named_day
from .routines import Routine

_WHEN = rf"every\s+(?:day|{'|'.join(WEEKDAYS)})|today|tonight|tomorrow|{NAMED_DAY}"
_ASK = re.compile(r"^(?:please\s+)?(?:add|schedule)\s+", re.I)
_SLOT = re.compile(
    rf"(?P<title>.+?)\s+(?P<when>{_WHEN})\s+(?:at\s+)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm)?"
    r"[.!]?", re.I)
_CLOCK_FIRST = re.compile(rf"\s+(?:(?:at|for)\s+)?(\d{{1,2}}(?::\d\d)?\s*(?:am|pm)|\d{{1,2}}:\d\d)\s+({_WHEN})(?=[.!]?$)", re.I)  # "for 7pm tomorrow"
_CALENDAR = re.compile(r"\s+(?:to|in|on)\s+(?:my|the)\s+calendar\b", re.I)


def parse_plan(message: str, now: datetime) -> Routine | str | None:
    message = " ".join(message.split())
    match = _ASK.match(message)
    if not match:
        return None
    rest = message[match.end():]
    slot = _SLOT.fullmatch(_CLOCK_FIRST.sub(r" \2 at \1", _CALENDAR.sub("", rest)))
    if not slot:
        return "unclear" if message.lower().startswith(("schedule ", "please schedule ")) or re.search(
            rf"\b(?:{_WHEN}|my calendar)\b", rest, re.I) else None

    hour = int(slot["hour"])
    minute = int(slot["minute"] or "0")
    if slot["half"]:
        if not 1 <= hour <= 12:
            return "unclear"
        hour = hour % 12 + (12 if slot["half"].lower() == "pm" else 0)
    elif slot["minute"] is None:
        return "unclear"
    if hour > 23 or minute > 59 or len(slot["title"]) > 120:
        return "unclear"

    first = now.date()
    when = slot["when"].lower()
    repeat = "Once"
    if when == "tomorrow":
        first += timedelta(days=1)
    elif when.startswith("every "):
        if when == "every day":
            repeat = "Daily"
        else:
            repeat = "Weekly"
            first += timedelta(days=(WEEKDAYS.index(when[6:]) - first.weekday()) % 7)
        if first == now.date() and (hour, minute) < (now.hour, now.minute):
            first += timedelta(days=1 if repeat == "Daily" else 7)
    elif when not in ("today", "tonight"):
        try:
            first = named_day(when, first)
        except ValueError:
            return "unclear"
    return Routine(title=slot["title"], first=first, start=f"{hour:02}:{minute:02}",
                   end=f"{(hour + 1) % 24:02}:{minute:02}", repeat=repeat, place="Activity")
