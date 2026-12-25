"""Who lives on the desktop: the character that was picked, for the window and the server alike.

A character is a folder with character.json and its pictures. The ones that come with Deskmate are in characters/, your own in
data/characters/. What it says of itself (`about`, `talks`, `lines`) goes into every question to the model.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DESKMATE_DATA") or ROOT / "data")
STARTERS = ROOT / "characters"
KEY = re.compile(r"[a-z0-9-]{1,40}")
PICTURES = ("figure.png", "stand.png", "sit.png", "portrait.png")
VOICE, VIETNAMESE_VOICE = "voice.npy", "voice.vi.npy"  # one that was learned from a recording, for a character whose `voice` is "own"

TALKING = (
    "Talk like a real person speaking out loud, never like a service or a narrator. Only spoken words: never actions, gestures or tone "
    "in asterisks or brackets. React to exactly what was said, with a feeling of your own when it fits. Answer practical questions "
    "directly; a question back is optional. Use ordinary contractions and specific details. Let a simple thank-you or a joke stand on its "
    "own. Vary how you start. Bring up things from earlier in the chat. No 'Great question', 'I understand', 'As an AI', 'Let me know if', "
    "'feel free', no bullet points or headings, no recap of what they said, no offer of more help at the end. Have opinions, and pick a side "
    "when asked. If you don't know, say so plainly instead of guessing. Get facts and maths right, and keep it short unless they want detail."
)
LIMITS = (
    "Don't keep pointing out that you are an AI. No emoji. Nothing sexual or explicit. Don't present fictional things as real-world facts, "
    "and don't invent things you did, ate or saw: you live on their computer. A [screen] note is background: don't comment on what is on "
    "their screen unless they ask, or it really matters to what they just said."
)


@dataclass(frozen=True)
class Character:
    key: str
    folder: Path
    name: str
    about: str = ""
    talks: str = ""
    lines: tuple[str, ...] = ()  # sentences it would say: small models copy these far better than descriptions
    voice: str = ""
    pitch: float = 1.0
    pace: float = 1.0

    @property
    def own(self) -> bool:
        """Made by the user, so it can be changed and deleted."""
        return self.folder.parent != STARTERS

    def picture(self, *names: str) -> Path | None:
        """One of its own, or as long as it has none, one of nobody's: that folder is only pictures."""
        return next((folder / name for folder in (self.folder, STARTERS / "nobody") for name in names if (folder / name).is_file()), None)

    @property
    def face(self) -> Path | None:
        return self.picture("portrait.png", "figure.png", "stand.png")

    def called(self) -> str:
        """What counts as its name when it is spoken to, as a regex: the whole name, or its first word."""
        words = self.name.split()
        return "|".join(re.escape(name) for name in dict.fromkeys((" ".join(words), words[0])))

    def prompt(self) -> str:
        parts = [f"You are {self.name}, a personal companion living on the user's own computer. You have been talking with them for a while "
                 "and you genuinely like their company."]
        if self.about:
            parts.append(f"Who you are: {self.about}")
        parts.append(f"How you talk: {self.talks} {TALKING}".replace("  ", " "))
        parts.append(f"Boundaries: {LIMITS}")
        if self.lines:
            parts.append("How you sound. These show your tone only: never reuse their wording, say it your own new way each time:\n"
                         + "\n".join(f'- "{line}"' for line in self.lines))
        parts.append(f"Stay in character in every single message, no matter how technical the topic gets: you are one specific {'person' if self.about else 'companion'}, "
                     "never a generic assistant.")
        return "\n\n".join(parts)

    def shown(self) -> dict:
        """For the page and the phone."""
        return {"key": self.key, "name": self.name, "about": self.about, "talks": self.talks, "lines": list(self.lines), "voice": self.voice,
                "pitch": self.pitch, "pace": self.pace, "own": self.own, "learned": (self.folder / VOICE).is_file()}


def _own() -> Path:
    return DATA / "characters"


@lru_cache(maxsize=64)
def _read(file: Path, _changed: int) -> Character:
    data = json.loads(file.read_text(encoding="utf-8"))
    return Character(file.parent.name, file.parent, **_checked(data))


def _checked(data: dict) -> dict:
    """What a character may be made of. ValueError in words for the user."""
    name = " ".join("".join(c for c in str(data.get("name", "")) if c.isprintable()).split())
    if not 1 <= len(name) <= 24:
        raise ValueError("Give the character a name of up to 24 letters.")
    lines = data.get("lines") or []
    lines = tuple(line for line in (" ".join(str(line).split())[:200] for line in lines) if line)[:12]
    return {"name": name, "about": str(data.get("about") or "").strip()[:2000], "talks": str(data.get("talks") or "").strip()[:2000], "lines": lines,
            "voice": str(data.get("voice") or "")[:80], "pitch": max(.7, min(1.6, float(data.get("pitch") or 1))), "pace": max(.6, min(1.6, float(data.get("pace") or 1)))}


def every() -> list[Character]:
    """All there are, the user's own first. One with a broken file is left out."""
    found = []
    for folder in (_own(), STARTERS):
        for file in sorted(folder.glob("*/character.json")):
            try:
                found.append(_read(file, file.stat().st_mtime_ns))
            except (OSError, ValueError, TypeError) as exc:
                print(f"character: {file.parent.name} left out ({exc})")
    return found


def get(key: str) -> Character:
    if KEY.fullmatch(key):
        for folder in (_own(), STARTERS):
            file = folder / key / "character.json"
            try:
                return _read(file, file.stat().st_mtime_ns)
            except FileNotFoundError:
                continue
    raise ValueError("That character isn't here any more.")


def current() -> Character:
    """The one that was picked, read again whenever its file has changed."""
    try:
        return get((DATA / "character.txt").read_text(encoding="utf-8").strip())
    except (OSError, ValueError, TypeError):
        return next((one for one in every() if not one.own), Character("nobody", STARTERS / "nobody", "Deskmate"))


def me() -> str:
    """Its name, for what the app says and shows."""
    return current().name


def unnamed(text: str) -> str:
    """The same without its name, where that only says who is meant: "Hey Bolt, open Steam" is "open Steam"."""
    name = current().called()
    text = re.sub(rf"^\s*(?:(?:hey|hi|ok|okay)\s+)?(?:{name})\b[\s,!.:]*(?=\S)", "", text, flags=re.I)
    return re.sub(rf",\s*(?:{name})(?=[\s.!?]*$)", "", text, flags=re.I)


def _write(file: Path, text: str) -> None:
    """Whole or not at all: a cut off file would lose the character."""
    file.parent.mkdir(parents=True, exist_ok=True)
    handle, part = tempfile.mkstemp(dir=file.parent, suffix=".tmp")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(text)
    os.replace(part, file)


def pick(key: str) -> Character:
    found = get(key)
    _write(DATA / "character.txt", key)
    return found


def save(data: dict, key: str = "") -> Character:
    """A new character, or a change to one of the user's own."""
    fields = _checked(data)
    if key:
        if not get(key).own:
            raise ValueError("That one came with Deskmate. Make a copy and change that.")
    else:
        base = re.sub(r"[^a-z0-9]+", "-", fields["name"].lower()).strip("-")[:30] or "character"
        taken = {found.key for found in every()}
        key = next(name for name in (base, *(f"{base}-{n}" for n in range(2, 1000))) if name not in taken)
    _write(_own() / key / "character.json", json.dumps(fields, ensure_ascii=False, indent=1))
    return get(key)


def remove(key: str) -> None:
    found = get(key)
    if not found.own:
        raise ValueError("That one came with Deskmate, so it stays.")
    shutil.rmtree(found.folder)
