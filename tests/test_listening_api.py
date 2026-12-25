"""Was that said to Nova? The model's word decides; no clear word leaves it to the device."""

import pytest

from conftest import FakeLLM, make_client

from server.auth.security import hash_password
from server.api.listening import RULES, judge
from server.brain.llm import LLMTimeoutError


class Model:
    temperature, max_tokens, timeout = 0.8, 512, 120

    def __init__(self, answer):
        self.answer, self.seen = answer, []

    def complete(self, system, messages):
        self.seen.append((system, messages, self.temperature, self.max_tokens, self.timeout))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.mark.parametrize("answer, meant", [
    ("YES", True), ("no.", False), ("**Yes**", True), ("Nobody knows", None), ("", None), (LLMTimeoutError("slow"), None)])
def test_only_a_clear_word_counts(answer, meant):
    assert judge(Model(answer), "And Friday?", "Rain.") is meant


def test_the_model_is_quick_and_its_own_settings_stay():
    model = Model("YES")
    judge(model, "And Friday?", "Rain.", "the weather?")
    system, messages, temperature, tokens, timeout = model.seen[0]
    assert system == RULES.replace("{name}", "Nova") and "And Friday?" in messages[0]["content"] and "the weather?" in messages[0]["content"]
    assert temperature == 0 and tokens <= 8 and timeout < 5
    assert (model.temperature, model.max_tokens, model.timeout) == (0.8, 512, 120)


def test_a_device_asks_over_http(tmp_path):
    with make_client(FakeLLM(reply="YES"), data_dir=str(tmp_path)) as client:
        assert client.post("/api/voice/for-me", json={"heard": "And Friday?", "said": "Rain."}).json() == {"for_me": True}
        for odd in ({}, {"heard": ""}, {"heard": "x" * 501}):
            assert client.post("/api/voice/for-me", json=odd).status_code == 422


def test_a_login_is_needed_when_one_is_set(tmp_path):
    with make_client(FakeLLM(), data_dir=str(tmp_path), ui_username="u", ui_password_hash=hash_password("p")) as client:
        assert client.post("/api/voice/for-me", json={"heard": "And Friday?"}).status_code == 401
