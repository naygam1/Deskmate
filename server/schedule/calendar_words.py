"""Short, explicit calendar requests. Their text never becomes a device command."""
import re
from datetime import date, datetime, timedelta

from .routines import Routine

_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_DAY = "|".join(_DAYS)
_WHEN = rf"every\s+(?:day|{_DAY})|today|tomorrow|on\s+\d{{4}}-\d{{2}}-\d{{2}}"
_ASK = re.compile(r"^(?:please\s+)?(?:add|schedule)\s+", re.I)
_SLOT = re.compile(
    rf"(?P<title>.+?)\s+(?P<when>{_WHEN})\s+(?:at\s+)?"
    r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?\s*(?P<half>am|pm)?"
    r"(?:\s+to\s+my\s+calendar)?[.!]?", re.I)


def parse_plan(message: str, now: datetime) -> Routine | str | None:
    message = " ".join(message.split())
    match = _ASK.match(message)
    if not match:
        return None
    rest = message[match.end():]
    slot = _SLOT.fullmatch(rest)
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
    elif when.startswith("on "):
        try:
            first = date.fromisoformat(when[3:])
        except ValueError:
            return "unclear"
    elif when.startswith("every "):
        if when == "every day":
            repeat = "Daily"
        else:
            repeat = "Weekly"
            first += timedelta(days=(_DAYS.index(when[6:]) - first.weekday()) % 7)
        if first == now.date() and (hour, minute) < (now.hour, now.minute):
            first += timedelta(days=1 if repeat == "Daily" else 7)
    return Routine(title=slot["title"], first=first, start=f"{hour:02}:{minute:02}",
                   end=f"{(hour + 1) % 24:02}:{minute:02}", repeat=repeat, place="Activity")
