"""How the windows move: Apple-style springs that start quickly and settle softly.

Everything is timed by the clock, so a slow frame is skipped rather than played late.
With Windows' "Animation effects" switched off, everything jumps straight to its end.
"""

from __future__ import annotations

import ctypes
import math
import sys
import time
import tkinter as tk
from ctypes import wintypes

FRAME = 8  # ms; Windows rounds this up to its own timer, about 60 frames a second
_EXSTYLE, _LAYERED = -20, 0x00080000


def enabled() -> bool:
    """Follow Windows Settings > Accessibility > Visual effects > Animation effects."""
    if sys.platform != "win32":
        return True
    on = wintypes.BOOL(True)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def spring(t: float, response: float, damping: float = 1.0) -> float:
    """Where a spring is after `t` seconds: 0 at the start, 1 at rest. Under 1 damping it overshoots."""
    w = 2 * math.pi / response
    if damping >= 1:
        return 1 - (1 + w * t) * math.exp(-w * t)
    wd = w * math.sqrt(1 - damping * damping)
    return 1 - math.exp(-damping * w * t) * (math.cos(wd * t) + damping * w / wd * math.sin(wd * t))


class Spring:
    """A value with weight: it follows a goal that may move, can be pushed (`speed`), and never jumps."""

    def __init__(self, response: float, damping: float = 1.0, value: float = 0.0) -> None:
        self._pull, self._brake = (2 * math.pi / response) ** 2, 4 * math.pi / response * damping
        self.value, self.speed = value, 0.0

    def step(self, goal: float, dt: float) -> float:
        parts = max(1, math.ceil(dt * 125))  # small steps: a late frame can't make it swing up
        for _ in range(parts):
            self.speed += (self._pull * (goal - self.value) - self._brake * self.speed) * dt / parts
            self.value += self.speed * dt / parts
        return self.value


def mix(a: str, b: str, p: float) -> str:
    """The colour a share `p` of the way from `a` to `b`."""
    p = min(1.0, max(0.0, p))
    return "#" + "".join(f"{round(int(a[i:i+2], 16) * (1 - p) + int(b[i:i+2], 16) * p):02x}" for i in (1, 3, 5))


def animate(widget: tk.Misc, name: str, step, *, response: float = 0.35, damping: float = 1.0,
            curve=None, done=None) -> None:
    """Call step(0..1) every frame until it rests. Starting `name` again replaces the old run."""
    jobs = widget.__dict__.setdefault("_motion", {})
    stop(widget, name)
    if not enabled():
        step(1.0)
        if done:
            done()
        return
    curve = curve or (lambda t: spring(t, response, damping))
    start, length = time.perf_counter(), response * 1.6

    def frame() -> None:
        passed = time.perf_counter() - start
        try:
            if passed >= length:
                jobs.pop(name, None)
                step(1.0)
                if done:
                    done()
            else:
                jobs[name] = widget.after(FRAME, frame)
                step(curve(passed))
        except tk.TclError:
            stop(widget, name)  # its window closed halfway

    frame()


def stop(widget: tk.Misc, name: str) -> None:
    job = widget.__dict__.get("_motion", {}).pop(name, None)
    if job:
        try:
            widget.after_cancel(job)
        except tk.TclError:
            pass


def glide(widget, pixels: float) -> None:
    """Scroll a Text, or a Canvas whose yscrollincrement is 1. More wheel turns add up."""
    unit = "pixels" if isinstance(widget, tk.Text) else "units"
    left = widget.__dict__.get("_to_go", 0)
    total = pixels + (left if left * pixels > 0 else 0)  # turning back answers at once
    moved = 0

    def step(p: float) -> None:
        nonlocal moved
        by = round(total * p) - moved
        moved += by
        widget._to_go = total - moved
        if by:
            widget.yview_scroll(by, unit)

    animate(widget, "scroll", step, response=0.3, curve=lambda t: 1 - math.exp(-t * 13))


# -- fading ------------------------------------------------------------------

def _opacity(widget: tk.Misc, value: float | None) -> None:
    """See-through for a part of a window (Windows 8 and later). None: solid again."""
    if sys.platform != "win32":
        return
    user32 = ctypes.windll.user32
    handle = wintypes.HWND(widget.winfo_id())
    style = user32.GetWindowLongW(handle, _EXSTYLE)
    if value is None:
        user32.SetWindowLongW(handle, _EXSTYLE, style & ~_LAYERED)
    else:
        if not style & _LAYERED:
            user32.SetWindowLongW(handle, _EXSTYLE, style | _LAYERED)
        user32.SetLayeredWindowAttributes(handle, 0, int(255 * min(1.0, max(0.0, value))), 2)


def page_in(page: tk.Misc, dx: int = 0) -> None:
    """Fade a placed page in over the one below it while it slides `dx` pixels into place."""
    def step(p: float) -> None:
        _opacity(page, p * 1.4)  # solid a little before it stops moving
        page.place_configure(x=round(dx * (1 - p)))

    def done() -> None:
        _opacity(page, None)

    if enabled():
        _opacity(page, 0)  # before it is raised, or it flashes
    page.tkraise()
    animate(page, "page", step, response=0.38, done=done)


def appear(window, dx: int = 0, dy: int = 14) -> None:
    """Show a window that already has its place: it fades in and drifts there."""
    window.update_idletasks()
    x, y = (int(n) for n in window.geometry().split("+")[1:3])

    def step(p: float) -> None:
        window.attributes("-alpha", min(1.0, p * 1.3))
        window.geometry(f"+{x + round(dx * (1 - p))}+{y + round(dy * (1 - p))}")

    window.attributes("-alpha", 0.0)
    window.deiconify()
    animate(window, "window", step, response=0.4)


def vanish(window) -> None:
    """Fade a window out, then close it. It takes no more clicks while it goes."""
    if "leaving" in window.__dict__.get("_motion", {}):
        return
    stop(window, "window")
    window.grab_release()
    try:
        window.attributes("-disabled", True)
    except tk.TclError:
        pass  # not Windows
    animate(window, "leaving", lambda p: window.attributes("-alpha", 1 - p), response=0.16,
            done=window.destroy)
