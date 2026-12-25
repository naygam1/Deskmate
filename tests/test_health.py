"""Health and status endpoints."""

from __future__ import annotations

from conftest import FakeLLM, make_client


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "deskmate": "online"}


def test_status_reports_llm_backend(client, fake_llm):
    response = client.get("/api/status")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert body["model"] == fake_llm.model
    assert body["llm_available"] is True
    assert body["memory"]["max_messages"] == 6
    assert body["persona"]["name"] == "Nova"


def test_status_reports_unavailable_llm():
    from server.brain.llm import LLMUnavailableError
    from conftest import BrokenLLM

    with make_client(BrokenLLM(LLMUnavailableError("nope"))) as client:
        body = client.get("/api/status").json()
        assert body["llm_available"] is False


def test_status_includes_uptime(client):
    assert client.get("/api/status").json()["uptime_s"] >= 0
