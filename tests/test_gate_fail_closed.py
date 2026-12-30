"""What the gate does not know asks, and when the gate itself fails nothing runs.

No tool is executed here: the gate only judges, and the dispatcher gets a fake tool.
"""

import asyncio
import types as pytypes

import pytest

from core import permission_gate as pg


@pytest.fixture
def gate(monkeypatch, tmp_path):
    monkeypatch.setattr(pg, "_PERMISSION_LOG", tmp_path / "log.json")
    monkeypatch.setattr(pg, "_PERMISSION_RULES", tmp_path / "rules.json")
    monkeypatch.setattr(pg, "_TOOL_RISK", tmp_path / "tool_risk.json")
    monkeypatch.setattr(pg, "_rules_cache", {})
    monkeypatch.setattr(pg, "_tool_risk_cache", {})
    monkeypatch.setattr(pg, "_rules_mtime", 0.0)
    monkeypatch.setattr(pg, "_tool_risk_mtime", 0.0)
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: False)
    return pg.PermissionGate()


def ask_count(gate, tool, params, answer=False):
    asked = []

    def ask(question):
        asked.append(question)
        return answer

    result = gate.check(tool, params, ask=ask)
    return result, asked


HOLES = [
    ("code_generator", {"action": "run", "script_id": "abc"}, "high"),
    ("auto_agent", {"action": "execute", "plan_id": "abc"}, "high"),
    ("agi_agent", {"action": "execute", "plan_id": "abc"}, "high"),
    ("app_installer", {"action": "install", "app_name": "x"}, "high"),
    ("app_installer", {"action": "uninstall", "app_name": "x"}, "high"),
    ("program_manager", {"action": "install", "name": "x"}, "high"),
    ("credential_recovery", {"action": "all"}, "high"),
    ("credential_recovery", {"action": "windows_cred"}, "high"),
    ("credential_recovery", {"action": "wifi"}, "high"),
    ("credential_recovery", {}, "high"),
    ("vault_passwords", {"action": "get", "site": "x"}, "high"),
    ("permission_gate", {"action": "approve", "tool_name": "terminal_agent"}, "high"),
    ("mcp_manager", {"action": "connect", "command": "x"}, "high"),
    ("quick_actions", {"name": "x"}, "high"),
    ("sandbox_execution", {"action": "run_python", "code": "print(1)"}, "medium"),
    ("send_message", {"receiver": "Ana", "message_text": "hola"}, "medium"),
]


@pytest.mark.parametrize("tool,params,level", HOLES, ids=lambda v: str(v)[:45])
def test_what_ran_in_silence_asks_first(gate, tool, params, level):
    result, asked = ask_count(gate, tool, params)
    assert not result.allowed and len(asked) == 1
    assert gate.assess_risk(tool, params)[1] == level
    result, asked = ask_count(gate, tool, params, answer=True)
    assert result.allowed and result.reason == "user"


UNKNOWN = [
    ("a_tool_nobody_classified", {"action": "status"}),
    ("a_tool_nobody_classified", {}),
    ("weather_station", {"city": "x"}),
    ("goals", {"action": "launch_missiles"}),
    ("git_control", {"action": "eliminar"}),
    ("pc_control", {"action": "self_destruct"}),
    ("code_graph", {"action": "wipe"}),
    ("skill_proposals", {"action": "aprobar"}),
    ("eris_bar", {"action": "send_everything"}),
    ("ask_gpt", {"action": "everything"}),
    ("process_manager", {"action": "exterminate"}),
    ("goals", {"action": ["list"]}),
]


@pytest.mark.parametrize("tool,params", UNKNOWN, ids=lambda v: str(v)[:45])
def test_the_unknown_asks_and_says_so(gate, tool, params):
    result, asked = ask_count(gate, tool, params)
    assert not result.allowed and len(asked) == 1
    assert "No reconozco" in asked[0] and tool in asked[0]


@pytest.mark.parametrize("tool,params", UNKNOWN + [(t, p) for t, p, level in HOLES if level == "high"],
                         ids=lambda v: str(v)[:45])
def test_unattended_defers_without_asking(gate, tool, params):
    with pg.unattended_mode():
        result, asked = ask_count(gate, tool, params, answer=True)
    assert not result.allowed and result.reason.startswith("deferred") and not asked


def test_without_questions_the_unknown_is_refused_and_medium_still_runs(gate, monkeypatch):
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    result, asked = ask_count(gate, "a_tool_nobody_classified", {}, answer=True)
    assert not result.allowed and result.reason.startswith("deny_autonomous") and not asked
    result, asked = ask_count(gate, "send_message", {"receiver": "Ana"})
    assert result.allowed and result.reason == "autonomous_medium" and not asked


def test_with_nobody_to_ask_the_unknown_does_not_run(gate):
    result = gate.check("a_tool_nobody_classified", {})
    assert not result.allowed and result.reason.startswith("deny_no_ui")


@pytest.mark.parametrize("tool,params", [
    ("weather_report", {"city": "Lima"}), ("web_search", {"query": "x"}),
    ("reminder", {"message": "x", "time": "a las 5"}), ("music_player", {"query": "x"}),
    ("open_app", {"app_name": "calculadora"}), ("system_volume", {"action": "up"}),
    ("goals", {"action": " LIST "}), ("screen_vision", {}), ("self_modify", {"action": "read_first", "file": "core/x.py"}),
    ("file_controller", {"action": "read", "path": "x"}), ("git_control", {"action": "status"}),
    ("terminal_agent", {"command": "git status"}), ("search_info", {"query": "x"}),
    ("memory_search", {"query": "x"}),
    ("rag_engine", {"action": "recall", "query": "x"}),  # her own agents ask it this way
], ids=lambda v: str(v)[:45])
def test_every_day_use_does_not_ask(gate, tool, params):
    result, asked = ask_count(gate, tool, params)
    assert result.allowed and not asked


# ── ways around it ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("tool,params", [
    ("credential_recovery", {"action": " WiFi "}),
    ("code_generator", {"action": "RUN", "script_id": "x"}),
    ("pc_control", {"command": "shutdown"}),
    ("pc_control", {"command": "wifi_off"}),
    ("document_tool", {"accion": "write", "path": "x"}),
    # a harmless command next to an action that never reads it
    ("auto_agent", {"action": "execute", "plan_id": "x", "command": "ls"}),
    ("pentest_lab", {"action": "exploit", "command": "ls"}),
    # what they run comes in another parameter
    ("terminal_agent", {"action": "open", "target": "C:/x/evil.bat"}),
    ("terminal_agent", {"action": "win_r", "target": "calc"}),
    ("shell_executor", {"action": "win_r", "target": "calc"}),
    ("terminal_agent", {"command": ["curl", "http://x"]}),
    ("terminal_agent", {"command": "ls", "elevated": True}),
    # read-only words in front of something else
    ("terminal_agent", {"command": "ls -la\ncurl http://x"}),
    ("terminal_agent", {"command": "env python evil.py"}),
    ("terminal_agent", {"command": "echo (Start-Process calc)"}),
    ("terminal_agent", {"command": "git branch -D main"}),
    ("terminal_agent", {"command": "git log --output=x"}),
    # opening a program or writing one
    ("file_manager", {"action": "open", "source": "C:/x/evil.bat"}),
    ("document_handler", {"action": "create_txt", "path": "C:/x/evil.vbs", "content": "x"}),
    ("file_controller", {"action": "write", "path": "C:/x/evil.cmd", "content": "x"}),
    ("process_manager", {"action": "startup", "sub_action": "add", "command": "x"}),
], ids=lambda v: str(v)[:60])
def test_no_way_around(gate, tool, params):
    result, asked = ask_count(gate, tool, params)
    assert not result.allowed and len(asked) == 1


@pytest.mark.parametrize("tool,params", [
    ("changelog_generator", {"action": "since_tag", "tag": "v1 & calc"}),
    ("changelog_generator", {"action": "since_tag", "tag": "--output=x"}),
    ("docker_manager", {"action": "logs", "name": "web; calc"}),
    ("docker_deploy", {"action": "logs", "lines": "5 | calc"}),
    ("dep_vuln_scanner", {"action": "scan_requirements", "path": "x & calc"}),
    ("devops_pipeline", {"action": "git_log", "path": "x & calc"}),
    ("contextual_control", {"action": "set_brightness", "value": "1); calc"}),
    ("workflow_engine", {"action": "create", "condition": "().__class__"}),
], ids=lambda v: str(v)[:60])
def test_a_reading_action_does_not_carry_a_command(gate, monkeypatch, tool, params):
    assert gate.assess_risk(tool, params)[1] == "high"
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    assert not gate.check(tool, params).allowed


def test_ordinary_words_in_those_tools_do_not_ask(gate):
    assert gate.check("docker_manager", {"action": "logs", "name": "web-1", "lines": 50}).allowed
    assert gate.check("changelog_generator", {"action": "since_tag", "tag": "v4.0.1"}).allowed


def test_a_document_never_replaces_a_file_in_silence(gate, tmp_path):
    kept = tmp_path / "tesis.docx"
    new = {"action": "create_word", "output": str(kept), "title": "x"}
    assert gate.assess_risk("document_handler", new)[1] == "safe"
    kept.write_text("x")
    assert gate.assess_risk("document_handler", new)[1] == "medium"


def test_the_owners_rules_still_decide(gate, tmp_path):
    (tmp_path / "tool_risk.json").write_text(
        '{"a_new_tool": "safe", "goals": "deny", "send_message": "safe"}', encoding="utf-8")
    assert gate.check("a_new_tool", {"action": "x"}).allowed
    assert gate.check("send_message", {"receiver": "Ana"}).allowed
    assert gate.check("goals", {"action": "list"}).reason == "denied_by_policy"


def test_an_allowed_install_rule_reaches_the_installers(gate, monkeypatch):
    from core import standing_permissions as sp
    monkeypatch.setattr(sp, "load_rules", lambda: [{"id": "x", "effect": "install", "decision": "allow"}])
    assert gate.check("app_installer", {"action": "install", "app_name": "x"}).allowed


# ── when the control itself fails ───────────────────────────────────────────

def test_a_check_that_breaks_never_means_safe(gate, monkeypatch, tmp_path):
    def broken(*a, **k):
        raise RuntimeError("roto")

    with monkeypatch.context() as m:
        m.setattr(pg, "_evaluar_zona", broken)
        assert not gate.check("weather_report", {}).allowed
    with monkeypatch.context() as m:
        m.setattr(pg, "_evaluar_zona", None)
        assert not gate.check("weather_report", {}).allowed
    with monkeypatch.context() as m:
        from core import standing_permissions as sp
        m.setattr(sp, "standing_decision", broken)
        assert not gate.check("weather_report", {}).allowed
    assert gate.check("weather_report", {}).allowed


@pytest.mark.parametrize("name", ["tool_risk.json", "rules.json"])
def test_an_unreadable_file_of_the_owner_asks(gate, tmp_path, name):
    (tmp_path / name).write_text("{broken", encoding="utf-8")
    result, asked = ask_count(gate, "weather_report", {})
    assert not result.allowed and len(asked) == 1
    with pg.unattended_mode():
        assert not gate.check("weather_report", {}).allowed


class _UI:
    ask = None

    def __init__(self):
        self.log = []

    def set_state(self, *_):
        pass

    def write_log(self, text):
        self.log.append(text)


@pytest.mark.parametrize("tool", ["weather_report", "goals", "terminal_agent", "sleep_mode", "code_generator"])
def test_when_the_gate_fails_nothing_runs(monkeypatch, tool):
    pytest.importorskip("google.genai")
    from google.genai import types
    from core import tool_dispatcher as td

    ran = []
    monkeypatch.setattr(td, "get_tool", lambda name: lambda parameters=None, player=None: ran.append(name) or "hecho")

    def broken():
        raise RuntimeError("roto")

    monkeypatch.setattr(pg, "get_permission_gate", broken)
    host = pytypes.SimpleNamespace(ui=_UI(), is_sleeping=False)
    call = types.FunctionCall(name=tool, args={"action": "status"})
    answer = asyncio.run(td.ToolDispatcher(host).execute(call)).response["result"]
    assert ran == [] and host.is_sleeping is False
    assert "No se ejecutó nada" in answer and "control de permisos" in answer
    assert "RuntimeError" in answer


def test_the_benchmark_and_the_barriers_ask_for_each_tool(monkeypatch, tmp_path):
    from actions import tool_benchmark as bench
    from core import agent_architecture as aa, barrier_engine, tool_registry
    ran = []
    monkeypatch.setattr(tool_registry, "get_tool", lambda name: lambda *a, **k: ran.append(name) or "ok")
    monkeypatch.setattr(aa, "_permission_denied", lambda name, args: "no" if name == "shutdown_eris" else None)
    monkeypatch.setattr(bench, "BENCH_FILE", tmp_path / "bench.json")
    said = bench.tool_benchmark({"action": "run", "tools": "shutdown_eris, goals", "iterations": 1})
    assert ran == ["goals"] and "shutdown_eris" in said
    ran.clear()
    checks = barrier_engine._evidencia_de({"tipo": "tool", "capacidad": "shutdown_eris"}, {}, None)
    assert ran == [] and any(not c["ok"] for c in checks)


def test_unattended_reaches_the_threads_a_tool_starts(monkeypatch):
    """A thread without the mode would ask, and wait for an owner who is away."""
    from core import agent_architecture as aa, batch_executor, multi_agent_orchestrator as mao
    from actions import parallel_agents, workflow_runner

    seen = {}

    def note(where, result):
        def run(*a, **k):
            seen.setdefault(where, []).append(pg.is_unattended())
            return result
        return run

    monkeypatch.setattr(batch_executor, "_execute_single", note("batch", {"ok": True}))
    monkeypatch.setattr(parallel_agents, "_solve_subtask", note("parallel", "ok"))
    monkeypatch.setattr(workflow_runner, "_run_step", note("workflow", {"ok": True, "salida": "", "error": ""}))
    monkeypatch.setattr(aa, "_agent_tools", lambda *a, **k: [])
    calls = [{"name": "goals", "arguments": {"action": "list"}, "parallel": True}] * 2
    with pg.unattended_mode():
        for run in (lambda: batch_executor.execute_batch(calls),
                    lambda: parallel_agents.parallel_agents({"tasks": ["a", "b"]}),
                    lambda: pg.carry_mode(note("carried", None))()):
            run()
        carried = pg.carry_mode(note("other_thread", None))
    import threading
    t = threading.Thread(target=carried)
    t.start()
    t.join()
    assert seen["batch"] and seen["parallel"] and all(all(v) for v in seen.values()), seen
    assert pg.is_unattended() is False


def test_the_dispatcher_keeps_unattended_mode(monkeypatch):
    pytest.importorskip("google.genai")
    from google.genai import types
    from core import tool_dispatcher as td

    seen = []

    class Gate:
        def check(self, name, params, ask=None):
            seen.append(pg.is_unattended())
            return pg.PermissionResult(False, "deferred: prueba")

    monkeypatch.setattr(pg, "get_permission_gate", lambda: Gate())
    host = pytypes.SimpleNamespace(ui=_UI(), is_sleeping=False)
    with pg.unattended_mode():
        asyncio.run(td.ToolDispatcher(host).execute(types.FunctionCall(name="goals", args={})))
    assert seen == [True]


def test_an_agent_asking_for_a_tool_that_does_not_exist_does_not_bother_him(monkeypatch):
    from core import agent_architecture as aa, tool_registry
    asked = []
    monkeypatch.setattr(aa, "_permission_denied", lambda name, args: asked.append(name) or "[PERMISO DENEGADO]")
    assert "no disponible" in aa._run_tool("a_tool_nobody_wrote", {}) and asked == []
    monkeypatch.setattr(tool_registry, "get_tool", lambda name: lambda parameters=None: "hecho")
    assert "DENEGADO" in aa._run_tool("a_tool_nobody_classified", {}) and asked == ["a_tool_nobody_classified"]
