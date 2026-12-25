"""The character on the desktop: a little figure that sits, walks, climbs and reacts, and says things in a card above it.

It moves like something with weight: what it does sets goals, and springs carry it there by the clock.
Click it to type. Drag it and let go to drop it. Rub the mouse across its head to pet it.
Right-click for the menu.
"""

from __future__ import annotations

import ctypes
import math
import random
import time
import tkinter as tk
from pathlib import Path

from server import language
from server.character import Character

from . import desktop, motion, ui
from .bubble import Box, Bubble
from .layer import SYMBOLS, Layer, badge, lay, paint, words
from .menu import Menu
from .motion import Spring

PINK = "#ff6f91"
HEIGHT = 170                       # her height in pixels
BOX_W, BOX_H = 230, 220            # the place she takes up, with room around her
IDLE_HIDE_MS = 25_000
ROAM_EVERY = (45.0, 120.0)
WALK, CLIMB, STEP = 84, 46, 25     # pixels a second, and the ground one step covers (for her at 170 pixels)
FALL, HOP = 2300, 1500             # how fast she gets faster, falling and in a little hop

LINES = {
    "drag": ("Whoa! Put me down!", "Hey, careful!", "Where are we going?", "Wheee!", "I can walk, you know!", "Not again..."),
    "drop": ("Ow!", "Oof.", "Easy there.", "I'm okay. Probably.", "A little softer next time?", "Did you just drop me?"),
    "pet": ("Hey, that's nice.", "Aww.", "Don't stop.", "Five more seconds.", "That tickles!", "Did something good happen to you?"),
}


def resize(height: int) -> None:
    """How tall she is, in pixels. Follow with Companion.resized()."""
    global HEIGHT, BOX_W, BOX_H
    HEIGHT, BOX_W, BOX_H = height, round(height * 230 / 170), round(height * 220 / 170)


def _load(path: Path, height: int):
    """Her picture without the empty space around her, scaled to `height` (less if it is very wide), or None."""
    from PIL import Image, ImageOps

    if not path.is_file():
        return None
    try:
        with Image.open(path) as image:
            picture = image.convert("RGBA")
    except (OSError, ValueError) as exc:
        print(f"pet: can't use {path.name}: {exc}")
        return None
    box = picture.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()
    if not box:
        return None
    picture = picture.crop(box).convert("RGBa")
    share = min(height / picture.height, 1.3 * height / picture.width)
    picture = picture.resize((max(1, round(picture.width * share)), max(1, round(picture.height * share))), Image.LANCZOS)
    return ImageOps.expand(picture, 2)  # a see-through edge, so that her outline stays soft when she turns


class Figure:
    """Her poses, as big as she is on the screen."""

    def __init__(self, who: Character, height: int) -> None:
        loaded = (_load(file, height) for name in ("stand.png", "figure.png", "portrait.png") if (file := who.picture(name)))
        self.stand = next(filter(None, loaded), None) or ui.plate((height // 2, height // 2), height // 4, ui.TINT).convert("RGBa")  # better than nobody
        self.sit = _load(who.folder / "sit.png", int(height * 0.82)) or self.stand

        self._calm: dict = {}  # one breath, drawn once

    def tall(self, standing: float) -> float:
        return self.sit.height + (self.stand.height - self.sit.height) * standing

    def draw(self, standing: float, turns, x: float, y: float, lean: float, wide: float, up: float, calm: bool = False):
        """Her picture and its place, with (x, y) between her feet. `standing` goes from 0 (sitting) to 1 and `turns`,
        for either pose, from -1 (as drawn) to 1 (mirrored). `lean` is in degrees; `wide` and `up` stretch her."""
        from PIL import Image

        key = standing, *turns, x, y, lean, wide, up
        if calm and key in self._calm:
            return self._calm[key]
        fade, layers = 1.0 if self.sit is self.stand else min(1.0, max(0.0, (standing - .35) / .3)), []
        for pose, share, turn in ((self.sit, 1 - fade, turns[0]), (self.stand, fade, turns[1])):
            mirrored = min(1.0, max(0.0, (turn + .4) / .8))  # she narrows, melts into her mirror picture and widens
            for way, part in ((1, share * (1 - mirrored)), (-1, share * mirrored)):
                if part > .01:
                    layers.append((pose, way * wide * (.5 + .5 * abs(turn)), part))
        tall = self.tall(standing) * up
        c, s, half = math.cos(math.radians(lean)), math.sin(math.radians(lean)), max(pose.width * abs(across) for pose, across, _ in layers) / 2
        corners = [(x + c * a - s * b, y + s * a + c * b) for a in (-half, half) for b in (-tall, 2)]
        left, top = (math.floor(min(corner[i] for corner in corners)) for i in (0, 1))
        size = tuple(math.ceil(max(corner[i] for corner in corners)) - low for i, low in ((0, left), (1, top)))
        dx, dy, drawn, whole = left - x, top - y, None, 0.0
        for pose, across, part in layers:
            high = tall / pose.height
            layer = pose.transform(size, Image.AFFINE, (
                c / across, s / across, pose.width / 2 + (c * dx + s * dy) / across,
                -s / high, c / high, pose.height - 2 + (c * dy - s * dx) / high),
                Image.BICUBIC if calm else Image.BILINEAR)  # sharp when you can look at her, cheap while she moves
            whole += part
            drawn = Image.blend(drawn, layer, part / whole) if drawn else layer
        if calm:
            if len(self._calm) > 40:
                self._calm.clear()
            self._calm[key] = drawn, (left, top)
        return drawn, (left, top)


def _held() -> bool:
    """Is a mouse button down? The end of a drag can get lost, under a password prompt for instance."""
    return any(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000 for key in (1, 2))


DANCES = ("sway", "nod", "hop", "twirl")


class Companion:
    """`menu_items` gives the rows of her menu (see menu.py) at the moment it opens."""

    TALKS = ("listening", "hearing", "thinking", "speaking", "muted")  # what talk_state() can show
    NAMED = ("error", "today", "focus", "reminder", "phone", "alarm", "looking")  # her card says that it is about this

    def __init__(self, root: tk.Tk, who: Character, on_send, menu_items, on_speak=None,
                 roam: bool = True, position=None, on_moved=None) -> None:
        self.root, self.who, self.on_send = root, who, on_send
        self.on_speak, self.on_moved = on_speak, on_moved
        self.on_mood = self.on_poke = None  # while on_poke is set, a click on her goes there instead of to her message box
        self.on_talk = self.on_mute = lambda: None  # the microphone in that box: start or hang up, and mute
        self.on_control = lambda order="": None  # control mode, on or off; `order` is what was written there
        self.talking = self.watching = self.through = self.sulking = False
        self.user_hidden = self._fullscreen = self._hidden = False
        self.music = self.asleep = self.muted = False
        self.roaming = roam
        self.text, self.system, self._click = "", "", None
        self._talk = "", ""
        self._hide_job = self._tick_job = None
        self._wait = 0  # ms until the next tick
        self._last_line = 0.0
        self._used: list[str] = []

        # what she is doing
        self.now = self._since = time.monotonic()
        self.state = "idle"
        self._beat_at, self._beats, self._dance = 0.0, 0, DANCES[0]
        self._quirk, self._quirk_until = "", 0.0
        self._next_quirk = self.now + random.uniform(8, 20)
        self._next_roam = self.now + random.uniform(*ROAM_EVERY)
        self._noticed = self._notify_until = self._next_sign = 0.0
        self._goal, self._climb_top, self._wall = 0.0, 0.0, 1
        self._press = None
        self._rubs: list[float] = []
        self._rub_last, self._hand = (0.0, 0), 0.0

        # how she holds herself: goals are set by what she does, and these follow
        self.lean, self.squash = Spring(.45, .42), Spring(.3, .42)  # degrees to the right; how much shorter she is
        self.stand = Spring(.32, .75)  # 0 sitting, 1 standing
        self.turns, self._faces = (Spring(.34, 1.0, -1.0), Spring(.34, 1.0, -1.0)), [-1, -1]  # sitting and standing: -1 as drawn, 1 mirrored
        self.vx = self.vy = self.lift = self._rise = 0.0
        self.gait = self.calm = self.voice = self.phase = self.breath = 0.0
        self.grip = (0.0, 0.0)  # the point she leans around, from between her feet
        self._leap = self._drawn = None
        self._signs: list[tuple] = []  # hearts, notes and z's on their way up
        self.opacity = 1.0

        self.body = Layer(root)
        self._scale = root.winfo_fpixels("1i") / 96
        self._measure()
        self.figure = Figure(who, round(HEIGHT * self._scale))
        self.body.bind("<Button-3>", lambda e: Menu(self.body, menu_items(), e.x_root, e.y_root))
        self.body.bind("<ButtonPress-1>", self._down)
        self.body.bind("<B1-Motion>", self._drag)
        self.body.bind("<ButtonRelease-1>", self._up)
        self.body.bind("<Motion>", self._rub)

        self.bubble = Bubble(root, self._scale, self._wake, self._clicked)
        self.box = Box(root, self._scale, self._wake, self._act)
        self.entry = self.box.entry
        self.area = desktop.work_area(root)
        self.x, self.y = float(self.area[2] - self.wide - 60), 0.0
        if position:  # put her back on the same screen
            self.x, self.y = float(position[0]), float(position[1])
            self.area = self._area()
        low, high, floor = self._room()
        self.x, self.y = max(low, min(high, self.x)), float(floor)
        self._was = self.x, self.y
        self._next_look = 0.0
        self._draw()
        self._tick_job = root.after(8, self._tick)

    def _measure(self) -> None:
        self.size = self._scale * HEIGHT / 170  # pixels on the screen for each of hers
        self.wide, self.tall = BOX_W * self._scale, BOX_H * self._scale

    # -- drawing -----------------------------------------------------------

    def _draw(self) -> None:
        from PIL import Image

        now, size = self.now, self.size
        breath = round(self.breath * 28 / math.tau) * math.tau / 28  # in steps, so that one breath is drawn only once
        lean = self.lean.value + 5 * math.cos(self.phase) * self.gait + .5 * math.sin(breath - 1) * self.calm
        lift = self.lift + size * 5 * abs(math.sin(self.phase)) * self.gait
        squash = (self.squash.value - (.022 if self.asleep else .011) * math.sin(breath + .4 * math.sin(breath)) * self.calm
                  + self.voice * (.016 * math.sin(now * 17) + .012 * math.sin(now * 27 + 1)))
        width, height, below = round(320 * size), round(242 * size), round(20 * size)
        # the window lies on whole pixels; what is left over goes into the picture, so slow moves don't jerk
        x, y = self.x + self.wide / 2, self.y + self.tall
        left, top = math.floor(x - width / 2), math.floor(y) - height + below
        c, s, (gx, gy) = math.cos(math.radians(lean)), math.sin(math.radians(lean)), self.grip
        x, y = x - left + gx - c * gx + s * gy, y - top - lift + gy - s * gx - c * gy
        standing, sits, stands, x, y, lean, squash = pose = tuple(round(value * parts) / parts for value, parts in (
            (min(1.0, max(0.0, self.stand.value)), 60), (self.turns[0].value, 60), (self.turns[1].value, 60),
            (x, 8), (y, 8), (lean, 16), (squash, 640 * size)))
        looks = left, top, pose, self.watching, self.muted, self.opacity
        busy = self._signs or now < self._notify_until
        if looks == self._drawn and not busy:
            return  # it would be the same picture
        self._drawn = None if busy else looks
        canvas = Image.new("RGBa", (width, height))
        canvas.paste(*self.figure.draw(standing, (sits, stands), x, y, lean, 1 + .8 * squash, 1 - squash, not self._lively()))
        head = y - self.figure.tall(standing) * (1 - squash)
        self._draw_signs(canvas, x, y)
        ground, edge = height - below, 13 * size
        for on, sign, at in ((self.watching, "\ue7b3", -1), (self.muted, "\ue74f", 1)):  # watching: always said openly
            if on:
                lay(canvas, badge(sign, round(2 * edge), ui.GLASS, ui.SECONDARY, ui.EDGE), width / 2 + at * 74 * size, ground - edge)
        if now < self._notify_until:
            grown = min(motion.spring(now - self._noticed, .3, .5), (self._notify_until - now) / .12)
            lay(canvas, badge("\ue8c9", round(30 * size), ui.TINT, ui.ON_TINT, ui.TINT), x + 62 * size, head + 44 * size, scale=grown)  # clear of her card
        self.body.show(canvas, left, top, self.opacity)

    def _float(self, sign: str, x: float, y: float, color: str, high: int = 18) -> None:
        """A small sign drifts up from (x, y), counted from between her feet."""
        self._signs.append((self.now, sign, x, y, color, high))

    def _draw_signs(self, canvas, x: float, y: float) -> None:
        size = self.size
        self._signs = [sign for sign in self._signs if self.now - sign[0] < 1.6]
        for born, sign, dx, dy, color, high in self._signs:
            age = (self.now - born) / 1.6
            paint(canvas, words(sign, round(high * size), face=SYMBOLS), color,
                  x + (dx + 5 * math.sin(age * 5 + born)) * size, y + (dy - 46 * age * (1.6 - .6 * age)) * size,
                  min(1.0, age * 7, (1 - age) * 2.5), .55 + .45 * min(1.0, age * 5))

    def _head(self) -> tuple[float, float]:
        """The top of her head, also while she hangs."""
        lean, (gx, gy) = math.radians(self.lean.value), self.grip
        c, s, arm = math.cos(lean), math.sin(lean), gy + self.figure.tall(min(1.0, max(0.0, self.stand.value)))
        return self.x + self.wide / 2 + gx - c * gx + s * arm, self.y + self.tall + gy - s * gx - c * arm

    # -- speaking -------------------------------------------------------------

    def say(self, text: str, system: str = "reply", on_click=None, stay: bool = False, button: str = "Okay") -> None:
        """Show this above her. With `on_click` the card has a `button` that does it."""
        self.text, self.system, self._click = language.say(text), system, on_click
        self._show_words(button if on_click else "")
        self._schedule_hide(None if stay else IDLE_HIDE_MS)

    def _show_words(self, button: str = "", growing: bool = False) -> None:
        self.bubble.put(self.text, self.system.capitalize() if self.system in self.NAMED else "", button,
                        thinks=not self.text.strip(), growing=growing)

    def talk_state(self, state: str, level: float = 0.0, words: str = "", heard: str = "", quiet: str = "", pc: bool = False) -> None:
        """Where a conversation out loud stands: one of TALKS, or "" when it is over. `level`, from 0 to 1, is how loud
        it is. Her card has `words`, hers; the bar at her feet has `heard`, yours, or else `quiet`. `pc`: it is control mode. Call it as often as you like."""
        self.box.listen(state, level, heard, quiet, pc)
        if self._click:
            return  # a card that waits for a click stays
        if state in ("thinking", "speaking"):
            # one you clicked away stays away until there is something new, and an answer that is being written is more than a line of it
            if (state, words) != self._talk and self.system in ("", *self.TALKS):
                self.say(words, state, stay=True)
        elif self.system in self.TALKS:
            if not self.text:
                self.hide_bubble()
            elif not self._hide_job:
                self.finished()  # it stays there to read for a while
        self._talk = state, words

    def thinking(self) -> None:
        self.say("", "thinking", stay=True)

    def add(self, chunk: str) -> None:
        self.text += chunk
        self.system = "reply"
        self._show_words(growing=True)

    def hold(self) -> None:
        """Keep the card up (she is still saying it)."""
        self._schedule_hide(None)

    def finished(self) -> None:
        self._schedule_hide(IDLE_HIDE_MS + 40 * len(self.text))

    def hide_bubble(self) -> None:
        self.text, self.system, self._click = "", "", None
        self._schedule_hide(None)
        self.bubble.leave()

    def _schedule_hide(self, delay: int | None) -> None:
        if self._hide_job:
            self.root.after_cancel(self._hide_job)
        self._hide_job = self.root.after(delay, self._been_read) if delay else None

    def _been_read(self) -> None:
        if self.bubble.hover:  # you are still at it
            self._schedule_hide(2000)
        else:
            self.hide_bubble()

    def _clicked(self, part: str) -> None:
        """A click on her card. One that asks something goes by its button or its cross only."""
        action = self._click
        if action and part == "card":
            return
        self.hide_bubble()
        if action and part == "button":
            action()

    def react(self, kind: str) -> None:
        """A short remark about being handled; never more than one every few seconds."""
        if time.monotonic() - self._last_line < 6 or self.system == "thinking":
            return
        self._last_line = time.monotonic()
        line = random.choice([x for x in LINES[kind] if x not in self._used])
        self._used = [*self._used, line][-4:]  # never one she just said
        self.say(line)
        self._schedule_hide(5000)
        if self.on_speak:
            self.on_speak(line)

    # -- typing ----------------------------------------------------------------

    def toggle_type(self, show: bool | None = None, x: float | None = None) -> None:
        """Open or close her message box; it comes from `x`, where you clicked her."""
        if not self._hidden:  # or it would take the keys from a game, unseen
            self.box.open(not self.box.writing if show is None else show, x)

    def _act(self, part: str) -> None:
        """A click on one of the buttons in her box."""
        box, order = self.box, self.entry.get().strip()
        if part == "send":
            self._submit()
            return
        self.toggle_type(False)
        if part == "control" and order:  # what you wrote is for the PC
            self.entry.delete(0, "end")
            self.on_control(order)
        elif not (part in ("talk", "control") and box.talk and (part == "control") == box.pc):  # else it is back to what is going on
            {"talk": self.on_talk, "control": self.on_control, "mute": self.on_mute, "end": self.on_control if box.pc else self.on_talk}[part]()

    def _submit(self) -> None:
        message = self.entry.get().strip()
        if message and self.on_send(message):
            self.entry.delete(0, "end")
            self.toggle_type(False)

    # -- being handled ----------------------------------------------------------

    def _set(self, state: str) -> None:
        if state != self.state:
            self.state, self._since = state, self.now

    def _hold(self, x: float, y: float) -> None:
        """From now on she leans around this point, counted from between her feet; nothing moves by it."""
        c, s = math.cos(math.radians(self.lean.value)), math.sin(math.radians(self.lean.value))
        for (gx, gy), way in ((self.grip, 1), ((x, y), -1)):
            self.x += way * (gx - c * gx + s * gy)
            self.y += way * (gy - s * gx - c * gy)
        self.grip = x, y

    def _down(self, event) -> None:
        self._wake()
        self.asleep = False
        self._press = event.x_root, event.y_root, self.x, self.y

    def _drag(self, event) -> None:
        if not self._press:
            return
        x, y, her_x, her_y = self._press
        if self.state == "drag":
            self.x, self.y = her_x + event.x_root - x, her_y + event.y_root - y
            self.area = self._area()
        elif math.hypot(event.x_root - x, event.y_root - y) >= 6 * self._scale:  # less is a click
            self._hold(x - self.x - self.wide / 2, y - self.y - self.tall)  # she hangs from where you took her
            self._press = event.x_root, event.y_root, self.x, self.y
            self._was, self.vx, self.vy = (self.x, self.y), 0.0, 0.0
            self._set("drag")
            self.react("drag")

    def _up(self, _event=None) -> None:
        press, self._press = self._press, None
        if self.state == "drag":
            most = 900 * self.size
            self._drop(max(-most, min(most, self.vx)), max(-most, min(most, self.vy)), self.y)
        elif press:
            self.on_poke() if self.on_poke else self.toggle_type(x=press[0])

    def _drop(self, vx: float, vy: float, high: float) -> None:
        """She falls, starting at this speed; `high` is where she fell from, for her complaint."""
        self.area = self._area()
        self._hold(0, -85 * self.size)
        self.vx, self.vy, self._fell_from = vx, vy, high
        self._set("fall")

    def _rub(self, event) -> None:
        """Back-and-forth strokes over her head count as petting."""
        if self._press or self.state not in ("idle", "pet"):
            return
        x = event.x_root - self.x - self.wide / 2
        self._hand = max(-1.0, min(1.0, x / (50 * self.size)))
        last, before = self._rub_last
        if abs(x - last) < 4:
            return
        way = 1 if x > last else -1
        self._rub_last = x, way
        if before and way != before and event.y_root < self.y + self.tall - 68 * self.size:
            self._rubs = [t for t in self._rubs if self.now - t < 1.6] + [self.now]
            if len(self._rubs) >= 3 and self.state != "pet":
                self._set("pet")
                self.react("pet")
                if self.on_mood:
                    self.on_mood("petted")

    # -- moving about -------------------------------------------------------------

    def _tick(self) -> None:
        """Fast while she moves, slow while she only breathes, and not at all while nobody can see her."""
        self._tick_job, self._wait = None, 1000  # and only once a second should this fail
        try:
            now = time.monotonic()
            if now >= self._next_look:
                self._next_look = now + 1
                self._fullscreen = desktop.fullscreen_busy()
                self._show(not (self._fullscreen or self.user_hidden))
                self._find_floor()
            if not self._hidden:
                if self._press and not _held():
                    self._up()
                self._step(now)
                self._draw()
                more = (self.bubble.step(now, *self._head(), self.area),
                        self.box.step(now, self.x + self.wide / 2, self.y + self.tall, self.area))
                self._wait = min([8 if self._lively() else 100 if self.asleep else 70, *(wait for wait in more if wait)])
        finally:
            if not (self.user_hidden or self._tick_job):
                self._tick_job = self.root.after(self._wait, self._tick)

    def _wake(self) -> None:
        """Something happens now: it doesn't wait for the next tick, nor starts with what has passed since the last."""
        self.now = max(self.now, time.monotonic())
        if self._tick_job and self._wait > 8 and not self._hidden:
            self.root.after_cancel(self._tick_job)
            self._wait = 1
            self._tick_job = self.root.after(1, self._tick)

    def _lively(self) -> bool:
        return bool(self.state not in ("idle", "cling") or self._press or self.talking or self.lift or self._leap or self._signs and not self.asleep
                    or self.now < self._notify_until or self.gait > .01 or self.voice > .01 or self.calm < .99 and self.state == "idle"
                    or any(abs(spring.speed) > most for spring, most in ((self.lean, .4), (self.squash, .01), (self.stand, .02), (self.turns[0], .02), (self.turns[1], .02))))

    def _show(self, visible: bool) -> None:
        if visible != self._hidden:
            return
        if self._press or self.state == "drag":
            self._press = None
            self._drop(0.0, 0.0, self.y)
        self._hidden = not visible
        if visible:
            self.body.deiconify()
            if self.through:
                self.set_click_through(True)
        else:
            self.body.withdraw()
            self.box.open(False)
            self.bubble.hide()
            self.box.hide()

    def toggle_hidden(self) -> None:
        self.user_hidden = not self.user_hidden
        self._show(not (self._fullscreen or self.user_hidden))
        if self._tick_job:
            self.root.after_cancel(self._tick_job)
            self._tick_job = None
        if not self.user_hidden:
            self._tick()

    def spot(self) -> tuple[int, int, int] | None:
        """Where she is (left, top, width), or None while she can't be seen."""
        return None if self._hidden else (round(self.x), round(self.y), round(self.wide))

    def set_click_through(self, on: bool) -> bool:
        ok = desktop.set_click_through(self.body, on)
        desktop.set_click_through(self.bubble.layer, on)
        self.through = on and ok
        return ok

    def set_music(self, playing: bool) -> None:
        self.music = playing

    def beat(self) -> None:
        self._wake()
        self._beat_at, self._beats = self.now, self._beats + 1
        if self._beats % 16 == 0:
            self._dance = random.choice([d for d in DANCES if d != self._dance])
        if self.state != "dance":
            return
        self._float("\u266a\u266b"[self._beats % 4 // 2], 66 * (1 if self._beats % 2 else -1), -105, ui.TINT, 20)
        if self._dance == "hop" or self._dance == "twirl" and self._beats % 2 == 0:
            self._leap = self.now, 13.0
        else:
            self.squash.speed += 3.2 if self._dance == "nod" else 1.5

    def notice(self) -> None:
        """A few hops and a '!' for something new."""
        self._wake()
        self.asleep = False
        if self.now >= self._notify_until:
            self._noticed = self.now
        self._notify_until = self.now + 2.5
        self._jump(20)

    def _jump(self, height: float) -> None:
        """Down a little first, then off."""
        if self.state in ("idle", "land", "pet", "walk") and not (self.lift or self._leap):
            self.squash.speed += 3.2
            self._leap = self.now + .1, height

    def _area(self):
        return desktop.work_area(self.root, (self.x + self.wide / 2, self.y + self.tall / 2))

    def _room(self) -> tuple[float, float, float]:
        """How far she can go to the left and right, touching the edge of the screen, and her place on its floor."""
        left, _top, right, bottom = self.area
        beyond = max(0.0, self.wide / 2 - self.figure.stand.width / 2 - 10 * self.size)
        return left - beyond, max(left - beyond, right - self.wide + beyond), bottom - self.tall

    def _find_floor(self) -> None:
        """The taskbar moved, or a screen is gone: she comes along."""
        if self.state not in ("idle", "pet", "dance"):
            return
        self.area = self._area()
        low, high, floor = self._room()
        self.x = max(low, min(high, self.x))
        if self.y < floor - 1:
            self._drop(0.0, 0.0, floor)
        self.y = min(self.y, floor)

    def _step(self, now: float) -> None:
        """Bring her to this moment. A late frame is a longer step, never a slower walk."""
        dt, self.now = min(.12, max(0.0, now - self.now)), now
        if not dt:
            return
        first = dt if self._lively() else min(dt, .016)  # what starts after a calm wait starts at its beginning
        size, age, state = self.size, now - self._since, self.state
        low, high, floor = self._room()
        rest = 1 if self.sulking else -1  # she looks away when she sulks
        lean, squash, turn, stand, gait = 0.0, 0.0, self._faces[1], 1, 0.0
        if state == "drag":
            follow = 1 - math.exp(-20 * dt)
            self.vx += ((self.x - self._was[0]) / dt - self.vx) * follow
            self.vy += ((self.y - self._was[1]) / dt - self.vy) * follow
            lean, squash = 26 * math.tanh(self.vx / size / 800), -.05  # her feet stay behind
        elif state == "fall":
            self.vx *= math.exp(-1.5 * dt)
            self.vy = min(self.vy + FALL * size * dt, 2600 * size)
            self.x, self.y = self.x + self.vx * dt, self.y + self.vy * dt
            if not low <= self.x <= high:
                self.x, self.vx = max(low, min(high, self.x)), 0.0
            squash = -min(.1, abs(self.vy) / size / 16000)
            if self.y >= floor:
                hard, high_up = self.vy / size, floor - self._fell_from > 120 * size
                self._hold(0, 0)
                self.y, self.vx, self.vy = floor, 0.0, 0.0
                self.squash.speed = 7.5 * min(1.0, hard / 1600)
                self._set("land")
                if high_up:
                    self.react("drop")
                    if self.on_mood:
                        self.on_mood("dropped")
        elif state == "land":
            stand, turn = 0, rest
            if age > .5:
                self._set("idle")
                if self.on_moved:
                    self.on_moved(int(self.x), int(self.y))
        elif state == "pet":
            stand, turn, lean, squash = 0, rest, 8 * self._hand, .055 + .03 * math.sin(age * 14)
            if now >= self._next_sign:
                self._next_sign = now + .38
                self._float("\u2665", random.uniform(-52, 52), random.uniform(-128, -95), PINK, random.randint(16, 25))
            if age > 1.8 and (not self._rubs or now - self._rubs[-1] > 1.2):
                self._rubs = []
                self._set("idle")
        elif state == "walk":
            goal = max(low, min(high, self._goal))
            way = goal - self.x
            turn = math.copysign(1, way) if abs(way) > 1 else turn
            most = min(WALK * size, math.sqrt(520 * size * abs(way)))  # slowing down in time to stop right there
            want, more = math.copysign(most, way) if age > .22 else 0.0, 420 * size * dt  # she gets up first
            self.vx += max(-more, min(more, want - self.vx))
            self.x += max(-abs(way), min(abs(way), self.vx * dt))
            gait = min(1.0, abs(self.vx) / (WALK * size))
            lean = 2.5 * self.vx / (WALK * size)
            self.phase += math.pi * abs(self.vx) * dt / (STEP * size)  # her steps cover the ground, she doesn't slide
            if age > .3 and abs(goal - self.x) < .5:
                self.x, self.vx = goal, 0.0
                if goal in (low, high):
                    top = self.area[1] + 40
                    self._wall, self._climb_top = -1 if goal == low else 1, random.uniform(top, max(top + 1, floor - 200 * size))
                    self._hold(0, -85 * size)
                    self._set("climb")
                else:
                    self._set("idle")
        elif state in ("climb", "descend"):  # hauling herself along the edge of the screen
            self.phase += 5.4 * dt
            pull = CLIMB * size * (1 + .85 * math.sin(self.phase)) * dt
            lean, squash, turn = self._wall * (10 + 3 * math.cos(self.phase)), .05 * math.cos(self.phase), self._wall
            if state == "descend":
                self.y = min(floor, self.y + pull)
                if self.y >= floor:
                    self._hold(0, 0)
                    self.y = floor
                    self._set("idle")
            else:
                self.y -= pull
                if self.y <= self._climb_top:
                    self._set("cling")
        elif state == "cling":
            lean = self._wall * (11 + 1.5 * math.sin(age * 1.7))
            if age > 5:
                if random.random() < 0.5:
                    self._set("descend")
                else:
                    self._drop(0.0, 0.0, floor)
        elif state == "dance":
            if not self.music or self.system or self._typing():
                self._set("idle")
            elif self._beat_at < now - 1.2:
                self.beat()  # quiet: gentle time
            lean = (1 if self._beats % 2 else -1) * {"sway": 9, "hop": 4}.get(self._dance, 0)
            turn = 1 if self._dance == "twirl" and self._beats % 4 >= 2 else -1
        else:  # sitting is her resting pose; the upset standing one is for being handled and moving
            stand, turn = 0, rest
            busy = self.system or self._typing()
            if self.music and not busy:
                self.asleep = False
                self._set("dance")
            elif self.asleep:
                lean = 3.0
                if now >= self._next_sign:
                    self._next_sign = now + 3
                    self._float("z", 46, -112, ui.TINT, random.randint(15, 21))
            elif now < self._quirk_until:
                if self._quirk == "look":
                    turn, lean = -rest, -2.0 * rest
                elif self._quirk == "stretch":
                    stand, squash = 1, -.07
            elif now >= self._next_quirk:
                self._next_quirk = now + random.uniform(10, 28)
                self._quirk = random.choice([q for q in ("look", "stretch", "hop") if q != self._quirk])
                self._quirk_until = now + (2.4 if self._quirk == "look" else 1.4)
                if self._quirk == "hop":
                    self._jump(16)
            elif now >= self._next_roam:
                self._next_roam = now + random.uniform(*ROAM_EVERY)
                if self.roaming and not busy:
                    self.wander()

        if self._leap and now >= self._leap[0]:
            self._rise, self._leap = math.sqrt(2 * HOP * self._leap[1]) * size, None
            self.squash.speed -= 2
        if self._rise or self.lift:
            self._rise -= HOP * size * dt
            self.lift += self._rise * dt
            if self.lift <= 0:
                self.squash.speed += min(4.5, -self._rise / size / 70)
                self.lift = self._rise = 0.0
                if now < self._notify_until:
                    self._jump(20)
        for spring, goal in ((self.lean, lean), (self.squash, squash), (self.stand, stand)):
            spring.step(goal, first)
        self._faces[stand] = turn
        for facing, goal, unseen in zip(self.turns, self._faces, (self.stand.value > .65, self.stand.value < .35)):
            if unseen:
                facing.value, facing.speed = goal, 0.0  # the pose she takes next already looks the right way
            else:
                facing.step(goal, first)
        ease = 1 - math.exp(-10 * dt)
        self.gait += (gait - self.gait) * ease
        self.calm += ((state == "idle") - self.calm) * ease
        self.voice += (self.talking - self.voice) * ease
        self.breath += dt * math.tau / (5.4 if self.asleep else 3.9)
        self._was = self.x, self.y

    def wander(self, goal: float | None = None) -> None:
        """Walk there; past the edge means up to it, and up the wall."""
        self.area = self._area()
        low, high, _floor = self._room()
        self._goal = max(low, min(high, random.choice([low, high, random.uniform(low, high)]) if goal is None else goal))
        self._set("walk")

    def _typing(self) -> bool:
        return self.box.up

    def set_roaming(self, on: bool) -> None:
        self.roaming = on
        if not on and self.state in ("walk", "climb", "cling", "descend"):
            self._drop(0.0, 0.0, self.y)

    def redress(self) -> None:
        """The colours of the window have changed."""
        self._drawn = None
        self.bubble.redress()
        self.box.redress()

    def resized(self) -> None:
        """After resize(): she grows or shrinks where she stands."""
        middle, floor, before = self.x + self.wide / 2, self.y + self.tall, self.size
        self._measure()
        if self.size != before:
            self.x, self.y = middle - self.wide / 2, floor - self.tall
            self.refresh_picture()

    def set_opacity(self, share: float) -> None:
        self.opacity = share

    def change(self, who: Character) -> None:
        """Somebody else from now on, on the same spot."""
        self.who = who
        self.hide_bubble()
        self.refresh_picture()

    def refresh_picture(self) -> None:
        self.figure, self._drawn = Figure(self.who, round(HEIGHT * self._scale)), None
        self._draw()

    def destroy(self) -> None:
        self._schedule_hide(None)
        if self._tick_job:
            self.root.after_cancel(self._tick_job)
        self.user_hidden = True  # a tick that is running now is the last one
        for window in (self.body, self.bubble, self.box):
            window.destroy()
