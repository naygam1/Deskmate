"""The alarms his PC and his phone share: the newest of each row stays, and a login is needed."""
import time

from conftest import FakeLLM, make_client
from server.auth.security import hash_password

NOW = int(time.time() * 1000)


def row(changed, **more):
    return {"minute": 420, "days": [], "label": "", "on": True, "date": None, "changed": changed, **more}


def test_the_newest_of_each_row_stays_and_everybody_gets_it(tmp_path):
    with make_client(FakeLLM(), data_dir=str(tmp_path)) as client:
        swap = lambda rows: client.post("/api/alarms", json=rows).json()  # noqa: E731
        assert swap({}) == {}
        assert swap({"a": row(NOW - 50), "b": row(NOW - 50)}) == {"a": row(NOW - 50), "b": row(NOW - 50)}
        assert swap({"a": row(NOW - 60, label="old"), "b": row(NOW - 40, minute=430)}) == {"a": row(NOW - 50), "b": row(NOW - 40, minute=430)}
        assert swap({"a": {"gone": True, "changed": NOW - 30}})["a"] == {"gone": True, "changed": NOW - 30}
    with make_client(FakeLLM(), data_dir=str(tmp_path)) as client:  # she was restarted
        assert set(client.post("/api/alarms", json={}).json()) == {"a", "b"}


def test_old_leftovers_go_and_a_clock_ahead_does_not_win_for_ever(tmp_path):
    with make_client(FakeLLM(), data_dir=str(tmp_path)) as client:
        month = 31 * 24 * 3600 * 1000
        rows = client.post("/api/alarms", json={"a": row(NOW + month), "b": {"gone": True, "changed": NOW - month}, "c": row(NOW - month)}).json()
        assert set(rows) == {"a", "c"} and rows["a"]["changed"] < NOW + 60_000


def test_a_broken_file_mends_and_odd_rows_are_refused(tmp_path):
    (tmp_path / "shared_alarms.json").write_text("{half")
    (tmp_path / "alarms.json").write_text('{"alarms": []}')  # the window's own, in the same folder
    with make_client(FakeLLM(), data_dir=str(tmp_path)) as client:
        assert client.post("/api/alarms", json={"a": row(5)}).json() == {"a": row(5)}
        for odd in ({"a": {}}, {"a": row("5")}, {"a": row(True)}, {"": row(5)}, {"k" * 81: row(5)}, {"a": row(5, label="x" * 5000)}, {"a": 5}, [1]):
            assert client.post("/api/alarms", json=odd).status_code == 422, odd
        assert client.post("/api/alarms", json={f"n{n}": row(5) for n in range(500)}).status_code == 413
        assert client.post("/api/alarms", json={}).json() == {"a": row(5)}
    assert (tmp_path / "alarms.json").read_text() == '{"alarms": []}'


def test_a_login_is_needed_when_one_is_set(tmp_path):
    with make_client(FakeLLM(), data_dir=str(tmp_path), ui_username="u", ui_password_hash=hash_password("p")) as client:
        assert client.post("/api/alarms", json={}).status_code == 401
