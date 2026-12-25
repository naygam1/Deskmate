"""What the server has to know. Deskmate.pyw starts it and passes this on in environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass

from .character import DATA


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: str = str(DATA)
    mock: bool = False  # answers without a model, for tests

    ui_username: str | None = None
    ui_password_hash: str | None = None
    ui_session_hours: float = 24.0 * 365
    ui_cookie_secure: bool = False
    device_token: str | None = None  # the window's own, for the PC side of the phone app

    max_history_messages: int = 40
    max_message_chars: int = 4000
    memory_search_limit: int = 5
    scheduler_tick_seconds: float = 30.0

    @property
    def ui_auth_enabled(self) -> bool:
        return bool(self.ui_username and self.ui_password_hash)


def load_settings() -> Settings:
    from .auth.security import hash_password

    env = os.environ
    password = env.get("DESKMATE_PASSWORD")
    return Settings(
        host=env.get("DESKMATE_HOST") or "127.0.0.1", port=int(env.get("DESKMATE_PORT") or 8765), data_dir=env.get("DESKMATE_DATA") or str(DATA),
        mock=env.get("DESKMATE_MOCK") == "1", ui_username=env.get("DESKMATE_USER") or None,
        ui_password_hash=hash_password(password) if password else None, device_token=env.get("DESKMATE_DEVICE_TOKEN") or None)
