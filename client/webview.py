"""Adapter between the Tk event loop and the native Rust window host."""

from __future__ import annotations

import ctypes
import json
import os
import queue
from functools import cache
from pathlib import Path

_RELEASE = Path(__file__).with_name("lib") / "deskmate_ui.dll"  # built by rust/build-desktop.ps1


@cache
def native() -> ctypes.CDLL:
    """Load the Rust library and declare the window ABI once."""
    path = Path(os.environ.get("DESKMATE_UI_DLL") or _RELEASE)
    if not path.is_absolute():
        raise OSError("DESKMATE_UI_DLL must point to an absolute file path")
    lib = ctypes.CDLL(str(path))  # WebView2Loader.dll lies beside it

    hwnd, text, rgb = ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32
    signatures = {
        "open": (ctypes.c_int32, hwnd, text, text, text, rgb),
        "close": (None, hwnd),
        "frame": (ctypes.c_int32, hwnd, ctypes.c_bool),
        "next": (ctypes.c_char_p, hwnd),
        "send": (None, hwnd, text),
        "visible": (None, hwnd, ctypes.c_bool),
        "color": (None, hwnd, rgb),
        "focus": (None, hwnd),
        "reload": (None, hwnd),
    }
    try:
        for name, (result, *args) in signatures.items():
            function = getattr(lib, f"deskmate_view_{name}")
            function.argtypes, function.restype = args, result
    except AttributeError as exc:
        raise OSError("The window library (client/lib/deskmate_ui.dll) doesn't fit this version") from exc
    return lib


def _check(code: int) -> None:
    if code < 0:
        raise OSError(f"The native window returned 0x{code & 0xffffffff:08x}")


def _rgb(color: str) -> int:
    try:
        return int(color.removeprefix("#"), 16) & 0xffffff
    except (AttributeError, ValueError):
        return 0xffffff


class _Inbox(queue.Queue):
    """Poll only between Windows messages. COM callbacks never enter Tk."""

    def __init__(self, hwnd: int) -> None:
        super().__init__()
        self._hwnd = hwnd

    def _poll(self) -> None:
        if super().empty():
            while raw := native().deskmate_view_next(self._hwnd):
                message = json.loads(raw)
                if isinstance(message, dict):
                    self.put(message)
                    break

    def empty(self) -> bool:
        self._poll()
        return super().empty()

    def get(self, block=True, timeout=None) -> dict:
        self._poll()
        return super().get(block, timeout)


class WebView:
    """There is one Rust host per HWND. Reopening replaces the failed browser."""

    def __init__(self, hwnd: int, folders: dict[str, Path], data: Path, color: str = "#ffffff") -> None:
        self._hwnd = hwnd
        self.inbox = _Inbox(hwnd)
        for folder in (*folders.values(), data):
            folder.mkdir(parents=True, exist_ok=True)
        _check(native().deskmate_view_open(hwnd, str(folders["mate"].resolve()), str(folders["pictures"].resolve()),
                                      str(data.resolve()), _rgb(color)))

    def send(self, message: dict) -> None:
        native().deskmate_view_send(self._hwnd, json.dumps(message, separators=(",", ":")))

    def visible(self, on: bool) -> None:
        native().deskmate_view_visible(self._hwnd, on)

    def focus(self) -> None:
        native().deskmate_view_focus(self._hwnd)

    def color(self, color: str) -> None:
        native().deskmate_view_color(self._hwnd, _rgb(color))

    def reload(self) -> None:
        native().deskmate_view_reload(self._hwnd)

    def close(self) -> None:
        native().deskmate_view_close(self._hwnd)


class Frameless:
    """Rust handles resizing, focus and frame metrics inside the Windows message loop."""

    def __init__(self, hwnd: int) -> None:
        self._hwnd = hwnd
        _check(native().deskmate_view_frame(hwnd, True))

    def close(self) -> None:
        native().deskmate_view_frame(self._hwnd, False)
