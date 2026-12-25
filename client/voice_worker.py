"""Speech generator, in a process of its own: python voice_worker.py <folder of Piper voices>

Reads one JSON request per line on stdin ({"text", "out", "voice", "pitch", "pace"}, or {"learn", "out"} for a new voice out of a recording)
and answers on stdout with lines starting "@@". A Vietnamese voice is called "vi:<name>", a learned one is a file: <file>|<since when>.
Nothing listens on the network. It ends when the app closes its input.
"""

import base64
import json
import os
import sys
import wave
from pathlib import Path


SAMPLE = ("Hello there! It is good to hear from you again, I was just thinking about our plans for the weekend. "
          "We could go to the market in the morning, buy some fruit, and cook something nice together in the evening.")


def main() -> int:
    import numpy as np
    import piper_tts
    from piper_tts import PiperVoice, SynthesisConfig

    home, replies, loaded = Path(sys.argv[1]).resolve(), sys.stdout, {}
    os.chdir(Path(piper_tts.__file__).parent)  # its espeak part can't open a path with letters like \u1ea1, but a relative one works
    sys.stdout = sys.stderr  # keep library chatter out of the replies

    def own():
        """What speaks English with learned voices, once somebody has one."""
        if "own" not in loaded:
            from own_voice import OwnVoice
            loaded["own"] = OwnVoice(home / "own")
        return loaded["own"]

    def vietnamese():
        if "vi" not in loaded:
            from vietnamese_voice import VietnameseVoice
            loaded["vi"] = VietnameseVoice(home / "vi")
        return loaded["vi"]

    def keep(voice, file):
        """In one go, so that there is never half a voice."""
        part = file.with_suffix(".part")
        with part.open("wb") as out:
            np.save(out, voice.astype(np.float16))
        part.replace(file)

    def in_vietnamese(name):
        """The numbers of this voice. For one that was learned before there was Vietnamese, they are taken from what it says in English."""
        if name not in loaded:
            if name.startswith("vi:"):
                from vietnamese_voice import VOICES
                with np.load(VOICES) as all_:
                    loaded[name] = all_[name[3:]]
            else:
                file = Path(name.partition("|")[0])
                if not file.is_file():
                    keep(vietnamese().learn(own().speak(SAMPLE, file.with_name(file.name.replace(".vi.", ".")))), file)
                loaded[name] = np.load(file)
        return loaded[name]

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
                heard = np.frombuffer(base64.b64decode(request["learn"]), np.int16) / 32768
                keep(own().learn(heard), out)
                if (home / "vi").is_dir():
                    keep(vietnamese().learn(heard), out.with_suffix(".vi.npy"))
                answer(ok=True)
                continue
            name, pitch = request["voice"], request.get("pitch", 1)
            if name.startswith("vi:") or "|" in name:
                file = Path(name.partition("|")[0])
                sound = (vietnamese().speak(request["text"], in_vietnamese(name), pitch / request.get("pace", 1)) if name.startswith("vi:") or ".vi." in file.name
                         else own().speak(request["text"], file))
                with wave.open(str(part), "wb") as clip:
                    clip.setparams((1, 2, round(24000 * pitch), 0, "NONE", ""))
                    clip.writeframes((sound / max(.1, np.abs(sound).max()) * 32767).astype(np.int16).tobytes())
                part.replace(out)
                answer(ok=True)
                continue
            name, _, who = request["voice"].partition(":")
            voice = loaded.get(name) or loaded.setdefault(name, PiperVoice.load(str(home / f"{name}.onnx"), espeak_data_dir="espeak-ng-data"))
            usual = voice.config.length_scale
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
