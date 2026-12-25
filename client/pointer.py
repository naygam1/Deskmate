"""Touch control from the phone: taps, drags, scrolling and typing on the main screen.

Positions arrive as 0..1 fractions of the screenshot the phone is looking at (the
primary monitor, in real pixels), so they are mapped back the same way.
"""

from __future__ import annotations

import ctypes
import sys
import time

KEYS = {  # name: (virtual keys pressed together, extended?)
    "enter": ((0x0D,), False), "backspace": ((0x08,), False), "escape": ((0x1B,), False),
    "tab": ((0x09,), False), "space": ((0x20,), False), "up": ((0x26,), True), "down": ((0x28,), True),
    "left": ((0x25,), True), "right": ((0x27,), True), "home": ((0x24,), True), "end": ((0x23,), True),
    "pageup": ((0x21,), True), "pagedown": ((0x22,), True), "delete": ((0x2E,), True),
    "win": ((0x5B,), True), "alt_tab": ((0x12, 0x09), False), "copy": ((0x11, 0x43), False),
    "paste": ((0x11, 0x56), False), "undo": ((0x11, 0x5A), False), "select_all": ((0x11, 0x41), False),
}


class Win32:
    """The few Windows calls touch control needs."""

    def __init__(self) -> None:
        self.user32 = ctypes.windll.user32
        self.user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
        self.user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]

    def _real_pixels(self):
        return self.user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))

    def size(self) -> tuple[int, int]:
        old = self._real_pixels()
        try:
            return self.user32.GetSystemMetrics(0), self.user32.GetSystemMetrics(1)
        finally:
            if old:
                self.user32.SetThreadDpiAwarenessContext(old)

    def where(self) -> tuple[int, int]:
        """The pointer's place now, in the same pixels as move()."""
        from ctypes import wintypes

        point, old = wintypes.POINT(), self._real_pixels()
        try:
            self.user32.GetCursorPos(ctypes.byref(point))
            return point.x, point.y
        finally:
            if old:
                self.user32.SetThreadDpiAwarenessContext(old)

    def move(self, x: int, y: int) -> None:
        old = self._real_pixels()
        try:
            self.user32.SetCursorPos(int(x), int(y))
        finally:
            if old:
                self.user32.SetThreadDpiAwarenessContext(old)

    def button(self, which: str, down: bool) -> None:
        flag = {("left", True): 0x02, ("left", False): 0x04,
                ("right", True): 0x08, ("right", False): 0x10}[(which, down)]
        self.user32.mouse_event(flag, 0, 0, 0, 0)

    def wheel(self, notches: int) -> None:
        self.user32.mouse_event(0x0800, 0, 0, ctypes.c_ulong(notches * 120 & 0xFFFFFFFF).value, 0)

    def keys(self, codes: tuple[int, ...], extended: bool) -> None:
        flag = 0x01 if extended else 0
        for code in codes:
            self.user32.keybd_event(code, 0, flag, 0)
        for code in reversed(codes):
            self.user32.keybd_event(code, 0, flag | 0x02, 0)

    def type(self, text: str) -> None:
        from ctypes import wintypes

        class KeyInput(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]

        class Union(ctypes.Union):
            _fields_ = [("ki", KeyInput), ("pad", ctypes.c_byte * 32)]

        class Input(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("u", Union)]

        units = text.encode("utf-16-le")
        for i in range(0, len(units), 2):
            scan = int.from_bytes(units[i:i + 2], "little")
            for flags in (0x0004, 0x0006):  # unicode down, unicode up
                event = Input(1, Union(ki=KeyInput(0, scan, flags, 0, 0)))
                self.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))
            time.sleep(0.003)


class Pointer:
    def __init__(self, system=None) -> None:
        self.system = system or Win32()
        self.held = False  # a drag in progress

    def _at(self, event: dict) -> None:
        width, height = self.system.size()
        x = min(max(float(event.get("x", 0.5)), 0.0), 1.0)
        y = min(max(float(event.get("y", 0.5)), 0.0), 1.0)
        self.system.move(round(x * (width - 1)), round(y * (height - 1)))

    def handle(self, event: dict) -> None:
        """Raises ValueError for something it doesn't know."""
        kind = event.get("kind")
        if kind in ("tap", "double", "right", "down", "move", "up", "scroll"):
            self._at(event)
        if kind == "tap":
            self.system.button("left", True); self.system.button("left", False)
        elif kind == "double":
            for _ in range(2):
                self.system.button("left", True); self.system.button("left", False)
                time.sleep(0.05)
        elif kind == "right":
            self.system.button("right", True); self.system.button("right", False)
        elif kind == "down":
            self.system.button("left", True); self.held = True
        elif kind == "move":
            pass  # the cursor (and anything being dragged) already moved
        elif kind == "up":
            if self.held:
                self.system.button("left", False)
            self.held = False
        elif kind == "scroll":
            self.system.wheel(max(-20, min(20, int(event.get("amount", 0)))))
        elif kind == "key":
            if event.get("key") not in KEYS:
                raise ValueError(f"unknown key {event.get('key')!r}")
            self.system.keys(*KEYS[event["key"]])
        elif kind == "text":
            self.system.type(str(event.get("text", ""))[:500])
        else:
            raise ValueError(f"unknown input {kind!r}")

    def release(self) -> None:
        """Never leave the mouse button stuck down (e.g. the phone lost its connection)."""
        if self.held:
            self.system.button("left", False)
            self.held = False


def available() -> bool:
    return sys.platform == "win32"
