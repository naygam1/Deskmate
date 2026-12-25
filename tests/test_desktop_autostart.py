"""Start-with-Windows writes and removes only Nova's own Run entry."""

import json
import sys

import pytest

import setup
from client import autostart

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows only")


@pytest.fixture
def scratch_key(monkeypatch):
    import winreg
    key = r"Software\NovaTest\Run"
    monkeypatch.setattr(autostart, "KEY", key)
    winreg.CreateKey(winreg.HKEY_CURRENT_USER, key)
    yield
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\NovaTest")


def test_turn_on_and_off(scratch_key):
    assert autostart.enabled() is False
    autostart.set_enabled(True)
    assert autostart.enabled() is True
    autostart.set_enabled(False)
    autostart.set_enabled(False)  # already off: no error
    assert autostart.enabled() is False


def test_command_uses_pythonw_and_the_launcher():
    cmd = autostart.command()
    assert "pythonw.exe" in cmd.lower() and cmd.endswith('Deskmate.pyw" --boot')


def test_a_newer_version_gets_its_parts_before_it_opens(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "ROOT", tmp_path)
    monkeypatch.setattr(setup, "DONE", tmp_path / "done.json")
    wanted = tmp_path / "requirements.txt"
    wanted.write_text("a==1")
    assert not setup.outdated()  # Start never ran here
    setup.DONE.write_text(json.dumps({"python": setup.sum_of(wanted)}))
    assert not setup.outdated()
    wanted.write_text("a==2")
    assert setup.outdated()
