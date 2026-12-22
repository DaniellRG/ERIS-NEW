"""agent_loop coding flow: failures, checks, workspace, diff (odd/tasks/eris-coding-flow.md)."""
import sys

import pytest

import core.agent_architecture as aa
from tests.test_task_record import _done, _only_record, _plan, _script_chat, _tc, loop_env  # noqa: F401

# Backslashes and drive letters are path syntax only on Windows; on Linux they are file names.
_WINDOWS_PATHS = pytest.mark.skipif(sys.platform != "win32", reason="Windows path syntax")


def _run(monkeypatch, plan, chat, tool_results, verdict=True, **params):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan(*plan))
    _script_chat(monkeypatch, chat)
    monkeypatch.setattr(aa, "_run_tool",
                        lambda name, args, player=None: tool_results[name])
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (verdict, "SI" if verdict else "NO"))
    return aa.agent_loop({"action": "run", "goal": "objetivo", **params})


# ── S1: a failure reported in the tool's own words is an error ─────────────────

FAILURES = [
    "Tests FALLARON:\nE   assert 1 == 2",
    "Tests FALLARON después de 3 intentos:\n\nfoo",
    "FALLÓ (exit code: 1):\nboom",
    "FALLO persistente:\nSyntaxError",
    "FALLO persistente (2/3):\nx",
    "Error git: fatal: not a git repository",
    "Python ERROR (code 1):\nTraceback (most recent call last):",
    "Timeout: código excedió 30 segundos",
    "Timeout: el comando tardó más de 60s",
    "Comando denegado por seguridad: rm -rf",
    "Error: Texto no encontrado en el archivo.",
    "Archivo editado: a.py\n[PY_COMPILE] ⚠️ ERROR DE SINTAXIS: invalid syntax (a.py, line 3)",
]

SUCCESSES = [
    "Tests PASARON:\n3 passed",
    "OK:\nhola",
    "CPU 10%",
    "Resultados: no hubo errores en el log",
    "El archivo describe el error de sintaxis más común.",
]


@pytest.mark.parametrize("text", FAILURES)
def test_failure_text_is_an_error(text):
    assert aa._tool_outcome(text) == "error"


@pytest.mark.parametrize("text", SUCCESSES)
def test_normal_results_stay_ok(text):
    assert aa._tool_outcome(text) == "ok"


def test_existing_markers_keep_their_outcome():
    assert aa._tool_outcome("[ERROR] x: boom") == "error"
    assert aa._tool_outcome("[PERMISO DENEGADO] x: riesgo alto") == "denied"


def test_failing_tests_never_complete_the_run(loop_env, monkeypatch):
    out = _run(monkeypatch, ["correr tests"],
               [_tc("devops_pipeline", {"action": "run_tests"}), _done("Tests corridos. FINALIZADO")],
               {"devops_pipeline": "Tests FALLARON:\nE   assert 1 == 2"})

    rec = _only_record(loop_env)
    assert rec["tools_called"][0]["outcome"] == "error"
    assert rec["state"] == "failed"
    assert "COMPLETED" not in out


def test_failure_text_triggers_error_recovery(loop_env, monkeypatch):
    seen = []

    def recovery(result, name, args):
        seen.append(name)
        return None

    monkeypatch.setattr(aa, "_try_error_recovery", recovery)
    _run(monkeypatch, ["git"],
         [_tc("git_control", {"action": "status"}), _done("FINALIZADO")],
         {"git_control": "Error git: fatal: not a git repository"})
    assert seen == ["git_control"]


def test_denial_is_not_sent_to_error_recovery(loop_env, monkeypatch):
    seen = []
    monkeypatch.setattr(aa, "_try_error_recovery", lambda r, n, a: seen.append(n))
    _run(monkeypatch, ["push"],
         [_tc("git_control", {"action": "push"}), _done("No pude.")],
         {"git_control": "[PERMISO DENEGADO] git_control: riesgo alto"})
    assert seen == []


# ── S2: run_checks runs bounded checks and reports the real result ─────────────

def _ws(tmp_path, test_body="def test_ok():\n    assert 1 == 1\n"):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "test_sample.py").write_text(test_body, "utf-8")
    return ws


def _header(text):
    from actions.run_checks import parse_check_result
    parsed = parse_check_result(text)
    assert parsed is not None, text[:300]
    return parsed


def test_run_checks_passing_tests(tmp_path):
    from actions.run_checks import run_checks
    out = run_checks({"kind": "test", "workspace": str(_ws(tmp_path))})
    h = _header(out)
    assert h["passed"] is True and h["returncode"] == 0 and h["timed_out"] is False
    assert "pytest" in h["command"]
    assert "1 passed" in out
    assert aa._tool_outcome(out) == "ok"


def test_run_checks_failing_tests_is_an_error(tmp_path):
    from actions.run_checks import run_checks
    out = run_checks({"kind": "test", "workspace": str(_ws(tmp_path, "def test_bad():\n    assert 1 == 2\n"))})
    h = _header(out)
    assert h["passed"] is False and h["returncode"] == 1
    assert "1 failed" in out
    assert aa._tool_outcome(out) == "error"


def test_run_checks_compile_reports_syntax_error(tmp_path):
    from actions.run_checks import run_checks
    ws = _ws(tmp_path)
    (ws / "broken.py").write_text("def f(:\n", "utf-8")
    h = _header(run_checks({"kind": "compile", "workspace": str(ws), "paths": "broken.py"}))
    assert h["passed"] is False and h["kind"] == "compile"


def test_run_checks_timeout_is_reported(tmp_path, monkeypatch):
    import subprocess
    import actions.run_checks as rc

    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, kw.get("timeout"), output=b"partial")

    monkeypatch.setattr(rc.subprocess, "run", slow)
    h = _header(rc.run_checks({"kind": "test", "workspace": str(_ws(tmp_path)), "timeout": 7}))
    assert h["timed_out"] is True and h["passed"] is False


def test_run_checks_uses_argv_without_shell_and_bounded_timeout(tmp_path, monkeypatch):
    import types
    import actions.run_checks as rc
    seen = {}

    def fake(argv, **kw):
        seen.update(kw, argv=argv)
        return types.SimpleNamespace(returncode=0, stdout="ok", stderr="")

    monkeypatch.setattr(rc.subprocess, "run", fake)
    rc.run_checks({"kind": "lint", "workspace": str(_ws(tmp_path)), "timeout": 99999})
    assert isinstance(seen["argv"], list) and not seen.get("shell")
    assert "ruff" in seen["argv"]
    assert seen["timeout"] == rc.TIMEOUT_MAX


@pytest.mark.parametrize("paths", ["../outside.py", "-k evil", pytest.param("C:/Windows/win.ini", marks=_WINDOWS_PATHS)])
def test_run_checks_rejects_paths_outside_workspace_or_options(tmp_path, paths):
    from actions.run_checks import run_checks
    out = run_checks({"kind": "test", "workspace": str(_ws(tmp_path)), "paths": paths})
    assert out.startswith("[ERROR]")


def test_run_checks_rejects_unknown_kind_and_missing_workspace(tmp_path):
    from actions.run_checks import run_checks
    assert run_checks({"kind": "deploy", "workspace": str(_ws(tmp_path))}).startswith("[ERROR]")
    assert run_checks({"kind": "test", "workspace": str(tmp_path / "nope")}).startswith("[ERROR]")


def test_run_checks_is_registered_declared_and_offered_to_the_agent():
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_all_tool_names
    assert "run_checks" in get_all_tool_names()
    assert "run_checks" in {d["name"] for d in TOOL_DECLARATIONS}
    assert "run_checks" in aa.AGENT_TOOL_NAMES and "file_api" in aa.AGENT_TOOL_NAMES


def test_run_checks_runs_project_code_so_it_is_medium_risk():
    from core.permission_gate import PermissionGate
    needs, risk, _ = PermissionGate().assess_risk("run_checks", {"kind": "test"})
    assert needs and risk == "medium"


def test_agent_loop_records_each_check(loop_env, monkeypatch):
    from actions.run_checks import format_check_result
    failed = format_check_result("test", ["python", "-m", "pytest"], 1, False, "1 failed")
    _run(monkeypatch, ["tests"],
         [_tc("run_checks", {"kind": "test"}), _done("FINALIZADO")],
         {"run_checks": failed})
    rec = _only_record(loop_env)
    runs = [c for c in rec["checks"] if c.get("kind")]
    assert runs == [{"check": "run_checks", "kind": "test", "step": 1, "call": 0,
                     "command": "python -m pytest", "returncode": 1,
                     "passed": False, "timed_out": False}]


# ── S3: completion follows the checks ──────────────────────────────────────────

def _check(passed, kind="test"):
    from actions.run_checks import format_check_result
    return format_check_result(kind, ["python", "-m", "pytest"], 0 if passed else 1, False,
                               "1 passed" if passed else "1 failed")


def _run_calls(monkeypatch, calls, verdict=True):
    """One step that makes `calls` [(tool, args, result), ...] in order, then finishes."""
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("programar"))
    turn = {"content": "", "tool_calls": [{"id": f"c{i}", "name": name, "arguments": args}
                                          for i, (name, args, _) in enumerate(calls)]}
    _script_chat(monkeypatch, [turn, _done()])
    results = iter([r for _, _, r in calls])
    monkeypatch.setattr(aa, "_run_tool", lambda name, args, player=None: next(results))
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (verdict, "SI" if verdict else "NO"))
    return aa.agent_loop({"action": "run", "goal": "objetivo"})


@pytest.fixture
def code_file(tmp_path):
    path = tmp_path / "mod.py"
    path.write_text("x = 1\n", "utf-8")
    return path


def _write(path):
    return ("file_api", {"action": "write", "path": str(path)}, "Archivo escrito.")


def _test(passed, kind="test"):
    return ("run_checks", {"kind": kind}, _check(passed, kind))


def test_code_change_with_passing_check_completes(loop_env, monkeypatch, code_file):
    out = _run_calls(monkeypatch, [_write(code_file), _test(True)])
    assert _only_record(loop_env)["state"] == "completed"
    assert "test: pasó" in out


def test_code_change_without_checks_is_not_completed(loop_env, monkeypatch, code_file):
    out = _run_calls(monkeypatch, [_write(code_file)])
    assert _only_record(loop_env)["state"] == "failed"
    assert "verificaciones no ejecutadas" in out.split("Sin verificar", 1)[1]
    assert "test: no ejecutado" in out


def test_failed_check_fails_the_run(loop_env, monkeypatch, code_file):
    out = _run_calls(monkeypatch, [_write(code_file), _test(False)])
    assert _only_record(loop_env)["state"] == "failed"
    assert "test: falló (returncode 1)" in out


def test_fixed_after_a_failure_completes(loop_env, monkeypatch, code_file):
    out = _run_calls(monkeypatch, [_write(code_file), _test(False), _write(code_file), _test(True)])
    assert _only_record(loop_env)["state"] == "completed"
    assert "test: pasó" in out


def test_check_before_the_last_code_write_does_not_count(loop_env, monkeypatch, code_file):
    out = _run_calls(monkeypatch, [_write(code_file), _test(True), _write(code_file)])
    assert _only_record(loop_env)["state"] == "failed"
    assert "verificaciones no ejecutadas" in out


def test_each_kind_is_judged_by_its_last_run(loop_env, monkeypatch, code_file):
    out = _run_calls(monkeypatch, [_write(code_file), _test(True), _test(False, "lint")])
    assert _only_record(loop_env)["state"] == "failed"
    assert "test: pasó" in out and "lint: falló" in out and "compile: no ejecutado" in out


def test_failed_check_without_code_change_still_fails(loop_env, monkeypatch):
    _run_calls(monkeypatch, [("system_reader", {}, "CPU 10%"), _test(False)])
    assert _only_record(loop_env)["state"] == "failed"


def test_non_code_change_needs_no_check(loop_env, monkeypatch, tmp_path):
    note = tmp_path / "nota.md"
    note.write_text("x", "utf-8")
    out = _run_calls(monkeypatch, [_write(note)])
    assert _only_record(loop_env)["state"] == "completed"
    assert "verificaciones:" not in out


# ── S4: workspace boundary and final diff ──────────────────────────────────────

@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    return root


def _loop(monkeypatch, calls, run_tool, **params):
    monkeypatch.setattr(aa, "_build_plan", lambda *a, **k: _plan("programar"))
    turn = {"content": "", "tool_calls": [{"id": f"c{i}", "name": name, "arguments": args}
                                          for i, (name, args) in enumerate(calls)]}
    _script_chat(monkeypatch, [turn, _done()])
    monkeypatch.setattr(aa, "_run_tool", run_tool)
    monkeypatch.setattr(aa, "_verify", lambda goal, log: (True, "SI"))
    return aa.agent_loop({"action": "run", "goal": "objetivo", **params})


def _recorder(results=None):
    ran = []

    def run_tool(name, args, player=None):
        ran.append((name, dict(args)))
        return (results or {}).get(name, "Archivo escrito.")
    return ran, run_tool


@pytest.mark.parametrize("target", ["outside", pytest.param("escape", marks=_WINDOWS_PATHS)])
def test_write_outside_the_workspace_is_denied_before_running(loop_env, monkeypatch, ws, tmp_path, target):
    path = str(tmp_path / "otro.py") if target == "outside" else "..\\escape.py"
    ran, run_tool = _recorder()
    out = _loop(monkeypatch, [("file_api", {"action": "write", "path": path})], run_tool,
                workspace=str(ws))
    rec = _only_record(loop_env)
    assert ran == []
    assert rec["tools_called"][0]["outcome"] == "denied"
    assert rec["permission_decisions"][0]["tool"] == "file_api"
    assert "fuera del workspace" in out


def test_write_inside_the_workspace_runs(loop_env, monkeypatch, ws):
    (ws / "mod.md").write_text("x", "utf-8")
    ran, run_tool = _recorder()
    _loop(monkeypatch, [("file_api", {"action": "write", "path": "mod.md"}),
                        ("file_api", {"action": "write", "path": str(ws / "sub" / "a.md")})],
          run_tool, workspace=str(ws))
    assert [n for n, _ in ran] == ["file_api", "file_api"]
    assert _only_record(loop_env)["permission_decisions"] == []


def test_without_workspace_writes_are_not_restricted(loop_env, monkeypatch, tmp_path):
    ran, run_tool = _recorder()
    _loop(monkeypatch, [("file_api", {"action": "write", "path": str(tmp_path / "x.md")})], run_tool)
    assert len(ran) == 1
    assert _only_record(loop_env)["workspace"] is None


def test_eris_workspace_is_the_default(loop_env, monkeypatch, ws, tmp_path):
    monkeypatch.setenv("ERIS_WORKSPACE", str(ws))
    ran, run_tool = _recorder()
    _loop(monkeypatch, [("file_api", {"action": "write", "path": str(tmp_path / "x.md")})], run_tool)
    assert ran == []
    assert _only_record(loop_env)["workspace"] == str(ws.resolve())


def test_missing_workspace_is_refused(loop_env, tmp_path):
    out = aa.agent_loop({"action": "run", "goal": "g", "workspace": str(tmp_path / "nope")})
    assert out.startswith("Error") and "workspace" in out
    assert not loop_env.exists()


def test_run_checks_defaults_to_the_loop_workspace(loop_env, monkeypatch, ws):
    ran, run_tool = _recorder({"run_checks": _check(True)})
    _loop(monkeypatch, [("run_checks", {"kind": "test"})], run_tool, workspace=str(ws))
    assert ran[0][1]["workspace"] == str(ws.resolve())


def test_code_graph_defaults_to_the_loop_workspace(loop_env, monkeypatch, ws):
    ran, run_tool = _recorder()
    _loop(monkeypatch, [("code_graph", {"action": "def", "name": "f"})], run_tool, workspace=str(ws))
    assert ran[0][1]["workspace"] == str(ws.resolve())


def _git(cwd, *args):
    import subprocess
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_final_diff_is_recorded_and_shown(loop_env, monkeypatch, ws):
    _git(ws, "init", "-q")
    _git(ws, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "base")
    (ws / "mod.md").write_text("old\n", "utf-8")
    _git(ws, "add", "mod.md")
    _git(ws, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "add mod")

    def run_tool(name, args, player=None):
        (ws / "mod.md").write_text("new\n", "utf-8")
        (ws / "nuevo.md").write_text("n\n", "utf-8")
        return "Archivo escrito."

    out = _loop(monkeypatch, [("file_api", {"action": "write", "path": "mod.md"})], run_tool,
                workspace=str(ws))
    diff = _only_record(loop_env)["diff"]
    assert diff["head_before"] == diff["head_after"] and len(diff["head_before"]) == 40
    assert "mod.md" in diff["status"] and "nuevo.md" in diff["status"]
    assert "mod.md" in diff["stat"]
    assert "diff del workspace" in out and "nuevo.md" in out


def test_workspace_without_git_has_no_diff(loop_env, monkeypatch, ws):
    ran, run_tool = _recorder()
    out = _loop(monkeypatch, [("file_api", {"action": "write", "path": "a.md"})], run_tool,
                workspace=str(ws))
    assert _only_record(loop_env)["diff"] is None
    assert "diff del workspace" not in out


# ── Tools whose first parameter is not named `parameters` (file_api, mission) ──

def test_run_tool_passes_args_to_a_params_signature(monkeypatch):
    import core.tool_registry as reg
    seen = {}

    def params_tool(params: dict) -> str:
        seen.update(params)
        return "ok"

    def parameters_tool(parameters=None, player=None) -> str:
        return f"got {parameters['x']} player={player}"

    tools = {"params_tool": params_tool, "parameters_tool": parameters_tool}
    monkeypatch.setattr(reg, "get_tool", lambda name: tools.get(name))
    assert aa._run_tool("params_tool", {"x": 1}, gated=False) == "ok" and seen == {"x": 1}
    assert aa._run_tool("parameters_tool", {"x": 2}, "P", gated=False) == "got 2 player=P"


def test_file_api_write_runs_through_the_agent_runner(tmp_path, monkeypatch):
    from tests.test_file_api_changes import _isolate
    _isolate(tmp_path, monkeypatch)
    target = tmp_path / "calc.py"
    out = aa._run_tool("file_api", {"action": "write", "path": str(target),
                                    "content": "x = 1\n", "backup": False}, gated=False)
    assert aa._tool_outcome(out) == "ok", out
    assert target.read_text("utf-8") == "x = 1\n"


# ── Verifier findings: guard bypasses and file_api failures ────────────────────

@pytest.mark.parametrize("text", [
    "Texto no encontrado en el archivo",
    "Archivo no existe: C:/x.py",
    "Directorio no existe: C:/x",
    "Backup no existe: a.bak",
    "Error editando: boom",
    "Error en edit: boom",
    "Error renombrando: boom",
    "El edit genera syntax error: invalid syntax",
    "Los edits generan syntax error: invalid syntax",
    "Edit 2: texto no encontrado",
    "El texto aparece 3 veces — no puedo hacer edit seguro",
    "Patrón 'after' no encontrado: x",
    "Acción desconocida: foo. Disponibles: read",
    "No pude deshacer: nada",
])
def test_file_api_failures_are_errors(text):
    assert aa._tool_outcome(text) == "error"


def test_relative_write_lands_inside_the_workspace(loop_env, monkeypatch, ws, tmp_path):
    other = tmp_path / "cwd"
    other.mkdir()
    monkeypatch.chdir(other)
    ran, run_tool = _recorder()
    _loop(monkeypatch, [("file_api", {"action": "write", "path": "rel.py"})], run_tool,
          workspace=str(ws))
    assert ran[0][1]["path"] == str(ws.resolve() / "rel.py")


@pytest.mark.parametrize("args", [
    {"action": "write", "file": "OUT"},
    {"action": "copy", "path": "a.py", "dst": "OUT"},
    {"action": "move", "path": "a.py", "target": "OUT"},
    pytest.param({"action": "rename", "path": "a.py", "new_name": "..\\..\\escapado.py"}, marks=_WINDOWS_PATHS),
])
def test_other_path_keys_cannot_escape(ws, tmp_path, args):
    args = {k: (str(tmp_path / "x.py") if v == "OUT" else v) for k, v in args.items()}
    assert aa._outside_workspace("file_api", args, str(ws.resolve()))


def test_undo_is_denied_inside_a_workspace(ws):
    assert aa._outside_workspace("file_api", {"action": "deshacer"}, str(ws.resolve()))


def test_reads_are_not_writes(ws, tmp_path):
    root = str(ws.resolve())
    assert aa._outside_workspace("file_api", {"action": "read", "path": str(tmp_path / "x.py")}, root) == []
    assert aa._changed_paths("file_api", {"action": "read", "path": "x.py"}) == []


def test_run_checks_cannot_target_another_workspace(ws, tmp_path):
    assert aa._outside_workspace("run_checks", {"kind": "test", "workspace": str(tmp_path)},
                                 str(ws.resolve()))
    assert aa._outside_workspace("run_checks", {"kind": "test", "workspace": str(ws)},
                                 str(ws.resolve())) == []


def test_run_checks_rejects_dash_paths_after_normalizing(tmp_path):
    from actions.run_checks import run_checks
    out = run_checks({"kind": "test", "workspace": str(_ws(tmp_path)), "paths": "./-x"})
    assert out.startswith("[ERROR]")


@pytest.mark.parametrize("args", [{"action": "read", "path": "calc.py"},
                                  {"action": "list", "path": "."},
                                  {"action": "grep", "path": "src", "pattern": "x"}])
def test_relative_reads_resolve_inside_the_workspace(loop_env, monkeypatch, ws, args):
    # Found in a live run: the model read `calc.py`, the tool looked in ERIS's
    # own folder and answered "no existe".
    ran, run_tool = _recorder({"file_api": "contenido"})
    _loop(monkeypatch, [("file_api", args)], run_tool, workspace=str(ws))
    assert ran[0][1]["path"] == str(ws / args["path"])


def test_reads_without_workspace_keep_their_path(loop_env, monkeypatch, tmp_path):
    ran, run_tool = _recorder({"file_api": "contenido"})
    monkeypatch.delenv("ERIS_WORKSPACE", raising=False)
    _loop(monkeypatch, [("file_api", {"action": "read", "path": "calc.py"})], run_tool)
    assert ran[0][1]["path"] == "calc.py"


@pytest.mark.parametrize("tool, args, key", [
    ("shell_executor", {"action": "open", "target": "chrome"}, "target"),
    ("osint_agent", {"target": "192.168.1.5"}, "target"),
    ("translator", {"text": "hola", "target": "en"}, "target"),
    ("self_edit", {"action": "find", "file": "core/prompt.txt"}, "file"),
])
def test_non_path_arguments_of_reads_are_not_rewritten(loop_env, monkeypatch, ws, tool, args, key):
    ran, run_tool = _recorder({tool: "ok"})
    _loop(monkeypatch, [(tool, args)], run_tool, workspace=str(ws))
    assert ran[0][1][key] == args[key]
