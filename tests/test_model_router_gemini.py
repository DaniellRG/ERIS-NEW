"""model_router._quick_gemini moves on from a busy model at once.

A 503 "high demand" from Google takes ~25 s to come back; the router used to
ask the same model three times (77 s for one answer) while the next model in
the chain, with its own capacity, would have answered right away.
"""
from __future__ import annotations

import pytest

from core import model_config, model_router


class _Resp:
    def __init__(self, text):
        self.text = text


class _Client:
    def __init__(self, script, calls):
        self._script = script
        self._calls = calls
        self.models = self

    def generate_content(self, model, contents):
        self._calls.append(model)
        answer = self._script[model].pop(0)
        if isinstance(answer, Exception):
            raise answer
        return _Resp(answer)


@pytest.fixture
def router(monkeypatch):
    calls: list[str] = []
    made: list[dict] = []
    state = {"script": {}}

    def fake_client(api_key, timeout_ms=None):
        made.append({"timeout_ms": timeout_ms})
        return _Client(state["script"], calls)

    monkeypatch.setattr(model_config, "gemini_client", fake_client)
    monkeypatch.setattr(model_config, "chain", lambda role: ["a", "b", "c"])
    monkeypatch.setattr(model_router, "_cfg", lambda: {"gemini_api_key": "k"})
    monkeypatch.setattr(model_router, "_gemini_failed", False)
    monkeypatch.setattr(model_router, "_GEMINI_REST", {})
    sleeps: list[float] = []
    monkeypatch.setattr(model_router.time, "sleep", lambda s: sleeps.append(s))

    def run(script):
        state["script"] = {k: list(v) for k, v in script.items()}
        return model_router._quick_gemini("hola")

    return run, calls, made, sleeps


BUSY = RuntimeError("503 UNAVAILABLE. This model is currently experiencing high demand.")
GONE = RuntimeError("404 NOT_FOUND. models/a is not found for API version v1beta")
QUOTA = RuntimeError("429 RESOURCE_EXHAUSTED. You exceeded your current quota")


def test_a_busy_model_hands_the_turn_to_the_next_at_once(router):
    run, calls, _made, sleeps = router
    assert run({"a": [BUSY], "b": ["ok"]}) == "ok"
    assert calls == ["a", "b"]
    assert sleeps == []


def test_a_missing_or_spent_model_is_not_asked_again(router):
    run, calls, _made, _sleeps = router
    assert run({"a": [GONE], "b": [QUOTA], "c": ["uno"]}) == "uno"
    assert run({"c": ["dos"]}) == "dos"
    assert calls == ["a", "b", "c", "c"]


def test_when_every_model_is_busy_it_tries_once_more_after_a_pause(router):
    run, calls, _made, sleeps = router
    assert run({"a": [BUSY, "por fin"], "b": [BUSY], "c": [BUSY]}) == "por fin"
    assert calls == ["a", "b", "c", "a"]
    assert len(sleeps) == 1


def test_requests_have_a_timeout(router):
    run, _calls, made, _sleeps = router
    run({"a": ["ok"]})
    assert made and made[0]["timeout_ms"]


def test_with_every_model_resting_another_provider_answers(router, monkeypatch):
    run, _calls, _made, _sleeps = router
    monkeypatch.setattr(model_router, "quick_chat", lambda *a, **k: "otro proveedor")
    assert run({"a": [QUOTA], "b": [QUOTA], "c": [GONE]}) == "otro proveedor"
    assert not model_router.gemini_ok()
    monkeypatch.setattr(model_router, "_groq_available", lambda cfg=None: True)
    monkeypatch.setattr(model_router, "_groq_failed", False)
    assert model_router.get_model_for("agent") == "groq"
    model_router._GEMINI_REST.clear()  # the rests ran out
    assert model_router.gemini_ok()


@pytest.mark.parametrize("err, code", [
    ("429 RESOURCE_EXHAUSTED. quota", "429"),
    ("404 NOT_FOUND. models/x", "404"),
    ("503 UNAVAILABLE. high demand", "5xx"),
    ("504 DEADLINE_EXCEEDED. took too long", "timeout"),
    ("ReadTimeout: The read operation timed out", "timeout"),
    ("400 INVALID_ARGUMENT. trace 429", None),
])
def test_each_error_gets_its_rest(err, code):
    assert model_router._gemini_error_code(err) == code
