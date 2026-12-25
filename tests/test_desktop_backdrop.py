import ctypes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from client import backdrop


def windows(monkeypatch, build):
    monkeypatch.setattr(backdrop, "sys", SimpleNamespace(
        platform="win32", getwindowsversion=lambda: SimpleNamespace(build=build)))


@pytest.mark.parametrize(("popup", "material"), [(False, 2), (True, 3)])
def test_requests_material_on_outer_window(monkeypatch, popup, material):
    windows(monkeypatch, 22621)
    hwnd = 0x100001234
    ancestor = Mock(return_value=hwnd)
    calls = []

    def record(window, attribute, pointer, length):
        calls.append((window, attribute, pointer._obj.value, length))
        return 0

    dwm = Mock(side_effect=record)
    libraries = {"user32": SimpleNamespace(GetAncestor=ancestor),
                 "dwmapi": SimpleNamespace(DwmSetWindowAttribute=dwm)}
    monkeypatch.setattr(ctypes, "WinDLL", libraries.__getitem__, raising=False)
    assert backdrop.apply_backdrop(SimpleNamespace(winfo_id=lambda: 123), popup=popup, title="#f2f1f7")
    ancestor.assert_called_once_with(123, 2)
    assert ancestor.restype is backdrop.wintypes.HWND
    assert calls == [(hwnd, 38, material, ctypes.sizeof(ctypes.c_int)),
                     (hwnd, 20, 1, ctypes.sizeof(backdrop.wintypes.BOOL)),
                     (hwnd, 35, 0xF7F1F2, ctypes.sizeof(backdrop.wintypes.DWORD))]


def test_older_windows_and_missing_dwm_preserve_flat_theme(monkeypatch):
    windows(monkeypatch, 22000)
    load = Mock(side_effect=OSError("unavailable"))
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    assert not backdrop.apply_backdrop(None)
    load.assert_not_called()
    windows(monkeypatch, 22621)
    assert not backdrop.apply_backdrop(None)
