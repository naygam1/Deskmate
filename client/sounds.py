"""What an alarm sounds like, and playing it beside her voice.

winsound plays one sound per program and her voice needs it, so this goes through Windows' older media commands.
A sound is bars of four seconds: it starts soft, grows louder bar by bar, and goes on with the loud ones at its end.
"""

from __future__ import annotations

import ctypes
import math
import os
import threading
import wave
from array import array
from pathlib import Path

RATE, BAR, SOFT, LOUD = 22050, 4, 7, 2  # samples a second, seconds in a bar, bars that grow, bars at full strength

# when it is struck in the bar, how high (Hz), how hard
CHIME = ((0, 523.3, 1), (.3, 659.3, .9), (.6, 784, .85), (.9, 1046.5, .8), (2.2, 784, .5), (2.6, 659.3, .45))
BELLS = ((0, 440, 1), (2, 349.2, 1))
PULSE = tuple((group * 4 / 3 + beat * .19, 587.3 if beat < 2 else 784, 1) for group in range(3) for beat in range(3))
# the tones in one strike: how many times the pitch, how strong, how long until it has faded (seconds)
NAMES = {"chime": (CHIME, ((1, 1, .8), (2, .32, .45), (3, .12, .25), (4.2, .05, .12))),
         "bells": (BELLS, ((.5, .3, 1.5), (1, .7, 1.1), (1.2, .4, .9), (1.5, .22, .7), (2, .45, .7), (2.67, .16, .4), (4.1, .07, .2))),
         "pulse": (PULSE, ((1, 1, .1), (2, .22, .07), (3, .07, .04)))}

AGAIN = 3  # seconds until an alarm that can't be played is tried again
broken = False  # the last sound couldn't be played: ring the PC's own bell
_halt = threading.Event()


def _bar(name: str) -> list[float]:
    """One bar at full strength. What still sounds at its end goes on at its start, so bars join up."""
    strikes, tones = NAMES[name]
    bar = [0.0] * (RATE * BAR)
    for at, pitch, hard in strikes:
        start = int(at * RATE)
        for ratio, share, fade in tones:
            turn, less, level = math.tau * pitch * ratio / RATE, math.exp(-1 / (fade * RATE)), hard * share
            for n in range(int(min(BAR, 6 * fade) * RATE)):
                level *= less
                bar[(start + n) % len(bar)] += level * min(1.0, n / 200) * math.sin(turn * n)
    top = 28000 / max(map(abs, bar))
    return [value * top for value in bar]


def make(path: Path) -> None:
    """Write the sound a file is named after."""
    bar, grown = _bar(path.stem), array("h")
    gain, step = .05, .05 ** (-1 / (SOFT * RATE * BAR))
    for _ in range(SOFT):
        for value in bar:
            gain *= step
            grown.append(int(value * gain))
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{threading.get_ident()}.part")
    with wave.open(str(part), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", ""))
        file.writeframes(grown.tobytes() + array("h", map(int, bar)).tobytes() * LOUD)
    os.replace(part, path)


def make_all(folder: Path) -> None:
    for name in NAMES:
        if not (folder / f"{name}.wav").is_file():
            make(folder / f"{name}.wav")


def _tell(command: str) -> None:
    code = ctypes.windll.winmm.mciSendStringW(command, None, 0, None)
    if code:
        raise OSError(f"Windows answered {code} to {command.split()[0]}")


def _run(path: Path, loop: bool, halt: threading.Event) -> None:
    """An alarm goes on trying until it is heard: just after sleep there may be no speakers yet, and headphones come and go."""
    global broken
    loud, tries = SOFT * BAR, 0
    start, end = (0, (SOFT + LOUD) * BAR) if loop else (loud, loud + BAR)
    while not halt.is_set():
        name = f"mate{threading.get_ident()}x{tries}"
        try:
            if tries == 1 or not path.is_file():  # it may be the file that is broken
                make(path)
            _tell(f'open "{path}" type waveaudio alias {name}')  # belongs to this thread, and so does everything below
            try:
                _tell(f"set {name} time format milliseconds")
                while not halt.is_set():
                    _tell(f"play {name} from {start * 1000} to {end * 1000}")
                    broken = False
                    if halt.wait(end - start) or not loop:
                        return
                    start = loud
            finally:
                _tell(f"close {name}")
        except Exception as exc:  # noqa: BLE001 - whatever it was, an alarm must not stay silent
            if not (broken and tries):
                print(f"sounds: {path.name}: {exc}")
            broken = True
            if not loop:
                return
            tries += 1
            halt.wait(AGAIN)


def play(path: Path, loop: bool = False) -> None:
    """Play one of the sounds without waiting for it: once as it is, or looped, growing louder until stop()."""
    global _halt
    stop()
    _halt = threading.Event()
    threading.Thread(target=_run, args=(path, loop, _halt), daemon=True).start()


def stop() -> None:
    _halt.set()
