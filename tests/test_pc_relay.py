"""Phone -> Nova -> PC agent, end to end on localhost with a stand-in PC."""

import http.client
import socket
import threading
import time

import pytest
import uvicorn

from client.agent import Agent
from client.control import Control
from server import language
from server.auth.security import hash_password
from server.main import create_app

from conftest import FakeLLM, make_brain, make_settings
from test_desktop_control import Fake


@pytest.fixture
def nova(tmp_path):
    settings = make_settings(data_dir=str(tmp_path), device_token="pc-token", ui_username="friend",
                             ui_password_hash=hash_password("pw-12345", rounds=1000))
    app = create_app(settings, brain=make_brain(FakeLLM()))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


def phone(url):
    import httpx

    client = httpx.Client(base_url=url, timeout=40)
    client.post("/api/auth/login", json={"username": "friend", "password": "pw-12345"})
    return client


def test_phone_commands_reach_the_pc_and_confirmations_work(nova, tmp_path):
    (tmp_path / "pc").mkdir()
    fake = Fake(tmp_path / "pc")
    me = phone(nova)
    assert me.get("/api/pc/status").json()["online"] is False
    assert me.post("/api/pc/command", json={"text": "open discord"}).status_code == 503

    agent = Agent(nova, "pc-token", Control(fake), lambda: {"kind": "coding", "app": "Code"})
    deadline = time.time() + 10
    while not me.get("/api/pc/status").json()["online"]:
        assert time.time() < deadline
        time.sleep(0.1)
    try:
        assert me.get("/api/pc/status").json()["activity"] == "coding"
        said = me.post("/api/pc/command", json={"text": "open discord"}).json()
        assert said == {"say": "Opening Discord.", "confirm": False}
        assert fake.done == [("launch", "id:discord")]
        asked = me.post("/api/pc/command", json={"text": "shut down the pc"}).json()
        assert asked["confirm"] and len(fake.done) == 1
        assert "cancel" in me.post("/api/pc/command", json={"text": "no"}).json()["say"].lower() \
            or len(fake.done) == 1
        unknown = me.post("/api/pc/command", json={"text": "how are you"}).json()
        assert "doesn't know" in unknown["say"]
    finally:
        agent.close()


def test_an_order_in_vietnamese_is_put_into_english_first(nova, tmp_path, monkeypatch):
    monkeypatch.setattr(FakeLLM, "complete", lambda *_a, **_k: "open discord")
    (tmp_path / "pc").mkdir()
    fake, seen, shown, me = Fake(tmp_path / "pc"), [], threading.Event(), phone(nova)
    language.choose("vi")
    agent = Agent(nova, "pc-token", Control(fake), lambda: {})
    agent.on_done = lambda *what: seen.append(what) or shown.set()
    try:
        deadline = time.time() + 10
        while not me.get("/api/pc/status").json()["online"]:
            assert time.time() < deadline
            time.sleep(0.1)
        assert me.post("/api/pc/command", json={"text": "Mở Discord đi"}).json() == {"say": "Đang mở Discord.", "confirm": False}
        assert shown.wait(5) and fake.done == [("launch", "id:discord")] and seen == [("Mở Discord đi", "Đang mở Discord.")]
    finally:
        language.choose("en")
        agent.close()


def test_an_odd_answer_does_not_cut_the_phone_off():
    answers = iter([http.client.BadStatusLine("?"), ["not a job"], http.client.IncompleteRead(b"")])
    ready, done = threading.Event(), threading.Event()

    class Odd(Agent):
        def _call(self, *_args, **_more):
            ready.wait(5)
            answer = next(answers, None)
            if isinstance(answer, Exception):
                raise answer
            if answer is None:
                self.close()
                done.set()
            return answer

    agent = Odd("http://nova", "pc-token", object())
    agent._stop.wait = lambda *_: None
    ready.set()
    assert done.wait(5)


def test_only_the_device_token_can_act_as_the_pc(nova):
    import httpx

    assert httpx.get(nova + "/api/agent/next", timeout=5).status_code == 401
    assert httpx.post(nova + "/api/agent/result", json={"id": "x"}, timeout=5).status_code == 401
    assert httpx.post(nova + "/api/pc/command", json={"text": "lock the pc"}, timeout=5).status_code == 401


def test_a_request_the_phone_gave_up_on_never_reaches_the_pc():
    import asyncio
    from types import SimpleNamespace

    from fastapi import HTTPException

    from server.api.pc import Hub, agent_next

    hub = Hub()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pc_hub=hub)))

    async def run():
        hub.seen = time.monotonic()
        with pytest.raises(HTTPException):  # 504: the PC did not pick it up in time
            await hub.ask({"input": {"kind": "tap"}}, timeout=0.05)
        fresh = asyncio.create_task(hub.ask({"text": "fresh"}, timeout=5))
        await asyncio.sleep(0)
        item = await agent_next(request)
        fresh.cancel()
        return item

    assert asyncio.run(run())["text"] == "fresh"


def test_cancelling_waiter_discards_queued_work():
    import asyncio
    from types import SimpleNamespace
    from server.api.pc import Hub, agent_next

    async def run():
        hub = Hub()
        hub.seen = time.monotonic()
        waiting = asyncio.create_task(hub.ask({"text": "cancelled"}))
        await asyncio.sleep(0)
        waiting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiting
        assert not hub.waiting
        fresh = asyncio.create_task(hub.ask({"text": "fresh"}))
        await asyncio.sleep(0)
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(pc_hub=hub)))
        item = await agent_next(request)
        assert item["text"] == "fresh"
        hub.waiting[item["id"]].set_result({})
        await fresh

    asyncio.run(run())


def test_agent_closed_during_poll_ignores_its_reply():
    from unittest.mock import Mock

    agent = Agent.__new__(Agent)
    agent._stop = threading.Event()
    agent.describe = lambda: {}
    agent._answer = Mock()

    def poll(*_args):
        agent.close()
        return {"text": "late reply"}

    agent._call = poll
    agent._run()
    agent._answer.assert_not_called()
