# Deskmate

A character of your own on your Windows desktop. It talks with you, out loud if you like, remembers what you tell it, reminds you of
things, looks at your screen when you ask it to, and can use your PC for you. You decide who it is: its name, its character, its
picture and its voice.

The AI runs on your own graphics card. There is no account and nothing to pay, and what you say and show stays on your PC.

![The window, with the four characters it comes with](docs/window.png)

## What you need

- Windows 10 or 11 (64-bit)
- A graphics card with 8 GB of memory. It was picked to fit an NVIDIA RTX 3070; other cards with 8 GB should do too.
- 11 GB of free space

## Install it

1. [Download the zip](https://github.com/naygam1/Deskmate/archive/refs/heads/main.zip).
2. Right-click it, choose **Extract All**, and pick a normal folder like `C:\Deskmate`. Not a OneDrive folder: it would upload all of it.
3. Open the new folder and double-click **Start**. If Windows says it protected your PC, click **More info**, then **Run anyway**.

The first time it downloads about 8 GB, once. You can close the window and go on later: it continues where it stopped. After that,
open Deskmate with the shortcut on your desktop.

If it says that Windows needs a part by Microsoft first, install that and run Start again.

## Make your own character

Open **Characters** and click **New character**, or change one that is there.

- **Who is it? How does it talk?** Write it the way you would tell a friend. The box *Things it would say* shapes it the most.
- **Picture:** any picture you like. It can cut out the background, so that the character stands free on your desktop.
- **Voice:** pick a ready-made one and change how high and how fast it speaks. Or click **Learn a voice from a recording** and choose
  10 to 30 seconds of one person talking, clearly and without music (MP3, M4A or WAV). It learns the voice in seconds, on your PC, and
  doesn't keep the recording. Use your own voice, or ask the person first.

## Good to know

| Keys | |
|---|---|
| Ctrl+Alt+V | Talk out loud |
| Ctrl+Alt+C | Control mode: say or type what it should do on your PC. Esc twice, or "stop", ends it at once |
| Ctrl+Alt+A | Ask something from anywhere |
| Ctrl+Alt+X | Your microphone off and on |
| Ctrl+Alt+M | Its voice off and on |
| Ctrl+Alt+H | Hide the character, or bring it back |

- It speaks and understands English.
- It asks for the graphics card only while you use it, and gives the memory back after a while. Close it before a big game if that
  stutters.
- Everything of yours is in the folder `data`: chats, memories, characters. To move to another folder or PC, take the whole folder along
  and run Start there.
- **Update:** download the zip again and extract it over the old folder. `data` stays as it is.
- **Remove:** switch off *Start with Windows* in the settings, close Deskmate, then delete the folder and the two shortcuts (desktop and
  Start menu).
- **Something doesn't work?** `data\client.log` and `data\server.log` say why. They stay on your PC, and can hold words you said.

## What it is made of

Start downloads these from their makers:

- [Gemma 4 12B](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF) by Google, made smaller by Unsloth (Apache 2.0): the AI
- [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT): runs it
- [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) by NVIDIA (CC BY 4.0), as
  [files by csukuangfj](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8), and
  [Silero VAD](https://github.com/snakers4/silero-vad) (MIT): hear you
- [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL 3) with the [voices](https://huggingface.co/rhasspy/piper-voices) Kristin and
  Bryce (public domain) and VCTK (CC BY 4.0): speaks
- [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) by Kyutai (CC BY 4.0), as
  [files by KevinAHM](https://huggingface.co/KevinAHM/pocket-tts-onnx): speaks with a voice it learned
- [Stockfish](https://github.com/official-stockfish/Stockfish) (GPL 3): its chess moves
- [anime-segmentation](https://github.com/SkyTNT/anime-segmentation) by SkyTNT (Apache 2.0), through
  [rembg](https://github.com/danielgatis/rembg): cuts out pictures
- [Python](https://github.com/astral-sh/python-build-standalone) and the packages in `requirements.txt`

`client/lib/WebView2Loader.dll` is by Microsoft; its licence lies beside it. `deskmate_ui.dll` is built from `rust/`.
