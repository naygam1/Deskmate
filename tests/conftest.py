"""Shared pytest fixtures.

Every test talks to a pretend model, and works in a data folder of its own where a character called Nova was picked.
"""

from __future__ import annotations

import gc
import json
import os
import sys
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
HOME = Path(tempfile.mkdtemp(prefix="deskmate-test-"))
os.environ["DESKMATE_DATA"] = str(HOME)  # before anything of the program is imported
(HOME / "characters" / "nova").mkdir(parents=True)
(HOME / "characters" / "nova" / "character.json").write_text(json.dumps({"name": "Nova", "about": "A test."}), encoding="utf-8")
(HOME / "character.txt").write_text("nova", encoding="utf-8")

from server.brain.brain import Brain  # noqa: E402
from server.brain.llm import LLMProvider  # noqa: E402
from server.config import Settings  # noqa: E402
from server.main import create_app  # noqa: E402
from server.memory.conversation import ConversationMemory  # noqa: E402


@pytest.fixture(autouse=True)
def still(monkeypatch):
    """Windows jump to the end of their animations, so tests never wait for them."""
    from client import motion
    monkeypatch.setattr(motion, "enabled", lambda: False)


@pytest.fixture(autouse=True)
def swept(request):
    """What is left of a window goes here, in the main thread: thrown away in another one, each picture holds that up for a second."""
    yield
    if "tk" in vars(request.module) or "tkinter" in request.function.__code__.co_names:
        gc.collect()


class FakeLLM(LLMProvider):
    """Records what it was asked and returns a canned reply."""

    name = "fake"
    model = "fake-model-1"

    def __init__(self, reply: str = "Hey! I'm here.", available: bool = True):
        self.reply = reply
        self._available = available
        self.calls: list[tuple[str, list[dict]]] = []

    def is_available(self) -> bool:
        return self._available

    def complete(self, system_prompt: str, messages: list[dict[str, str]], **options) -> str:
        self.calls.append((system_prompt, list(messages)))
        return self.reply


class BrokenLLM(LLMProvider):
    """Raises whatever error the test asks for."""

    name = "broken"
    model = "none"

    def __init__(self, error: Exception):
        self.error = error

    def is_available(self) -> bool:
        return False

    def complete(self, system_prompt: str, messages: list[dict[str, str]], **options) -> str:
        raise self.error


def make_settings(**overrides) -> Settings:
    return Settings(**{"mock": True, "max_history_messages": 6, "max_message_chars": 200, "data_dir": tempfile.mkdtemp(prefix="deskmate-test-"), **overrides})


def make_brain(provider: LLMProvider, **overrides) -> Brain:
    return Brain(provider=provider, memory=ConversationMemory(max_turns=overrides.get("max_history_messages", 6)),
                 max_message_chars=overrides.get("max_message_chars", 200))


def make_client(provider: LLMProvider, **overrides) -> TestClient:
    return TestClient(create_app(make_settings(**overrides), brain=make_brain(provider, **overrides)))


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def client(fake_llm: FakeLLM) -> TestClient:
    with make_client(fake_llm) as c:
        yield c


@pytest.fixture
def brain(fake_llm: FakeLLM) -> Brain:
    return make_brain(fake_llm)
