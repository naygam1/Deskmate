"""Start with Windows (the per-user Run key; no admin rights), and one-click shortcuts on the Desktop and in the Start menu."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from server.character import DATA, ROOT, current

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Deskmate"
LAUNCHER = ROOT / "Deskmate.pyw"
ICON = DATA / "deskmate.ico"

# Paths arrive as environment variables, so no quoting can break the script. An empty file becomes the link: the usual way,
# WScript.Shell, can't write letters that aren't in this Windows' own code page, like the one in a folder called Bạn.
_LINKS = r"""
$shell = New-Object -ComObject Shell.Application
$arguments = '-I "' + $env:DESKMATE_LAUNCHER + '"'
foreach ($folder in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $path = Join-Path $folder 'Deskmate.lnk'
    if (-not (Test-Path -LiteralPath $path)) { [IO.File]::WriteAllBytes($path, @()) }
    $link = $shell.NameSpace($folder).ParseName('Deskmate.lnk').GetLink
    if ($link.Arguments -eq $arguments) { continue }
    $link.Path = $env:DESKMATE_PYTHONW
    $link.Arguments = $arguments
    $link.WorkingDirectory = Split-Path $env:DESKMATE_LAUNCHER
    $link.SetIconLocation($env:DESKMATE_ICON, 0)
    $link.Description = 'Open Deskmate'
    $link.Save()
}
"""


def _pythonw() -> Path:
    exe = Path(sys.executable)
    return exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe


def command() -> str:
    return f'"{_pythonw()}" -I "{LAUNCHER}" --boot'


def ensure_shortcuts() -> None:
    """Make the shortcuts if they are missing, or if this folder was moved. Never raises:
    a shortcut is a convenience, not a reason not to open."""
    try:
        if not ICON.is_file() and (face := current().face):
            from PIL import Image, ImageOps

            ICON.parent.mkdir(parents=True, exist_ok=True)
            ImageOps.fit(Image.open(face).convert("RGBA"), (256, 256), centering=(.5, .2)).save(ICON, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        env = {**os.environ, "DESKMATE_PYTHONW": str(_pythonw()), "DESKMATE_LAUNCHER": str(LAUNCHER),
               "DESKMATE_ICON": str(ICON)}
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _LINKS],
                       env=env, capture_output=True, timeout=30, creationflags=0x08000000)
    except Exception as exc:  # noqa: BLE001
        print(f"could not make the shortcuts: {exc}")


def enabled() -> bool:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            return bool(winreg.QueryValueEx(key, NAME)[0])
    except OSError:
        return False


def set_enabled(on: bool) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
