"""Computer requests, against a stand-in Windows: nothing real is opened or typed."""

import re

import pytest

from client.control import Control
from client.windows import PAGE, SETTINGS, Windows, page, page_in, programs


class Fake:
    def __init__(self, tmp_path):
        self.done = []
        self.folders = {n: tmp_path / n.title() for n in ("desktop", "documents", "videos")}
        for folder in self.folders.values():
            folder.mkdir()
        self.open = [(11, "general - Discord"), (12, "Untitled - Notepad")]

    def apps(self):
        return {"Google Chrome": "id:chrome", "Discord": "id:discord",
                "DaVinci Resolve": "id:resolve", "Uninstall Discord": "id:remove"}

    def launch(self, target):
        self.done.append(("launch", target))

    def browse(self, url):
        self.done.append(("browse", url))

    def key(self, name, times=1):
        self.done.append(("key", name, times))

    def set_volume(self, percent):
        self.done.append(("volume", percent))
        return True

    def windows(self):
        return self.open

    def focus(self, handle):
        self.done.append(("focus", handle))
        return True

    def type_text(self, handle, text):
        self.done.append(("type", handle, text))
        return True

    def user_folders(self):
        return self.folders

    folder = Windows.folder

    def app_of(self, handle):
        return {21: "brave.exe", 22: "claude.exe"}.get(handle, "x.exe")

    def lock(self):
        self.done.append(("lock",))

    def screens_off(self):
        self.done.append(("screens off",))

    def sleep(self):
        self.done.append(("sleep",))

    def power(self, what):
        self.done.append(("power", what))

    def close_window(self, handle):
        self.done.append(("close window", handle))

    def close_tab(self, handle, title):
        self.done.append(("close", handle))
        return True


@pytest.fixture
def pc(tmp_path, monkeypatch):
    monkeypatch.setattr("client.windows.Path.home", lambda: tmp_path)
    fake = Fake(tmp_path)
    return Control(fake), fake


@pytest.mark.parametrize("message, action", [
    ("Nova, open DaVinci Resolve.", ("launch", "id:resolve")),
    ("can you launch chrome please", ("launch", "id:chrome")),
    ("open discord", ("launch", "id:discord")),
    ("open youtube", ("browse", "https://youtube.com")),
    ("screens off", ("screens off",)),
    ("Turn off the screen, please", ("screens off",)),
    ("turn my monitors off", ("screens off",)),
    ("sleep the pc", ("sleep",)),
    ("put my computer to sleep", ("sleep",)),
    ("go to example.org/page", ("browse", "https://example.org/page")),
    ("pause the music", ("key", "pause", 1)),
    ("next song", ("key", "next", 1)),
    ("go back a track", ("key", "previous", 1)),
    ("set the volume to 30%", ("volume", 30)),
    ("volume 55", ("volume", 55)),
    ("turn up the volume", ("key", "up", 5)),
    ("turn the volume down", ("key", "down", 5)),
    ("mute", ("key", "mute", 1)),
    ("switch to discord", ("focus", 11)),
])
def test_requests_do_exactly_one_thing(pc, message, action):
    control, fake = pc
    assert control.handle(message) is not None
    assert fake.done == [action]


@pytest.mark.parametrize("message", [
    "I opened chrome earlier", "start studying", "find out why the sky is blue",
    "turn off the bedroom lights", "turn everything off", "what's on my screen",
    "remind me to open discord at 5", "how was your day", "delete my documents",
    "she said 'open discord' to me", "yes"])
def test_ordinary_talk_and_other_features_are_left_alone(pc, message):
    control, fake = pc
    assert control.handle(message) is None
    assert fake.done == []


def test_unknown_app_is_said_plainly(pc):
    control, fake = pc
    assert "can't find" in control.handle("open photoshop").say and fake.done == []


def test_close_takes_the_window_he_names_and_no_other(pc):
    control, fake = pc
    fake.windows = lambda: [(7, "Cute kittens - YouTube - Brave"), (8, "Friends - Discord"), (9, "Twitch - Google Chrome"), (10, "Downloads - File Explorer"), (11, "Fix it.txt - Notepad")]
    assert control.handle("close it") is None and control.handle("close this window") is None  # her hands see which one he means
    assert all(control.handle(f"close {what}").missed for what in ("the tab", "youtube", "twitch", "note"))  # a page isn't its whole browser
    for what, title in (("discord", "Friends"), ("downloads", "Downloads"), ("the brave window", "kittens"), ("notepad", "Fix it")):
        asked = control.handle(f"close {what}"); assert asked.confirm and title in asked.say and ";" not in asked.say


def test_find_then_open_also_a_program(pc):
    control, fake = pc
    videos = fake.folders["videos"]
    (videos / "holiday edit.drp").write_text("x")
    (videos / "holiday notes.txt").write_text("x")
    (fake.folders["documents"] / "setup holiday.exe").write_text("x")
    assert "holiday edit.drp" in control.handle("find my latest video project").say
    control.handle("open the first one")
    assert fake.done[-1] == ("launch", str(videos / "holiday edit.drp"))
    assert "setup holiday.exe" in control.handle("find file setup").say
    control.handle("open it")
    assert fake.done[-1] == ("launch", str(fake.folders["documents"] / "setup holiday.exe"))


def test_folders_are_made_but_never_overwritten_or_escaped(pc):
    control, fake = pc
    control.handle("create a folder called School Stuff in documents")
    assert (fake.folders["documents"] / "School Stuff").is_dir()
    assert "already" in control.handle("make a folder called School Stuff in documents").say
    assert "won't work" in control.handle("make a folder called ..\\evil").say


def test_rename_asks_first_and_refuses_to_overwrite(pc):
    control, fake = pc
    folder = fake.folders["documents"]
    (folder / "draft.txt").write_text("one")
    (folder / "final.txt").write_text("two")
    assert "won't overwrite" in control.handle("rename draft.txt to final.txt").say
    assert "file type" in control.handle("rename draft.txt to draft.exe").say
    asked = control.handle("rename draft.txt to essay")
    assert asked.confirm and (folder / "draft.txt").exists()
    assert control.handle("no").say == "Fine, leaving it." and (folder / "draft.txt").exists()
    control.handle("rename draft.txt to essay")
    control.handle("yes")
    assert (folder / "essay.txt").read_text() == "one"


def test_typing_needs_a_yes_and_expires(pc, tmp_path):
    now = [0.0]
    fake = Fake(tmp_path / "x") if (tmp_path / "x").mkdir() is None else None
    control = Control(fake, clock=lambda: now[0])
    asked = control.handle("type hello there into notepad")
    assert asked.confirm and fake.done == []
    assert "Enter" in control.handle("yes").say
    assert fake.done == [("type", 12, "hello there")]
    control.handle("type secret into notepad")
    now[0] += 120
    assert control.handle("yes") is None and len(fake.done) == 1
    control.handle("type again into notepad")
    assert control.handle("how are you") is None       # talking cancels it
    assert control.handle("yes") is None and len(fake.done) == 1


@pytest.mark.parametrize("said,opened", [
    ("open the bluetooth settings", "ms-settings:bluetooth"), ("open settings", "ms-settings:"), ("go to windows update settings", "ms-settings:windowsupdate"),
    ("open my documents", "Documents"), ("open the school thinks folder", "School things"), ("open school things", "School things"), ("open the recycle bin", "shell:RecycleBinFolder")])
def test_settings_and_folders_open_at_once(pc, said, opened):
    control, fake = pc
    (fake.folders["documents"] / "School things").mkdir()
    assert control.handle(said).say.startswith("Opening") and str(fake.done[0][1]).endswith(opened) and len(fake.done) == 1


@pytest.mark.parametrize("said", ["open the video", "open the school thinks", "open the discard settings"])
def test_what_only_sounds_like_a_folder_or_a_setting_is_none(pc, said):
    control, fake = pc
    (fake.folders["documents"] / "School things").mkdir()
    assert control.handle(said).missed and not fake.done


def test_she_knows_the_programs_people_speak_of():
    menu = "shell:AppsFolder\\"
    assert programs({"Hades": menu + "steam://rungameid/1145360", "Event Viewer": menu + "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\eventvwr.msc", "Remove it": menu + "C:\\It\\unins000.exe",
                     "Task Scheduler": menu + "Microsoft.AutoGenerated.{923D}", "VALORANT": menu + "Microsoft.AutoGenerated.{66A7}"}) == ["Hades", "VALORANT"]
    assert page("the Wi-Fi settings") == PAGE + "network-wifi" and page("Notifications") == PAGE + "notifications" and page("Steam settings") is None
    assert page_in("Which app uses my camera?") == PAGE + "camera" and not page_in("Let the sound come out of my headphones.") and not page_in("Do it.")
    assert all(re.fullmatch("[a-z-]+", name) for name in SETTINGS.values())  # the model may answer with these and nothing else
