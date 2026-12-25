"""What's on today: reminders due before midnight and today's schedule, in a sentence or two.

Worked out here from the lists the server already has, so it is instant and never
invented by the language model.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from server.language import clock, vietnamese
from server.recurrence import falls_on


def happens_on(routine: dict, day: date) -> bool:
    """Whether the routine starts on this date in the shared calendar."""
    try:
        first = date.fromisoformat(str(routine["first"]))
        return falls_on(first, routine.get("repeat", "Once"), routine.get("weekdays", []), day)
    except (KeyError, TypeError, ValueError):
        return False


def todays(reminders: list, routines: list, now: datetime | None = None) -> list[tuple[str, str, str]]:
    """(HH:MM, title, "reminder" or "plan") for the rest of today, earliest first."""
    now = now or datetime.now()
    items = []
    for reminder in reminders or []:
        if reminder.get("status", "pending") != "pending":
            continue
        try:
            due = datetime.fromtimestamp(float(reminder["next_due"]), now.tzinfo)
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            continue
        if due.date() == now.date():
            items.append((due.strftime("%H:%M"), str(reminder.get("title", "")), "reminder"))
    clock = now.strftime("%H:%M")
    for routine in routines or []:
        start, end = routine.get("start", ""), routine.get("end", "")
        title = str(routine.get("title", ""))
        if happens_on(routine, now.date()):
            if routine.get("all_day"):
                items.append(("All day", title, "plan"))
            elif start > end or end > clock:
                items.append((start, title, "plan"))
        if not routine.get("all_day") and start > end and clock < end and happens_on(routine, now.date() - timedelta(days=1)):
            items.append(("00:00", title, "plan"))
    return sorted(items, key=lambda item: (item[0] != "All day", item))


def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def brief(items: list, now: datetime | None = None) -> str:
    """A short hello with today's list."""
    hour = (now or datetime.now()).hour
    if vietnamese():
        hello = "Chào buổi sáng." if 4 <= hour < 12 else "Chào bạn." if hour < 18 else "Chào buổi tối."
        parts = [f"{title} cả ngày" if at == "All day" else f"{title} lúc {clock(*map(int, at.split(':')))}" for at, title, _kind in items[:4]]
        parts += [f"{len(items) - 4} việc nữa"] * (len(items) > 4)
        return f"{hello} " + (f"Hôm nay bạn có {', '.join(parts[:-1])}{' và ' * (len(parts) > 1)}{parts[-1]}." if parts else
                              "Hôm nay bạn không có gì trong danh sách. Cứ thoải mái nhé.")
    hello = "Good morning." if 4 <= hour < 12 else "Hey." if hour < 18 else "Good evening."
    if not items:
        return f"{hello} There is nothing on your list today. Enjoy it."
    parts = [f"{title} all day" if at == "All day" else f"{title} at {at}" for at, title, _kind in items[:4]]
    more = len(items) - len(parts)
    line = _join(parts) + (f", plus {more} more" if more > 0 else "")
    return f"{hello} Today you've got {line}."


HELP_VIETNAMESE = (
    "Mình làm được những việc này:\n"
    "\u2022 Nói chuyện gì cũng được. Gõ bên dưới, hoặc nhấn Ctrl+Alt+V rồi nói với mình.\n"
    "\u2022 \"Nhắc mình gọi cho mẹ lúc 6 giờ chiều\". Đến giờ mình sẽ báo.\n"
    "\u2022 \"Mở Spotify\", \"tìm file báo cáo\". Mình hỏi trước khi thay đổi gì.\n"
    "\u2022 Ctrl+Alt+C là chế độ điều khiển: mình dùng chuột của bạn để làm việc trên máy này. Việc nhanh như \"bật nhạc lofi\", việc dài như "
    "\"đánh cờ với máy\". Mình nhìn ảnh của cửa sổ đang làm. Ảnh chỉ dùng trên máy này và mình không giữ lại.\n"
    "\u2022 \"Nhìn màn hình của mình đi\". Chỉ khi bạn cho phép.\n"
    "\u2022 Copied text: chép đoạn chữ nào đó, nhấn nút đó, mình sẽ giải thích.\n"
    "\u2022 Focus: 25 phút tập trung, rồi mình nhắc bạn nghỉ.\n"
    "\u2022 Ctrl+Alt+A để hỏi mình từ bất cứ đâu. Ctrl+Alt+M tắt tiếng mình, Ctrl+Alt+X tắt micro của bạn."
)
HELP = (
    "Here is what I can do:\n"
    "\u2022 Talk about anything. Type below, or press Ctrl+Alt+V and we talk out loud.\n"
    "\u2022 \"Remind me to call mom at 6pm\". I'll tell you when it's time.\n"
    "\u2022 \"Open Spotify\", \"find my file report\". I ask before changing anything.\n"
    "\u2022 Ctrl+Alt+C is control mode: I do things on this PC with your mouse. Quick ones, like \"play some lofi\", and long ones, "
    "like \"play chess against a bot\". I look at a picture of the window I'm working in. It's only used on this PC and I don't keep it.\n"
    "\u2022 \"Look at my screen\". Only when you let me.\n"
    "\u2022 Copied text: copy something, press it, and I'll explain it.\n"
    "\u2022 Focus: 25 minutes of work, then I tell you to take a break.\n"
    "\u2022 Ctrl+Alt+A asks me from anywhere. Ctrl+Alt+M mutes me, Ctrl+Alt+X your microphone."
)
