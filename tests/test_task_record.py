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
    monkeypatch.delenv("ERIS_WORKSPACE", raising=False)
    monkeypatch.setattr(aa, "_agent_tools", lambda: [])
    monkeypatch.setattr(aa, "_get_evolved_rules", lambda: "")
    monkeypatch.setattr(aa, "_learn", lambda record: None)
    monkeypatch.setattr(aa, "_try_error_recovery", lambda *a, **k: None)
    import core.skill_recommender as sr
    monkeypatch.setattr(sr, "recommend_skills", lambda *a, **k: [])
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


# ── S2: completion needs evidence ─────────────────────────────────────────────

def _run(monkeypatch, plan, chat, tool_results, verdict=True, **params):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan(*plan))
    _script_chat(monkeypatch, chat)
    monkeypatch.setattr(aa, "_run_tool",
                        lambda name, args, player=None: tool_results[name])
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (verdict, "SI" if verdict else "NO"))
    return aa.agent_loop({"action": "run", "goal": "objetivo", **params})


def test_model_text_alone_is_not_completion(loop_env, monkeypatch):
    out = _run(monkeypatch, ["responder"], [_done("Hecho. FINALIZADO")], {})

    rec = _only_record(loop_env)
    assert rec["state"] == "failed"
    assert "FAILED" in out and "Sin verificar" in out


def test_successful_tool_and_yes_verdict_completes(loop_env, monkeypatch):
    out = _run(monkeypatch, ["leer cpu"], [_tc("system_reader", {}), _done()],
               {"system_reader": "CPU 10%"})

    rec = _only_record(loop_env)
    assert rec["state"] == "completed"
    assert "COMPLETED" in out and "system_reader" in out
    assert {c["check"]: c["passed"] for c in rec["checks"]}["llm_verdict"] is True


def test_no_verdict_downgrades_but_yes_never_promotes(loop_env, monkeypatch):
    _run(monkeypatch, ["leer cpu"], [_tc("system_reader", {}), _done()],
         {"system_reader": "CPU 10%"}, verdict=False)
    assert _only_record(loop_env)["state"] == "failed"


def test_denial_that_stopped_a_step_is_blocked(loop_env, monkeypatch):
    out = _run(monkeypatch, ["push"],
               [_tc("git_control", {"action": "push"}), _done("No pude hacer push: error de permiso.")],
               {"git_control": "[PERMISO DENEGADO] git_control: riesgo alto"})

    rec = _only_record(loop_env)
    assert rec["state"] == "blocked"
    assert "BLOCKED" in out and "riesgo alto" in out


def test_failed_step_without_denial_is_failed(loop_env, monkeypatch):
    _run(monkeypatch, ["buscar"],
         [_tc("web_search", {"query": "x"}), _done("Hubo un error en la búsqueda.")],
         {"web_search": "[ERROR] web_search: timeout"})
    assert _only_record(loop_env)["state"] == "failed"


def test_written_file_that_exists_completes(loop_env, monkeypatch, tmp_path):
    target = tmp_path / "nota.txt"
    target.write_text("x", "utf-8")
    _run(monkeypatch, ["escribir"],
         [_tc("file_controller", {"action": "write", "path": str(target)}), _done()],
         {"file_controller": "Archivo escrito."})

    rec = _only_record(loop_env)
    assert rec["state"] == "completed"
    assert {c["check"]: c["passed"] for c in rec["checks"]}["artifacts_verified"] is True


def test_claimed_file_that_does_not_exist_fails(loop_env, monkeypatch, tmp_path):
    missing = tmp_path / "nunca.txt"
    out = _run(monkeypatch, ["escribir"],
               [_tc("file_controller", {"action": "write", "path": str(missing)}), _done()],
               {"file_controller": "Archivo escrito."})

    rec = _only_record(loop_env)
    assert rec["state"] == "failed"
    assert {c["check"]: c["passed"] for c in rec["checks"]}["artifacts_verified"] is False
    assert "nunca.txt" in out.split("Sin verificar", 1)[1]


def test_verification_tool_covers_changed_artifacts(loop_env, monkeypatch, tmp_path):
    gone = tmp_path / "temporal.txt"
    _run(monkeypatch, ["escribir y revisar"],
         [{"content": "", "tool_calls": [
             {"id": "a", "name": "file_controller", "arguments": {"action": "write", "path": str(gone)}},
             {"id": "b", "name": "code_analyzer", "arguments": {"action": "verify", "path": str(gone)}},
         ]}, _done()],
         {"file_controller": "Archivo escrito.", "code_analyzer": "Sin problemas."})
    assert _only_record(loop_env)["state"] == "completed"


def test_deleted_file_is_not_expected_to_exist(loop_env, monkeypatch, tmp_path):
    _run(monkeypatch, ["borrar"],
         [_tc("file_controller", {"action": "delete", "path": str(tmp_path / "viejo.txt")}), _done()],
         {"file_controller": "Borrado."})
    assert _only_record(loop_env)["state"] == "completed"


def test_steps_left_unrun_are_not_completion(loop_env, monkeypatch):
    _run(monkeypatch, ["uno", "dos"], [_tc("system_reader", {}), _done()],
         {"system_reader": "ok"}, max_steps=1)
    assert _only_record(loop_env)["state"] == "failed"


# ── S3: one execution path ────────────────────────────────────────────────────

class _RealShapedDispatcher:
    """Same shape as ToolDispatcher.execute: async, one FunctionCall."""
    calls = 0

    async def execute(self, fc):
        type(self).calls += 1
        return {"result": "should not be used"}


def test_agentic_loop_runs_tools_through_gated_run_tool(monkeypatch):
    from core.agentic_loop import AgenticLoop
    seen = []
    monkeypatch.setattr(aa, "_run_tool",
                        lambda name, args, player=None: seen.append((name, args)) or "CPU 10%")
    loop = AgenticLoop(tool_dispatcher=_RealShapedDispatcher())

    out = loop._call_tool("system_reader", {"q": 1})

    assert seen == [("system_reader", {"q": 1})]
    assert out["error"] is None and out["result"] == "CPU 10%"
    assert _RealShapedDispatcher.calls == 0


def test_agentic_loop_reports_denials_and_errors(monkeypatch):
    from core.agentic_loop import AgenticLoop
    results = {"git_control": "[PERMISO DENEGADO] git_control: riesgo alto",
               "web_search": "[ERROR] web_search: timeout"}
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: results[name])
    loop = AgenticLoop(tool_dispatcher=_RealShapedDispatcher())

    assert "PERMISO DENEGADO" in loop._call_tool("git_control", {})["error"]
    assert "timeout" in loop._call_tool("web_search", {})["error"]


def test_agentic_loop_injected_runner_replaces_run_tool(monkeypatch):
    from core.agentic_loop import AgenticLoop
    monkeypatch.setattr(aa, "_run_tool", lambda *a, **k: pytest.fail("must not run"))
    loop = AgenticLoop(tool_runner=lambda name, params: f"fake {name}")

    assert loop._call_tool("x", {})["result"] == "fake x"


def test_verification_hook_uses_real_signature():
    tb = ("Traceback (most recent call last):\n  File \"x.py\", line 1\n"
          "ValueError: bad value")
    assert aa._verify_tool_output(tb, "code_helper") == "ValueError: bad value"


def test_long_error_stays_an_error_after_the_verification_hook(loop_env, monkeypatch):
    long_error = "[ERROR] web_search: the remote host closed the connection unexpectedly"
    _run(monkeypatch, ["buscar"], [_tc("web_search", {"query": "x"}), _done()],
         {"web_search": long_error})

    call = _only_record(loop_env)["tools_called"][0]
    assert call["outcome"] == "error"


# ── Review follow-ups (R3-001, R3-002, R4-001) ────────────────────────────────

def test_unrelated_read_does_not_cover_a_missing_file(loop_env, monkeypatch, tmp_path):
    missing = tmp_path / "nunca.txt"
    _run(monkeypatch, ["escribir y leer otra cosa"],
         [{"content": "", "tool_calls": [
             {"id": "a", "name": "file_controller", "arguments": {"action": "write", "path": str(missing)}},
             {"id": "b", "name": "file_controller", "arguments": {"action": "read", "path": str(tmp_path / "otro.txt")}},
         ]}, _done()],
         {"file_controller": "ok"})
    assert _only_record(loop_env)["state"] == "failed"


def test_check_before_the_write_does_not_cover_it(loop_env, monkeypatch, tmp_path):
    missing = tmp_path / "nunca.txt"
    _run(monkeypatch, ["leer y después escribir"],
         [{"content": "", "tool_calls": [
             {"id": "a", "name": "file_controller", "arguments": {"action": "read", "path": str(missing)}},
             {"id": "b", "name": "file_controller", "arguments": {"action": "write", "path": str(missing)}},
         ]}, _done()],
         {"file_controller": "ok"})
    assert _only_record(loop_env)["state"] == "failed"


def test_home_relative_artifact_is_found(loop_env, monkeypatch, tmp_path):
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "nota.txt").write_text("x", "utf-8")
    _run(monkeypatch, ["escribir"],
         [_tc("file_controller", {"action": "write", "path": "~/nota.txt"}), _done()],
         {"file_controller": "ok"})
    assert _only_record(loop_env)["state"] == "completed"


def test_save_retries_when_the_file_is_briefly_locked(loop_env, monkeypatch):
    real_replace = aa.os.replace
    failures = {"n": 2}

    def flaky(src, dst):
        if failures["n"]:
            failures["n"] -= 1
            raise PermissionError("in use")
        return real_replace(src, dst)

    monkeypatch.setattr(aa.os, "replace", flaky)
    monkeypatch.setattr(aa.time, "sleep", lambda s: None)

    aa._save_loops({"x": {"goal": "g"}})

    assert json.loads(loop_env.read_text("utf-8")) == {"x": {"goal": "g"}}


def test_save_failure_is_logged_not_silent(loop_env, monkeypatch, caplog):
    def locked(src, dst):
        raise PermissionError("in use")

    monkeypatch.setattr(aa.os, "replace", locked)
    monkeypatch.setattr(aa.time, "sleep", lambda s: None)

    with caplog.at_level("WARNING"):
        aa._save_loops({"x": {}})

    assert "agent_loops" in caplog.text
    assert [p.name for p in loop_env.parent.iterdir()] == []
