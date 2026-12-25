"""Regression tests: private APIs must require a session when auth is on.

The phone comes in over the network: nothing here may drift back to open access.
"""

from __future__ import annotations

from conftest import FakeLLM, make_client, make_settings
from server.auth.security import hash_password

AUTH = dict(ui_username="mate", ui_password_hash=hash_password("correct horse"))


def _login(client) -> None:
    response = client.post(
        "/api/auth/login", json={"username": "mate", "password": "correct horse"}
    )
    assert response.status_code == 200


def test_chat_requires_session_when_configured():
    with make_client(FakeLLM(), **AUTH) as client:
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 401


def test_chat_allowed_after_login():
    with make_client(FakeLLM(reply="hello"), **AUTH) as client:
        _login(client)
        response = client.post("/api/chat", json={"message": "hi"})
        assert response.status_code == 200
        assert response.json()["response"] == "hello"


def test_open_when_auth_disabled():
    # With no credentials, endpoints stay open (local development / LAN trust).
    with make_client(FakeLLM()) as client:
        assert client.post("/api/chat", json={"message": "hi"}).status_code == 200


def test_health_endpoints_stay_public_by_design():
    # Liveness/status probes must answer without a session; they expose no secrets.
    with make_client(FakeLLM(), **AUTH) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/status").status_code == 200


def test_device_control_is_closed_when_no_login_is_set_up():
    # chat may stay open without a login; moving the PC may not
    with make_client(FakeLLM()) as client:
        assert client.post("/api/pc/input", json={"kind": "tap"}).status_code == 403
        assert client.post("/api/pc/command", json={"text": "open discord"}).status_code == 403
        assert client.get("/api/pc/screen").status_code == 403


def test_wrong_logins_are_limited():
    with make_client(FakeLLM(), **AUTH) as client:
        for _ in range(5):
            wrong = {"username": "mate", "password": "nope"}
            assert client.post("/api/auth/login", json=wrong).status_code == 401
        right = {"username": "mate", "password": "correct horse"}
        assert client.post("/api/auth/login", json=right).status_code == 429


def test_wrong_logins_sent_in_parallel_are_limited_too():
    from concurrent.futures import ThreadPoolExecutor

    with make_client(FakeLLM(), **AUTH) as client:
        wrong = {"username": "mate", "password": "nope"}
        with ThreadPoolExecutor(20) as pool:
            codes = list(pool.map(lambda _: client.post("/api/auth/login", json=wrong).status_code,
                                  range(40)))
        assert codes.count(401) <= 5


def test_a_right_login_clears_earlier_mistakes():
    with make_client(FakeLLM(), **AUTH) as client:
        wrong = {"username": "mate", "password": "nope"}
        for _ in range(4):
            client.post("/api/auth/login", json=wrong)
        _login(client)
        assert client.post("/api/auth/login", json=wrong).status_code == 401
