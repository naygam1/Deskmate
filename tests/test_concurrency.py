"""Concurrency check: a slow model must not stall the event loop.

Tested with a real async client over ASGI, because TestClient runs each request
in its own portal and would hide event-loop blocking.
"""

from __future__ import annotations

import asyncio
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from conftest import FakeLLM, make_brain, make_settings
from server.main import create_app


class SlowLLM(FakeLLM):
    def complete(self, system_prompt, messages):
        time.sleep(1.0)
        return "sorry, that took a while"


@pytest.fixture
def slow_app():
    return create_app(make_settings(), brain=make_brain(SlowLLM(reply="unused")))


def test_health_answers_while_chat_is_still_waiting(slow_app):
    async def scenario():
        transport = httpx.ASGITransport(app=slow_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            chat_task = asyncio.create_task(
                http.post("/api/chat", json={"message": "hi"})
            )
            await asyncio.sleep(0.2)  # let the chat request reach the slow model

            started = time.perf_counter()
            health = await http.get("/health")
            health_ms = (time.perf_counter() - started) * 1000

            chat = await chat_task
            return health, health_ms, chat

    with TestClient(slow_app):
        health, health_ms, chat = asyncio.run(scenario())

    assert health.status_code == 200
    assert chat.status_code == 200
    assert health_ms < 500, f"/health took {health_ms:.0f}ms while chat was blocked"
