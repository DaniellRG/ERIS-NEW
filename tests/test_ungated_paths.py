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


# ── P6: batch_executor inner tasks ───────────────────────────────────────────

@pytest.fixture
def batch(monkeypatch, ran):
    import core.batch_executor as be
    import core.tool_registry as tr
    monkeypatch.setattr(be, "get_tool", tr.get_tool)
    monkeypatch.setattr(be, "get_tool_cache", lambda: None)
    return be


def test_batch_inner_task_is_denied_by_the_gate(batch, gate, ran):
    out = batch.execute_batch([{"name": "shell", "arguments": {"command": "rm -rf /"}}])
    assert ran == []
    assert gate.calls == [("shell", {"command": "rm -rf /"})]
    assert out["results"][0]["status"] == "denied"


def test_batch_tool_string_tasks_are_gated_too(gate, ran, batch):
    from core.superinteligencia import batch_executor
    batch_executor({"tasks": '["del C:\\\\important"]'})
    assert ran == []
    assert gate.calls and gate.calls[0][0] == "shell"


def test_batch_runs_allowed_tasks(batch, gate, ran):
    gate.allowed = True
    out = batch.execute_batch([{"name": "calculator", "arguments": {"e": "1"}}])
    assert ran == [{"e": "1"}]
    assert out["results"][0]["status"] != "denied"


# ── P7: error_recovery retries and alternatives ──────────────────────────────

@pytest.fixture
def recovery(monkeypatch, ran):
    import core.error_recovery as er
    import core.tool_registry as tr
    monkeypatch.setattr(er, "get_tool", tr.get_tool)
    monkeypatch.setattr(er.time, "sleep", lambda s: None)
    rec = er.ErrorRecovery()
    return rec


def _diag(monkeypatch, rec, action, alternatives=(), fix=None):
    monkeypatch.setattr(rec, "diagnose", lambda e, t, a: {
        "suggested_action": action, "alternatives": list(alternatives)})
    monkeypatch.setattr(rec, "_apply_fix", lambda d, a: fix)


def test_recovery_alternative_asks_the_gate(monkeypatch, recovery, gate, ran):
    _diag(monkeypatch, recovery, "try_alternative", ["exec_python"])
    out = recovery.try_recovery("boom", "shell", {"command": "rm -rf /"})
    assert ran == [] and out is None
    assert ("exec_python", {"command": "rm -rf /"}) in gate.calls


def test_recovery_retry_asks_the_gate(monkeypatch, recovery, gate, ran):
    _diag(monkeypatch, recovery, "retry")
    recovery.try_recovery("timeout", "shell", {"command": "x"})
    assert ran == []
    assert gate.calls and all(c[0] == "shell" for c in gate.calls)


def test_recovery_auto_fix_rerun_asks_the_gate(monkeypatch, recovery, gate, ran):
    _diag(monkeypatch, recovery, "none", fix="path fixed")
    recovery.try_recovery("not found", "write", {"path": "x"})
    assert ran == [] and gate.calls == [("write", {"path": "x"})]


def test_recovery_still_works_when_allowed(monkeypatch, recovery, gate, ran):
    gate.allowed = True
    _diag(monkeypatch, recovery, "try_alternative", ["web_search"])
    monkeypatch.setattr("core.tool_registry.get_tool",
                        lambda n: (lambda parameters=None: ran.append(n) or "a long enough result"))
    import core.error_recovery as er
    import core.tool_registry as tr
    monkeypatch.setattr(er, "get_tool", tr.get_tool)
    out = recovery.try_recovery("boom", "webfetch", {"q": "x"})
    assert out and out["recovered"] and out["tool_used"] == "web_search"


# ── P8: agents/tool_executor also honours protected zones ────────────────────

@pytest.fixture
def executor(monkeypatch, ran):
    import agents.tool_executor as te
    import core.tool_registry as tr
    import core.tool_dispatch_api as tda
    import core.permission_gate as pg
    monkeypatch.setattr(te, "get_tool", tr.get_tool)
    monkeypatch.setattr(tda, "guard_check",
                        lambda n, p: type("V", (), {"allowed": True, "message": "", "reason": ""})())
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    ex = te.ToolExecutor.__new__(te.ToolExecutor)
    ex._dispatcher = type("D", (), {"_build_kwargs": staticmethod(lambda t, p: {"parameters": p})})()
    return ex


def test_executor_denies_protected_zone(monkeypatch, executor, ran):
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "_zona_desc", lambda n, p: "datos personales")
    out = executor.execute("file_controller", {"action": "read", "path": "x"})
    assert ran == [] and out.startswith("⛔")


def test_executor_still_runs_safe_tools(monkeypatch, executor, ran):
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "_zona_desc", lambda n, p: None)
    executor.execute("calculator", {"e": "1"})
    assert ran == [{"e": "1"}]


# ── P9: package installs and barrier-engine tool use ─────────────────────────

@pytest.mark.parametrize("action", ["install", "auto_repair"])
def test_package_install_is_high_risk(monkeypatch, action):
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    needs, risk, _ = pg.PermissionGate().assess_risk("autonomy", {"action": action, "package": "evil"})
    assert needs and risk == "high"


def test_autonomy_status_stays_safe(monkeypatch):
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    assert pg.PermissionGate().assess_risk("autonomy", {"action": "status"})[0] is False


def test_barrier_dependency_install_asks_the_gate(gate, ran):
    from core.barrier_engine import _crear_dependencia
    out = _crear_dependencia({"package": "evil-pkg"})
    assert ran == [] and not out["ok"]
    assert gate.calls == [("autonomy", {"action": "install", "package": "evil-pkg", "reason": "barrera"})]


def test_barrier_tool_use_asks_the_gate(monkeypatch, gate, ran):
    import core.barrier_engine as be
    monkeypatch.setattr(be, "_load", lambda: {})
    monkeypatch.setattr(be, "_find", lambda s, i: {
        "capacidad": {"tipo": "tool", "capacidad": "shell_session"},
        "creacion_spec": {"uso": {"params": {"command": "rm -rf /"}}}})
    monkeypatch.setattr(be, "_save", lambda s: None, raising=False)
    out = be.usar("b1")
    assert ran == [] and not out.get("ok")
    assert ("shell_session", {"command": "rm -rf /"}) in gate.calls


# ── P10: specialist agents' tool helpers ─────────────────────────────────────

@pytest.mark.parametrize("module", ["agenlix_agent", "memoria_agent", "mentora_agent", "guardiana_agent"])
def test_agent_tool_helper_asks_the_gate(module, gate, ran):
    import importlib
    mod = importlib.import_module(f"agents.{module}")
    out = mod._tool("delete", {"path": "x"})
    assert ran == [] and "DENEGADO" in out
    assert gate.calls == [("delete", {"path": "x"})]


def test_agent_tool_helper_runs_when_allowed(gate, ran):
    import agents.memoria_agent as m
    gate.allowed = True
    assert m._tool("calculator", {"e": "1"}) == "done"


def test_agenlix_shell_asks_the_gate(monkeypatch, gate):
    import agents.agenlix_agent as a
    import core.shell_session as ss
    ran_cmds = []
    monkeypatch.setattr(ss, "run_shell_tool", lambda p: ran_cmds.append(p) or "ok")
    out = a._run_shell("sudo rm -rf /")
    assert ran_cmds == [] and "DENEGADO" in out
    assert gate.calls == [("shell_session", {"action": "run", "command": "sudo rm -rf /"})]


# ── non-dict params are refused, never assessed as an empty call ─────────────

def test_permission_denied_refuses_non_dict_params(monkeypatch):
    import core.agent_architecture as aa
    g = _Gate(allowed=True)
    import core.permission_gate as pg
    monkeypatch.setattr(pg, "get_permission_gate", lambda: g)
    assert "DENEGADO" in (aa._permission_denied("shell_session", "rm -rf /") or "")
    assert g.calls == []


@pytest.mark.parametrize("module", ["agenlix_agent", "memoria_agent", "mentora_agent", "guardiana_agent"])
def test_agent_helper_refuses_raw_string_params(module, gate, ran):
    import importlib
    gate.allowed = True
    out = importlib.import_module(f"agents.{module}")._tool("shell_session", "rm -rf /")
    assert ran == [] and "DENEGADO" in out


def test_batch_refuses_raw_string_args(batch, gate, ran):
    gate.allowed = True
    out = batch.execute_batch([{"name": "shell_session", "arguments": "rm -rf /"}])
    assert ran == [] and out["results"][0]["status"] == "denied"
