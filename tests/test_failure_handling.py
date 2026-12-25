"""LLM failure handling: the server must stay up and return useful errors."""

from __future__ import annotations

from conftest import BrokenLLM, FakeLLM, make_client
from server.brain.llm import LLMError, LLMTimeoutError, LLMUnavailableError


def test_unavailable_backend_returns_503():
    with make_client(BrokenLLM(LLMUnavailableError("backend down"))) as client:
        response = client.post("/api/chat", json={"message": "hello"})
        assert response.status_code == 503
        assert "unavailable" in response.json()["detail"].lower()


def test_timeout_returns_504():
    with make_client(BrokenLLM(LLMTimeoutError("too slow"))) as client:
        assert client.post("/api/chat", json={"message": "hello"}).status_code == 504


def test_generic_llm_error_returns_502():
    with make_client(BrokenLLM(LLMError("bad response shape"))) as client:
        assert client.post("/api/chat", json={"message": "hello"}).status_code == 502


def test_failed_reply_does_not_pollute_history(brain):
    brain.provider = BrokenLLM(LLMError("boom"))
    try:
        brain.chat("hello")
    except LLMError:
        pass
    assert len(brain.memory) == 0


def test_server_recovers_after_a_failed_request():
    llm = FakeLLM(reply="back online")
    provider = BrokenLLM(LLMError("boom"))

    with make_client(provider) as client:
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 502
        client.app.state.brain.provider = llm
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 200
        assert client.get("/health").status_code == 200


def test_slow_llm_does_not_block_health_endpoint():
    """A hung model must not take /health down with it."""
    import threading
    import time

    class SlowLLM(FakeLLM):
        def complete(self, system_prompt, messages):
            time.sleep(1.0)
            return "sorry, slow"

    with make_client(SlowLLM(reply="unused")) as client:
        results: dict[str, float] = {}

        def talk():
            started = time.perf_counter()
            client.post("/api/chat", json={"message": "hi"})
            results["chat_ms"] = (time.perf_counter() - started) * 1000

        thread = threading.Thread(target=talk)
        thread.start()
        time.sleep(0.15)

        started = time.perf_counter()
        assert client.get("/health").status_code == 200
        results["health_ms"] = (time.perf_counter() - started) * 1000

        thread.join(timeout=5)
        assert results["health_ms"] < results["chat_ms"]


def test_empty_model_reply_is_an_error_not_a_crash():
    with make_client(FakeLLM(reply="   ")) as client:
        response = client.post("/api/chat", json={"message": "hi"})
        assert response.status_code == 502
