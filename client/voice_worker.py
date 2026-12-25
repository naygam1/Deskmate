"""Speech generator, in a process of its own: python voice_worker.py <folder of Piper voices>

Reads one JSON request per line on stdin ({"text", "out", "voice", "pitch", "pace"}, or {"learn", "out"} for a new voice out of a recording)
and answers on stdout with lines starting "@@".
Nothing listens on the network. It ends when the app closes its input.
"""

import base64
import json
import os
import sys
import wave
from pathlib import Path


def main() -> int:
    import numpy as np
    import piper_tts
    from piper_tts import PiperVoice, SynthesisConfig

    home, replies, loaded = Path(sys.argv[1]).resolve(), sys.stdout, {}
    os.chdir(Path(piper_tts.__file__).parent)  # its espeak part can't open a path with letters like \u1ea1, but a relative one works
    sys.stdout = sys.stderr  # keep library chatter out of the replies

    def own():
        """What speaks with learned voices, once somebody has one."""
        if "own" not in loaded:
            from own_voice import OwnVoice
            loaded["own"] = OwnVoice(home / "own")
        return loaded["own"]

    def answer(**data):
        replies.write("@@" + json.dumps(data) + "\n")
        replies.flush()

    answer(ready=True)
    for line in sys.stdin:
        try:
            request = json.loads(line)
            out = Path(request["out"])
            part = out.with_suffix(".part")
            if "learn" in request:
                voice = own().learn(np.frombuffer(base64.b64decode(request["learn"]), np.int16) / 32768)
                with part.open("wb") as file:
                    np.save(file, voice.astype(np.float16))
                part.replace(out)
                answer(ok=True)
                continue
            if "|" in request["voice"]:  # a learned one: its file, and since when it is like that
                sound = own().speak(request["text"], Path(request["voice"].partition("|")[0]))
                with wave.open(str(part), "wb") as clip:
                    clip.setparams((1, 2, 24000, 0, "NONE", ""))
                    clip.writeframes((sound / max(.1, np.abs(sound).max()) * 32767).astype(np.int16).tobytes())
                part.replace(out)
                answer(ok=True)
                continue
            name, _, who = request["voice"].partition(":")
            voice = loaded.get(name) or loaded.setdefault(name, PiperVoice.load(str(home / f"{name}.onnx"), espeak_data_dir="espeak-ng-data"))
            pitch, usual = request["pitch"], voice.config.length_scale
            # spoken slower and played faster by the same share: higher, in the same time
            how = SynthesisConfig(speaker_id=int(who) if who else None, length_scale=usual * pitch / request["pace"])
            with wave.open(str(part), "wb") as clip:
                for n, chunk in enumerate(voice.synthesize(request["text"], how)):
                    if not n:
                        clip.setparams((chunk.sample_channels, chunk.sample_width, round(chunk.sample_rate * pitch), 0, "NONE", ""))
                    clip.writeframes(chunk.audio_int16_bytes)
            part.replace(out)  # never leave half a file in the cache
            answer(ok=True)
        except Exception as exc:  # noqa: BLE001 - report it and keep serving
            answer(ok=False, error=str(exc)[:300] if type(exc) is ValueError else f"{type(exc).__name__}: {exc}"[:300])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
