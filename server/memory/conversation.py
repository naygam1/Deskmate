"""Short-term conversation history.

A bounded list of the last messages. Given a file path it also survives a
restart; without one it lives in memory only.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class Turn:
    role: str  # "user" | "assistant"
    content: str

    def as_message(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


class ConversationMemory:
    """Ring buffer of the last `max_turns` messages.

    `max_turns` counts messages, not exchanges. The buffer is hard-capped so
    memory cannot grow without bound no matter who calls it.
    """

    def __init__(self, max_turns: int = 20, path: str | Path | None = None) -> None:
        if max_turns < 1:
            raise ValueError("max_turns must be >= 1")
        self._max_turns = max_turns
        self._lock = threading.Lock()
        self._path = Path(path) if path else None
        self._turns: list[Turn] = self._load()

    @property
    def max_turns(self) -> int:
        return self._max_turns

    def add(self, role: str, content: str) -> None:
        self._append(Turn(role, content))

    def add_exchange(self, user_message: str, assistant_message: str) -> None:
        # one lock for both, so two chats at once never interleave their halves
        self._append(Turn("user", user_message), Turn("assistant", assistant_message))

    def _append(self, *turns: Turn) -> None:
        for turn in turns:
            if turn.role not in {"user", "assistant"}:
                raise ValueError(f"unsupported role: {turn.role}")
        with self._lock:
            self._turns.extend(turns)
            if len(self._turns) > self._max_turns:
                del self._turns[: len(self._turns) - self._max_turns]
            self._save()

    def as_messages(self) -> list[dict[str, str]]:
        with self._lock:
            return [t.as_message() for t in self._turns]

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()
            self._save()

    def __len__(self) -> int:
        with self._lock:
            return len(self._turns)

    # -- disk ---------------------------------------------------------------

    def _load(self) -> list[Turn]:
        if not self._path or not self._path.is_file():
            return []
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            turns = [Turn(d["role"], str(d["content"])) for d in data
                     if d["role"] in ("user", "assistant")]
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("could not read saved conversation; starting fresh", exc_info=True)
            return []
        return turns[-self._max_turns:]

    def _save(self) -> None:
        """Write atomically. A disk problem must never break chat."""
        if not self._path:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(dir=self._path.parent, suffix=".tmp")
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump([t.as_message() for t in self._turns], out, ensure_ascii=False)
            os.replace(temporary, self._path)
        except OSError:
            log.warning("could not save the conversation", exc_info=True)
