"""The window's side of the server: the server asks for what only the window has.

That is the model and the voice, and for your phone the screen, the mouse and short orders. It waits with the device token for the next
request. Only these fixed things exist; confirmations work as on the PC ("yes" to go ahead).
"""

from __future__ import annotations

import base64
import json
import threading
import urllib.parse
import urllib.request

from server.language import say


class Agent:
    def __init__(self, base_url: str, token: str, control, describe=lambda: {}, brain=None, voice=None) -> None:
        self.base_url, self.token = base_url.rstrip("/"), token
        self.control, self.brain, self.voice = control, brain, voice
        self.allow_orders = lambda: True
        self._describe = describe
        self.screen = None      # (width, quality) -> JPEG bytes, or None when not allowed
        self.on_viewed = None   # called after each frame is sent
        self.pointer = None     # client.pointer.Pointer: touch control from the phone
        self.allow_input = lambda: False
        self.on_touched = None
        self.on_done = None  # optional: show remote actions on the PC too
        self._stop = threading.Event()
        self.connected = False
        threading.Thread(target=self._run, daemon=True).start()

    def describe(self) -> dict:
        info = dict(self._describe())
        if self.brain is not None:
            info.update(brain="1", photos="1", model=self.brain.model)
        if self.voice is not None:
            info["voice"] = "1"
        return info

    def close(self) -> None:
        self._stop.set()

    def _call(self, method: str, path: str, body=None, timeout=35):
        request = urllib.request.Request(
            self.base_url + path, method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return json.loads(raw) if raw else None

    def _run(self) -> None:
        delay = 2.0
        while not self._stop.is_set():
            try:
                query = urllib.parse.urlencode(self.describe())
                job = self._call("GET", f"/api/agent/next?{query}")
                self.connected, delay = True, 2.0
                if job and not self._stop.is_set():
                    self._answer(job)
            except Exception:  # noqa: BLE001 - whatever came back, the phone must reach this PC again
                self.connected = False
                self._stop.wait(delay)
                delay = min(delay * 2, 60.0)

    def _answer(self, job: dict) -> None:
        if isinstance(job.get("chat"), dict):
            self._chat(job)
            return
        if isinstance(job.get("screen"), dict):
            threading.Thread(target=self._screen, args=(job,), daemon=True).start()
            return
        if isinstance(job.get("input"), dict):
            self._input(job)  # in order, here: a drag's down/move/up must not overtake each other
            return
        if "engine" in job or "speak" in job:
            threading.Thread(target=self._lend, args=(job,), daemon=True).start()
            return
        if not self.allow_orders():
            self._call("POST", "/api/agent/result", {"id": job.get("id", ""), "say": say("Orders from the phone are turned off in the settings on the PC.")})
            return
        try:
            result = self.control.handle(str(job.get("text", "")))
        except Exception as exc:  # noqa: BLE001 - always answer the phone
            result = None
            answer = f"That failed on the PC: {str(exc)[:120]}"
        else:
            answer = result.say if result else "The PC doesn't know how to do that."
        answer = say(answer)
        self._call("POST", "/api/agent/result",
                   {"id": job.get("id", ""), "say": answer, "confirm": bool(result and result.confirm)})
        if self.on_done:
            self.on_done(str(job.get("said") or job.get("text", "")), answer)

    def _lend(self, job: dict) -> None:
        """The model's address, for the server to ask by itself, or a line as a recording."""
        body = {"id": job.get("id", "")}
        try:
            if "engine" in job:
                body["say"] = json.dumps(self.brain.address())
            else:
                body["image"] = base64.b64encode(self.voice.make(str(job["speak"]))).decode()
        except Exception as exc:  # noqa: BLE001 - always answer
            body.update(failed=True, say=str(exc)[:200])
        try:
            self._call("POST", "/api/agent/result", body)
        except (OSError, ValueError):
            pass

    def _input(self, job: dict) -> None:
        """A tap, drag, scroll or keypress from the phone's screen viewer."""
        body = {"id": job.get("id", "")}
        try:
            if self.pointer is None or not self.allow_input():
                body.update(failed=True, say="Touch control is turned off in the settings on the PC.")
            else:
                self.pointer.handle(job["input"])
                if self.on_touched:
                    self.on_touched()
                # If the phone goes quiet mid-drag, let go of the button after 5 s.
                if getattr(self, "_release_timer", None):
                    self._release_timer.cancel()
                self._release_timer = threading.Timer(5.0, self.pointer.release)
                self._release_timer.daemon = True
                self._release_timer.start()
        except Exception as exc:  # noqa: BLE001 - always answer the phone
            body.update(failed=True, say=f"Couldn't do that on the PC: {str(exc)[:100]}")
        try:
            self._call("POST", "/api/agent/result", body)
        except (OSError, ValueError):
            pass

    def _screen(self, job: dict) -> None:
        """One view-only frame for the phone, if the PC allows it."""
        want = job["screen"]
        body = {"id": job.get("id", "")}
        try:
            frame = self.screen(int(want.get("width", 1280)), int(want.get("quality", 55))) if self.screen else None
            if frame is None:
                body.update(failed=True, say="Screen viewing is turned off in the settings on the PC.")
            else:
                body["image"] = base64.b64encode(frame).decode()
                if self.on_viewed:
                    self.on_viewed()
        except Exception as exc:  # noqa: BLE001 - always answer the phone
            body.update(failed=True, say=f"Couldn't capture the screen: {str(exc)[:100]}")
        try:
            self._call("POST", "/api/agent/result", body)
        except (OSError, ValueError):
            pass

    def _chat(self, job: dict) -> None:
        """Answer a chat turn with the PC's model; runs in its own thread so
        phone commands are not held up by a slow reply."""
        def work() -> None:
            chat, say, failed = job["chat"], "", False
            try:
                if "photo" in chat:
                    image = base64.b64decode(chat["photo"], validate=True)
                    say = self.brain.reply(image, str(chat["question"]), photo=True)
                else:
                    say = self.brain.complete(str(chat.get("system", "")), list(chat.get("messages", [])))
            except Exception:  # noqa: BLE001 - the server says so
                failed = True
            try:
                self._call("POST", "/api/agent/result",
                           {"id": job.get("id", ""), "say": say[:4000], "failed": failed})
            except (OSError, ValueError):
                pass
        if self.brain is None:
            self._call("POST", "/api/agent/result", {"id": job.get("id", ""), "failed": True})
        else:
            threading.Thread(target=work, daemon=True).start()
