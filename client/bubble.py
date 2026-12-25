"""What floats around the figure on the desktop: the card with her words, and the box you write to her in or talk through.

Both are drawn anew for every step of the way, so they grow and follow her without a flicker. step() brings
them to this moment and tells in how many milliseconds it wants to go on; 0 means that nothing moves.
"""

from __future__ import annotations

import math
import tkinter as tk
from functools import lru_cache

from server.character import me

from . import motion, ui
from .cards import _dark, _pill
from .layer import ICONS, STRONG, TEXT, Layer, badge, lay, paint, solid, words
from .motion import Spring

WIDE, TALL = 292, 330         # her words go on a new line here, and the card gets no higher than this
ROUND, PAD, TAIL = 18, 15, 9  # its corners, the room inside, and its tail
EDGE = 28                     # room around it for the shadow
SOON, NEXT = 8, 30            # ms until the next step: while it moves, and while only a sign does
MIC_OFF, CROSS = "\uec54", "\ue711"


@lru_cache(maxsize=6)
def _plate(scale: float, radius: int, line: int, card: str, rim: str, tint: str, dark: bool):
    """A small card with its shadow, and the piece of its lower edge that has the tail, with a mask to blend it in."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter
    edge, core = round(EDGE * scale), 2 * radius + round(84 * scale)
    side, low = core + 2 * edge, (edge + core) * 4
    big = Image.new("L", (side * 4, side * 4))
    pen, half = ImageDraw.Draw(big), 13 * scale * 4
    pen.rounded_rectangle((edge * 4, edge * 4, low - 1, low - 1), radius * 4, fill=255)
    pen.polygon([(side * 2 + half * i / 24, low - 4 + (TAIL * scale * 4 + 4) * (.5 + .5 * math.cos(math.pi * i / 24)) ** 1.35)
                 for i in range(-24, 25)], fill=255)
    shape = big.resize((side, side), Image.LANCZOS)
    inner = shape.filter(ImageFilter.MinFilter(2 * line + 1))
    art, shade = Image.new("RGBa", (side, side)), "#000000" if dark else motion.mix(tint, "#000000", .62)
    for down, blur, share in ((7, 8.5, .5 if dark else .22), (1, 1.4, .3 if dark else .1)):
        shadow = ImageChops.offset(shape, 0, round(down * scale)).filter(ImageFilter.GaussianBlur(blur * scale))
        art.paste(solid(shade), (0, 0), shadow.point(lambda v: round(v * share)))
    art.paste(solid(rim), (0, 0), shape)
    art.paste(solid(card), (0, 0), inner)
    light = ImageChops.subtract(inner, ImageChops.offset(inner, 0, 1))  # a hairline along the top, as on her other cards
    art.paste(solid("#ffffff"), (0, 0), light.point(lambda v: round(v * (.1 if dark else .75))))
    reach, soft = round(23 * scale), round(10 * scale)
    tail, blend = art.crop((side // 2 - reach, edge + core - 4, side // 2 + reach, side)), Image.new("L", (2 * reach, 1))
    blend.putdata([min(255, 255 * min(i, 2 * reach - 1 - i) // soft) for i in range(2 * reach)])
    return art, tail, blend.resize(tail.size)


def _pull(canvas, art, radius: int, edge: int, box) -> None:
    """The small card, pulled to this size: its corners stay as they are."""
    from PIL import Image
    (left, top, right, bottom), k, side = box, edge + radius, art.width
    for x0, x1, x, w in ((0, k, left - edge, k), (k, k + 1, left + radius, right - left - 2 * radius), (side - k, side, right - radius, k)):
        for y0, y1, y, h in ((0, k, top - edge, k), (k, k + 1, top + radius, bottom - top - 2 * radius), (side - k, side, bottom - radius, k)):
            if w > 0 and h > 0:
                piece = art.crop((x0, y0, x1, y1))
                canvas.paste(piece if piece.size == (w, h) else piece.resize((w, h), Image.NEAREST), (x, y))


def _dots(scale: float, now: float):
    """Three dots while she thinks, as a mask."""
    from PIL import Image, ImageDraw
    width, height, big = round(36 * scale), round(22 * scale), 4
    mask = Image.new("L", (width * big, height * big))
    pen, unit = ImageDraw.Draw(mask), scale * big
    for i in range(3):
        wave = max(0.0, math.sin(now * 5.2 - i * .85))
        x, middle, size = (7 + 11 * i) * unit, height * big / 2 - 2.6 * wave * unit, 3.1 * unit
        pen.ellipse((x - size, middle - size, x + size, middle + size), fill=round(255 * (.38 + .62 * wave)))
    return mask.resize((width, height), Image.LANCZOS)


@lru_cache(maxsize=2)
def _disc(size: int):
    """A round spot, as a mask."""
    from PIL import Image, ImageDraw
    mask = Image.new("L", (size * 4, size * 4))
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    return mask.resize((size, size), Image.LANCZOS)


class _Floating:
    """A picture near her: it fades in and out by the clock, and knows its parts under the mouse."""

    def __init__(self, root: tk.Misc, scale: float, wake, clicked, cursor: str = "") -> None:
        self.layer, self.scale, self._wake, self._cursor = Layer(root), scale, wake, cursor
        self.up, self.seen, self.now, self._busy = False, 0.0, 0.0, False
        self.hover, self._lit = "", 0.0  # the part under the mouse, and how far its button lights up
        self._parts: dict[str, tuple] = {}  # where they are on the picture, the topmost first
        self._picture = self._at = None
        self.layer.bind("<Motion>", self._over)
        self.layer.bind("<Leave>", lambda _e: self._over(None))
        self.layer.bind("<ButtonRelease-1>", lambda _e: self.hover and clicked(self.hover))

    def _px(self, size: float) -> int:
        return round(size * self.scale)

    def _over(self, event) -> None:
        part = ""
        if event and self._at:
            x, y = event.x_root - self._at[0], event.y_root - self._at[1]
            part = next((name for name, box in self._parts.items() if box[0] <= x < box[2] and box[1] <= y < box[3]), "")
        if part != self.hover:
            self.hover, self._picture = part, None
            self.layer.configure(cursor=self._cursor if part in ("", "card") else "hand2")
            self._wake()

    def _pass(self, now: float) -> float:
        """Fade in or out. Returns the seconds since the last step; after a rest that is only a moment."""
        dt, self.now = min(.12, max(0.0, now - self.now)) if self._busy else .008, now
        if self.up or self.seen:
            self.seen = max(0.0, min(1.0, self.seen + (dt / .13 if self.up else -dt / .14) * (1 if motion.enabled() else 99)))
            if not self.seen:
                self.hide()
        lit = self.hover not in ("", "card", "cross")
        self._lit += (lit - self._lit) * (1 - math.exp(-dt * 18))
        self._lighting = abs(lit - self._lit) > .02
        return dt

    def _follow(self, dt: float, *pairs) -> bool:
        """Bring the springs closer to their goals, in pixels. Is one of them still on its way?"""
        for spring, goal in pairs:
            spring.step(goal, dt)
            if abs(goal - spring.value) < .3 and abs(spring.speed) < 4 or not motion.enabled():
                spring.value, spring.speed = goal, 0.0
        return any(spring.speed for spring, _goal in pairs)

    def _put(self, x: int, y: int) -> None:
        if (x, y, self.seen) != self._at or self._picture is not self.layer.picture:
            self._at = x, y, self.seen
            self.layer.show(self._picture, *self._at)

    def hide(self) -> None:
        """Gone at once; the next step brings it back if it is still `up`."""
        self.layer.withdraw()
        self.seen, self._busy, self.hover, self._picture, self._at = 0.0, False, "", None, None

    def redress(self) -> None:
        self._picture = None

    def destroy(self) -> None:
        self.layer.destroy()


class Bubble(_Floating):
    """Her words, in a card whose tail points at her. It grows while they come and stays on the screen."""

    def __init__(self, root: tk.Misc, scale: float, wake, clicked) -> None:
        super().__init__(root, scale, wake, clicked)
        self.text = self.label = self.button = ""
        self.thinks = self.growing = False
        self._mask = self._old = self._fresh = None
        self.wide, self.tall, self.off = (Spring(.3, .92) for _ in range(3))
        self.x, self.y, self.scroll, self._to = Spring(.17), Spring(.17), Spring(.22), 0.0
        self.layer.bind("<MouseWheel>", lambda e: self._turn(-e.delta * .6 * scale))

    def put(self, text: str, label: str = "", button: str = "", thinks: bool = False, growing: bool = False) -> None:
        """Say this. `thinks`: she doesn't know yet what. `growing`: there is more to come."""
        if text != self.text or not self.up:
            self._old = self._words_now() if self.up and self.seen else None
            self._mask, self._fresh = words(text, self._px(15), self._px(WIDE)) if text.strip() else None, None
            if not growing:
                self._to = 0.0
        self.text, self.label, self.button, self.thinks, self.growing = text, label, button, thinks, growing
        self.up, self._picture = True, None
        self._wake()

    def leave(self) -> None:
        self.up = False
        self._wake()

    def _words_now(self):
        """New words melt in; those already there stay as they are."""
        from PIL import Image
        share = 0.0 if self._fresh is None else min(1.0, (self.now - self._fresh) / .16)
        if not self._mask or share >= 1:
            self._old = None
            return self._mask
        old = Image.new("L", self._mask.size)
        if self._old:
            old.paste(self._old, (0, 0))
        return Image.blend(old, self._mask, share)

    def _turn(self, by: float) -> None:
        self._to, self.growing, self._picture = self._to + by, False, None
        self._wake()

    def step(self, now: float, x: float, y: float, area) -> int:
        """Point at (x, y), the top of her head, on a screen that reaches as far as `area`."""
        dt = self._pass(now)
        if not self.seen:
            return 0
        self._fresh = now if self._fresh is None else self._fresh
        px, pad, corner, mask = self._px, self._px(PAD), self._px(ROUND), self._mask
        nib = corner + px(14)
        rows = px(20) if self.label else 0
        below = px(37) if self.button else px(22) if self.thinks else 0
        room = max(px(96), min(px(TALL), y - area[1] - px(TAIL + 11))) - 2 * pad + px(8) - rows - below  # for her words
        high = max(2 * corner + 2, 2 * pad - px(8) + rows + (min(mask.height, room) if mask else 0) + below)
        wide = max(2 * nib, 2 * pad + max(
            mask.width if mask else 0, words(self.label, px(13), face=STRONG).width if self.label else 0,
            words(self.button, px(13), face=STRONG).width + px(30) if self.button else 0, px(36) if self.thinks else 0))
        left = max(area[0] + px(8), min(area[2] - px(8) - wide, x - max(nib, min(px(56), .36 * wide))))
        foot = max(y - px(TAIL + 3), area[1] + px(8) + high)
        over = max(0, mask.height - room) if mask else 0  # what doesn't fit; the wheel gets there
        self._to = over if self.growing else max(0.0, min(self._to, over))
        if self._at is None:  # it opens small, right there
            for spring, value in ((self.wide, 2 * nib), (self.tall, 2 * corner + 2), (self.off, nib if left < x - nib else x - left), (self.x, x), (self.y, foot), (self.scroll, self._to)):
                spring.value, spring.speed = value, 0.0
        moving = self._follow(dt, (self.wide, wide), (self.tall, high), (self.off, x - left), (self.scroll, self._to))
        travels = self._follow(dt, (self.x, x), (self.y, foot))
        slowly = self.thinks or now - self._fresh < .2
        if moving or slowly or self._lighting or not self._picture:
            self._draw(rows, below, room, over)
        edge = px(EDGE)
        self._put(round(self.x.value - self.off.value) - edge, round(self.y.value) + edge - self._picture.height)
        moving = moving or travels or self._lighting or self.seen < 1
        self._busy = moving or slowly
        return SOON if moving else NEXT if slowly else 0

    def _draw(self, rows: int, below: int, room: int, over: int) -> None:
        from PIL import Image, ImageChops
        px, edge, pad, corner = self._px, self._px(EDGE), self._px(PAD), self._px(ROUND)
        art, tail, blend = _plate(self.scale, corner, 1, ui.GLASS, ui.EDGE, ui.TINT, _dark())
        canvas = Image.new("RGBa", (px(WIDE + 2 * PAD + 8) + 2 * edge, px(TALL + 8) + 2 * edge))
        left, bottom = edge, canvas.height - edge
        right, top = left + round(self.wide.value), bottom - round(self.tall.value)
        _pull(canvas, art, corner, edge, (left, top, right, bottom))
        nib = corner + px(14)  # as close to a corner as the tail can get
        self.tail = left + max(nib, min(right - left - nib, round(self.off.value)))
        canvas.paste(tail, (self.tail - tail.width // 2, bottom - 4), blend)
        x, y, end = left + pad, top + pad - px(4), bottom - pad + px(4)
        if self.label:
            canvas.paste(solid(ui.SECONDARY), (x, y), words(self.label, px(13), face=STRONG))
        mask, y = self._words_now(), y + rows
        if mask and end - below > y:
            skip = round(self.scroll.value)
            part = mask.crop((0, skip, min(mask.width, right - pad + px(6) - x), min(mask.height, skip + end - below - y)))
            if over:  # there is more above or below: the words fade out there
                soft, shade = px(22), Image.new("L", (1, part.height), 255)
                for i in range(min(soft, part.height)):
                    if skip > 0:
                        shade.putpixel((0, i), 255 * i // soft)
                    if skip < over - 1:
                        shade.putpixel((0, part.height - 1 - i), 255 * i // soft)
                part = ImageChops.multiply(part, shade.resize(part.size))
            canvas.paste(solid(ui.PRIMARY), (x, y), part)
        if self.thinks:
            dots = _dots(self.scale, self.now)
            canvas.paste(solid(ui.TINT), (x, end - dots.height) if self.label else
                         ((left + right - dots.width) // 2, (top + bottom - dots.height) // 2), dots)
        self._parts = {}
        if self.button:
            name = words(self.button, px(13), face=STRONG)
            size = name.width + px(30), px(29)
            middle = x + size[0] / 2, end - px(1) - size[1] / 2
            lay(canvas, _pill(size, True, self._lit, False), *middle)
            paint(canvas, name, ui.ON_TINT, *middle)
            self._parts["button"] = x, end - px(1) - size[1], x + size[0], end - px(1)
        cross = right - px(5), top + px(4)
        if self.hover:
            lay(canvas, badge("\ue711", px(20), ui.GLASS, ui.SECONDARY, ui.EDGE), *cross)
        self._parts["cross"] = cross[0] - px(13), cross[1] - px(13), cross[0] + px(13), cross[1] + px(13)
        self._parts["card"] = left, top, right, bottom + px(TAIL)
        self._picture = canvas


class Box(_Floating):
    """In front of her: a small message box (Enter sends, Escape closes), and while you talk with her a bar that shows what
    she hears. In control mode both have its colour. `act` is called with what was clicked: "send", "talk" or "control" to
    start one of them, "mute" or "end"."""

    WIDE, LONG, HIGH = 284, 340, 44

    def __init__(self, root: tk.Misc, scale: float, wake, act) -> None:
        super().__init__(root, scale, wake, lambda part: act(part) if part != "card" else self.writing and self.entry.focus_force(), "xterm")
        self.left, self.wide, self.top, self._full = Spring(.28, .82), Spring(.28, .82), Spring(.17), 0
        self._from, self._place, self._open = None, "", False
        self.writing = self.pc = self.control = False  # `pc`: control mode is on; `control`: there is a button to start it
        self.talk = self.heard = self.quiet = ""  # how the talk stands ("" is no talk), your words, and what is there without any
        self.level = self._loud = 0.0
        self.field = tk.Toplevel(root)  # letters are typed into a real field, in a window that lies on the picture
        self.field.withdraw()
        self.field.overrideredirect(True)
        self.field.attributes("-topmost", True, "-alpha", 0.0)
        font, self._written = (TEXT, -self._px(15)), tk.StringVar(self.field)
        self.entry = tk.Entry(self.field, relief="flat", bd=0, highlightthickness=0, font=font, textvariable=self._written)
        self.entry.pack(fill="both", expand=True)
        self.hint = tk.Label(self.field, text="Say something\u2026", font=font, bd=0, padx=0, pady=0, cursor="xterm")
        self.hint.bind("<Button-1>", lambda _e: self.entry.focus_force())

        def hinted(*_change) -> None:
            self.hint.place_forget() if self.entry.get() else self.hint.place(x=self._px(3), rely=.5, anchor="w")
            self._picture = None  # the button sends what is written, and is a microphone without that
            wake()
        self._written.trace_add("write", hinted)
        self.hint.place(x=self._px(3), rely=.5, anchor="w")
        self.entry.bind("<Return>", lambda _e: act("send"))
        self.entry.bind("<Escape>", lambda _e: self.open(False))
        self.redress()

    def redress(self) -> None:
        super().redress()
        self.field.configure(bg=ui.GLASS)
        self.entry.configure(bg=ui.GLASS, fg=ui.PRIMARY, insertbackground=ui.TINT, selectbackground=ui.TINT, selectforeground=ui.ON_TINT)
        self.hint.configure(bg=ui.GLASS, fg=ui.SECONDARY)

    def open(self, on: bool, x: float | None = None) -> None:
        """Open it from `x`, where she was clicked, or put it away. What you had written stays."""
        self._from, self.writing, self.up, self._picture = x, on, on or bool(self.talk), None
        self.pc = self.pc and bool(self.talk)
        if on:  # it takes the keys at once, and is seen when there is room for it
            self.field.deiconify()
            self.field.focus_force()
            self.entry.focus_set()
        else:
            motion.stop(self.field, "seen")
            self._open = False
            self.field.attributes("-alpha", 0.0)
            self.field.withdraw()
        self._wake()

    @property
    def tint(self) -> str:
        return ui.CONTROL if self.pc else ui.TINT

    def listen(self, talk: str, level: float = 0.0, heard: str = "", quiet: str = "", pc: bool = False) -> None:
        """While you talk with her: a microphone (a click mutes it), what she hears, and a cross to hang up. It never takes the
        keyboard. `talk` as in Pet.TALKS, "" when it is over. `pc`: it is control mode."""
        self.level = level if talk in ("listening", "hearing") else 0.0
        if (talk, heard, quiet) != (self.talk, self.heard, self.quiet) or talk and pc != self.pc:
            self.talk, self.heard, self.quiet, self.up = talk, heard, quiet, self.writing or bool(talk)
            if self.up:  # else it fades out as it was
                self.pc, self._picture = pc and bool(talk), None
            self._wake()
        elif self.level > .02 and not self._busy:
            self._wake()

    def step(self, now: float, x: float, y: float, area) -> int:
        """Stay in front of her: (x, y) is between her feet."""
        dt = self._pass(now)
        if not self.seen:
            return 0
        px, edge, high = self._px, self._px(EDGE), self._px(self.HIGH)
        if self.up:
            self._full = px(self.LONG if self.talk and not self.writing else self.WIDE + (36 if self.control else 0))
        full = self._full
        left = max(area[0] + px(10), min(area[2] - px(10) - full, x - full / 2))
        top = max(area[1] + px(10), min(area[3] - px(8) - high, y - px(8) - high))
        if self._at is None:
            start = (x if self._from is None else self._from) - high / 2
            for spring, value in ((self.left, max(left, min(left + full - high, start))), (self.wide, high), (self.top, top)):
                spring.value, spring.speed = value, 0.0
        moving = self._follow(dt, (self.left, left), (self.wide, full), (self.top, top))
        self._loud += (self.level - self._loud) * (1 - math.exp(-dt * (22 if self.level > self._loud else 7)))
        alive = max(self.level, self._loud) > .02
        if self.up and (moving or alive or self._lighting) or not self._picture:
            self._draw(full, high)
        across, down = round(self.left.value), round(self.top.value)
        self._put(across - edge, down - edge)
        if self.writing:
            place = f"{full - high - px(20 if self.pc or not self.control else 56)}x{px(24)}+{across + px(18)}+{down + (high - px(24)) // 2}"
            if place != self._place:
                self._place = place
                self.field.geometry(place)
            if not self._open and self.wide.value > .85 * full:
                self._open = True
                self.field.lift()
                motion.animate(self.field, "seen", lambda p: self.field.attributes("-alpha", min(.999, max(.01, p))), response=.16)
        moving = moving or self._lighting or self.seen < 1
        self._busy = moving or alive
        return SOON if moving else NEXT if alive else 0

    def _draw(self, full: int, high: int) -> None:
        from PIL import Image
        px, edge, radius, right = self._px, self._px(EDGE), high // 2 - 1, self._px(EDGE) + round(self.wide.value)
        art = _plate(self.scale, radius, max(1, px(1.6)), ui.GLASS, motion.mix(ui.GLASS, self.tint, .5), self.tint, _dark())[0]
        canvas = Image.new("RGBa", (px(self.LONG + 16) + 2 * edge, high + 2 * edge))
        _pull(canvas, art, radius, edge, (edge, edge, right, edge + high))
        y, share, self._parts = edge + high / 2, min(1.0, max(0.0, 2 * (self.wide.value - high) / (full - high) - .6)), {}
        self._cursor = "xterm" if self.writing else ""
        if self.writing or not self.talk:
            part = "send" if self.entry.get().strip() else "control" if self.pc else "talk"
            self._button(canvas, part, ui.ICONS["send" if part == "send" else "mic"], right - high / 2, y, share)
            if self.control and not self.pc:  # what is written goes to her with one button, and is done here with the other
                self._button(canvas, "control", ui.ICONS["pointer"], right - high / 2 - px(36), y, share, False, ui.CONTROL)
            tells = "" if self.pc else {"control": "Control my PC", "talk": f"Talk to {me()}"}.get(self.hover, "")
            self.hint.configure(text=tells or ("What should I do?" if self.pc else "Say something\u2026"))
        else:
            deaf = self.talk == "muted"
            if self._loud > .02:  # it glows with your voice
                paint(canvas, _disc(px(32)), self.tint, edge + high / 2, y, .3 * share, 1 + .25 * self._loud)
            self._button(canvas, "mute", MIC_OFF if deaf else ui.ICONS["mic"], edge + high / 2, y, share, not deaf)
            self._button(canvas, "end", CROSS, right - high / 2, y, share, False)
            tells = {"mute": "Unmute" if deaf else "Mute", "end": "Leave control mode" if self.pc else "Hang up"}.get(self.hover, "")
            self._line(canvas, tells or self.heard[-110:] or self.quiet, bool(tells or not self.heard), edge + high + px(3), right - high - px(3), y, share)
        self._parts["card"] = edge, edge, right, edge + high
        self._picture = canvas

    def _button(self, canvas, part: str, sign: str, x: float, y: float, share: float, main: bool = True, tint: str = "") -> None:
        size, tint = self._px(32), tint or self.tint
        lay(canvas, _pill((size, size), main, self._lit if self.hover == part else 0.0, False, tint), x, y, share)
        paint(canvas, words(sign, self._px(15), face=ICONS), ui.ON_TINT if main else tint, x, y, share)
        self._parts[part] = x - size / 2, y - size / 2, x + size / 2, y + size / 2

    def _line(self, canvas, text: str, quiet: bool, left: int, right: int, y: float, share: float) -> None:
        """One line of words. When there are too many, the last ones count."""
        from PIL import Image, ImageChops
        room = right - left
        if room < self._px(30) or not text:
            return
        mask, soft = words(text, self._px(14)), self._px(18)
        if mask.width > room:
            mask, shade = mask.crop((mask.width - room, 0, mask.width, mask.height)), Image.new("L", (room, 1), 255)
            shade.putdata([min(255, 255 * i // soft) for i in range(room)])
            mask = ImageChops.multiply(mask, shade.resize(mask.size))
        paint(canvas, mask, ui.SECONDARY if quiet else ui.PRIMARY, left + mask.width / 2, y, share)

    def destroy(self) -> None:
        motion.stop(self.field, "seen")
        self.field.destroy()
        super().destroy()
