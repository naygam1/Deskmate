"""Small cards in the corner of the screen: a reminder, something that rings, something you slept through.

Each is a window of its own, above everything else, that never takes the keyboard from what you are typing in.
They stack up from the corner, make room for each other and wear the colours of the window.
"""

from __future__ import annotations

import ctypes
import math
import sys
import time
import tkinter as tk
from functools import lru_cache
from tkinter import font

from . import motion, ui
from .backdrop import round_corners

GAP = 10  # between two cards
WIDTH, WIDE = 364, 392  # a card, and one that rings
PULSE = 1.8  # seconds for one ring of light around her face


def _dark() -> bool:
    return sum(ui._rgb(ui.GLASS)) < 380


def _face(picture, size: int):
    """Her round picture, or None."""
    try:
        from PIL import Image, ImageChops, ImageOps
        with Image.open(picture) as source:
            face = ImageOps.fit(source.convert("RGBA"), (size, size), Image.LANCZOS, centering=(0.5, 0.22))
        face.putalpha(ImageChops.multiply(ui._round_mask(size, size, size // 2), face.getchannel("A")))
        return face
    except (OSError, ValueError):
        return None


def _glyph(name: str, size: int, color: str):
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    path = ui._icon_face_path()
    if path:
        ImageDraw.Draw(image).text((size / 2, size / 2), ui.ICONS[name], font=ImageFont.truetype(path, round(size * .56)),
                                   fill=color, anchor="mm")
    return image


@lru_cache(maxsize=4)
def _glow(strength: int):
    """A round light that fades out softly, small, to be blown up."""
    from PIL import Image
    light, middle = Image.new("L", (64, 64)), 31.5
    light.putdata([round(strength * max(0.0, 1 - math.hypot(x - middle, y - middle) / middle) ** 2) for y in range(64) for x in range(64)])
    return light


def _pill(size: tuple[int, int], main: bool, lit: float, big: bool, tint: str = ""):
    """A button's plate; `lit` goes from 0 to 1 as the mouse comes over it, and past it when pressed."""
    from PIL import Image
    tint = tint or ui.TINT
    if not main:  # lets the ground through, whatever colour that has
        color, share = (tint, .15 + .09 * lit) if not big else ("#ffffff", .13 + .07 * lit if _dark() else .6 + .2 * lit)
        plate = ui.plate(size, size[1] // 2, color)
        plate.putalpha(plate.getchannel("A").point(lambda a: round(a * share)))
        return plate
    top, low = motion.mix(tint, "#ffffff", .16 - .1 * lit), motion.mix(tint, "#000000", .1 * lit)
    plate = Image.composite(Image.new("RGB", size, low), Image.new("RGB", size, top), Image.linear_gradient("L").resize(size))
    plate.putalpha(ui._round_mask(*size, size[1] // 2))
    return plate


class Card:
    """`content`: title, text, buttons ((label, action, main), ...), close (what the cross does; no cross without it),
    icon, and for something that rings big: the time in large numerals."""

    def __init__(self, stack: "Cards", rank: float) -> None:
        self.stack, self.rank, self.content = stack, rank, {}
        self.shown, self.x, self.y = 0.0, None, 0  # how far it has slid in, and where it belongs
        window = self.window = tk.Toplevel(stack.root)
        window.withdraw()
        window.overrideredirect(True)
        window.attributes("-topmost", True, "-alpha", 0.0)
        self.canvas = tk.Canvas(window, bd=0, highlightthickness=0)
        self.canvas.pack()

    # -- drawing -----------------------------------------------------------------------

    def draw(self, content: dict | None = None) -> None:
        from PIL import Image, ImageDraw, ImageFilter, ImageTk
        content = self.content = content or self.content
        canvas, scale = self.canvas, self.stack.scale
        def px(size: float) -> int:
            return round(size * scale)
        big, buttons = content.get("big"), content["buttons"]
        width = px(WIDE if big else WIDTH)
        pad, face = px(18), px(76 if big else 46)
        left = pad + face + px(18 if big else 14)
        room = width - left - pad
        self.photos = []  # Tk shows a picture only as long as someone keeps it
        canvas.delete("all")

        # the words first: they decide how tall the card is
        strong, body, small = ui.HOME_FONT + " Semibold", ui.HOME_FONT, ui.HOME_FONT
        ink = motion.mix(ui.TINT, ui.PRIMARY, .3)
        top = px(16)
        canvas.create_text(left, top, anchor="nw", text=content["title"], fill=ink if big else ui.SECONDARY,
                           font=(strong[:31], -px(13)), tags="words")
        top += px(19)
        if big:
            large, little = (font.Font(canvas, family=ui.BIG_FONT + " Light", size=-px(size)) for size in (66, 25))
            x, line = left - px(3), top - px(8) + large.metrics("ascent")
            for word in big.split():  # "7:30 pm", "1 h 5 min": the numbers are large, the words are not
                face_ = large if word[0].isdigit() else little
                canvas.create_text(x, line - face_.metrics("ascent"), anchor="nw", text=word, fill=ui.PRIMARY, font=face_, tags="words")
                x += face_.measure(word) + px(5)
            top += px(70)
        if content["text"]:
            item = canvas.create_text(left, top, anchor="nw", width=room, text=content["text"], fill=ui.PRIMARY,
                                      font=(strong[:31] if big else body, -px(16 if big else 15)), tags="words")
            most, words = px(44 if big else 84), content["text"]
            while canvas.bbox(item)[3] - top > most:
                words = words[:-max(1, len(words) // 20)].rstrip()
                canvas.itemconfigure(item, text=words + "…")
            top = canvas.bbox(item)[3]
        top = max(top, pad + face) + px(14 if big else 12)
        tall = px(40 if big else 32)
        height = top + (tall + px(18) if buttons else px(4))

        # the ground, with her colour glowing out of the corner she looks from
        reach = width * (2.3 if big else 1.9)
        glow = _glow(96 if big else 54).resize((round(reach), round(reach)), Image.BICUBIC)
        corner = round(reach / 2) - pad - face // 2
        glow = glow.crop((corner, corner, corner + width, corner + height))
        art = Image.composite(Image.new("RGB", glow.size, ui.TINT), Image.new("RGB", glow.size, ui.GLASS), glow).convert("RGBA")
        if not self.rounded:  # Windows 10 draws no edge
            ImageDraw.Draw(art).rectangle((0, 0, width - 1, height - 1), outline=ui.EDGE)
        ImageDraw.Draw(art, "RGBA").line((px(8), 0, width - px(8), 0), fill=(255, 255, 255, 40 if _dark() else 200))

        # her face, and what it is about: a layer of its own, so light can spread from behind it while it rings
        self.around, self.behind = 2 * pad + face, art.crop((0, 0, 2 * pad + face, 2 * pad + face))
        self.front = Image.new("RGBA", self.behind.size, (0, 0, 0, 0))
        rim, dot, edge = px(3), px(26 if big else 20), px(2)
        spot = pad + face - dot + px(4)
        for size, at, color in ((face + 2 * rim, pad - rim, motion.mix(ui.GLASS, ui.TINT, .4)), (face, pad, motion.mix(ui.GLASS, ui.TINT, .18))):
            self.front.alpha_composite(ui.plate((size, size), size // 2, color), (at, at))
        self.front.alpha_composite(_face(self.stack.picture(), face) or _glyph("sparkle", face, ui.TINT), (pad, pad))
        for size, at, color in ((dot + 2 * edge, spot - edge, ui.GLASS), (dot, spot, ui.TINT)):
            self.front.alpha_composite(ui.plate((size, size), size // 2, color), (at, at))
        self.front.alpha_composite(_glyph(content.get("icon", "bell"), dot, ui.ON_TINT), (spot, spot))
        self.radius = face / 2 + rim

        # the buttons
        plain = font.Font(canvas, family=strong[:31], size=-px(14 if big else 13))
        across = (width - 2 * pad - GAP) // 2
        at = pad if big else left
        places = []
        for label, action, main in buttons:
            wide = across if big else plain.measure(label) + px(32)
            if main:  # a soft light of its own colour under it
                shade = Image.new("RGBA", art.size, (*ui._rgb(ui.TINT), 0))
                mask = Image.new("L", art.size, 0)
                ImageDraw.Draw(mask).rounded_rectangle((at + px(6), top + px(8), at + wide - px(6), top + tall + px(4)), tall // 2, fill=95)
                shade.putalpha(mask.filter(ImageFilter.GaussianBlur(px(6))))
                art.alpha_composite(shade)
            places.append((label, action, main, at, wide))
            at += wide + (GAP if big else px(8))

        art.alpha_composite(self.front)
        self.photos.append(ImageTk.PhotoImage(art, master=canvas))
        canvas.create_image(0, 0, anchor="nw", image=self.photos[0], tags="ground")
        canvas.tag_lower("ground")
        if big:
            self._shine()
        for number, (label, action, main, x, wide) in enumerate(places):
            self._button(f"button{number}", (x, top, wide, tall), lambda lit, size=(wide, tall), main=main: _pill(size, main, lit, bool(big)), action)
            canvas.create_text(x + wide / 2, top + tall / 2, text=label, fill=ui.ON_TINT if main else ink, font=plain, tags=f"button{number}")
        if content.get("close"):
            size = px(26)
            self._button("close", (width - size - px(8), px(8), size, size), lambda lit: self._cross(size, lit), content["close"])
        canvas.configure(width=width, height=height, bg=ui.GLASS)
        self.size = width, height

    def _cross(self, size: int, lit: float):
        from PIL import Image, ImageDraw
        plate = ui.plate((size, size), size // 2, ui.PRIMARY)
        plate.putalpha(plate.getchannel("A").point(lambda a: round(a * .09 * min(lit, 1.5))))
        big = Image.new("RGBA", (size * 4, size * 4), (*ui._rgb(motion.mix(ui.SECONDARY, ui.PRIMARY, min(lit, 1))), 0))
        draw, near, far = ImageDraw.Draw(big), size * 4 * .35, size * 4 * .65
        for line in ((near, near, far, far), (near, far, far, near)):
            draw.line(line, fill=(*ui._rgb(motion.mix(ui.SECONDARY, ui.PRIMARY, min(lit, 1))), 255), width=round(size * .24))
        plate.alpha_composite(big.resize((size, size), Image.LANCZOS))
        return plate

    def _button(self, tag: str, box, paint, action) -> None:
        """A part of the card that answers the mouse; `paint(lit)` draws it."""
        from PIL import ImageTk
        canvas, (x, y, wide, tall) = self.canvas, box
        now = [0.0]

        def show(lit: float) -> None:
            now[0] = lit
            photo = ImageTk.PhotoImage(paint(lit), master=canvas)
            canvas.itemconfigure(plate, image=photo)
            self.photos[slot] = photo

        def light(to: float) -> None:
            start = now[0]
            motion.animate(canvas, tag, lambda p: show(start + (to - start) * min(1.0, p)), response=.16)

        def let_go(event) -> None:
            light(1.0)
            if x <= event.x < x + wide and y <= event.y < y + tall:
                action()
        slot = len(self.photos)
        self.photos.append(None)
        plate = canvas.create_image(x, y, anchor="nw", tags=tag)
        show(0.0)
        canvas.tag_bind(tag, "<Enter>", lambda _e: (canvas.configure(cursor="hand2"), light(1.0)))
        canvas.tag_bind(tag, "<Leave>", lambda _e: (canvas.configure(cursor=""), light(0.0)))
        canvas.tag_bind(tag, "<ButtonPress-1>", lambda _e: light(2.0))
        canvas.tag_bind(tag, "<ButtonRelease-1>", let_go)

    # -- moving ------------------------------------------------------------------------

    @property
    def rounded(self) -> bool:
        return sys.platform == "win32" and sys.getwindowsversion().build >= 22000

    def _place(self) -> None:
        width, height = self.size
        away = round((1 - self.shown) * 40 * self.stack.scale)
        self.window.geometry(f"{width}x{height}+{self.x + away}+{self.y}")
        self.window.attributes("-alpha", min(.999, max(0.0, self.shown * 1.25)))  # at 1 Tk would build the window anew

    def go(self, x: int, y: int) -> None:
        """Slide in at this place, or move over to it."""
        if self.x is None:
            self.x, self.y = x, y
            self._place()
            self.window.deiconify()
            self.window.update_idletasks()
            _never_in_front(self.window)
            round_corners(self.window)
            self._fade(1.0, .42)
        elif (x, y) != (self.x, self.y):
            start = self.x, self.y

            def step(p: float) -> None:
                self.x, self.y = (round(a + (b - a) * p) for a, b in zip(start, (x, y)))
                self._place()
            motion.animate(self.window, "move", step, response=.36)

    def leave(self) -> None:
        if self.x is None:
            self.window.destroy()
            return
        self.canvas.configure(state="disabled")  # it takes no more clicks while it goes
        motion.stop(self.window, "move")
        self._fade(0.0, .18, self.window.destroy)

    def _fade(self, to: float, response: float, done=None) -> None:
        start = self.shown

        def step(p: float) -> None:
            self.shown = start + (to - start) * p
            self._place()
        motion.animate(self.window, "slide", step, response=response, done=done)

    def _shine(self) -> None:
        """While it rings, circles of light spread from behind her face."""
        from PIL import Image, ImageChops, ImageDraw, ImageTk
        if not motion.enabled():
            return
        middle, room, canvas = self.around * 1.5, self.around / 2 - self.radius, self.canvas
        photo = ImageTk.PhotoImage(self.behind, master=canvas)
        self.photos.append(photo)
        item = canvas.create_image(0, 0, anchor="nw", image=photo)

        def frame() -> None:
            if photo not in self.photos or self not in self.stack.open.values():
                return  # drawn afresh, or leaving
            light = Image.new("L", (self.around * 3, self.around * 3), 0)
            for part in (.5, 0):
                turn = (time.monotonic() / PULSE + part) % 1
                radius = (self.radius + room * turn) * 3
                ring = Image.new("L", light.size, 0)
                ImageDraw.Draw(ring).ellipse((middle - radius, middle - radius, middle + radius, middle + radius), fill=round(110 * (1 - turn)))
                light = ImageChops.lighter(light, ring)
            art = self.behind.copy()
            art.paste(Image.new("RGBA", art.size, ui.TINT), mask=light.resize(art.size, Image.LANCZOS))
            art.alpha_composite(self.front)
            photo.paste(art)
            canvas.after(33, frame)
        frame()
        canvas.tag_raise(item, "ground")


def _never_in_front(window) -> None:
    """Clicks reach it, but the window you type in keeps the keyboard."""
    if sys.platform != "win32":
        return
    user32, frame = ctypes.windll.user32, int(window.wm_frame(), 16)
    user32.SetWindowLongW(frame, -20, user32.GetWindowLongW(frame, -20) | 0x08000000)  # WS_EX_NOACTIVATE


class Cards:
    """The stack. `corner(width)` tells where its lowest right corner is, `picture()` is the file with her face."""

    def __init__(self, root: tk.Misc, corner, picture) -> None:
        self.root, self.corner, self.picture = root, corner, picture
        self.scale = root.winfo_fpixels("1i") / 96
        self.open: dict = {}

    def show(self, key, rank: float, **content) -> None:
        """Put up a card, or change the one with this key. The highest rank is closest to the corner."""
        card = self.open.get(key)
        if card and all(card.content.get(name) == content.get(name) for name in ("title", "text", "big")):
            return
        if not card:
            card = self.open[key] = Card(self, rank)
        card.draw(content)
        self.arrange()

    def close(self, key) -> None:
        card = self.open.pop(key, None)
        if card:
            card.leave()
            self.arrange()

    def lift(self, key) -> None:
        if key in self.open:
            self.open[key].window.lift()

    def arrange(self) -> None:
        right, bottom = self.corner(round(WIDE * self.scale))
        for card in sorted(self.open.values(), key=lambda card: -card.rank):
            bottom -= card.size[1]
            card.go(right - card.size[0], bottom)
            bottom -= round(GAP * self.scale)

    def redress(self) -> None:
        """The window's colours changed."""
        for card in self.open.values():
            card.draw()
