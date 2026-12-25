"""Talking out loud: you speak, the character answers aloud, and so on until one of you hangs up.

What you say goes through App.ask() like a typed message. Control mode is the other way round: the model makes up its mind whether it was
something to do on this PC (client/meant.py), the hands do it, and the chat hears nothing of it. All else is no command, like a video or
your brother. The hands keep still while you speak, and let go when the mode ends.

Everything here runs on the window's own thread; the ears and the voice leave word in a queue.
"""

from __future__ import annotations

import random
import re
import time
import wave
from array import array
from difflib import SequenceMatcher

from server.character import current, me
from server.language import say

from . import meant
from .hotkeys import SHORTCUTS
from .meant import Meant

TICK_MS = 50  # the page gets at most 20 levels a second
PATIENCE = 45  # seconds without a sign of an answer before it says so
ALONE = 240  # seconds without a word before it hangs up
NOISY = 10  # seconds after something that was no command, in which the hands don't stop for every sound

HELLO = ("Yeah?", "I'm listening.", "Hm? Go on.", "What's up?")
OFF = "Okay, hands off."
LOST = "I can't think on this PC right now, so I don't know what to do."
BYE = ("Later, then.", "Okay, bye.", "See you later.", "Okay. I'll be around.")

_CALLED = re.compile(r"(?:^(?:hey|hi|hello|okay|ok|bye|thanks|thank you),? )([\w'-]+)|^([\w'-]+)(?=,)|(?:(?<=, )|(?<=bye ))([\w'-]+)(?=[.!?]*$)", re.I)
_AT = r"at|by|for|from|to|until|till|before|after|around"
_FAREWELL = re.compile(
    r"(?:(?:ok|okay|alright|all right|well|so|anyway|thanks|thank you)[\s,.!]+)*"
    r"(?:(?:good ?)?bye?(?:[\s,-]+bye)*|(?:see|talk to) (?:you|ya)(?: later| soon| tomorrow)?|stop listening"
    r"|(?:you can )?hang up|that(?:'s| is) all)"
    r"(?:[\s,.!]+(?:for (?:now|today|tonight)|now|then|thanks|thank you|see (?:you|ya)(?: later| tomorrow)?))*[\s.!]*"
    r"|(?:(?:ok|được rồi|được|rồi|thôi|vậy|cảm ơn|cám ơn|bạn|nhé|nha)[\s,.!]+)*(?:tạm biệt|bye(?:[\s,-]+bye)*|(?:hẹn )?gặp (?:lại )?(?:sau|bạn sau|lại)|(?:chỉ )?(?:thế|vậy) thôi"
    r"|cúp máy|(?:đừng|dừng|ngừng) nghe(?: nữa)?)(?:[\s,.!]+(?:đi|nhé|nha|nào|bạn|em|anh|cậu|cảm ơn|cám ơn))*[\s.!]*",
    re.I)
_AT_ONCE = re.compile(r"stop|hang|nghe|cúp", re.I)  # of those, what ends control mode in the middle of a job


def _spelled(found: re.Match) -> str:
    """The speech model writes a name the way it sounds: "Bold" for Bolt."""
    name, word = me().split()[0], next(filter(None, found.groups()))
    alike = abs(len(word) - len(name)) < 2 and SequenceMatcher(None, word.lower(), name.lower()).ratio() >= .6  # "No" isn't Nova
    return found[0][:-len(word)] + name if alike and found[0].endswith(word) else found[0]


def typed(text: str) -> str:
    """Spoken words the way they would be typed: the name as it is spelled, and times like 7:30 pm."""
    text = _CALLED.sub(_spelled, text.strip())
    text = re.sub(r"\b([ap])\. ?m\b\.?", r"\1m", text, flags=re.I)
    return re.sub(rf"(\b(?:{_AT}) \d\d?)\.([0-5]\d)\b|(?<![\d.$])(\b\d\d?)\.([0-5]\d)(?= ?(?:am|pm|today|tonight|tomorrow)\b)",
                  lambda m: f"{m[1] or m[3]}:{m[2] or m[4]}", text, flags=re.I)


def farewell(text: str) -> bool:
    return bool(_FAREWELL.fullmatch(re.sub(rf"[\s,]+(?:{current().called()})(?=[\s,.!]|$)", "", text, flags=re.I)))


def curve(clip) -> list[float]:
    """How loud each moment of a recording is, 0 to 1, for what moves with her voice."""
    try:
        with wave.open(str(clip)) as sound:
            step = sound.getframerate() * sound.getnchannels() * TICK_MS // 1000
            samples = array("h", sound.readframes(sound.getnframes()))
    except (OSError, EOFError, ValueError, wave.Error):
        return []
    power = [sum(value * value for value in samples[at:at + step:8]) for at in range(0, len(samples), step)]
    top = max(power, default=0) or 1
    return [round((part / top) ** 0.35, 2) for part in power]


class Talk:
    """One conversation, from the moment it listens until end(). `hers` and `says` are the character's side, `heard` is yours."""

    def __init__(self, app, config: dict, pc: bool = False) -> None:
        self._leaves = False
        self.app, self.hands = app, app.hands if pc else None  # with hands it is control mode
        self.heard = self.says = self.note = ""  # your words, hers, and what is wrong
        self.ready = self.muted = self.open = False  # `open`: the microphone is, even if she can't read you yet
        self.hearing = False  # you are in the middle of a sentence
        self.hers = False  # it is her turn: you asked something, or she has something to say
        self.speaks = False  # and some of it is out
        self.next = ""  # what you said while she was still busy
        self.held: list = []  # what she was about to say while you were speaking: (line, the reply it is part of)
        self._asked = self._words = ""  # your last message, and all of her answer
        self._said, self._said_at, self._found = "", 0.0, None  # what you said last, until she knows what it was, and what `next` was
        self._weighed: tuple[str, Meant | None] = "", None  # the sentence she thinks about, and what it is
        self.aside = float("-inf")  # when she last heard something that wasn't for her
        self._long = 0  # so many words of this sentence she has thought about already; -1 when it is a video or so
        self._level, self._curve, self._since = 0.0, [], 0.0  # yours now; hers, since the line began
        self._sign = self._last = time.monotonic()  # the last sign of an answer, and the last word of anyone
        self._shown: dict = {}
        self.over = False
        self.ears = app.ears(ignore=self._deaf)
        self.settle(config)
        app.talk = self
        self._tick()

    def settle(self, config: dict) -> None:
        self.over, self.ears.pause = bool(config.get("talk_over", False)), config.get("talk_pause", 0.8)

    def _deaf(self) -> bool:
        """The ears ask at every step. She never hears herself, unless you wear headphones."""
        return self.muted or self.app.aloud and not self.over

    # -- your side ---------------------------------------------------------------------------------

    def mute(self, on: bool) -> None:
        self.muted = on
        if on:
            self.hearing, self.heard = False, ""
            if self.hands:
                self.hands.hold()  # and on she goes

    def interrupt(self) -> None:
        """Enough: she stops, and listens."""
        self.app.hush()
        self.hers, self.next, self._found, self.held, self._last = False, "", None, [], time.monotonic()

    def end(self, line: str = "", note: str = "") -> None:
        """Hang up, with a last `line` of hers, or a `note` that says why."""
        app, pet = self.app, self.app.pet
        if app.talk is not self:
            return
        app.root.after_cancel(self._job)
        self.ears.close()
        app.hush()
        if note:
            self.note = note
            self._show()
        app.talk = None
        self._let_go()
        if line:
            if not self.hands:
                app.chat.add("mate", line)
            app.speak(line)
        if pet and (line or note):
            pet.say(line or note, "reply" if line else "talk")
        elif pet:
            pet.talk_state("")
        app.hung_up()

    def turn(self, pc: bool) -> None:
        """From talking to control mode, or back. The microphone stays open."""
        self.interrupt()
        self._let_go()
        self.hands, self._leaves = self.app.hands if pc else None, False
        self.hearing, self.heard, self.says, self.note, self._asked, self._words = False, "", "", "", "", ""
        self._said, self._weighed, self.aside, self._shown = "", ("", None), float("-inf"), {}
        self.app.push(talk=None, talkLevel=0, control="")

    def _let_go(self) -> None:
        if self.hands:
            self.hands.hold()
            self.hands.stop(OFF)

    # -- what the ears and her voice report ------------------------------------------------------------

    def _tick(self) -> None:
        self._job = self.app.root.after(TICK_MS, self._tick)
        while self.app.talk is self and not self.ears.heard.empty():
            what, value = self.ears.heard.get()
            getattr(self, f"_on_{what}")(value)
        if self.app.talk is self:
            self._take_turns()
        if self.app.talk is self:
            self._show()

    def _on_ready(self, _nothing) -> None:
        self.ready, pet = True, self.app.pet
        # who starts at once needs no invitation, and who sees her bar knows: she would miss what is said while she speaks
        if not (self.hearing or self.muted or self.app.busy or pet and pet.spot()):
            self.app.speak(random.choice(HELLO))

    def _on_level(self, level: float) -> None:
        self._level, self.open = level, True

    def _on_silent(self, on: bool) -> None:
        self.note = "I don't hear a thing. Is the microphone switched off?" if on else ""

    def _on_lost(self, why: str) -> None:
        self.end(note=why)

    def _on_began(self, near: bool) -> None:
        """`near`: you cut in on a voice in the background."""
        if self.app.aloud:  # you talk over her
            self.interrupt()
        self.hearing, self.heard, self.note, self._long = True, "", "", 0
        if near:
            self.aside = float("-inf")
        self._still(5)

    def _on_words(self, text: str) -> None:
        if self.hearing and text and self._long >= 0:
            self.heard = text
            self._still(3)
            if self.hands and len(text.split()) >= self._long + 12:
                self._long = len(text.split())
                self.app.run(lambda: self.app.meaning(text), self._overheard)

    def _overheard(self, found: Meant) -> None:
        """A voice that doesn't stop, and it isn't for her. She remembers how loud it is, to hear you when you cut in."""
        if self.app.talk is self and self.hearing and self._long > 0 and found.kind == "not":
            self.aside, self._long, self.heard = time.monotonic(), -1, ""
            self.ears.learn(False, going=True)

    def _on_pause(self, text: str) -> None:
        """Maybe that was all of it. She thinks about it now, so that she knows once you are done."""
        self._on_words(text)
        if self.hands and self.hearing and text[-1:] in (".", "?", "!"):
            self._weigh(typed(text))

    def _still(self, seconds: float) -> None:
        """Her hands wait for what you are saying: it may be "stop". Not for a video that goes on and on."""
        if self.hands and time.monotonic() - self.aside > NOISY:
            self.hands.hold(seconds)

    def _on_said(self, text: str) -> None:
        app, hands = self.app, self.hands
        self.hearing, text = False, typed(text)
        if farewell(text) and hands and (hands.working or app._ordering or self._said) and not _AT_ONCE.search(text):
            self._leaves = True  # first she finishes what he gave her
            if not self._said:
                self._settle(text, None)
            return
        if farewell(text):
            if not hands:
                app.chat.add("you", text)
            self.end(random.choice(BYE))
            return
        alone, before = text, self._said
        self._said = text = f"{before} {text}".strip()  # maybe she still thinks about the one before
        self._said_at = time.monotonic()
        ringing = app.alarms and app.alarms.ringing  # then "stop" is for that
        word = (before and meant.word(alone, working=True) or  # then "stop" is for that one, and she hasn't even begun
                self._plain(text)) if hands and not ringing else ""
        if word and (hands.waiting or word not in ("yes", "no")):  # she is told at once, whatever else she is at
            app.told(text, hands.told(word))
            self.ears.learn(True)
            self._settle(text, None)
        elif not text:
            self._settle(text, None)
        elif (sure := bool(word or ringing or app.control and app.control.knows(text) or hands and hands.knows(text))) or not hands:
            self._settle(word or text, Meant("chat"), sure)
        else:
            self._weigh(text)

    def _plain(self, text: str) -> str:
        """One of the plain words, as things stand for her hands."""
        hands = self.hands
        return meant.word(text, asked=hands.waiting or self.app.control.asking, working=hands.working, stopped=bool(hands.left))

    def _weigh(self, text: str) -> None:
        """What do you mean with it? She thinks about each sentence once."""
        if text != self._weighed[0]:
            self._weighed, said, unsure = (text, None), self._words[-200:], self.ears.unsure
            self.app.run(lambda: (text, self.app.meaning(text, said, unsure)), self._know)
        self._know(self._weighed)

    def _know(self, weighed: tuple[str, Meant | None]) -> None:
        text, found = weighed
        if self.app.talk is self and found and text == self._weighed[0]:
            self._weighed = weighed
            if text == self._said:
                hands, english = self.hands, found.english
                word = hands and (self._plain(english) if english else meant.word(found.heard, working=True))
                if word and (hands.waiting or word not in ("yes", "no")):  # "Stob." was "Stop."
                    self.app.told(found.heard or text, hands.told(word))
                    self.ears.learn(True)
                    self._settle(found.heard or text, None)
                else:
                    self._settle(word or found.heard or text, found, bool(word or english and hands and (self.app.control.knows(english) or hands.knows(english))))

    def _settle(self, text: str, found: Meant | None, sure: bool = False) -> None:
        """You are done, and she knows what it was: `found`, or None when there is nothing to do about it any more."""
        app, hands = self.app, self.hands
        if hands and (text or found):
            self._log(found and found.english or text, None if sure else found)
        self._said, self._weighed, held, self.held = "", ("", None), self.held, []
        job = bool(found and found.kind == "do" and hands)
        if found:
            self.ears.learn(found.kind != "not")
        if found and hands and not (job or sure):  # no command. In control mode nobody else hears of it
            if found.kind == "lost":
                app.told(text, LOST)
            elif not (found.kind == "chat" and app._about_time(text, found.english)):
                self.aside = time.monotonic()
            found = None
        elif found and self.hers and not (job or sure) and len(text.split()) <= 2:
            found = None  # a "please" while she was thinking already
        if found:
            if self.hers:  # you went on before she answered: that answer is only written
                app.hush()
                held = [(line, reply) for line, reply in held if not reply]
            if job and hands.change(found.task, found.app, found.same, found.long):
                app.told(text, "Okay.")
            else:
                self._ask(text, found)
        elif not self.hearing:
            self.heard = self._asked if self.hers else ""
        if hands and not self.hearing:
            hands.hold()  # and on she goes
        for line, reply in held:
            app.speak(line, reply)

    def _log(self, text: str, found: Meant | None) -> None:
        """For "she got me wrong": a line on this PC for each sentence in control mode. Of what wasn't for her it has no words."""
        heard, first, other = self._said or text, self.ears.first, found and found.kind == "not"
        print(time.strftime("%H:%M:%S"), "heard:", f"{len(heard.split())} words that weren't for me" if other else
              f"{heard!r}" + (f" (first {first!r})" if first else " (not sure)" if self.ears.unsure else "") + f", so {text!r}" * (text != heard),
              "->", f"{found.kind} {'long ' * found.long}{'same ' * found.same}{found.app}".strip() if found else "at once")

    def _on_line(self, value: tuple) -> None:
        if self.app.aloud:
            self.says, clip, self._since = value
            self.speaks, self._sign, self._curve = True, self._since, curve(clip)

    def holds(self, line: str, reply) -> bool:
        """She is about to say this. True when it has to wait, because you are speaking."""
        self._sign, self._words = time.monotonic(), f"{self._words} {line}".strip()
        wait = self.hearing or bool(self._said)
        if wait:
            self.held.append((line, reply))
        elif not (self.app.voice and self.app.speak_var.get()):  # no voice, or muted: you read her
            self.says = self._words
        return wait

    # -- whose turn it is ---------------------------------------------------------------------------------

    def _ask(self, text: str, found: Meant | None = None) -> None:
        self._asked = self.heard = text = f"{self.next} {text}".strip()
        self.says = self._words = self.next = self.note = ""
        self.hers, self.speaks, self._sign = True, False, time.monotonic()
        if not (self.app.command(text, found) if self.hands else self.app.ask(text)):
            self.next, self._found = text, found

    def _take_turns(self) -> None:
        app, now = self.app, time.monotonic()
        if self._leaves and not (self.hands.working or app._ordering or self._said or app.aloud):
            return self.end()
        busy = app.busy and not self.hands  # in control mode an answer she is writing in the chat is no matter
        if self.next and not busy:
            text, self.next = self.next, ""
            self._ask(text, self._found)
        if app.aloud and not self.hers:  # something of her own, like a reminder
            self.hers, self.speaks, self._sign = True, False, now
        elif self.hers and not (app.aloud or busy or self.next or self.hearing or self._said):
            self.hers, self.says = False, self.says or self._words
        elif self.hers and now - self._sign > PATIENCE:
            if app.aloud:
                app.hush()
            self.hers, self.note = False, "No answer yet. I'm still listening."
        if self.hers or self.hearing or self.hands and self.hands.working:
            self._last = now
        elif not self.hands and now - self._last > ALONE:
            self.end(note="You went quiet, so I hung up.")

    def _show(self) -> None:
        now = time.monotonic()
        state = ("hearing" if self.hearing or self._said and now - self._said_at < .6 else "starting" if not (self.ready or self.open) else "thinking" if self._said else
                 ("speaking" if self.speaks else "thinking") if self.hers else "muted" if self.muted else "listening")
        news = {"state": state, "heard": self.heard, "says": self.says, "note": say(self.note), "muted": self.muted,
                "time": len(self._curve) * TICK_MS / 1000}  # how long her line takes, for words that light up with it
        if news != self._shown:
            self._shown = news
            self.app.push(**({"control": state} if self.hands else {"talk": news}))  # control mode is not shown in the window: it is out of the way
        at = int((now - self._since) * 1000 / TICK_MS)
        level = ((self._curve[at] if at < len(self._curve) else 0.0) if state == "speaking" else
                 self._level if state in ("listening", "hearing") else 0.0)
        if not self.hands:
            self.app.push(talkLevel=round(level, 2))
        self._on_desktop(state, level)

    def _on_desktop(self, state: str, level: float) -> None:
        """The bar at her feet shows it too, for a talk without the window, and her card has what she says."""
        pet, hands = self.app.pet, self.hands
        if pet:
            quiet = ("One second\u2026" if state == "starting" else f"Mic off \u00b7 {SHORTCUTS['mic'][1]}" if state == "muted" else f"{me()} is talking\u2026" if state == "speaking" else
                     "Listening\u2026" if not hands else "Not a command" if time.monotonic() - self.aside < 1.5 else
                     "On it. Say \u201cwait\u201d or \u201cstop\u201d" if hands.working else "What should I do?")
            pet.talk_state(state, level, self.says if state == "speaking" else "", self.heard if state in ("hearing", "thinking") else "", say(quiet), bool(hands))
