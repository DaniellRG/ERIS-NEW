"""Ollama tool loop memory and options (S3 of odd/tasks/eris-agent-runtime.md).

The instance is built without __init__ (no network/config) and requests.post
is replaced by a scripted fake server.
"""
import asyncio

import pytest

import core.gemini_text_chat as gtc
from core.gemini_text_chat import GeminiTextChat


class _Resp:
    def __init__(self, message):
        self._message = message

    def raise_for_status(self):
        pass

    def json(self):
        return {"message": self._message}


@pytest.fixture
def chat(monkeypatch):
    c = object.__new__(GeminiTextChat)
    c._history = []
    c._system = "SYSTEM"
    c._dispatcher = None
    c._use_ollama = True
    c._ollama_base = "http://ollama"
    c._ollama_model = "qwen3:8b"
    c.executed = []

    async def _exec(name, args):
        c.executed.append((name, args))
        return f"result-of-{name}"

    c._execute_tool = _exec
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text="": [])
    monkeypatch.setattr(gtc, "_get_ollama_config", lambda: {
        "base_url": "http://ollama", "model": "qwen3:8b", "enabled": True,
        "num_ctx": 16384, "temperature": 0.3,
    })
    return c


def _script(monkeypatch, replies):
    payloads = []
    replies = list(replies)

    def fake_post(url, json=None, timeout=None, stream=False):
        payloads.append(json)
        return _Resp(replies.pop(0))

    import requests
    monkeypatch.setattr(requests, "post", fake_post)
    return payloads


def _texts(history):
    return [(m.role, " ".join(p.text for p in m.parts)) for m in history]


def test_plain_reply_is_stored_in_history(chat, monkeypatch):
    _script(monkeypatch, [{"content": "Hola, soy Eris"}])
    out = asyncio.run(chat._chat_ollama("hola"))
    assert out == "Hola, soy Eris"
    assert _texts(chat._history) == [("user", "hola"), ("model", "Hola, soy Eris")]


def test_tool_turn_stores_user_and_single_final_reply(chat, monkeypatch):
    _script(monkeypatch, [
        {"content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {"query": "clima"}}}]},
        {"content": "Hace 20 grados"},
    ])
    out = asyncio.run(chat._chat_ollama("qué clima hace"))
    assert out == "Hace 20 grados"
    assert chat.executed == [("web_search", {"query": "clima"})]
    assert _texts(chat._history) == [("user", "qué clima hace"), ("model", "Hace 20 grados")]


def test_next_turn_sees_previous_reply_and_tool_trace(chat, monkeypatch):
    _script(monkeypatch, [
        {"content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {"query": "clima"}}}]},
        {"content": "Hace 20 grados"},
    ])
    asyncio.run(chat._chat_ollama("qué clima hace"))
    payloads = _script(monkeypatch, [{"content": "Dije 20 grados"}])
    asyncio.run(chat._chat_ollama("qué dijiste?"))
    msgs = payloads[0]["messages"]
    assistant = [m["content"] for m in msgs if m["role"] == "assistant"]
    assert any("Hace 20 grados" in a for a in assistant)
    assert any("web_search" in a and "result-of-web_search" in a for a in assistant)


def test_tool_trace_is_not_exported(chat, monkeypatch):
    _script(monkeypatch, [
        {"content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {}}}]},
        {"content": "Listo el clima"},
    ])
    asyncio.run(chat._chat_ollama("clima"))
    assert chat.export_history() == [
        {"role": "user", "text": "clima"}, {"role": "model", "text": "Listo el clima"},
    ]


def test_tool_results_carry_tool_name(chat, monkeypatch):
    payloads = _script(monkeypatch, [
        {"content": "", "tool_calls": [{"function": {"name": "web_search", "arguments": {}}}]},
        {"content": "ok"},
    ])
    asyncio.run(chat._chat_ollama("busca"))
    tool_msgs = [m for m in payloads[1]["messages"] if m["role"] == "tool"]
    assert tool_msgs == [{"role": "tool", "content": "result-of-web_search", "tool_name": "web_search"}]


def test_options_use_configured_num_ctx_and_temperature(chat, monkeypatch):
    payloads = _script(monkeypatch, [{"content": "hola"}])
    asyncio.run(chat._chat_ollama("hola"))
    assert payloads[0]["options"]["num_ctx"] == 16384
    assert payloads[0]["options"]["temperature"] == 0.3


def test_ollama_config_defaults(monkeypatch):
    import core.audio_config as ac
    monkeypatch.setattr(ac, "get_config", lambda: {})
    cfg = gtc._get_ollama_config()
    assert cfg["num_ctx"] == 16384
    assert cfg["temperature"] == 0.3


def test_ollama_config_overrides(monkeypatch):
    import core.audio_config as ac
    monkeypatch.setattr(ac, "get_config", lambda: {"ollama_num_ctx": 8192, "ollama_temperature": 0.1})
    cfg = gtc._get_ollama_config()
    assert cfg["num_ctx"] == 8192
    assert cfg["temperature"] == 0.1
