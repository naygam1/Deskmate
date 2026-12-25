"""Your real mouse in other hands: it glides, so you can follow it, and it is yours the moment you move it, until you let go of it."""

from __future__ import annotations

import threading
import time

SLACK = 12  # pixels of your own movement that take it back; less is the desk shaking
STILL = 2.0  # seconds it has to lie still before she takes it again


def _apart(a, b) -> float:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


class Mouse:
    """`system` is client.pointer.Win32."""

    def __init__(self, system, sleep=time.sleep) -> None:
        self.system, self.sleep = system, sleep
        self._left: tuple[int, int] | None = None  # where she left it; None while it isn't hers
        self._lock = threading.Lock()              # the window looks at it while her thread moves it

    def let_go(self) -> None:
        with self._lock:
            self._left = None

    def taken(self) -> bool:
        """You moved it since she did."""
        with self._lock:
            return bool(self._left) and _apart(self.system.where(), self._left) > SLACK

    def rest(self, off) -> None:
        """You have it: waits until it has lain still for a moment, or until `off` says that she doesn't need it any more."""
        still, at = 0.0, self.system.where()
        while still < STILL and not off():
            self.sleep(.05)
            now = self.system.where()
            still, at = still + .05 if _apart(now, at) < 3 else 0.0, now
        self.let_go()

    def glide(self, x: int, y: int) -> bool:
        """To that place. False when you took it, before or on the way."""
        if self.taken():
            return False
        start = self.system.where()
        steps = max(1, round((.22 + min(.45, _apart(start, (x, y)) / 3000)) / .008))
        yours = 0.0
        for i in range(1, steps + 1):
            part = i / steps
            part = part * part * (3 - 2 * part)  # softly off, softly there
            with self._lock:
                if i > 1:
                    yours += _apart(self.system.where(), self._left)
                    if yours > SLACK:
                        self._left = None
                        return False
                self.system.move(round(start[0] + (x - start[0]) * part), round(start[1] + (y - start[1]) * part))
                self._left = self.system.where()
            self.sleep(.008)
        return True

    def click(self, x: int, y: int, times: int = 1) -> bool:
        """At that place. False when the pointer isn't there: you moved it, or a game holds it inside its window."""
        for _ in range(times):
            with self._lock:
                if _apart(self.system.where(), (x, y)) > 3:
                    return False
                self.system.button("left", True)
                self.sleep(.03)
                self.system.button("left", False)
            self.sleep(.06)
        return True


class Tag:
    """The small sign beside the pointer while she has it. Clicks go through it."""

    def __init__(self, root) -> None:
        self.root, self.layer, self._words, self._art = root, None, None, None

    def draw(self, text: str, scale: float):
        from . import ui
        from .cards import _pill
        from .layer import STRONG, paint, words

        mask = words(text, round(13 * scale), face=STRONG)
        size = mask.width + round(22 * scale), mask.height + round(9 * scale)
        art = _pill(size, True, 0.0, False, ui.CONTROL).convert("RGBa")
        paint(art, mask, ui.ON_TINT, size[0] / 2, size[1] / 2)
        return art

    def follow(self, text: str) -> None:
        """Show `text` beside the pointer; nothing hides it."""
        if not text:
            if self.layer and self._words is not None:
                self.layer.withdraw()
            self._words = None
            return
        if not self.layer:
            from . import desktop
            from .layer import Layer
            self.layer = Layer(self.root)
            desktop.set_click_through(self.layer, True)
        scale = self.root.winfo_fpixels("1i") / 96
        if text != self._words:
            self._words, self._art = text, self.draw(text, scale)
        x, y = self.root.winfo_pointerxy()
        self.layer.show(self._art, x + round(16 * scale), y + round(20 * scale))
