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
    monkeypatch.setattr(gtc, "_MODEL_COOLDOWN", {})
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
    client_line = next(line for line in src.splitlines() if "self._client = gemini_client(" in line)
    assert "timeout_ms=_GEMINI_TIMEOUT_MS" in client_line  # a hung request must not silence ERIS forever


# odd/tasks/eris-discord-live.md S1 -------------------------------------------

def _chain_chat(monkeypatch, answers):
    """A chat whose Gemini models answer from ``answers`` (model -> text or error)."""
    chat = object.__new__(gtc.GeminiTextChat)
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
    monkeypatch.setattr(gtc, "_chat_chain", lambda: ["m2", "m1", "m3"])
    monkeypatch.setattr(gtc, "_MODEL_COOLDOWN", {})
    monkeypatch.setattr(gtc.time, "sleep", lambda s: None)
    return chat, asked


def test_a_model_out_of_quota_hands_the_turn_to_the_next_gemini_model(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {
        "m1": RuntimeError("429 RESOURCE_EXHAUSTED"), "m2": "hola", "m3": "no"})
    assert asyncio.run(chat._chat_gemini("hola")) == "hola"
    assert asked == ["m1", "m2"]  # the configured model first, no retry while another is left
    asked.clear()
    assert asyncio.run(chat._chat_gemini("otra")) == "hola"
    assert asked == ["m2"]  # m1 rests for an hour instead of costing a request each turn


def test_a_model_that_does_not_exist_is_skipped(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {
        "m1": RuntimeError("404 NOT_FOUND models/m1"), "m2": RuntimeError("429 quota"), "m3": "ok"})
    assert asyncio.run(chat._chat_gemini("hola")) == "ok"
    assert asked == ["m1", "m2", "m3"]


def test_every_model_out_of_quota_still_reads_as_a_quota_error(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {m: RuntimeError("429 quota") for m in ("m1", "m2", "m3")})
    assert asyncio.run(chat._chat_gemini("hola")).startswith("Error de Gemini: cuota agotada")
    asked.clear()
    assert asyncio.run(chat._chat_gemini("hola")).startswith("Error de Gemini: cuota agotada")
    assert asked == []  # all resting: no request at all


def test_other_errors_keep_the_old_behaviour(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {
        "m1": RuntimeError("400 INVALID_ARGUMENT"), "m2": "hola", "m3": "no"})
    assert asyncio.run(chat._chat_gemini("hola")).startswith("Error de Gemini: 400")
    assert asked == ["m1"]


def test_a_server_error_that_only_mentions_429_does_not_rest_the_model(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {
        "m1": RuntimeError("500 INTERNAL trace 14049 4290"), "m2": "hola", "m3": "no"})
    assert asyncio.run(chat._chat_gemini("hola")) == "hola"  # a 5xx tries the next model
    assert asked == ["m1", "m2"]
    rest = gtc._MODEL_COOLDOWN["m1"] - gtc.time.time()
    assert 0 < rest <= gtc._MODEL_SKIP_SECONDS["5xx"]  # a short rest, never the hour of a 429


# odd/tasks/eris-hearing.md S4 --------------------------------------------------

def _hang(chat, hung, seconds=0.6):
    """Models in ``hung`` take ``seconds`` before answering."""
    import threading
    ask = chat._client.models.generate_content

    def slow(model, **kw):
        if model in hung:
            threading.Event().wait(seconds)  # time.sleep is faked here
        return ask(model=model, **kw)
    chat._client.models.generate_content = slow


def test_in_a_call_a_hung_model_hands_the_turn_to_the_next_one(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {"m1": "tarde", "m2": "hola", "m3": "no"})
    _hang(chat, {"m1"})
    chat.patience = 0.1
    started = gtc.time.time()
    assert asyncio.run(chat._chat_gemini("hola")) == "hola"
    assert gtc.time.time() - started < 0.5  # Danie waited 60 s for this answer
    assert 0 < gtc._MODEL_COOLDOWN["m1"] - gtc.time.time() <= 120


def test_the_last_model_gets_more_time_and_then_gives_up(monkeypatch):
    chat, _ = _chain_chat(monkeypatch, {"m1": "uno", "m2": "dos", "m3": "tres"})
    _hang(chat, {"m1", "m2", "m3"})
    chat.patience = 0.05
    assert asyncio.run(chat._chat_gemini("hola")).startswith("Error de Gemini")


def test_a_typed_chat_keeps_waiting(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {"m1": "con calma", "m2": "no", "m3": "no"})
    _hang(chat, {"m1"}, 0.2)
    assert chat._patience() is None
    assert asyncio.run(chat._chat_gemini("hola")) == "con calma"


def test_a_spoken_pc_turn_does_not_wait_a_minute(monkeypatch):
    from core import learning_log
    chat, _ = _chain_chat(monkeypatch, {})
    with learning_log.channel("cascade"):
        assert chat._patience() == gtc.VOICE_PATIENCE
        assert chat._patience(last=True) == gtc.VOICE_PATIENCE * 2


def test_an_error_inside_the_wait_is_still_that_error(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {"m1": RuntimeError("429 quota"), "m2": "hola", "m3": "no"})
    chat.patience = 5
    assert asyncio.run(chat._chat_gemini("hola")) == "hola"
    assert gtc._MODEL_COOLDOWN["m1"] - gtc.time.time() > 3000


def test_an_empty_answer_tries_the_next_gemini_model_first(monkeypatch):
    chat, asked = _chain_chat(monkeypatch, {"m1": "", "m2": "hola", "m3": "no"})
    assert asyncio.run(chat._chat_gemini("hola")) == "hola"
    assert asked == ["m1", "m2"]
    assert gtc._MODEL_COOLDOWN == {}  # not its fault: it is asked again next turn


def test_discord_calls_are_impatient(monkeypatch):
    from core import discord_bot as db

    class Chat:
        def __init__(self, **kw):
            pass

        def refresh_system_prompt(self, **kw):
            pass
    monkeypatch.setattr(gtc, "GeminiTextChat", Chat)
    brain = db.Brain()
    brain._ensure()
    assert brain._chat.patience == db.CALL_PATIENCE
