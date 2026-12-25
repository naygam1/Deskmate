"""Tests for persistent memory: storage, API, and chat integration."""

from __future__ import annotations

from conftest import FakeLLM, make_client
from server.auth.security import hash_password
from server.memory.store import MemoryStore


# --- Store -------------------------------------------------------------------


def test_store_crud_and_persistence_across_restart(tmp_path):
    path = tmp_path / "memory.db"
    store = MemoryStore(path)
    saved = store.add("I prefer tea over coffee", "preference")
    assert saved is not None and saved.id
    assert store.count() == 1
    store.close()

    reopened = MemoryStore(path)
    got = reopened.get(saved.id)
    assert got is not None
    assert got.content == "I prefer tea over coffee"
    assert got.category == "preference"


def test_store_deduplicates_identical_content(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    first = store.add("Project Nova is a companion")
    second = store.add("Project Nova is a companion")
    assert first.id == second.id
    assert store.count() == 1


def test_store_update_and_delete(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    mem = store.add("old fact", "fact")
    updated = store.update(mem.id, content="new fact", category="project")
    assert updated.content == "new fact"
    assert updated.category == "project"
    assert store.delete(mem.id) is True
    assert store.delete(mem.id) is False
    assert store.get(mem.id) is None


def test_store_refuses_sensitive_content(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    assert store.add("my password is hunter2") is None
    assert store.add("API key: sk-123") is None
    assert store.count() == 0


def test_store_search_returns_only_relevant(tmp_path):
    store = MemoryStore(tmp_path / "m.db")
    store.add("I love jazz music")
    store.add("My sister lives in Berlin")
    results = store.search("what music do I love?")
    assert [m.content for m in results] == ["I love jazz music"]
    assert store.search("") == []


# --- API ---------------------------------------------------------------------


def test_memory_api_crud():
    with make_client(FakeLLM()) as client:
        created = client.post("/api/memory", json={"content": "I use a blue keyboard", "category": "preference"})
        assert created.status_code == 201
        mem_id = created.json()["id"]

        assert client.get("/api/memory").json()[0]["content"] == "I use a blue keyboard"
        assert client.get(f"/api/memory/{mem_id}").json()["id"] == mem_id

        patched = client.patch(f"/api/memory/{mem_id}", json={"content": "I use a red keyboard"})
        assert patched.json()["content"] == "I use a red keyboard"

        assert client.delete(f"/api/memory/{mem_id}").status_code == 200
        assert client.get(f"/api/memory/{mem_id}").status_code == 404


def test_memory_api_requires_session_when_configured():
    settings = dict(ui_username="mate", ui_password_hash=hash_password("pw"))
    with make_client(FakeLLM(), **settings) as client:
        assert client.get("/api/memory").status_code == 401
        assert client.post("/api/memory", json={"content": "x"}).status_code == 401


def test_memory_search_rejects_bad_limit():
    with make_client(FakeLLM()) as client:
        assert client.post("/api/memory/search", json={"limit": "abc"}).status_code == 422
        assert client.post("/api/memory/search", json={"limit": 0}).status_code == 422
        assert client.post("/api/memory/search", json={"query": "x"}).status_code == 200


# --- Chat integration --------------------------------------------------------


def test_explicit_remember_is_saved_and_acknowledged():
    llm = FakeLLM(reply="Got it.")
    with make_client(llm) as client:
        client.post("/api/chat", json={"message": "remember that I prefer window seats"})
        store: MemoryStore = client.app.state.memory_store
        assert store.count() == 1
        _, messages = llm.calls[-1]
        assert any("[memory]" in m["content"] for m in messages if m["role"] == "system")


def test_relevant_memory_is_injected_but_not_all():
    llm = FakeLLM(reply="ok")
    with make_client(llm) as client:
        store: MemoryStore = client.app.state.memory_store
        store.add("I love jazz music")
        store.add("My sister lives in Berlin")

        client.post("/api/chat", json={"message": "what music do I love?"})
        _, messages = llm.calls[-1]
        notes = [m["content"] for m in messages if m["role"] == "system"]
        assert any("jazz" in note for note in notes)
        assert not any("Berlin" in note for note in notes)


def test_no_memory_note_when_nothing_relevant():
    llm = FakeLLM(reply="ok")
    with make_client(llm) as client:
        client.post("/api/chat", json={"message": "hello there"})
        _, messages = llm.calls[-1]
        assert not any("[memory]" in m["content"] for m in messages if m["role"] == "system")


def test_two_chats_at_once_keep_each_question_with_its_answer():
    import threading
    import time

    from server.memory.conversation import ConversationMemory

    class Slow(ConversationMemory):
        def _save(self):  # a slow disk widens the gap between the two halves
            time.sleep(0.001)

    memory = Slow(max_turns=1000)
    threads = [threading.Thread(target=lambda i=i: [memory.add_exchange(f"q{i}", f"a{i}")
                                                    for _ in range(100)]) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    turns = memory.as_messages()
    assert all(q["content"][1:] == a["content"][1:] for q, a in zip(turns[::2], turns[1::2]))
