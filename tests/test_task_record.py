"""agent_loop task record (odd/tasks/eris-task-state.md, S1).

Every `agent_loop run` keeps one record in the loops file with the task
fields, saved at each transition, written locked and atomically.
"""
import json
import sys
import threading
import types

import pytest

import core.agent_architecture as aa

STATES = {"queued", "running", "waiting_for_user", "verifying",
          "completed", "failed", "blocked"}


@pytest.fixture
def loop_env(tmp_path, monkeypatch):
    """Isolate agent_loop: temp loops file, no LLM, no side-effect modules."""
    loops_file = tmp_path / "agent_loops.json"
    monkeypatch.setattr(aa, "LOOPS_FILE", loops_file)
    monkeypatch.setattr(aa, "_agent_tools", lambda: [])
    monkeypatch.setattr(aa, "_get_evolved_rules", lambda: "")
    monkeypatch.setattr(aa, "_learn", lambda record: None)
    monkeypatch.setattr(aa, "_try_error_recovery", lambda *a, **k: None)
    for mod in ("core.metrics_dashboard", "core.capability_self_assessment",
                "core.self_evolving_prompts", "core.proactive_suggestions"):
        monkeypatch.setitem(sys.modules, mod, types.ModuleType(mod))
    return loops_file


def _plan(*descriptions):
    return [{"step": i + 1, "description": d, "tools": [], "status": "pending"}
            for i, d in enumerate(descriptions)]


def _script_chat(monkeypatch, replies):
    """_chat returns the scripted replies in order (tool calls, then text)."""
    it = iter(replies)
    monkeypatch.setattr(aa, "_chat", lambda *a, **k: next(it))


def _tc(name, args, cid="c1"):
    return {"content": "", "tool_calls": [{"id": cid, "name": name, "arguments": args}]}


def _done(text="Listo. FINALIZADO"):
    return {"content": text, "tool_calls": []}


def _only_record(loops_file):
    loops = json.loads(loops_file.read_text("utf-8"))
    assert len(loops) == 1
    return next(iter(loops.values()))


def test_run_writes_record_with_task_fields(loop_env, monkeypatch):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("escribir nota"))
    _script_chat(monkeypatch, [
        _tc("file_controller", {"action": "write", "path": "C:/tmp/nota.txt", "content": "x"}),
        _done(),
    ])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "Archivo escrito.")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))

    aa.agent_loop({"action": "run", "goal": "escribir una nota"})

    rec = _only_record(loop_env)
    assert rec["task_id"] and rec["goal"] == "escribir una nota"
    assert [s["description"] for s in rec["plan"]] == ["escribir nota"]
    assert rec["current_step"] == 1
    assert rec["state"] in STATES and rec["state"] not in {"queued", "running", "verifying"}
    call = rec["tools_called"][0]
    assert call["step"] == 1 and call["tool"] == "file_controller"
    assert call["outcome"] == "ok" and "nota.txt" in call["params"]
    assert call["result"].startswith("Archivo escrito")
    assert rec["artifacts_changed"] == ["C:/tmp/nota.txt"]
    assert rec["permission_decisions"] == []
    assert isinstance(rec["checks"], list)


def test_tool_outcomes_and_permission_decisions(loop_env, monkeypatch):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("tres llamadas"))
    _script_chat(monkeypatch, [
        {"content": "", "tool_calls": [
            {"id": "a", "name": "system_reader", "arguments": {}},
            {"id": "b", "name": "git_control", "arguments": {"action": "push"}},
            {"id": "c", "name": "web_search", "arguments": {"query": "x"}},
        ]},
        _done(),
    ])
    results = {
        "system_reader": "CPU 10%",
        "git_control": "[PERMISO DENEGADO] git_control: riesgo alto",
        "web_search": "[ERROR] web_search: timeout",
    }
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: results[name])
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (False, "NO"))

    aa.agent_loop({"action": "run", "goal": "probar resultados"})

    rec = _only_record(loop_env)
    outcomes = {c["tool"]: c["outcome"] for c in rec["tools_called"]}
    assert outcomes == {"system_reader": "ok", "git_control": "denied", "web_search": "error"}
    assert rec["permission_decisions"] == [
        {"step": 1, "tool": "git_control", "decision": "denied",
         "reason": "[PERMISO DENEGADO] git_control: riesgo alto"},
    ]
    assert rec["artifacts_changed"] == []


def test_record_is_saved_while_running(loop_env, monkeypatch):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("paso uno", "paso dos"))
    _script_chat(monkeypatch, [
        _tc("system_reader", {}), _done(),
        _tc("system_reader", {}), _done(),
    ])
    seen = []

    def run_tool(name, args, player=None):
        seen.append(_only_record(loop_env))
        return "ok"

    monkeypatch.setattr(aa, "_run_tool", run_tool)

    def verify(goal, log):
        seen.append(_only_record(loop_env))
        return True, "SI"

    monkeypatch.setattr(aa, "_verify", verify)

    aa.agent_loop({"action": "run", "goal": "dos pasos"})

    first, second, at_verify = seen
    assert first["state"] == "running" and first["current_step"] == 1
    assert second["state"] == "running" and second["current_step"] == 2
    # step 1's tool call was persisted before step 2 ran
    assert [c["step"] for c in second["tools_called"]] == [1]
    assert at_verify["state"] == "verifying"


def test_crash_mid_run_leaves_running_not_final(loop_env, monkeypatch):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("paso"))
    _script_chat(monkeypatch, [_tc("system_reader", {}), _done()])

    def boom(name, args, player=None):
        raise RuntimeError("worker died")

    monkeypatch.setattr(aa, "_run_tool", boom)

    with pytest.raises(RuntimeError):
        aa.agent_loop({"action": "run", "goal": "se cae"})

    assert _only_record(loop_env)["state"] == "running"


def test_status_shows_state(loop_env, monkeypatch):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("paso"))
    _script_chat(monkeypatch, [_tc("system_reader", {}), _done()])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: "ok")
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))
    aa.agent_loop({"action": "run", "goal": "ver estado"})

    out = aa.agent_loop({"action": "status"})

    rec = _only_record(loop_env)
    assert rec["state"] in out and "ver estado" in out


def test_save_is_atomic(loop_env, monkeypatch):
    replaced = []
    real_replace = aa.os.replace

    def spy(src, dst):
        replaced.append((str(src), str(dst)))
        return real_replace(src, dst)

    monkeypatch.setattr(aa.os, "replace", spy)

    aa._save_loops({"x": {"goal": "g"}})

    assert replaced and replaced[0][1] == str(loop_env)
    assert json.loads(loop_env.read_text("utf-8")) == {"x": {"goal": "g"}}
    assert [p.name for p in loop_env.parent.iterdir()] == [loop_env.name]


def test_concurrent_record_updates_are_not_lost(loop_env):
    def write(i):
        aa._store_loop_record({"task_id": f"t{i:02d}", "goal": str(i)})

    threads = [threading.Thread(target=write, args=(i,)) for i in range(30)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    loops = json.loads(loop_env.read_text("utf-8"))
    assert sorted(loops) == [f"t{i:02d}" for i in range(30)]
