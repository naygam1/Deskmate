"""Opt a mapped Tk window into the Windows 11 system backdrop."""

import ctypes
import sys
from ctypes import wintypes
from tkinter import TclError


def _attributes(window):
    """A setter for the window's desktop-manager attributes, or None without a native window."""
    ancestor = ctypes.WinDLL("user32").GetAncestor
    ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
    ancestor.restype = wintypes.HWND
    hwnd = ancestor(window.winfo_id(), 2)  # GA_ROOT: Tk's outer native frame
    if not hwnd:
        return None
    set_attribute = ctypes.WinDLL("dwmapi").DwmSetWindowAttribute
    set_attribute.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
    set_attribute.restype = ctypes.c_long  # HRESULT
    return lambda number, value: set_attribute(hwnd, number, ctypes.byref(value), ctypes.sizeof(value)) == 0


def round_corners(window) -> bool:
    """Give a borderless window Windows 11's rounded corners and shadow."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
        return False
    try:
        put = _attributes(window)
        return bool(put and put(33, ctypes.c_int(2)))
    except (OSError, AttributeError, TclError):
        return False


def apply_backdrop(window, *, popup=False, dark=True, title: str | None = None) -> bool:
    """Request Mica for a main window or Desktop Acrylic for a transient window.

    `title` (#rrggbb) paints the title bar in that colour instead."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 22621:
        return False
    try:
        put = _attributes(window)
        if not put or not put(38, ctypes.c_int(3 if popup else 2)):
            return False
        put(20, wintypes.BOOL(dark))
        if title:
            put(35, wintypes.DWORD(int(title[5:7] + title[3:5] + title[1:3], 16)))  # 0x00bbggrr
        return True
    except (OSError, AttributeError, TclError):
        return False
