"""Google calendars, to look at. Each comes through its "secret address in iCal format": nobody signs in here, and nothing can be changed there.

The links, and what they held last, stay in the data folder. Without internet the calendar shows what it knew.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dateutil.rrule import rrulestr
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..auth.api import require_login

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/google", dependencies=[Depends(require_login)])
DAY = timedelta(days=1)
BACK, AHEAD = 31 * DAY, 181 * DAY  # shortcut: only this much around today, until /api/routines is asked for the days that are looked at
EVERY = 600  # seconds from one look to the next
MOST = 40_000_000  # bytes
_LINE = re.compile(r'([A-Za-z0-9-]+)((?:;[^=:;]+=(?:"[^"]*"|[^":;]*))*):(.*)')
_LONG = re.compile(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


# -- reading a calendar ----------------------------------------------------------------------------------

def _parts(data: bytes) -> tuple[dict, list[dict]]:
    """What the calendar says about itself, and its events as {name: [(settings, value)]}."""
    text = re.sub(rb"\r?\n[ \t]", b"", data).decode("utf-8", "replace")  # joined first: a long line may break in the middle of a letter
    about, events, inside = {}, [], []
    for line in text.split("\n"):
        if not (found := _LINE.fullmatch(line.rstrip("\r"))):
            continue
        name, value = found[1].upper(), found[3]
        if name == "BEGIN":
            inside.append(value.upper())
            if inside == ["VCALENDAR", "VEVENT"]:
                events.append({})
        elif name == "END":
            del inside[-1:]
        elif inside == ["VCALENDAR"]:
            about[name] = value
        elif inside == ["VCALENDAR", "VEVENT"]:  # an alert inside an event has times of its own
            settings = dict(re.findall(r';([^=:;]+)="?([^":;]*)"?', found[2]))
            events[-1].setdefault(name, []).append((settings, value))
    return about, events


def _words(value: str) -> str:
    return " ".join(re.sub(r"\\(.)", lambda found: " " if found[1] in "nN" else found[1], value).split())


def _zone(name: str | None, other: ZoneInfo | None) -> ZoneInfo | None:
    try:
        return ZoneInfo(name) if name else other
    except (KeyError, ValueError, OSError):  # a name of its own, as Outlook gives them
        return other


def _when(item: tuple[dict, str], home: ZoneInfo | None) -> tuple[datetime, ZoneInfo | None]:
    """The clock where it happens, and its time zone. None: a whole day, or whatever clock is on the wall here."""
    settings, value = item
    if len(value) == 8:
        return datetime.strptime(value, "%Y%m%d"), None
    at = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    return at, UTC if value.endswith("Z") else _zone(settings["TZID"], home) if "TZID" in settings else None


def _moment(at: datetime, zone) -> datetime:
    return at.replace(tzinfo=zone).astimezone(UTC) if zone else at


def _here(at: datetime) -> datetime:
    """By this PC's clock."""
    return at.astimezone().replace(tzinfo=None) if at.tzinfo else at


def _times(event: dict, home, lower: datetime, upper: datetime, moved: set):
    """(begin, end) by this PC's clock, for each time it happens near these days."""
    start, zone = _when(event["DTSTART"][0], home)
    if "DTEND" in event:
        long = _moment(*_when(event["DTEND"][0], home)) - _moment(start, zone)
    elif "DURATION" in event:
        long = timedelta(**dict(zip(("weeks", "days", "hours", "minutes", "seconds"), (int(part or 0) for part in _LONG.fullmatch(event["DURATION"][0][1]).groups()))))
    else:
        long = DAY if len(event["DTSTART"][0][1]) == 8 else timedelta(0)
    if long < timedelta(0):
        return
    lower, upper, starts = lower - long - 2 * DAY, upper + 2 * DAY, [start]  # two days: no time zone is further away
    rule = event["RRULE"][0][1] if "RRULE" in event and "RECURRENCE-ID" not in event else ""
    if re.search(r"FREQ=(DAILY|WEEKLY|MONTHLY|YEARLY)", rule):
        def until(found) -> str:  # its last moment is told in world time, the series runs by the clock where it happens
            last = datetime.strptime(found[1], "%Y%m%dT%H%M%S")
            return "UNTIL=" + (last.replace(tzinfo=UTC).astimezone(zone) if zone else last).strftime("%Y%m%dT%H%M%S")
        starts = rrulestr(re.sub(r"UNTIL=(\d{8}T\d{6})Z", until, rule), dtstart=start).between(lower, upper, inc=True)
        moved = moved | {_moment(*_when((settings, value), home)) for settings, values in event.get("EXDATE", []) for value in values.split(",")}
    else:
        moved = set()
    for at in starts:
        if lower <= at <= upper and (begin := _moment(at, zone)) not in moved:
            yield _here(begin), _here(begin + long)


def _days(title: str, begin: datetime, finish: datetime, lower: datetime, upper: datetime):
    """One row for each day it touches, in the shape of the calendar's own events. An end at midnight belongs to the day before."""
    if finish.second or finish.microsecond:
        finish += timedelta(minutes=1)
    begin = begin.replace(second=0, microsecond=0)
    finish = max(begin + timedelta(minutes=1), finish.replace(second=0, microsecond=0))
    begin, finish = max(begin, lower), min(finish, upper)
    while begin < finish:
        midnight = begin.replace(hour=0, minute=0) + DAY
        stop = min(finish, midnight)
        all_day = stop == midnight and begin.hour == begin.minute == 0
        yield {"id": 0, "source": "google", "title": title, "first": begin.date().isoformat(), "start": begin.strftime("%H:%M"),
               "end": "23:59" if all_day else stop.strftime("%H:%M"), "repeat": "Once", "weekdays": [], "all_day": all_day,
               "color": "Other", "place": "Activity"}
        begin = stop


def events_of(data: bytes, now: datetime) -> list[dict]:
    """What happens around these days. Something odd in one event costs only that event."""
    about, events = _parts(data)
    home, today = _zone(about.get("X-WR-TIMEZONE"), None), now.replace(hour=0, minute=0, second=0, microsecond=0)
    lower, upper, moved, found = today - BACK, today + AHEAD, {}, []
    odd = (KeyError, ValueError, TypeError, AttributeError, OverflowError, OSError)
    for event in events:  # one time of a series that was changed stands for itself, and the series leaves it out
        try:
            if "RECURRENCE-ID" in event:
                moved.setdefault(event["UID"][0][1], set()).add(_moment(*_when(event["RECURRENCE-ID"][0], home)))
        except odd:
            continue
    for event in events:
        try:
            if "STATUS" in event and event["STATUS"][0][1].upper() == "CANCELLED":
                continue
            title = _words(event["SUMMARY"][0][1])[:120] if "SUMMARY" in event else ""
            for begin, finish in _times(event, home, lower, upper, moved.get(event["UID"][0][1] if "UID" in event else "", set())):
                found.extend(_days(title or "Untitled event", begin, finish, lower, upper))
        except odd:
            continue
    return found


def fetch(url: str) -> bytes:
    """ValueError, in words for the user, when there is no calendar behind it."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Deskmate"}), timeout=20) as answer:
            data = answer.read(MOST)
    except urllib.error.HTTPError as exc:
        raise ValueError("Google doesn't know that link. Copy it once more, the whole of it." if exc.code in (400, 401, 403, 404, 410)
                         else "Google has a problem just now. Try again later.") from exc
    except OSError as exc:
        raise ValueError("I can't reach Google. Is this PC online?") from exc
    if b"BEGIN:VCALENDAR" not in data[:1000]:
        raise ValueError("That link leads to a web page. Copy the one under \u201cSecret address in iCal format\u201d. It ends with .ics")
    return data


# -- the linked ones ---------------------------------------------------------------------------------------

class GoogleCalendar:
    """Every linked calendar. One for the PC's window, the phone and the chat."""

    def __init__(self, folder: Path, read=None, clock=datetime.now) -> None:
        self.folder, self._read, self._clock = folder, read or (lambda url: fetch(url)), clock
        self._lock, self.rows, self.trouble = threading.Lock(), [], {}
        try:
            self.links = json.loads((folder / "links.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.links = {}
        self._work_out()

    def _file(self, key: str) -> Path:
        return self.folder / f"{key}.ics"

    def _keep(self, path: Path, data: bytes) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        part.write_bytes(data)
        os.replace(part, path)

    def _work_out(self) -> None:
        found = []
        for key in self.links:
            try:
                found += events_of(self._file(key).read_bytes(), self._clock())
            except OSError:
                pass  # comes with the next look
        self.rows = sorted(found, key=lambda row: (row["first"], row["start"]))

    def state(self) -> list[dict]:
        """Without the links: whoever has one can read the calendar."""
        return [{"id": key, "name": link["name"], "trouble": self.trouble.get(key, "")} for key, link in self.links.items()]

    def add(self, url: str) -> list[dict]:
        url = re.sub(r"^webcals?://", "https://", url.strip())
        if not re.fullmatch(r"https://[^\s/]+/\S+", url):
            raise ValueError("That isn't the whole link. It starts with https:// and ends with .ics")
        data, key = self._read(url), hashlib.sha256(url.encode()).hexdigest()[:12]
        with self._lock:
            self._keep(self._file(key), data)
            self.links[key] = {"url": url, "name": _words(_parts(data)[0].get("X-WR-CALNAME", ""))[:80] or "Google Calendar"}
            self._keep(self.folder / "links.json", json.dumps(self.links).encode())
            self.trouble.pop(key, None)
            self._work_out()
        return self.state()

    def remove(self, key: str) -> list[dict]:
        with self._lock:
            if self.links.pop(key, None):
                self._keep(self.folder / "links.json", json.dumps(self.links).encode())
                self._file(key).unlink(missing_ok=True)
                self._work_out()
        return self.state()

    def refresh(self) -> None:
        """Look at all of them again. One that can't be reached keeps what it held."""
        for key, link in list(self.links.items()):
            try:
                data = self._read(link["url"])
            except ValueError as exc:
                self.trouble[key] = str(exc)
                continue
            with self._lock:
                if key in self.links:
                    self._keep(self._file(key), data)
                    self.trouble.pop(key, None)
        with self._lock:
            self._work_out()  # the days move on, news or not

    async def run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.refresh)
            except Exception:  # noqa: BLE001 - the next look may go well
                log.warning("could not look at the Google calendars", exc_info=True)
            await asyncio.sleep(EVERY)


class Link(BaseModel):
    url: str = Field(max_length=4000)


def get_google(request: Request) -> GoogleCalendar:
    return request.app.state.google_calendar


@router.get("")
def calendars(google: GoogleCalendar = Depends(get_google)):
    return google.state()


@router.post("", status_code=201)
def link_calendar(link: Link, google: GoogleCalendar = Depends(get_google)):
    try:
        return google.add(link.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None


@router.delete("/{key}")
def unlink_calendar(key: str, google: GoogleCalendar = Depends(get_google)):
    return google.remove(key)
