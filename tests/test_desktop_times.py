from datetime import datetime

from client.app import minutes_until


def test_quick_times_pick_the_next_one():
    morning = datetime(2026, 12, 6, 7, 30)
    assert minutes_until(20, False, morning) == 12.5 * 60      # tonight
    assert minutes_until(9, True, morning) == 25.5 * 60        # tomorrow, though 9:00 is still ahead today
    late = datetime(2026, 12, 6, 21, 0)
    assert minutes_until(20, False, late) == 23 * 60           # 8 PM has passed: tomorrow's
