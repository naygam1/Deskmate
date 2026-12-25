"""The desktop client against a real Nova app served on localhost."""

import gc
import socket
import threading
import time
import tkinter as tk

import pytest
import uvicorn

from client.api import LoginRequired, Client, DeskmateError
from client.ui import ICONS
from server.auth.security import hash_password
from server.main import create_app

from conftest import FakeLLM, make_brain, make_settings

PASSWORD = "test-only-password"


@pytest.fixture
def server(tmp_path):
    llm = FakeLLM("Hmph. Ya need somethin'?")
    settings = make_settings(
        data_dir=str(tmp_path), ui_username="tester",
        ui_password_hash=hash_password(PASSWORD, rounds=1000))
    app = create_app(settings, brain=make_brain(llm))
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    runner = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=runner.run, daemon=True)
    thread.start()
    while not runner.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    runner.should_exit = True
    thread.join(timeout=10)


def logged_in(url):
    client = Client(url)
    client.login("tester", PASSWORD)
    return client


def test_chat_reminders_and_memories(server):
    client = logged_in(server)
    assert "".join(client.chat("hello")) == "Hmph. Ya need somethin'?"

    client.add_memory("likes strawberry milk")
    [memory] = client.memories()
    assert memory["content"] == "likes strawberry milk"
    client.delete_memory(memory["id"])
    assert client.memories() == []

    client.add_reminder("drink water", in_minutes=30)
    [reminder] = client.reminders()
    assert reminder["title"] == "drink water"
    client.delete_reminder(reminder["id"])
    assert client.reminders() == []
    assert client.notifications() == []


def test_unreachable_or_odd_addresses_give_readable_errors():
    with pytest.raises(DeskmateError, match="doesn't answer"):
        Client("http://127.0.0.1:1", timeout=1).memories()
    with pytest.raises(DeskmateError):
        Client("file:///c:/windows")


def test_a_connection_lost_in_the_middle_is_an_error_to_show():
    whole = b"HTTP/1.1 200 OK\r\nContent-Length: 500\r\n\r\n"
    answers = [whole + b"[1, 2", b"nonsense\r\n\r\n", whole + b"RIFF", whole + b"\xff\xd8",
               b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n1f\r\nevent: chunk\ndata: {\"te"]
    with socket.create_server(("127.0.0.1", 0)) as listener:
        def serve():
            for answer in answers:
                with listener.accept()[0] as link:
                    link.recv(65536)
                    link.sendall(answer)

        threading.Thread(target=serve, daemon=True).start()
        client = Client(f"http://127.0.0.1:{listener.getsockname()[1]}", timeout=5)
        for ask in (client.memories, client.reminders, client.routines,
                    lambda: list(client.chat("hello"))):
            with pytest.raises(DeskmateError):
                ask()
    with pytest.raises(DeskmateError):
        Client("http://127.0.0.1:80a0").memories()  # a slip while typing the address
