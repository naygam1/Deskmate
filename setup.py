"""Gets everything Deskmate needs into this folder and starts it. Start.cmd runs this. What is here already is not downloaded again.

    python setup.py            get what is missing, then open Deskmate
    python setup.py --only     get what is missing
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import winreg
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
DONE = RUNTIME / "done.json"  # the archives that are unpacked, and the Python parts that are in
MB = 1 << 20
CPP = "https://aka.ms/vc14/vc_redist.x64.exe"  # Microsoft's own link to the newest one

HUGGING = "https://huggingface.co/unsloth/gemma-4-12b-it-GGUF/resolve/fc034cfff751157913579611efad8462ac1be606/"
HEARING = "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/resolve/1ab9323565ddb038682214b292f588070a538ce2/"
VOICES = "https://huggingface.co/rhasspy/piper-voices/resolve/6f75de497640247e030d7607ac2a5fe335b6f8e9/en/"
VIETNAMESE = "https://huggingface.co/dangvansam/viet-asr/resolve/fe418359e096585707032c023cb4c0b0ff67f43e/int8/"
VIETNAMESE_VOICE = "https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Nano/resolve/58743fbdfbc6675cfdbe7b6f6d75489660cb16d9/"
LEARNING = "https://huggingface.co/KevinAHM/pocket-tts-onnx/resolve/58a6d00cf13d239b6748cb0769f35c580a8f606c/onnx/english_2026-04/"
LLAMA = "https://github.com/ggml-org/llama.cpp/releases/download/b11669/"


@dataclass(frozen=True)
class Part:
    what: str
    to: str      # the file it becomes, or for an archive the folder that it is unpacked into
    url: str
    size: int
    sum: str     # sha256
    take: tuple[str, ...] = ()  # of an archive, only the files with these names; ("*",) for all
    nvidia: bool = False


PARTS = [
    Part("AI model", "brain/gemma-4-12b-it-UD-Q3_K_XL.gguf", HUGGING + "gemma-4-12b-it-UD-Q3_K_XL.gguf", 6022684480, "30adc491834f9e57625331b5ae2a51d59a817458d6d9406eca4fd71ff88b9295"),
    Part("AI model, its eyes", "brain/mmproj-BF16.gguf", HUGGING + "mmproj-BF16.gguf", 175115840, "2e269f906eb15169ee9ce880ea649bd6d42d4964c21f8ede10d0d0efc738bcbb"),
    Part("AI engine", "engine", LLAMA + "llama-b11669-bin-win-vulkan-x64.zip", 32182350, "2c07574e7bde71321cb785282b20cc821e951132149eeceeea32ddebdbf0598e", ("*",)),
    Part("AI engine for NVIDIA", "engine", LLAMA + "llama-b11669-bin-win-cuda-12.4-x64.zip", 266582698, "c2da1f73ed176ae093ac5aceb978a7b167a16113f6d74c6789eeaee2135cb8dc", ("ggml-cuda.dll",), nvidia=True),
    Part("NVIDIA's own files for it", "engine", LLAMA + "cudart-llama-bin-win-cuda-12.4-x64.zip", 391443627, "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6", ("*",), nvidia=True),
    Part("Hearing", "ears/encoder.int8.onnx", HEARING + "encoder.int8.onnx", 652184296, "a32b12d17bbbc309d0686fbbcc2987b5e9b8333a7da83fa6b089f0a2acd651ab"),
    Part("Hearing, part 2", "ears/decoder.int8.onnx", HEARING + "decoder.int8.onnx", 7257753, "b6bb64963457237b900e496ee9994b59294526439fbcc1fecf705b31a15c6b4e"),
    Part("Hearing, part 3", "ears/joiner.int8.onnx", HEARING + "joiner.int8.onnx", 1739080, "7946164367946e7f9f29a122407c3252b680dbae9a51343eb2488d057c3c43d2"),
    Part("Hearing, its letters", "ears/tokens.txt", HEARING + "tokens.txt", 9384, "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d"),
    *(Part(f"Vietnamese hearing, part {n}", f"ears/vi/{name}", VIETNAMESE + name, size, sum) for n, (name, size, sum) in enumerate((
        ("encoder.int8.onnx", 72828389, "571b7801b887b1ec65630ef3adcf6c3fed610ccdaf4b8c4f8af9d2bbe558331d"),
        ("decoder.int8.onnx", 4478997, "7158b5a057fc56a03df5a95ebc5307d5a58bd67c3180b80c4068056104a9d41c"),
        ("joiner.int8.onnx", 4228494, "857ed7495ac0d7b109fe881a45ed56e0b54de279adc35c9364bfc721358f599a"),
        ("tokens.txt", 106912, "bcf511255ff5a63c6572885accac84265203fba0be304b7243cb912c3975d1e4")), 1)),
    Part("Chess engine", "engine/chess", "https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-windows-x86-64-universal.zip", 81431614,
         "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7", ("stockfish-windows-x86-64-universal.exe", "Copying.txt")),
    Part("Voice: Kristin", "voices/kristin.onnx", VOICES + "en_US/kristin/medium/en_US-kristin-medium.onnx", 63531379, "5849957f929cbf720c258f8458692d6103fff2f0e3d3b19c8259474bb06a18d4"),
    Part("Voice: Kristin, its notes", "voices/kristin.onnx.json", VOICES + "en_US/kristin/medium/en_US-kristin-medium.onnx.json", 4968, ""),
    Part("Voice: Bryce", "voices/bryce.onnx", VOICES + "en_US/bryce/medium/en_US-bryce-medium.onnx", 63531379, "dc9caa6c313199ffb5ac698b6e542fa6cba388aeaf2731e25262e33b9810aef1"),
    Part("Voice: Bryce, its notes", "voices/bryce.onnx.json", VOICES + "en_US/bryce/medium/en_US-bryce-medium.onnx.json", 4966, ""),
    Part("More voices", "voices/vctk.onnx", VOICES + "en_GB/vctk/medium/en_GB-vctk-medium.onnx", 76972979, "fc3d92d266b1a6c03af2a38215e0eee430ca7fb360f641d7c3dcb17c7670c0f3"),
    Part("More voices, their notes", "voices/vctk.onnx.json", VOICES + "en_GB/vctk/medium/en_GB-vctk-medium.onnx.json", 8061, ""),
    *(Part(f"Learning voices, part {n}", f"voices/own/{name}", LEARNING + name, size, sum) for n, (name, size, sum) in enumerate((
        ("flow_lm_main_int8.onnx", 76341079, "f9bd8106b79a0192c1c43399ab938fb24900a95c1c599870d75a884e99000116"),
        ("flow_lm_flow_int8.onnx", 9962530, "3dd781ee5abee9e195320bf0106bebd6372a852b3b36352524ee78b40554635d"),
        ("mimi_encoder.onnx", 39768446, "853e2ca623b8782d94c3745ec6133bfdff7ce33d9b11128bd29ea03f28d76e3d"),
        ("mimi_decoder_int8.onnx", 22684077, "3630450a3297a101792a6ac66619ebc70ab916b265e6220c2afaef8b1673f925"),
        ("text_conditioner_int8.onnx", 16388384, "24c0642bff11a4e1435c004d0c2aa6c68e093fadfa35f0f0dba849ac67f25ac3"),
        ("tokenizer.model", 59339, "d461765ae179566678c93091c5fa6f2984c31bbe990bf1aa62d92c64d91bc3f6"),
        ("bos_before_voice.npy", 4224, "f46edf4f7007b7ba4ea58831f49d003e59e167b4641c44bb3addfe9231a780b1"),
        ("bundle.json", 24381, "bab643150f437f37df080a710520ff39ed9ebd9a339f8ebdc739f7eddfc28b3f")), 1)),
    *(Part(f"Vietnamese voices, part {n}", f"voices/vi/{name}", VIETNAMESE_VOICE + name, size, sum) for n, (name, size, sum) in enumerate((
        ("config.json", 2927, "3762f1716fd8d7a1451ddf2e051c03b0a341e8adda4f1dbd0db0ae9777514e56"),
        ("constants.npz", 53448, "7c011938effe41687a9af85107a31a040dfcf0fb3d0f048ec10f4fb65c1a8829"),
        ("text_encoder.onnx", 26519943, "204f02cccae1f16ccb2d3840f05721a37fe250b82cbd456337a0ccb49615e4bf"),
        ("duration_predictor.onnx", 727809, "20fd7fa60006d0a48ee82e0451b3f920d2052588c083c756cce669f3947c0a68"),
        ("codec_decoder.onnx", 99319941, "b0ab15e7828a39d53679e25b1ba4ba415a61311307202a6323130b9e1cc3029d"),
        ("codec_encoder.onnx", 56419417, "195418031f190bf1c72dbfbed8490574754b346769180209a423a96c45caab98"),
        ("reference_encoder.onnx", 10778145, "6746906bfe857969a2b1b6e9091f1d4a19d9f04af4e187844021272dad4dcd3a"),
        ("speaker_encoder.onnx", 28303423, "a6ac6a63997761ae2997373e2ee1c47040854b4b759ea41ec48e4e42df0f4d73"),
        ("vector_estimator.onnx", 155132418, "c6c1d4398ca35d3ad1bd3f0459413d1b975d09e7f2f3a2b4493a7b92bbf6ce93")), 1)),  # last: once it is here, Vietnamese can be picked
    Part("Cutting out pictures", "brain/cutout.onnx", "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx", 176069933, "f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99"),
]


class Trouble(Exception):
    """Something to tell the user, in plain words."""


def sum_of(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def has_runtime() -> bool:
    """Microsoft's C++ runtime. The engine and the ears need it, and crash with one older than 14.40."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\X64") as key:
            return winreg.QueryValueEx(key, "Installed")[0] == 1 and winreg.QueryValueEx(key, "Minor")[0] >= 40
    except OSError:
        return False


def has_nvidia() -> bool:
    return (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvcuda.dll").is_file()


def missing(parts: list[Part], done: dict) -> list[Part]:
    """What isn't here yet. A file is there when it has its size: it only got its name after its sum was right."""
    def here(part: Part) -> bool:
        path = ROOT / part.to
        if part.take:
            return part.url in done.get("archives", []) and path.is_dir()
        return path.is_file() and path.stat().st_size == part.size
    return [part for part in parts if not here(part)]


def show(what: str, got: int, size: int, speed: float) -> None:
    share = got / size
    print(f"\r  {what:<27} [{'#' * round(share * 24):<24}] {share:4.0%}  {got / MB:6,.0f} of {size / MB:,.0f} MB  {speed / MB:5.1f} MB/s ", end="", flush=True)


def fetch(part: Part, target: Path) -> None:
    """Download to `target`. What a broken connection left is gone on with, and the file only gets its name when it is right."""
    target.parent.mkdir(parents=True, exist_ok=True)
    half, wrong = target.with_name(target.name + ".part"), 0
    for attempt in range(8):
        got = half.stat().st_size if half.is_file() else 0
        if got > part.size:
            half.unlink()
            got = 0
        try:
            if got < part.size:
                ask = urllib.request.Request(part.url, headers={"User-Agent": "Deskmate-setup", **({"Range": f"bytes={got}-"} if got else {})})
                with urllib.request.urlopen(ask, timeout=60) as answer:
                    if got and answer.status != 206:
                        got = 0  # it begins again
                    began, from_, last = time.monotonic(), got, 0.0
                    with half.open("ab" if got else "wb") as out:
                        while block := answer.read(MB):
                            out.write(block)
                            got += len(block)
                            if time.monotonic() - last > .3:
                                last = time.monotonic()
                                show(part.what, got, part.size, (got - from_) / max(last - began, .01))
            if got < part.size:
                raise OSError("it stopped halfway")
            print(f"\r  {part.what:<27} checking it...{'':<50}", end="", flush=True)
            if got == part.size and (not part.sum or sum_of(half) == part.sum):
                os.replace(half, target)
                print(f"\r  {part.what:<27} done{'':<60}")
                return
            half.unlink()  # not what it should be: once more from the start
            wrong += 1
            if wrong == 2:
                raise Trouble(f"{part.what}: the file at its address isn't the one that Deskmate was tested with, so it was not kept.\n  {part.url}")
            raise OSError("it arrived damaged")
        except (OSError, ValueError) as exc:  # URLError is an OSError
            if isinstance(exc, urllib.error.HTTPError) and exc.code in (401, 403, 404, 410):
                raise Trouble(f"{part.what}: the file isn't at its address any more ({exc.code}).\n  {part.url}") from exc
            if getattr(exc, "errno", None) == 28:
                raise Trouble("The drive is full.") from exc
            print(f"\n  The connection broke ({exc}). Trying again...")
            time.sleep(min(30, 2 ** attempt))
    raise Trouble(f"{part.what} could not be downloaded. Check the internet connection and run Start again: it goes on where it stopped.")


def unpack(archive: Path, folder: Path, take: tuple[str, ...]) -> None:
    """The wanted files of an archive, all straight into `folder` by their bare names."""
    folder.mkdir(parents=True, exist_ok=True)
    left = set(take) - {"*"}
    with zipfile.ZipFile(archive) as box:
        for item in box.infolist():
            name = PurePosixPath(item.filename.replace("\\", "/")).name
            if item.is_dir() or not ("*" in take or name in take):
                continue
            with box.open(item) as source, (folder / f"{name}.part").open("wb") as out:
                shutil.copyfileobj(source, out, MB)
            os.replace(folder / f"{name}.part", folder / name)
            left.discard(name)
    if left:
        raise Trouble(f"{archive.name} has no {', '.join(sorted(left))}.")


def python_parts(done: dict) -> None:
    """The Python packages, once for each version of the list."""
    wanted = ROOT / "requirements.txt"
    now = sum_of(wanted)
    if done.get("python") == now:
        return
    print("  Python parts")
    told = subprocess.run([sys.executable, "-I", "-m", "pip", "install", "--quiet", "--no-input", "--disable-pip-version-check", "--no-warn-script-location", "--only-binary", ":all:", "-r", str(wanted)])
    if told.returncode:
        raise Trouble("The Python parts could not be installed. Check the internet connection and run Start again.")
    done["python"] = now
    remember(done)


def remembered() -> dict:
    try:
        return json.loads(DONE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def outdated() -> bool:
    """Whether a newer version was unpacked over this one, and needs Python parts that aren't in yet."""
    done = remembered()
    return bool(done) and done.get("python") != sum_of(ROOT / "requirements.txt")


def remember(done: dict) -> None:
    RUNTIME.mkdir(exist_ok=True)
    half = DONE.with_suffix(".part")
    half.write_text(json.dumps(done, indent=1), encoding="utf-8")
    os.replace(half, DONE)


def running() -> bool:
    """Whether Deskmate is open: its files can't be changed then."""
    handle = ctypes.windll.kernel32.OpenMutexW(0x100000, False, "Local\\DeskmateDesktop")
    if handle:
        ctypes.windll.kernel32.CloseHandle(handle)
    return bool(handle)


def get_all() -> None:
    done = remembered()
    parts = missing([part for part in PARTS if has_nvidia() or not part.nvidia], done)
    if not parts and done.get("python") == sum_of(ROOT / "requirements.txt"):
        return
    if running():
        raise Trouble("Deskmate is open. Close it first (right-click the figure, then Close Deskmate), and run Start again.")
    if "onedrive" in str(ROOT).lower():
        raise Trouble("This folder is inside OneDrive, which would upload gigabytes of it. Move it to a normal folder, like C:\\Deskmate, and run Start there.")
    if not has_runtime():
        os.startfile(CPP)
        raise Trouble("Windows needs a small part by Microsoft first, the Visual C++ Runtime. Your browser is getting it now:\n"
                      f"  open the file, click Install, and then run Start again. If no download began: {CPP}")
    size = sum(part.size for part in parts)
    biggest = max((part.size for part in parts if part.take), default=0)  # an archive is there twice for a moment
    free = shutil.disk_usage(ROOT).free
    if free < size + 2 * biggest + 1500 * MB:
        raise Trouble(f"This drive needs {(size + 2 * biggest) / 1e9 + 1.5:.0f} GB free, and has {free / 1e9:.0f} GB. Move this folder to another drive, or make room.")
    if parts:
        print(f"  {size / 1e9:.1f} GB to download. This is only needed once. You can close this window and go on later.\n")
    python_parts(done)
    for part in parts:
        if not part.take:
            fetch(part, ROOT / part.to)
            continue
        archive = RUNTIME / "downloads" / part.url.rpartition("/")[2]
        if not (archive.is_file() and archive.stat().st_size == part.size):
            fetch(part, archive)
        print("  Unpacking it...")
        unpack(archive, ROOT / part.to, part.take)
        done.setdefault("archives", []).append(part.url)
        remember(done)
        archive.unlink()


def main() -> int:
    try:
        if sys.platform != "win32" or sys.getwindowsversion().build < 17763:
            raise Trouble("Deskmate needs Windows 10 or 11.")
        get_all()
    except Trouble as exc:
        print(f"\n\n  {exc}\n")
        return 1
    except OSError as exc:
        print(f"\n\n  A file could not be written: {exc}\n")
        return 1
    if "--only" not in sys.argv:
        print("\n  Opening Deskmate...")
        subprocess.Popen([str(Path(sys.executable).with_name("pythonw.exe")), "-I", str(ROOT / "Deskmate.pyw")], cwd=ROOT, close_fds=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
