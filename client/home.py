"""The server on this PC (server/main.py): started with the window, and ended with it.

Only this window can reach it, until the phone app is let in under Settings. Its password lies readable in the data folder, because
Settings has to show it; it opens nothing but this program.
"""

from __future__ import annotations

import ctypes
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from server.character import ROOT

from .alarms import keep
from .api import Client, DeskmateError
from .voice import PYTHON

PORT = 8765
EASY = "abcdefghjkmnpqrstuvwxyz23456789"  # nothing that looks like something else, for typing it into the phone


def _free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def address() -> str:
    """This PC in the home network. Nothing is sent: connecting a UDP socket only makes Windows choose the way out."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class Home:
    def __init__(self, data: Path, command: list[str] | None = None) -> None:
        self.data, self.command = data, command or [PYTHON, "-m", "server.main"]
        self._process: subprocess.Popen | None = None
        self._lock, self._closed = threading.Lock(), False
        try:
            saved = json.loads((data / "home.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            saved = {}
        self.port = int(saved.get("port") or PORT)
        self.user = saved.get("user") or "deskmate"
        self.password = saved.get("password") or "-".join("".join(secrets.choice(EASY) for _ in range(4)) for _ in range(3))
        self.token = saved.get("token") or secrets.token_urlsafe(24)

    def _keep(self) -> None:
        self.data.mkdir(parents=True, exist_ok=True)
        keep(self.data / "home.json", {"port": self.port, "user": self.user, "password": self.password, "token": self.token})

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    @property
    def running(self) -> bool:
        return bool(self._process and self._process.poll() is None)

    def phone(self) -> dict:
        """What the phone app asks for."""
        return {"address": f"{address()}:{self.port}", "user": self.user, "password": self.password}

    def start(self, again: bool = False) -> None:
        """Not on the window's thread. `again`: another one, because who may reach it has changed."""
        from .app import load_config
        from .vision import job

        with self._lock:
            if self._closed or self.running and not again:
                return
            self._stop()
            for _ in range(30):  # the one before may still be going
                if _free(self.port):
                    break
                time.sleep(.1)
            else:
                self.port = next(port for port in range(self.port + 1, self.port + 200) if _free(port))
            self._keep()
            with open(self.data / "server.log", "w", encoding="utf-8") as log:
                self._process = subprocess.Popen(
                    self.command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    env={**os.environ, "DESKMATE_HOST": "0.0.0.0" if load_config().get("phone") else "127.0.0.1", "DESKMATE_PORT": str(self.port), "DESKMATE_DATA": str(self.data),
                         "DESKMATE_USER": self.user, "DESKMATE_PASSWORD": self.password, "DESKMATE_DEVICE_TOKEN": self.token, "PYTHONUTF8": "1"})
            if sys.platform == "win32":
                ctypes.windll.kernel32.AssignProcessToJobObject(job(), ctypes.c_void_p(int(self._process._handle)))

    def client(self, patience: float = 60.0) -> Client:
        """Signed in, as soon as the server answers. Not on the window's thread."""
        end = time.monotonic() + patience
        while True:
            self.start()
            client = Client(self.url)
            try:
                client.login(self.user, self.password)
                return client
            except DeskmateError:
                if self._closed or time.monotonic() > end:
                    raise
                time.sleep(.3)

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process and process.poll() is None:
            process.kill()  # everything it keeps is written at once, so nothing is lost
            process.wait(10)

    def close(self) -> None:
        self._closed = True
        self._stop()
