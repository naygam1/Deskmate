"""What the desktop window does: chat, reminders, memories, the voice and the figure on the desktop. window.py puts the pages on it.

Everything it remembers is in the data folder.
"""

from __future__ import annotations

import ctypes
import json
import queue
import random
import re
import sys
import threading
import time
import tkinter as tk
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox

from server import language
from server.character import DATA as CONFIG_DIR
from server.character import ROOT, current, me, pick

from . import desktop, phrases, remarks, sounds, today, ui
from .agent import Agent
from .alarms import Alarms, Waker, keep
from .api import Client, DeskmateError, LoginRequired
from .audio import Beats, LevelMeter, Microphone
from .cards import Cards
from .checkins import QUIET, CheckIns
from .context import Context
from .control import Control, Result
from .ears import Ears
from .hands import SITES, Hands, Reach, double_escape
from .home import Home
from .hotkeys import SHORTCUTS, Hotkeys
from .meant import Meant, word
from .mood import Mood
from .mouse import Mouse, Tag
from .pet import Companion
from .phrases import COMMON, HELLO_AGAIN, STILL_LOUD, TOO_LOUD
from .pointer import Win32
from .talk import BYE, HELLO, OFF, Talk
from .vision import Eyes, Silent, screenshot, wants_a_look, window_picture
from .voice import LocalVoice, Reply
from .watch import sensitive
from .windows import Windows

NOTIFY_EVERY_MS = 30_000
FRESH = 5 * 60  # seconds: a reminder that is no older is read out
CARDS = 3  # reminders with a card of their own
SLEEP_AFTER = 5 * 60
LOOK_EVERY_MS = 10_000
ODD = "Something went wrong. The details are in data\\client.log."
ELSEWHERE = f"That's one for control mode. Press {SHORTCUTS['control'][1]}, or the pointer in the box at my feet, and tell me there."

DIM, ALERT = ui.SECONDARY, ui.ALERT

_config: dict = {}  # as last read
_config_file = threading.Lock()  # the phone's side reads it on a thread of its own


def load_config() -> dict:
    global _config
    try:
        with _config_file:
            data = json.loads((CONFIG_DIR / "client.json").read_text(encoding="utf-8"))
        _config = data if isinstance(data, dict) else {}
    except FileNotFoundError:
        _config = {}
    except (OSError, ValueError):
        pass  # in use just now, or cut off: what it said before still counts
    return dict(_config)


def save_config(**changes) -> None:
    before = load_config()
    after = {**before, **changes}
    if after == before:
        return
    try:
        with _config_file:
            keep(CONFIG_DIR / "client.json", after)
    except OSError:
        pass  # remembering is a convenience only


class App:
    def __init__(self, root: tk.Tk, voice: LocalVoice | None = None, eyes: Eyes | None = None, control: Control | None = None,
                 ears=None, home: Home | None = None) -> None:
        self.root = root
        self.voice = voice
        self.eyes = eyes  # one model for the chat, the screen and the hands
        self.home = home  # the server on this PC
        self._ordering: list[str] = []  # what you wrote in control mode and the model hasn't made out yet
        self.control = control
        self.hands = self._hands() if eyes and control else None
        self.ears = ears  # starts listening; None without a speech model on this PC
        self.talk: Talk | None = None  # the conversation out loud, while there is one
        self._reply = Reply()  # the answer that is being written now
        self._watching_voice = False
        self.other_window: int | None = None  # last window that was not our own
        self.keys: Hotkeys | None = None
        self.meter: LevelMeter | None = None
        self.mic: Microphone | None = None
        self._told_off = float("-inf")  # when you were last told that you are too loud
        self.beats = Beats()
        self.context = Context(CONFIG_DIR / "usage.json")
        self.checkins = CheckIns()
        self.remarks: list[tuple[str, str]] = []  # (what you were doing, what was said about it), in memory only
        self._remarked = float("-inf")  # when, until you answer
        self.mood = Mood(load_config().get("mood"))
        self._dimmed: list | None = None  # brightness to put back
        self.agent: Agent | None = None
        self._status_failed = False  # the note at the bottom tells of something that went wrong
        self.watching = False  # screen comments are off until switched on
        self._watch_job: str | None = None
        self.client: Client | None = None
        self.busy = self._enough = False  # enough: the stop button ended the reply
        self.seen_notifications: set[int] = set()
        self._results: queue.Queue = queue.Queue()
        self._notify_job: str | None = None
        self._next_schedule_refresh = 0.0
        self.pet: Companion | None = None
        self._last_message = ""

        root.title(me())
        try:
            root.iconbitmap(default=str(CONFIG_DIR / "deskmate.ico"))  # not Tk's feather
        except tk.TclError:
            pass  # made the first time it starts
        self.speak_var = tk.BooleanVar(value=load_config().get("speak", True))
        self.speak_var.trace_add("write", lambda *_: (self._show_muted(), self._show_voice()))
        self._reminders, self._routines = [], []
        self._list_requests = {}
        self._calendar_errors = set()
        self.cards = Cards(root, self._card_corner, lambda: current().face)
        self._rung: dict | None = None  # what is ringing, as far as you can hear and see
        self._set_volume()
        self._build_window()
        self._start_alarms()
        self._pump()
        if home:
            root.after(100, self._connect)

    # -- plumbing ------------------------------------------------------------

    def run(self, work, done=None) -> None:
        """Run `work` off the UI thread; `done(result)` runs back on it."""
        def target():
            try:
                result = work()
            except DeskmateError as exc:
                self._results.put((self._failed, exc))
            except Exception:  # noqa: BLE001 - or whoever waits for the answer waits for ever
                traceback.print_exc()
                self._results.put((self._failed, DeskmateError(ODD)))
            else:
                if done:
                    self._results.put((done, result))

        threading.Thread(target=target, daemon=True).start()

    def _pump(self) -> None:
        try:
            while True:
                callback, value = self._results.get_nowait()
                try:
                    callback(value)
                except Exception:  # noqa: BLE001 - one odd answer must not end all the others
                    traceback.print_exc()
        except queue.Empty:
            pass
        self.root.after(40, self._pump)

    def _failed(self, exc: DeskmateError) -> None:
        self.chat.stop_typing()
        self.busy = False
        self.send_button.set_enabled(True)
        if isinstance(exc, LoginRequired):
            self._connect()  # the server has forgotten this window
            return
        if self.talk:
            self.talk.note = str(exc)
        self._status_failed = True
        self.status.configure(text=str(exc), fg=ALERT)
        if self.pet:
            self.pet.say(str(exc), "error")

    # -- the server on this PC ----------------------------------------------------------------

    def _connect(self) -> None:
        """Start the server, and sign in as soon as it answers."""
        def work():
            try:
                return self.home.client()
            except (DeskmateError, OSError) as exc:
                traceback.print_exc()
                return exc

        def done(found):
            if isinstance(found, Client):
                self._signed_in(found)
            else:
                self.push(starting=f"The part that answers didn't start: {found}. Trying again\u2026")
                self.root.after(5000, self._connect)

        self.run(work, done)

    def _signed_in(self, client: Client) -> None:
        first, self.client = not self.client, client
        if first:
            self.show_main()
            self.show_pet()

    def set_phone(self, on: bool) -> None:
        """Let the phone app in from the home network, or nobody but this window."""
        save_config(phone=on)
        self.run(lambda: self.home.start(again=True))

    # -- main window ------------------------------------------------------------

    # -- helpful extras ------------------------------------------------------------

    def _say_again(self, text: str) -> None:
        if self.speak_var.get():
            self.speak(text)
        else:
            self.status.configure(text="The voice is off. Switch it on to hear it.", fg=DIM)

    def show_help(self) -> None:
        self.show_window()
        self.show_page("chat")
        self.chat.add("mate", today.HELP_VIETNAMESE if language.vietnamese() else today.HELP)

    def help_with_copied(self) -> None:
        """Explain the text copied last. Only when asked: copied text can be private."""
        if self.busy or not self.client:
            return
        try:
            copied = self.root.clipboard_get().strip()
        except tk.TclError:
            copied = ""
        if not copied:
            self.status.configure(text="Copy some text first (Ctrl+C), then press Copied text.", fg=ALERT)
            return
        self.show_window()
        self.show_page("chat")
        preview = copied if len(copied) <= 160 else copied[:157].rstrip() + "…"
        message = ("(I copied this text. Explain it simply, and if it's long, sum it up in a few lines.)"
                   "\n\n" + copied[:3500])
        self._converse(message, "", shown=f"{language.say('Help me with what I copied:')}\n“{preview}”")

    def focus_session(self, minutes: int = 25) -> None:
        """A focus timer: a nudge to rest when it ends (a normal reminder)."""
        client = self.client
        if not client:
            return

        def done(_result) -> None:
            line = f"Focus time. I'll tell you when {minutes} minutes are up."
            self.chat.add("mate", line, label=f"{me()} · focus")
            if self.pet:
                self.pet.say(line, "focus")
            self.speak(line)
            self.refresh_lists()

        self.run(lambda: client.add_reminder(
            language.say("Focus time's up! Stand up, stretch, and rest your eyes for 5 minutes."), minutes), done)

    def quick_ask(self) -> None:
        """Ctrl+Alt+A: ask something from anywhere."""
        if self.pet and not self.pet.user_hidden and self.client:
            self.pet.toggle_type(True)
            self.warm()
            return
        self.show_window()
        if self.client:
            self.show_page("chat")
        self.root.focus_force()
        self.entry.focus_set()

    def show_today_brief(self, force: bool = False) -> None:
        """A hello with today's list: once a day by itself, or whenever asked."""
        client, stamp = self.client, time.strftime("%Y-%m-%d")
        config = load_config()
        if not client or not force and (self.talk or not config.get("morning", True) or config.get("brief_day") == stamp
                                        or time.localtime().tm_hour < 5):  # past midnight it is time for bed
            return

        def work():
            try:
                plans = client.routines()
            except LoginRequired:
                raise
            except DeskmateError:
                plans = []
            return client.reminders(), plans

        def done(result) -> None:
            if client is not self.client:
                return
            self._reminders, self._routines = result
            self._schedule_changed()
            if not force:
                save_config(brief_day=stamp)
            line = today.brief(today.todays(*result))
            self.chat.add("mate", line, label=f"{me()} · today")
            if self.pet:
                self.pet.say(line, "today")
            self.speak(line)

        self.run(work, done)

    # -- desktop companion -------------------------------------------------

    def show_pet(self) -> None:
        """Put the character on the desktop and tuck the full window away."""
        if not self.pet:
            self.pet = Companion(self.root, current(), self._typed, self._pet_menu, on_speak=self.speak_reaction, roam=load_config().get("roam", True),
                                 position=load_config().get("pos"), on_moved=lambda x, y: save_config(pos=[x, y]))
            self.pet.on_mood = self.mood.feel
            self.pet.on_talk, self.pet.on_mute = self.toggle_talk, self.toggle_mic
            self.pet.on_control, self.pet.box.control = self.toggle_control, bool(self.hands and self.ears)
            self._show_muted()
            self.watching = bool(load_config().get("watch", False))
            self._look()
            self._start_agent()
            if self.keys:  # only the real app opens the microphone
                self.watch_volume(load_config().get("loud", True))
            hello = random.choice(HELLO_AGAIN)
            self.pet.say(hello, "startup")
            self.speak(hello)
        self._step_aside()

    def new_character(self, again: bool = False) -> None:
        """Another one was picked: another picture, name and voice, and a talk from the beginning. `again`: the same one, changed."""
        if self.talk:
            self.talk.end()
        self.hush()
        if self.eyes:
            self.eyes.recent = []
        self.root.title(me())
        self.cards.redress()
        if self.pet:
            self.pet.change(current())
        if again:
            return
        self.remarks, self.her_lines, self.mood = [], [], Mood()
        self.chat.clear()
        if self.client:
            self.run(self.client.forget_chat)
        hello = f"Hi! I'm {me()}."
        if self.pet:
            self.pet.say(hello, "startup")
        self.speak(hello)

    def _pet_menu(self) -> list:
        """What a right click on the figure offers. Everything else is in the window."""
        app = desktop.window_info(self.other_window)[0] if self.other_window else ""
        ignored = app.lower() in self.context.excluded
        return [
            ("Hang up" if self.talk and not self.talk.hands else f"Talk to {me()}", self.toggle_talk, "mic", SHORTCUTS["talk"][1]),
            *([("Leave control mode" if self.talk and self.talk.hands else "Control my PC", self.toggle_control, "pointer", SHORTCUTS["control"][1])]
              if self.hands and self.ears else []),
            ("Open the window", self.show_window, "window"),
            None,
            ("What's on today?", lambda: self.show_today_brief(force=True), "calendar"),
            ("Explain what I copied", self.help_with_copied, "paste"),
            *([("Look at my screen", self.look_now, "screen")] if self.eyes else []),
            ("Focus for 25 minutes", self.focus_session, "focus"),
            None,
            ("Turn the voice off" if self.speak_var.get() else "Turn the voice on", self.toggle_voice,
             "mute" if self.speak_var.get() else "voice"),
            *([(f"Watch {app.title()} again" if ignored else f"Ignore {app.title()}", self.toggle_exclude, "block")] if app else []),
            ("Hide for now", self.toggle_hidden, "hide", SHORTCUTS["hide"][1]),
            None,
            ("Settings", self.open_settings, "settings"),
            ("Close Deskmate", self.ask_quit, "power")]

    def forget_chat(self) -> None:
        client = self.client
        if client:
            def done(_result):
                if self.pet:
                    self.pet.say("Okay, clean slate.", "forgot")
                self.chat.clear()

            self.run(client.forget_chat, done)

    # -- shortcuts, click-through, music ---------------------------------------

    def start_desktop_extras(self) -> None:
        """Global shortcuts and the loudness meter; only the real app starts these."""
        threading.Thread(target=sounds.make_all, args=(CONFIG_DIR / "sounds",), daemon=True).start()
        self.keys = Hotkeys()
        self.meter = LevelMeter()
        self._poll_keys()
        self._listen_beat()

    def _poll_keys(self) -> None:
        self.root.after(150, self._poll_keys)  # first, so that nothing below can end it
        if _called_again():
            self.show_window()
        while self.keys and not self.keys.pressed.empty():
            name = self.keys.pressed.get()
            {"hide": self.toggle_hidden, "mute": self.toggle_mute,
             "through": self.toggle_through, "ask": self.quick_ask, "talk": self.toggle_talk, "control": self.toggle_control,
             "mic": self.toggle_mic}[name]()
        if self.mic and self.mic.loud.is_set():
            self.mic.loud.clear()
            self.too_loud()

    def watch_volume(self, on: bool) -> None:
        """Start or stop watching how loud the microphone is."""
        if self.mic:
            self.mic.stopped.set()
            self.mic = None
        if on:
            self.mic = Microphone(load_config().get("loud_limit", 40) / 100,
                                  ignore=lambda: bool(self.talk) or self.busy or self.aloud)
            self.mic.start()

    def too_loud(self) -> None:
        if self.pet and not self.busy and not self._rung:  # that noise is the alarm, not you
            now = time.monotonic()
            line = random.choice(STILL_LOUD if now - self._told_off < 120 else TOO_LOUD)
            self._told_off = now
            self.pet.say(line, "too loud")
            self.speak_reaction(line)

    def _listen_beat(self) -> None:
        pet = self.pet if self.pet and self.pet.state == "dance" else None
        self.root.after(33 if pet else 400, self._listen_beat)
        if pet and self.meter and self.beats.feed(self.meter.level()):
            pet.beat()

    def toggle_hidden(self) -> None:
        if self.pet:
            self.pet.toggle_hidden()

    def toggle_mute(self) -> None:
        if self.voice:
            self.toggle_voice()

    def toggle_through(self) -> None:
        if not self.pet:
            return
        on = not self.pet.through
        # without the shortcut there would be no way to click the figure again
        if on and not (self.keys and "through" in self.keys.registered):
            self.pet.say("That shortcut is taken, so I stay clickable.", "click-through")
            return
        if self.pet.set_click_through(on):
            self.pet.say(f"Click-through {'on. ' + SHORTCUTS['through'][1] + ' brings me back.' if on else 'off.'}",
                         "click-through")

    def _prepare_voice(self) -> None:
        """While you are away, make common lines so they play instantly later."""
        if not (self.voice and self.speak_var.get()) or self.voice.busy:
            return
        if desktop.idle_seconds() < 120 or desktop.fullscreen_busy():
            return
        todo = self.voice.missing([*COMMON, *HELLO, *BYE])
        if todo:
            self.voice.prepare(todo[0])

    def _keep_lines(self, chat):
        """What the character says by itself (comments, check-ins, reminders) goes to the server with
        your next message, so that it remembers saying it."""
        add = chat.add

        def noted(who, body="", *args, typing=False, when=None, **kw):
            if who != "you" and body and not typing and when is None:
                body = language.say(body)
                self.her_lines = [*getattr(self, "her_lines", []), body][-8:]
            return add(who, body, *args, typing=typing, when=when, **kw)

        chat.add = noted
        return chat

    def _sense(self) -> None:
        """Update what is going on, and maybe check in."""
        if not (self.pet and self.client) or self._rung:
            return
        config = load_config()
        self.context.excluded = set(config.get("exclude", []))
        app, title = desktop.front_window()
        self.context.update(app, title, desktop.idle_seconds(), desktop.fullscreen_busy())
        if self.talk:
            return  # no remarks while you talk
        self.checkins.level = config.get("checkins", "normal")
        self.checkins.break_minutes = config.get("break_minutes", 60)
        self.checkins.bedtime = config.get("bedtime", "23:00")
        self.checkins.quiet = config.get("quiet", QUIET)
        speaking = self.voice is not None and self.voice.busy
        if self.busy or speaking or self.talk or self.pet.text or self.pet.user_hidden or self.pet._typing():
            return
        self._dim_when_away(config)
        before = self.checkins._ignored
        topic = self.checkins.consider(self.context)
        if self.checkins._ignored > before > 0:
            self.mood.feel("ignored")  # told to rest before, and no answer
        save_config(mood=self.mood.saved())
        if topic:
            self._remark(topic, config)

    def _remark(self, topic: str, config: dict) -> None:
        """Say something about what you are doing: in its own words when the model is there."""
        client, eyes = self.client, self.eyes
        line = self.checkins.line(topic, self.context.site)
        story = self.context.story() if config.get("context", True) else ""
        window = desktop.front_handle()
        app, title = desktop.window_info(window) if window else ("", "")
        looks = (self.watching and bool(window) and not sensitive(app, title)
                 and app.lower() not in self.context.excluded)

        def say(said: str) -> None:
            said = language.say(said)
            if (not said or client is not self.client or self.busy or self.talk or not self.pet or self.pet.text
                    or self.pet.user_hidden or desktop.fullscreen_busy()):
                return
            self.remarks = [*self.remarks, (story or "(no idea what they are doing)", said)][-8:]
            self._remarked = time.monotonic()
            self.chat.add("mate", said, **({"label": f"{me()} \u00b7 looked at your screen"} if looks and eyes else {}))
            self.pet.notice()
            self.pet.say(said)
            self.speak(said)

        if not eyes and looks and story:
            self.ask("(Glance at what I'm doing and say one short thing about it.)", screen=story)
            return
        if not eyes or not (story or looks or topic in remarks.MOMENTS):
            say(line)
            return
        past, mood = self.remarks, self.mood.describe()

        def work() -> str:
            known = None
            try:
                if random.random() < 0.2:  # now and then, something only a friend would know
                    known = [str(item["content"])[:120] for item in client.memories()][-8:]
            except (DeskmateError, KeyError, TypeError):
                pass
            try:
                return remarks.think(eyes, story, topic, past, mood, known,
                                     screenshot(window) if looks else None) or (line if topic in remarks.MOMENTS else "")
            except (RuntimeError, OSError):
                return line

        self.run(work, say)

    def _start_agent(self) -> None:
        """The server asks this window for what only it has: the model, the voice, and for your phone the screen and the mouse."""
        if self.agent or not (self.control and self.client and self.home):
            return

        def describe():
            if not load_config().get("context", True):
                return {}
            return {"kind": self.context.kind, "app": self.context.app.rsplit(".", 1)[0],
                    "music": self.context.music}

        self.agent = Agent(self.client.base_url, self.home.token, self.control, describe, self.eyes, self.voice)
        self.agent.allow_orders = lambda: bool(load_config().get("remote", True))
        if self.agent:
            def shown(text, said):
                self._results.put((lambda _v: (self.chat.add("you", text, label="From your phone"),
                                               self.chat.add("mate", said)), None))
            self.agent.on_done = shown

            def capture(width: int, quality: int):
                if not load_config().get("phone_screen", True):
                    return None
                from .vision import screenshot
                return screenshot(None, width, quality)
            self.agent.screen = capture
            last = [0.0]

            def viewed() -> None:  # a visible sign on the PC while the phone is watching
                if time.time() - last[0] > 90 and self.pet:
                    last[0] = time.time()
                    self._results.put((lambda _v: self.pet and self.pet.say(
                        "Your phone is looking at the screen right now.", "phone"), None))
            self.agent.on_viewed = viewed

            from . import pointer
            if pointer.available():
                self.agent.pointer = pointer.Pointer()
                self.agent.allow_input = lambda: bool(load_config().get("phone_control", True))
                touched = [0.0]

                def touching() -> None:  # tell whoever is at the PC that the phone has the mouse
                    if time.time() - touched[0] > 90 and self.pet:
                        touched[0] = time.time()
                        self._results.put((lambda _v: self.pet and self.pet.say(
                            "Your phone is moving the mouse right now.", "phone"), None))
                self.agent.on_touched = touching

    def _dim_when_away(self, config: dict) -> None:
        """Lower screen brightness while you are away; put it back when you return."""
        if not config.get("dim", False):
            return
        if self.context.away and self._dimmed is None and not self.context.busy:
            levels = desktop.brightness()
            if any(level is not None for level in levels):
                self._dimmed = levels
                desktop.set_brightness([10 if level is not None else None for level in levels])
        elif not self.context.away and self._dimmed is not None:
            desktop.set_brightness(self._dimmed)
            self._dimmed = None

    def toggle_exclude(self) -> None:
        window = self.other_window
        app = desktop.window_info(window)[0].lower() if window else ""
        if not (app and self.pet):
            return
        excluded = set(load_config().get("exclude", []))
        excluded ^= {app}
        save_config(exclude=sorted(excluded))
        self.context.excluded = excluded
        self.pet.say(f"I'll ignore {app}." if app in excluded else f"Watching {app} again.",
                     "privacy")

    def _look(self) -> None:
        """Every few seconds, if allowed, see what is in front."""
        if self._watch_job:
            self.root.after_cancel(self._watch_job)
        self._watch_job = self.root.after(LOOK_EVERY_MS, self._look)
        self._prepare_voice()
        if self.pet:
            idle = desktop.idle_seconds()
            self.pet.asleep = idle > SLEEP_AFTER and not self.pet.music
            self.pet.watching = self.watching
            self.pet.sulking = self.mood.sulking
        self.other_window = desktop.front_handle() or self.other_window
        self._sense()

    def look_now(self) -> None:
        self.look_then_ask("(Look at my screen and tell me what you see.)")

    def look_then_ask(self, message: str) -> bool:
        """Look at the screen, then answer `message` about it."""
        if self.busy or not (self.client and self.eyes):
            return False
        window = desktop.front_handle() or self.other_window
        if window:
            app, title = desktop.window_info(window)
            if sensitive(app, title) or app.lower() in self.context.excluded:
                if self.pet:
                    self.pet.say("That looks private, so I'm not looking.", "screen")
                return True
        self.busy, self._enough = True, False
        self.send_button.set_enabled(False)
        if self.pet:
            self.pet.say("", "looking", stay=True)
        client, eyes = self.client, self.eyes

        def work():
            try:
                return eyes.reply(screenshot(window), message), ""
            except (RuntimeError, OSError) as exc:
                return "", str(exc)

        def done(result):
            self.busy = False
            self.send_button.set_enabled(True)
            said, error = result
            if client is not self.client or self._enough:
                return
            if error:
                if self.talk:
                    self.talk.note = f"Couldn't see it: {error[:120]}"
                if self.pet:
                    self.pet.say(f"Couldn't see it: {error[:120]}", "screen")
                return
            self.chat.add("mate", said, label=f"{me()} \u00b7 looked at your screen")
            if self.pet:
                self.pet.say(said)
            self.speak(said)

        self.run(work, done)
        return True

    def open_settings(self) -> None:
        self.show_window()
        self.show_page("settings")

    def close_window(self) -> None:
        """Closing only hides the window while the figure is on the desktop, or something is going to ring."""
        if self.pet or self.alarms and self.alarms.next_ring():
            self.root.withdraw()
        else:
            self.quit()

    def show_main(self) -> None:
        first = not (CONFIG_DIR / "character.txt").is_file()
        if first:
            pick(current().key)  # it asks once
        self.push(starting="", first=first)
        self.status.configure(text="online", fg=DIM)
        self.refresh_lists()
        if not self.chat.bubbles:  # pick up where you left off
            self.run(self.client.history, self._show_history)
        self.poll_notifications()
        self.root.after(6000, self.show_today_brief)  # once a day, after the hello

    def _show_muted(self) -> None:
        """The figure wears a muted sign while its voice is switched off."""
        if self.pet:
            self.pet.muted = bool(self.voice) and not self.speak_var.get()

    def _speak_changed(self) -> None:
        save_config(speak=self.speak_var.get())
        if not self.speak_var.get():
            self.hush()

    def _set_volume(self) -> None:
        """An alarm is always at full strength, or a soft voice would let you sleep on."""
        if self.voice:
            self.voice.volume = 100 if self._rung else load_config().get("volume", 60)

    def toggle_voice(self) -> None:
        self.speak_var.set(not self.speak_var.get())
        self._speak_changed()
        if self.pet:
            on = self.speak_var.get()
            self.pet.say("Okay, I'll talk." if on else "Okay, quiet now.", "voice")
            if on:
                self.speak("Okay, I'll talk.")

    @property
    def aloud(self) -> bool:
        """Something is being said, or about to be."""
        return bool(self.voice and self.voice.busy)

    def hush(self) -> None:
        if self.voice:
            self.voice.hush()

    def speak(self, text: str, reply: Reply | None = None) -> None:
        """Say `text` aloud if speech is switched on. It may be a sentence of a `reply` that is still being written."""
        voice, text = self.voice, language.say(text)
        if not text or not self.client or self.talk and self.talk.holds(text, reply):
            return
        if not self.speak_var.get() or not voice or reply and reply.turn != voice.turn:  # hushed since that reply began
            return
        voice.on_play = self._on_play
        voice.say(text, more=bool(reply and reply.begun))
        if reply:
            reply.begun, reply.turn = True, voice.turn
        if not self._watching_voice:
            self._watch_voice()

    def _on_play(self, line: str, clip: Path) -> None:
        """On the voice's own thread, as each sentence starts."""
        self._spoke = time.monotonic()
        if talk := self.talk:
            talk.ears.heard.put(("line", (line, clip, time.monotonic())))

    def _say_along(self, chunk: str = "", whole: bool = False) -> None:
        """Speak the reply while it is still being written."""
        for line in self._reply.add(chunk, whole):
            self.speak(line, self._reply)

    def _watch_voice(self) -> None:
        """Keep the words on screen until they are said, and say so if speech fails."""
        voice, pet, self._watching_voice = self.voice, self.pet, False
        if not voice:
            return
        if voice.error:
            if self.talk:
                self.talk.note = "My voice broke, so please read along."
            if pet:
                pet.say(f"My voice broke: {voice.error[:120]}", "voice")
            voice.error, self._spoke = None, float("-inf")
        if voice.busy:
            self._watching_voice = True
            if pet:
                pet.talking = True
                if pet.text:
                    pet.hold()
            self.root.after(500, self._watch_voice)
        elif pet:
            pet.talking = False
            if pet.text:
                pet.finished()

    def speak_reaction(self, line: str) -> None:
        """Handling remarks never queue up behind, or in front of, real replies."""
        if not (self.aloud or self.talk):
            self.speak(line)

    # -- talking out loud ---------------------------------------------------------

    def toggle_control(self, order: str = "") -> None:
        """Control mode on or off: what you say or write then is done on this PC, by the model on this PC. `order` is the first."""
        if not (self.hands and self.ears):
            self._acted("I can't do that here. The model for it isn't on this PC.", False)
            return
        if self.pet and self.pet.user_hidden:
            self.toggle_hidden()  # the bar is at the figure's feet
        if not (order and self.talk and self.talk.hands):
            self.toggle_talk(True)
        if order and self.talk:
            self.command(order)

    def toggle_talk(self, pc: bool = False) -> None:
        """Start a conversation out loud, or hang up. `pc`: control mode. One turns into the other."""
        if self.talk and bool(self.talk.hands) == pc:
            self.talk.end()
        elif not self.client:
            self.show_window()  # it is still starting, and says so
        elif not self.ears:
            self.show_window()
            self.root.after(180, self.dictate)
        else:
            if self.talk:
                self.talk.turn(pc)
            else:
                self.speak_var.set(True)  # answers come aloud, whatever the switch says; hung_up() puts it back
                if self.voice:
                    self.voice.wake()
                Talk(self, load_config(), pc)

            if pc:  # what takes long the first time: the model, and the way into your windows
                threading.Thread(target=self.hands.warm, daemon=True).start()
            else:
                self.warm()

    def warm(self) -> None:
        """A question is coming, and the model takes some seconds to load."""
        def work() -> None:
            try:
                self.eyes.wake()
            except RuntimeError:
                pass  # the question itself will say so

        if self.eyes:
            threading.Thread(target=work, daemon=True).start()

    def toggle_mic(self) -> None:
        """The microphone off, until you press it again. What the hands are at goes on."""
        if self.talk:
            self.talk.mute(not self.talk.muted)

    def hung_up(self) -> None:
        self.speak_var.set(load_config().get("speak", True))
        self.push(talk=None, talkLevel=0, control="")

    def ask_quit(self) -> None:
        """An alarm needs this program, so the menu does not drop it without a word."""
        if self.pet and self.alarms and self.alarms.next_ring():
            self.pet.say("I still have something to ring for. Close me and it stays silent.", "alarm", on_click=self.quit, button="Close anyway")
        else:
            self.quit()

    def quit(self) -> None:
        if self.talk:
            ears = self.talk.ears
            self.talk.end()
            ears.close(1.0)  # let go of the microphone properly
        sounds.stop()
        self.watch_volume(False)
        if self.agent:
            self.agent.close()
        if self._dimmed is not None:
            desktop.set_brightness(self._dimmed)
        self.context.save()
        if self.keys:
            self.keys.close()
        if self.hands:
            self.hands.stop()
            self.hands.reach.close()
        for part in (self.eyes, self.voice, self.home):
            if part:
                part.close()
        self.root.destroy()

    # -- chat --------------------------------------------------------------

    def dictate(self) -> None:
        """Windows voice typing writes to the composer, where the user can review and send."""
        import ctypes
        self.show_page("chat")
        self.entry.focus_set()
        self.status.configure(text="Speak, then press Send. Win + H toggles the microphone.", fg=DIM)

        def start() -> None:
            for key, flags in ((0x5B, 0), (0x48, 0), (0x48, 2), (0x5B, 2)):
                ctypes.windll.user32.keybd_event(key, 0, flags, 0)
        self.root.after(200, start)  # the message box needs a moment to take the keyboard

    def _ask_photo(self, photo, question: str) -> None:
        """`photo` is a file name, or an open picture file."""
        self.busy = True
        self.send_button.set_enabled(False)
        self.status.configure(text="Looking at your photo…", fg=DIM)
        client = self.client
        def work():
            return self._read_photo(photo, question)

        def done(answer):
            self.busy = False
            self.send_button.set_enabled(True)
            if self.client is client:
                self.status.configure(text="Connected", fg=DIM)
                self.chat.add("you", question, label="You \u00b7 photo")
                self.chat.add("mate", answer)
                self.speak(answer)
        self.run(work, done)

    def _read_photo(self, photo, question: str) -> str:
        """The answer about a picture. Slow: never on the window's thread."""
        import io
        from PIL import Image, ImageOps
        try:
            with Image.open(photo) as image:
                image.thumbnail((1280, 1280))
                output = io.BytesIO()
                ImageOps.exif_transpose(image).convert("RGB").save(output, "JPEG", quality=85)
            return self.eyes.reply(output.getvalue(), question, photo=True)
        except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
            raise DeskmateError("I couldn't read that picture. Try another one.") from exc

    def send(self) -> None:
        message = self.entry.get().strip()
        if self.ask(message):
            self._last_message = message
            self.entry.delete(0, "end")

    def _show_history(self, messages) -> None:
        if self.chat.bubbles:
            return  # a new chat started meanwhile
        for message in messages[-20:]:
            mine, content = message.get("role") == "user", str(message.get("content", "")).strip()
            if content and not (mine and content.startswith("(")):  # "(...)" is what the app asked by itself
                self.chat.add("you" if mine else "mate", content, when="")

    def _typed(self, message: str) -> bool:
        """What you wrote in the box at the figure's feet: an order in control mode, else a message."""
        return self.command(message) if self.talk and self.talk.hands else self.ask(message)

    def ask(self, message: str, screen: str = "", english: str = "") -> bool:
        """Send a message. False if it was not accepted. `english`: what a wish in Vietnamese is in English. The chat shows it by then."""
        if not screen and self._about_time(message, english, there=bool(english)):
            return True
        if not screen and self.hands and self.hands.working and word(message, asked=False, working=True, stopped=False) == "stop":
            self.told(message, self.hands.told("stop"))  # wherever you write it
            return True
        if not message or self.busy or not self.client:
            return False
        if not (screen or english) and self.eyes and language.wish(message):
            self._in_english(message)
            return True
        if (not screen and self.control and not message.startswith("(")
                and load_config().get("control", True)):
            self._do(message, english)
            return True
        return self._converse(message, screen, english=english)

    def _in_english(self, message: str) -> None:
        """What works without the model knows its orders in English only, so the model puts a wish into English first."""
        client = self.client
        self.busy, self._enough = True, False
        self.send_button.set_enabled(False)
        self.chat.add("you", message)
        if self.pet:
            self.pet.thinking()

        def work() -> str:
            try:
                return language.english(self._model, message)
            except RuntimeError:  # then it is only talk
                return message

        def done(english: str) -> None:
            self.busy = False
            self.send_button.set_enabled(True)
            if client is self.client and not self._enough:
                self.ask(message, english=english)
            elif self.pet:
                self.pet.hide_bubble()

        self.run(work, done)

    def meaning(self, heard: str, said: str = "", unsure: bool = False) -> Meant:
        """What you mean with a sentence in control mode (client/meant.py), "lost" when the model fails. Not on the window's thread."""
        try:
            if not language.vietnamese():
                return self.hands.meaning(heard, said, unsure)
            english = language.english(self._model, heard)
            short = self.control.knows(english) or self.hands.knows(english)
            found = Meant("chat") if short else self.hands.meaning(english, said)
            found.english, found.heard = english, ""
            return found
        except Exception:  # noqa: BLE001 - whatever it was, you have to hear of it
            traceback.print_exc()
            return Meant("lost")

    def command(self, message: str, found: Meant | None = None) -> bool:
        """Control mode: something to do on this PC. `found` is what the model made of it when you said it; what you wrote is
        an order in any case. The server hears nothing of it."""
        control, hands, english = self.control, self.hands, found and found.english or message
        if self._about_time(message, english):  # the clock on this PC
            return True
        if (hands.working or self._ordering) and word(message, asked=False, working=True, stopped=False) == "stop":
            self.told(message, hands.told("stop"))
            return True
        self._ordering.append(message)
        stops = hands.stops

        def known(found: Meant) -> None:
            self._ordering.remove(message)
            if hands.stops == stops and self.talk and self.talk.hands:
                self.command(message, found)

        if not found and language.vietnamese() and not word(message, asked=hands.waiting or control.asking, working=hands.working, stopped=bool(hands.left)):
            self.run(lambda: self.meaning(message), known)
            return True

        def work():
            try:
                return order()
            finally:
                self._ordering.remove(message)

        def order():
            want = found
            looks_up = want and want.app.lower() in SITES and re.match(r"\W*(?:(?:can|could) you |please )*(?:find|search|look)\b", english, re.I)
            if not (looks_up or want and (want.same or want.long or want.app.startswith("https://"))):  # else it isn't about files or an app of that name
                short = hands.knows(english) or word(english, asked=hands.waiting, working=hands.working, stopped=bool(hands.left))
                said = short and hands.handle(english) or control.handle(english)
                if said and not getattr(said, "missed", False):
                    # in control mode he has just asked for it himself, so nobody asks him back
                    return control.confirmed() if getattr(said, "confirm", None) and not said.final else said
            if not want or want.kind != "do":
                want = self.meaning(message)
                if want.kind != "do":
                    if said := hands.handle(want.english or english):  # a fixed phrase, which names its app
                        return said
                    want = Meant("do", want.english or english)
                if hands.stops != stops:
                    return OFF
                if hands.change(want.task, want.app, want.same, want.long):
                    return "Okay."
            return hands.go_on(want.task, want.long) if want.same else hands.begin(want.task, want.app, want.long)

        def done(result):
            if not (self.talk and self.talk.hands):  # you left control mode meanwhile
                hands.stop(OFF)
            if isinstance(result, str):
                self.told(message, result)
            else:
                self._pc.append(f"\u201c{message}\u201d")
                self._acted(result.say, result.confirm is not None, True)

        self.run(work, done)
        return True

    def _do(self, message: str, english: str = "") -> None:
        """Try it as a short order; otherwise just talk."""
        client, control, hands = self.client, self.control, self.hands if self.ears else None
        self.busy = True
        self.send_button.set_enabled(False)

        def done(result):
            self.busy = False
            self.send_button.set_enabled(True)
            if client is not self.client:
                return
            if result is None:
                self._converse(message, "", english=english)
                return
            if not english:
                self.chat.add("you", message)
            self._acted(result.say, result.confirm is not None)

        order = english or message
        self.run(lambda: Result(ELSEWHERE) if hands and hands.wants(order) else control.handle(order), done)

    def told(self, heard: str, said: str) -> None:
        """The hands were told something, and this is the answer to it."""
        self._pc.append(f"\u201c{heard}\u201d")
        self._watch_hands(double_escape())
        self._acted(said, False, True)

    def _model(self, rules: str, text: str, shape: str = "", think: int = 0, picture: bytes | None = None) -> str:
        """The model on this PC, for a decision. `shape`: the only answers it may give, as a grammar. `think`: so many tokens it may think first. `picture`: of the window."""
        try:
            return self.eyes.complete(rules, [{"role": "user", "content": text}], jpeg=picture, temperature=0.0, max_tokens=think + 120 if think else 400, thinking_budget_tokens=think, patience=20 + think / 10,
                                      chat_template_kwargs={"enable_thinking": think > 0}, **({"grammar": shape} if shape else {}))
        except Silent:
            return ""

    def _hands(self) -> Hands:
        """The hands in your open apps (client/hands.py). They work on their own thread; what they say comes through here."""
        self._pc: list[str] = []  # what you wanted in control mode and what was done, until that is over

        def later(call):
            return lambda text=None: self._results.put((call, text))

        def ask(said: str) -> None:
            self._pc.append(said)
            if self.pet:
                self.pet.say(said, "check", stay=True, on_click=lambda: self.hands.answer(True), button="Yes, do it")
            self.speak(said)

        system, self._tag, chess = self.control.system, Tag(self.root), next((ROOT / "engine" / "chess").glob("*.exe"), None)
        return Hands(
            self._model,
            system, Reach(), Win32().keys, self.control._match_app, note=later(self._pc.append),
            say=later(lambda said: self._acted(said, False, True)), question=later(ask), over=later(lambda _: self._pc_over()),
            current=lambda: desktop.front_handle() or self.other_window, idle=desktop.idle_seconds,
            mouse=Mouse(Win32()), drive=lambda: load_config().get("drive", True), front=desktop.front_handle,
            see=window_picture, engine=chess, programs=self.control.programs)

    def _watch_hands(self, twice) -> None:
        """While the hands work: Esc twice stops them. A sign goes along with the mouse when they have it."""
        hands = self.hands
        self._tag.follow(hands.doing if hands.working else "")
        if hands.working:
            if twice(bool(ctypes.windll.user32.GetAsyncKeyState(0x1B) & 0x8000), time.monotonic()):
                hands.stop()
            self.root.after(15 if hands.doing else 60, self._watch_hands, twice)

    def _acted(self, said: str, asking: bool, pc: bool = False) -> None:
        """`pc`: it was in control mode, so it is no part of the chat."""
        if pc:
            self._pc.append(said)
        else:
            self.chat.add("mate", said)
        if self.pet:
            self.pet.say(said, "check" if asking else "reply", stay=asking,
                         on_click=(lambda: self._confirm(pc)) if asking else None, button="Yes, do it")
        if not asking or self.talk:  # out loud, a question has to be heard too
            self.speak(said)
        if pc and not asking:
            self._pc_over()

    def _pc_over(self) -> None:
        """One small line in the chat for each job, to look up what was done. It stays on this PC, also in the log."""
        if self._pc and not self.hands.working:
            print(time.strftime("%H:%M:%S"), "did:", " \u00b7 ".join(self._pc))
            self.chat.note("On your PC: " + " \u00b7 ".join(map(language.say, self._pc)))
            self._pc.clear()

    def _confirm(self, pc: bool = False) -> None:
        def done(said):
            if said:
                self._acted(said, False, pc)

        self.run(self.control.confirmed, done)

    def _converse(self, message: str, screen: str, shown: str | None = None, english: str = "") -> bool:
        """`shown` is what the chat shows when the message itself is a longer instruction. `english`: see ask()."""
        if not screen and shown is None and self.eyes and wants_a_look(english or message):
            return self.look_then_ask(message)
        self.busy, self._enough = True, False
        self.send_button.set_enabled(False)
        if self.pet:
            self.pet.thinking()
        if screen:
            self.chat.note(f"{me()} looked at {screen}")
        elif not english:
            self.chat.add("you", shown or message)
        self.chat.add("mate", typing=True)
        self._reply = Reply(self.voice.turn if self.voice else 0)
        self.status.configure(text="typing\u2026", fg=ui.TINT)
        client = self.client
        self.checkins.answered()
        self.mood.feel("talked")
        # What you're doing goes along only when you talk about it; sent with every
        # message, every reply opened with it ("Still on YouTube...").
        around = ""
        if shown is None and load_config().get("context", True) and wants_a_look(english or message):
            around = self.context.note()
        if not screen and self.remarks and time.monotonic() - self._remarked < 600:
            doing, _said = self.remarks[-1]
            around = f"They may be answering what you just said to them. {doing}"[:1200]
        self._remarked = float("-inf")
        she_said, self.her_lines = getattr(self, "her_lines", []), []

        def work():
            parts = []
            try:
                for chunk in client.chat(message, screen or around, she_said, english):
                    if self._enough:  # the stop button; nothing of it is said either
                        return ""
                    parts.append(chunk)
                    self._results.put((self._reply_chunk, chunk))
            except DeskmateError as exc:
                self._results.put((lambda e: self.chat.fail(str(e)), exc))
                raise
            finally:
                self._results.put((lambda _v: self.chat.finish(), None))
            return "".join(parts)

        def done(_reply):
            self.chat.stop_typing()
            self.busy = False
            self.send_button.set_enabled(True)
            self.status.configure(text="online", fg=DIM)
            if self.pet:
                self.pet.finished()
            self.refresh_lists()  # "remember ..." may have saved something
            self._say_along(whole=True)

        self.run(work, done)
        return True

    def _reply_chunk(self, chunk: str) -> None:
        if self._enough:
            return
        self.chat.append(chunk)
        if self.pet:
            self.pet.add(chunk)
        self._say_along(chunk)

    # -- reminders and memories ------------------------------------------------

    def refresh_lists(self) -> None:
        client = self.client
        if not client:
            return

        def refresh(name, fetch, display):
            request = object()
            self._list_requests[name] = request

            def load():
                try:
                    return fetch(), None
                except DeskmateError as exc:
                    return None, exc

            def received(result):
                if client is not self.client or self._list_requests.get(name) is not request:
                    return
                rows, error = result
                if isinstance(error, LoginRequired):
                    self._failed(error)
                    return
                if name in ("events", "reminders"):
                    if error:
                        self._calendar_errors.add(name)
                    else:
                        self._calendar_errors.discard(name)
                    self._show_calendar_status()
                if error is None:
                    self._got_through()
                    display(rows)
                elif self.page != "calendar":
                    self.status.configure(text=f"Couldn't refresh {name}.", fg=ALERT)

            self.run(load, received)

        needs = self.SHOWS.get(self.page, ())
        if "reminders" in needs:
            refresh("reminders", client.reminders, self._show_reminders)
        if "memories" in needs:
            refresh("memories", client.memories, self._show_memories)
        if "events" in needs:
            self._next_schedule_refresh = time.monotonic() + 60
            refresh("events", client.routines, self._show_routines)

    def _got_through(self) -> None:
        if self._status_failed and not self.busy:
            self._status_failed = False
            self.status.configure(text="online", fg=DIM)

    def _show_routines(self, items) -> None:
        self._routines = items
        self._schedule_changed()

    # -- notifications ------------------------------------------------------

    def poll_notifications(self) -> None:
        client = self.client
        if not client:
            return
        if self._notify_job:
            self.root.after_cancel(self._notify_job)
        self._notify_job = self.root.after(NOTIFY_EVERY_MS, self.poll_notifications)
        # Reuse the signed-in timer for calendar changes made on other devices.
        if ("events" in self.SHOWS.get(self.page, ()) and self.root.winfo_viewable()
                and time.monotonic() >= self._next_schedule_refresh):
            self.refresh_lists()

        def ask():
            try:
                return client.notifications()
            except LoginRequired:
                raise
            except DeskmateError as exc:
                return exc

        def show(found) -> None:
            if client is not self.client:
                return
            if isinstance(found, DeskmateError):  # nobody asked for this, so it is only noted
                self._status_failed = True
                self.status.configure(text=str(found), fg=ALERT)
            else:
                self._got_through()
                self._show_notifications(found)

        self.run(ask, show)

    _due: list[dict] = []  # reminders on cards, the newest first

    def _show_notifications(self, items) -> None:
        """Reminders that are due go on cards. What became due just now is read out, never a pile from while you were away."""
        if not self.client or not (items or self._due):
            return
        new = [item for item in items if item["id"] not in self.seen_notifications]  # the newest comes first
        self.seen_notifications.update(item["id"] for item in new)
        there = {item["id"] for item in items}
        self._due = new + [item for item in self._due if item["id"] in there]  # the others were dealt with on the phone
        self._stack_due()
        fresh = [item for item in new if time.time() - float(item.get("created_at") or 0) < FRESH][:3]
        for item in reversed(fresh):
            self.speak(item["message"])
            self.chat.add("mate", item["message"], label=f"{me()} \u00b7 reminder")
        if fresh:
            self.root.bell()
            if self.pet:
                self.pet.notice()
        if new:
            self.refresh_lists()

    def _stack_due(self) -> None:
        """The newest few reminders on a card each, and one card for all the rest."""
        few = len(self._due) if len(self._due) <= CARDS + 1 else CARDS
        for key in [key for key in self.cards.open if key[0] == "due" and key[1] not in {item["id"] for item in self._due[:few]}]:
            self.cards.close(key)
        for item in self._due[:few]:
            at = float(item.get("created_at") or 0)
            when = f" \u00b7 {when_text(at)}" if time.time() - at >= FRESH else ""
            self.cards.show(("due", item["id"]), at, title=f"{me()} \u00b7 reminder{when}", text=item["message"], close=lambda i=item: self._deal_with([i]),
                            buttons=[("Done", lambda i=item: self._deal_with([i]), True), ("In 10 min", lambda i=item: self._deal_with([i], again=True), False)])
        rest = self._due[few:]
        if rest:  # which ones is asked again at the click: meanwhile the phone may have dealt with some
            self.cards.show(("rest",), 0, title=f"{len(rest)} older reminders", text=" ".join(item["message"] for item in rest),
                            buttons=[("Clear them", lambda: self._deal_with(self._due[few:]), False)], close=lambda: self._deal_with([], hide=self._due[few:]))
        else:
            self.cards.close(("rest",))

    def _deal_with(self, items: list[dict], again: bool = False, hide=()) -> None:
        """Take these reminders off the screen and the server; `again` brings them back in ten minutes."""
        gone = {item["id"] for item in (*items, *hide)}
        self._due = [item for item in self._due if item["id"] not in gone]
        self._stack_due()
        client = self.client

        def work() -> None:
            for item in items:
                if again:
                    title = item["message"]
                    if item.get("reminder_id") is not None:
                        try:
                            title = client.reminder(item["reminder_id"])["title"]
                        except LoginRequired:
                            raise
                        except DeskmateError:
                            pass  # deleted meanwhile: the card's words will do
                    client.add_reminder(title[:500], 10)
                client.dismiss(item["id"])

        if client and items:
            self.run(work, lambda _result: self.refresh_lists())

    # -- alarms and timers (alarms.py), and the cards they share with reminders (cards.py) ------------

    alarms: Alarms | None = None  # None: this PC's library doesn't know them

    def _start_alarms(self, wait: int = 5) -> None:
        self._alarm_stamp, self._voiced, self._tried, self._next_making = None, None, set(), 0.0
        self._next_swap, self._told, self.alarms_shared = 0.0, 0, False
        try:
            self.alarms = Alarms(CONFIG_DIR / "alarms.json")
        except (OSError, ValueError) as exc:
            print(f"alarms: not on this PC ({exc})")
            self.root.after(wait * 1000, self._start_alarms, wait * 2)  # another program may only be reading the file
            return
        self.waker = Waker()
        if self.alarms.lost:
            self._alarm_card("My list of alarms broke, so they're all gone. Please set them again.")
        self._tick_alarms()

    def _alarm_card(self, line: str) -> None:
        self.cards.show(("missed",), time.time(), title=f"{me()} \u00b7 alarm", text=language.say(line), icon="clock",
                        buttons=[("Okay", lambda: self.cards.close(("missed",)), False)])

    def _card_corner(self, width: int) -> tuple[int, int]:
        """The corner of the screen, or right beside the figure when it stands there."""
        spot = self.pet.spot() if self.pet else None
        x, y, wide = spot or (0, 0, 0)
        left, _top, right, bottom = desktop.work_area(self.root, (x + wide / 2, y) if spot else None)
        right, bottom = right - 14, bottom - 12
        if spot and x < right and x + wide > right - width and x - width > left:
            right = x + 16
        return right, bottom

    def _tick_alarms(self) -> None:
        self.root.after(500, self._tick_alarms)  # first, so that nothing below can end it
        missed = self.alarms.tick()
        self._follow_alarms()
        if missed:
            line = " ".join(phrases.slept_through(call, clock24()) for call in missed)
            if self.client:  # before that, the chat still waits for what was said yesterday
                self.chat.add("mate", line, label=f"{me()} \u00b7 alarm")
            self._alarm_card(line)
        self._swap_alarms()
        if self._rung:
            self._ring_on()
        else:
            self._ready_alarm_voice()

    def _swap_alarms(self) -> None:
        """Keep the alarms here and on your phone the same. Without the server each still rings for what it knows."""
        now, clock, client = time.monotonic(), self.alarms, self.client
        if not client or now < self._next_swap and clock.told == self._told:
            return
        self._next_swap, self._told, sent = now + (2 if self._rung else 30), clock.told, dict(clock.shared)

        def work():
            try:
                return client.alarms(sent)
            except DeskmateError:  # it isn't up
                return None

        def done(rows):
            if self.client is client:
                self.alarms_shared = isinstance(rows, dict)
                if self.alarms_shared:
                    clock.take(sent, rows)
                self._follow_alarms()

        self.run(work, done)

    def _follow_alarms(self) -> None:
        """Make what is heard and shown match what the alarm clock says."""
        if self.alarms.ringing is not self._rung:
            self._ring(self.alarms.ringing)
        stamp = self.alarms.version, self.alarms_shared, time.time() // 60
        if stamp != self._alarm_stamp:
            self._alarm_stamp = stamp
            self._alarms_changed()

    def _alarms_changed(self) -> None:
        """Something about them is new, or a minute has passed."""
        self.waker.arm(self.alarms.next_ring() if load_config().get("alarm_wake", True) else None)

    def _ring(self, call: dict | None) -> None:
        """Begin to ring, or be quiet again. Quiet hours, focus and a muted voice don't count: you asked for this."""
        self._rung, self._next_swap = call, 0.0  # your phone may know already that you are up
        self._set_volume()
        sounds.stop()
        self.cards.close(("ring",))
        self.waker.hold(bool(call))
        self.hush()  # the last line, or whatever was being read out
        if self.pet:
            self.pet.on_poke = self._poked if call else None
        if not call:
            return
        lines, sound = phrases.ringing(call), load_config().get("alarm_sound", "chime")
        alone = sound == "voice" and self.voice and not self.voice.missing(lines)  # else nobody would hear a thing
        self._lines, self._every, self._spoke = lines, 8 if alone else 20, time.monotonic()
        self._next_line = self._spoke + (0 if alone else 4)
        if not alone:
            self._chime(sound)
        timer, minutes = call["kind"] == "timer", self.snooze_minutes(call)
        self.cards.show(("ring",), float("inf"), title="Timer \u00b7 time's up" if timer else "Alarm", text=call["label"], icon="focus" if timer else "bell",
                        big=phrases.span(call["seconds"]) if timer else phrases.clock(call["minute"], clock24()),
                        buttons=[(f"{minutes} min more" if timer else f"Snooze {minutes} min", lambda: self._show_said(self.snooze_ringing()), False),
                                 ("Stop", lambda: self._show_said(self.stop_ringing()), True)])

    @staticmethod
    def _chime(sound: str) -> None:
        sounds.play(CONFIG_DIR / "sounds" / f"{sound if sound in sounds.NAMES else 'chime'}.wav", loop=True)

    def _ring_on(self) -> None:
        """Twice a second while it rings."""
        now = time.monotonic()
        if self._every < 20 and now - self._spoke > 20:  # it was to be only the voice, and that is stuck or broken
            self._every = 20
            self._chime("chime")
        if self.pet:
            self.pet.notice()
        self.cards.lift(("ring",))  # over whatever fills the screen
        if sounds.broken and int(now) % 2 == 0:
            self.root.bell()
        if not self.voice or now < self._next_line or not (self._every < 20 or load_config().get("alarm_voice", True)):
            return
        if self.talk and self.talk.hearing:
            return  # that may be your "stop"
        self._next_line = now + self._every
        line = self._lines[0]
        self._lines = [*self._lines[1:], line]
        self.voice.on_play = self._on_play
        self.voice.say(line)
        if not self._watching_voice:
            self._watch_voice()

    def _ready_alarm_voice(self) -> None:
        """Have the lines for the next alarm made before it rings."""
        voice = self.voice
        if not voice or self._voiced == self.alarms.version or voice.busy or not load_config().get("alarm_voice", True):
            return
        calls = [{"kind": "alarm", **alarm} for alarm in self.alarms.alarms if alarm["on"]]
        calls += [{"kind": "timer", "minute": None, **timer} for timer in self.alarms.timers]
        lines = voice.missing([line for call in calls for line in phrases.ringing(call)])
        todo = next((line for line in lines if line not in self._tried), None)
        if not todo:
            self._voiced = self.alarms.version
        elif time.monotonic() >= self._next_making and not desktop.fullscreen_busy():
            self._next_making = time.monotonic() + 10  # one by one, or the next answer would wait behind them all
            self._tried.add(todo)
            voice.prepare(todo)

    def snooze_minutes(self, call: dict) -> int:
        return 1 if call["kind"] == "timer" else int(load_config().get("snooze_minutes", 9))

    def stop_ringing(self) -> str:
        """Returns what is said to it."""
        call = self.alarms.stop()
        self._follow_alarms()
        return "" if not call else "Got it." if call["kind"] == "timer" else phrases.STOPPED

    def snooze_ringing(self, minutes: float | None = None) -> str:
        call = self.alarms.ringing
        if not call:
            return ""
        minutes = max(1, min(720, round(float(minutes or self.snooze_minutes(call)))))
        self.alarms.snooze(minutes)
        self._follow_alarms()
        return phrases.SNOOZED.format(minutes=f"{minutes} minute{'s' * (minutes != 1)}")

    def _poked(self) -> None:
        """A click on the figure while it rings: a few more minutes, please. A finished timer just stops."""
        self._show_said(self.stop_ringing() if self._rung["kind"] == "timer" else self.snooze_ringing())

    def _show_said(self, line: str) -> None:
        if self.pet and line:
            self.pet.say(line, "alarm")

    def _about_time(self, message: str, english: str = "", there: bool = False) -> bool:
        """Alarms and timers are the window's own business: they are answered at once, without the model. `there`: the chat shows the message already."""
        if not self.alarms or not message or message.startswith("("):
            return False
        order = self.alarms.ringing and language.while_ringing(message) or english or message
        try:
            wish = self.alarms.think("clock", {"text": order, "now": f"{datetime.now():%Y-%m-%dT%H:%M}", "clock24": clock24(),
                                               "ringing": bool(self.alarms.ringing)})
        except (OSError, ValueError):
            return False
        if not wish:
            return False
        try:
            said = self._grant(wish)
        except ValueError as exc:
            said = str(exc)
        self._follow_alarms()
        if not there:
            self.chat.add("you", message)
        self._acted(said, False)
        return True

    def _grant(self, wish: dict) -> str:
        """Do what was asked about an alarm or a timer; returns the answer."""
        clock, do, timer, label = self.alarms, wish["do"], wish.get("what") == "timer", wish.get("label") or ""
        label = label[:1].upper() + label[1:]
        if do == "alarm":
            asked = {"minute": wish["minute"], "days": wish.get("days") or [], "label": label, "date": wish.get("date"), "on": True}
            same = next((row for row in clock.alarms if (row["minute"], row["days"]) == (asked["minute"], asked["days"])
                         and row["label"] in (asked["label"], "") and (not row["on"] or row["date"] == asked["date"])), {})  # switched on, not set twice
            clock.save({**asked, "id": same.get("id")})
        elif do == "timer":
            clock.start_timer(wish["seconds"], label)
        elif do == "snooze":
            return self.snooze_ringing(wish.get("minutes"))
        elif do == "stop" or do == "cancel" and clock.ringing and wish.get("minute") is None and not wish.get("all"):
            return self.stop_ringing()
        elif do == "cancel" and timer:
            rows = sorted(clock.timers, key=lambda row: row["left"] or row["ends"] - clock.clock())
            for row in rows if wish.get("all") else rows[:1]:
                clock.remove_timer(row["id"])
            return ("Okay. No more timers." if wish.get("all") else "Okay. That timer is gone.") if rows else "There's no timer running."
        elif do == "cancel":
            rows = sorted((row for row in clock.shown()["items"] if row["on"]), key=lambda row: row["next"] or "")
            minute, everything = wish.get("minute"), wish.get("all")
            chosen = [row for row in rows if minute in (None, row["minute"])]
            if minute is not None and not chosen:  # said without am or pm, it comes as the morning
                chosen = [row for row in rows if row["minute"] == minute + 720]
            elif minute is None and not everything:
                chosen = chosen[:1]
            for row in chosen:
                clock.save({**row, "on": False})
            if chosen:
                return "Okay. All alarms are off." if everything else f"Okay. {phrases.clock(chosen[0]['minute'], clock24())} is off."
            return "There's no alarm to turn off." if minute is None else f"There's no alarm at {phrases.clock(minute, clock24())}."
        elif do == "list" and timer:
            now = clock.clock()
            return " ".join(f"{row['label'] or 'Timer'}: {phrases.span(row['left'] or row['ends'] - now)} left{', on hold' * (row['left'] is not None)}."
                            for row in clock.timers) or "No timers."
        elif do == "list":
            return clock.shown(clock24())["summary"]
        return wish["say"]


def clock24() -> bool:
    """14:30 rather than 2:30 pm, as chosen for the window."""
    return bool((load_config().get("look") or {}).get("clock24", True))


def when_text(due: float, now: float | None = None) -> str:
    """'in 25 min \u00b7 18:30', 'today 18:30', 'tomorrow 09:00' or 'Fri 12 Dec 09:00'."""
    now = time.time() if now is None else now
    at, today_ = time.localtime(due), time.localtime(now)
    clock = time.strftime("%H:%M", at)
    minutes = (due - now) / 60
    if 0 <= minutes < 59.5:
        return f"in {max(1, round(minutes))} min \u00b7 {clock}"
    days = (datetime(*at[:3]) - datetime(*today_[:3])).days
    if days == 0:
        return f"today {clock}"
    if days == 1:
        return f"tomorrow {clock}"
    return time.strftime("%a %d %b %H:%M", at)


def minutes_until(hour: int, tomorrow: bool, now: datetime | None = None) -> float:
    """Minutes until `hour`:00 today (tomorrow if asked, or if it already passed)."""
    now = now or datetime.now()
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if tomorrow or target <= now:
        target += timedelta(days=1)
    return (target - now).total_seconds() / 60


ONE = "Local\\DeskmateDesktop"


def _already_running() -> bool:
    """One per sign-in: a second launch opens the window of the first, or just exits when it was Windows' own."""
    try:
        kernel = ctypes.windll.kernel32
        main._mutex = kernel.CreateMutexW(None, False, ONE)
        running = kernel.GetLastError() == 183  # ERROR_ALREADY_EXISTS
        main._again = kernel.CreateEventW(None, False, False, ONE + "Again")
        if running and "--boot" not in sys.argv:
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # the click was for this copy
            kernel.SetEvent(main._again)
        return running
    except (AttributeError, OSError):
        return False


def _called_again() -> bool:
    """It was started once more, so somebody is looking for the window."""
    again = getattr(main, "_again", None)
    return bool(again) and ctypes.windll.kernel32.WaitForSingleObject(again, 0) == 0


def main() -> None:
    if _already_running():
        return
    from . import autostart
    from .window import Window

    threading.Thread(target=autostart.ensure_shortcuts, daemon=True).start()
    root = tk.Tk()
    try:
        app = Window(root, LocalVoice.find(), Eyes.find(), Control(Windows()), Ears.find(), Home(CONFIG_DIR))
    except OSError as exc:  # the page's engine is missing: Windows 11 has it, an old Windows 10 may not
        traceback.print_exc()
        root.withdraw()
        messagebox.showerror("Deskmate", f"The window could not open ({exc}).\n\nInstall \u201cMicrosoft Edge WebView2 Runtime\u201d from microsoft.com, then start Deskmate again.")
        return
    app.start_desktop_extras()
    root.protocol("WM_DELETE_WINDOW", app.close_window)
    root.mainloop()
