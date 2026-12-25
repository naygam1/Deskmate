"""Springs, smooth scrolling, pages sliding in, fading windows and the pop-up menu."""
import time
import tkinter as tk

import pytest

from client import desktop, menu, motion


@pytest.fixture
def root(monkeypatch):
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("no graphical display")
    root.geometry("300x300+50+50")
    root.failures = []
    root.report_callback_exception = lambda kind, exc, trace: root.failures.append(repr(exc))
    monkeypatch.setattr(motion, "enabled", lambda: True)
    yield root
    root.destroy()


def wait(root, seconds=0.9):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.002)


def test_a_spring_starts_at_rest_and_settles():
    for damping in (1.0, 0.8):
        assert motion.spring(0, 0.4, damping) == pytest.approx(0)
        assert motion.spring(0.4 * 1.6, 0.4, damping) == pytest.approx(1, abs=0.01)
    assert max(motion.spring(t / 100, 0.4) for t in range(100)) <= 1  # no bounce unless asked
    assert max(motion.spring(t / 100, 0.4, 0.7) for t in range(100)) > 1
    assert motion.mix("#000000", "#ffffff", 0.5) == "#808080"


def test_starting_again_replaces_the_old_run(root):
    first, second, done = [], [], []
    motion.animate(root, "x", first.append, done=lambda: done.append("first"))
    motion.animate(root, "x", second.append, response=0.1, done=lambda: done.append("second"))
    wait(root, 0.3)
    assert len(first) == 1 and second[-1] == 1.0 and done == ["second"]


def test_animation_effects_off_jumps_to_the_end(root, monkeypatch):
    monkeypatch.setattr(motion, "enabled", lambda: False)
    steps, done = [], []
    motion.animate(root, "x", steps.append, done=lambda: done.append(1))
    assert steps == [1.0] and done == [1]


def test_a_window_closed_halfway_is_no_error(root):
    window = tk.Toplevel(root)
    motion.appear(window)
    motion.animate(window, "x", lambda p: window.title(str(p)))
    window.destroy()
    wait(root, 0.2)
    assert not root.failures


def test_wheel_turns_add_up_and_end_exactly(root):
    canvas = tk.Canvas(root, yscrollincrement=1, scrollregion=(0, 0, 100, 5000), highlightthickness=0)
    canvas.pack()
    root.update()
    motion.glide(canvas, 72)
    motion.glide(canvas, 72)
    wait(root, 0.7)
    assert canvas.canvasy(0) == 144
    motion.glide(canvas, 400)
    motion.glide(canvas, -44)  # turning back drops what was left of the way down
    wait(root, 0.7)
    assert canvas.canvasy(0) == 100


def test_a_page_ends_in_place_and_solid(root):
    under, page = tk.Frame(root, bg="red"), tk.Frame(root, bg="white")
    for frame in (under, page):
        frame.place(x=0, y=0, relwidth=1, relheight=1)
    under.tkraise()
    root.update()
    motion.page_in(page, 48)
    assert page.winfo_exists() and int(page.place_info()["x"]) > 0
    wait(root)
    assert int(page.place_info()["x"]) == 0
    if desktop.WINDOWS:
        import ctypes
        assert not ctypes.windll.user32.GetWindowLongW(page.winfo_id(), -20) & 0x80000
    assert not root.failures


def test_menu_skips_dividers_and_runs_the_choice(root, monkeypatch):
    monkeypatch.setattr(motion, "enabled", lambda: False)
    monkeypatch.setattr(desktop, "work_area", lambda root, point=None: (0, 0, 1600, 900))
    ran = []
    items = (("One", lambda: ran.append(1)), None, ("Two", lambda: ran.append(2), "mic", "Ctrl+Alt+V"))
    card = menu.Menu(root, items, 1590, 890)  # in the corner: it stays on the screen
    root.update()
    assert card.winfo_rootx() + card.winfo_width() <= 1600 and card.winfo_rooty() + card.winfo_height() <= 900
    card.move(1)
    card.move(1)
    assert card.chosen == 2
    card.pick(None)  # a divider does nothing
    card.pick(card.chosen)
    assert ran == [2] and not card.winfo_exists()
