"""The alarm clock and the timers of this PC: what is set, what rings now, and what was slept through.

Nothing here draws or makes a sound; App does that. All of it is in alarms.json, so a restart forgets nothing.
An alarm keeps the next local time it rings ("due"), found once by the Rust model the phone uses too. That way
a clock that jumps (summer time, a correction) can neither ring it twice nor step over it.

His phone has the same alarms. `shared` is what all his devices know, in rows as server/api/alarms.py explains them;
App swaps them with the server. Each device rings by itself, so nobody oversleeps because another one is off.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import secrets
import sys
import time
from datetime import date, datetime
from pathlib import Path

from .native import model

LIMIT = 10 * 60  # seconds: noticed this late it still rings, and this long it rings
LONGEST = 100 * 3600  # a timer
KEPT = 30 * 24 * 3600 * 1000  # milliseconds: so long his devices remember what is gone
SHAPE = ("id", "minute", "days", "label", "on", "date")


def _label(text) -> str:
    return " ".join(str(text or "").split())[:80]


def _clean(row: dict) -> dict:
    """An alarm as it may be kept. ValueError when it isn't one."""
    minute, days, day = int(row["minute"]), sorted({int(day) for day in row.get("days") or ()}), row.get("date") or None
    if not 0 <= minute < 1440 or not set(days) <= set(range(7)):
        raise ValueError("That isn't a time.")
    if day:
        date.fromisoformat(day)
    return {"minute": minute, "days": days, "label": _label(row.get("label")), "on": bool(row.get("on", True)),
            "date": None if days else day}


def _seconds(value) -> int:
    seconds = int(value)
    if not 0 < seconds <= LONGEST:
        raise ValueError("A timer runs for a second at least, and a hundred hours at most.")
    return seconds


def _found(rows: list[dict], number, what: str) -> dict:
    for row in rows:
        if row["id"] == number:
            return row
    raise ValueError(f"That {what} isn't here any more.")


def _new(rows: list[dict]) -> int:
    return max([0, *(row["id"] for row in rows)]) + 1


def _due(day: str, minute: int) -> str:
    return f"{day}T{minute // 60:02}:{minute % 60:02}"


def _told(alarm: dict) -> dict:
    """An alarm as his other devices get it. A single one goes with its day, so that it is over everywhere once that has passed."""
    on = bool(alarm["on"] and alarm["due"])
    return {"minute": alarm["minute"], "days": alarm["days"], "label": alarm["label"], "on": on,
            "date": alarm["due"][:10] if on and not alarm["days"] else None}


def _by_now(row: dict | None, here: str) -> dict | None:
    """The same at this minute: a single alarm whose time has come is over."""
    over = row and row["on"] and row["date"] and _due(row["date"], row["minute"]) <= here
    return {**row, "on": False, "date": None} if over else row


def _makes_sense(key: str, row: dict) -> bool:
    """May this shared row be acted on? One of a newer version, or a broken one, is left alone: it must never stop the clock."""
    try:
        if type(row["changed"]) is not int:
            return False
        if key == "mornings":
            return all(date.fromisoformat(day) and type(minute) is int and 0 <= minute < 1440 for day, minute, _why in row["days"])
        if key.startswith("quiet "):
            return row["until"] is None or type(row["until"]) is int
        if key == "wake":
            return all(map(date.fromisoformat, row["skip"]))
        return bool(row.get("gone") or _clean(row))
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def keep(path: Path, data) -> None:
    """Write all of it or nothing: a power cut must not leave half a file under the right name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with open(part, "w", encoding="utf-8") as file:
        json.dump(data, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(part, path)


class Alarms:
    """OSError or ValueError when this PC's library doesn't know alarms, or the file can't be read just now."""

    def __init__(self, path: Path, clock=time.time, steady=time.monotonic, local=datetime.fromtimestamp, think=None) -> None:
        self.path, self.clock, self.steady, self.local, self.think = path, clock, steady, local, think or model
        self.alarms: list[dict] = []
        self.timers: list[dict] = []
        self.calls: list[dict] = []  # what rings at its "at": found due, or snoozed
        self.ringing: dict | None = None
        self.version = 0  # goes up with every change
        self.shared: dict[str, dict] = {}
        self.told = 0  # goes up with every change his other devices have to hear of
        self.woke = ""  # the last day his calendar woke him here
        self._minute = ""
        self.lost = False  # the file was broken: whatever was set is gone
        self._since = 0.0  # when the ringing began
        self._seen: tuple[float, float] | None = None  # both clocks at the last tick
        self.shown()
        self._load()

    # -- the file ----------------------------------------------------------------------

    def _load(self) -> None:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return
        except UnicodeDecodeError:
            text = ""
        try:
            data = json.loads(text)
            alarms = [{"id": int(row["id"]), "key": row.get("key") or secrets.token_hex(6), **_clean(row), "due": row.get("due")} for row in data["alarms"]]
            shared = {key: row for key, row in (data.get("shared") or {}).items() if _makes_sense(key, row)}
            woke = str(data.get("woke") or "")
            timers = [{"id": int(row["id"]), "label": _label(row["label"]), "seconds": _seconds(row["seconds"]),
                       "ends": row["ends"] and float(row["ends"]), "left": row["left"] and float(row["left"])}
                      for row in data["timers"]]
            calls = [{**row, "id": int(row["id"]), "at": float(row["at"])} for row in data["calls"]
                     if row["kind"] in ("alarm", "timer")]
            for alarm in alarms:
                if alarm["due"]:
                    datetime.fromisoformat(alarm["due"])
                elif alarm["on"]:
                    self._plan(alarm)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"alarms: alarms.json can't be read ({exc!r}); it is kept as alarms.broken.json")
            os.replace(self.path, self.path.with_suffix(".broken.json"))
            self.lost = True
        else:
            self.alarms, self.timers, self.calls, self.shared, self.woke = alarms, timers, calls, shared, woke
            for alarm in alarms:
                alarm["told"] = _told(alarm) if alarm["key"] in shared else None
            if all(alarm["told"] for alarm in alarms):
                self._mornings()
            else:  # set before his devices shared them
                self._keep()

    def _keep(self) -> None:
        self.version += 1
        self._note()
        self._mornings()
        rings = [self.ringing] if self.ringing else []
        try:
            keep(self.path, {"alarms": [{key: value for key, value in alarm.items() if key != "told"} for alarm in self.alarms if alarm["id"] > 0],
                             "timers": self.timers, "calls": rings + self.calls, "shared": self.shared, "woke": self.woke})
        except OSError as exc:
            print(f"alarms: couldn't save them ({exc})")

    # -- alarms ------------------------------------------------------------------------

    def _here(self, at: float | None = None) -> str:
        return self.local(self.clock() if at is None else at).strftime("%Y-%m-%dT%H:%M")

    def _plan(self, alarm: dict) -> None:
        """Find the next time it rings, after this minute."""
        here = self._here()
        row = {key: alarm.get(key) for key in SHAPE}
        due = self.think("alarms", {"items": [row], "now": here, "clock24": True})["items"][0]["next"] if alarm["on"] else None
        alarm["due"] = due

    def save(self, row: dict) -> dict:
        """Set an alarm, or change the one with this id."""
        if (row.get("id") or 0) < 0:
            return self._skip(row["id"], not row.get("on", True))
        old = next((alarm for alarm in self.alarms if alarm["id"] == row.get("id")), None)
        alarm = {"id": old["id"] if old else _new(self.alarms), "key": old["key"] if old else secrets.token_hex(6), **_clean(row),
                 "told": old and old["told"]}
        self._plan(alarm)
        if alarm["on"] and not alarm["due"]:
            raise ValueError("That time has passed. Pick a later one.")
        self._drop(alarm)
        self.alarms = [alarm if other is old else other for other in self.alarms] if old else [*self.alarms, alarm]
        self._keep()
        return {key: alarm[key] for key in SHAPE}

    def remove(self, number) -> None:
        if number < 0:
            self._skip(number, True)
            return
        alarm = _found(self.alarms, number, "alarm")
        self.alarms.remove(alarm)
        self._drop(alarm)
        self._keep()

    def _forget(self, number) -> bool:
        """It was changed or removed: what it still had to ring is off. Was there anything?"""
        rest = [call for call in self.calls if (call["kind"], call["id"]) != ("alarm", number)]
        rang = bool(self.ringing) and (self.ringing["kind"], self.ringing["id"]) == ("alarm", number)
        found = rang or len(rest) < len(self.calls)
        self.calls = rest
        if rang:
            self.ringing = None
        return found

    def _drop(self, alarm: dict) -> None:
        """The same, when it was him, here: then it is off everywhere."""
        if self._forget(alarm["id"]):
            self._quiet([alarm["key"]], None)

    def shown(self, clock24: bool = True) -> dict:
        """What the model says about every alarm. A snoozed one is on, and rings when the snooze is over."""
        now = self.clock()
        snoozed = {call["id"]: call["at"] for call in self.calls if call["kind"] == "alarm"}
        rows = [{**{key: alarm[key] for key in SHAPE}, "on": alarm["on"] or alarm["id"] in snoozed} for alarm in self.alarms]
        view = self.think("alarms", {"items": rows, "now": self._here(now), "clock24": clock24})
        if snoozed:
            for item in view["items"]:
                if item["id"] in snoozed:
                    at = snoozed[item["id"]]
                    item.update({"next": self._here(at), "in": f"{max(1, math.ceil((at - now) / 60))} min", "snoozed": True})
            view["next"] = min((item for item in view["items"] if item["next"]), key=lambda item: item["next"], default=None)
        return view

    # -- the same ones on his phone ------------------------------------------------------

    def _tell(self, key: str, row: dict) -> None:
        self.shared[key] = {**row, "changed": max(int(self.clock() * 1000), self.shared.get(key, {}).get("changed", 0) + 1)}
        self.told += 1

    def _quiet(self, keys: list[str], until: int | None) -> None:
        """What rang under these keys is dealt with, or rings again at `until` (milliseconds)."""
        for key in keys:
            self._tell(f"quiet {key}", {"gone": True, "until": until})

    def _note(self) -> None:
        """Find what he changed here. That one rang and is over now is no change: every device sees that by itself, or
        one whose clock is a second behind would hear "it is off" before it rings."""
        here, own = self._here(), [alarm for alarm in self.alarms if alarm["id"] > 0]
        for alarm in own:
            new = _told(alarm)
            if new not in (alarm["told"], _by_now(alarm["told"], here)):
                self._tell(alarm["key"], new)
            alarm["told"] = new
        keys, old = {alarm["key"] for alarm in own}, int(self.clock() * 1000) - KEPT
        for key in [key for key, row in self.shared.items() if "minute" in row and key not in keys]:
            self._tell(key, {"gone": True})
        self.shared = {key: row for key, row in self.shared.items() if not row.get("gone") or row["changed"] > old}

    def take(self, sent: dict, rows: dict) -> None:
        """The server's answer to what was `sent`: the newest of every row."""
        heard = False
        for key, row in rows.items():
            mine = self.shared.get(key)
            if row != mine and mine == sent.get(key) and _makes_sense(key, row):  # else he changed it here while the answer was on its way
                self._hear(key, row)
                heard = True
        if heard:
            self._keep()

    def _hear(self, key: str, row: dict) -> None:
        """Take over one row. The mornings and what is quiet are looked up when they are needed."""
        self.shared[key] = row
        if key in ("wake", "mornings") or key.startswith("quiet "):
            return
        if not row.get("gone"):
            self._hear_alarm(key, row)
            return
        for alarm in [alarm for alarm in self.alarms if alarm["key"] == key]:
            self.alarms.remove(alarm)
            self._forget(alarm["id"])

    def _hear_alarm(self, key: str, row: dict) -> None:
        new = _by_now(_clean(row), self._here())
        old = next((alarm for alarm in self.alarms if alarm["key"] == key), None)
        twin = None if old else next((alarm for alarm in self.alarms if alarm["id"] > 0 and _told(alarm) == new), None)
        if twin:  # he set the same one here too: every device keeps the one with the smaller key
            self._tell(max(key, twin["key"]), {"gone": True})
            twin["key"] = min(key, twin["key"])
            return
        if not old or _told(old) != new:
            alarm = {"id": old["id"] if old else _new(self.alarms), "key": key, **new}
            self._plan(alarm)
            alarm["told"] = _told(alarm)
            self._forget(alarm["id"])
            self.alarms = [alarm if other is old else other for other in self.alarms] if old else [*self.alarms, alarm]

    def _heed(self) -> None:
        """What he stopped or snoozed on another device is stopped or snoozed here too."""
        soon = self.clock() * 1000 + 300_000  # a word from the future was said by a clock that ran ahead: it must not silence what is to come
        for call in [call for call in (self.ringing, *self.calls) if call and call["kind"] == "alarm"]:
            words = [self.shared[f"quiet {key}"] for key in call.get("keys", ()) if f"quiet {key}" in self.shared]
            word, rang = max(words, key=lambda row: row["changed"], default=None), call.get("rang", call["at"])
            if not word or not rang * 1000 <= word["changed"] <= soon or call is not self.ringing and call["at"] * 1000 == word["until"]:
                continue
            if call is self.ringing:
                self.ringing = None
            else:
                self.calls.remove(call)
            if word["until"]:
                self.calls.append({**call, "at": word["until"] / 1000, "rang": rang})

    def _mornings(self) -> None:
        """His next mornings by the calendar, as his phone worked them out: alarms with an id below zero."""
        wish, late = self.shared.get("wake", {}), self._here(self.clock() - LIMIT)
        busy, coming = {call["id"] for call in (self.ringing, *self.calls) if call and call["kind"] == "alarm"}, []
        for day, minute, why in self.shared.get("mornings", {}).get("days", []) if wish.get("on") else []:
            number, due, on = -date.fromisoformat(day).toordinal(), _due(day, minute), day not in wish["skip"]
            if number not in busy and day > self.woke and due > late:
                coming.append({"id": number, "key": "wake", "minute": minute, "days": [], "label": _label(why), "on": on, "date": day, "due": due if on else None})
        self.alarms = [alarm for alarm in self.alarms if alarm["id"] > 0 or alarm["id"] in busy] + coming[:3]

    def _skip(self, number: int, skip: bool) -> dict:
        """One of those mornings he sleeps in, or not after all. Nothing else can be changed about them here."""
        alarm, day, wish = _found(self.alarms, number, "alarm"), date.fromordinal(-number).isoformat(), self.shared["wake"]
        days = {other for other in wish["skip"] if other >= self._here()[:10]} - {day}
        self._tell("wake", {**wish, "skip": sorted(days | {day} if skip else days)})
        self._drop(alarm)
        self._keep()
        return {key: alarm[key] for key in SHAPE}

    # -- timers ------------------------------------------------------------------------

    def start_timer(self, seconds, label="") -> dict:
        seconds = _seconds(seconds)
        timer = {"id": _new(self.timers), "label": _label(label), "seconds": seconds, "ends": self.clock() + seconds, "left": None}
        self.timers.append(timer)
        self._keep()
        return timer

    def pause_timer(self, number) -> None:
        """Hold it, or let it go on."""
        timer, now = _found(self.timers, number, "timer"), self.clock()
        if timer["left"] is None:
            timer.update(left=max(0.0, timer["ends"] - now), ends=None)
        else:
            timer.update(left=None, ends=now + timer["left"])
        self._keep()

    def more_timer(self, number, seconds) -> None:
        timer, seconds = _found(self.timers, number, "timer"), _seconds(seconds)
        timer["seconds"] += seconds
        timer["ends" if timer["left"] is None else "left"] += seconds
        self._keep()

    def remove_timer(self, number) -> None:
        self.timers.remove(_found(self.timers, number, "timer"))
        self._keep()

    # -- ringing -----------------------------------------------------------------------

    def tick(self) -> list[dict]:
        """Move on to this moment. `ringing` is what should be heard now; what was slept through is handed back, once."""
        now, steady = self.clock(), self.steady()
        passed = steady - self._seen[1] if self._seen else math.inf  # really, whatever the clock on the wall did
        jump = now - self._seen[0] - passed if self._seen else 0.0
        self._seen = now, steady
        before = len(self.calls), self.ringing
        if abs(jump) > 5:  # the clock was set: timers and snoozes count real time, so they move along
            for row in self.timers + self.calls:
                key = "at" if "at" in row else "ends"
                row[key] = row[key] and row[key] + jump
            if abs(jump) > 2 * 3600:  # it was all wrong before
                for alarm in self.alarms:
                    self._plan(alarm)
            self._keep()

        here = self._here(now)
        for alarm in self.alarms:
            if alarm["on"] and alarm["due"] and alarm["due"] <= here:
                late = (datetime.fromisoformat(here) - datetime.fromisoformat(alarm["due"])).total_seconds()
                self.calls.append({"kind": "alarm", "id": alarm["id"], "keys": [alarm["key"]], "label": alarm["label"], "minute": alarm["minute"],
                                   "at": now - min(late, passed)})  # stepped over by a jump: it rings now
                if alarm["id"] < 0:  # once a morning, even if his calendar changes after it
                    self.woke = alarm["date"]
                if not alarm["days"]:
                    alarm.update(on=False, date=None)
                self._plan(alarm)
        for timer in [timer for timer in self.timers if timer["ends"] and timer["ends"] <= now]:
            self.timers.remove(timer)
            self.calls.append({"kind": "timer", "id": timer["id"], "label": timer["label"], "minute": None,
                               "seconds": timer["seconds"], "at": timer["ends"]})

        self._heed()
        missed = []
        if self.ringing and steady - self._since >= LIMIT:  # nobody came
            missed.append(self.ringing)
            self.ringing = None
        for call in sorted(self.calls, key=lambda call: call["at"]):
            if call["at"] > now:
                break
            if now - call["at"] >= LIMIT:
                missed.append(call)
            elif self.ringing:
                continue  # its turn comes when this one is dealt with
            else:
                self.ringing, self._since = call, steady
                if call["kind"] == "alarm":
                    call["rang"] = call["at"]
                for twin in [other for other in self.calls if other is not call and call["kind"] == other["kind"] == "alarm"
                             and other["minute"] == call["minute"] and other["at"] - call["at"] < 60]:
                    self.calls.remove(twin)  # two alarms for one minute ring once, or stopping one would start the other
                    call["label"] = ", ".join(filter(None, (call["label"], twin["label"])))
                    call["keys"] = [*call.get("keys", ()), *twin.get("keys", ())]
            self.calls.remove(call)
        if before != (len(self.calls), self.ringing) or missed:
            self._keep()
        elif here != self._minute:  # a morning he skipped may be over
            self._mornings()
        self._minute = here
        return missed

    def stop(self) -> dict | None:
        call, self.ringing = self.ringing, None
        if call:
            self._quiet(call.get("keys", []), None)
            self._keep()
        return call

    def snooze(self, minutes: float) -> dict | None:
        call, self.ringing = self.ringing, None
        if call:
            until = int((self.clock() + minutes * 60) * 1000)
            self._quiet(call.get("keys", []), until)
            self.calls.append({**call, "at": until / 1000})
            self._keep()
        return call

    def next_ring(self) -> float | None:
        """When this PC has to be awake next."""
        times = [call["at"] for call in self.calls] + [timer["ends"] for timer in self.timers if timer["ends"]]
        times += [datetime.fromisoformat(alarm["due"]).timestamp() for alarm in self.alarms if alarm["due"]]
        return min(times, default=None)


class Waker:
    """Wakes the PC from sleep just before something rings, and keeps it awake while it does."""

    EARLY = 20  # seconds: the speakers need a moment too

    def __init__(self) -> None:
        self._at, self._timer = None, None

    def arm(self, at: float | None) -> None:
        if at == self._at or sys.platform != "win32":
            return
        kernel = ctypes.WinDLL("kernel32")
        kernel.CreateWaitableTimerW.restype = ctypes.c_void_p
        kernel.SetWaitableTimer.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_int64), ctypes.c_long, ctypes.c_void_p,
                                            ctypes.c_void_p, ctypes.c_int)
        kernel.CancelWaitableTimer.argtypes = (ctypes.c_void_p,)
        self._timer = self._timer or kernel.CreateWaitableTimerW(None, True, None)
        self._at = at
        if at is None:
            kernel.CancelWaitableTimer(self._timer)
        else:  # in steps of 100 ns since 1601, as Windows counts
            when = ctypes.c_int64(int((at - self.EARLY + 11_644_473_600) * 10_000_000))
            kernel.SetWaitableTimer(self._timer, ctypes.byref(when), 0, None, None, True)

    @staticmethod
    def hold(on: bool) -> None:
        if sys.platform == "win32":  # the screen too, or nobody sees what rings
            ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(0x80000003 if on else 0x80000000))
