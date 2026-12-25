"""Session store.

Sessions survive a restart, so the phone is not signed out every time
the PC reboots. Only a SHA-256 of each token is kept on disk: the file
cannot be used to sign in, and a missing or broken file just means signing in again.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path

TOKEN_BYTES = 32


def _key(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class SessionStore:
    def __init__(self, ttl_seconds: float, path: str | Path | None = None) -> None:
        self.ttl_seconds = ttl_seconds
        self.path = Path(path) if path else None
        self._sessions: dict[str, float] = {}  # sha256(token) -> expiry
        self._lock = threading.Lock()
        if self.path:
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                now = time.time()
                self._sessions = {k: float(v) for k, v in saved.items() if float(v) > now}
            except (OSError, ValueError, AttributeError, TypeError):
                pass

    def _save(self) -> None:
        """Atomic write; called with the lock held. A failed write only costs a sign-in."""
        if not self.path:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(self._sessions), encoding="utf-8")
            os.chmod(temp, 0o600)
            os.replace(temp, self.path)
        except OSError:
            pass

    def create(self) -> str:
        token = secrets.token_urlsafe(TOKEN_BYTES)
        now = time.time()
        with self._lock:
            self._sessions = {k: v for k, v in self._sessions.items() if v > now}
            self._sessions[_key(token)] = now + self.ttl_seconds
            self._save()
        return token

    def validate(self, token: str | None) -> bool:
        if not token:
            return False
        key = _key(token)
        with self._lock:
            expiry = self._sessions.get(key)
            if expiry is None:
                return False
            if expiry < time.time():
                self._sessions.pop(key, None)
                self._save()
                return False
        return True

    def destroy(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            if self._sessions.pop(_key(token), None) is not None:
                self._save()
