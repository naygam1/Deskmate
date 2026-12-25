"""Reminders from plain words, and conversation that survives a restart."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfoNotFoundError

import pytest

from server.memory.conversation import ConversationMemory
from server.schedule.natural import Request, parse

from conftest import FakeLLM, make_client

NOW = datetime(2026, 11, 30, 0, 55)


@pytest.mark.parametrize("message, title, due", [
    ("remind me to drink water in 10 minutes", "drink water", NOW + timedelta(minutes=10)),
    ("Hey, remind me in an hour to stretch.", "stretch", NOW + timedelta(hours=1)),
    ("can you remind me about the laundry in half an hour please", "the laundry",
     NOW + timedelta(minutes=30)),
    ("remind me to sleep at 1", "sleep", NOW.replace(hour=1, minute=0)),
    ("remind me to call mom at 3:30 pm", "call mom", NOW.replace(hour=15, minute=30)),
    ("remind me tomorrow at 7 to pack my bag", "pack my bag", datetime(2026, 12, 1, 7, 0)),
    ("remind me to study tonight at 9", "study", NOW.replace(hour=21, minute=0)),
    ("remind me to eat lunch at noon", "eat lunch", NOW.replace(hour=12, minute=0)),
    ("wake me up at 6:30am", "wake up", NOW.replace(hour=6, minute=30)),
    ("remind me to pay rent on friday at 9am", "pay rent", datetime(2026, 12, 4, 9, 0)),  # NOW is a Monday
    ("remind me next monday at 3 to call the bank", "call the bank", datetime(2026, 12, 7, 15, 0)),
    ("remind me to swim at 9am on tuesday next week", "swim", datetime(2026, 12, 8, 9, 0)),
    ("remind me to buy a gift on 5 January at 10am", "buy a gift", datetime(2027, 1, 5, 10, 0)),
    ("remind me to read the friday newsletter at 6pm", "read the friday newsletter", NOW.replace(hour=18, minute=0)),
])
def test_times_are_worked_out(message, title, due):
    asked = parse(message, NOW)
    assert isinstance(asked, Request), asked
    assert (asked.title, asked.due) == (title, due)


def test_repeats():
    daily = parse("remind me to work out every day at 6pm", NOW)
    assert (daily.title, daily.every, daily.due.hour) == ("work out", 86400, 18)
    weekly = parse("remind me to take out the trash every sunday at 8pm", NOW)
    assert (weekly.title, weekly.every, weekly.due) == ("take out the trash", 7 * 86400, datetime(2026, 12, 6, 20, 0))
    often = parse("remind me to drink water every 45 minutes", NOW)
    assert (often.every, often.due) == (2700, NOW + timedelta(minutes=45))


@pytest.mark.parametrize("message", [
    "remind me to call her", "remind me at 5", "remind me to blink every 2 seconds",
    "remind me to sleep at 99", "remind me to run on weekdays at 7am", "remind me to run every monday and friday at 7am",
    "remind me to pay on 31 February at 9am"])
def test_unclear_requests_ask_instead_of_guessing(message):
    assert parse(message, NOW) == "unclear"


@pytest.mark.parametrize("message", [
    "that song reminds me of summer", "you remind me of someone", "turn off the lights at 11",
    "I need to sleep at 1", "remember that I like ramen"])
def test_ordinary_talk_makes_nothing(message):
    assert parse(message, NOW) is None


def test_saying_it_saves_it(tmp_path):
    llm = FakeLLM("Fine, I'll nag ya.")
    with make_client(llm, data_dir=str(tmp_path)) as client:
        reply = client.post(
            "/api/chat", json={"message": "remind me to turn the lights off in 20 minutes"}).json()
        [saved] = client.get("/api/reminders").json()
        assert saved["title"] == "turn the lights off"
        assert "turn the lights off" in reply["response"] and reply["model"] == "reminder"
        vague = client.post("/api/chat/stream", json={"message": "remind me to call mom"}).text
        assert "remind me" in vague and len(client.get("/api/reminders").json()) == 1
        assert llm.calls == []  # neither the model nor any device tool was asked
        assert client.delete("/api/chat/history").json() == {"status": "ok"}
        assert len(client.get("/api/reminders").json()) == 1


def test_conversation_survives_a_restart_and_can_be_forgotten(tmp_path):
    path = tmp_path / "conversation.json"
    first = ConversationMemory(max_turns=4, path=path)
    for i in range(4):
        first.add_exchange(f"q{i}", f"a{i}")
    again = ConversationMemory(max_turns=4, path=path)
    assert [m["content"] for m in again.as_messages()] == ["q2", "a2", "q3", "a3"]
    again.clear()
    assert len(ConversationMemory(max_turns=4, path=path)) == 0
    path.write_text("not json", encoding="utf-8")
    assert len(ConversationMemory(path=path)) == 0
