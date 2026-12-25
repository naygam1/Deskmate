"""Turn notes reach the model inside the system prompt, never after the user's line."""

from server.brain.llm import _chat_messages


def test_notes_join_the_single_leading_system_message():
    messages = [
        {"role": "user", "content": "earlier"},
        {"role": "assistant", "content": "hmph"},
        {"role": "user", "content": "lights off"},
        {"role": "system", "content": "[smart-home] facts"},
        {"role": "system", "content": "[memory] note"},
    ]
    sent = _chat_messages("persona", messages)
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert sent[0]["content"] == "persona\n\n[smart-home] facts\n\n[memory] note"
    assert sent[-1]["content"] == "lights off"


def test_plain_chat_is_unchanged():
    assert _chat_messages("p", [{"role": "user", "content": "hi"}]) == [
        {"role": "system", "content": "p"}, {"role": "user", "content": "hi"}]
