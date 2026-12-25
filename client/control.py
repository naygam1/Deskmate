"""Doing things on this PC when you ask for them.

Only messages you type are read here, only the patterns below are understood,
and each maps to one fixed action. The language model is not involved, so
nothing on screen or in a reply can make it run anything. Changing a file or
typing for you always asks first. There is no delete and no "send".
"""

from __future__ import annotations

import difflib
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from server.character import unnamed

from . import meant
from .windows import BROWSER_TAIL, page, programs

_LEAD = re.compile(
    r"^\s*(?:(?:hey|ok|okay)\s+)?(?:(?:can|could|will|would)\s+you\s+)?"
    r"(?:please\s+)?", re.IGNORECASE)
_TAIL = re.compile(r"(?:\s+for me)?(?:,?\s*please)?[\s.!?]*$", re.IGNORECASE)

SITES = {"youtube": "youtube.com", "google": "google.com", "github": "github.com",
         "gmail": "mail.google.com", "reddit": "reddit.com", "twitter": "x.com",
         "twitch": "twitch.tv", "netflix": "netflix.com", "wikipedia": "wikipedia.org"}
_DOMAIN = re.compile(r"^(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})(/[^\s]*)?$", re.IGNORECASE)
_KINDS = {
    "video project": (".drp", ".prproj", ".kdenlive", ".veg", ".aep", ".dra"),
    "video": (".mp4", ".mov", ".mkv", ".webm", ".avi"),
    "photo": (".jpg", ".jpeg", ".png", ".webp", ".heic"),
    "picture": (".jpg", ".jpeg", ".png", ".webp", ".gif"),
    "document": (".docx", ".doc", ".pdf", ".odt", ".txt", ".md", ".xlsx", ".pptx"),
    "pdf": (".pdf",), "spreadsheet": (".xlsx", ".csv", ".ods"),
    "presentation": (".pptx", ".odp"), "song": (".mp3", ".flac", ".m4a", ".wav"),
}
_SKIP = {"node_modules", ".git", "__pycache__", "venv", ".venv", "appdata"}


@dataclass
class Result:
    say: str
    confirm: Callable[[], str] | None = None  # run only after a yes
    missed: bool = False  # there was nothing of that name; it may have meant something else
    final: bool = False  # it can't be undone, so it needs that yes even in control mode


class Control:
    def __init__(self, system, clock=time.monotonic) -> None:
        self.system = system
        self.clock = clock
        self._apps: dict[str, str] | None = None
        self.found: list[Path] = []
        self._pending: tuple[Callable[[], str], float] | None = None

    # -- entry ---------------------------------------------------------------

    def handle(self, message: str) -> Result | None:
        """A Result if this was a request to do something here, else None."""
        text = _TAIL.sub("", _LEAD.sub("", unnamed(message).strip(), count=1), count=1)
        low = text.lower()

        if self._pending:
            action, until = self._pending
            self._pending = None
            if self.clock() < until:
                word = {"y": "yes", "n": "no"}.get(low) or meant.word(message, asked="?")
                if word == "yes":
                    return Result(self._safely(action))
                if word in ("no", "stop"):
                    return Result("Fine, leaving it.")

        for pattern, method in self._PATTERNS:
            match = pattern.match(text)
            if match:
                try:
                    result = method(self, match)
                except (OSError, ValueError) as exc:
                    result = Result(f"That didn't work: {str(exc)[:100]}")
                if result and result.confirm:
                    self._pending = (result.confirm, self.clock() + 60)
                return result
        return None

    @property
    def asking(self) -> bool:
        """She waits for a yes."""
        return bool(self._pending and self.clock() < self._pending[1])

    def knows(self, message: str) -> bool:
        """Short orders that can mean nothing else, like "pause" and "louder"."""
        text = _TAIL.sub("", _LEAD.sub("", unnamed(message).strip(), count=1), count=1)
        return any(pattern.match(text) for pattern, method in self._PATTERNS
                   if method in (Control._media, Control._volume_to, Control._volume_step, Control._mute))

    def confirmed(self) -> str | None:
        """The bubble was clicked: same as saying yes."""
        result = self.handle("yes") if self._pending else None
        return result.say if result else None

    def _safely(self, action) -> str:
        try:
            return action()
        except (OSError, ValueError) as exc:
            return f"That didn't work: {str(exc)[:100]}"

    # -- media and volume -------------------------------------------------------

    def _media(self, m) -> Result:
        word = (m.groupdict().get("verb") or "previous").lower()
        key = {"resume": "play", "skip": "next"}.get(word, word)
        self.system.key(key)
        return Result({"play": "Playing.", "pause": "Paused it.", "next": "Next one.",
                       "previous": "Going back."}[key])

    def _volume_to(self, m) -> Result:
        percent = min(100, int(m.group("n") or m.group("n2")))
        if not self.system.set_volume(percent):
            return Result("I couldn't change the volume.")
        return Result(f"Volume's at {percent}.")

    def _volume_step(self, m) -> Result:
        up = bool(re.search(r"up|louder|raise|increase", m.group(0), re.IGNORECASE))
        self.system.key("up" if up else "down", 5)
        return Result("Louder." if up else "Quieter.")

    def _mute(self, m) -> Result:
        self.system.key("mute")
        return Result("Toggled the sound.")

    # -- apps, sites, windows -------------------------------------------------------

    def programs(self) -> list[str]:
        """What is on this PC, by the names people use."""
        if self._apps is None:
            self._apps = self.system.apps()
        return programs(self._apps)

    def _match_app(self, wanted: str) -> tuple[str, str] | None:
        if self._apps is None:
            self._apps = self.system.apps()
        names = {name.lower(): name for name in self._apps}
        wanted = wanted.lower().strip()
        if wanted in names:
            hit = names[wanted]
        else:
            inside = [n for n in names if re.search(rf"\b{re.escape(wanted)}\b", n)
                      and "uninstall" not in n]
            close = difflib.get_close_matches(wanted, names, n=1, cutoff=0.82)
            if inside:
                hit = names[min(inside, key=len)]
            elif close:
                hit = names[close[0]]
            else:
                return None
        return hit, self._apps[hit]

    def _open(self, m) -> Result | None:
        verb, what = m.group("verb").lower(), m.group("what").strip()
        pick = re.fullmatch(r"(?:the\s+)?(first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th|it|that)"
                            r"(?:\s+(?:one|file|result))?", what, re.IGNORECASE)
        if pick:
            return self._open_found(pick.group(1).lower())
        site = re.sub(r"^(?:the\s+)?(?:website\s+|site\s+)?", "", what, flags=re.IGNORECASE)
        domain = _DOMAIN.match(site)
        if site.lower() in SITES:
            self.system.browse("https://" + SITES[site.lower()])
            return Result(f"Opening {site}.")
        name = re.sub(r"^(?:the|my)\s+|\s+app$", "", what, flags=re.IGNORECASE)
        place = page(what) if re.search(r"settings?$", what, re.IGNORECASE) else None
        app = None if place or name.lower() in self.system.user_folders() else self._match_app(name)
        if place := place or not app and self.system.folder(what):
            self.system.launch(place)
            return Result(f"Opening {name}.")
        if app:
            self.system.launch(app[1])
            return Result(f"Opening {app[0]}.")
        if domain and domain.group(1).rsplit(".", 1)[1].lower() not in (
                "txt", "pdf", "docx", "png", "jpg", "mp4", "exe"):
            self.system.browse("https://" + domain.group(1) + (domain.group(2) or ""))
            return Result(f"Opening {domain.group(1)}.")
        if verb in ("start", "run") or len(what.split()) > 4:
            return None  # "start studying" is just talk
        return Result(f"I can't find an app called {what}.", missed=True)

    def _switch(self, m) -> Result:
        wanted = m.group("what").lower()
        for handle, title in self.system.windows():
            if wanted in title.lower():
                ok = self.system.focus(handle)
                return Result("There." if ok else "Windows wouldn't let me switch.")
        return Result(f"I don't see {m.group('what')} open.", missed=True)

    def _windows_open(self, m) -> Result:
        titles = sorted({t for _, t in self.system.windows() if t.strip()})[:15]
        return Result("Open right now: " + "; ".join(titles) if titles else "Nothin's open.")

    def _close_app(self, m) -> Result:
        what = re.compile(rf"\b{re.escape(m.group('what'))}\b", re.I)
        # a browser only by its own name: the rest of its title is one page of many
        hits = [(h, t) for h, t in self.system.windows() if what.search(tail[0] if (tail := BROWSER_TAIL.search(t)) else t)]
        if not hits:
            return Result(f"I don't see {m.group('what')} open.", missed=True)

        def run():
            for handle, _ in hits:
                self.system.close_window(handle)
            return "Asked it to close. Unsaved work will make it ask you first."

        names = "; ".join(t[:50] for _, t in hits[:3])
        return Result(f"Close {names}? Say yes or click here.", run)

    def _lock(self, m) -> Result:
        self.system.lock()
        return Result("Locked.")

    def _dark(self, m) -> Result:
        self.system.screens_off()
        return Result("Screens off.")

    def _sleep(self, m) -> Result:
        self.system.sleep()
        return Result("The PC goes to sleep in ten seconds.")

    def _power(self, m) -> Result:
        what = "restart" if re.search(r"restart|reboot", m.group(0), re.I) else "shutdown"
        if re.search(r"cancel|abort|stop", m.group(0), re.I):
            self.system.power("cancel")
            return Result("Cancelled. The PC stays on.")

        def run():
            self.system.power(what)
            return (f"The PC will {'restart' if what == 'restart' else 'shut down'} in 30 seconds. "
                    "Say 'cancel shutdown' to stop it.")

        return Result(f"Really {'restart' if what == 'restart' else 'shut down'} the PC? "
                      "Say yes or click here.", run, final=True)

    def _list_folder(self, m) -> Result:
        place = m.group("place").lower()
        folder = self.system.user_folders().get(place)
        if not folder:
            return Result(f"I can't find your {place} folder.")
        items = sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[:15]
        names = [p.name + ("/" if p.is_dir() else "") for p in items]
        return Result(f"Newest in {place.title()}: " + ", ".join(names) if names else "It's empty.")

    def _type(self, m) -> Result:
        text, where = m.group("text").strip().strip("\"'"), m.group("where").strip()
        for handle, title in self.system.windows():
            if where.lower() in title.lower():
                def run(handle=handle):
                    if self.system.type_text(handle, text):
                        return "Typed it. I didn't press Enter."
                    return "Couldn't get to that window, so I typed nothing."

                return Result(
                    f"Type \"{text[:120]}\" into \"{title[:60]}\"? Say yes or click here.", run)
        return Result(f"I don't see {where} open.", missed=True)

    # -- files ------------------------------------------------------------------------

    def _search(self, words: list[str], suffixes: tuple[str, ...]) -> list[Path]:
        hits, seen, end = [], 0, time.monotonic() + 6
        for root in self.system.user_folders().values():
            for folder, folders, files in os.walk(root):
                folders[:] = [f for f in folders
                              if f.lower() not in _SKIP and not f.startswith(".")
                              and len(Path(folder, f).relative_to(root).parts) <= 5]
                for name in files:
                    low = name.lower()
                    if suffixes and not low.endswith(suffixes):
                        continue
                    if all(w in low for w in words):
                        hits.append(Path(folder, name))
                seen += len(files)
                if seen > 60_000 or time.monotonic() > end:
                    break

        def modified(path: Path) -> float:
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0

        return sorted(hits, key=modified, reverse=True)[:5]

    def _find(self, m) -> Result | None:
        what = m.group("what").lower()
        suffixes: tuple[str, ...] = ()
        marked = bool(re.search(r"\bfiles?\b|\bfolder\b", what))
        for kind, endings in _KINDS.items():
            if re.search(rf"\b{kind}s?\b", what):
                suffixes, marked = endings, True
                what = re.sub(rf"\b{kind}s?\b", " ", what)
                break
        if not (marked or m.group("marker")):
            return None  # "find out why..." is just talk
        noise = {"my", "the", "a", "an", "latest", "newest", "recent", "last", "file", "files",
                 "called", "named", "about", "for", "of"}
        words = [w for w in re.findall(r"[\w.-]+", what) if w not in noise]
        self.found = self._search(words, suffixes)
        if not self.found:
            return Result("I looked in your folders and didn't find it.", missed=True)
        lines = "; ".join(f"{i}. {p.name} ({p.parent.name})" for i, p in enumerate(self.found, 1))
        return Result(f"Found these: {lines}. Say 'open the first one'.")

    def _open_found(self, which: str) -> Result:
        order = {"first": 0, "1st": 0, "it": 0, "that": 0, "second": 1, "2nd": 1, "third": 2,
                 "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4, "5th": 4}
        index = order[which]
        if index >= len(self.found):
            return Result("Open what? Ask me to find something first.", missed=True)
        path = self.found[index]
        self.system.launch(str(path))
        return Result(f"Opening {path.name}.")

    def _new_folder(self, m) -> Result:
        name = m.group("name").strip().strip("\"'")
        place = (m.group("place") or "desktop").lower()
        folders = self.system.user_folders()
        if place not in folders:
            return Result(f"I can't find your {place} folder.")
        if not name or re.search(r'[<>:"/\\|?*]', name) or name.strip(". ") == "":
            return Result("That name won't work for a folder.")
        target = folders[place] / name
        if target.exists():
            return Result(f"There's already something called {name} there.")
        target.mkdir()
        return Result(f"Made a folder called {name} in {place.title()}.")

    def _move(self, m) -> Result:
        name, place = m.group("name").strip().strip("\"'"), m.group("place").lower()
        sub = (m.group("sub") or "").strip()
        folders = self.system.user_folders()
        if place not in folders or re.search(r'[<>:"/\\|?*]', sub) or sub.startswith("."):
            return Result("I can't use that destination.")
        matches = [p for p in self._search([name.lower()], ())
                   if name.lower() in (p.name.lower(), p.stem.lower())]
        if len(matches) != 1:
            return Result(f"I need exactly one file with that name, and I found {len(matches)}.")
        source, target_dir = matches[0], folders[place] / sub
        if sub and not target_dir.is_dir():
            return Result(f"There's no folder called {sub} in {place.title()}.")
        target = target_dir / source.name
        if target.exists():
            return Result("Something with that name is already there. I won't overwrite it.")

        def run():
            if target.exists():
                return "Something appeared there. Nothing moved."
            source.rename(target)
            return f"Moved {source.name}."

        where = f"{place.title()}{'/' + sub if sub else ''}"
        return Result(f"Move {source.name} from {source.parent.name} to {where}? "
                      "Say yes or click here.", run)

    def _rename(self, m) -> Result:
        old, new = m.group("old").strip().strip("\"'"), m.group("new").strip().strip("\"'")
        matches = [p for p in self._search([old.lower()], ())
                   if old.lower() in (p.name.lower(), p.stem.lower())]
        if len(matches) != 1:
            return Result("I need exactly one file with that name, and I found "
                          f"{len(matches)}. Use the full file name.")
        source = matches[0]
        if re.search(r'[<>:"/\\|?*]', new) or not new.strip(". "):
            return Result("That new name won't work.")
        target = source.with_name(new if Path(new).suffix else new + source.suffix)
        if target.suffix.lower() != source.suffix.lower():
            return Result("I won't change the file type, only the name.")
        if target.exists():
            return Result(f"{target.name} already exists. I won't overwrite it.")

        def run():
            if target.exists():
                return "That name got taken. Nothing changed."
            source.rename(target)
            return f"Renamed it to {target.name}."

        return Result(
            f"Rename {source.name} to {target.name} in {source.parent.name}? "
            "Say yes or click here.", run)

    _PATTERNS = [
        (re.compile(r"^go back (?:a|one) (?:song|track)$", re.I), _media),
        (re.compile(r"^(?P<verb>pause|resume|play|next|skip|previous)"
                    r"(?:\s+(?:the\s+)?(?:music|song|track|video|it))?$", re.I), _media),
        (re.compile(r"^(?:set|put|change)\s+(?:the\s+)?volume\s+(?:to|at)\s+(?P<n>\d{1,3})\s*(?:%|percent)?$"
                    r"|^volume\s+(?P<n2>\d{1,3})$", re.I), _volume_to),
        (re.compile(r"^(?:turn\s+(?:the\s+)?(?:volume|sound|it)\s+(?:up|down)|turn\s+(?:up|down)\s+"
                    r"(?:the\s+)?(?:volume|sound)|(?:raise|increase|lower|decrease)\s+(?:the\s+)?volume|"
                    r"volume\s+(?:up|down)|louder|quieter)$", re.I), _volume_step),
        (re.compile(r"^(?:un)?mute(?:\s+(?:the\s+)?(?:pc|computer|sound|volume|audio))?$", re.I), _mute),
        (re.compile(r"^(?:create|make)\s+(?:a\s+)?(?:new\s+)?folder\s+(?:called|named)\s+(?P<name>.+?)"
                    r"(?:\s+(?:on|in)\s+(?:my\s+|the\s+)?(?P<place>desktop|documents|downloads|videos|"
                    r"pictures|music))?(?:\s+folder)?$", re.I), _new_folder),
        (re.compile(r"^(?:what(?:'s| is| apps are)? (?:open|running)|list (?:open )?(?:apps|windows))\??$",
                    re.I), _windows_open),
        (re.compile(r"^lock(?: the| my)? (?:pc|computer|screen)$", re.I), _lock),
        (re.compile(r"^(?:(?:turn|switch) off (?:(?:the|my|all) )*(?:screens?|monitors?|displays?)"
                    r"|(?:(?:turn|switch) )?(?:(?:the|my|all) )*(?:screens?|monitors?|displays?) off)$", re.I), _dark),
        (re.compile(r"^(?:put (?:(?:the|my) )?(?:pc|computer) to sleep|sleep (?:the|my) (?:pc|computer))$", re.I), _sleep),
        (re.compile(r"^(?:(?:cancel|abort|stop)\s+(?:the\s+)?)?(?:shut ?down|restart|reboot)"
                    r"(?:\s+(?:the|my)\s+(?:pc|computer))?$", re.I), _power),
        (re.compile(r"^(?:show|list|what'?s in)\s+(?:my\s+|the\s+)?(?P<place>desktop|documents|"
                    r"downloads|videos|pictures|music)(?:\s+folder)?\??$", re.I), _list_folder),
        (re.compile(r"^close\s+(?:the\s+|my\s+)?(?P<what>(?!(?:it|this|that)\b)[\w .'-]{2,40}?)(?:\s+(?:app|window))?$", re.I),
         _close_app),
        (re.compile(r"^move\s+(?:(?:the|my)\s+)?(?:file\s+)?(?P<name>.+?)\s+(?:to|into)\s+"
                    r"(?:(?:the\s+)?(?P<sub>[^\\/]+?)\s+(?:folder\s+)?in\s+)?(?:my\s+|the\s+)?"
                    r"(?P<place>desktop|documents|downloads|videos|pictures|music)(?:\s+folder)?$",
                    re.I), _move),
        (re.compile(r"^rename\s+(?:(?:the|my)\s+)?(?:file\s+)?(?P<old>.+?)\s+to\s+(?P<new>.+)$", re.I),
         _rename),
        (re.compile(r"^type\s+(?P<text>.+?)\s+(?:into|in)\s+(?P<where>[^\"']{2,40})$", re.I), _type),
        (re.compile(r"^(?:switch|go back)\s+to\s+(?P<what>.{2,40})$", re.I), _switch),
        (re.compile(r"^(?:find|search for|look for|locate)\s+(?P<marker>(?:a\s+|the\s+|my\s+)?file\s+)?"
                    r"(?P<what>.{2,80})$", re.I), _find),
        (re.compile(r"^(?P<verb>open|launch|start|run|go to)\s+(?:up\s+)?(?P<what>.{2,80})$", re.I), _open),
    ]
