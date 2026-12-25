"""Signing in survives a server restart; the file on disk can't be used to sign in."""

import json
import time

from server.auth.sessions import SessionStore


def test_restart_keeps_sessions_and_stores_only_hashes(tmp_path):
    path = tmp_path / "sessions.json"
    token = SessionStore(3600, path).create()
    assert token not in path.read_text()                     # only a hash is written
    again = SessionStore(3600, path)                          # "restart"
    assert again.validate(token) and not again.validate("guess")
    again.destroy(token)
    assert not SessionStore(3600, path).validate(token)       # signing out sticks too


def test_expired_and_broken_files_are_harmless(tmp_path):
    path = tmp_path / "sessions.json"
    store = SessionStore(-1, path)                            # already expired
    token = store.create()
    assert not SessionStore(3600, path).validate(token)
    path.write_text("{not json")
    assert not SessionStore(3600, path).validate(token)       # broken file: just sign in again
    path.write_text(json.dumps({"x": time.time() + 99}))
    assert SessionStore(3600, path).validate("x") is False    # a raw hash is not a token


def test_memory_only_without_a_path():
    store = SessionStore(3600)
    assert store.validate(store.create())
