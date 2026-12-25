"""Lines worth having ready, so they play the moment they are needed."""

from datetime import datetime

from server.language import vietnamese

from .checkins import LINES as CHECK_INS
from .pet import LINES

HELLO_AGAIN = ("Hey, there you are.", "Hi! Good to see you.", "I'm here.")
EXTRA = (*HELLO_AGAIN, "Okay, I'll talk.", "Got it.", "One sec.", "Good night.")

TOO_LOUD = ("That's pretty loud.", "Could you bring the volume down a little?", "Everyone can hear you, you know.", "Inside voice, please.")
STILL_LOUD = ("Still too loud.", "Hey, volume!", "A bit quieter, please.", "I can keep this up all day. Quieter, please.", "Shh.")

# while something rings, one after the other
MORNING = ("It's {time}. Time to get up.", "You asked me to wake you, so here I am.", "I'll keep going until you move.",
           "Still in bed?", "Come on, up you get.", "Please get up.")
LATER = ("It's {time}.", "You asked me to tell you, so I'm telling you.", "I'll keep going until you answer.", "Are you there?")
TIMER = ("Time's up.", "Your timer is done.", "Are you going to get that?", "Hey, the timer.")
STOPPED, SNOOZED = "Good. You're up.", "Okay, {minutes} more."

COMMON = [*EXTRA, *TOO_LOUD, *STILL_LOUD, *TIMER, *MORNING[1:], *LATER[1:], *(line for group in LINES.values() for line in group),
          *(line for group in CHECK_INS.values() for line in group if "{" not in line)]

ONES = ("", *"""one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen
        seventeen eighteen nineteen""".split())
TENS = ("", "", "twenty", "thirty", "forty", "fifty")


def spoken(minute: int) -> str:
    """A time as it is said: "seven thirty", "eight o'clock", "noon"."""
    if vietnamese():
        return clock(minute, False)  # language.say() makes words of that
    hour, rest = divmod(minute, 60)
    if rest == 0 and hour in (0, 12):
        return "noon" if hour else "midnight"
    if rest >= 20:
        words = f"{TENS[rest // 10]} {ONES[rest % 10]}".strip()
    else:
        words = "o'clock" if rest == 0 else f"oh {ONES[rest]}" if rest < 10 else ONES[rest]
    return f"{ONES[(hour + 11) % 12 + 1]} {words}"


def clock(minute: int, clock24: bool) -> str:
    hour, rest = divmod(minute, 60)
    return f"{hour}:{rest:02}" if clock24 else f"{(hour + 11) % 12 + 1}:{rest:02} {'am' if hour < 12 else 'pm'}"


def span(seconds: float) -> str:
    """"40 s", "8 min" or "1 h 5 min"."""
    if seconds < 60:
        return f"{max(1, round(seconds))} s"
    hours, minutes = divmod(round(seconds / 60), 60)
    return " ".join(part for part in (f"{hours} h" * bool(hours), f"{minutes} min" * bool(minutes)) if part)


def ringing(call: dict) -> list[str]:
    """What is said while this rings, in turn."""
    lines = TIMER if call["kind"] == "timer" else MORNING if 240 <= call["minute"] < 720 else LATER
    first, *others = (line.replace("{time}", spoken(call["minute"] or 0)) for line in lines)
    label = [f"{call['label']}. Remember?"] if call["label"] and (call["label"].isascii() or vietnamese()) else []
    return [first, *label, *others]


def slept_through(call: dict, clock24: bool) -> str:
    at = datetime.fromtimestamp(call["at"])
    if call["kind"] == "timer":
        return f"Your {call['label'] or span(call['seconds'])} timer's been done since {clock(at.hour * 60 + at.minute, clock24)}."
    day = "" if at.date() == datetime.now().date() else f"{at:%A}'s "
    return f"You slept through {day or 'the '}{clock(call['minute'], clock24)} alarm."
