"""Chat endpoint behaviour and request validation."""

from __future__ import annotations

from conftest import FakeLLM, make_client


def test_chat_returns_reply(client, fake_llm):
    response = client.post("/api/chat", json={"message": "Hello Nova"})
    assert response.status_code == 200

    body = response.json()
    assert body["response"] == "Hey! I'm here."
    assert body["backend"] == "fake"
    assert body["latency_ms"] >= 0


def test_chat_passes_personality_system_prompt(client, fake_llm):
    client.post("/api/chat", json={"message": "Hi"})
    system_prompt, messages = fake_llm.calls[0]
    assert "Nova" in system_prompt
    assert "personal companion" in system_prompt
    assert messages == [{"role": "user", "content": "Hi"}]


def test_she_remembers_what_she_said_by_herself(client, fake_llm):
    client.post("/api/chat", json={"message": "Hi"})
    said = ["It's 3am. Bed. Now.", "I minimized everything, by the way."]
    client.post("/api/chat", json={"message": "why did you do that", "she_said": said})
    _, messages = fake_llm.calls[1]
    assert messages[-2] == {"role": "assistant", "content": "\n".join(said)}
    assert messages[-1] == {"role": "user", "content": "why did you do that"}
    history = client.get("/api/chat/history").json()["messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "assistant", "user", "assistant"]


def test_two_turns_in_a_row_are_joined_for_the_model():
    from server.brain.llm import _chat_messages
    out = _chat_messages("sys", [{"role": "assistant", "content": "a"}, {"role": "assistant", "content": "b"},
                                 {"role": "system", "content": "note"}, {"role": "user", "content": "c"}])
    assert out == [{"role": "system", "content": "sys\n\nnote"}, {"role": "assistant", "content": "a\nb"},
                   {"role": "user", "content": "c"}]


def test_chat_strips_whitespace(client, fake_llm):
    client.post("/api/chat", json={"message": "   spaced out   "})
    _, messages = fake_llm.calls[0]
    assert messages[0]["content"] == "spaced out"


def test_chat_rejects_missing_message(client):
    assert client.post("/api/chat", json={}).status_code == 422


def test_chat_rejects_wrong_type(client):
    assert client.post("/api/chat", json={"message": 123}).status_code == 422


def test_chat_rejects_empty_message(client):
    response = client.post("/api/chat", json={"message": ""})
    assert response.status_code == 422


def test_chat_rejects_whitespace_only_message(client):
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422


def test_chat_rejects_oversized_message(client):
    response = client.post("/api/chat", json={"message": "x" * 500})
    assert response.status_code == 413


def test_chat_rejects_malformed_json(client):
    response = client.post(
        "/api/chat", content="{not json", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422


def test_chat_survives_malformed_request_without_crashing(client):
    for payload in ({}, {"msg": "typo"}, {"message": None}, []):
        client.post("/api/chat", json=payload)
    assert client.get("/health").status_code == 200


def test_chat_returns_readable_validation_error(client):
    body = client.post("/api/chat", json={}).json()
    assert "detail" in body


def test_chat_uses_a_stubbed_reply_per_call():
    llm = FakeLLM(reply="Pouty reply.")
    with make_client(llm) as client:
        assert client.post("/api/chat", json={"message": "you left"}).json()["response"] == (
            "Pouty reply."
        )
