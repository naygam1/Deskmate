"""The mood: warmth and frustration that last between sessions and fade slowly."""

from __future__ import annotations

import time

FADE = 30 * 60.0  # one step back toward calm per half hour


class Mood:
    def __init__(self, saved: dict | None = None, clock=time.time) -> None:
        saved = saved or {}
        self.clock = clock
        self.warmth = float(saved.get("warmth", 0))
        self.frustration = float(saved.get("frustration", 0))
        self._at = float(saved.get("at", clock()))
        self._fade()

    def _fade(self) -> None:
        steps = int((self.clock() - self._at) // FADE)
        if steps > 0:
            self.warmth -= min(steps, abs(self.warmth)) * (1 if self.warmth > 0 else -1)
            self.frustration = max(0.0, self.frustration - steps)
            self._at += steps * FADE

    def feel(self, event: str) -> None:
        self._fade()
        change = {"petted": (1, -1), "talked": (0.5, -2), "ignored": (0, 1),
                  "dropped": (-0.5, 1), "rival": (-0.5, 1), "welcomed": (0.5, 0)}[event]
        self.warmth = max(-5.0, min(5.0, self.warmth + change[0]))
        self.frustration = max(0.0, min(5.0, self.frustration + change[1]))

    @property
    def sulking(self) -> bool:
        self._fade()
        return self.frustration >= 3

    def describe(self) -> str:
        """One line for the model; empty when she is simply herself."""
        self._fade()
        if self.frustration >= 3:
            return ("Your mood: sulky, because the user ignored you a few times. Show it a "
                    "little, then let it go if they are nice.")
        if self.frustration >= 1.5:
            return "Your mood: a bit grumpy right now."
        if self.warmth >= 3:
            return "Your mood: in a good mood with the user, a little softer than usual."
        return ""

    def saved(self) -> dict:
        return {"warmth": round(self.warmth, 2), "frustration": round(self.frustration, 2),
                "at": self._at}
