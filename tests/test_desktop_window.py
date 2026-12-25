"""Nova's window is a page now: what it asks for reaches Nova, and what changes reaches it."""
import base64
import contextlib
import io
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from client import app, pet, webview, window
from client.meant import Meant

WEB = Path(window.__file__).with_name("web")


class Page:
    """Stands in for the engine and the page in it."""

    def __init__(self, _hwnd, folders, _data, _color):
        self.inbox, self.sent, self.folders = queue.Queue(), [], folders
        self.inbox.put({"do": "ready"})

    def send(self, message):
        self.sent.append(json.loads(json.dumps(message)))  # only plain data can cross

    def quiet(self, *_):
        pass

    visible = focus = resize = color = reload = close = quiet

    @property
    def knows(self):
        return {key: value for message in self.sent for key, value in message.get("set", {}).items()}


class Server:
    base_url = "http://server"

    def __init__(self):
        self.asked = []

    def __getattr__(self, name):
        def ask(*args):
            self.asked.append((name, *args))
            return []
        return ask


def opened(*parts):
    for _ in range(5):
        try:
            nova = window.Window(tk.Tk(), *parts)
            break
        except tk.TclError:  # now and then Windows holds on to one of Tk's files for a moment
            time.sleep(0.2)
    else:
        pytest.skip("no graphical display")
    nova.run = lambda work, done: done(work())
    nova.refresh_lists = lambda **_: None
    nova.client = Server()
    return nova


@pytest.fixture
def nova(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "CONFIG_DIR", tmp_path)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(webview, "WebView", Page)
    monkeypatch.setattr(webview, "Frameless", lambda *_: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(window.autostart, "enabled", lambda: False)
    height, stay = pet.HEIGHT, pet.IDLE_HIDE_MS
    (tmp_path / "pictures").mkdir()
    nova = opened()
    yield nova
    with contextlib.suppress(tk.TclError):  # the test closed it
        nova.root.destroy()
    pet.resize(height)
    pet.IDLE_HIDE_MS = stay


def ask(nova, action, /, **more):
    """What the page gets back; a refusal is raised with the words the page would show."""
    nova._handle({"do": action, "ask": 7, **more})
    answer = nova.view.sent[-1]
    assert answer["answer"] == 7
    if answer["error"]:
        raise ValueError(answer["error"])
    return answer["value"]


def test_the_page_gets_everything_when_it_is_ready_and_again_after_a_crash(nova):
    wanted = {"page", "look", "reminders", "memories", "pictures", "voice", "art", "can", "chat"}
    assert wanted <= nova.view.knows.keys()
    nova.chat.add("you", "kept")
    first = nova.view
    nova._handle({"do": "_crashed", "all": True})
    nova.root.update()
    second = nova.view
    assert second is not first  # a new engine
    nova._read()
    assert wanted <= second.knows.keys() and second.knows["chat"][0]["text"] == "kept"
    for _ in range(6):
        nova._handle({"do": "_failed", "why": "0x1"})
    nova.root.update()
    latest = nova.view
    nova._handle({"do": "_crashed", "all": True})
    nova.root.update()
    assert nova.view is latest  # it keeps stopping: the next try can wait


def test_a_hidden_window_rests_and_catches_up(nova):
    nova.show_window()
    nova.push(music="One")
    assert nova.view.sent[-1] == {"set": {"music": "One"}}
    count = len(nova.view.sent)
    nova.push(music="One")
    assert len(nova.view.sent) == count  # no news, nothing to redraw
    nova._seen(False)
    nova.push(music="Two")
    nova.chat.add("mate", "Are you there?")
    assert len(nova.view.sent) == count
    nova._seen(True)
    assert nova.view.sent[-1]["set"]["music"] == "Two" and nova.view.sent[-1]["set"]["chat"][-1]["text"] == "Are you there?"


def test_the_window_stays_unseen_until_the_page_is_drawn(nova):
    nova.do_look({"look": {"opacity": 80}})
    nova.root.withdraw()
    nova._seen(False)
    nova.show_window()
    assert nova.root.attributes("-alpha") == 0.0 and {"event": "shown"} in nova.view.sent
    nova._handle({"do": "drawn"})
    assert nova.root.attributes("-alpha") == pytest.approx(0.8, abs=0.01)


def test_a_maximized_window_comes_back_maximized(nova):
    nova.show_window()
    for maximized, state in ((True, "zoomed"), (False, "normal")):
        nova._handle({"do": "_size", "maximized": maximized})
        nova.root.withdraw()
        nova._seen(False)
        nova._handle({"do": "_size", "maximized": not maximized})  # Windows reports sizes while it is away, too
        nova.show_window()
        assert nova.root.state() == state


def test_chat_goes_to_the_page_piece_by_piece(nova):
    nova.show_window()
    nova.chat.add("you", "hi")
    nova.chat.add("mate", typing=True)
    nova._reply_chunk("Hel")
    nova._reply_chunk("lo")
    nova.chat.finish()
    said = [message["say"] for message in nova.view.sent if "say" in message]
    assert [item["who"] for item in said][:2] == ["you", "mate"] and said[1]["typing"]
    assert said[-1]["text"] == "Hello" and not said[-1]["typing"] and said[-1]["id"] == said[1]["id"]
    assert nova.chat.transcript().endswith("Nova: Hello")


def test_days_come_with_overlapping_events_side_by_side(nova):
    day = date.today().isoformat()
    row = {"repeat": "Once", "first": day, "place": "Activity", "color": "Work"}
    nova._routines = [{"id": 1, "title": "A", "start": "09:00", "end": "11:00", **row},
                     {"id": 2, "title": "B", "start": "10:00", "end": "12:00", **row},
                     {"id": 3, "title": "Party", "start": "00:00", "end": "23:59", "all_day": True, **row}]
    plans = ask(nova, "range", first=day, days=2)
    assert list(plans) == [day, (date.today() + timedelta(days=1)).isoformat()]
    found = {entry["row"]["title"]: entry for entry in plans[day]}
    assert (found["A"]["start"], found["A"]["end"]) == (540, 660) and found["Party"]["allDay"]
    assert {found["A"]["lane"], found["B"]["lane"]} == {0, 1} and found["A"]["lanes"] == found["B"]["lanes"] == 2
    assert len(ask(nova, "range", first=day, days=9999)) == 62
    with pytest.raises(ValueError):
        ask(nova, "range", first="tomorrow", days=1)


def test_settings_are_checked_before_they_are_saved(nova, monkeypatch):
    switched = []
    monkeypatch.setattr(window.autostart, "set_enabled", switched.append)
    assert ask(nova, "set", key="checkins", value="less")["checkins"] == "less"
    assert ask(nova, "set", key="loud_limit", value=500)["loud_limit"] == 100
    assert ask(nova, "set", key="volume", value=-5)["volume"] == 0
    assert ask(nova, "set", key="quiet", value=["23:00", "07:30"])["quiet"] == ["23:00", "07:30"]
    ask(nova, "set", key="autostart", value=True)
    assert switched == [True]
    before = app.load_config()
    for key, value in (("checkins", "always"), ("loud_limit", "loud"), ("volume", "loud"), ("bedtime", "late"),
                       ("url", "http://elsewhere"), ("password", "x"), ("quiet", "never")):
        with pytest.raises(ValueError):
            ask(nova, "set", key=key, value=value)
    assert app.load_config() == before


def test_a_look_is_kept_and_reaches_the_window_and_the_desktop(nova):
    ask(nova, "look", look={"petSize": 5000, "petStay": 10, "top": True, "accent": "#123456"})
    assert app.load_config()["look"]["accent"] == "#123456"
    assert pet.HEIGHT == 320 and pet.IDLE_HIDE_MS == 10_000 and nova.root.attributes("-topmost")
    ask(nova, "look", look={"petSize": "huge", "opacity": None})  # nonsense falls back to the usual
    assert pet.HEIGHT == 170
    with pytest.raises(ValueError):
        ask(nova, "look", look={"saved": "x" * 200_000})
    ask(nova, "colors", page="#101010", card="#202020", ink="#f0f0f0", soft="#a0a0a0", line="#303030", accent="#ff0000", onAccent="#ffffff", dark=True)
    assert nova._color == "#101010" and nova._dark


def test_reminders_and_memories_reach_the_server(nova):
    ask(nova, "addReminder", title=" Tea ", minutes=10)
    assert nova.client.asked[-1] == ("add_reminder", "Tea", 10.0)
    for wrong in ({"title": " "}, {"title": "Tea", "at": "2001-01-01T10:00"}):
        with pytest.raises(ValueError):
            ask(nova, "addReminder", **wrong)
    days = [(datetime.now() + timedelta(days=n)).strftime("%Y-%m-%dT%H:%M") for n in (1, 4)]
    ask(nova, "addReminder", title="Gym", at=days[0], also=days[1:], every=604800)  # "every monday and friday": one for each day
    first, second = nova.client.asked[-2:]
    assert first[:2] == second[:2] == ("add_reminder", "Gym") and first[3] == second[3] == 10080 and abs(second[2] - first[2] - 3 * 1440) < 1
    ask(nova, "addMemory", text="Likes tea")
    assert nova.client.asked[-1] == ("add_memory", "Likes tea")
    with pytest.raises(ValueError):
        ask(nova, "saveEvent", event={"id": "g1", "title": "x", "source": "google"})
    seen = []
    nova.refresh_lists = lambda: seen.append(nova.client.asked[-1])  # what it brings is shown at once
    ask(nova, "linkGoogle", url="https://x/basic.ics")
    ask(nova, "unlinkGoogle", id="ab12")
    assert seen == [("link_google", "https://x/basic.ics"), ("unlink_google", "ab12")]


def test_pairing_lets_phones_in_and_makes_a_picture_to_scan(nova):
    phone, started = {"address": "127.0.0.1:8765"}, []
    nova.home = SimpleNamespace(phone=lambda: phone, start=lambda again: started.append(app.load_config()["phone"]), client=lambda: SimpleNamespace(pair=lambda: "k7m2q9x4wd"))
    with pytest.raises(ValueError, match="network"):
        ask(nova, "pair")
    assert not app.load_config().get("phone") and not started
    phone["address"] = "192.168.0.20:8765"
    for _ in range(2):
        made = ask(nova, "pair")
        assert made["link"] == "http://192.168.0.20:8765/pair/k7m2q9x4wd" and made["picture"].startswith("data:image/svg+xml")
    assert started == [True]  # the second time it is open already
    nova.client = None
    with pytest.raises(ValueError, match="Still starting"):
        ask(nova, "addMemory", text="Likes tea")


def test_a_photo_is_asked_about_once_and_a_failure_says_so(nova, monkeypatch):
    from PIL import Image

    raw = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(raw, "JPEG")
    photo = "data:image/jpeg;base64," + base64.b64encode(raw.getvalue()).decode()
    with pytest.raises(ValueError):  # no vision model on this PC
        ask(nova, "askPhoto", picture=photo, text="What is it?")
    nova.eyes = object()
    monkeypatch.setattr(nova, "_read_photo", lambda picture, question: "Red.")
    monkeypatch.setattr(nova, "speak", lambda _text: None)
    assert ask(nova, "askPhoto", picture=photo, text="") is True
    assert [item["text"] for item in nova.chat.items] == ["What's in this picture?", "Red."] and nova.chat.items[0]["picture"] == photo
    with pytest.raises(ValueError):
        ask(nova, "askPhoto", picture="data:image/jpeg;base64,%%%", text="hm")
    assert not nova.busy
    nova.busy = True
    assert ask(nova, "askPhoto", picture=photo, text="again") is False


def test_an_order_you_write_goes_where_the_model_says_and_the_shortest_ones_need_no_model(nova):
    did, asked, web = [], [], "https://www.youtube.com/results?search_query=lofi"
    means = {"Search lofi on YouTube": Meant("do", "Search lofi on YouTube", web), "Play chess against a bot": Meant("do", "Play chess against a bot", "https://www.chess.com/play/computer", long=True)}
    nova.control = SimpleNamespace(handle=lambda text: app.Result("Found these files.") if "video" in text else None)
    nova.hands = SimpleNamespace(working=False, waiting=False, left=None, stops=0, change=lambda *_: False, knows=lambda text: text == "scroll down",
                                handle=lambda text: None if text == "the green one" else did.append(text) or "There.", begin=lambda *job: did.append(job) or "On it.",
                                meaning=lambda heard, *_: asked.append(heard) or means.get(heard, Meant("chat")))
    nova.talk, nova.told = SimpleNamespace(hands=nova.hands), lambda *_: None
    try:
        for order in (*means, "scroll down", "on discord tell Kevin hi", "the green one"):
            nova.command(order)
        nova.command("Find a video about cats", Meant("do", "Find a video about cats", "YouTube"))  # said, and not about his files
    finally:
        nova.talk = None
    assert did == [("Search lofi on YouTube", web, False), ("Play chess against a bot", "https://www.chess.com/play/computer", True),
                   "scroll down", "on discord tell Kevin hi", ("the green one", "", False), ("Find a video about cats", "YouTube", False)]
    assert "scroll down" not in asked


def test_the_page_knows_the_shape_of_every_picture(nova, tmp_path):
    from PIL import Image

    folder, turned = tmp_path / "pictures", Image.Exif()
    turned[0x0112] = 6
    Image.new("RGB", (40, 30)).save(folder / "1.jpg")
    Image.new("RGB", (40, 30)).save(folder / "2.jpg", exif=turned)  # taken with the camera on its side
    (folder / "3.jpg").write_bytes(b"not a picture")
    nova._list_pictures()
    assert [(item["name"], item["wide"], item["high"]) for item in nova._known["pictures"]] == [("1.jpg", 40, 30), ("2.jpg", 30, 40), ("3.jpg", 3, 4)]


def test_only_pictures_from_the_folder_can_be_named(nova, tmp_path):
    (tmp_path / "client.json").write_text("{}")
    for name in ("../client.json", str(tmp_path / "client.json"), "nothing.jpg"):
        for action in ("removePicture",):
            with pytest.raises(ValueError, match="isn't here"):
                ask(nova, action, name=name)
    assert (tmp_path / "client.json").read_text() == "{}"


def test_a_bad_click_never_stops_the_window(nova, capsys):
    with pytest.raises(ValueError, match="unknown"):
        ask(nova, "shell", command="dir")
    with pytest.raises(ValueError, match="client.log"):
        ask(nova, "removeEvent")  # nothing said which one
    assert "KeyError" in capsys.readouterr().err
    assert ask(nova, "settings")["checkins"] == "normal"


def test_an_odd_answer_stops_nothing_and_the_page_is_told(nova, capsys):
    del nova.run  # the real one, on its own thread
    shown = []

    def odd(answer):
        raise answer

    def until(done):
        end = time.monotonic() + 5
        while not done() and time.monotonic() < end:
            nova.root.update()
            time.sleep(.01)
        assert done()

    nova.busy = True
    nova.run(lambda: odd(KeyError("no such thing")))  # work that fails in a way nobody thought of
    until(lambda: not nova.busy)
    assert "client.log" in nova._known["status"]["text"]
    nova.run(lambda: 1, lambda _: odd(ZeroDivisionError()))  # and an answer that can't be shown
    nova.run(lambda: 2, shown.append)
    until(lambda: shown == [2])
    assert {"KeyError", "ZeroDivisionError"} <= set(re.findall(r"\w+Error", capsys.readouterr().err))

    for error, words in ((KeyError("content"), "client.log"),):
        nova.client.add_memory = lambda _text: odd(error)
        nova._handle({"do": "addMemory", "ask": 8, "text": "Likes tea"})
        until(lambda: any(message.get("answer") == 8 for message in nova.view.sent))
        [answer] = [message for message in nova.view.sent if message.get("answer") == 8]
        assert words in answer["error"]
        nova.view.sent.clear()


def test_settings_survive_a_busy_file_and_a_power_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "CONFIG_DIR", tmp_path)
    file, read = tmp_path / "client.json", Path.read_text
    app.save_config(url="http://home", speak=False)
    os.utime(file, (1, 1))
    app.save_config(speak=False)
    assert file.stat().st_mtime == 1  # nothing new, nothing written
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", lambda *_a, **_k: 1 / 0 if _a[0] != file else (_ for _ in ()).throw(PermissionError("in use")))
        app.save_config(pos=[1, 2])
    whole = {"url": "http://home", "speak": False, "pos": [1, 2]}
    assert json.loads(read(file)) == whole and app.load_config() == whole
    file.write_text('{"url": "htt')  # cut off
    assert app.load_config() == whole
    monkeypatch.setattr(os, "replace", lambda *_: (_ for _ in ()).throw(OSError("the PC went off")))
    app.save_config(speak=True)
    assert read(file) == '{"url": "htt'  # never half of a new one under the right name


def test_a_server_that_is_away_is_shown_but_not_talked_about(nova):
    said, stopped = [], []
    nova.pet = SimpleNamespace(say=lambda *line: said.append(line), notice=lambda: None, destroy=lambda: None)
    nova.busy, nova._stop_thinking = True, lambda: stopped.append(1)  # she is answering meanwhile
    nova.run = lambda work, done=None: done(work())
    try:
        nova.client.notifications = lambda: (_ for _ in ()).throw(app.DeskmateError("cannot reach Nova"))
        for _ in range(3):
            nova.poll_notifications()
        assert nova._known["status"] == {"text": "cannot reach Nova", "alert": True}
        assert said == stopped == [] and nova.busy
        nova.busy, nova.client.notifications = False, lambda: []
        nova.poll_notifications()
        assert nova._known["status"] == {"text": "online", "alert": False}
        assert len([job for job in nova.root.tk.call("after", "info") if "poll_notifications" in str(nova.root.tk.call("after", "info", job))]) == 1
    finally:
        nova.pet = None


def test_a_shortcut_that_fails_leaves_the_others_alive(nova):
    nova.keys = SimpleNamespace(pressed=queue.Queue(), close=lambda: None)
    waits = []
    nova.root.after = lambda wait, do, *_: waits.append(do)
    nova.toggle_talk = lambda: 1 / 0
    nova.keys.pressed.put("talk")
    for beat in (nova._poll_keys, nova._listen_beat):
        nova.pet, nova.meter = SimpleNamespace(state="dance"), SimpleNamespace(level=lambda: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            beat()
        assert waits.pop() == beat
    nova.pet = nova.keys = None


def test_a_new_volume_counts_at_once_and_can_be_heard(nova):
    said = []
    nova.voice = SimpleNamespace(error=None, busy=False, turn=0, hush=lambda: None, say=lambda text, more: said.append((text, nova.voice.volume)))
    ask(nova, "set", key="volume", value=25)
    nova.voice.busy = True  # the next sentence shows it
    ask(nova, "set", key="volume", value=30)
    assert said == [("How's this?", 25)] and nova.voice.volume == 30
    nova.voice.busy = False
    nova.voice = None


def test_when_her_voice_breaks_she_stops_moving_her_mouth(nova):
    nova.voice = SimpleNamespace(error="no speakers", busy=False, hush=lambda: None)
    nova.pet = SimpleNamespace(talking=True, text="Hm.", say=lambda *_: None, finished=lambda: None)
    nova._watch_voice()
    assert nova.pet.talking is False and nova.voice.error is None
    nova.pet = nova.voice = None


def test_place_is_remembered_and_stays_on_a_screen(nova):
    assert nova._place({"width": 1000, "height": 700, "x": 120, "y": 90}).startswith("1000x700+")
    width, height, x, y = map(int, re.match(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", nova._place({"width": 1000, "height": 700, "x": 90000, "y": 90000})).groups())
    assert x < 20000 and y < 20000 and width <= 1000 and height <= 700


def test_started_again_she_opens_her_window(nova, monkeypatch):
    monkeypatch.setattr(app, "ONE", f"Local\\NovaTest{os.getpid()}")
    shown, nova.show_window = [], lambda: shown.append(1)
    nova.root.after = lambda *_: None
    assert not app._already_running()
    nova._poll_keys()
    assert shown == [] and app._already_running()  # the second copy, which ends here
    nova._poll_keys()
    nova._poll_keys()
    assert shown == [1]
    monkeypatch.setattr(sys, "argv", ["Deskmate.pyw", "--boot"])  # Windows started it, not him
    assert app._already_running()
    nova._poll_keys()
    assert shown == [1]


def test_without_its_engine_it_says_what_to_install(monkeypatch, tmp_path):
    def missing(*_):
        raise OSError("the Edge WebView2 engine isn't installed")

    told = []
    monkeypatch.setattr(app, "CONFIG_DIR", tmp_path)
    monkeypatch.setattr(app, "_already_running", lambda: False)
    monkeypatch.setattr(window.autostart, "ensure_shortcuts", lambda: None)
    monkeypatch.setattr(webview, "WebView", missing)
    monkeypatch.setattr(app.LocalVoice, "find", staticmethod(lambda: None))
    monkeypatch.setattr(app.Eyes, "find", staticmethod(lambda: None))
    monkeypatch.setattr(app.Ears, "find", staticmethod(lambda: None))
    monkeypatch.setattr(app.messagebox, "showerror", lambda _title, text: told.append(text))
    monkeypatch.setattr(app.App, "start_desktop_extras", lambda self: told.append("went on"))
    try:
        app.main()
    except tk.TclError:
        pytest.skip("no graphical display")
    assert len(told) == 1 and "WebView2 Runtime" in told[0]


def test_a_place_that_cannot_be_read_is_no_reason_not_to_open(nova, monkeypatch):
    app.save_config(window={"x": "left", "width": None, "maximized": False})
    again = opened()
    try:
        assert re.fullmatch(r"\d+x\d+\+-?\d+\+-?\d+", again.root.geometry())
    finally:
        again.root.destroy()


def test_page_and_python_speak_of_the_same_things(nova):
    code = "\n".join(path.read_text(encoding="utf-8") for path in WEB.glob("*.js"))
    asked = set(re.findall(r'\b(?:tell|call)\("(\w+)"', code))
    assert len(asked) > 40 and not [name for name in asked if not hasattr(nova, f"do_{name}")]
    settings = set(re.findall(r'\b(?:keep|save)\("(\w+)"', code))
    assert len(settings) > 18 and settings <= ask(nova, "settings").keys()
    known = set(nova.view.knows) | set(re.findall(r"\bput\(\{ (\w+)", code)) | {"minute", "plans", "heard", "characters"}
    assert not {name for names in re.findall(r'\bon\("([\w ]+)"', code) for name in names.split()} - known


def test_nothing_from_outside_can_become_code(nova):
    page = (WEB / "index.html").read_text(encoding="utf-8")
    assert "default-src 'none'" in page and "script-src 'self'" in page and "unsafe" not in page
    code = "\n".join(path.read_text(encoding="utf-8") for path in WEB.glob("*.js"))
    assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|\bfetch\(", code)
    assert set(nova.view.folders) == {"mate", "pictures"}


def test_stop_ends_her_reply_and_no_more_of_it_is_said(nova):
    more, said = threading.Event(), []

    def chat(*_):
        yield "One. "
        more.wait(5)
        yield "Two."

    def until(done):
        end = time.monotonic() + 5
        while not done() and time.monotonic() < end:
            nova.root.update()
            time.sleep(.01)
        assert done()

    del nova.run  # the real one, on its own thread
    nova.client.chat, nova.speak = chat, lambda line, *_: said.append(line)
    assert ask(nova, "send", text="Tell me everything")
    until(lambda: nova.chat.items[-1]["text"] == "One. ")
    ask(nova, "stopReply")
    more.set()
    until(lambda: not nova.busy)
    assert nova.chat.items[-1]["text"] == "One. " and "Two" not in "".join(said)
    assert ask(nova, "send", text="Again")  # and the next one is whole
    until(lambda: not nova.busy)
    assert nova.chat.items[-1]["text"] == "One. Two." and "Two" in "".join(said)
