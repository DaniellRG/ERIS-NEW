"""An empty model reply is a failure, never a fake "Listo.", and a hung or
overloaded Gemini model hands the turn to the next model.

On Discord a free OpenRouter model answered 200 with no text; ERIS said
"Listo." for every request (change the music, do something) and did nothing.
"""
from __future__ import annotations

import asyncio

import pytest

import core.gemini_text_chat as gtc
from core.gemini_text_chat import GeminiTextChat


# ── Gemini ───────────────────────────────────────────────────────────────────

def _gemini(monkeypatch, answers):
    chat = object.__new__(GeminiTextChat)
    asked = []

    class _Part:
        def __init__(self, text):
            self.text, self.function_call = text, None

    class _Models:
        def generate_content(self, model, **kw):
            asked.append(model)
            out = answers[model]
            if isinstance(out, Exception):
                raise out
            content = type("Content", (), {"parts": [_Part(out)], "role": "model"})()
            return type("R", (), {"candidates": [type("Cand", (), {"content": content})()]})()

    chat._client = type("C", (), {"models": _Models()})()
    chat._history, chat._system = [], ""
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    monkeypatch.setattr(gtc, "_get_chat_model", lambda: "m1")
    monkeypatch.setattr(gtc, "_chat_chain", lambda: ["m2"])
    monkeypatch.setattr(gtc, "_MODEL_COOLDOWN", {})
    monkeypatch.setattr(gtc.time, "sleep", lambda s: None)
    return chat, asked


@pytest.mark.parametrize("error", [
    "The read operation timed out",
    "503 UNAVAILABLE. The model is overloaded. Please try again later.",
    "500 INTERNAL. An internal error has occurred.",
])
def test_a_hung_or_overloaded_gemini_model_hands_the_turn_to_the_next(monkeypatch, error):
    chat, asked = _gemini(monkeypatch, {"m1": RuntimeError(error), "m2": "Pongo otra."})
    assert asyncio.run(chat._chat_gemini("cambiá la música")) == "Pongo otra."
    assert asked == ["m1", "m2"]
    asked.clear()
    assert asyncio.run(chat._chat_gemini("otra")) == "Pongo otra."
    assert asked == ["m2"]  # the hung model rests instead of costing 60 s every turn


def test_an_empty_gemini_reply_is_an_error_and_is_not_kept(monkeypatch):
    chat, _ = _gemini(monkeypatch, {"m1": "", "m2": "no"})
    out = asyncio.run(chat._chat_gemini("cambiá la música"))
    assert out.startswith("Error de Gemini")
    assert [getattr(m, "role", None) for m in chat._history] == ["user"]


# ── OpenRouter ───────────────────────────────────────────────────────────────

class _Resp:
    def __init__(self, content):
        self.status_code = 200
        self._content = content

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


@pytest.fixture
def openrouter(monkeypatch):
    import requests
    import core.token_sync as ts
    monkeypatch.setattr(ts, "sync_token", lambda: None)
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    kept, tried, answers = [], [], {}
    monkeypatch.setattr(GeminiTextChat, "_append_model_content", lambda self, text: kept.append(text))

    def fake(url, json=None, **kw):
        tried.append(json["model"])
        return _Resp(answers[json["model"]])

    monkeypatch.setattr(requests, "post", fake)
    chat = object.__new__(GeminiTextChat)
    chat._history = []
    chat._system = chat._system_compact = "sys"
    chat._openrouter_use_compact = True
    chat._openrouter_api_key = "k"
    chat._openrouter_url = "https://openrouter.test/chat/completions"
    chat._openrouter_max_tokens = 64
    chat._openrouter_model = "a:free"
    chat._openrouter_fallbacks = ["b:free"]
    return chat, kept, tried, answers


def test_an_empty_openrouter_reply_tries_the_next_model(openrouter):
    chat, kept, tried, answers = openrouter
    answers.update({"a:free": "", "b:free": "Pongo otra."})
    assert asyncio.run(chat._chat_openrouter("cambiá la música")) == "Pongo otra."
    assert tried == ["a:free", "b:free"]
    assert kept == ["Pongo otra."]


def test_when_every_openrouter_model_is_empty_it_is_an_error(openrouter):
    chat, kept, tried, answers = openrouter
    answers.update({"a:free": "", "b:free": None})
    out = asyncio.run(chat._chat_openrouter("cambiá la música"))
    assert out.startswith("Error de OpenRouter")
    assert out != "Listo."
    assert kept == []  # no empty turn in the conversation


# ── Ollama (the last resort) ─────────────────────────────────────────────────

def test_an_empty_ollama_reply_is_an_error_and_is_not_kept(monkeypatch):
    import requests

    class _OResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": ""}}

    monkeypatch.setattr(requests, "post", lambda *a, **kw: _OResp())
    monkeypatch.setattr(gtc, "_get_ollama_config", lambda: {"temperature": 0.3, "num_ctx": 2048, "max_tools": 0})
    chat = object.__new__(GeminiTextChat)
    chat._history, chat._system = [], "sys"
    chat._ollama_model, chat._ollama_base = "qwen3:8b", "http://ollama.test"
    chat._offered_tools = lambda text: []
    out = asyncio.run(chat._chat_ollama("cambiá la música"))
    assert out.startswith("Error de Ollama")
    assert [m.role for m in chat._history] == ["user"]


# ── the whole chain ──────────────────────────────────────────────────────────

def test_an_empty_backup_reply_moves_the_turn_on_instead_of_saying_listo(monkeypatch):
    chat = object.__new__(GeminiTextChat)
    chat._use_gemini = chat._use_openrouter = chat._use_ollama = True
    chat._use_xkairo = chat._use_groq = False

    async def _noop():
        return None

    async def _gemini(text, on_token=None):
        return "Error de Gemini: The read operation timed out"

    async def _openrouter(text, on_token=None):
        return "Error de OpenRouter: respuesta vacía"

    async def _ollama(text, on_token=None):
        return "Dale, pongo otra."

    chat._compact_history = _noop
    chat._chat_gemini, chat._chat_openrouter, chat._chat_ollama = _gemini, _openrouter, _ollama
    assert asyncio.run(chat._chat_failover("cambiá la música")) == "Dale, pongo otra."
