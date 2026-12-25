"""When the character speaks first. What it says comes from remarks.py; LINES are for when the model can't.

Quiet whenever unsure."""

from __future__ import annotations

import random
import time
from datetime import datetime

from .context import Context
from .watch import IGNORE

GAPS = {"often": 4 * 60.0, "normal": 8 * 60.0, "less": 25 * 60.0}  # roughly; never the same twice
SETTLE = 40.0  # something new is in front this long before she says anything about it
QUIET = "00:30-08:00"

LINES = {
    "back": ("You're back. That took a while.", "There you are. Everything okay?", "Oh, back already? Good."),
    "break": ("You've been at it for a long time. Take a break.", "Your eyes could use a rest. Five minutes?", "Get up and stretch a little."),
    "late": ("It's getting pretty late. Wrap it up soon?", "Still up? Don't push it too far tonight.", "It's late. Tomorrow is another day."),
    "morning": ("Good morning. Did you eat something yet?", "You're up. Good morning.", "Morning. What's the plan today?"),
    "coding": ("Need a hand thinking that code through?", "That project is taking a while. How far did you get?"),
    "editing video": ("How's the video looking?", "Working on another video?"),
    "studying or writing": ("How's the work going?", "Learning anything good?"),
    "making art": ("You've been on that a while. Can I see it later?", "How is the drawing coming along?"),
    "watching videos": ("What are you watching on {site}?", "Is it any good?", "Anything in there I would like?"),
    "reading": ("Found anything interesting on {site}?", "What are you reading?"),
    "scrolling": ("How long have you been scrolling {site}?", "Look up for a second."),
    "shopping": ("Buying something? Show me.", "Don't spend it all."),
    "listening to music": ("What are you listening to?",),
}


def in_quiet_hours(window: str, now: datetime) -> bool:
    try:
        start, end = (int(h) * 60 + int(m) for h, m in
                      (part.split(":") for part in window.split("-")))
    except (ValueError, AttributeError):
        return False
    minute = now.hour * 60 + now.minute
    if start == end:
        return False
    return start <= minute < end if start < end else minute >= start or minute < end


class CheckIns:
    def __init__(self, clock=time.monotonic, today=datetime.now) -> None:
        self.clock, self.today = clock, today
        self.level = "normal"   # "often", "normal", "less" or "off"
        self.quiet = QUIET
        self.break_minutes = 60
        self.bedtime = "23:00"
        self._last = clock()    # never the moment the app opens
        self._gap = self._roll()
        self._about: object = None  # the thing she last said something about
        self._ignored = 0       # times you were told to rest without answering
        self._done: dict[str, object] = {}
        self._said: list[str] = []

    def _roll(self) -> float:
        return GAPS.get(self.level, GAPS["normal"]) * random.uniform(0.6, 1.4)

    def answered(self) -> None:
        """You talked to it: that counts as talking, so the wait starts over."""
        self._ignored = 0
        self._last = self.clock()

    def consider(self, ctx: Context) -> str | None:
        """What to speak up about: "back", "late", "morning", "break", what you are doing, or None."""
        now, when = self.clock(), self.today()
        quiet = now - self._last
        if (self.level not in GAPS or ctx.away or ctx.busy or ctx.kind in ("call", "playing a game")
                or in_quiet_hours(self.quiet, when)):
            return None
        if ctx.returned_after >= 20 * 60 and quiet > 10 * 60:
            return self._speak("back")
        # wait for a pause in typing or mousing, not the middle of it
        if ctx.idle < 4 or (ctx.idle > 90 and ctx.kind != "watching videos") or quiet < self._gap / 2:
            return None
        day = when.date()
        if in_quiet_hours(self.bedtime + "-04:00", when) and self._done.get("late") != day:
            self._done["late"] = day
            return self._speak("late")
        if 5 <= when.hour < 11 and self._done.get("morning") != day:
            self._done["morning"] = day
            return self._speak("morning")
        if (ctx.minutes(ctx.session_since) >= self.break_minutes
                and now - float(self._done.get("break", -1e9)) >= self.break_minutes * 60):
            self._done["break"] = now
            return self._speak("break")
        if not ctx.app or ctx.app.lower() in IGNORE:
            return None
        # something new catches the eye sooner; the same old thing needs a longer silence
        if now - ctx.since < SETTLE or (ctx.seen == self._about and quiet < 2 * self._gap):
            return None
        self._about = ctx.seen
        return self._speak(ctx.kind)

    def _speak(self, topic: str) -> str:
        self._last, self._gap = self.clock(), self._roll()
        self._ignored += topic in ("late", "break")  # a passing comment needs no answer
        return topic

    def line(self, topic: str, site: str = "") -> str:
        """A ready-made line about `topic`, or empty when there is none."""
        lines = LINES.get(topic, ())
        choices = [x for x in lines if x not in self._said] or list(lines)
        if not choices:
            return ""
        line = random.choice(choices)
        self._said = [*self._said, line][-6:]
        return line.replace("{site}", site or "there")
