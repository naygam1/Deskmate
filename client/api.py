"""Talks to the server part of this program, which runs beside the window. No UI code here."""

from __future__ import annotations

import http.client
import http.cookiejar
import json
import urllib.error
import urllib.request
from collections.abc import Iterator


class DeskmateError(Exception):
    """Something to show the user."""

    def __init__(self, message, *, status=None):
        super().__init__(message)
        self.status = status


class LoginRequired(DeskmateError):
    pass


LOST = OSError, ValueError, http.client.HTTPException  # no server there, or one that hangs up or answers nonsense


class Client:
    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        url = base_url.strip().rstrip("/")
        if "://" not in url:
            url = "http://" + url
        if not url.lower().startswith(("http://", "https://")):
            raise DeskmateError("the server address must start with http:// or https://")
        self.base_url = url
        self.timeout = timeout
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._jar))

    def _open(self, method: str, path: str, body=None, timeout: float | None = None):
        raw = isinstance(body, bytes)  # a file (a picture) goes as it is
        data = body if raw or body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path, data=data, method=method,
            headers={"Content-Type": "application/octet-stream" if raw else "application/json"})
        try:
            return self._opener.open(request, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("detail")
            except Exception:  # noqa: BLE001 - not every error body is JSON
                detail = None
            message = detail if isinstance(detail, str) else f"The server part answered HTTP {exc.code}"
            if exc.code == 401:
                raise LoginRequired(message) from None
            raise DeskmateError(message, status=exc.code) from None
        except LOST as exc:
            raise DeskmateError("The server part of this program doesn't answer. Close the window and start it again.") from exc

    def _bytes(self, method: str, path: str, body=None, timeout: float | None = None) -> bytes:
        with self._open(method, path, body, timeout) as response:
            try:
                return response.read()
            except LOST as exc:
                raise DeskmateError("The connection to the server part broke off.") from exc

    def _json(self, method: str, path: str, body=None, timeout: float | None = None):
        data = self._bytes(method, path, body, timeout)
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError as exc:
            raise DeskmateError("Something else answers there.") from exc

    # -- session -----------------------------------------------------------

    def login(self, username: str, password: str) -> None:
        self._json("POST", "/api/auth/login", {"username": username, "password": password})

    # -- chat and voice ----------------------------------------------------

    def chat(self, message: str, screen: str = "", she_said: list[str] = (), english: str = "") -> Iterator[str]:
        """Yield the reply as it is written. `english`: the message as an English order, when it is Vietnamese."""
        body = {"message": message, **({"screen_title": screen} if screen else {}),
                **({"she_said": list(she_said)[-8:]} if she_said else {}), **({"english": english} if english else {})}
        with self._open("POST", "/api/chat/stream", body, timeout=180) as response:
            event = ""
            try:
                for raw in response:
                    line = raw.decode("utf-8").rstrip("\r\n")
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = json.loads(line[5:])
                        if event == "error":
                            raise DeskmateError(data.get("detail") or "That didn't work.")
                        if event == "chunk":
                            yield data.get("text", "")
            except LOST as exc:
                raise DeskmateError("the reply was cut off") from exc

    def forget_chat(self) -> None:
        self._json("DELETE", "/api/chat/history")

    def history(self) -> list[dict]:
        return self._json("GET", "/api/chat/history")["messages"]

    # -- the calendar ------------------------------------------------------

    def routines(self):
        return self._json("GET", "/api/routines")

    def add_routine(self, block):
        enhanced = (block.get("all_day") or block.get("weekdays") or block.get("repeat") == "Monthly"
                    or block.get("color", "Personal") != "Personal")
        if not enhanced:
            return self._json("POST", "/api/routines", block)
        # Older servers ignore extra JSON fields. A separate route prevents saving the wrong dates.
        return self._write_calendar("POST", "/api/routines/calendar", block)

    def update_routine(self, number, block):
        return self._write_calendar("PUT", f"/api/routines/{number}", block)

    def _write_calendar(self, method, path, block):
        try:
            return self._json(method, path, block)
        except DeskmateError as exc:
            if exc.status == 405 or (exc.status == 404 and (method == "POST" or str(exc) == "Not Found")):
                raise DeskmateError("This version can't save that calendar change.") from None
            raise

    def remove_routine(self, number):
        return self._json("DELETE", f"/api/routines/{number}")

    # -- Google's calendars, and the phone ----------------------------------

    def google_calendars(self) -> list[dict]:
        return self._json("GET", "/api/google")

    def link_google(self, url: str) -> list[dict]:
        return self._json("POST", "/api/google", {"url": url}, timeout=30)

    def unlink_google(self, key: str) -> list[dict]:
        return self._json("DELETE", f"/api/google/{key}")

    def pair(self) -> str:
        """A code that signs one phone in, once."""
        return self._json("POST", "/api/auth/pair")["code"]

    def paired(self, code: str) -> str:
        """"waiting", "done" or "over"."""
        return self._json("GET", f"/api/auth/pair/{code}")["state"]

    # -- reminders ---------------------------------------------------------

    def alarms(self, rows: dict) -> dict:
        """Swap alarms with the phone: every row this PC knows, for the newest of each."""
        return self._json("POST", "/api/alarms", rows, timeout=6)

    def reminders(self) -> list[dict]:
        return self._json("GET", "/api/reminders?status=pending")

    def add_reminder(self, title: str, in_minutes: float, repeat_minutes: float | None = None):
        body = {"title": title, "in_seconds": in_minutes * 60}
        if repeat_minutes:
            body["interval_seconds"] = repeat_minutes * 60
        return self._json("POST", "/api/reminders", body)

    def reminder(self, reminder_id: int) -> dict:
        return self._json("GET", f"/api/reminders/{int(reminder_id)}")

    def change_reminder(self, reminder_id: int, **change) -> dict:
        """`in_seconds` or `next_due` (epoch) for another time, `status="done"` when it is dealt with."""
        return self._json("PATCH", f"/api/reminders/{int(reminder_id)}", change)

    def delete_reminder(self, reminder_id: int) -> None:
        self._json("DELETE", f"/api/reminders/{int(reminder_id)}")

    def notifications(self) -> list[dict]:
        return self._json("GET", "/api/notifications")

    def dismiss(self, notification_id: int) -> None:
        self._json("DELETE", f"/api/notifications/{int(notification_id)}")

    # -- memories ----------------------------------------------------------

    def memories(self) -> list[dict]:
        return self._json("GET", "/api/memory")

    def add_memory(self, content: str) -> None:
        self._json("POST", "/api/memory", {"content": content})

    def delete_memory(self, memory_id: int) -> None:
        self._json("DELETE", f"/api/memory/{int(memory_id)}")
