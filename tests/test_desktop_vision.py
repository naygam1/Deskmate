"""Screen reading, with a stand-in engine (no model, no real screenshot)."""

import subprocess
import sys
import textwrap
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from client.vision import Eyes, wants_a_look

ENGINE = textwrap.dedent("""
    import json, os, sys
    from http.server import BaseHTTPRequestHandler, HTTPServer
    port = int(sys.argv[sys.argv.index("--port") + 1])
    assert sys.argv[sys.argv.index("--host") + 1] == "127.0.0.1"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def reply(self, code, data):
            self.send_response(code); self.end_headers(); self.wfile.write(json.dumps(data).encode())
        def do_GET(self):
            self.reply(200, {})
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.headers["Authorization"] != "Bearer " + os.environ["LLAMA_API_KEY"]:
                return self.reply(401, {})
            system, last = body["messages"][0], body["messages"][-1]
            assert system["role"] == "system" and "Nova" in system["content"]
            assert last["content"][0]["image_url"]["url"].startswith("data:image/jpeg;base64,")
            images = sum(isinstance(m["content"], list) for m in body["messages"])
            assert images == 1  # old screenshots are never sent again
            said = f"Hmph, code again. ({len(body['messages'])})"
            self.reply(200, {"choices": [{"message": {"content": said}}]})

    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
""")


@pytest.mark.parametrize("message", [
    "can you see my screen?", "what am I doing", "what am I working on?", "look at this", "what's on the screen"])
def test_questions_about_the_screen_are_recognised(message):
    assert wants_a_look(message)


@pytest.mark.parametrize("message", [
    "how was your day", "How are you doing?", "Can you see why I like playing piano?", "turn off the lights", "I see what you mean",
    "look at this mess, turn the lights off", "remind me what am I doing tomorrow"])
def test_ordinary_talk_takes_no_screenshot(message):
    assert not wants_a_look(message)


def test_answers_through_a_local_engine_and_closes(tmp_path):
    script = tmp_path / "engine.py"
    script.write_text(ENGINE, encoding="utf-8")
    eyes = Eyes([sys.executable, str(script)])
    try:
        assert eyes.reply(b"\xff\xd8fake", "what am I doing?") == "Hmph, code again. (2)"
        assert eyes.reply(b"\xff\xd8fake", "and now?") == "Hmph, code again. (4)"
        process = eyes._process
    finally:
        eyes.close()
    process.wait(timeout=10)
    assert eyes._process is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows does it")
def test_the_engine_ends_with_the_window_even_when_that_is_killed(tmp_path):
    script = tmp_path / "engine.py"
    script.write_text(ENGINE, encoding="utf-8")
    code = "import sys, time; from client.vision import Eyes; eyes = Eyes(sys.argv[1:]); eyes.wake(); print(eyes._url, flush=True); time.sleep(60)"
    with subprocess.Popen([sys.executable, "-c", code, sys.executable, str(script)], cwd=Path(__file__).parents[1],
                          stdout=subprocess.PIPE, text=True) as nova:
        health = nova.stdout.readline().strip() + "/health"
        urllib.request.urlopen(health, timeout=5).close()
        nova.kill()
    with pytest.raises(OSError):  # nobody answers there any more
        for _ in range(50):
            urllib.request.urlopen(health, timeout=2).close()
            time.sleep(0.1)


def test_a_missing_engine_is_a_readable_error(tmp_path):
    eyes = Eyes([sys.executable, str(tmp_path / "nope.py")])
    with pytest.raises(RuntimeError, match="stopped while starting"):
        eyes.reply(b"x", "hi")
    eyes.close()
