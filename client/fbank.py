"""The sound of speech as numbers, the way Kaldi makes them: what the Vietnamese ears and the Vietnamese voices were taught with."""

from __future__ import annotations

from functools import lru_cache

import numpy as np

RATE = 16000  # steps of sound a second
_LENGTH, _STEP, _SIZE, _BINS = 400, 160, 512, 80
_WINDOW = (np.hanning(_LENGTH) ** .85).astype(np.float32)


@lru_cache(maxsize=2)
def _bank(top: float) -> np.ndarray:
    def mel(hz):
        return 1127 * np.log(1 + hz / 700)
    edges, at = np.linspace(mel(20), mel(top), _BINS + 2), mel(np.arange(_SIZE // 2 + 1) * RATE / _SIZE)
    up = (at - edges[:-2, None]) / (edges[1:-1] - edges[:-2])[:, None]
    down = (edges[2:, None] - at) / (edges[2:] - edges[1:-1])[:, None]
    bank = np.maximum(0, np.minimum(up, down))
    bank[:, -1] = 0
    return bank.astype(np.float32).T


def fbank(sound: np.ndarray, top: float = RATE / 2, whole: bool = False) -> np.ndarray:
    """[frames, 80] for sound at RATE between -1 and 1, up to `top` Hz. `whole`: also the edges, as if the sound went on in a mirror."""
    if whole:
        count = (len(sound) + _STEP // 2) // _STEP
        sound = np.pad(sound, (_LENGTH // 2 - _STEP // 2, _LENGTH), mode="symmetric")
    else:
        count = 1 + (len(sound) - _LENGTH) // _STEP
    frames = np.lib.stride_tricks.sliding_window_view(sound, _LENGTH)[::_STEP][:count]
    frames = frames - frames.mean(1, keepdims=True)
    frames = np.concatenate([frames[:, :1] * (1 - .97), frames[:, 1:] - .97 * frames[:, :-1]], 1) * _WINDOW
    return np.log(np.maximum(np.abs(np.fft.rfft(frames, _SIZE)) ** 2 @ _bank(top), np.finfo(np.float32).eps)).astype(np.float32)
