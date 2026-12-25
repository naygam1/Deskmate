"""The ears: what you say while you talk, as words.

The microphone is open only during a conversation. The sound stays in this process: it is cut into sentences in memory, read by the
Parakeet model (English) in the ears folder or the Vietnamese one in ears/vi, and dropped. English that it isn't sure of is read once
more by a slower and better one, Qwen3-ASR, when its files are in ears/careful.
"""

from __future__ import annotations

import base64
import ctypes
import http.client
import io
import json
import math
import os
import queue
import re
import select
import threading
import time
import traceback
import unicodedata
import wave
from collections import deque
from ctypes import wintypes
from importlib.util import find_spec
from itertools import islice
from pathlib import Path

from server.character import ROOT, me
from server.language import vietnamese

from .audio import _GUID, _method
from .meant import word
from .vision import Eyes
from .windows import Windows, programs

HOME = Path(os.environ.get("DESKMATE_EARS") or ROOT / "ears")
RATE = 16000
STEP = 512  # samples heard at a time, 32 ms: what the voice detector wants
SECOND = RATE / STEP  # steps in a second
BEFORE = 10  # steps kept from before the first word, so that it is whole
ENOUGH = 6  # steps of voice that make it speech; a click or a cough has fewer
GAP = 10  # steps of quiet after which so little voice was only a noise
LONGEST = int(30 * SECOND)  # steps in one sentence at most
ECHO = 8  # steps after she stops speaking in which the room still does
AGAIN = int(SECOND)  # steps between two readings of a sentence that goes on
MUTED = int(4 * SECOND)  # steps of nothing at all, not even noise, when a microphone is switched off
PARTS = ("encoder", "decoder", "joiner")
SURE = 0.975  # that it was these letters, everywhere in a sentence, or it is read once more: that finds nine of ten mistakes
SHORT = 15 * RATE * 2  # bytes of a sentence at most that is read once more, or he would wait too long: it takes 0.4 s for each second
PATIENT = 3.0  # seconds for that, or the first reading has to do; a long sentence gets more
BUSY = 30  # seconds without a second reading after one that was too slow: a game needs the processor, and he would only wait


class Sentences:
    """Cuts sound into sentences. Told for each step whether somebody speaks in it."""

    def __init__(self) -> None:
        self._before: deque[bytes] = deque(maxlen=BEFORE)
        self.clear()

    def clear(self) -> None:
        self.sound: list[bytes] = []  # the sentence so far
        self.voiced = self.quiet = 0  # steps with voice in it, and without since the last word

    @property
    def going(self) -> bool:
        return self.voiced >= ENOUGH

    def forget(self) -> None:
        """Also what came just before: it was her own voice."""
        self.clear()
        self._before.clear()

    def feed(self, step: bytes, voice: bool, pause: float) -> str:
        """"began" with the first real word, "ended" after `pause` seconds of quiet, else "". """
        if not self.sound:
            if not voice:
                self._before.append(step)
                return ""
            self.sound = list(self._before)
            self._before.clear()
        self.sound.append(step)
        if voice:
            self.voiced, self.quiet = self.voiced + 1, 0
            if self.voiced == ENOUGH:
                return "began"
        else:
            self.quiet += 1
        if not self.going and self.quiet >= GAP:  # what follows a click may still be the start of a word
            self._before.extend(self.sound)
            self.clear()
        return "ended" if self.going and (self.quiet >= pause * SECOND or len(self.sound) >= LONGEST) else ""


# -- the microphone ---------------------------------------------------------------------------------


class _Buffer(ctypes.Structure):  # WAVEHDR
    _fields_ = [("data", ctypes.c_void_p), ("size", wintypes.DWORD), ("filled", wintypes.DWORD),
                ("user", ctypes.c_size_t), ("flags", wintypes.DWORD), ("loops", wintypes.DWORD),
                ("next", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


def _record(stopped: threading.Event):
    """Each step the default microphone hears, until it is stopped, changes or falls silent."""
    winmm, kernel32 = ctypes.WinDLL("winmm"), ctypes.WinDLL("kernel32")
    kernel32.CreateEventW.restype = ctypes.c_void_p
    kernel32.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, ctypes.c_void_p)
    kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = winmm.waveInStart.argtypes = winmm.waveInReset.argtypes = (ctypes.c_void_p,)
    winmm.waveInClose.argtypes = (ctypes.c_void_p,)
    winmm.waveInOpen.argtypes = (ctypes.c_void_p, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                 wintypes.DWORD)
    pass_buffer = (ctypes.c_void_p, ctypes.POINTER(_Buffer), wintypes.UINT)
    for name in ("waveInPrepareHeader", "waveInAddBuffer", "waveInUnprepareHeader"):
        getattr(winmm, name).argtypes = pass_buffer
    mono_16k = (ctypes.c_ushort * 9)(1, 1, RATE, 0, RATE * 2, 0, 2, 16, 0)  # WAVEFORMATEX
    devices, handle = winmm.waveInGetNumDevs(), ctypes.c_void_p()
    full = kernel32.CreateEventW(None, False, False, None)
    if winmm.waveInOpen(ctypes.byref(handle), 0xFFFFFFFF, mono_16k, full, None, 0x50000):  # tells by event
        kernel32.CloseHandle(full)
        raise OSError("Windows won't let me use the microphone." if devices else "There's no microphone on this PC.")
    size, memory = STEP * 2, []
    try:
        for _ in range(32):  # a second of room when the PC is busy
            sound = ctypes.create_string_buffer(size)
            memory.append((sound, _Buffer(ctypes.addressof(sound), size)))
        for _sound, buffer in memory:
            winmm.waveInPrepareHeader(handle, buffer, ctypes.sizeof(buffer))
            winmm.waveInAddBuffer(handle, buffer, ctypes.sizeof(buffer))
        winmm.waveInStart(handle)
        at, heard = 0, time.monotonic()
        # shortcut: like the loudness watcher, a new default microphone is noticed when one is plugged in or out
        while not stopped.is_set() and winmm.waveInGetNumDevs() == devices and time.monotonic() - heard < 2:
            kernel32.WaitForSingleObject(full, 100)
            while memory[at][1].flags & 1:  # done
                sound, buffer = memory[at]
                step, buffer.flags = sound.raw[:buffer.filled], buffer.flags & ~1
                if winmm.waveInAddBuffer(handle, buffer, ctypes.sizeof(buffer)) or len(step) < size:
                    return  # it was pulled out
                at, heard = (at + 1) % len(memory), time.monotonic()
                yield step
    finally:
        winmm.waveInReset(handle)
        for _sound, buffer in memory:
            winmm.waveInUnprepareHeader(handle, buffer, ctypes.sizeof(buffer))
        winmm.waveInClose(handle)
        kernel32.CloseHandle(full)


def _clean(stopped: threading.Event):
    """The same, the way Windows listens for its own voice control: what the PC is playing is taken out, and most of the noise.
    OSError where Windows can't do that."""
    ole32, winmm, pointer = ctypes.WinDLL("ole32"), ctypes.WinDLL("winmm"), ctypes.POINTER(ctypes.c_void_p)
    held, client = [], None

    def get(call, *asked) -> ctypes.c_void_p:
        thing = ctypes.c_void_p()
        if call(*asked, ctypes.byref(thing)):
            raise OSError("Windows can't clean up what this microphone hears.")
        held.append(thing)
        return thing

    ole32.CoInitializeEx(None, 0)
    try:
        devices = get(ole32.CoCreateInstance, ctypes.byref(_GUID.of("BCDE0395-E52F-467C-8E3D-C4579291692E")), None, 23,
                      ctypes.byref(_GUID.of("A95664D2-9614-4F35-A746-DE8DB63617E6")))
        device = get(_method(devices, 4, ctypes.c_int, ctypes.c_int, pointer), 1, 0)  # the default microphone
        client = get(_method(device, 3, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, pointer),
                     ctypes.byref(_GUID.of("726778CD-F60A-4EDA-82DE-E47610CD78AA")), 23, None)  # IAudioClient2
        speech, mono_16k = (ctypes.c_uint32 * 4)(16, 0, 9, 0), (ctypes.c_ushort * 9)(1, 1, RATE, 0, RATE * 2, 0, 2, 16, 0)
        if (_method(client, 16, ctypes.c_void_p)(speech)  # AudioCategory_Speech
                or _method(client, 3, ctypes.c_int, ctypes.c_ulong, ctypes.c_longlong, ctypes.c_longlong, ctypes.c_void_p, ctypes.c_void_p)(
                    0, 0x88000000, 10_000_000, 0, mono_16k, None)):  # a second of room when the PC is busy; it makes 16 kHz of it
            raise OSError("Windows can't clean up what this microphone hears.")
        sounds = get(_method(client, 14, ctypes.c_void_p, pointer), ctypes.byref(_GUID.of("C8ADBD64-E71E-48A0-A4DE-185C395CD317")))
        take = _method(sounds, 3, pointer, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_ulong), ctypes.c_void_p, ctypes.c_void_p)
        give_back = _method(sounds, 4, ctypes.c_uint32)
        _method(client, 10)()  # start
        data, count, flags, left = ctypes.c_void_p(), ctypes.c_uint32(), ctypes.c_ulong(), b""
        there, heard, still = winmm.waveInGetNumDevs(), None, 0
        began = time.monotonic()
        while not stopped.is_set() and winmm.waveInGetNumDevs() == there and time.monotonic() - (heard or began) < 2:
            got = take(ctypes.byref(data), ctypes.byref(count), ctypes.byref(flags), None, None)
            if got < 0:
                break  # it was pulled out
            if got or not count.value:  # nothing new yet
                stopped.wait(.01)
                continue
            left += bytes(count.value * 2) if flags.value & 2 else ctypes.string_at(data, count.value * 2)  # 2: Windows calls it silent
            give_back(count.value)
            heard = time.monotonic()
            while len(left) >= STEP * 2:
                step, left = left[:STEP * 2], left[STEP * 2:]
                if still is not None:
                    still = None if step.strip(b"\0") else still + 1
                    if still == MUTED - 20 and _sounds(stopped):  # nothing is left of a quiet room; that is no microphone that is switched off
                        step, still = b"\1" + step[1:], None
                yield step
        if heard is None and not stopped.is_set():
            raise OSError("The microphone doesn't answer.")
    finally:
        if client:
            _method(client, 11)()
        for thing in reversed(held):
            _method(thing, 2)()


def _sounds(stopped: threading.Event) -> bool:
    """Whether the microphone gives any sound at all when nothing is taken out."""
    try:
        return any(step.strip(b"\0") for step in islice(_record(stopped), 10))
    except OSError:
        return True


def microphone(stopped: threading.Event, patience: float = 8.0):
    """The default microphone, a step at a time, also after it was unplugged or changed.
    OSError when there is none, or it stays away."""
    worked = None  # when it last gave a sound
    while not stopped.is_set():
        for way in (_clean, _record):
            try:
                for step in way(stopped):
                    worked = time.monotonic()
                    yield step
                trouble = "The microphone doesn't answer."
                break
            except OSError as exc:
                trouble = str(exc)
                print(f"microphone: {way.__name__}: {trouble}")
        if not stopped.is_set() and (worked is None or time.monotonic() - worked > patience):
            raise OSError(trouble)
        stopped.wait(0.4)


# -- is somebody speaking? ------------------------------------------------------------------------------


def _loud(sound) -> float:
    """How loud a step is, in dBFS. Full scale is 0, a quiet room about -60."""
    return 10 * math.log10(float((sound * sound).mean()) + 1e-9)


class Detector:
    """Silero's voice detector when it is on this PC; else speech is what stands out from the usual noise."""

    def __init__(self, model: Path | None = None) -> None:
        import numpy
        found = find_spec("pysilero_vad")
        model = model or (Path(found.origin).parent / "models" / "silero_vad.onnx" if found else Path())
        self.np, self.net = numpy, None
        if model.is_file():
            import onnxruntime
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = options.inter_op_num_threads = 1
            self.net = onnxruntime.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
        self.floor, self.top = -50.0, -90.0  # dBFS: the usual noise, learned as it goes, and the loudest of the last while
        self.lift = 0.0  # dB that a quiet microphone is short of
        self.reset()

    def reset(self) -> None:
        self._memory = self.np.zeros((2, 1, 128), self.np.float32)
        self._tail = self.np.zeros(64, self.np.float32)  # the detector also wants the end of the step before

    def __call__(self, step: bytes, going: bool) -> tuple[bool, float]:
        """Whether somebody speaks in this step, and how loud it is, in dBFS. Easier to go on than to begin."""
        sound = self.np.frombuffer(step, self.np.int16).astype(self.np.float32) / 32768
        loud = _loud(sound)
        self.floor += (loud - self.floor) * (0.2 if loud < self.floor else 0.004)  # down fast, up slowly
        self.top = max(loud, self.top - 0.1)  # it fades by 3 dB a second
        # some microphones are far too quiet and can't be turned up: the net misses whole sentences below about -60 dBFS
        self.lift = max(0.0, min(40.0, -26 - self.top, -50 - self.floor))
        sound = sound * self.np.float32(10 ** (self.lift / 20))
        if not self.net:
            return loud > max(self.floor + (6 if going else 10), -52), loud
        said, self._memory = self.net.run(None, {
            "input": self.np.concatenate([self._tail, sound])[None], "state": self._memory,
            "sr": self.np.array(RATE, self.np.int64)})
        self._tail = sound[-64:]
        return float(said[0, 0]) > (0.35 if going else 0.5), loud


class Distance:
    """Tells you from a voice in the background that goes on and on, like a video: you are closer, so you are louder. It learns
    how loud from the sentences: yours were for her, the others were not."""

    APART = 4  # dB between two voices, or they can't be told apart

    def __init__(self) -> None:
        self.near = self.far = None  # how loud your voice gets, and theirs, in dBFS
        self._now, self._quiet = -99.0, 0
        self.clear()

    def __call__(self, voice: bool, loud: float) -> bool:
        """Whether somebody speaks in this step who is closer than the others."""
        self._now = max(loud, self._now - 1.5)  # it lasts through the soft sounds in a word
        self._quiet = 0 if voice else self._quiet + 1
        if self._quiet > 10 * SECOND:
            self.far = None  # the others have gone: you may speak softly again
        if self.far is None or self.near is not None and self.near - self.far < self.APART:
            return False
        return voice and self._now > (self.far + self.APART if self.near is None else (self.far + self.near) / 2)

    def add(self) -> None:
        """This step is one with voice in the sentence that goes on."""
        if self._count % 16 == 0:
            self._voice.append(-99.0)
        self._voice[-1], self._count = max(self._voice[-1], self._now), self._count + 1

    def top(self) -> float | None:
        """How loud the voice in this sentence gets, or the one that has most of it."""
        return sorted(self._voice)[(len(self._voice) - 1) // 2] if self._voice else None

    def clear(self) -> None:
        self._voice, self._count = [], 0  # the strongest moment in each half second with voice, and how many steps had it

    def learn(self, loud: float | None, yours: bool) -> None:
        if loud is None or not yours and self.near is not None and self.near - loud < self.APART:
            return  # that was you, but you spoke to somebody else
        known = self.near if yours else self.far
        new = loud if known is None else known + .5 * (loud - known)
        self.near, self.far = (new, self.far) if yours else (self.near, new)


# -- words ----------------------------------------------------------------------------------------------


def _sessions(home: Path) -> list:
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")  # nothing to burn between sentences
    return [onnxruntime.InferenceSession(str(home / f"{part}.int8.onnx"), options, providers=["CPUExecutionProvider"]) for part in PARTS]


def _pieces(home: Path) -> list[str]:
    return [line.rsplit(" ", 1)[0] for line in (home / "tokens.txt").read_text("utf-8").splitlines()]


class Reader:
    """NVIDIA's Parakeet TDT 0.6b v2: the sound of a sentence in, its words out. About 800 MB while it is open.
    `sure`: how sure it was of the words where it was least sure, 0 to 1."""

    def __init__(self, home: Path) -> None:
        import numpy
        self.np = numpy
        self.encoder, self.decoder, self.joiner = _sessions(home)
        self.pieces = _pieces(home)
        self.letters = [re.sub(r"[\W_]", "", piece).lower() for piece in self.pieces[:-1]] + [""]  # the last one is no piece at all
        self.bank = self._bank()
        self.window = numpy.pad(numpy.hanning(400), 56).astype(numpy.float32)

    def _bank(self, bins: int = 128, size: int = 512):
        """The mel filters the model was trained with (librosa's slaney scale)."""
        np = self.np

        def to_mel(hz):
            return np.where(hz < 1000, hz * 3 / 200, 15 + np.log(np.maximum(hz, 1e-9) / 1000) / (np.log(6.4) / 27))

        def to_hz(mel):
            return np.where(mel < 15, mel * 200 / 3, 1000 * np.exp((mel - 15) * np.log(6.4) / 27))
        edges = to_hz(np.linspace(0, to_mel(np.array(RATE / 2)), bins + 2))
        hz = np.linspace(0, RATE / 2, size // 2 + 1)
        up = (hz - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
        down = (edges[2:, None] - hz) / (edges[2:] - edges[1:-1])[:, None]
        return (np.maximum(0, np.minimum(up, down)) * (2 / (edges[2:] - edges[:-2]))[:, None]).astype(np.float32).T

    def _features(self, sound):
        np = self.np
        sound = np.append(sound[:1], sound[1:] - 0.97 * sound[:-1])
        frames = np.lib.stride_tricks.sliding_window_view(np.pad(sound, 256), 512)[::160] * self.window
        logs = np.log(np.abs(np.fft.rfft(frames)) ** 2 @ self.bank + 2 ** -24)
        return ((logs - logs.mean(0)) / (logs.std(0, ddof=1) + 1e-5)).T[None].astype(np.float32)

    def __call__(self, sound: bytes) -> str:
        np, blank = self.np, len(self.pieces) - 1
        heard = np.frombuffer(sound, np.int16).astype(np.float32)
        heard = self._features(heard / max(64.0, 2 * float(np.abs(heard).max())))  # as loud as the ones it learned from
        encoded, length = self.encoder.run(None, {"audio_signal": heard,
                                                  "length": np.array([heard.shape[2]], np.int64)})

        def follow(piece: int, state: list):
            out = self.decoder.run(None, {
                "targets": np.array([[piece]], np.int32), "target_length": np.array([1], np.int32),
                "states.1": state[0], "onnx::Slice_3": state[1]})
            return out[0], out[2:4]

        said, at, stuck, unsure = [], 0, 0, []
        guess, state = follow(blank, [np.zeros((2, 1, 640), np.float32)] * 2)
        while at < length[0]:
            scores = self.joiner.run(None, {"encoder_outputs": encoded[:, :, at:at + 1],
                                            "decoder_outputs": guess})[0].ravel()
            piece, skip = int(scores[:blank + 1].argmax()), int(scores[blank + 1:].argmax())
            if piece != blank:
                chances = np.exp(scores[:blank + 1] - scores[piece])
                chances /= chances.sum()
                if chances[piece] < SURE:
                    unsure.append((len(said), chances))
                said.append(piece)
                guess, state = follow(piece, state)
                stuck += 1
            if piece == blank or stuck >= 10:  # never for ever on one spot
                skip = max(1, skip)
            stuck = 0 if skip else stuck
            at += skip
        self.sure = 1.0
        for start, chances in unsure:  # "Discord" or "discord", a comma or none: that is no doubt
            rest = "".join(self.letters[piece] for piece in said[start:])
            self.sure = min(self.sure, float(sum(chance for chance, letters in zip(chances, self.letters) if rest.startswith(letters))))
        return "".join(self.pieces[piece] for piece in said).replace("\u2581", " ").strip()


class VietnameseReader:
    """viet-asr by dangvansam (Apache-2.0), a Zipformer: the same for Vietnamese. About 200 MB while it is open."""

    EAGER = 1.5  # it would rather leave a word out than be wrong; with this much less of that it gets more of them right

    def __init__(self, home: Path) -> None:
        self.encoder, self.decoder, self.joiner = _sessions(home)
        self.pieces = _pieces(home)

    def __call__(self, sound: bytes) -> str:
        import numpy as np

        from .fbank import fbank
        heard = fbank(np.frombuffer(sound, np.int16).astype(np.float32) / 32768, RATE / 2 - 400, whole=True)[None]
        encoded, length = self.encoder.run(None, {"x": heard, "x_lens": np.array([heard.shape[1]], np.int64)})

        def read(eager: float) -> str:
            said = [-1, 0]  # it always looks at the last two

            def follow():
                return self.decoder.run(None, {"y": np.array([said[-2:]], np.int64)})[0]
            guess = follow()
            for step in encoded[0, :length[0]]:
                scores = self.joiner.run(None, {"encoder_out": step[None], "decoder_out": guess})[0][0]
                scores[0] -= eager
                piece = int(scores.argmax())
                if piece > 2:  # the first three are nothing, or not known
                    said.append(piece)
                    guess = follow()
            return "".join(self.pieces[piece] for piece in said[2:])
        text = read(0) and read(self.EAGER)  # in a cough or a hum only the eager ones hear words
        text = re.sub(r"(?:<0x[0-9A-F]{2}>)+", lambda m: bytes.fromhex(re.sub("<0x|>", "", m[0])).decode("utf-8", "ignore"), text)
        return unicodedata.normalize("NFC", text.replace("\u2581", " ").strip())


class Careful(Eyes):
    """Qwen3-ASR 1.7B: half as many mistakes with an accent or noise, also because it is told what people say to a PC and what his
    apps and games are called. But it takes a second and more for a sentence. It runs on the processor, as the graphics card is
    for her hands, and needs 2 GB while the microphone is open."""

    TOLD = ("Somebody talks to {name}, the assistant on his PC, and tells her what to do. Words: open, close, search, play, pause, skip, click, press, "
            "scroll down, write, type, tell, send, turn on, turn off, mute, volume, brightness, full screen, tab, window, video, song, comments, "
            "file, folder, settings, dark mode, bot. Names: YouTube, Google, chess.com, Discord, Spotify, Steam, Notepad, Brave, Microsoft Edge, "
            "Settings, File Explorer, Calculator, Task Manager, Minecraft, Roblox, Photos, Paint, Wikipedia, Reddit, TikTok, Netflix, MrBeast, lofi")

    def __init__(self, command: list[str], apps=lambda: Windows().apps()) -> None:
        super().__init__(command, idle_seconds=86400)  # it is closed with the microphone
        self._apps, self._told, self._over, self._later = apps, "", False, 0.0  # `_told` is empty until it is ready

    @classmethod
    def find(cls) -> "Careful | None":
        engine, files = Eyes.find(), sorted((HOME / "careful").glob("*.gguf"))
        projector = next((file for file in files if "mmproj" in file.name), None)
        model = next((file for file in files if "mmproj" not in file.name), None)
        if not (engine and projector and model):
            return None
        return cls([engine.command[0], "-m", str(model), "--mmproj", str(projector), "--device", "none", "--no-mmproj-offload",
                    "-c", "2048", "-np", "1", "-t", "6", "--poll", "0", "--cache-ram", "0"])

    def open(self) -> None:
        """Get ready, which takes some seconds. Until then the first reading has to do, and for good when it fails."""
        def work() -> None:
            try:
                told = ", ".join((self.TOLD.replace("{name}", me()), *programs(self._apps())))
                if not self._over:
                    self.wake()
                    self._ask(bytes(RATE), told, 60)  # it remembers what it was told, so that this takes no time later
                    self._told = told
            except Exception:  # noqa: BLE001 - she hears without it
                if not self._over:
                    traceback.print_exc()
            if self._over:
                self.close()  # he hung up in the meantime
        threading.Thread(target=work, daemon=True).start()

    def close(self) -> None:
        self._over, self._told = True, ""
        super().close()

    def __call__(self, sound: bytes, wanted=lambda: True) -> str:
        """The words, or "" when it isn't ready, it fails, it is too slow or they aren't `wanted()` any more."""
        process = self._process
        if not self._told or time.monotonic() < self._later or not process or process.poll() is not None:
            return ""
        try:
            return self._ask(sound, self._told, max(PATIENT, .3 * len(sound) / RATE), wanted)
        except TimeoutError:
            self._later = time.monotonic() + BUSY
            return ""
        except Exception:  # noqa: BLE001 - whatever it is, she must not go deaf over it
            if not self._over:
                traceback.print_exc()
            return ""

    def _ask(self, sound: bytes, told: str, patience: float, wanted=lambda: True) -> str:
        import numpy as np
        heard, clip = np.frombuffer(sound, np.int16).astype(np.float32), io.BytesIO()
        with wave.open(clip, "wb") as out:
            out.setparams((1, 2, RATE, 0, "NONE", ""))
            out.writeframes((heard * (16000 / max(64.0, float(np.abs(heard).max())))).astype(np.int16).tobytes())
        audio = {"type": "input_audio", "input_audio": {"data": base64.b64encode(clip.getvalue()).decode(), "format": "wav"}}
        body = {"messages": [{"role": "system", "content": told}, {"role": "user", "content": [audio]}], "temperature": 0, "max_tokens": 150}
        line, end = http.client.HTTPConnection(self._url.removeprefix("http://"), timeout=patience), time.monotonic() + patience
        try:
            line.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
            while not select.select([line.sock], [], [], 0.03)[0]:
                if time.monotonic() > end:
                    raise TimeoutError
                if not wanted():
                    return ""  # and it stops, as the line is closed
            return json.load(line.getresponse())["choices"][0]["message"]["content"].strip()
        finally:
            line.close()


# -- listening --------------------------------------------------------------------------------------------


class Ears:
    """Listens from the moment it is made until close(). What it hears waits in `heard` as (what, value):
    "ready", "level" 0 to 1, "silent" when the microphone gives no sound at all, "began" (True when you cut in on a voice in
    the background), "words" (so far),
    "pause" (the words at a pause: maybe that was all), "said" (the whole sentence, "" when it
    was only noise) and "lost" (why)."""

    def __init__(self, home: Path, ignore=lambda: False, pause: float = 0.8,
                 source=microphone, detector=Detector, reader=Reader, careful=None) -> None:
        self.heard: queue.SimpleQueue = queue.SimpleQueue()
        self.ignore, self.pause = ignore, pause
        self._stopped, self._open, self._now = threading.Event(), threading.Event(), threading.Event()
        self._work: queue.SimpleQueue = queue.SimpleQueue()
        self._reading = True  # not before the model is there
        self._read = (0, 0, "")  # the sentence read last: its number, how much voice it had, its words
        self._careful = careful() if careful else None  # reads once more what the reader isn't sure of
        self._twice: tuple[int, int] | None = None  # what it is at, a number and how much voice, as long as anybody wants it
        self._begun = 0  # the number of the last sentence that began
        self.unsure = False  # whether some of the last words may be wrong, also after the second reading
        self.first = ""  # the first reading of them, when the second one was different: for the log
        self._far, self._tops = Distance(), (None, None)  # how loud the last sentence got, and the one that goes on
        self._threads = [threading.Thread(target=self._guard, args=(job, *more), daemon=True) for job, *more in
                         ((self._listen, source, detector), (self._understand, reader, home))]
        for thread in self._threads:
            thread.start()

    @staticmethod
    def there(home: Path) -> bool:
        return all((home / name).is_file() for name in (*(f"{part}.int8.onnx" for part in PARTS), "tokens.txt"))

    @classmethod
    def find(cls):
        """What starts listening in the language that is picked by then, or None when this PC has no speech model."""
        def start(**more) -> "Ears":
            if vietnamese() and cls.there(HOME / "vi"):
                return cls(HOME / "vi", reader=VietnameseReader, **more)
            return cls(HOME, careful=Careful.find, **more)
        return start if cls.there(HOME) and find_spec("numpy") and find_spec("onnxruntime") else None

    def finish(self) -> None:
        """Don't wait for the pause: he has said it all."""
        self._now.set()

    def learn(self, yours: bool, going: bool = False) -> None:
        """The last sentence was for her, or it was not; or the one that is still `going`."""
        self._far.learn(self._tops[going], yours)

    def close(self, wait: float = 0.0) -> None:
        self._stopped.set()
        self._open.set()  # nobody waits for the microphone any more
        self._work.put(None)
        if self._careful:
            self._careful.close()
        for thread in self._threads if wait else ():
            thread.join(wait)

    # -- threads -----------------------------------------------------------------------------------------

    def _guard(self, job, *more) -> None:
        try:
            job(*more)
        except OSError as exc:
            self.heard.put(("lost", str(exc)))
        except Exception:  # noqa: BLE001 - a broken model has errors of its own; without ears the talk is over
            traceback.print_exc()
            self.heard.put(("lost", "I can't hear on this PC right now."))

    def _listen(self, source, detector) -> None:
        detect, cut, far = detector(), Sentences(), self._far
        recent, closer, near = deque(maxlen=14), deque(maxlen=10), False  # the last steps, whether they were closer, and whether this sentence is
        number, asked, since, echo, level = 1, 0, 0, 0, 0.0
        silent = 0  # steps of nothing at all: not even noise
        for count, step in enumerate(source(self._stopped)):
            self._open.set()
            if self.ignore():
                if cut.going:
                    self.heard.put(("said", ""))  # cut off: nothing more comes of it
                if not echo:
                    detect.reset()
                    cut.forget()
                    far.clear()
                    closer.clear()
                    number, self._twice = number + 1, None
                echo = ECHO
                continue
            if echo:
                echo -= 1
                continue
            if silent is not None:
                sound = step.strip(b"\0")
                if sound and silent >= MUTED or not sound and silent == MUTED - 1:
                    self.heard.put(("silent", not sound))
                silent = None if sound else silent + 1
            voice, loud = detect(step, cut.going)
            level = max(level, min(1.0, (loud + detect.lift + 55) / 40))
            closer.append(far(voice, loud))
            near = near and cut.going
            if not near and sum(closer) >= ENOUGH:
                near = True
                if cut.going and len(cut.sound) > recent.maxlen:  # somebody else was speaking, and you cut in
                    cut.sound, cut.voiced, cut.quiet = list(recent), ENOUGH, 0
                    self._begun = number = number + 1
                    asked = since = 0
                    far.clear()
                    self.heard.put(("said", ""))
                    self.heard.put(("began", True))
            if count % 2:
                self.heard.put(("level", level))
                level = 0.0
            sentence, voiced, words = self._read
            # "So I went to the" isn't over yet: the model leaves out the full stop, and she waits longer
            open_end = (sentence, voiced) == (number, cut.voiced) and words[-1:] not in ("", ".", "?", "!")
            voice = closer[-1] if near else voice  # once you speak, only you count
            if voice:
                far.add()
            what = cut.feed(step, voice, self.pause * (2 if open_end else 1))
            recent.append(step)
            if what == "began":
                self._begun, asked, since = number, 0, 0
                self._now.clear()
                self.heard.put(("began", near))
            if not cut.going:
                continue
            twice = self._twice
            if twice and (cut.voiced > twice[1] if number == twice[0] else cut.quiet >= ECHO):
                self._twice = None  # he went on; or he has said something else since, and that may be "stop"
            since += 1
            self._tops = self._tops[0], far.top()
            sound = cut.sound[:-cut.quiet + 4 or None] if near and cut.quiet > 4 else cut.sound  # not what the others say in your pause
            if what == "ended" or self._now.is_set():
                self._tops = far.top(), None
                closer.clear()
                far.clear()
                self._work.put((number, cut.voiced, b"".join(sound), "said"))
                cut.clear()
                number += 1
            elif not self._reading and (cut.quiet >= ECHO and cut.voiced != asked or not cut.quiet and since >= AGAIN):
                # at a pause, maybe that was all of it; else the words so far, and with a minus these are never taken for the
                # whole sentence: the end of the last one is missing
                asked, since, self._reading = cut.voiced if cut.quiet else 0, 0, True
                self._work.put((number, asked or -cut.voiced, b"".join(sound), "pause" if asked else "words"))

    def _understand(self, reader, home: Path) -> None:
        read = reader(home)
        self._open.wait()
        self.heard.put(("ready", None))
        self._reading = False
        if self._careful:
            self._careful.open()
        doubt, better = False, ""  # whether the last reading may be wrong and nobody has looked again, and what came of that
        while (work := self._work.get()) and not self._stopped.is_set():
            number, voiced, sound, what = work
            if self._read[:2] != (number, voiced):  # else it was read while he paused
                words, better = read(sound), ""
                if word(words, working=True) and words[-1] not in ".?!":
                    words += "."  # "Stop" is all of it, she needn't wait for more
                self._read = number, voiced, words
                self.unsure = getattr(read, "sure", 1) < SURE
                doubt = (self.unsure and len(sound) <= SHORT and words  # and a word like "yes" counts at once
                         and not any(word(words, **{when: True}) for when in ("asked", "working", "stopped")))
            self._reading = False
            if doubt and what != "words" and self._careful and self._work.empty():  # else something newer waits
                doubt, self._twice = False, (number, voiced)
                if what == "pause":
                    self.heard.put(("words", words))
                better = self._careful(sound, lambda: self._twice)
                self._twice = None
                if what == "pause" and not better:
                    continue
            self.first = words if better and better != words else ""
            self.heard.put((what, better or words))
            if what == "said" and self._careful and self._begun > number:
                self.heard.put(("began", False))  # he is in the middle of the next one by now
