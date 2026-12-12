"""Agent tool execution goes through the permission gate (S6 of odd/tasks/eris-agent-runtime.md).

`core.agent_architecture._run_tool` is used by agent_loop, the multi-agent
orchestrator, parallel agents and routines; it used to call the registry
directly, bypassing the gate the dispatcher enforces.
"""
import pytest

import core.agent_architecture as aa
import core.gemini_text_chat as gtc


class _Gate:
    def __init__(self, allowed=True, boom=False):
        self.allowed, self.boom, self.calls = allowed, boom, []

    def check(self, name, params):
        self.calls.append((name, params))
        if self.boom:
            raise RuntimeError("gate down")
        return type("R", (), {"allowed": self.allowed, "reason": "denied_by_user"})()


@pytest.fixture
def tool(monkeypatch):
    ran = []

    def fake_tool(parameters=None):
        ran.append(parameters)
        return "done"

    import core.tool_registry as tr
    monkeypatch.setattr(tr, "get_tool", lambda name: fake_tool)
    return ran


def _use_gate(monkeypatch, gate):
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "get_permission_gate", lambda: gate)


def test_allowed_tool_runs(monkeypatch, tool):
    gate = _Gate(allowed=True)
    _use_gate(monkeypatch, gate)
    assert aa._run_tool("file_controller", {"action": "list"}) == "done"
    assert gate.calls == [("file_controller", {"action": "list"})]
    assert tool == [{"action": "list"}]


def test_denied_tool_does_not_run(monkeypatch, tool):
    _use_gate(monkeypatch, _Gate(allowed=False))
    out = aa._run_tool("terminal_agent", {"command": "rm -rf /"})
    assert tool == []
    assert "PERMISO DENEGADO" in out


def test_gate_failure_fails_closed(monkeypatch, tool):
    _use_gate(monkeypatch, _Gate(boom=True))
    out = aa._run_tool("terminal_agent", {"command": "dir"})
    assert tool == []
    assert "PERMISO DENEGADO" in out


def test_already_gated_callers_can_skip_second_check(monkeypatch, tool):
    gate = _Gate(allowed=False)
    _use_gate(monkeypatch, gate)
    assert aa._run_tool("system_monitor", {"action": "status"}, gated=False) == "done"
    assert gate.calls == []


def test_agent_loop_is_always_offered_on_text_paths():
    assert "agent_loop" in gtc._CORE_TOOLS
    names = [t["name"] for t in gtc._select_tools_for_intent("hola", max_tools=20)]
    assert "agent_loop" in names


def test_local_brain_tools_go_through_gate(monkeypatch, tool):
    from core.local_brain import LocalBrain
    brain = object.__new__(LocalBrain)
    _use_gate(monkeypatch, _Gate(allowed=False))
    out = brain._run_tool("terminal_agent", {"command": "dir"})
    assert tool == []
    assert out["ok"] is False and "PERMISO DENEGADO" in out["error"]


def test_telegram_bot_tools_go_through_gate(monkeypatch, tool):
    import actions.telegram_bot as tg
    _use_gate(monkeypatch, _Gate(allowed=False))
    out = tg._run_tool("default_api:terminal_agent", {"command": "dir"})
    assert tool == []
    assert "PERMISO DENEGADO" in out


@pytest.mark.parametrize("bad", [[], "", 0])
def test_run_tool_refuses_falsy_non_dict_params(monkeypatch, bad):
    """Falsy non-dict params must not be gated as {} while the tool gets the original."""
    import core.agent_architecture as aa
    import core.tool_registry as tr
    import core.permission_gate as pg
    ran = []

    class _AllowAll:
        def check(self, name, args):
            return type("P", (), {"allowed": True, "reason": ""})()

    # A permissive gate: the refusal must come from the non-dict check itself.
    monkeypatch.setattr(pg, "get_permission_gate", lambda: _AllowAll())
    monkeypatch.setattr(tr, "get_tool", lambda n: (lambda parameters=None: ran.append(parameters) or "ran"))

    out = aa._run_tool("zz_probe", bad)

    assert ran == []
    assert out.startswith("[PERMISO DENEGADO]")


def test_run_tool_none_params_run_as_empty_dict(monkeypatch):
    import core.agent_architecture as aa
    import core.tool_registry as tr
    import core.permission_gate as pg
    ran, gated = [], []

    class _Ok:
        allowed, reason = True, ""

    class _Gate:
        def check(self, name, args):
            gated.append(args)
            return _Ok()

    monkeypatch.setattr(pg, "get_permission_gate", lambda: _Gate())
    monkeypatch.setattr(tr, "get_tool", lambda n: (lambda parameters=None: ran.append(parameters) or "ran"))

    assert aa._run_tool("zz_probe", None) == "ran"
    assert ran == [{}] and gated == [{}]
