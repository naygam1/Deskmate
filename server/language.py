"""English or Vietnamese: what the character speaks and understands.

The program itself thinks in English. What it says by itself goes out through say(), which knows those sentences in Vietnamese
(vietnamese.txt). What the user wants in Vietnamese comes in through english(): the model on this PC writes it as the English command.
So reminders, alarms and orders are worked out in one place, whatever language they were asked for in.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from . import character

LANGUAGES = ("en", "vi")
FILE = "language.txt"


def vietnamese() -> bool:
    try:
        return (character.DATA / FILE).read_text(encoding="utf-8").strip() == "vi"
    except OSError:
        return False


def choose(code: str) -> None:
    if code not in LANGUAGES:
        raise ValueError("Pick English or Tiếng Việt.")
    character._write(character.DATA / FILE, code)


# what the model is told about it, wherever it writes something for the user
_SPEAK = {
    False: "Always answer in English, in Latin letters only, even if asked in another language.",
    True: "Always answer in Vietnamese (tiếng Việt có dấu), whatever language you are asked in and whatever language the notes, the examples and "
          "the chat so far are in. Talk the way young Vietnamese friends chat, never like a translation: you are 'mình' and they are 'bạn', "
          "unless they call themselves or you something else (anh, em, chị, tớ, tao): then answer with the pair that belongs to it."}


def rule() -> str:
    return _SPEAK[vietnamese()]


# -- its own sentences ------------------------------------------------------------------------------------

_ONES = """one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen""".split()
_NUMBERS = {**{word: n for n, word in enumerate(_ONES, 1)}, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_DAYS = dict(zip("monday tuesday wednesday thursday friday saturday sunday".split(),
                 ("thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật")))
_MONTHS = "january february march april may june july august september october november december".split()
_WORDS = {**_DAYS, **{day[:3]: name for day, name in _DAYS.items()}, **{name: f"tháng {n}" for n, month in enumerate(_MONTHS, 1) for name in (month, month[:3])}, "today": "hôm nay", "tomorrow": "ngày mai", "tonight": "tối nay",
          "hour": "tiếng", "hours": "tiếng", "h": "tiếng", "minute": "phút", "minutes": "phút", "min": "phút", "second": "giây", "seconds": "giây", "s": "giây",
          "daily": "mỗi ngày", "from": "từ", "starting": "bắt đầu từ", "and": "và", "then": "rồi", "at": "lúc", "on": ""}
_DAY = "|".join((*_DAYS, *(day[:3] for day in _DAYS)))
_NUMBER = re.compile(rf"\b(?:(twenty|thirty|forty|fifty)(?:[- ]({'|'.join(_ONES[:9])}))?|({'|'.join(_ONES)}))\b", re.I)
_CLOCK = re.compile(r"\b(\d\d?)(?::(\d\d))?(?: ?([ap])m\b|(?<=:\d\d)(?!\d))", re.I)
# what a {t} in vietnamese.txt may be: only words of time, so that nothing else is taken for one
_TIME = (rf"(?:\d+(?:[:-]\d+)*|every|weekdays|weekends|day|week|[ap]m|giờ|{'|'.join(_NUMBERS)}|{'|'.join(filter(None, _WORDS))}|"
         rf"{'|'.join(sorted({part for word in _WORDS.values() for part in word.split()}, key=len, reverse=True))}|sáng|trưa|chiều|tối|đêm)")


def clock(hour: int, minute: int, half: bool = False) -> str:
    """7:30 as it is said: "7 giờ 30", or with the part of the day "7 giờ 30 sáng"."""
    if not half:
        return f"{hour} giờ" + f" {minute:02}" * bool(minute)
    part = "đêm" if hour in (0, 22, 23) else "sáng" if hour < 11 else "trưa" if hour < 13 else "chiều" if hour < 18 else "tối"
    return f"{(hour + 11) % 12 + 1} giờ{f' {minute:02}' * bool(minute)} {part}"


def time_words(text: str) -> str:
    """"7:30 am tomorrow" or "every Monday and Friday" in Vietnamese."""
    text = _NUMBER.sub(lambda m: str(_NUMBERS[(m[3] or m[1]).lower()] + _NUMBERS.get((m[2] or "").lower(), 0)), text)
    text = re.sub(r"\b(\d{4})-(\d\d)-(\d\d)\b", r"ngày \3/\2/\1", text)
    text = _CLOCK.sub(lambda m: clock(int(m[1]) % 12 + 12 * (m[3] in "pP") if m[3] else int(m[1]), int(m[2] or 0), bool(m[3])), text)
    text = re.sub(rf"\bevery ((?:{_DAY})(?:(?:,| and) (?:{_DAY}))*)\b", r"\1 hàng tuần", text, flags=re.I)
    text = text.replace("every day", "mỗi ngày").replace("every week", "mỗi tuần")
    text = re.sub(r"\bon weekdays\b", "từ thứ Hai đến thứ Sáu", text)
    text = re.sub(r"\bon weekends\b", "cuối tuần", text)
    text = re.sub(r"\bevery (\d+ \w+)", r"cứ \1 một lần", text)
    text = re.sub(r"(?<=[a-z]) and (?=\d)", " ", text)  # one hour and thirty minutes
    text = re.sub(r"(?<![\w/])[A-Za-z]+(?!\w)", lambda m: _WORDS.get(m[0].lower(), m[0]), text)
    return " ".join(text.split())


@lru_cache(maxsize=1)
def _lines() -> list[tuple[re.Pattern, str]]:
    found = []
    for line in Path(__file__).with_name("vietnamese.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            ours, theirs = line.split(" = ")
            pattern = re.escape(ours).replace(r"\{\}", "(.+?)").replace(r"\{t\}", rf"(?P<t>(?i:{_TIME}(?:,? {_TIME})*))")
            count = iter(range(1, 9))
            pattern = re.sub(r"\?P<t>", lambda _: f"?P<t{next(count)}>", pattern)
            count = iter(range(1, 9))
            found.append((re.compile(pattern, re.S), re.sub(r"\{t?\}", lambda _, count=count: f"{{{next(count)}}}", theirs)))
    return found


def _one(text: str) -> str:
    """This sentence in Vietnamese, or "" when it isn't one of its own."""
    for pattern, line in _lines():
        m = pattern.fullmatch(text)
        if m:
            times = {pattern.groupindex[name] for name in pattern.groupindex}
            parts = ["", *(time_words(part) if n in times else _one(part) or part for n, part in enumerate(m.groups(), 1))]
            said = line.format(*parts)
            return said[:1].upper() + said[1:] if 1 in times else said
    return ""


def say(text: str) -> str:
    """What it is about to say or show, in the language that was picked. What the model wrote, or what is Vietnamese already, stays as it is."""
    if not text or not vietnamese():
        return text
    return _one(text) or " ".join(_one(part) or part for part in re.split(r"(?<=[.!?…]) +", text))


# -- what the user wants ----------------------------------------------------------------------------------

_WISHES = (r"\b(?:nhắc|báo thức|hẹn giờ|hết giờ|đếm ngược|gọi|đánh thức|lịch|nhớ|quên|ghi|màn hình|mở|đóng|tắt|bật|tìm|kiếm|âm lượng|tiếng|to lên|lớn lên|"
           r"nhỏ lại|nhỏ xuống|tăng|giảm|bài|nhạc|phát|dừng|ngừng|tiếp|chuyển|quay lại|trang|tạo|gõ|viết|nhắn|gửi|bấm|nhấn|ấn|click|cuộn|kéo|khóa|khoá|khởi động|đổi tên|"
           r"thư mục|file|tệp|hủy|huỷ|bỏ|xóa|xoá|thêm|đặt|xem|nhìn|chơi|đánh|chạy|vào|bao lâu)\b")

RULES = """Someone talks in Vietnamese to {name}, a companion on their PC. Say the same in one short English sentence, the way it is said to a computer.
What is to be reminded of, remembered, written, sent, searched for or put in the calendar stays in Vietnamese, word for word, and so do names, titles, file names and the words on a button. Leave out {name}'s name and polite words. Times are like 6pm, 7:30am or "in 10 minutes": sáng is am, chiều and tối are pm, 12 giờ trưa is noon. Days are like tomorrow, "on Friday", "on Friday next week" or "on 5 January". Folders are called desktop, documents, downloads, pictures, music and videos.

"Nhắc mình gọi cho mẹ lúc 6 giờ chiều mai nhé." remind me to gọi cho mẹ at 6pm tomorrow
"Nửa tiếng nữa nhắc tôi uống thuốc." remind me to uống thuốc in 30 minutes
"Nhắc tôi đón con ngày mai lúc 16 giờ 30." remind me to đón con at 4:30pm tomorrow
"Thứ sáu tuần sau 3 giờ chiều nhắc em trả sách." remind me to trả sách on Friday next week at 3pm
"nhac minh dong tien nha luc 9 gio sang ngay 5 thang 1" remind me to dong tien nha on 5 January at 9am
"Nhớ là sinh nhật mẹ mình là ngày 20 tháng 10." remember that sinh nhật mẹ mình là ngày 20 tháng 10
"Đặt báo thức 6 rưỡi sáng mai." set an alarm for 6:30am tomorrow
"Báo thức 6 giờ sáng các ngày trong tuần." set an alarm for 6am on weekdays
"20 phút nữa gọi mình dậy." wake me up in 20 minutes
"Tắt báo thức đi." cancel the alarm
"Có báo thức nào không?" what alarms do I have
"Hẹn giờ luộc trứng 10 phút." set a timer for 10 minutes called luộc trứng
"Còn bao lâu nữa thì xong?" how long is left on my timer
"Thêm vào lịch họp nhóm 2 giờ chiều thứ sáu hàng tuần." add họp nhóm every Friday at 2pm
"Lên lịch sinh nhật Lan 7 giờ tối mai." add sinh nhật Lan tomorrow at 7pm
"Mở YouTube tìm bài Lạc Trôi." open YouTube and search for Lạc Trôi
"Tìm quán cà phê gần đây trên Google." search for quán cà phê gần đây on Google
"Nhắn Nam trên Zalo là tối nay mình bận." message Nam on Zalo: tối nay mình bận
"Mở thư mục tải về." open the downloads folder
"Tìm file hóa đơn tháng 5." find the file hóa đơn tháng 5
"Tạo thư mục Ảnh Tết trong Tài liệu." create a folder called Ảnh Tết in documents
"Mở cài đặt âm thanh." open sound settings
"Đang mở những gì?" what's open
"Bấm vào nút Đồng ý." click Đồng ý
"Cuộn xuống chút." scroll down
"Cho âm lượng xuống 30." set the volume to 30
"To lên chút." volume up
"nho lai chut" volume down
"Bật nhạc lên." play music
"Dừng nhạc." pause
"Chuyển bài khác." next song
"Tắt máy đi." shut down the PC
"Hủy tắt máy." cancel the shutdown
"Nhìn màn hình của mình xem." look at my screen
"Dạo này công việc chán quá." work has been so boring lately

Write only the English sentence."""


def plain(text: str) -> str:
    """The same in small letters without accents."""
    return "".join(c for c in unicodedata.normalize("NFD", text.lower().replace("đ", "d")) if not unicodedata.combining(c))


_WISH, _BARE_WISH = re.compile(_WISHES), re.compile(r"\b" + plain(_WISHES[2:]))


def wish(text: str) -> bool:
    """Whether they may want something done. Anything else is only talk, and needs no English."""
    text = unicodedata.normalize("NFC", text.lower())  # many people type without accents
    return len(text) <= 300 and text[:1] != "(" and vietnamese() and bool((_BARE_WISH if text.isascii() else _WISH).search(text))


def english(ask: Callable[[str, str], str], text: str) -> str:
    """Their Vietnamese as the English command. `ask` is the model: it gets the rules and what they said."""
    said = ask(RULES.replace("{name}", character.me()), f'"{text}"').strip()
    return said.splitlines()[0].strip().strip('"').strip() if said else text


_FEW = {"mot": 1, "hai": 2, "ba": 3, "bon": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10, "muoi lam": 15, "hai muoi": 20, "ba muoi": 30}
_MINUTES = re.compile(rf"\b(\d+|{'|'.join(sorted(_FEW, key=len, reverse=True))}) ?(?:phut|p)\b")
_ASLEEP = re.compile(r"\b(?:them|(?:lat|chut|ti|xiu) nua|goi lai|ngu)\b")
_AWAKE = re.compile(r"\b(?:tat|dung|ngung|thoi|im|stop)\b|\b(?:day|duoc|biet|tinh|xong|nghe) roi\b|^(?:ok|day)\b")


def while_ringing(text: str) -> str:
    """What is said to an alarm or a timer that rings, as the English command: that has to work at once, without the model. "" when it is something else."""
    said = plain(text) if vietnamese() else ""
    if minutes := _MINUTES.search(said):
        return f"snooze {_FEW.get(minutes[1], minutes[1])} minutes"
    return "snooze" if _ASLEEP.search(said) else "stop" if _AWAKE.search(said) else ""
