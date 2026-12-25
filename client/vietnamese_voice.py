"""Vietnamese voices, on the processor: VieNeu-TTS v3 Nano by Pham Nguyen Ngoc Bao (Apache-2.0), as its ONNX files.

A voice is a row of numbers: 192 for who speaks and 50 x 256 for how. Some come along in vietnamese_voices.npz, learn() makes one
out of some seconds of somebody speaking. speak() reads a text with it.
"""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

import numpy as np
import onnxruntime
from fbank import RATE as LOW_RATE, fbank
from own_voice import RATE, speech
from sea_g2p import SEAPipeline

VOICES = Path(__file__).with_name("vietnamese_voices.npz")
ROUNDS, FIRM = 16, 3.0  # in so many rounds noise becomes speech, and how firmly that follows the text and the voice
LONGEST = 200  # letters said in one go: it was never taught more than 15 seconds
HEARD = 5  # seconds of a recording from which it takes how somebody speaks


class VietnameseVoice:
    def __init__(self, home: Path) -> None:
        self.home, self.about = home, json.loads((home / "config.json").read_text(encoding="utf-8"))
        with np.load(home / "constants.npz") as known:
            self._known = {name: known[name].astype(np.float32) for name in known.files}
        self._read, self._letters = SEAPipeline(lang="vi"), self.about["vocab"]
        self._text, self._length, self._move, self._sound = map(self._open, ("text_encoder", "duration_predictor", "vector_estimator", "codec_decoder"))
        self._nobody = self._heard([], self._known["null_style"][None]), self._known["null_spk"][None], self._known["null_style"][None]

    def _open(self, name: str) -> onnxruntime.InferenceSession:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = max(1, (os.cpu_count() or 2) // 2)
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        return onnxruntime.InferenceSession(self.home.joinpath(f"{name}.onnx").read_bytes(), options, ["CPUExecutionProvider"])

    def _heard(self, ids: list[int], how: np.ndarray) -> dict:
        ids = np.array([[self.about["bos_id"], *ids, self.about["eos_id"]]], np.int64)
        return {"ctx": self._text.run(None, {"ids": ids, "style": how})[0], "ctx_mask": ids != self.about["pad_id"]}

    def speak(self, text: str, voice: np.ndarray, slower: float = 1.0) -> np.ndarray:
        """The text in this voice, as sound between -1 and 1."""
        if len(text) > LONGEST and " " in text.strip():
            cuts = [m.end() for m in re.finditer(r"[,;:–—] ", text)] or [m.end() for m in re.finditer(r"\S ", text)]
            cut = min(cuts, key=lambda at: abs(at - len(text) / 2))
            if text[:cut].strip() and text[cut:].strip():
                return np.concatenate([self.speak(part, voice, slower) for part in (text[:cut], text[cut:])])
        voice = voice.astype(np.float32)
        who, how = voice[None, :192], voice[192:].reshape(1, 50, 256)
        said = self._heard([self._letters[letter] for letter in self._read.run(text, punc_norm=True) if letter in self._letters], how)
        seconds = min(30, math.exp(float(self._length.run(None, {**said, "spk": who})[0].ravel()[0])) * slower)
        x = np.random.standard_normal((1, self.about["latent_dim"] * self.about["group"], max(2, round(seconds * self.about["flow_fps"])))).astype(np.float32)
        nobody, no_one, no_how = self._nobody
        for n in range(ROUNDS):
            now = {"x": x, "t": np.array([n / ROUNDS], np.float32)}
            to = self._move.run(None, {**now, **said, "spk": who, "style": how})[0]
            away = self._move.run(None, {**now, **nobody, "spk": no_one, "style": no_how})[0]
            x = x + (away + FIRM * (to - away)) / np.float32(ROUNDS)
        return np.clip(self._sound.run(None, {"x": x})[0].reshape(-1), -1, 1)

    def learn(self, sound: np.ndarray) -> np.ndarray:
        """The voice in a recording (one channel, RATE, between -1 and 1). ValueError in words for the user."""
        sound = speech(sound).astype(np.float32)
        steps = len(sound) * LOW_RATE // RATE
        low = np.fft.irfft(np.fft.rfft(sound)[:steps // 2 + 1], steps) * steps / len(sound)
        seen = fbank(low.astype(np.float32))
        who = self._open("speaker_encoder").run(None, {"input": (seen - seen.mean(0))[None]})[0][0]
        coder, group = self._open("codec_encoder"), self.about["group"]
        z = coder.run(None, {coder.get_inputs()[0].name: sound[None, None, :HEARD * RATE]})[0]
        z = (z - self._known["latent_mean"][:, None]) / self._known["latent_std"][:, None] * self._known["latent_scale"]
        z = np.pad(z, ((0, 0), (0, 0), (0, -z.shape[2] % group)))
        z = z.reshape(1, z.shape[1], -1, group).transpose(0, 1, 3, 2).reshape(1, z.shape[1] * group, -1)
        z = z[:, :, :min(int(HEARD * self.about["flow_fps"]), self.about["ref_max_frames"])].astype(np.float32)
        how = self._open("reference_encoder").run(None, {"ref": z, "ref_mask": np.ones((1, z.shape[2]), bool)})[0]
        return np.concatenate([who.ravel(), how.ravel()])
