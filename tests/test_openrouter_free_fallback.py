"""OpenRouter walks a list of models: when the configured one answers
402 (no credit), 429 (busy) or 5xx, the next free model gets the turn."""
from __future__ import annotations

import asyncio

import pytest

import core.gemini_text_chat as gtc
from core.gemini_text_chat import GeminiTextChat


class _Resp:
    def __init__(self, status, content="Hola"):
        self.status_code = status
        self._content = content

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.exceptions.HTTPError(f"{self.status_code} Client Error", response=self)

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def _bare(models):
    c = object.__new__(GeminiTextChat)
    c._history = []
    c._system = c._system_compact = "sys"
    c._openrouter_use_compact = True
    c._openrouter_api_key = "k"
    c._openrouter_url = "https://openrouter.test/chat/completions"
    c._openrouter_max_tokens = 64
    c._openrouter_model = models[0]
    c._openrouter_fallbacks = list(models[1:])
    return c


@pytest.fixture
def post(monkeypatch):
    import requests
    import core.token_sync as ts
    monkeypatch.setattr(ts, "sync_token", lambda: None)
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    monkeypatch.setattr(GeminiTextChat, "_append_model_content", lambda self, text: None)
    tried, answers = [], {}

    def fake(url, json=None, **kw):
        tried.append(json["model"])
        return answers.get(json["model"], _Resp(200))

    monkeypatch.setattr(requests, "post", fake)
    return tried, answers


def test_a_paid_model_without_credit_falls_to_the_next_free_model(post):
    tried, answers = post
    answers.update({"paid": _Resp(402), "busy:free": _Resp(429), "ok:free": _Resp(200, "Hola")})
    c = _bare(["paid", "busy:free", "ok:free"])
    assert asyncio.run(c._chat_openrouter("hola")) == "Hola"
    assert tried == ["paid", "busy:free", "ok:free"]


def test_when_every_model_fails_it_reports_an_openrouter_error(post):
    tried, answers = post
    answers.update({"a": _Resp(402), "b": _Resp(503)})
    c = _bare(["a", "b"])
    assert asyncio.run(c._chat_openrouter("hola")).startswith("Error de OpenRouter")
    assert tried == ["a", "b"]


def test_a_working_model_is_asked_alone(post):
    tried, _ = post
    c = _bare(["good", "spare:free"])
    assert asyncio.run(c._chat_openrouter("hola")) == "Hola"
    assert tried == ["good"]


def test_the_default_fallbacks_are_free_models(monkeypatch):
    import core.audio_config as ac
    monkeypatch.setattr(ac, "get_config", lambda: {"openrouter_api_key": "k"})
    fb = gtc._get_openrouter_config()["fallbacks"]
    assert fb and all(m.endswith(":free") for m in fb)
