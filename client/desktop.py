"""Small Windows questions: where the floor is, is the user here, what is in front."""

from __future__ import annotations

import ctypes
import os
import sys

WINDOWS = sys.platform == "win32"


def work_area(root, point: tuple[float, float] | None = None) -> tuple[int, int, int, int]:
    """Usable area (no taskbar) of the screen at `point`, or of the main one."""
    if WINDOWS:
        from ctypes import wintypes

        if point is not None:
            class MonitorInfo(ctypes.Structure):
                _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT),
                            ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

            user32 = ctypes.WinDLL("user32")
            user32.MonitorFromPoint.restype = wintypes.HMONITOR
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
            monitor = user32.MonitorFromPoint(
                wintypes.POINT(int(point[0]), int(point[1])), 2)  # nearest screen
            info = MonitorInfo(ctypes.sizeof(MonitorInfo))
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                return info.work.left, info.work.top, info.work.right, info.work.bottom
        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, root.winfo_screenwidth(), root.winfo_screenheight() - 48


def set_click_through(window, on: bool) -> bool:
    """Let mouse clicks pass through a Tk window to whatever is underneath."""
    if not WINDOWS:
        return False
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32")
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    get, put = user32.GetWindowLongW, user32.SetWindowLongW
    get.argtypes = [wintypes.HWND, ctypes.c_int]
    put.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    handle = user32.GetAncestor(wintypes.HWND(window.winfo_id()), 2)
    if not handle:
        return False
    style = get(handle, -20)
    style = style | 0x00080000 | 0x00000020 if on else style & ~0x00000020
    put(handle, -20, style)
    return True


def _physical_monitors():
    """(handle, count) pairs for each physical monitor; caller must destroy them."""
    from ctypes import wintypes

    class Physical(ctypes.Structure):
        _fields_ = [("handle", wintypes.HANDLE), ("name", ctypes.c_wchar * 128)]

    user32, dxva2 = ctypes.WinDLL("user32"), ctypes.WinDLL("dxva2")
    monitors = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                                  ctypes.c_void_p, wintypes.LPARAM)
    user32.EnumDisplayMonitors(None, None, callback(lambda h, *_: monitors.append(h) or True), 0)
    found = []
    for monitor in monitors:
        count = wintypes.DWORD(0)
        if not dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(monitor),
                                                              ctypes.byref(count)):
            continue
        array = (Physical * count.value)()
        if dxva2.GetPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(monitor), count, array):
            found.extend(item.handle for item in array)
    return dxva2, found


def brightness() -> list[int | None]:
    """Each screen's brightness 0-100; None where the screen does not allow it."""
    if not WINDOWS:
        return []
    from ctypes import wintypes

    dxva2, handles = _physical_monitors()
    levels = []
    for handle in handles:
        low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
        ok = dxva2.GetMonitorBrightness(wintypes.HANDLE(handle), ctypes.byref(low),
                                        ctypes.byref(now), ctypes.byref(high))
        levels.append(int(now.value) if ok else None)
        dxva2.DestroyPhysicalMonitor(wintypes.HANDLE(handle))
    return levels


def set_brightness(levels: list[int | None]) -> int:
    """Set each screen (same order as brightness()). Returns how many changed."""
    if not WINDOWS:
        return 0
    from ctypes import wintypes

    dxva2, handles = _physical_monitors()
    changed = 0
    for handle, level in zip(handles, levels + [None] * len(handles)):
        if level is not None and dxva2.SetMonitorBrightness(wintypes.HANDLE(handle),
                                                            max(0, min(100, int(level)))):
            changed += 1
        dxva2.DestroyPhysicalMonitor(wintypes.HANDLE(handle))
    return changed


def fullscreen_busy() -> bool:
    """True while a game, video or presentation fills the screen."""
    if not WINDOWS:
        return False
    state = ctypes.c_int(0)
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return False
    return state.value in (2, 3, 4)


def minimize_all() -> bool:
    """Like the taskbar's "show desktop", but never brings windows back. Nothing is closed."""
    if not WINDOWS:
        return False
    tray = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    return bool(tray) and bool(ctypes.windll.user32.PostMessageW(tray, 0x111, 419, 0))  # WM_COMMAND, minimize all


def idle_seconds() -> float:
    """Seconds since the last key press or mouse move. Never records which."""
    if not WINDOWS:
        return 0.0

    class LastInput(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

    info = LastInput(ctypes.sizeof(LastInput))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000.0


def front_handle() -> int | None:
    """The window in front, unless it is one of our own."""
    if not WINDOWS:
        return None
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    window = user32.GetForegroundWindow()
    if not window:
        return None
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
    return None if pid.value == os.getpid() else int(window)


def window_info(window: int) -> tuple[str, str]:
    """(program name, title) of a given window."""
    return front_window(window)


def front_window(window: int | None = None) -> tuple[str, str]:
    """(program name, window title) of the window in front; empty if unknown."""
    if not WINDOWS:
        return "", ""
    from ctypes import wintypes

    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    kernel32.OpenProcess.restype = wintypes.HANDLE
    window = window or user32.GetForegroundWindow()
    if not window:
        return "", ""
    title = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(wintypes.HWND(window), title, 300)
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(pid))
    if pid.value == os.getpid():
        return "", ""
    name = ""
    handle = kernel32.OpenProcess(0x1000, False, pid.value)
    if handle:
        buffer, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(
                wintypes.HANDLE(handle), 0, buffer, ctypes.byref(size)):
            name = os.path.basename(buffer.value)
        kernel32.CloseHandle(wintypes.HANDLE(handle))
    return name, title.value
