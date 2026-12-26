"""Long work from the chat: no 60 s cut, enough tool rounds, and no "Listo." for an unfinished turn."""
from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import core.gemini_text_chat as gtc
import core.tool_dispatcher as td


def _dispatcher():
    d = object.__new__(td.ToolDispatcher)
    d._eris = types.SimpleNamespace(ui=None, speak=None)
    return d


def _dispatch(monkeypatch, name, func, short=0.05):
    monkeypatch.setattr(td, "_TOOL_TIMEOUT", short)
    monkeypatch.setattr(td, "get_tool", lambda n: func)

    async def run():
        return await _dispatcher()._generic_dispatch(name, {}, asyncio.get_running_loop())
    return asyncio.run(run())


def _slow():
    import time
    time.sleep(0.3)
    return "terminado"


@pytest.mark.parametrize("name", ["computer_use", "draw_picture", "agent_loop", "gui_train", "vm_practice", "run_checks"])
def test_long_tools_are_not_cut_at_the_short_limit(monkeypatch, name):
    assert _dispatch(monkeypatch, name, _slow) == "terminado"


def test_a_short_tool_that_hangs_is_reported_as_unconfirmed(monkeypatch):
    out = _dispatch(monkeypatch, "weather_report", _slow)
    assert "timeout" in out and "no hay resultado" in out  # it keeps running: never "abortada"
    assert td._result_status(out) == "error"


class _Call:
    name, args = "web_search", {"query": "x"}


def _gemini_chat(monkeypatch, tool_rounds):
    chat = object.__new__(gtc.GeminiTextChat)
    seen = {"requests": 0, "tools": 0}

    class _Models:
        def generate_content(self, **kw):
            seen["requests"] += 1
            more = seen["requests"] <= tool_rounds
            part = types.SimpleNamespace(text=None if more else "Terminé el informe.",
                                         function_call=_Call() if more else None)
            content = types.SimpleNamespace(parts=[part], role="model")
            return types.SimpleNamespace(candidates=[types.SimpleNamespace(content=content)])

    async def execute(name, args):
        seen["tools"] += 1
        return "ok"

    chat._client = types.SimpleNamespace(models=_Models())
    chat._history, chat._system, chat._use_ollama = [], "", False
    chat._execute_tool = execute
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    monkeypatch.setattr(gtc, "_chat_models", lambda: ["m"])
    return chat, seen


def test_a_task_of_many_steps_reaches_its_end(monkeypatch):
    chat, seen = _gemini_chat(monkeypatch, 15)
    assert asyncio.run(chat._chat_gemini("armá el informe")) == "Terminé el informe."
    assert seen["tools"] == 15


def test_running_out_of_rounds_is_never_listo(monkeypatch):
    chat, _ = _gemini_chat(monkeypatch, 10_000)
    out = asyncio.run(chat._chat_gemini("armá el informe"))
    assert out == gtc.OUT_OF_ROUNDS and "Listo" not in out


def test_openrouter_can_take_many_steps_too(monkeypatch):
    import requests
    chat = object.__new__(gtc.GeminiTextChat)
    chat._history, chat._system, chat._system_compact = [object()], "s", None
    chat._openrouter_api_key, chat._openrouter_model, chat._openrouter_url = "k", "m", "http://x"
    chat._openrouter_use_compact, chat._openrouter_max_tokens, chat._openrouter_fallbacks = False, 100, []
    chat._offer_tools, chat._use_ollama = True, True
    n = {"posts": 0}

    class _R:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            n["posts"] += 1
            call = [{"id": "1", "function": {"name": "web_search", "arguments": "{}"}}] if n["posts"] <= 9 else []
            return {"choices": [{"message": {"content": "" if call else "Hecho de verdad.", "tool_calls": call}}]}

    async def execute(name, args):
        return "ok"

    monkeypatch.setattr(requests, "post", lambda *a, **k: _R())
    monkeypatch.setattr(gtc, "_get_openrouter_config", dict)
    monkeypatch.setattr(gtc, "_gemini_tools", lambda text: [])
    import core.token_sync as ts
    monkeypatch.setattr(ts, "sync_token", lambda: None)
    chat._execute_tool = execute
    assert asyncio.run(chat._chat_openrouter("hacelo")) == "Hecho de verdad."


def test_the_time_he_uses_the_pc_does_not_count_against_a_tool(monkeypatch):
    import asyncio
    import time as t

    from core import pc_console, tool_dispatcher as td
    paused = [0.0]
    monkeypatch.setattr(pc_console, "paused_seconds", lambda: paused[0])

    async def run(pause):
        loop = asyncio.get_running_loop()
        fut = loop.run_in_executor(None, lambda: t.sleep(0.4) or "listo")
        paused[0] = 0.0
        loop.call_later(0.05, paused.__setitem__, 0, pause)
        return await td._wait_tool(fut, 0.2)
    assert asyncio.run(run(1.0)) == "listo"
    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(run(0.0))
