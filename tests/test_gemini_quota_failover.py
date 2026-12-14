"""A Gemini quota error never leaves ERIS waiting for minutes: it hands the turn to the next provider."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.gemini_text_chat as gtc  # noqa: E402


def _quota_chat(monkeypatch, slept):
    chat = object.__new__(gtc.GeminiTextChat)

    class _Models:
        calls = 0

        def generate_content(self, **kw):
            _Models.calls += 1
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")

    chat._client = type("C", (), {"models": _Models()})()
    chat._history, chat._system = [], ""
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    monkeypatch.setattr(gtc, "_get_chat_model", lambda: "gemini-test")
    monkeypatch.setattr(gtc.time, "sleep", slept.append)
    return chat, _Models


def test_a_quota_error_gives_up_in_seconds_and_reads_as_an_error(monkeypatch):
    slept = []
    chat, models = _quota_chat(monkeypatch, slept)
    out = asyncio.run(chat._chat_gemini("¿qué pasa si me acerco a un agujero negro?"))
    assert out.startswith("Error de Gemini")  # so chat() moves on to the next provider
    assert sum(slept) <= 5  # it used to wait 30 + 60 + 120 s while the owner talked to a deaf ERIS


def test_chat_moves_to_openrouter_when_gemini_is_out_of_quota(monkeypatch):
    slept = []
    chat, _ = _quota_chat(monkeypatch, slept)
    chat._use_gemini, chat._use_openrouter = True, True

    async def _noop():
        return None

    async def _openrouter(text):
        return "Te estira como un fideo."

    chat._compact_history = _noop
    chat._chat_openrouter = _openrouter
    assert asyncio.run(chat.chat("¿qué pasa si me acerco a un agujero negro?")) == "Te estira como un fideo."


def test_gemini_requests_have_a_timeout():
    src = (Path(__file__).resolve().parent.parent / "core" / "gemini_text_chat.py").read_text(encoding="utf-8")
    client_line = next(line for line in src.splitlines() if "self._client = genai.Client(" in line)
    assert '"timeout"' in client_line  # a hung request must not silence ERIS forever
