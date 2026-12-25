"""The character's spoken voice on this PC.

It speaks sentence by sentence, while the rest of the reply is still being written. Every sentence is kept on disk, so a line that was
said before plays at once. The generator (voice_worker.py) is a separate process that is closed after a quiet spell.
"""

from __future__ import annotations

import hashlib
import io
import json
import queue
import re
import subprocess
import sys
import threading
import time
import wave
from array import array
from concurrent.futures import Future
from dataclasses import asdict, dataclass
from pathlib import Path

from server.character import DATA, ROOT, VOICE, current
from server.language import say, vietnamese

HOME = ROOT / "voices"  # <name>.onnx and <name>.onnx.json, learned voices need what is in own/, Vietnamese what is in vi/
WORKER = Path(__file__).with_name("voice_worker.py")
PYTHON = str(Path(sys.executable).with_name("python.exe"))  # pythonw has no pipes to talk through
VOICES = {  # a voice: its file, and with a colon one of the people in it
    "kristin": "Kristin, a woman from the US", "bryce": "Bryce, a man from the US",
    "vctk:11": "A woman from England", "vctk:12": "A man from England", "vctk:9": "A young man from the north of England",
    "vctk:2": "A woman from Scotland", "vctk:13": "A man from Scotland, deep", "vctk:6": "A young woman from Northern Ireland",
}
VIETNAMESE = {
    "vi:truc-ly": "Trúc Ly, a woman from the north", "vi:mai-anh": "Mai Anh, a woman from the north, clear", "vi:xuan-tien": "Xuân Tiên, a woman from the north, like the news",
    "vi:my-duyen": "Mỹ Duyên, a woman from the north, tells stories", "vi:ai-han": "Ái Hân, a woman from the south",
    "vi:minh-quan": "Minh Quân, a man from the north", "vi:manh-dung": "Mạnh Dũng, a man from the north, lively", "vi:huu-quan": "Hữu Quân, a man from the north, like the news",
    "vi:anh-khoi": "Anh Khôi, a man from the north, tells stories", "vi:duc-tri": "Đức Trí, a man from the north, calm", "vi:adam": "Adam, a man from the south",
}
# a character has one voice: in the other language somebody alike speaks for it
_ALIKE = {"kristin": "vi:truc-ly", "vctk:11": "vi:mai-anh", "vctk:2": "vi:ai-han", "vctk:6": "vi:my-duyen", "bryce": "vi:minh-quan", "vctk:12": "vi:duc-tri", "vctk:9": "vi:adam", "vctk:13": "vi:anh-khoi",
          "vi:xuan-tien": "vctk:11", "vi:manh-dung": "bryce", "vi:huu-quan": "vctk:12"}
_ALIKE |= {there: here for here, there in _ALIKE.items() if there.startswith("vi:")}
IDLE_SECONDS = 600
STUCK = 120  # seconds for one line, the start included: after that the generator won't answer any more
MAX_CHARS = 900
BACKLOG = 12  # sentences waiting; beyond this old ones go
_ASIDE = re.compile(r"\*[^*]*\*|\([^)]*\)")  # *looks away*


def sentences(text: str) -> list[str]:
    """Split a reply into speakable pieces, without stage directions or emoji."""
    text = _ASIDE.sub(" ", text)
    text = "".join(c for c in text if ord(c) < 0x2000 or c in "\u2014\u2019\u2026\u201c\u201d")
    text = " ".join(text.split())[:MAX_CHARS]
    pieces: list[str] = []
    for part in re.split(r"(?<=[.!?\u2026])\s+", text):
        if not re.search(r"[^\W_]", part):
            continue
        if pieces and len(pieces[-1]) < 12:  # "Hah?" sounds better joined on
            pieces[-1] += " " + part
        else:
            pieces.append(part)
    return pieces


class Reply:
    """A reply that is still being written: add() gives each sentence once, as soon as it is whole."""

    def __init__(self, turn: int = 0) -> None:
        self.turn = turn  # of the voice when it began: once that has moved on, the rest isn't said
        self.begun = False  # some of it is spoken, or waiting to be
        self._text, self._given = "", 0

    def add(self, chunk: str = "", whole: bool = False) -> list[str]:
        self._text += chunk
        if whole:
            pieces = sentences(self._text)
        else:  # not the last piece, which may grow, nor what follows a * or ( that is still open
            pieces = sentences(re.split(r"[*(]", _ASIDE.sub(" ", self._text), maxsplit=1)[0])[:-1]
        new, self._given = pieces[self._given:], max(self._given, len(pieces))
        return new


_STOP = threading.Event()


def _play(path: Path) -> None:
    import winsound

    with wave.open(str(path)) as clip:
        seconds = clip.getnframes() / clip.getframerate()
    winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
    if _STOP.wait(seconds + 0.1):
        winsound.PlaySound(None, 0)


@dataclass(frozen=True)
class Sound:
    """A voice and how it is used. `pitch` moves it up without making it faster: a small robot out of a grown man."""

    voice: str = ""
    pitch: float = 1.0
    pace: float = 1.0


def knows_vietnamese() -> bool:
    return (HOME / "vi" / "vector_estimator.onnx").is_file()


def voices() -> list[list[str]]:
    """What there is to choose from in the language that was picked: [name, words for the user]."""
    if vietnamese() and knows_vietnamese():
        return [[name, words] for name, words in VIETNAMESE.items()]
    return [[name, words] for name, words in VOICES.items() if (HOME / f"{name.partition(':')[0]}.onnx").is_file()]


def learned(file: Path) -> Sound:
    """A voice that was learned from a recording. Its time belongs to it, or what the one before it said would be taken for this one's."""
    return Sound(f"{file.with_suffix('.vi.npy') if vietnamese() and knows_vietnamese() else file}|{file.stat().st_mtime_ns}")


def here(name: str) -> str:
    """That voice, or in the other language the one like it. One that isn't on this PC gets the first there is."""
    known = [one for one, _ in voices()]
    return next((one for one in (name, _ALIKE.get(name), *known) if one in known), "")


def sound() -> Sound:
    """How the character that was picked sounds."""
    now = current()
    if now.voice == "own" and (now.folder / VOICE).is_file():
        return learned(now.folder / VOICE)
    return Sound(here(now.voice), now.pitch, now.pace)


class LocalVoice:
    def __init__(self, command: list[str], cache: Path, play=_play,
                 idle_seconds: float = IDLE_SECONDS, log: Path | None = None) -> None:
        self.command, self.cache, self.play = command, cache, play
        self.idle_seconds, self.log = idle_seconds, log
        self.error: str | None = None
        self.on_play = None  # told (text, file) as each sentence starts
        self.volume = 100  # percent
        self._process: subprocess.Popen | None = None
        self.turn = 0  # raised to silence everything queued so far
        self._pending = 0
        self._lock = threading.Lock()
        self._jobs: queue.Queue = queue.Queue()
        self._audio: queue.Queue = queue.Queue()
        self._closed = threading.Event()
        threading.Thread(target=self._generate, daemon=True).start()
        threading.Thread(target=self._speak, daemon=True).start()

    @classmethod
    def find(cls) -> "LocalVoice | None":
        """The voices on this PC, or None if there are none."""
        return cls([PYTHON, "-B", str(WORKER), str(HOME)], DATA / "speech", log=DATA / "voice.log") if voices() else None

    # -- public ------------------------------------------------------------

    def say(self, text: str, more: bool = False, how: Sound | None = None) -> None:
        """Queue `text`; earlier replies are still spoken first. `more` of a reply never pushes out its beginning.
        `how`: not in the character's own voice."""
        pieces = sentences(say(text))
        if not more and self.busy and self._pending + len(pieces) > BACKLOG:
            self.hush()  # far behind: drop the old talk, keep the new
        for piece in pieces:
            self._count(1)
            self._jobs.put((self.turn, piece, how or sound()))

    def missing(self, lines: list[str]) -> list[str]:
        """Pieces of these lines that have not been made yet."""
        pieces = [p for line in lines for p in sentences(say(line))]
        return [p for p in dict.fromkeys(pieces) if not self.path_for(p).is_file()]

    def prepare(self, piece: str) -> None:
        """Make one line now, without playing it, so it is instant later."""
        if not self.busy:
            self._jobs.put((None, piece, sound()))

    def wake(self) -> None:
        """Start the generator now, so that the first line doesn't wait for it."""
        self._jobs.put((None, "", sound()))

    def make(self, text: str, patience: float = 50) -> bytes:
        """All of `text` as one recording, for the phone. Slow: never on the window's thread. RuntimeError when it fails."""
        how, end = sound(), time.monotonic() + patience
        files = {piece: self.path_for(piece, how) for piece in sentences(say(text))}
        self.error = None
        for piece, path in files.items():
            if not path.is_file():
                self._jobs.put((None, piece, how))
        while missing := [path for path in files.values() if not path.is_file()]:
            if self.error or time.monotonic() > end:
                raise RuntimeError(self.error or f"{len(missing)} lines took too long")
            time.sleep(.05)
        if not files:
            raise RuntimeError("there is nothing to say in that")
        whole = io.BytesIO()
        with wave.open(whole, "wb") as out:
            for n, path in enumerate(files.values()):
                with wave.open(str(path)) as clip:
                    if not n:
                        out.setparams(clip.getparams())
                    out.writeframes(clip.readframes(clip.getnframes()))
        return whole.getvalue()

    def learn(self, recording: str, out: Path, patience: float = 60) -> None:
        """Make a voice of a recording (one channel, 24000 steps a second, 16 bits, in base64). Slow: never on the window's thread."""
        done: Future = Future()

        def work() -> None:
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                self._ask_worker(out, learn=recording)
                done.set_result(None)
            except Exception as exc:  # noqa: BLE001 - it is told to whoever asked
                done.set_exception(exc)
        self._jobs.put(work)
        done.result(patience)

    def hush(self) -> None:
        self.turn += 1
        _STOP.set()
        with self._lock:
            self._pending = 0

    @property
    def busy(self) -> bool:
        """Something is still being prepared or played."""
        return self._pending > 0

    def _count(self, change: int) -> None:
        with self._lock:
            self._pending = max(0, self._pending + change)

    def close(self) -> None:
        self._closed.set()
        self.turn += 1
        self._jobs.put(None)
        self._audio.put(None)
        self._stop_worker()

    def path_for(self, text: str, how: Sound | None = None) -> Path:
        return self.cache / (hashlib.sha1(f"{how or sound()}|{text}".encode()).hexdigest() + ".wav")

    # -- threads -------------------------------------------------------------

    def _generate(self) -> None:
        while not self._closed.is_set():
            try:
                job = self._jobs.get(timeout=self.idle_seconds)
            except queue.Empty:
                self._stop_worker()
                continue
            if job is None:
                break
            if callable(job):
                job()
                continue
            turn, text, how = job
            if turn is not None and turn != self.turn:
                continue
            try:
                if not text:
                    self._start_worker()
                    continue
                path = self.path_for(text, how)
                if not path.is_file():
                    self._ask_worker(path, text=text, **asdict(how))
                self.error = None
                if turn is not None:
                    self._audio.put((turn, path, text))
            except Exception as exc:  # noqa: BLE001 - one bad line must not end the voice for good
                if not self._closed.is_set():
                    self.error = str(exc)
                    if turn == self.turn:
                        self._count(-1)
                    self._stop_worker()
        self._stop_worker()

    def _speak(self) -> None:
        while True:
            item = self._audio.get()
            if item is None:
                return
            turn, path, text = item
            _STOP.clear()  # before the look at the turn, or a hush in between would be missed
            if turn == self.turn:
                try:
                    if self.on_play:
                        self.on_play(text, path)
                    self.play(self._softer(path))
                except Exception as exc:  # noqa: BLE001 - one broken recording must not end the voice for good
                    self.error = f"could not play audio: {exc}"
                if turn == self.turn:
                    self._count(-1)

    def _softer(self, path: Path) -> Path:
        """This line at the volume that is set. The kept one stays as it was made, and that is as loud as a file can be."""
        if self.volume >= 100:
            return path
        soft, share = path.with_name("now.wav"), (self.volume / 100) ** 2  # squared, or half the slider would hardly be softer
        with wave.open(str(path)) as line, wave.open(str(soft), "wb") as out:
            out.setparams(line.getparams())
            out.writeframes(array("h", (int(step * share) for step in array("h", line.readframes(line.getnframes())))).tobytes())
        return soft

    # -- worker ----------------------------------------------------------------

    def _reply(self) -> dict:
        process = self._process
        if not process:
            raise RuntimeError("the voice generator stopped")
        late = threading.Timer(STUCK, process.kill)  # and the next line gets a new one
        late.start()
        try:
            for line in process.stdout:
                if line.startswith("@@"):
                    return json.loads(line[2:])
            raise RuntimeError("the voice generator stopped")
        finally:
            late.cancel()

    def _start_worker(self) -> None:
        if self._process is None or self._process.poll() is not None:
            errors = open(self.log, "w", encoding="utf-8") if self.log else subprocess.DEVNULL
            try:
                self._process = subprocess.Popen(
                    self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=errors,
                    text=True, encoding="utf-8",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            finally:
                if self.log:
                    errors.close()
            if not self._reply().get("ready"):
                raise RuntimeError("the voice generator did not start")

    def _ask_worker(self, path: Path, **what) -> None:
        self.cache.mkdir(parents=True, exist_ok=True)
        self._start_worker()
        self._process.stdin.write(json.dumps({"out": str(path), **what}) + "\n")
        self._process.stdin.flush()
        reply = self._reply()
        if not reply.get("ok"):
            raise RuntimeError(reply.get("error") or "speech generation failed")

    def _stop_worker(self) -> None:
        process, self._process = self._process, None
        if process and process.poll() is None:
            process.kill()

