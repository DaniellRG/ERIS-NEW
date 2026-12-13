"""Unattended runs: never ask, keep delicate actions pending, continue the rest
(odd/tasks/eris-unattended-autonomy.md, S1 and S3)."""
import json
import threading

import pytest

import core.agent_architecture as aa
import core.permission_gate as pg
import core.pending_decisions as pd
from tests.test_task_record import _done, _only_record, _plan, _script_chat, _tc, loop_env  # noqa: F401


def _never_ask(question):
    raise AssertionError(f"an unattended run must not ask: {question}")


@pytest.fixture
def real_gate(monkeypatch, tmp_path, loop_env):
    """The real gate (asking enabled, a UI that must never be called) and fake tools."""
    import memory.config_manager as cm
    import core.standing_permissions as sp
    import core.tool_registry as reg
    monkeypatch.setattr(cm, "load_api_keys", lambda: {"ask_user_enabled": True})
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    monkeypatch.setattr(sp, "STANDING_FILE", tmp_path / "standing.json")
    gate = pg.PermissionGate()
    gate.set_ui_callback(_never_ask)
    monkeypatch.setattr(pg, "get_permission_gate", lambda: gate)
    monkeypatch.setattr(pd, "PENDING_FILE", tmp_path / "pending_decisions.json")
    ran = []

    def tool(name):
        def run(parameters=None, player=None):
            ran.append((name, dict(parameters or {})))
            return f"{name} ok"
        return run

    tools = {n: tool(n) for n in ("git_control", "system_reader", "file_api", "terminal_agent")}
    monkeypatch.setattr(reg, "get_tool", lambda name: tools.get(name))
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))
    return {"ran": ran, "gate": gate, "loops": loop_env}


def _go(monkeypatch, plan, chat, unattended=False, **params):
    """Run agent_loop; unattended=True runs it the way the runner does."""
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan(*plan))
    _script_chat(monkeypatch, chat)
    if unattended:
        with pg.unattended_mode():
            return aa.agent_loop({"action": "run", "goal": "objetivo", **params})
    return aa.agent_loop({"action": "run", "goal": "objetivo", **params})


PUSH_MAIN = ("git_control", {"action": "push", "branch": "main"})


def test_unattended_run_never_asks_and_keeps_the_decision_pending(real_gate, monkeypatch):
    out = _go(monkeypatch, ["subir"], [_tc(*PUSH_MAIN), _done("No pude subir. FINALIZADO")],
              unattended=True)
    rec = _only_record(real_gate["loops"])
    assert real_gate["ran"] == []
    assert rec["unattended"] is True
    assert rec["state"] == "waiting_for_user"
    assert len(rec["pending_decisions"]) == 1
    pending = pd.list_open()
    assert len(pending) == 1 and pending[0]["tool"] == "git_control"
    assert pending[0]["task_id"] == rec["task_id"] and "main" in pending[0]["reason"]
    assert "WAITING_FOR_USER" in out and "pendiente de tu OK" in out


def test_work_continues_after_a_deferred_action(real_gate, monkeypatch):
    _go(monkeypatch, ["subir", "leer cpu"],
        [_tc(*PUSH_MAIN), _done("Quedó pendiente. FINALIZADO"),
         _tc("system_reader", {}), _done("CPU leída. FINALIZADO")],
        unattended=True)
    rec = _only_record(real_gate["loops"])
    assert [n for n, _ in real_gate["ran"]] == ["system_reader"]
    assert [s["status"] for s in rec["steps"]] == ["completed", "completed"]
    assert rec["state"] == "waiting_for_user"


def test_medium_risk_runs_unattended_without_asking(real_gate, monkeypatch):
    _go(monkeypatch, ["commit"], [_tc("git_control", {"action": "commit", "message": "x"}), _done()],
        unattended=True)
    assert real_gate["ran"] == [("git_control", {"action": "commit", "message": "x"})]
    assert _only_record(real_gate["loops"])["state"] == "completed"


def test_policy_denial_is_not_a_pending_decision(real_gate, monkeypatch):
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {"git_control.push": "deny"})
    _go(monkeypatch, ["subir"], [_tc(*PUSH_MAIN), _done("No. FINALIZADO")], unattended=True)
    rec = _only_record(real_gate["loops"])
    assert rec["pending_decisions"] == [] and pd.list_open() == []
    assert rec["state"] != "waiting_for_user"


def test_attended_run_keeps_asking(real_gate, monkeypatch):
    asked = []
    real_gate["gate"].set_ui_callback(lambda q: asked.append(q) or False)
    _go(monkeypatch, ["subir"], [_tc(*PUSH_MAIN), _done("No pude. FINALIZADO")])
    rec = _only_record(real_gate["loops"])
    assert len(asked) == 1
    assert rec["unattended"] is False and rec["pending_decisions"] == []


def test_unattended_flag_accepts_text(real_gate, monkeypatch):
    _go(monkeypatch, ["leer"], [_tc("system_reader", {}), _done()], unattended="true")
    assert _only_record(real_gate["loops"])["unattended"] is True


def test_unattended_mode_is_per_thread():
    seen = {}
    with pg.unattended_mode():
        assert pg.is_unattended()
        t = threading.Thread(target=lambda: seen.update(other=pg.is_unattended()))
        t.start()
        t.join()
    assert seen["other"] is False and not pg.is_unattended()


def test_delegated_step_inherits_unattended_mode(real_gate, monkeypatch):
    from core import sub_agent_crew as crew
    seen = {}

    class Registry:
        def get_all_agents(self):
            return {"ResearchAnalyst": object()}

    monkeypatch.setattr(crew, "get_sub_agent_registry", lambda: Registry())
    monkeypatch.setattr(crew, "dispatch_to_sub_agent",
                        lambda agent, task, registry=None: seen.update(u=pg.is_unattended()) or "ok")
    monkeypatch.setattr(aa, "_permission_denied", lambda name, args: None)
    with pg.unattended_mode():
        aa._delegate("ResearchAnalyst", "investigar", 5)
    assert seen["u"] is True


def test_unattended_prompts_forbid_asking(real_gate, monkeypatch):
    systems = []

    def chat(messages, tools=None, max_tokens=0):
        systems.append(messages[0]["content"])
        return _done()

    monkeypatch.setattr(aa, "_chat", chat)
    with pg.unattended_mode():
        aa._build_plan("objetivo", "")
        aa._execute_step("objetivo", {"step": 1, "description": "x", "tools": []}, "", [])
    assert all("MODO DESATENDIDO" in s for s in systems)
    systems.clear()
    aa._build_plan("objetivo", "")
    assert "MODO DESATENDIDO" not in systems[0]


def test_pending_store_dedupes_and_survives_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(pd, "PENDING_FILE", tmp_path / "p.json")
    a = pd.add("t1", 1, "git_control", {"action": "push", "branch": "main"}, "riesgo alto")
    b = pd.add("t1", 1, "git_control", {"action": "push", "branch": "main"}, "riesgo alto")
    assert a == b and len(pd.list_open()) == 1
    saved = json.loads((tmp_path / "p.json").read_text("utf-8"))
    assert saved[0]["id"] == a and saved[0]["status"] == "open"
    assert pd.resolve(a, "approved") and pd.list_open() == []


# ── S4: the safest way, never the same effect by another route ────────────────

def _turn(*calls):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "name": n, "arguments": a}
                                          for i, (n, a) in enumerate(calls)]}


def test_same_effect_is_not_tried_by_another_route(real_gate, monkeypatch):
    out = _go(monkeypatch, ["subir"],
              [_turn(PUSH_MAIN, ("terminal_agent", {"command": "git push origin main"})),
               _done("ALTERNATIVA: dejar el commit local — el push necesita OK. FINALIZADO")],
              unattended=True)
    rec = _only_record(real_gate["loops"])
    assert real_gate["ran"] == []
    assert [c["outcome"] for c in rec["tools_called"]] == ["denied", "denied"]
    assert "same_effect_pending" in rec["tools_called"][1]["result"]
    assert len(rec["pending_decisions"]) == 1 and len(pd.list_open()) == 1


def test_same_effect_block_lasts_for_the_whole_run(real_gate, monkeypatch):
    _go(monkeypatch, ["subir", "otra vez"],
        [_tc(*PUSH_MAIN), _done("ALTERNATIVA: ninguna segura — esperar OK. FINALIZADO"),
         _tc("git_control", {"action": "push", "branch": "release"}), _done("FINALIZADO")],
        unattended=True)
    rec = _only_record(real_gate["loops"])
    assert "same_effect_pending" in rec["tools_called"][1]["result"]


def test_unrelated_work_still_runs_after_a_deferral(real_gate, monkeypatch):
    _go(monkeypatch, ["subir"],
        [_turn(PUSH_MAIN, ("git_control", {"action": "commit", "message": "wip"})),
         _done("ALTERNATIVA: commit local — reversible. FINALIZADO")],
        unattended=True)
    assert [n for n, _ in real_gate["ran"]] == ["git_control"]


def test_the_model_is_told_to_weigh_safer_alternatives(real_gate, monkeypatch):
    seen = []
    replies = iter([_tc(*PUSH_MAIN), _done("ALTERNATIVA: commit local — reversible. FINALIZADO")])

    def chat(messages, tools=None, max_tokens=0):
        seen.append([m.get("content", "") for m in messages])
        return next(replies)

    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("subir"))
    monkeypatch.setattr(aa, "_chat", chat)
    with pg.unattended_mode():
        aa.agent_loop({"action": "run", "goal": "g"})
    tool_message = seen[1][-1]
    assert "[PENDIENTE]" in tool_message and "ALTERNATIVA" in tool_message


def test_chosen_alternative_is_recorded_and_shown(real_gate, monkeypatch):
    out = _go(monkeypatch, ["subir"],
              [_tc(*PUSH_MAIN), _done("ALTERNATIVA: commit local en la rama — se puede deshacer\nFINALIZADO")],
              unattended=True)
    rec = _only_record(real_gate["loops"])
    assert rec["alternatives"] == [{"step": 1, "choice": "commit local en la rama — se puede deshacer"}]
    assert "alternativa elegida (paso 1)" in out


def test_deferral_without_an_alternative_is_reported(real_gate, monkeypatch):
    out = _go(monkeypatch, ["subir"], [_tc(*PUSH_MAIN), _done("No pude. FINALIZADO")],
              unattended=True)
    assert "sin alternativa segura registrada" in out.split("Sin verificar", 1)[1]


def test_attended_runs_have_no_effect_block(real_gate, monkeypatch):
    real_gate["gate"].set_ui_callback(lambda q: False)
    _go(monkeypatch, ["subir"],
        [_turn(PUSH_MAIN, ("git_control", {"action": "push", "branch": "release"})), _done("FINALIZADO")])
    rec = _only_record(real_gate["loops"])
    assert all("same_effect_pending" not in c["result"] for c in rec["tools_called"])
    assert rec["alternatives"] == []


# ── verifier findings (L9) ─────────────────────────────────────────────────────

def test_full_params_are_kept_and_hashed(tmp_path, monkeypatch):
    monkeypatch.setattr(pd, "PENDING_FILE", tmp_path / "p.json")
    long_a = {"action": "write", "content": "x" * 400 + "A"}
    long_b = {"action": "write", "content": "x" * 400 + "B"}
    a = pd.add("t", 1, "file_api", long_a, "r")
    b = pd.add("t", 1, "file_api", long_b, "r")
    assert a != b
    assert json.loads(pd.list_open()[0]["params"]) == long_a


def test_open_decisions_survive_the_size_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(pd, "PENDING_FILE", tmp_path / "p.json")
    monkeypatch.setattr(pd, "MAX_ENTRIES", 5)
    ids = [pd.add("t", i, "git_control", {"n": i}, "r") for i in range(8)]
    assert [p["id"] for p in pd.list_open()] == ids


def test_workspace_denial_is_not_a_pending_decision(real_gate, monkeypatch, tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    _go(monkeypatch, ["escribir"],
        [_tc("file_api", {"action": "write", "path": str(tmp_path / "fuera.md")}), _done("FINALIZADO")],
        unattended=True, workspace=str(ws))
    assert _only_record(real_gate["loops"])["pending_decisions"] == []


# ── review finding R1-001: only the owner's queue starts unattended work ───────

def test_model_cannot_switch_agent_loop_to_unattended(real_gate, monkeypatch):
    asked = []
    real_gate["gate"].set_ui_callback(lambda q: asked.append(q) or False)
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("escribir"))
    _script_chat(monkeypatch, [_tc("git_control", {"action": "commit", "message": "x"}), _done("FINALIZADO")])
    aa.agent_loop({"action": "run", "goal": "objetivo", "unattended": True})
    rec = _only_record(real_gate["loops"])
    assert rec["unattended"] is False
    assert asked, "the owner is present: a medium-risk command must still ask"
    assert real_gate["ran"] == []


def test_queuing_unattended_work_needs_the_owner(real_gate):
    for action in ("add", "start"):
        needs, risk, _ = pg.PermissionGate().assess_risk("unattended_tasks",
                                                        {"action": action, "goals": "x"})
        assert needs and risk == "medium", action
    assert pg.PermissionGate().assess_risk("unattended_tasks", {"action": "report"})[:2] == (False, "safe")
