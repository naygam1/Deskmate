"""The language model, as the Brain sees it. It runs in the window's engine on this PC; nothing goes to the internet."""

from __future__ import annotations

import abc
import asyncio
import json
import logging
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass

log = logging.getLogger(__name__)
LOADING = 190.0  # seconds for the model to load, the first time from a slow disk


class LLMError(RuntimeError):
    """Any failure while talking to the LLM. Never allowed to escape as a crash."""


class LLMUnavailableError(LLMError):
    """There is no model to ask."""


class LLMTimeoutError(LLMError):
    """The model did not answer in time."""


@dataclass
class LLMReply:
    text: str
    model: str
    backend: str
    latency_ms: int


class LLMProvider(abc.ABC):
    """Minimal contract the Brain depends on."""

    name: str = "base"
    model: str = ""

    @abc.abstractmethod
    def complete(self, system_prompt: str, messages: list[dict[str, str]], **options) -> str:
        """Return assistant text for the given conversation, or raise LLMError. `options` go to the engine: temperature, max_tokens."""

    def stream(self, system_prompt: str, messages: list[dict[str, str]]) -> Iterator[str]:
        text = self.complete(system_prompt, messages)
        if text:
            yield text

    def is_available(self) -> bool:
        """Cheap reachability check used by /api/status. Must never raise."""
        return True

    def info(self) -> dict:
        return {"backend": self.name, "model": self.model}


def _chat_messages(system_prompt: str, messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """One system message, first.

    Notes added during a turn (memory, calendar, screen) join it. Sent after the user's line instead, small chat templates answer in a
    transcript style, sometimes starting with the word "assistant".
    """
    notes = [m["content"] for m in messages if m["role"] == "system"]
    system = "\n\n".join([system_prompt, *notes])
    turns: list[dict[str, str]] = []
    for m in messages:  # some chat templates refuse two turns in a row from the same side
        if m["role"] == "system":
            continue
        if turns and turns[-1]["role"] == m["role"]:
            turns[-1] = {"role": m["role"], "content": f'{turns[-1]["content"]}\n{m["content"]}'}
        else:
            turns.append(dict(m))
    return [{"role": "system", "content": system}, *turns]


class MockProvider(LLMProvider):
    """Answers without a model, for tests."""

    name = "mock"
    model = "mock-echo"

    def complete(self, system_prompt: str, messages: list[dict[str, str]], **options) -> str:
        last = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "").strip()
        return f"(mock) Noted: {last}" if last else "You went quiet on me... say something?"


class LocalProvider(LLMProvider):
    """The model in the window's engine (client/vision.py). The window gives out the address and key, and loads it first when it sleeps."""

    name = "pc"

    def __init__(self, hub, timeout: float = 120.0, temperature: float = 0.8, max_tokens: int = 512) -> None:
        self.hub, self.timeout, self.temperature, self.max_tokens = hub, timeout, temperature, max_tokens

    @property
    def model(self) -> str:  # type: ignore[override]
        return self.hub.info.get("model", "")

    def is_available(self) -> bool:
        return bool(self.hub.online and self.hub.info.get("brain") and self.hub.loop)

    def _engine(self) -> dict:
        if not self.is_available():
            raise LLMUnavailableError("the window on the PC isn't open")
        try:
            answer = asyncio.run_coroutine_threadsafe(self.hub.ask({"engine": True}, LOADING), self.hub.loop).result(LOADING + 5)
        except Exception as exc:  # offline, busy, timed out
            raise LLMUnavailableError(f"the model didn't start ({exc})") from exc
        if answer.get("failed"):
            raise LLMUnavailableError(answer.get("say") or "the model didn't start")
        return json.loads(answer["say"])

    def _lines(self, system_prompt: str, messages: list[dict[str, str]], options: dict) -> Iterator[str]:
        engine = self._engine()
        body = {"messages": _chat_messages(system_prompt, messages), "temperature": self.temperature, "max_tokens": self.max_tokens, "stream": True,
                "chat_template_kwargs": {"enable_thinking": False}, **options}
        request = urllib.request.Request(engine["url"] + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json", "Authorization": f"Bearer {engine['key']}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                for raw in response:
                    yield raw.decode("utf-8", "replace").strip()
        except urllib.error.HTTPError as exc:
            raise LLMError(f"the model answered HTTP {exc.code}: {exc.read().decode('utf-8', 'replace')[:200]}") from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            if isinstance(getattr(exc, "reason", exc), TimeoutError):
                raise LLMTimeoutError(f"no answer within {self.timeout:.0f} s") from exc
            raise LLMUnavailableError(f"the model can't be reached ({exc})") from exc
        except (OSError, ValueError) as exc:
            raise LLMError(f"the answer broke off ({exc})") from exc

    def stream(self, system_prompt: str, messages: list[dict[str, str]], **options) -> Iterator[str]:
        for line in self._lines(system_prompt, messages, options):
            if not line.startswith("data:") or line == "data: [DONE]":
                continue
            try:
                piece = json.loads(line[5:])["choices"][0]["delta"].get("content")
            except (ValueError, KeyError, IndexError, TypeError):
                continue
            if piece:
                yield piece

    def complete(self, system_prompt: str, messages: list[dict[str, str]], **options) -> str:
        return "".join(self.stream(system_prompt, messages, **options)).strip()
