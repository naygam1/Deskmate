"""Pairing a phone: a code that works once, the page it leads to, and what the PC hears of it."""
import re
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLLM, make_brain, make_settings
from server.auth import pairing
from server.main import create_app


@pytest.fixture
def pc(tmp_path):
    app = create_app(make_settings(data_dir=str(tmp_path), ui_username="tester", ui_password_hash="configured"), brain=make_brain(FakeLLM()))
    with TestClient(app, base_url="http://192.168.0.20:8765") as client:
        client.cookies.set("deskmate_session", app.state.sessions.create(), domain="192.168.0.20")
        yield client


@pytest.fixture
def phone(pc):
    return TestClient(pc.app, base_url="http://192.168.0.20:8765")


def test_a_code_signs_one_phone_in_once(pc, phone):
    assert phone.post("/api/auth/pair").status_code == 401 == phone.get("/api/auth/pair/x").status_code == phone.get("/api/reminders").status_code
    code = pc.post("/api/auth/pair").json()["code"]
    state = lambda: pc.get(f"/api/auth/pair/{code}").json()["state"]
    assert re.fullmatch(r"[a-z2-9]{10}", code) and state() == "waiting"
    assert phone.post("/api/auth/pair/aaaaaaaaaa").status_code == 401 and state() == "waiting"
    assert phone.get(f"/pair/{code}").status_code == 200 and state() == "waiting"  # looking isn't using
    assert phone.post(f"/api/auth/pair/{code}").json() == {"ok": True, "username": "tester"}
    assert phone.get("/api/reminders").status_code == 200 and state() == "done"
    second = TestClient(pc.app).post(f"/api/auth/pair/{code}")
    assert second.status_code == 401 and "used up" in second.json()["detail"] and "set-cookie" not in second.headers
    assert "That worked" in phone.get(f"/pair/{code}").text


def test_a_code_ends_with_time_and_with_the_next_one(pc, phone, monkeypatch):
    old, new = (pc.post("/api/auth/pair").json()["code"] for _ in range(2))
    assert phone.post(f"/api/auth/pair/{old}").status_code == 401 and pc.get(f"/api/auth/pair/{old}").json()["state"] == "over"
    monkeypatch.setattr(pairing, "LASTS", 0)
    late = pc.post("/api/auth/pair").json()["code"]
    for code in (new, late):
        assert phone.post(f"/api/auth/pair/{code}").status_code == 401
        assert "used up" in phone.get(f"/pair/{code}").text


def test_the_page_leads_to_the_app(pc, phone):
    code = pc.post("/api/auth/pair").json()["code"]
    page = phone.get(f"/pair/{code}")
    assert page.headers["referrer-policy"] == "no-referrer" and page.headers["cache-control"] == "no-store"
    get, connect = (link.replace("&amp;", "&") for link in re.findall(r'href="([^"]+)"', page.text))
    assert get == "https://github.com/naygam1/Deskmate/raw/main/android/Deskmate.apk"
    link, _, how = connect.partition("#Intent;")
    assert urlsplit(link).netloc == "pair" and parse_qs(urlsplit(link).query) == {"pc": ["http://192.168.0.20:8765"], "code": [code]}
    assert "scheme=deskmate;package=deskmate.phone;" in how
    without = unquote(re.search(r"S\.browser_fallback_url=([^;]+);end", how)[1])
    assert without == f"http://192.168.0.20:8765/pair/{code}?app=missing" and "isn't on this phone yet" in phone.get(without).text
    for odd in ("%22%3E%3Cscript%3E", "%F0%9F%98%80", "a%2Fb"):
        assert "script" not in phone.get(f"/pair/{odd}").text
