"""Touch control: phone coordinates become clicks at the right place on the PC."""

import pytest

from client.pointer import KEYS, Pointer


class FakeSystem:
    def __init__(self, size=(2560, 1440)):
        self.screen, self.done = size, []

    def size(self):
        return self.screen

    def move(self, x, y):
        self.done.append(("move", x, y))

    def button(self, which, down):
        self.done.append(("button", which, down))

    def wheel(self, notches):
        self.done.append(("wheel", notches))

    def keys(self, codes, extended):
        self.done.append(("keys", codes))

    def type(self, text):
        self.done.append(("type", text))


def test_tap_maps_fractions_to_real_pixels():
    fake = FakeSystem()
    Pointer(fake).handle({"kind": "tap", "x": 0.5, "y": 0.25})
    assert fake.done == [("move", 1280, 360), ("button", "left", True), ("button", "left", False)]


def test_corners_stay_on_screen():
    fake = FakeSystem()
    p = Pointer(fake)
    p.handle({"kind": "tap", "x": 1.0, "y": 1.0})
    p.handle({"kind": "tap", "x": -3, "y": 7})
    assert fake.done[0] == ("move", 2559, 1439) and fake.done[3] == ("move", 0, 1439)


def test_drag_holds_the_button_until_up():
    fake = FakeSystem((1000, 1000))
    p = Pointer(fake)
    p.handle({"kind": "down", "x": 0.1, "y": 0.1})
    p.handle({"kind": "move", "x": 0.5, "y": 0.5})
    p.handle({"kind": "up", "x": 0.9, "y": 0.9})
    assert [d for d in fake.done if d[0] == "button"] == [("button", "left", True), ("button", "left", False)]
    assert ("move", 500, 500) in fake.done and not p.held


def test_stuck_button_is_released():
    fake = FakeSystem()
    p = Pointer(fake)
    p.handle({"kind": "down", "x": 0.2, "y": 0.2})
    p.release()
    p.release()  # twice is harmless
    assert fake.done[-1] == ("button", "left", False) and not p.held
    assert sum(1 for d in fake.done if d == ("button", "left", False)) == 1


def test_right_double_scroll_keys_text():
    fake = FakeSystem()
    p = Pointer(fake)
    p.handle({"kind": "right", "x": 0.5, "y": 0.5})
    p.handle({"kind": "double", "x": 0.5, "y": 0.5})
    p.handle({"kind": "scroll", "x": 0.5, "y": 0.5, "amount": -3})
    p.handle({"kind": "key", "key": "paste"})
    p.handle({"kind": "text", "text": "xin chào"})
    assert ("button", "right", True) in fake.done
    assert sum(1 for d in fake.done if d == ("button", "left", True)) == 2
    assert ("wheel", -3) in fake.done and ("keys", KEYS["paste"][0]) in fake.done
    assert fake.done[-1] == ("type", "xin chào")


def test_unknown_things_are_refused():
    with pytest.raises(ValueError):
        Pointer(FakeSystem()).handle({"kind": "key", "key": "format_c"})
    with pytest.raises(ValueError):
        Pointer(FakeSystem()).handle({"kind": "shell", "text": "rm -rf"})
