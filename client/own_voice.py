"""A voice learned from a recording, on the processor: Pocket TTS by Kyutai (CC BY 4.0), as the ONNX files KevinAHM made of it.

learn() turns some seconds of somebody speaking into a small file, speak() reads a text with it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import onnxruntime
import sentencepiece

RATE = 24000  # steps of sound a second, coming in and going out
SHORTEST, LONGEST = 4, 30  # seconds of speech in a recording: it needs so many, and doesn't listen to more
_LIVELY = 0.7  # how freely it speaks: 0 is flat, 1 is wild


def speech(sound: np.ndarray) -> np.ndarray:
    """Only the speech in a recording: nothing around it, short pauses, always equally loud. ValueError in words for the user."""
    step = RATE // 50
    frames = sound[:len(sound) // step * step].reshape(-1, step)
    loud = np.sqrt((frames ** 2).mean(1)) if len(frames) else np.zeros(1)
    talks = loud > max(.002, .12 * np.quantile(loud, .95))
    if talks.sum() < SHORTEST * 50:
        raise ValueError(f"There isn't enough talking in that. I need at least {SHORTEST} seconds, and 10 to 30 are best.")
    level = np.sqrt((frames[talks] ** 2).mean())
    near = np.convolve(talks, np.ones(15), "same") > 0  # with a seventh of a second on both sides
    kept, talks, most = frames[near], talks[near], LONGEST * 50
    if len(kept) > most:  # it ends in a pause, not in the middle of a word
        pauses = np.flatnonzero(~talks[:most])
        kept = kept[:pauses[-1] + 1 if len(pauses) and pauses[-1] > most // 2 else most]
    return np.clip(kept.reshape(-1) * .1 / level, -1, 1)


class OwnVoice:
    def __init__(self, home: Path) -> None:
        self.home, self.about = home, json.loads((home / "bundle.json").read_text(encoding="utf-8"))
        self._words = sentencepiece.SentencePieceProcessor(model_proto=(home / "tokenizer.model").read_bytes())
        self._text, self._main, self._flow, self._sound = map(self._open, (
            "text_conditioner_int8", "flow_lm_main_int8", "flow_lm_flow_int8", "mimi_decoder_int8"))
        self._known: dict[tuple, dict] = {}  # the voices used so far, ready to speak

    def _open(self, name: str) -> onnxruntime.InferenceSession:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = 4, 1  # many small steps: more threads only wait for each other
        return onnxruntime.InferenceSession(self.home.joinpath(f"{name}.onnx").read_bytes(), options, ["CPUExecutionProvider"])

    @staticmethod
    def _fresh(parts: list[dict]) -> dict:
        fill = {"nan": np.nan, "ones": 1}
        return {part["input_name"]: np.full(part["shape"], fill.get(part["fill"], 0), part["dtype"]) for part in parts}

    def _step(self, sequence, words, state: dict) -> tuple:
        """One step of the speaker. `state` is what it has said and heard so far, and is brought up to date."""
        said, end, *new = self._main.run(None, {"sequence": sequence, "text_embeddings": words, **state})
        for part in self.about["flow_lm_state_manifest"]:
            state[part["input_name"]] = new[part["index"]]
        return said, end[0][0]

    def learn(self, sound: np.ndarray) -> np.ndarray:
        """What it needs to know of a voice, from a recording (one channel, RATE, between -1 and 1)."""
        found = self._open("mimi_encoder").run(None, {"audio": speech(sound).astype(np.float32).reshape(1, 1, -1)})[0]
        return found.reshape(1, -1, found.shape[-1])

    def _ready(self, file: Path) -> dict:
        key = (str(file), file.stat().st_mtime_ns)
        if key not in self._known:
            voice, state = np.load(file).astype(np.float32), self._fresh(self.about["flow_lm_state_manifest"])
            self._step(np.zeros((1, 0, self.about["latent_dim"]), np.float32), np.concatenate([np.load(self.home / "bos_before_voice.npy").astype(np.float32), voice], 1), state)
            self._known[key] = state
        return dict(self._known[key])

    def _pieces(self, text: str) -> list[str]:
        """The text in pieces that can be said in one go, cut where there is a pause anyway."""
        pieces = [""]
        for part in re.findall(r".+?(?:[.!?…,;:](?=\s)|$)\s*", text):
            if pieces[-1] and len(self._words.encode(pieces[-1] + part)) > self.about["max_token_per_chunk"]:
                pieces.append("")
            pieces[-1] += part
        return pieces

    def speak(self, text: str, file: Path) -> np.ndarray:
        """The text in the voice of `file` (from learn), as sound between -1 and 1."""
        return np.concatenate([self._say(piece, file) for piece in self._pieces(text)])

    def _say(self, text: str, file: Path) -> np.ndarray:
        state, size = self._ready(file), self.about["latent_dim"]
        text = " ".join(text.replace(";", ",").split())
        text = text[0].upper() + text[1:] + ("." if text[-1].isalnum() else "")
        words = np.array([self._words.encode(text)], np.int64)
        heard = self._text.run(None, {"token_ids": words})[0].reshape(1, words.shape[1], -1)
        self._step(np.zeros((1, 0, size), np.float32), heard, state)
        nothing, last, frames, end = np.zeros((1, 0, heard.shape[-1]), np.float32), np.full((1, 1, size), np.nan, np.float32), [], None
        for n in range(int((words.shape[1] / 3 + 2) * self.about["frame_rate"])):
            said, over = self._step(last, nothing, state)
            if over > -4 and end is None:
                end = n + (self.about.get("model_recommended_frames_after_eos") or (5 if len(text.split()) <= 4 else 3))
            if end is not None and n >= end:
                break
            start = np.random.normal(0, _LIVELY ** .5, (1, size)).astype(np.float32)
            last = (start + self._flow.run(None, {"c": said, "s": np.zeros((1, 1), np.float32), "t": np.ones((1, 1), np.float32), "x": start})[0]).reshape(1, 1, size)
            frames.append(last)
        state, sound = self._fresh(self.about["mimi_state_manifest"]), []
        for n in range(0, len(frames), 12):
            part, *new = self._sound.run(None, {"latent": np.concatenate(frames[n:n + 12], 1), **state})
            sound.append(part.reshape(-1))
            for one in self.about["mimi_state_manifest"]:
                state[one["input_name"]] = new[one["index"]]
        return np.concatenate(sound)
