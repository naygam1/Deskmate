"""How loud the PC is (for dancing to the beat) and how loud you are.

Reads Windows' own level meters: one number between 0 and 1. Nothing is
recorded, kept or sent anywhere.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from collections import deque


class _GUID(ctypes.Structure):
    _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort),
                ("d", ctypes.c_ubyte * 8)]

    @classmethod
    def of(cls, text: str) -> "_GUID":
        h = text.replace("-", "")
        return cls(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16),
                   (ctypes.c_ubyte * 8)(*bytes.fromhex(h[16:])))


def _method(pointer, index: int, *types):
    """The COM method at `index` in the object's table."""
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)
    function = prototype(table[index])
    return lambda *args: function(pointer, *args)


class LevelMeter:
    """Call level() from the thread that created it."""

    def __init__(self, microphone: bool = False) -> None:
        self._meter = None
        if sys.platform != "win32":
            return
        try:
            ole32 = ctypes.windll.ole32
            ole32.CoInitialize(None)
            enumerator, device, meter = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
            if ole32.CoCreateInstance(
                    ctypes.byref(_GUID.of("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
                    ctypes.byref(_GUID.of("A95664D2-9614-4F35-A746-DE8DB63617E6")),
                    ctypes.byref(enumerator)) != 0:
                return
            # default output device or microphone, then its peak meter
            if _method(enumerator, 4, ctypes.c_int, ctypes.c_int,
                       ctypes.POINTER(ctypes.c_void_p))(int(microphone), 0, ctypes.byref(device)) != 0:
                return
            if _method(device, 3, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p,
                       ctypes.POINTER(ctypes.c_void_p))(
                    ctypes.byref(_GUID.of("C02216F6-8C67-4B5B-9D00-D008E73E0064")), 23, None,
                    ctypes.byref(meter)) != 0:
                return
            self._meter = meter
            self._peak = _method(meter, 3, ctypes.POINTER(ctypes.c_float))
        except (OSError, AttributeError):
            self._meter = None

    @property
    def works(self) -> bool:
        return self._meter is not None

    def level(self) -> float:
        if self._meter is None:
            return 0.0
        value = ctypes.c_float(0.0)
        try:
            if self._peak(ctypes.byref(value)) != 0:
                return 0.0
        except OSError:
            return 0.0
        return max(0.0, min(1.0, value.value))


class Beats:
    """A beat is a level that jumps above the recent average."""

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._recent: deque[float] = deque(maxlen=45)  # about 1.5 s of ticks
        self._last = 0.0

    def feed(self, level: float) -> bool:
        average = sum(self._recent) / len(self._recent) if self._recent else 0.0
        self._recent.append(level)
        now = self.clock()
        hit = (len(self._recent) > 8 and level > 0.04 and level > average * 1.18
               and now - self._last > 0.28)
        if hit:
            self._last = now
        return hit


class TooLoud:
    """True when the average over about a second passes the limit, so a cough or a slam doesn't count."""
    WAIT = 8  # seconds between reminders

    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._recent: deque[float] = deque(maxlen=20)
        self._quiet_until = 0.0
        self.level = 0.0

    def feed(self, level: float, limit: float) -> bool:
        self._recent.append(level)
        self.level = sum(self._recent) / self._recent.maxlen
        if self.level < limit or self.clock() < self._quiet_until:
            return False
        self._quiet_until = self.clock() + self.WAIT
        return True


class Microphone(threading.Thread):
    """Watches the default microphone's volume and sets `loud` when it stays over `limit`."""

    def __init__(self, limit: float, ignore=lambda: False) -> None:
        super().__init__(daemon=True)
        self.limit, self.ignore = limit, ignore
        self.level = 0.0
        self.loud, self.stopped = threading.Event(), threading.Event()

    def run(self) -> None:
        if sys.platform != "win32":
            return
        winmm, watch = ctypes.windll.winmm, TooLoud()
        mono_16k = (ctypes.c_ushort * 9)(1, 1, 16000, 0, 32000, 0, 2, 16, 0)  # WAVEFORMATEX
        while not self.stopped.is_set():
            # shortcut: a new default mic is noticed only when one is plugged in or out; use device events if that's missed
            devices, handle = winmm.waveInGetNumDevs(), ctypes.c_void_p()
            # The meter needs an open microphone. It gets no buffers, so no sound ever reaches this program.
            if winmm.waveInOpen(ctypes.byref(handle), ctypes.c_uint(-1), mono_16k, None, None, 0) == 0:
                winmm.waveInStart(handle)
            meter, heard = LevelMeter(microphone=True), time.monotonic()
            # five minutes of exact silence means muted or stuck, so open it afresh
            while (not self.stopped.wait(0.05) and winmm.waveInGetNumDevs() == devices
                   and time.monotonic() - heard < 300):
                level = meter.level()
                if level:
                    heard = time.monotonic()
                # her own voice from the speakers isn't you
                if watch.feed(0.0 if self.ignore() else level, self.limit):
                    self.loud.set()
                self.level = watch.level
            if handle:
                winmm.waveInReset(handle)
                winmm.waveInClose(handle)
