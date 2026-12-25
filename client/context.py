"""What is going on on this PC, kept here.

Program names and window titles only. Excluded and private-looking windows are
treated as if they were not there. Usage is minutes per program, nothing else.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .watch import sensitive

AWAY = 180.0       # seconds without input: not at the PC
VIDEO = 1200.0     # nobody touches the mouse during a video
BREAK = 600.0      # this long away ends a work session

_KINDS = (
    ("call", r"zoom|teams\.exe|meeting|meet\.google|webex|voice connected|\bcall\b"),
    ("coding", r"code\.exe|visual studio|pycharm|idea64|devenv|terminal|powershell|notepad\+\+|roblox ?studio"),
    ("editing video", r"resolve|premiere|kdenlive|vegas|after ?effects|capcut"),
    ("making art", r"photoshop|blender|krita|aseprite|canva|figma|illustrator"),
    ("watching videos", r"youtube|netflix|twitch|crunchyroll|vlc|bilibili|anime"),
    ("playing a game", r"steam_|valorant|minecraft|\bgame\b|robloxplayer"),
    ("chatting", r"discord|telegram|whatsapp|messenger"),
    ("studying or writing", r"winword|docs|notion|obsidian|onenote|pdf|powerpnt|excel"),
    ("browsing", r"brave|chrome|msedge|firefox"),
)


# sites named in browser tab titles ("... - YouTube - Brave")
SITES = {
    "YouTube": "watching videos", "Netflix": "watching videos", "Twitch": "watching videos",
    "Crunchyroll": "watching videos", "Bilibili": "watching videos", "Disney+": "watching videos",
    "Reddit": "reading", "X": "reading", "Twitter": "reading", "Wikipedia": "reading",
    "Instagram": "scrolling", "TikTok": "scrolling", "Facebook": "scrolling",
    "GitHub": "coding", "Stack Overflow": "coding", "Gmail": "doing email",
    "Google Docs": "studying or writing", "Google Slides": "studying or writing",
    "Notion": "studying or writing", "Canva": "making art", "Pinterest": "making art",
    "Amazon": "shopping", "Shopee": "shopping", "Spotify": "listening to music",
    "MyAnimeList": "reading", "Discord": "chatting", "Roblox": "playing a game",
}
_BROWSER = re.compile(r"brave|chrome|msedge|firefox|opera|vivaldi", re.IGNORECASE)


def site_of(app: str, title: str) -> str:
    """The website named in a browser tab title, or empty."""
    if not _BROWSER.search(app):
        return ""
    parts = [p.strip() for p in re.split(r"\s[-\u2013\u2014|]\s", title)]
    for part in reversed(parts[:-1] or parts):  # the last part is the browser itself
        for site in SITES:
            if part.lower() == site.lower() or part.lower().startswith(site.lower() + " "):
                return site
    return ""


def kind_of(app: str, title: str) -> str:
    site = site_of(app, title)
    if site:
        return SITES[site]
    text = f"{app} {title}".lower()
    return next((kind for kind, pattern in _KINDS if re.search(pattern, text)), "using the PC")


def thing(app: str, title: str) -> str:
    """"YouTube: 'lofi beats'" for brave.exe and "(3) lofi beats - YouTube - Brave"."""
    site = site_of(app, title)
    parts = [p.strip() for p in re.split(r"\s[-\u2013\u2014|]\s", re.sub(r"^\(\d+\)\s*", "", title))]
    if _BROWSER.search(app):
        parts = [p for p in parts[:-1] or parts if p.lower() != site.lower()]
    words = " - ".join(p for p in parts if p)[:120]
    name = site or app.rsplit(".", 1)[0]
    return f"{name}: '{words}'" if words else name


class Context:
    def __init__(self, usage_file: Path | None = None, clock=time.monotonic) -> None:
        self.clock, self.usage_file = clock, usage_file
        self.excluded: set[str] = set()
        self.app = self.title = self.kind = self.music = self.site = ""
        self.idle = 0.0
        self.busy = False  # fullscreen
        now = clock()
        self.kind_since = self.session_since = self.since = now
        self.seen = ("", "")  # the window in front; numbers and signs that keep changing left out
        self.before: list[tuple[str, int]] = []  # the last few things, with minutes
        self._seen = now
        self.away_since: float | None = None
        self.returned_after = 0.0  # set for one update when you come back
        self.usage: dict[str, float] = {}
        if usage_file and usage_file.is_file():
            try:
                self.usage = {str(k): float(v) for k, v in
                              json.loads(usage_file.read_text(encoding="utf-8")).items()}
            except (OSError, ValueError, AttributeError):
                pass
        self._saved = now

    def update(self, app: str, title: str, idle: float, busy: bool) -> None:
        now = self.clock()
        elapsed, self._seen = min(now - self._seen, 60.0), now
        self.idle, self.busy, self.returned_after = idle, busy, 0.0
        if idle >= (VIDEO if self.kind == "watching videos" else AWAY):
            if self.away_since is None:
                self.away_since = now - idle
            return
        if self.away_since is not None:
            self.returned_after = now - self.away_since
            if self.returned_after >= BREAK:
                self.session_since = self.kind_since = self.since = now
            self.away_since = None
        if not app:  # our own window, or unknown: keep what we knew
            return
        private = app.lower() in self.excluded or sensitive(app, title)
        seen = ("", "") if private else (app.lower(), " ".join(re.findall(r"[^\W\d_]+", title.lower())))
        if seen != self.seen:
            if self.app and now - self.since >= 60:
                self.before = [*self.before, (thing(self.app, self.title), self.minutes(self.since))][-3:]
            self.seen, self.since = seen, now
        if private:
            self.app = self.title = self.kind = ""
            return
        kind, self.site = kind_of(app, title), site_of(app, title)
        if kind != self.kind:
            self.kind, self.kind_since = kind, now
        self.app, self.title = app, title
        name = app.rsplit(".", 1)[0]
        self.usage[name] = self.usage.get(name, 0.0) + elapsed / 60.0
        if self.usage_file and now - self._saved > 300:
            self.save()

    def save(self) -> None:
        self._saved = self.clock()
        if not self.usage_file:
            return
        try:
            self.usage_file.parent.mkdir(parents=True, exist_ok=True)
            top = dict(sorted(self.usage.items(), key=lambda i: -i[1])[:40])
            self.usage_file.write_text(json.dumps(top), encoding="utf-8")
        except OSError:
            pass

    @property
    def away(self) -> bool:
        return self.away_since is not None

    def minutes(self, since: float) -> int:
        return int((self.clock() - since) // 60)

    def story(self) -> str:
        """What you are doing and did before, for the model that thinks up her remarks."""
        if not self.app:
            return ""
        minutes = self.minutes(self.since)
        lines = [f"Right now: {thing(self.app, self.title)}, " + (f"for {minutes} minutes." if minutes else "just opened.")]
        if self.before:
            lines.append("Before that: " + ", ".join(f"{what} ({n} min)" for what, n in reversed(self.before)) + ".")
        if self.music:
            lines.append(f"Music playing: {str(self.music)[:120]}.")
        return "\n".join(lines)

    def note(self) -> str:
        """A short line for the model; empty when there is nothing worth saying."""
        parts = []
        if self.kind:
            where = f"{self.site} in " if self.site else ""
            parts.append(f"The user is {self.kind} ({where}{self.app.rsplit('.', 1)[0]}: "
                         f"{self.title[:120]}) for {self.minutes(self.kind_since)} minutes.")
        if self.music:
            parts.append(f"Music playing: {self.music[:120]}.")
        if parts:
            parts.append("Background only: mention it only if it matters to what they said.")
        return " ".join(parts)
