"""Tool execution paths outside the dispatcher ask the permission gate
(S3 of odd/tasks/eris-permission-boundary.md)."""
import asyncio

import pytest


class _Gate:
    def __init__(self, allowed=True, boom=False):
        self.allowed, self.boom, self.calls = allowed, boom, []

    def check(self, name, params):
        self.calls.append((name, dict(params or {})))
        if self.boom:
            raise RuntimeError("gate down")
        return type("R", (), {"allowed": self.allowed, "reason": "deny_autonomous: riesgo high"})()


@pytest.fixture
def ran(monkeypatch):
    calls = []

    def fake_tool(parameters=None, player=None):
        calls.append(parameters)
        return "done"

    import core.tool_registry as tr
    monkeypatch.setattr(tr, "get_tool", lambda name: fake_tool)
    return calls


@pytest.fixture
def gate(monkeypatch):
    import core.permission_gate as pg
    g = _Gate(allowed=False)
    monkeypatch.setattr(pg, "get_permission_gate", lambda: g)
    return g


# ── P5: text chat ────────────────────────────────────────────────────────────

def _chat(dispatcher=None):
    from core.gemini_text_chat import GeminiTextChat
    return GeminiTextChat(tool_dispatcher=dispatcher)


def test_text_chat_without_dispatcher_asks_the_gate(gate, ran):
    out = asyncio.run(_chat()._execute_tool("delete", {"path": "x"}))
    assert "DENEGADO" in out
    assert gate.calls == [("delete", {"path": "x"})]
    assert ran == []


def test_text_chat_without_dispatcher_runs_when_allowed(gate, ran):
    gate.allowed = True
    assert asyncio.run(_chat()._execute_tool("calculator", {"e": "1"})) == "done"
    assert ran == [{"e": "1"}]


def test_text_chat_gate_failure_is_fail_closed(gate, ran):
    gate.boom = True
    out = asyncio.run(_chat()._execute_tool("delete", {"path": "x"}))
    assert "DENEGADO" in out
    assert ran == []


def test_dispatcher_error_never_falls_back_to_ungated_execution(gate, ran):
    class _Broken:
        async def execute(self, fc):
            raise RuntimeError("dispatcher down")

    gate.allowed = True
    out = asyncio.run(_chat(_Broken())._execute_tool("delete", {"path": "x"}))
    assert ran == []
    assert "error" in out.lower()


def test_text_chat_with_dispatcher_uses_it(ran):
    seen = []

    class _Disp:
        async def execute(self, fc):
            seen.append(fc.name)
            return type("R", (), {"response": {"result": "via dispatcher"}})()

    out = asyncio.run(_chat(_Disp())._execute_tool("calculator", {}))
    assert seen == ["calculator"] and "via dispatcher" in out
    assert ran == []
