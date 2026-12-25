"""Calendar date rules, shared by the window and the server."""
from datetime import date


def falls_on(first: date, repeat: str, weekdays: list[int], day: date) -> bool:
    if day < first:
        return False
    if repeat == "Daily":
        return True
    if repeat == "Weekly":
        return day.weekday() in (weekdays or [first.weekday()])
    if repeat == "Monthly":
        # A plan on the 31st skips months without a 31st.
        return day.day == first.day
    return repeat == "Once" and day == first
