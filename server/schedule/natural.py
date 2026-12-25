"""Reminders asked for in plain words.

Deliberately strict and deterministic: a reminder is only made when the message
is clearly "remind me ..." (or "wake me ..."), and the time is worked out here,
never by the language model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

_ASK = re.compile(
    r"^(?:.*?[.!]\s+)?\s*(?:(?:hey|hi|oh|ok|okay|alright|thanks|thank you|also|and|so|yes|yeah)[\s,]+)*"  # said out loud, it seldom comes alone
    r"(?:(?:can|could|will|would)\s+you\s+)?(?:please\s+)?"
    r"(?:(?:don'?t forget to\s+)?remind me|set (?:a |me a )?reminder|(?P<wake>wake me(?: up)?))\b"
    r"[\s,:]*(?P<rest>.*?)(?:\s*,?\s*please)?[\s.!?]*$",
    re.IGNORECASE | re.DOTALL,
)
_NUMBER = r"(\d+(?:\.\d+)?|an?|one|two|three|four|five|six|seven|eight|nine|ten|half an?)"
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
          "seven": 7, "eight": 8, "nine": 9, "ten": 10, "half a": 0.5, "half an": 0.5}
_UNIT = r"(seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)"
_IN = re.compile(rf"\b(?:in|after)\s+{_NUMBER}\s*{_UNIT}\b(?:\s+from now)?", re.IGNORECASE)
_EVERY = re.compile(rf"\bevery\s+(?:{_NUMBER}\s*)?{_UNIT}\b", re.IGNORECASE)
_DAILY = re.compile(r"\b(?:every\s*day|daily|every (?:night|morning|evening))\b", re.IGNORECASE)
_DAY = r"(tomorrow|tonight|today|this (?:morning|afternoon|evening))"
_AT = re.compile(
    r"\b(?:at\s+(\d{1,2})(?:[:.h](\d{2}))?\s*(a\.?m\.?|p\.?m\.?)?(?!\d)|at\s+(noon|midnight))",
    re.IGNORECASE)
_DAY_WORD = re.compile(rf"\b{_DAY}\b", re.IGNORECASE)
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_WEEKDAY = "|".join(WEEKDAYS)
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
NAMED_DAY = (rf"(?:(?:on|this|next)\s+)+(?:{_WEEKDAY})(?:\s+next\s+week)?|on\s+(?:\d{{4}}-\d\d-\d\d|"
             rf"(?:the\s+)?\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH}|{_MONTH}\s+\d{{1,2}}(?:st|nd|rd|th)?)")
_NAMED = re.compile(rf"\b(?:{NAMED_DAY}|every\s+(?:{_WEEKDAY}))\b|^(?:{_WEEKDAY})\b|\b(?:{_WEEKDAY})(?:\s+next\s+week)?$", re.IGNORECASE)
_MORE_DAYS = re.compile(rf"\b(?:weekdays|weekends|(?:and|to)\s+(?:{_WEEKDAY}))\b", re.IGNORECASE)


@dataclass(frozen=True)
class Request:
    title: str
    due: datetime
    every: float | None = None  # seconds between repeats


def _seconds(number: str | None, unit: str) -> float:
    number = (number or "1").lower()
    value = _WORDS.get(number) or float(number)
    unit = unit.lower()
    scale = (1 if unit.startswith("s") else 60 if unit.startswith("m")
             else 3600 if unit.startswith("h") else 86400)
    return value * scale


def named_day(words: str, today: date) -> date:
    """The day that "next friday", "on friday next week", "on 5 January" or "on 2027-01-05" means. ValueError when there is none."""
    words = words.lower()
    if whole := re.search(r"\d{4}-\d\d-\d\d", words):
        return date.fromisoformat(whole[0])
    if number := re.search(r"\d+", words):
        month = "janfebmaraprmayjunjulaugsepoctnovdec".index(re.search(_MONTH, words)[0][:3]) // 3 + 1
        day = date(today.year, month, int(number[0]))
        return day if day >= today else day.replace(year=today.year + 1)
    ahead = WEEKDAYS.index(re.search(_WEEKDAY, words)[0]) - today.weekday()
    return today + timedelta(days=ahead + 7 if "next week" in words else ahead % 7 or 7 * ("next" in words))


def _clock_time(match: re.Match, day: str, now: datetime, on: date | None = None) -> datetime | None:
    named = (match.group(4) or "").lower()
    if named:
        hour, minute, half = (12 if named == "noon" else 0), 0, "24h"
    else:
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        half = (match.group(3) or "").lower().replace(".", "")
    if hour > 23 or minute > 59 or (half in ("am", "pm") and not 1 <= hour <= 12):
        return None
    if half == "pm":
        hours = [hour % 12 + 12]
    elif half == "am":
        hours = [hour % 12]
    elif half == "24h" or hour == 0 or hour > 12:
        hours = [hour]
    elif day in ("tonight", "this evening", "this afternoon"):
        hours = [hour % 12 + 12] if not (day == "tonight" and hour in (12, 1, 2, 3, 4)) else [hour % 12]
    elif day in ("tomorrow", "this morning"):
        hours = [hour % 24]
    else:  # "at 1": whichever 1 o'clock comes next
        hours = [hour % 12, hour % 12 + 12]

    if on:  # "on friday at 3" is in the afternoon, "at 8" in the morning
        return now.replace(year=on.year, month=on.month, day=on.day, hour=hours[-1] if hours[0] < 7 else hours[0], minute=minute, second=0, microsecond=0)
    first = now + timedelta(days=1 if day == "tomorrow" else 0)
    options = [first.replace(hour=h, minute=minute, second=0, microsecond=0) for h in hours]
    later = [o for o in options if o > now]
    if later:
        return min(later)
    return min(options) + timedelta(days=1)


def parse(message: str, now: datetime) -> Request | str | None:
    """A Request; "unclear" if it asks for one without a usable time; else None."""
    asked = _ASK.match(message or "")
    if not asked:
        return None
    rest = " ".join(asked.group("rest").split())
    every = due = None

    repeat = _EVERY.search(rest)
    if repeat:
        every = _seconds(repeat.group(1), repeat.group(2))
        due = now + timedelta(seconds=every)
        rest = rest[:repeat.start()] + rest[repeat.end():]
    daily = _DAILY.search(rest)
    if daily:
        every = 86400.0
        rest = rest[:daily.start()] + rest[daily.end():]

    relative = _IN.search(rest)
    if relative:
        due = now + timedelta(seconds=_seconds(relative.group(1), relative.group(2)))
        rest = rest[:relative.start()] + rest[relative.end():]
    else:
        at = _AT.search(rest)
        if at:
            rest = " ".join((rest[:at.start()] + rest[at.end():]).split()).strip(" ,.-")
            named, word = _NAMED.search(rest), _DAY_WORD.search(rest)
            if found := named or word:
                rest = rest[:found.start()] + rest[found.end():]
            if named:
                try:
                    due = _clock_time(at, "", now, named_day(named[0], now.date()))
                except ValueError:
                    return "unclear"
                if due and due <= now and not re.search(r"\d", named[0]):  # it is that day, but too late for it
                    due += timedelta(days=7)
                if named[0].lower().startswith("every"):
                    every = 7 * 86400.0
            else:
                due = _clock_time(at, word.group(1).lower() if word else "", now)

    if due is None or due <= now or (every is not None and every < 60) or _MORE_DAYS.search(rest):
        return "unclear"
    title = re.sub(r"^(?:to|that|about)\s+", "", " ".join(rest.split()).strip(" ,.-"),
                   flags=re.IGNORECASE)
    title = re.sub(r"\s+(?:to|at|on)$", "", title, flags=re.IGNORECASE)
    title = title or ("wake up" if asked.group("wake") else "")
    if not title:
        return "unclear"
    return Request(title[:500], due, every)
