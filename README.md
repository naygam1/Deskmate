# Deskmate

A character of your own on your Windows desktop. It talks with you in English or Vietnamese, out loud if you like, remembers what you tell
it, reminds you of things, looks at your screen when you ask it to, and can use your PC for you. You decide who it is: its name, its
character, its picture and its voice. It also comes along on your Android phone.

The AI runs on your own graphics card. There is no account and nothing to pay, and what you say and show stays on your PC.

![The window, with the four characters it comes with](docs/window.png)

## What you need

- Windows 10 or 11 (64-bit)
- A graphics card with 8 GB of memory. It was picked to fit an NVIDIA RTX 3070; other cards with 8 GB should do too.
- 12 GB of free space

## Install it

1. [Download the zip](https://github.com/naygam1/Deskmate/releases/latest/download/Deskmate.zip).
2. Right-click it, choose **Extract All**, and pick a normal folder like `C:\Deskmate`. Not a OneDrive folder: it would upload all of it.
3. Open the new folder and double-click **Start**. If Windows says it protected your PC, click **More info**, then **Run anyway**.

The first time it downloads about 8.6 GB, once. You can close the window and go on later: it continues where it stopped. After that,
open Deskmate with the shortcut on your desktop.

If it says that Windows needs a part by Microsoft first, install that and run Start again.

## Make your own character

Open **Characters** and click **New character**, or change one that is there.

- **Who is it? How does it talk?** Write it the way you would tell a friend. The box *Things it would say* shapes it the most.
- **Picture:** any picture you like. It can cut out the background, so that the character stands free on your desktop.
- **Voice:** pick a ready-made one and change how high and how fast it speaks. Or click **Learn a voice from a recording** and choose
  10 to 30 seconds of one person talking, clearly and without music (MP3, M4A or WAV). It learns the voice in seconds, on your PC, and
  doesn't keep the recording. Use your own voice, or ask the person first.
- **Too loud or too quiet?** Open **Settings**, then **Voice & talking**, and move **Volume**.

## English or Vietnamese

Open **Settings**, then **Voice & talking**, and pick **Tiếng Việt** under **Language**. Your character then speaks, writes and understands
Vietnamese, on the PC and on the phone: chat, reminders, alarms, and what it should do on your PC. You can type with or without accents. It
speaks with a Vietnamese voice that is like the one you picked for it, and a voice that it learned from a recording speaks Vietnamese too.
The buttons and the settings stay in English.

## On your phone

There is an app for Android 10 and newer. Your character moves in with its name, picture and voice, and your PC does the thinking: it
has to be on, with Deskmate open, and both on the same Wi-Fi.

1. On the PC, open **Settings**, then **Privacy & system**, and press **Pair…** If Windows asks about the firewall, allow it.
2. Point the phone's camera at the code on the PC and tap the link that shows up.
3. On the page that opens, tap **Get the app**, open the file and install it. Android asks once whether your browser may install apps, and
   may want to scan it: allow both.
4. Go back to that page, tap **Connect**, and then **Connect** in the app.

**The page doesn't open?** The phone has to be on the same Wi-Fi, not on mobile data or the guest network. And Windows has to let it in:
open **Windows Security**, **Firewall & network protection**, **Allow an app through firewall**, and tick *Python* there.

Without a camera: get [Deskmate.apk](https://github.com/naygam1/Deskmate/releases/latest/download/Deskmate.apk), and type in the address, the name
and the password that the PC shows under **Phone app**.

![Home, chat, a call and the calendar on the phone](docs/phone.png)

You can chat, call, plan things, see and use your PC's screen, and get reminders, also while the app is closed. "Set an alarm for 7" sets
it in your phone's own clock. Hearing you is done by the phone's speech service, for example Google's, in the language you picked on the
PC.

## Your Google Calendar

Your Google events can show up in the calendar, on the PC and on the phone, and your character knows about them.

1. On the PC, open **Calendar** and press **Google**. The card has these steps too, and a button that opens the right page.
2. In Google Calendar's settings, under **Settings for my calendars**, click your calendar's name, then **Integrate calendar**.
3. Copy the **Secret address in iCal format**, the last one there, and paste it into the card. Do the same for each calendar you want.

This is for looking only: change those events in Google Calendar, and what you add in Deskmate stays in Deskmate. Work and school accounts
often don't have that address. Whoever has it can read the calendar, so keep it to yourself. Google can make a new one if it got out.

## Good to know

| Keys | |
|---|---|
| Ctrl+Alt+V | Talk out loud |
| Ctrl+Alt+C | Control mode: say or type what it should do on your PC. Esc twice, or "stop", ends it at once |
| Ctrl+Alt+A | Ask something from anywhere |
| Ctrl+Alt+X | Your microphone off and on |
| Ctrl+Alt+M | Its voice off and on |
| Ctrl+Alt+H | Hide the character, or bring it back |

- It asks for the graphics card only while you use it, and gives the memory back after a while. Close it before a big game if that
  stutters.
- Everything of yours is in the folder `data`: chats, memories, characters. To move to another folder or PC, take the whole folder along
  and run Start there.
- **Update:** close Deskmate, download the zip again, extract it over the old folder, and run **Start**. `data` stays as it is. Get the
  phone app again too: it installs over the old one.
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
- [viet-asr](https://huggingface.co/dangvansam/viet-asr) by dangvansam (Apache 2.0): hears you in Vietnamese
- [Piper](https://github.com/OHF-Voice/piper1-gpl) (GPL 3) with the [voices](https://huggingface.co/rhasspy/piper-voices) Kristin and
  Bryce (public domain) and VCTK (CC BY 4.0): speaks
- [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) by Kyutai (CC BY 4.0), as
  [files by KevinAHM](https://huggingface.co/KevinAHM/pocket-tts-onnx): speaks with a voice it learned
- [VieNeu-TTS v3 Nano](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Nano) by Pham Nguyen Ngoc Bao (Apache 2.0), with
  [sea-g2p](https://github.com/pnnbao97/sea-g2p) (Apache 2.0): speaks Vietnamese
- [Stockfish](https://github.com/official-stockfish/Stockfish) (GPL 3): its chess moves
- [anime-segmentation](https://github.com/SkyTNT/anime-segmentation) by SkyTNT (Apache 2.0), through
  [rembg](https://github.com/danielgatis/rembg): cuts out pictures
- [Python](https://github.com/astral-sh/python-build-standalone) and the packages in `requirements.txt`

`client/vietnamese_voices.npz` holds voices of [VieNeu-TTS](https://github.com/pnnbao97/VieNeu-TTS), Copyright 2025-2026 Pham Nguyen Ngoc
Bao (Apache 2.0), packed smaller. `client/lib/WebView2Loader.dll` is by Microsoft. Both have their licence beside them. `deskmate_ui.dll`
is built from `rust/`. `android/Deskmate.apk` is built from `android/` and `rust/`, with Google's Jetpack Compose (Apache 2.0).
