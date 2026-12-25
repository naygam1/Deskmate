"""The desktop window: the pages in client/web, joined to the rest of the app.

The pages show things and ask for things. What is done (the server, the voice, the figure on the desktop) stays in App; this class tells
the pages what changed and answers what they ask.
"""

from __future__ import annotations

import base64
import ctypes
import io
import json
import queue
import re
import shutil
import sys
import time
import traceback
import webbrowser
from datetime import date, datetime
from functools import cache
from pathlib import Path
from tkinter import filedialog, font
from types import SimpleNamespace

import segno

from server import character, language
from server.character import me

from . import app as classic
from . import autostart, cutout, desktop, pet, phrases, sounds, ui, voice, webview
from .api import DeskmateError, LoginRequired
from .app import ALERT, ODD, App, clock24, load_config, minutes_until, save_config
from .backdrop import apply_backdrop
from .hotkeys import SHORTCUTS
from .native import model

WEB = Path(__file__).with_name("web")
NEW_VOICE = character.DATA / "new-voice.npy"  # just learned, for a character that isn't saved yet
LATER = object()  # what an action returns when its answer comes from the server
PICTURES = [("Pictures", "*.png *.jpg *.jpeg *.webp *.gif")]
PAGES = ("home", "chat", "calendar", "notes", "characters", "pictures", "settings")
KINDS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
EMPTY = {"schedule": 0, "memories": None, "reminders": [], "music": "", "mood": ""}  # what the page knows before the server answers
SWITCHES = {"morning": True, "loud": True, "watch": False, "context": True, "control": True, "phone_screen": True, "phone_control": True, "remote": True,
            "dim": False, "roam": True, "dance": True, "open_window": True, "alarm_voice": True, "alarm_wake": True, "talk_over": False, "drive": True}  # saved as on or off, with what each starts as


def _clock(value) -> str:
    """A time of day like 7:30 or 07:30, as 07:30."""
    if not (found := re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(value).strip())):
        raise ValueError("Use a time like 09:30.")
    return f"{int(found[1]):02}:{found[2]}"


CHOICES = {"checkins": ("normal", lambda v: v if v in ("often", "normal", "less", "off") else 1 / 0),
           "break_minutes": (60, lambda v: max(10, min(240, int(v)))),
           "loud_limit": (40, lambda v: max(1, min(100, int(v)))),
           "volume": (60, lambda v: max(0, min(100, int(v)))),
           "bedtime": ("23:00", _clock),
           "quiet": (classic.QUIET, lambda v: "-".join(_clock(part) for part in v)),
           "alarm_sound": ("chime", lambda v: v if v in (*sounds.NAMES, "voice") else 1 / 0), "snooze_minutes": (9, lambda v: max(1, min(60, int(v)))),
           "talk_pause": (0.8, lambda v: max(0.4, min(3.0, float(v))))}


def pictures(folder: Path) -> list[Path]:
    """The user's own pictures, for the pages."""
    return sorted((path for path in folder.glob("*") if path.suffix.lower() in KINDS), key=lambda path: path.name.lower()) if folder.is_dir() else []


@cache  # by when it was changed
def picture_shape(path: Path, _changed: int) -> dict:
    """How wide and high a picture is, so that its place is right before it is there."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            wide, high = image.size
            if image.getexif().get(0x0112, 1) > 4:  # taken with the camera on its side
                wide, high = high, wide
        return {"wide": wide, "high": high}
    except Exception:  # noqa: BLE001 - a broken picture keeps an ordinary place
        return {"wide": 3, "high": 4}


@cache
def shown_picture(path: Path, _changed: int, size: tuple[int, int]) -> str:
    return picture_url(path, size)


def picture_url(path: Path, size: tuple[int, int], face: bool = False) -> str:
    """A picture small enough to hand to the page as text; "" when it can't be read."""
    try:
        from PIL import Image, ImageOps

        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
        if face:
            image = ImageOps.fit(image, size, centering=(0.5, 0.22))
        else:
            image.thumbnail(size, Image.LANCZOS)
        data = io.BytesIO()
        image.save(data, "WEBP", quality=90)
        return "data:image/webp;base64," + base64.b64encode(data.getvalue()).decode()
    except (ImportError, OSError, ValueError):
        return ""


class Chat:
    """The conversation, kept here so a page that reloads can be filled again."""

    LIMIT = 200  # oldest messages go after this

    def __init__(self, show) -> None:
        self.items: list[dict] = []
        self.current: dict | None = None  # the reply that is still arriving
        self._show, self._number = show, 0  # show(item) after a change; show(None) when it was cleared

    @property
    def bubbles(self) -> list[dict]:
        return [item for item in self.items if item["who"] != "note"]

    def _add(self, who: str, text: str, **more) -> dict:
        self._number += 1
        item = {"id": self._number, "who": who, "text": text, "typing": False, "error": False,
                "day": time.strftime("%Y-%m-%d"), **more}
        self.items.append(item)
        del self.items[:-self.LIMIT]
        self._show(item)
        return item

    def add(self, who: str, body: str = "", label: str | None = None, *, typing: bool = False,
            when: str | None = None, picture: str = "") -> dict:
        who = "you" if who == "you" else "mate"
        item = self._add(who, body, label=label or "", typing=typing, picture=picture, old=when is not None,
                         when=time.strftime("%H:%M") if when is None else when)
        if who == "mate" and (typing or not body):
            self.current = item
        return item

    def append(self, chunk: str) -> None:
        item = self.current or self.add("mate")
        item["typing"] = False
        item["text"] += chunk
        self._show(item)

    def stop_typing(self) -> None:
        if self.current and self.current["typing"]:
            self.current["typing"] = False
            self._show(self.current)

    def finish(self) -> None:
        self.stop_typing()
        self.current = None

    def fail(self, message: str) -> None:
        item, self.current = self.current, None
        if item:
            item.update(typing=False, error=True, text=(item["text"] + "\n\n" if item["text"].strip() else "") + message)
            self._show(item)
        else:
            self.note(message, error=True)

    def note(self, message: str, error: bool = False) -> None:
        self._add("note", message.strip(), error=error)

    def clear(self) -> None:
        self.items.clear()
        self.current = None
        self._show(None)

    def transcript(self) -> str:
        names = {"you": "You: ", "mate": f"{me()}: ", "note": ""}
        return "\n".join(names[item["who"]] + item["text"] for item in self.items)


class Window(App):
    _next = {page: ("reminders", "events") for page in PAGES}  # the sidebar always shows what's next
    SHOWS = {**_next, "notes": ("reminders", "events", "memories")}

    # -- the window ------------------------------------------------------------------

    def _build_window(self) -> None:
        config = load_config()
        look, saved = config.get("look") or {}, {key: value for key, value in (config.get("window") or {}).items() if isinstance(value, (int, float))}
        self.page, self.calendar, self._shown, self._ready = "home", None, False, False
        self._awake = True  # the page draws, seen or not
        self._veiled, self._opacity, self._crashes = None, 1.0, []
        self._known: dict = {}         # everything the page has been told
        self._behind: set[str] = set()  # what changed while nobody was looking
        self._dark, self._color = bool(saved.get("dark")), saved.get("color", "#f7f1f4")
        self.chat = self._keep_lines(Chat(self._show_message))
        # App writes to these as if they were Tk's labels and buttons
        self.status = SimpleNamespace(configure=lambda text="", fg=None: self.push(
            status={"text": text, "alert": fg == ALERT}))
        self.send_button = SimpleNamespace(set_enabled=lambda on: self.push(busy=not on))
        self.entry = SimpleNamespace(focus_set=self._to_message_box)

        root = self.root
        root.configure(bg=self._color)
        root.minsize(880, 580)
        root.attributes("-alpha", 0.0)  # nothing to see until the page is drawn
        root.geometry(self._place(saved))
        root.update()
        self._hwnd = int(root.wm_frame(), 16)
        self._open_page()
        self._frame = webview.Frameless(self._hwnd)
        root.geometry(self._place(saved))  # again: the page also got the height of the title bar that is gone
        if saved.get("maximized"):
            root.state("zoomed")  # now, while it can't be seen, so the page is ready at this size
        root.update()
        self.push(starting="Waking up\u2026", page="home", look=look, status={"text": "", "alert": False}, busy=False, missing=[], pictures=[], **EMPTY, maximized=bool(saved.get("maximized")),
                  can={"look": bool(self.eyes), "control": bool(self.control), "hands": bool(self.hands and self.ears)}, control="")
        self.push(can={**self._known["can"], "talk": bool(self.ears)}, talk=None, talkLevel=0)
        self._new_picture()
        self._show_voice()
        self._list_pictures()
        self._wait_for_page()
        root.protocol("WM_DELETE_WINDOW", self.close_window)
        root.bind("<Map>", lambda e: e.widget is root and self._seen(True))
        root.bind("<Unmap>", lambda e: e.widget is root and self._seen(False))
        root.withdraw()
        root.attributes("-alpha", 1.0)
        self._apply_look(look)
        self._read()
        self._tick()

    def _open_page(self) -> None:
        folder = classic.CONFIG_DIR / "pictures"
        folder.mkdir(parents=True, exist_ok=True)
        self.view = webview.WebView(self._hwnd, {"mate": WEB, "pictures": folder}, classic.CONFIG_DIR / "window", self._color)

    def _wait_for_page(self, seconds: float = 45.0) -> None:
        """Let the engine start. OSError when it can't. It tells a failure at once;
        the long wait is for a PC that is still busy starting Windows."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.root.update()
            try:
                message = self.view.inbox.get(timeout=0.01)
            except queue.Empty:
                continue
            if message.get("do") == "_failed":
                raise OSError(f"the window engine didn't start ({message['why']})")
            self._handle(message)
            if self._ready:
                return
        raise OSError("the window engine didn't answer")

    def _place(self, saved: dict) -> str:
        """Where the window was, if that is still on a screen; otherwise the middle."""
        width, height = (max(low, int(saved.get(key, size))) for key, size, low in
                         (("width", 1200, 880), ("height", 800, 580)))
        left, top, right, bottom = desktop.work_area(
            self.root, (saved["x"] + width / 2, saved["y"] + 20) if "x" in saved else None)
        width, height = min(width, right - left), min(height, bottom - top)
        x = max(left - 8, min(int(saved.get("x", (left + right - width) // 2)), right - width))
        y = max(top, min(int(saved.get("y", (top + bottom - height) // 2)), bottom - height))
        return f"{width}x{height}+{x}+{y}"

    def _remember_place(self) -> None:
        saved = load_config().get("window") or {}
        saved["maximized"] = self.root.state() == "zoomed"
        if self.root.state() == "normal":
            size, x, y = self.root.geometry().replace("+-", "+~").split("+")
            width, height = size.split("x")
            saved.update(width=int(width), height=int(height), x=int(x.replace("~", "-")), y=int(y.replace("~", "-")))
        save_config(window={**saved, "color": self._color, "dark": self._dark})

    def _seen(self, on: bool) -> None:
        """The window came up, or went away: a hidden page sleeps, and catches up later."""
        if on == self._shown:
            return
        self._shown = on
        self._wake(on)
        if on and self.client:
            self.refresh_lists()

    def _wake(self, on: bool) -> None:
        self._awake = on
        self.view.visible(on)
        if on:
            self._catch_up()

    def show_window(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self.close_window)
        if not self._shown:
            self.root.attributes("-alpha", 0.0)  # unseen until the page says it is drawn; on a busy PC that takes a while
            self._veiled = self.root.after(1500, self.do_drawn)
        if not self._shown and self._known["maximized"]:
            self.root.state("zoomed")  # deiconify would bring it back small
        else:
            self.root.deiconify()
        self._seen(True)
        self.view.send({"event": "shown"})
        self.root.lift()
        self.root.focus_force()
        self.view.focus()

    def do_drawn(self, _message=None) -> None:
        """The page is on the window now: let it be seen."""
        if self._veiled:
            self.root.after_cancel(self._veiled)
            self._veiled = None
            self.root.attributes("-alpha", self._opacity)

    def close_window(self) -> None:
        self._remember_place()
        super().close_window()

    def _step_aside(self) -> None:
        if "--boot" in sys.argv or not load_config().get("open_window", True):
            self.root.withdraw()  # started by Windows: only the figure on the desktop
            self.root.after(5000, lambda: self._shown or self._wake(False))  # Home is drawn by then, ready to be opened
        else:
            self.show_window()

    def quit(self) -> None:
        if self.root.state() != "withdrawn":
            self._remember_place()
        self.root.withdraw()  # first, so nobody sees it empty
        self._frame.close()
        self.view.close()
        super().quit()

    # -- telling the page ---------------------------------------------------------------

    def push(self, **values) -> None:
        """Show these on the page, if they are news. While it is hidden they wait."""
        news = {key: value for key, value in values.items() if key not in self._known or self._known[key] != value}
        self._known.update(news)
        if self._ready and self._awake:
            if news:
                self.view.send({"set": news})
        else:
            self._behind |= news.keys()

    def _show_message(self, item: dict | None) -> None:
        if self._ready and self._awake:
            self.view.send({"say": item} if item else {"set": {"chat": []}})
        else:
            self._behind.add("chat")

    def _catch_up(self) -> None:
        news = {key: self.chat.items if key == "chat" else self._known[key] for key in self._behind}
        self._behind.clear()
        if news:
            self.view.send({"set": news})

    def _read(self) -> None:
        """Everything the page asked for since last time."""
        self.root.after(10 if self._awake else 100, self._read)  # first, so that nothing below can end it
        while not self.view.inbox.empty():
            self._handle(self.view.inbox.get())

    def _handle(self, message: dict) -> None:
        name, ask = str(message.get("do")), message.get("ask")
        if name == "_size":
            if self._shown:  # hidden, it keeps the size to come back to
                self.push(maximized=message["maximized"])
            return
        if name in ("_crashed", "_failed"):
            self._ready = False
            self._crashes = [at for at in self._crashes if time.monotonic() - at < 60] + [time.monotonic()]
            print("window: the page stopped; opening it again")
            # at once, but not in a tight loop when it keeps stopping
            self.root.after(0 if len(self._crashes) < 4 else 60_000,
                            self._open_page if message.get("all", True) else self.view.reload)
            return
        action = getattr(self, "do_" + name, None)
        try:
            if action is None:
                raise ValueError(f"the page asked for something unknown: {name[:40]}")
            result = action(message)
        except (ValueError, OSError) as exc:
            self._answer(ask, error=str(exc))
        except Exception:  # noqa: BLE001 - one bad click must not stop the window
            traceback.print_exc()
            self._answer(ask, error=ODD)
        else:
            if result is not LATER:
                self._answer(ask, result)

    def _answer(self, ask, value=None, error: str = "") -> None:
        if ask is not None:
            self.view.send({"answer": ask, "value": value, "error": error})

    def _server(self, message: dict, work, after=None) -> object:
        """Ask the server without stopping the window, then answer the page."""
        client = self.client

        def job():
            try:
                return work(), ""
            except LoginRequired as exc:
                self._results.put((self._failed, exc))
                return None, str(exc)
            except DeskmateError as exc:
                return None, str(exc)
            except Exception:  # noqa: BLE001 - the page waits for an answer, whatever it is
                traceback.print_exc()
                return None, ODD

        def done(result) -> None:
            value, error = result
            if client is not self.client:
                error = "That got lost. Try it again."
            elif after and not error:
                after()
            self._answer(message.get("ask"), value, error)

        if not client:
            raise ValueError("Still starting. Try again in a moment.")
        self.run(job, done)
        return LATER

    def _tick(self) -> None:
        self.root.after(1000, self._tick)
        hour = datetime.now().hour
        if getattr(self, "_hour", None) != hour:
            self._hour = hour
            self.push(greeting=model("greeting", {"hour": hour}))
        mood = self.mood
        self.push(music=self.context.music if isinstance(self.context.music, str) else "",
                  mood="A bit grumpy" if mood.frustration >= 1.5 else "In a good mood" if mood.warmth >= 3 else "")

    # -- what App shows, now on the page -----------------------------------------------------

    def show_page(self, key: str) -> None:
        changed, self.page = self.page != key, key
        self.push(page=key)
        if changed and self.client:
            self.refresh_lists()

    def _to_message_box(self) -> None:
        self.view.focus()
        self.view.send({"event": "write"})

    def _show_voice(self) -> None:
        self.push(voice={"available": bool(self.voice), "on": bool(self.voice) and self.speak_var.get()})

    def _show_reminders(self, items) -> None:
        self._reminders = items
        self.push(reminders=model("reminders", items))
        self._schedule_changed()

    def _schedule_changed(self) -> None:
        self.push(schedule=[self._routines, self._reminders])
        if "Couldn't refresh" in self._known["status"]["text"]:
            self.status.configure(text="online")

    def _show_calendar_status(self) -> None:
        self.push(missing=sorted(self._calendar_errors))

    def _show_memories(self, items) -> None:
        self.push(memories=model("memories", items))

    def _new_picture(self) -> None:
        now = character.current()
        figure = now.picture("figure.png", "stand.png", "portrait.png") or Path()
        self.push(art={"face": picture_url(now.face or Path(), (168, 168), face=True), "figure": picture_url(figure, (420, 560)),
                       "sitting": picture_url(now.picture("sit.png") or figure, (200, 220))})

    def ask_picture(self) -> None:
        self.show_page("chat")
        self.view.send({"event": "photo"})  # the page asks for it, and keeps it beside the message box

    # -- the window's own buttons ------------------------------------------------------------

    def do_ready(self, _message) -> None:
        """The page is drawn (again): tell it everything."""
        self._ready = True
        self.view.visible(self._awake)
        self.view.send({"set": {**self._known, "chat": self.chat.items}})
        self._behind.clear()

    def do_trouble(self, message) -> None:
        print("window:", str(message.get("text"))[:500])

    def do_minimize(self, _message) -> None:
        self.root.iconify()

    def do_maximize(self, _message) -> None:
        self.root.state("normal" if self.root.state() == "zoomed" else "zoomed")

    def do_close(self, _message) -> None:
        self.root.after(0, self.close_window)  # it may be the end of the window: after this message

    def do_stretch(self, _message) -> None:
        """The page covers the window's top edge, so it passes on a pull there."""
        user32 = ctypes.windll.user32
        user32.ReleaseCapture()
        user32.PostMessageW(ctypes.c_void_p(self._hwnd), 0x112, 0xF003, 0)  # resize, from the top

    def do_colors(self, message) -> None:
        """The page's colours, for what is drawn outside it: the window's frame, menus and the speech on the desktop."""
        colors = {name: value for name, value in message.items()
                  if isinstance(value, str) and len(value) == 7 and value[0] == "#" and int(value[1:], 16) >= 0}
        self._color, self._dark = colors["page"], bool(message.get("dark"))
        self.root.configure(bg=self._color)
        self.view.color(self._color)
        apply_backdrop(self.root, dark=self._dark, title=self._color)
        ui.GLASS, ui.PRIMARY, ui.SECONDARY = colors["card"], colors["ink"], colors["soft"]
        ui.EDGE, ui.TINT, ui.ON_TINT = colors["line"], colors["accent"], colors["onAccent"]
        if self.pet:
            self.pet.redress()
        self.cards.redress()

    def do_look(self, message) -> None:
        look = message["look"]
        if not isinstance(look, dict) or len(json.dumps(look)) > 100_000:
            raise ValueError("That look is too big to save.")
        save_config(look=look)
        self._known["look"] = look
        self._apply_look(look)

    def _apply_look(self, look: dict) -> None:
        """The parts of the look that aren't on the page."""
        view = model("window", look)
        self._opacity = view["opacity"]
        self.root.attributes("-topmost", view["top"])
        if not self._veiled:
            self.root.attributes("-alpha", self._opacity)
        pet.resize(view["petSize"])
        pet.IDLE_HIDE_MS = view["petStayMs"]
        if self.pet:
            self.pet.resized()
            self.pet.set_opacity(view["petOpacity"])

    def show_pet(self) -> None:
        pet_before = self.pet
        super().show_pet()
        if not pet_before:
            self._apply_look(load_config().get("look") or {})

    def do_quit(self, _message) -> None:
        self.root.after(0, self.quit)  # after this message has been dealt with

    # -- pages and lists -------------------------------------------------------------------------

    def do_page(self, message) -> None:
        if message["page"] in PAGES:
            self._known["page"] = self.page = message["page"]
            if self.client:
                self.refresh_lists()

    def do_refresh(self, _message) -> None:
        self.refresh_lists()

    def do_design(self, _message) -> dict:
        return {**model("design", {"phone": False}), "views": model("views", {}), "name": me()}

    def do_range(self, message) -> dict:
        """Convert reminder timestamps in the PC's time zone before laying out the calendar."""
        reminders = []
        for row in self._reminders:
            try:
                due = datetime.fromtimestamp(float(row["next_due"]))
            except (KeyError, TypeError, ValueError, OverflowError, OSError):
                continue
            reminders.append({"row": row, "day": due.date().isoformat(), "minute": due.hour * 60 + due.minute})
        return model("calendar", {
            "first": message["first"], "days": max(1, min(62, int(message["days"]))),
            "routines": self._routines, "reminders": reminders, "reminder_minutes": 20,
        })

    def do_addReminder(self, message) -> object:
        title = str(message.get("title", "")).strip()
        if not title:
            raise ValueError("Type what to remind you about first.")
        minutes, client = [self._minutes(message), *(self._minutes({"at": at}) for at in message.get("also") or [])], self.client
        every = [float(message["every"]) / 60] if message.get("every") else []
        if every and every[0] < 1:
            raise ValueError("Once a minute is as often as it goes.")
        # "every monday and friday" is a weekly reminder for each of the days
        return self._server(message, lambda: [client.add_reminder(title, each, *every) for each in minutes] and None, self.refresh_lists)

    @staticmethod
    def _minutes(message) -> float:
        """How long until the time the page chose."""
        if message.get("at"):
            minutes = (datetime.fromisoformat(message["at"]) - datetime.now()).total_seconds() / 60
            if minutes <= 0:
                raise ValueError("That time has passed. Pick a later one.")
            return minutes
        if message.get("hour") is not None:
            return minutes_until(int(message["hour"]), bool(message.get("tomorrow")))
        return float(message.get("minutes", 30))

    def do_moveReminder(self, message) -> object:
        client, seconds = self.client, self._minutes(message) * 60
        return self._server(message, lambda: client.change_reminder(int(message["id"]), in_seconds=seconds) and None, self.refresh_lists)

    def do_doneReminder(self, message) -> object:
        """Done for good, or for this time when it repeats."""
        client, number = self.client, int(message["id"])
        row = next((row for row in self._reminders if row["id"] == number), {})
        every = row.get("interval_seconds")
        change = {"next_due": float(row["next_due"]) + every} if every else {"status": "done"}
        return self._server(message, lambda: client.change_reminder(number, **change) and None, self.refresh_lists)

    def do_when(self, message) -> dict:
        """What is meant by "call mom tomorrow at 6pm": a title, a time, and how often."""
        return model("when", {"text": character.unnamed(str(message["text"])[:500]), "now": f"{datetime.now():%Y-%m-%dT%H:%M}"})

    def do_removeReminder(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.delete_reminder(int(message["id"])), self.refresh_lists)

    def do_memories(self, message) -> object:
        client = self.client
        return self._server(message, lambda: [item["content"] for item in client.memories()])

    def do_addMemory(self, message) -> object:
        text, client = str(message.get("text", "")).strip(), self.client
        if not text:
            raise ValueError("Type something to remember first.")
        return self._server(message, lambda: client.add_memory(text), self.refresh_lists)

    def do_removeMemory(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.delete_memory(int(message["id"])), self.refresh_lists)

    def do_saveEvent(self, message) -> object:
        event, client = message["event"], self.client
        spec = {key: str(event.get(key) or "").strip() for key in ("title", "first", "start", "end", "repeat", "color", "place")}
        if not 1 <= len(spec["title"]) <= 120:
            raise ValueError("Give your event a name, up to 120 characters.")
        spec["first"] = date.fromisoformat(spec["first"]).isoformat()
        spec["all_day"] = bool(event.get("all_day"))
        spec["start"], spec["end"] = ("00:00", "23:59") if spec["all_day"] else (_clock(spec["start"]), _clock(spec["end"]))
        if spec["start"] == spec["end"]:
            raise ValueError("Choose two different times or turn on All day.")
        spec["weekdays"] = [int(day) for day in event.get("weekdays", [])] if spec["repeat"] == "Weekly" else []
        number = event.get("id")
        return self._server(message, lambda: client.update_routine(int(number), spec) if number
                            else client.add_routine(spec), self.refresh_lists)

    def do_removeEvent(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.remove_routine(int(message["id"])), self.refresh_lists)

    def do_google(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.google_calendars())

    def do_openGoogle(self, _message) -> None:
        webbrowser.open("https://calendar.google.com/calendar/r/settings?hl=en")  # the steps on the card are in English

    def do_linkGoogle(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.link_google(message["url"]), self.refresh_lists)

    def do_unlinkGoogle(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.unlink_google(message["id"]), self.refresh_lists)

    # -- the phone -------------------------------------------------------------------------------------

    def do_pair(self, message) -> object:
        """Let phones in, and make a picture to scan that signs one in."""
        if self.home.phone()["address"].startswith("127."):
            raise ValueError("This PC isn't in a network. Connect it to your Wi-Fi or router first.")
        first = not load_config().get("phone")
        if first:
            save_config(phone=True)

        def work():
            if first:
                self.home.start(again=True)
            code = self.home.client().pair()
            link = f"http://{self.home.phone()['address']}/pair/{code}"
            return {"code": code, "link": link, "picture": segno.make(link, micro=False).svg_data_uri(light="#fff")}

        return self._server(message, work)

    def do_paired(self, message) -> object:
        client = self.client
        return self._server(message, lambda: client.paired(message["code"]))

    # -- alarms and timers -----------------------------------------------------------------------------

    def _alarms_changed(self) -> None:
        super()._alarms_changed()
        call = self.alarms.ringing
        self.push(alarms={**self.alarms.shown(clock24()), "shared": self.alarms_shared}, timers=[dict(timer) for timer in self.alarms.timers],
                  ringing=call and {**{key: call[key] for key in ("kind", "id", "label", "minute")}, "snooze": self.snooze_minutes(call)})

    def _alarm(self, work):
        """Change something about alarms or timers, and let everyone see it."""
        if not self.alarms:
            raise ValueError("The alarms didn't start. The details are in data\\client.log.")
        answer = work(self.alarms)
        self._follow_alarms()
        return answer

    def do_saveAlarm(self, message) -> dict:
        return self._alarm(lambda clock: clock.save(message["alarm"]))

    def do_removeAlarm(self, message) -> None:
        self._alarm(lambda clock: clock.remove(int(message["id"])))

    def do_startTimer(self, message) -> dict:
        return self._alarm(lambda clock: dict(clock.start_timer(message["seconds"], message.get("label"))))

    def do_pauseTimer(self, message) -> None:
        self._alarm(lambda clock: clock.pause_timer(int(message["id"])))

    def do_moreTimer(self, message) -> None:
        self._alarm(lambda clock: clock.more_timer(int(message["id"]), message["seconds"]))

    def do_removeTimer(self, message) -> None:
        self._alarm(lambda clock: clock.remove_timer(int(message["id"])))

    def do_stopRinging(self, _message) -> None:
        self._alarm(lambda _clock: self.stop_ringing())

    def do_snoozeRinging(self, message) -> None:
        self._alarm(lambda _clock: self.snooze_ringing(message.get("minutes")))

    def do_trySound(self, message) -> None:
        """A few seconds of an alarm sound, or a spoken line."""
        name = message["name"]
        if self._rung:
            raise ValueError("It's ringing for real right now.")
        if name in sounds.NAMES:
            sounds.play(classic.CONFIG_DIR / "sounds" / f"{name}.wav")
        elif name == "voice" and self.voice:
            self.voice.say(phrases.MORNING[1])
        else:
            raise ValueError("There is no voice on this PC yet, so it would ring with the chime.")

    # -- chat --------------------------------------------------------------------------------------

    def do_send(self, message) -> bool:
        text = str(message.get("text", "")).strip()
        sent = self.ask(text)
        if sent:
            self._last_message = text
        return sent

    def do_dictate(self, _message) -> None:
        self.dictate()

    def do_pickPhoto(self, _message) -> str:
        """A picture chosen on this PC, for the page to keep beside the message box."""
        self._check_eyes()
        name = filedialog.askopenfilename(parent=self.root, title=f"Ask {me()} about a photo", filetypes=PICTURES)
        photo = picture_url(Path(name), (1280, 1280)) if name else ""
        if name and not photo:
            raise ValueError("Could not read that picture. Try another one.")
        return photo

    def _check_eyes(self) -> None:
        if not self.eyes:
            raise ValueError("The model isn't here. Run Start again to download it.")

    def do_askPhoto(self, message) -> bool:
        self._check_eyes()
        client, picture = self.client, str(message["picture"])
        question = str(message.get("text", "")).strip() or language.say("What's in this picture?")
        if self.busy or not client:
            return False
        photo = io.BytesIO(base64.b64decode(picture.partition(",")[2], validate=True))
        self.busy, self._enough = True, False
        self.send_button.set_enabled(False)
        self.chat.add("you", question, picture=picture)
        self.chat.add("mate", typing=True)
        self.status.configure(text="Looking at your photo…", fg=ui.DIM)

        def work() -> str:
            try:
                return self._read_photo(photo, question)
            except DeskmateError as exc:
                self._results.put((lambda error: self.chat.fail(str(error)), exc))
                raise

        def done(answer: str) -> None:
            self.busy = False
            self.send_button.set_enabled(True)
            self.status.configure(text="online")
            if self._enough:
                return
            self.chat.append(answer)
            self.chat.finish()
            if self.client is client:
                self.speak(answer)

        self.run(work, done)
        return True

    def do_stopReply(self, _message) -> None:
        """Enough of this reply: no more of it is shown or said."""
        # shortcut: takes effect at the next word; end the request itself if it often thinks for long
        self._enough = self.busy
        self.hush()
        self.chat.finish()

    def do_copied(self, _message) -> None:
        self.help_with_copied()

    def do_focus(self, message) -> None:
        self.focus_session(max(1, min(240, int(message.get("minutes", 25)))))

    def do_lookNow(self, _message) -> None:
        self.look_now()

    def do_brief(self, _message) -> None:
        self.show_today_brief(force=True)

    def do_help(self, _message) -> None:
        self.show_help()

    def do_sayAgain(self, message) -> None:
        if not self.speak_var.get():
            raise ValueError("The voice is off. Switch it on to hear it.")
        self.speak(str(message["text"]))

    def do_voice(self, _message) -> None:
        if self.voice:
            self.toggle_voice()

    def do_forgetChat(self, _message) -> None:
        self.forget_chat()

    # -- talking out loud ------------------------------------------------------------------------------

    def do_warm(self, _message) -> None:
        self.warm()

    def do_talk(self, _message) -> None:
        if not self.talk or self.talk.hands:
            self.toggle_talk()

    def do_control(self, _message) -> None:
        self.toggle_control()
        if self.talk and self.talk.hands and self.pet:
            self.root.after(0, self.close_window)  # it goes on at the figure's feet, and the hands work in the other windows

    def do_talkStop(self, _message) -> None:
        if self.talk:
            self.talk.end()

    def do_talkMute(self, message) -> None:
        if self.talk:
            self.talk.mute(bool(message["on"]))

    def do_talkInterrupt(self, _message) -> None:
        if self.talk:
            self.talk.interrupt()

    def do_talkSend(self, _message) -> None:
        if self.talk:
            self.talk.ears.finish()

    # -- characters --------------------------------------------------------------------------------------

    def _show_characters(self) -> None:
        chosen = character.current().key
        self.push(characters=[{**one.shown(), "chosen": one.key == chosen, "voice": one.voice if one.voice == "own" else voice.here(one.voice),
                               "face": shown_picture(one.face, one.face.stat().st_mtime_ns, (360, 360)) if one.face else ""} for one in character.every()],
                  voices=voice.voices())

    def do_characters(self, _message) -> None:
        self._show_characters()

    def do_pickCharacter(self, message) -> None:
        character.pick(str(message["key"]))
        self.push(first=False)
        self.new_character()

    def do_pickFace(self, _message) -> dict | None:
        """A picture chosen on this PC: what it is called there, and how it looks."""
        name = filedialog.askopenfilename(parent=self.root, title="A picture of your character", filetypes=PICTURES)
        shown = picture_url(Path(name), (720, 720)) if name else ""
        if name and not shown:
            raise ValueError("I couldn't read that picture. Try another one.")
        return {"file": name, "shown": shown} if name else None

    def do_saveCharacter(self, message) -> object:
        """A new character or a change to one. A new picture takes a few seconds, because its background is cut away."""
        like = character.get(str(message["like"])) if message.get("like") else None
        saved = character.save(message["character"], str(message.get("key") or ""))
        source = Path(message["file"]) if message.get("file") else None
        if like and like.key != saved.key:
            for name in (character.VOICE, character.VIETNAMESE_VOICE, *(() if source else character.PICTURES)):
                if (like.folder / name).is_file():
                    shutil.copyfile(like.folder / name, saved.folder / name)
        if message.get("learned"):
            shutil.move(NEW_VOICE, saved.folder / character.VOICE)
            (saved.folder / character.VIETNAMESE_VOICE).unlink(missing_ok=True)
            if (vietnamese := NEW_VOICE.with_suffix(".vi.npy")).is_file():
                shutil.move(vietnamese, saved.folder / character.VIETNAMESE_VOICE)

        def work() -> str:
            try:
                if source:
                    cutout.dress(source, saved.folder, bool(message.get("cut")))
            except (ValueError, OSError) as exc:
                return str(exc)
            return ""

        def done(error: str) -> None:
            if error and not message.get("key"):
                character.remove(saved.key)  # it was only just made, and the form is still open
            self._answer(message.get("ask"), saved.key, error=error)
            if not error and saved.key == character.current().key:
                self.new_character(again=True)
            self._show_characters()

        self.run(work, done)
        return LATER

    def do_removeCharacter(self, message) -> None:
        key, before = str(message["key"]), character.current().key
        character.remove(key)
        if key == before:
            self.new_character()
        self._show_characters()

    def do_learnVoice(self, message) -> object:
        """A voice out of recordings. The page has read them already, and only what was learned is kept."""
        def work() -> str:
            try:
                self.voice.learn(str(message["sound"]), NEW_VOICE)
            except Exception as exc:  # noqa: BLE001 - the form says what went wrong
                return str(exc) or "That took too long. Try a shorter recording."
            return ""

        if not self.voice:
            raise ValueError("There is no voice on this PC yet. Run Start again to download it.")
        self.run(work, lambda error: self._answer(message.get("ask"), error=error))
        return LATER

    def do_tryVoice(self, message) -> None:
        """How a voice sounds, before the character is saved."""
        if not self.voice:
            raise ValueError("There is no voice on this PC yet. Run Start again to download it.")
        self.voice.hush()
        how = voice.Sound(str(message["voice"]), float(message["pitch"]), float(message["pace"]))
        if how.voice == "own":
            how = voice.learned(NEW_VOICE if message.get("learned") else character.get(str(message["key"])).folder / character.VOICE)
        self.voice.say(f"Hi! I'm {str(message.get('name') or 'your new character')[:24]}. How do I sound?", how=how)

    def new_character(self, again: bool = False) -> None:
        """`again`: the same one, changed. Its name is all over the page, so that starts anew."""
        super().new_character(again)
        self._new_picture()
        self._show_characters()
        self._ready = False
        self.view.reload()

    # -- pictures -------------------------------------------------------------------------------------

    def _list_pictures(self) -> None:
        self.push(pictures=[{"name": path.name, **picture_shape(path, path.stat().st_mtime_ns)} for path in pictures(classic.CONFIG_DIR / "pictures")])

    def do_pictures(self, _message) -> None:
        self._list_pictures()

    def do_addPictures(self, _message) -> int:
        chosen = filedialog.askopenfilenames(parent=self.root, title="Add pictures", filetypes=PICTURES)
        folder = classic.CONFIG_DIR / "pictures"
        for name in map(Path, chosen):
            target = folder / name.name
            for n in range(2, 1000):
                if not target.exists():
                    break
                target = folder / f"{name.stem} {n}{name.suffix}"
            shutil.copyfile(name, target)
        self._list_pictures()
        return len(chosen)

    def do_removePicture(self, message) -> None:
        path = next((path for path in pictures(classic.CONFIG_DIR / "pictures") if path.name == message["name"]), None)
        if not path:
            raise ValueError("That picture isn't here any more.")
        path.unlink()
        self._list_pictures()

    # -- settings ---------------------------------------------------------------------------------------

    def do_settings(self, _message) -> dict:
        config = load_config()
        values = {key: config.get(key, usual) for key, usual in SWITCHES.items()}
        values.update({key: config.get(key, usual) for key, (usual, _check) in CHOICES.items()})
        return {**values, "language": "vi" if language.vietnamese() else "en", "watch": self.watching, "quiet": str(values["quiet"]).split("-"),
                "autostart": autostart.enabled(), "speak": self.speak_var.get(),
                "has_voice": bool(self.voice), "through": bool(self.pet and self.pet.through),
                "exclude": config.get("exclude", []), "phone": {"on": bool(config.get("phone")), **self.home.phone()} if self.home else None,
                "shortcuts": [[what, SHORTCUTS[name][1]] for name, what in ui.SHORTCUT_HELP if name in SHORTCUTS]}

    def do_set(self, message) -> dict:
        """Save one setting and make it count at once."""
        key, value = message["key"], message["value"]
        if key == "autostart":
            autostart.set_enabled(bool(value))
        elif key == "speak":
            self.speak_var.set(bool(value))
            self._speak_changed()
        elif key == "phone":
            self.set_phone(bool(value))
        elif key == "through":
            if self.pet and self.pet.through != bool(value):
                self.toggle_through()
        elif key == "language":
            if value == "vi" and not voice.knows_vietnamese():
                raise ValueError("Vietnamese isn't on this PC yet. Run Start again to download it.")
            language.choose(str(value))
            self._new_language()
        elif key in SWITCHES:
            save_config(**{key: bool(value)})
        elif key in CHOICES:
            try:
                save_config(**{key: CHOICES[key][1](value)})
            except (ZeroDivisionError, TypeError):
                raise ValueError("That isn't one of the choices.") from None
        else:
            raise ValueError(f"there is no setting called {str(key)[:40]}")
        if key == "loud":
            self.watch_volume(bool(value))
        elif key == "loud_limit" and self.mic:
            self.mic.limit = load_config()["loud_limit"] / 100
        elif key == "volume":
            self._set_volume()
            self.speak_reaction("How's this?")
        elif key == "watch":
            self.watching = bool(value)
            if self.pet:
                self.pet.watching = self.watching
        elif key == "roam" and self.pet:
            self.pet.set_roaming(bool(value))
        elif key in ("alarm_wake", "snooze_minutes") and self.alarms:
            self._alarms_changed()
        elif key == "dance" and self.pet and not value:
            self.pet.set_music(False)
        elif key in ("talk_over", "talk_pause") and self.talk:
            self.talk.settle(load_config())
        return self.do_settings(message)

    def _new_language(self) -> None:
        """What was said in the other one is no example any more."""
        if self.talk:
            self.talk.end()
        self.hush()
        if self.eyes:
            self.eyes.recent = []
        self.remarks, self.her_lines = [], []
        self._show_characters()  # they have other voices now
        line = "From now on I speak English."
        if self.pet:
            self.pet.say(line)
        self.speak(line)

    def do_clearIgnored(self, message) -> dict:
        save_config(exclude=[])
        self.context.excluded = set()
        return self.do_settings(message)

    def do_mic(self, _message) -> int | None:
        """How loud the microphone is right now, in percent. Only the number; nothing is recorded."""
        return round(self.mic.level * 100) if self.mic else None

    def do_fonts(self, _message) -> list[str]:
        return sorted({name for name in font.families(self.root) if not name.startswith("@")}, key=str.lower)
