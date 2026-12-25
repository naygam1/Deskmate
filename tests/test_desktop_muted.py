"""Her voice switched off must show on the pet, so silence is never a mystery."""
from types import SimpleNamespace

from client.app import App


class Switch:
    def __init__(self, on): self.on = on
    def get(self): return self.on


def muted(voice, speak):
    app = SimpleNamespace(pet=SimpleNamespace(muted=None), voice=voice,
                          speak_var=Switch(speak))
    App._show_muted(app)
    return app.pet.muted


def test_muted_sign_only_when_she_has_a_voice_and_it_is_off():
    assert muted(object(), False) is True
    assert muted(object(), True) is False
    assert muted(None, False) is False  # no voice at all: nothing to unmute
