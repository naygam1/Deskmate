"""The pop-up menus: a rounded card that drifts in from where you clicked, with a tinted row under the mouse.

Click, or use Up, Down, Enter and Escape. Clicking anywhere else closes it.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font

from PIL import ImageTk

from . import desktop, motion, ui
from .backdrop import round_corners
from .layer import ICONS


class Menu(tk.Toplevel):
    def __init__(self, parent, items, x: int, y: int, above: bool = False) -> None:
        """`items` are (label, command), perhaps with the name of an icon and a shortcut, or None for a divider.
        Opens under (x, y), or above it near the floor."""
        super().__init__(parent, bg=ui.GLASS)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        scale = self.winfo_fpixels("1i") / 96

        def px(size: float) -> int:
            return round(size * scale)
        self.items, self.chosen = [item and (*item, "", "")[:4] for item in items], None
        face, small = font.Font(self, (ui.HOME_FONT, -px(14))), font.Font(self, (ui.HOME_FONT, -px(12)))
        self.row, self.pad, gap = px(34), px(6), px(13)
        start = self.pad + px(42 if any(item and item[2] for item in self.items) else 14)
        width = start + self.pad + px(14) + max(
            face.measure(label) + (px(30) + small.measure(keys) if keys else 0) for label, _, _, keys in filter(None, self.items))
        self.tops, top = [], self.pad
        for item in self.items:
            self.tops.append(top)
            top += self.row if item else gap
        height = top + self.pad
        self.canvas = canvas = tk.Canvas(self, width=width, height=height, bg=ui.GLASS, bd=0, highlightthickness=0)
        canvas.pack()
        canvas.create_line(px(8), 0, width - px(8), 0, fill=motion.mix(ui.GLASS, "#ffffff", .16))  # as on her other cards
        self.plate = ImageTk.PhotoImage(ui.plate((width - 2 * self.pad, self.row), px(9), ui.TINT), master=self)
        canvas.create_image(self.pad, 0, anchor="nw", image=self.plate, tags="lit", state="hidden")
        for i, (item, at) in enumerate(zip(self.items, self.tops)):
            if not item:
                canvas.create_line(self.pad + px(12), at + gap // 2, width - self.pad - px(12), at + gap // 2, fill=ui.EDGE)
                continue
            label, _command, icon, keys = item
            middle, soft = at + self.row // 2, dict(fill=ui.SECONDARY, tags=f"soft{i}")
            canvas.create_text(start, middle, text=label, anchor="w", font=face, fill=ui.PRIMARY, tags=f"row{i}")
            if icon:
                canvas.create_text(self.pad + px(21), middle, text=ui.ICONS[icon], font=(ICONS, -px(16)), **soft)
            if keys:
                canvas.create_text(width - self.pad - px(12), middle, text=keys, anchor="e", font=small, **soft)
        canvas.bind("<Motion>", lambda e: self.light(self._row(e.y)))
        canvas.bind("<Leave>", lambda _e: self.light(None))
        canvas.bind("<ButtonRelease-1>", lambda e: self.pick(self._row(e.y)))
        self.bind("<Down>", lambda _e: self.move(1))
        self.bind("<Up>", lambda _e: self.move(-1))
        self.bind("<Return>", lambda _e: self.pick(self.chosen))
        self.bind("<Escape>", lambda _e: motion.vanish(self))
        self.bind("<FocusOut>", lambda _e: motion.vanish(self))

        left, over, right, floor = desktop.work_area(self, (x, y))
        up = above or y + height > floor
        self.geometry(f"{width}x{height}+{max(left + 4, min(x, right - width - 8))}+{max(over + 4, y - height if up else y)}")
        self.update_idletasks()
        round_corners(self)
        motion.appear(self, dy=8 if up else -8)
        self.focus_force()

    def _row(self, y: int) -> int | None:
        for i, (item, at) in enumerate(zip(self.items, self.tops)):
            if item and at <= y < at + self.row:
                return i
        return None

    def light(self, row: int | None) -> None:
        if row == self.chosen:
            return
        for at, ink, soft in ((self.chosen, ui.PRIMARY, ui.SECONDARY), (row, ui.ON_TINT, ui.ON_TINT)):
            if at is not None:
                self.canvas.itemconfigure(f"row{at}", fill=ink)
                self.canvas.itemconfigure(f"soft{at}", fill=soft)
        self.chosen = row
        self.canvas.itemconfigure("lit", state="hidden" if row is None else "normal")
        if row is not None:
            self.canvas.coords("lit", self.pad, self.tops[row])

    def move(self, by: int) -> None:
        rows = [i for i, item in enumerate(self.items) if item]
        at = rows.index(self.chosen) + by if self.chosen in rows else (0 if by > 0 else -1)
        self.light(rows[at % len(rows)])

    def pick(self, row: int | None) -> None:
        if row is None or not self.winfo_exists():
            return
        command = self.items[row][1]
        motion.vanish(self)
        command()
