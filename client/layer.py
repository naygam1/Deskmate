"""Windows without a box around them: you see exactly the picture they are given, soft edges and shadows included.

Where the picture is see-through, clicks go to whatever is below. Pictures are "RGBa" (colours already
multiplied by how solid they are), which is what Windows blends. words() has Windows draw the letters,
so every script and sign she may use is there.
"""

from __future__ import annotations

import ctypes
import math
import tkinter as tk
from ctypes import wintypes
from functools import cache, lru_cache

TEXT, STRONG = "Segoe UI Variable Text", "Segoe UI Variable Text Semibold"
SYMBOLS, ICONS = "Segoe UI Symbol", "Segoe Fluent Icons"
_THIN = [round(255 * (v / 255) ** 1.5) for v in range(256)]  # Windows draws light letters on dark a little fat


class _Header(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG),
                ("planes", wintypes.WORD), ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6)]


@cache
def _windows():
    user32, gdi32 = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    handle, number, flags, pointer = wintypes.HANDLE, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p
    for call, gives, *takes in (
            (gdi32.CreateCompatibleDC, handle, handle), (gdi32.DeleteDC, number, handle),
            (gdi32.SelectObject, handle, handle, handle), (gdi32.DeleteObject, number, handle),
            (gdi32.CreateDIBSection, handle, handle, pointer, flags, pointer, handle, flags),
            (gdi32.CreateFontW, handle, *[number] * 5, *[flags] * 8, wintypes.LPCWSTR),
            (gdi32.SetTextColor, flags, handle, flags), (gdi32.SetBkMode, number, handle, number),
            (user32.DrawTextW, number, handle, wintypes.LPCWSTR, number, pointer, flags),
            (user32.GetWindowLongW, number, handle, number), (user32.SetWindowLongW, number, handle, number, number),
            (user32.UpdateLayeredWindow, number, handle, handle, pointer, pointer, handle, pointer, flags, pointer, flags)):
        call.restype, call.argtypes = gives, takes
    return user32, gdi32


class _Sheet:
    """Pixels that both Windows and Python can reach."""

    def __init__(self, width: int, height: int) -> None:
        self._gdi = _windows()[1]
        self.length, self.pixels = width * height * 4, ctypes.c_void_p()
        self.dc = self._gdi.CreateCompatibleDC(None)
        header = _Header(40, width, -height, 1, 32)
        self._bitmap = self._gdi.CreateDIBSection(self.dc, ctypes.byref(header), 0, ctypes.byref(self.pixels), None, 0)
        if not self._bitmap:
            raise OSError(f"Windows has no room for a picture of {width} x {height}")
        self._before = self._gdi.SelectObject(self.dc, self._bitmap)

    def close(self) -> None:
        self._gdi.SelectObject(self.dc, self._before)
        self._gdi.DeleteObject(self._bitmap)
        self._gdi.DeleteDC(self.dc)


@cache
def _font(face: str, size: int):
    return _windows()[1].CreateFontW(-size, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 4, 0, face)  # 4: soft grey edges


@lru_cache(maxsize=32)
def words(text: str, size: int, width: int = 4000, face: str = TEXT):
    """`text` as an "L" picture, letters `size` pixels high, on as many lines as `width` asks for."""
    from PIL import Image
    user32, gdi32 = _windows()
    room, wrap = wintypes.RECT(0, 0, max(1, width), 0), 0x10 | 0x800 | 0x2000  # break lines, "&" is no shortcut, break long words too
    sheet = _Sheet(1, 1)
    before = gdi32.SelectObject(sheet.dc, _font(face, size))
    user32.DrawTextW(sheet.dc, text, -1, ctypes.byref(room), wrap | 0x400)  # only measure
    gdi32.SelectObject(sheet.dc, before)
    sheet.close()
    across, down = max(1, room.right), max(1, room.bottom)
    sheet = _Sheet(across, down)
    before = gdi32.SelectObject(sheet.dc, _font(face, size))
    gdi32.SetTextColor(sheet.dc, 0xffffff)
    gdi32.SetBkMode(sheet.dc, 1)
    user32.DrawTextW(sheet.dc, text, -1, ctypes.byref(room), wrap)
    pixels = ctypes.string_at(sheet.pixels, sheet.length)
    gdi32.SelectObject(sheet.dc, before)
    sheet.close()
    return Image.frombytes("RGBA", (across, down), pixels, "raw", "BGRA").getchannel("G").point(_THIN)


def solid(color: str) -> tuple[int, int, int, int]:
    return *(int(color[i:i + 2], 16) for i in (1, 3, 5)), 255


def paint(canvas, mask, color: str, x: float, y: float, share: float = 1.0, scale: float = 1.0) -> None:
    """Paint `color` through `mask`, centred on (x, y), which may lie between two pixels."""
    from PIL import Image
    left, top = x - mask.width * scale / 2, y - mask.height * scale / 2
    size = math.ceil(mask.width * scale) + 1, math.ceil(mask.height * scale) + 1
    mask = mask.transform(size, Image.AFFINE, (1 / scale, 0, (math.floor(left) - left) / scale, 0, 1 / scale,
                                               (math.floor(top) - top) / scale), Image.BILINEAR)
    if share < 1:
        mask = mask.point(lambda v: round(v * share))
    canvas.paste(solid(color), (math.floor(left), math.floor(top)), mask)


def lay(canvas, picture, x: float, y: float, share: float = 1.0, scale: float = 1.0) -> None:
    """Put an ordinary "RGBA" picture on the canvas, its middle at (x, y)."""
    from PIL import Image
    if scale != 1:
        picture = picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))))
    mask = picture.getchannel("A")
    picture.putalpha(255)
    canvas.paste(picture.convert("RGBa"), (round(x - picture.width / 2), round(y - picture.height / 2)),
                 mask if share >= 1 else mask.point(lambda v: round(v * share)))
    picture.putalpha(mask)


@lru_cache(maxsize=24)
def badge(sign: str, size: int, fill: str, ink: str, rim: str):
    """A small round sign."""
    from . import ui
    art = ui.plate((size, size), size // 2, fill, rim)
    around, art = art.getchannel("A"), art.convert("RGBa")
    paint(art, words(sign, round(size * .56), face=ICONS), ink, size / 2, size / 2)
    art = art.convert("RGBA")
    art.putalpha(around)
    return art


class Layer(tk.Toplevel):
    """A window above the others that takes clicks, but never the keyboard. show() puts a picture on it."""

    def __init__(self, root: tk.Misc) -> None:
        from PIL import Image
        super().__init__(root)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry("1x1+-32000+-32000")
        self.update_idletasks()  # Windows makes it now
        self._user, self._sheet, self._size, self.picture = _windows()[0], None, (0, 0), None
        self.handle = int(self.wm_frame(), 16)
        self._user.SetWindowLongW(self.handle, -20, self._user.GetWindowLongW(self.handle, -20) | 0x80000 | 0x08000000)
        # The first picture has to come while the window is there, out of sight: Tk makes a window that gets
        # it while hidden an ordinary grey one again.
        self.show(Image.new("RGBa", (1, 1)), -32000, -32000)
        self.withdraw()

    def show(self, picture, x: int, y: int, share: float = 1.0) -> None:
        """`picture` appears with its corner at (x, y): moved and drawn in one go, so nothing ever trembles."""
        if picture.size != self._size:
            if self._sheet:
                self._sheet.close()
            self._sheet, self._size = _Sheet(*picture.size), picture.size
            self.geometry("%dx%d+%d+%d" % (*picture.size, x, y))  # Tk has to know how far it reaches for the mouse
            self.update_idletasks()
        if picture is not self.picture:
            ctypes.memmove(self._sheet.pixels, picture.tobytes("raw", "BGRa"), self._sheet.length)
            self.picture = picture
        blend = wintypes.DWORD(round(255 * min(1.0, max(0.0, share))) << 16 | 1 << 24)
        if not self._user.UpdateLayeredWindow(
                self.handle, None, ctypes.byref(wintypes.POINT(x, y)), ctypes.byref(wintypes.SIZE(*self._size)),
                self._sheet.dc, ctypes.byref(wintypes.POINT(0, 0)), 0, ctypes.byref(blend), 2):
            raise OSError("Windows did not take the figure's picture")
        if self.state() == "withdrawn":
            self.deiconify()

    def destroy(self) -> None:
        if self._sheet:
            self._sheet.close()
            self._sheet = None
        super().destroy()
