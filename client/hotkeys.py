"""Keyboard shortcuts that work from any program.

Only the registered combinations below are ever seen; no other typing is read.
"""

from __future__ import annotations

import ctypes
import queue
import sys
import threading

CTRL_ALT_NOREPEAT = 0x0001 | 0x0002 | 0x4000
WM_HOTKEY = 0x0312
SHORTCUTS = {"hide": ("H", "Ctrl+Alt+H"), "mute": ("M", "Ctrl+Alt+M"),
             "through": ("T", "Ctrl+Alt+T"), "ask": ("A", "Ctrl+Alt+A"),  # not Space: Claude's own quick box has that
             "talk": ("V", "Ctrl+Alt+V"), "control": ("C", "Ctrl+Alt+C"), "mic": ("X", "Ctrl+Alt+X")}


class Hotkeys:
    def __init__(self) -> None:
        self.pressed: queue.Queue[str] = queue.Queue()
        self.registered: set[str] = set()
        self._thread_id = 0
        ready = threading.Event()
        if sys.platform == "win32":
            threading.Thread(target=self._listen, args=(ready,), daemon=True).start()
            ready.wait(2)

    def _listen(self, ready: threading.Event) -> None:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        names = list(SHORTCUTS)
        for number, name in enumerate(names, start=1):
            if user32.RegisterHotKey(None, number, CTRL_ALT_NOREPEAT, ord(SHORTCUTS[name][0])):
                self.registered.add(name)
        ready.set()
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY and 1 <= message.wParam <= len(names):
                self.pressed.put(names[message.wParam - 1])
        for number in range(1, len(names) + 1):
            user32.UnregisterHotKey(None, number)

    def close(self) -> None:
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # quit
