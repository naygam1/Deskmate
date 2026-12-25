"""Vietnamese: what the character says by itself, what it understands, and whose voice it has then."""

import ast
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from client import ears, meant, phrases, remarks, talk, today, voice
from server import character, language
from server.api import chat
from server.character import Character

from conftest import FakeLLM, make_client
from test_desktop_talk import call, hands, written  # noqa: F401
from test_desktop_window import ask, nova  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def vietnamese():
    language.choose("vi")
    yield
    language.choose("en")


def sentences(file, gap="7:30"):
    """Whole sentences in the program, with something in their gaps. Rules for the model, patterns and names have another shape."""
    for node in ast.walk(ast.parse((ROOT / file).read_text("utf-8"))):
        parts = node.values if isinstance(node, ast.JoinedStr) else [node]
        text = "".join(str(part.value) if isinstance(part, ast.Constant) else gap for part in parts)
        if isinstance(node, (ast.JoinedStr, ast.Constant)) and re.fullmatch(r"[A-Z][^\\\n|#]{3,200}[.!?]", text) and " " in text:
            yield re.sub(r"\{\w+\}", gap, text)


SILENT = ("On your PC", "Speak, then press", "What's on today?", "The window could not open", "The part that answers", "Couldn't refresh", "Forget", "Screen viewing", "Touch control",
          "Couldn't do that on", "Couldn't capture",
          "Really 7:30 the PC", "The PC will 7:30")  # buttons and messages of the window, which stay in English


def test_every_sentence_of_its_own_is_known_in_vietnamese(vietnamese):
    docs = {" ".join(ast.get_docstring(node).split()) for file in ("hands", "control", "talk", "app", "chess", "agent") for node in ast.walk(ast.parse((ROOT / f"client/{file}.py").read_text("utf-8")))
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(node)}
    lines = {line for file in ("hands", "control", "talk", "app", "chess", "agent") for line in sentences(f"client/{file}.py")} - docs
    lines |= {re.sub(r"\{\w+\}", "7:30", line) for line in (*phrases.COMMON, *phrases.MORNING, *phrases.LATER, *talk.HELLO, *talk.BYE, *chat._SAVED, *chat._UNCLEAR)}
    assert len(lines) > 180
    assert [line for line in sorted(lines) if language.say(line) == line and not line.startswith(SILENT)] == []


@pytest.mark.parametrize("line, theirs", [
    ("It's 7:30 am. Time to get up.", "7 giờ 30 sáng rồi. Dậy thôi nào."),
    ("Got it. 18:00 today, then every 20 minutes: gọi mẹ.", "Nhớ rồi. 18 giờ hôm nay, rồi cứ 20 phút một lần: gọi mẹ."),
    ("Noted. 09:00 Monday 5 January: họp.", "Ghi lại rồi. 9 giờ thứ Hai 5 tháng 1: họp."),
    ("Okay, 7:30 am every Monday and Friday.", "Được rồi, 7 giờ 30 sáng thứ Hai và thứ Sáu hàng tuần."),
    ("You slept through Friday's 7:30 alarm.", "Bạn ngủ quên mất báo thức 7 giờ 30 thứ Sáu."),
    ("Should I send “hi” to Anna?", "Mình gửi “hi” cho Anna nhé?"),
    ("Timer: 1 h 5 min left, on hold.", "Hẹn giờ: còn 1 tiếng 5 phút, đang tạm dừng."),
    ("Really restart the PC? Say yes or click here.", "Khởi động lại máy thật à? Nói có hoặc bấm vào đây."),
    ("The PC will shut down in 30 seconds. Say 'cancel shutdown' to stop it.", "Máy sẽ tắt sau 30 giây. Nói 'hủy tắt máy' để dừng."),
    ("Okay, hands off. Good night.", "Được, mình không đụng nữa. Chúc ngủ ngon."),
    ("Okay, mình làm ngay.", "Okay, mình làm ngay."), ("It is sunny in Hanoi.", "It is sunny in Hanoi.")])  # not one of its own
def test_its_sentences_and_the_times_in_them(vietnamese, line, theirs):
    assert language.say(line) == theirs == language.say(theirs)


def test_english_stays_english():
    assert language.say("Good night.") == "Good night." and not language.wish("Nhắc mình gọi cho mẹ") and language.while_ringing("5 phút nữa") == ""
    assert meant.word("dừng lại", working=True) == "" and "English" in language.rule()
    with pytest.raises(ValueError):
        language.choose("de")


@pytest.mark.parametrize("text, is_one", [("Nhắc mình gọi cho mẹ lúc 6 giờ", True), ("mo youtube", True), ("Bật nhạc lên!", True), ("Hôm nay mình mệt quá", False), ("kể chuyện đi", False),
                                          ("(Nhắc mình ...)", False), ("mở " * 200, False)])
def test_a_wish_is_told_from_talk(vietnamese, text, is_one):
    assert language.wish(text) is is_one


def test_plain_words_need_no_model(vietnamese):
    for word, texts in {"yes": "có|Ừ, làm đi.|dạ được|đồng ý|cứ làm đi|Được rồi.|sure, do it", "no": "Không, đừng.|thôi không cần|dạ không|chưa|để yên đó",
                        "stop": "thôi|Dừng lại!|thôi đừng làm nữa|Hủy đi.|dung lai|đủ rồi|stop", "wait": "đợi chút|Khoan, khoan.|từ từ|chờ một chút nhé",
                        "": "hủy tắt máy|dừng nhạc đi|không biết nữa|gửi đi|có gì mới không"}.items():
        assert {text: meant.word(text, asked=True, working=True) for text in texts.split("|")} == dict.fromkeys(texts.split("|"), word)
    assert meant.word("Tiếp tục đi.", stopped=True) == meant.word("làm tiếp nhé", stopped=True) == "on"
    assert all(map(talk.farewell, ("Tạm biệt.", "Thôi, hẹn gặp lại nhé.", "Vậy thôi, cảm ơn.", "Cúp máy đi.", "Okay, bye."))) and not talk.farewell("Hẹn gặp lại lúc 5 giờ nhé")
    assert [language.while_ringing(text) for text in ("cho ngủ thêm 10 phút", "Năm phút nữa thôi", "lát nữa", "Dậy rồi.", "Thôi, đừng kêu nữa", "mấy giờ rồi?")] == [
        "snooze 10 minutes", "snooze 5 minutes", "snooze", "stop", "stop", ""]


def test_a_reminder_asked_for_in_vietnamese(vietnamese, tmp_path):
    llm = FakeLLM("remind me to gọi cho mẹ at 6pm tomorrow")
    with make_client(llm, data_dir=str(tmp_path)) as client:
        reply = client.post("/api/chat", json={"message": "Nhắc mình gọi cho mẹ lúc 6 giờ chiều mai"}).json()["response"]
        [saved] = client.get("/api/reminders").json()
        assert saved["title"] == "gọi cho mẹ" and "18 giờ ngày mai: gọi cho mẹ." in reply and len(llm.calls) == 1
        client.post("/api/chat", json={"message": "Nhắc mình học bài lúc 8 giờ tối", "english": "remind me to học bài at 8pm"})
        assert len(llm.calls) == 1 and len(client.get("/api/reminders").json()) == 2  # the window had it in English already
        assert client.post("/api/english", json={"message": "Tắt báo thức đi"}).json() == {"text": llm.reply}
        assert client.get("/api/companion").json()["language"] == "vi"
        client.post("/api/chat", json={"message": "Hôm nay mình mệt quá"})
        assert "Vietnamese" in llm.calls[-1][0] and len(llm.calls) == 3  # that was only talk


class Brain:
    """The model on this PC: it puts what it is told into English."""

    def __init__(self, **english):
        self.english, self.asked, self.recent = english, [], []

    def complete(self, rules, messages, **_options):
        self.asked.append(messages[-1]["content"].strip('"'))
        return self.english[self.asked[-1].split()[0].strip(",.!?").lower()]


def test_the_chat_does_what_was_asked_in_vietnamese(vietnamese, nova, monkeypatch):  # noqa: F811
    def run(work, done=None):
        result = work()
        done and done(result)
    did, sent = [], []
    nova.run, nova.eyes = run, Brain(mở="open Spotify", nhắc="remind me to họp at 3pm", nhìn="look at my screen")
    monkeypatch.setattr(nova, "control", type("Control", (), {"handle": lambda _s, text: did.append(text) or (text == "open Spotify" and type("R", (), {"say": "Opening Spotify.", "confirm": None})() or None)})())
    monkeypatch.setattr(nova.client, "chat", lambda *what: sent.append(what) or iter(["Ừ."]), raising=False)
    monkeypatch.setattr(nova, "look_then_ask", lambda message: did.append(message) or True)
    assert ask(nova, "send", text="Mở Spotify đi") and did == ["open Spotify"]
    assert [item["text"] for item in nova.chat.items] == ["Mở Spotify đi", "Đang mở Spotify."] and not sent
    ask(nova, "send", text="Nhắc mình họp lúc 3 giờ chiều")
    assert sent[0][0] == "Nhắc mình họp lúc 3 giờ chiều" and sent[0][3] == "remind me to họp at 3pm"
    assert [item["text"] for item in nova.chat.items if item["who"] == "you"].count("Nhắc mình họp lúc 3 giờ chiều") == 1
    nova.busy = False
    ask(nova, "send", text="Nhìn màn hình của mình xem")
    assert did[-1] == "Nhìn màn hình của mình xem"
    nova.busy, asked = False, len(nova.eyes.asked)
    ask(nova, "send", text="Hôm nay mình mệt quá")
    assert len(nova.eyes.asked) == asked and sent[-1][3] == ""


def test_control_mode_in_vietnamese(nova, call, hands, vietnamese):  # noqa: F811
    nova.eyes = Brain(bật="play some lofi", mẹ="mom, I'm coming", tạm="pause", đừng="stop", ghi="open the comments")
    call(began=None, said="Bật nhạc lofi đi.")
    assert hands.did() == [("begin", "play lofi", "YouTube", False)] and hands.asked == ["play some lofi"]
    assert written(nova, "note") == ["On your PC: “Bật nhạc lofi đi.” · Được."] and nova.voice.lines == ["Được."]
    nova.voice.hush(); call()
    call(began=None, said="Mẹ ơi, con ra đây!")
    assert not hands.did() and len(written(nova, "note")) == 1  # that was for somebody else
    call(began=None, said="Tạm dừng nhạc.")
    assert ("key", "pause") in hands.log and hands.asked == ["play some lofi", "mom, I'm coming"]  # a short order: nothing to think about
    nova.voice.hush(); call(); hands.did()
    hands.working = True
    call(began=None, said="Dừng lại!")
    assert ("told", "stop") in hands.did() and "Dừng lại!" not in nova.eyes.asked  # at once
    nova.voice.hush(); call()
    call(began=None, said="Đừng bấm cái đó nữa.")
    assert ("told", "stop") in hands.did()
    hands.working = False
    nova.voice.hush(); call()
    nova.command("ghi chú giúp mình"); call()  # written, that is always an order
    assert ("begin", "open the comments", "", False) in hands.did()
    call(began=None, said="Thôi, tạm biệt nhé.")
    assert nova.talk is None


def test_the_language_is_picked_in_the_settings(nova, monkeypatch):  # noqa: F811
    try:
        with pytest.raises(ValueError, match="Run Start again"):
            ask(nova, "set", key="language", value="vi")  # its voice was never downloaded
        monkeypatch.setattr(voice, "knows_vietnamese", lambda: True)
        assert ask(nova, "settings")["language"] == "en" and ask(nova, "set", key="language", value="vi")["language"] == "vi"
        assert nova.view.knows["voices"][0] == ["vi:truc-ly", "Trúc Ly, a woman from the north"]
        with pytest.raises(ValueError):
            ask(nova, "set", key="language", value="xx")
        assert ask(nova, "set", key="language", value="en")["language"] == "en"
    finally:
        language.choose("en")


def test_a_character_keeps_its_kind_of_voice_in_both_languages(vietnamese, monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "HOME", tmp_path)
    for name in ("kristin", "bryce", "vctk"):
        (tmp_path / f"{name}.onnx").touch()
    assert voice.here("bryce") == "bryce"  # Vietnamese isn't on this PC yet
    (tmp_path / "vi").mkdir()
    (tmp_path / "vi" / "vector_estimator.onnx").touch()
    theirs = {name: voice.here(name) for name in voice.VOICES}
    assert len(set(theirs.values())) == len(voice.VOICES) and all(name in voice.VIETNAMESE for name in theirs.values())
    monkeypatch.setattr(voice, "current", lambda: Character("zoe", tmp_path, "Zoe", voice="own"))
    (tmp_path / character.VOICE).write_bytes(b"1")
    assert voice.sound().voice.startswith(f"{tmp_path / character.VIETNAMESE_VOICE}|")
    language.choose("en")
    assert {there: voice.here(there) for there in theirs.values()} == {there: name for name, there in theirs.items()}
    assert all(voice.here(name) in voice.VOICES for name in voice.VIETNAMESE)


def test_the_day_and_an_alarm_in_vietnamese(vietnamese):
    morning = datetime(2026, 12, 28, 8, 0)
    assert today.brief([("All day", "Sinh nhật Lan", "plan"), ("18:30", "gọi mẹ", "reminder")], morning) == "Chào buổi sáng. Hôm nay bạn có Sinh nhật Lan cả ngày và gọi mẹ lúc 18 giờ 30."
    assert today.brief([], morning).startswith("Chào buổi sáng. Hôm nay bạn không có gì")
    rings = phrases.ringing({"kind": "alarm", "minute": 390, "label": "Đi học"})
    assert [language.say(line) for line in rings[:2]] == ["6 giờ 30 sáng rồi. Dậy thôi nào.", "Đi học. Bạn nhớ chứ?"]


def test_remarks_in_vietnamese(vietnamese):
    assert [said for _now, said in remarks._examples()] == list(remarks.VIETNAMESE) and len(remarks.VIETNAMESE) == len(remarks.EXAMPLES)
    assert remarks.dull("Vẫn đang xem YouTube à?", []) and remarks.dull("Công việc tới đâu rồi?", [])
    assert not remarks.dull("Con mèo này mà lái được xe thì mình cũng chịu.", ["Ôi bài này hay ghê."])


def test_the_vietnamese_ears_put_the_pieces_together(monkeypatch, tmp_path):
    """Nothing, then "xin", nothing, " ch", and the letter à in its two bytes. The pieces 1 and 2 are not known."""
    said, leans = [0, 3, 0, 2, 4, 5, 6, 0], [1, 0, 1, 0, 1, 1, 0, 1]  # and where it leans to nothing a little
    (tmp_path / "tokens.txt").write_text("\n".join(f"{piece} {n}" for n, piece in enumerate(("<blk>", "<sos/eos>", "<unk>", "▁xin", "▁ch", "<0xC3>", "<0xA0>"))), "utf-8")

    class Encoder:
        def run(self, _names, given):
            assert given["x"].shape == (1, *given["x_lens"], 80)
            return np.arange(len(said) + 3, dtype=np.float32).reshape(1, -1, 1), np.array([len(said)])

    class Decoder:
        def run(self, _names, given):
            return [given["y"].astype(np.float32)]

    class Joiner:
        def run(self, _names, given):
            scores, step = np.zeros((1, 7), np.float32), int(given["encoder_out"][0, 0])
            scores[0, 0] = leans[step]
            scores[0, said[step]] += .5
            return [scores]
    monkeypatch.setattr(ears, "_sessions", lambda _home: [Encoder(), Decoder(), Joiner()])
    read = ears.VietnameseReader(tmp_path)
    assert read(bytes(32000)) == "xin chà"
    leans[:] = [1] * len(said)
    assert read(bytes(32000)) == "", "a cough"
