"""code_graph: query a graphify knowledge graph of a workspace."""
import subprocess

import pytest

from actions import code_graph as cg
from core import agent_architecture as aa


@pytest.fixture
def ws(tmp_path):
    (tmp_path / "graphify-out").mkdir()
    (tmp_path / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
    return tmp_path


@pytest.fixture
def runs(monkeypatch):
    """Fake graphify: records each run and answers `reply`."""
    seen = {"calls": [], "rc": 0, "out": "core/x.py:10  def f():", "exc": None}

    def fake_run(argv, **kw):
        seen["calls"].append({"argv": argv, **kw})
        if seen["exc"]:
            raise seen["exc"]
        return subprocess.CompletedProcess(argv, seen["rc"], seen["out"], "")

    monkeypatch.setattr(cg.subprocess, "run", fake_run)
    monkeypatch.setattr(cg, "_graphify_exe", lambda: "graphify")
    return seen


@pytest.mark.parametrize("params, args", [
    ({"action": "def", "name": "agent_loop"}, ["def", "agent_loop"]),
    ({"action": "callers", "name": "_run_tool"}, ["callers", "_run_tool"]),
    ({"action": "callees", "name": "main"}, ["callees", "main"]),
    ({"action": "importers", "name": "core/agent_router.py"}, ["importers", "core/agent_router.py"]),
    ({"action": "tests", "name": "classify_intent"}, ["tests", "classify_intent"]),
    ({"action": "outline", "name": "actions/run_checks.py"}, ["outline", "actions/run_checks.py"]),
    ({"action": "affected", "name": "_permission_denied"}, ["affected", "_permission_denied"]),
    ({"action": "explain", "name": "PermissionGate"}, ["explain", "PermissionGate"]),
    ({"action": "path", "name": "agent_loop", "to": "PermissionGate"}, ["path", "agent_loop", "PermissionGate"]),
    ({"action": "chain", "name": "agent_loop", "to": "_run_tool"}, ["chain", "agent_loop", "_run_tool"]),
    ({"action": "query", "query": "how are tools gated?"}, ["query", "how are tools gated?", "--budget", "2000"]),
    ({"action": "god_nodes"}, ["god-nodes"]),
])
def test_lookup_runs_a_fixed_argv_in_the_workspace(ws, runs, params, args):
    out = cg.code_graph({**params, "workspace": str(ws)})

    call, = runs["calls"]
    assert call["argv"] == ["graphify", *args]
    assert call["cwd"] == str(ws.resolve())
    assert "shell" not in call or call["shell"] is False
    assert out.startswith(f"[GRAPH] action={params['action']} returncode=0\n")
    assert out.endswith("core/x.py:10  def f():")


def test_build_updates_the_graph_without_model_keys(ws, runs, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    monkeypatch.setenv("OPENAI_API_KEY", "secret")
    out = cg.code_graph({"action": "build", "workspace": str(ws)})

    call, = runs["calls"]
    assert call["argv"] == ["graphify", "update", "."]
    assert call["timeout"] == cg.TIMEOUT_DEFAULT
    assert "GEMINI_API_KEY" not in call["env"] and "OPENAI_API_KEY" not in call["env"]
    assert out.startswith("[GRAPH] action=build returncode=0")


def test_every_model_key_and_endpoint_is_removed(ws, runs, monkeypatch):
    for key in ("DEEPSEEK_API_KEY", "GRAPHIFY_API_KEY", "AZURE_OPENAI_API_KEY",
                "OLLAMA_BASE_URL", "GRAPHIFY_BACKEND"):
        monkeypatch.setenv(key, "x")
    monkeypatch.setenv("TEMP", "C:/tmp-keep")
    cg.code_graph({"action": "god_nodes", "workspace": str(ws)})
    env = runs["calls"][0]["env"]
    assert not {"DEEPSEEK_API_KEY", "GRAPHIFY_API_KEY", "AZURE_OPENAI_API_KEY",
                "OLLAMA_BASE_URL", "GRAPHIFY_BACKEND"} & set(env)
    assert env["TEMP"] == "C:/tmp-keep"


def test_only_allowlisted_environment_reaches_graphify(ws, runs, monkeypatch):
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "s")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "c")
    cg.code_graph({"action": "god_nodes", "workspace": str(ws)})
    env = runs["calls"][0]["env"]
    assert set(env) <= set(cg._ENV_ALLOW) | {"PYTHONIOENCODING"}
    assert env["PYTHONIOENCODING"] == "utf-8"
    assert "PATH" in env or "Path" in env


def test_lookups_get_a_short_timeout_and_build_a_long_one(ws, runs):
    cg.code_graph({"action": "def", "name": "f", "workspace": str(ws)})
    cg.code_graph({"action": "build", "workspace": str(ws)})
    cg.code_graph({"action": "def", "name": "f", "workspace": str(ws), "timeout": 30})
    assert [c["timeout"] for c in runs["calls"]] == [cg.LOOKUP_TIMEOUT_DEFAULT, cg.TIMEOUT_DEFAULT, 30]


def test_graphify_is_found_on_path_or_in_the_uv_tool_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(cg.shutil, "which", lambda name: None)
    monkeypatch.setattr(cg.Path, "home", classmethod(lambda cls: tmp_path))
    assert cg._graphify_exe() is None
    exe = tmp_path / ".local" / "bin" / "graphify.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert cg._graphify_exe() == str(exe)
    monkeypatch.setattr(cg.shutil, "which", lambda name: "C:/tools/graphify.exe")
    assert cg._graphify_exe() == "C:/tools/graphify.exe"


def test_an_unrunnable_graphify_is_an_error(ws, monkeypatch):
    monkeypatch.setattr(cg, "_graphify_exe", lambda: "graphify")

    def boom(argv, **kw):
        raise OSError("access denied")
    monkeypatch.setattr(cg.subprocess, "run", boom)
    out = cg.code_graph({"action": "god_nodes", "workspace": str(ws)})
    assert out == "[ERROR] code_graph: no se pudo ejecutar graphify: access denied"


def test_nul_in_a_value_is_refused(ws, runs):
    out = cg.code_graph({"action": "def", "name": "a\x00b", "workspace": str(ws)})
    assert out.startswith("[ERROR] code_graph:") and "carácter nulo" in out
    assert runs["calls"] == []


def test_build_runs_without_an_existing_graph(tmp_path, runs):
    assert cg.code_graph({"action": "build", "workspace": str(tmp_path)}).startswith("[GRAPH] action=build")


def test_lookup_without_a_graph_asks_for_build(tmp_path, runs):
    out = cg.code_graph({"action": "def", "name": "f", "workspace": str(tmp_path)})
    assert out.startswith("[ERROR] code_graph:") and "action=build" in out
    assert runs["calls"] == []


@pytest.mark.parametrize("params, fragment", [
    ({"action": "borrar"}, "action debe ser"),
    ({"action": "def"}, "falta 'name'"),
    ({"action": "path", "name": "a"}, "falta 'to'"),
    ({"action": "query"}, "falta 'query'"),
    ({"action": "def", "name": "--graph=/etc/passwd"}, "no puede empezar con '-'"),
    ({"action": "path", "name": "a", "to": "-x"}, "no puede empezar con '-'"),
])
def test_bad_input_is_refused_before_running(ws, runs, params, fragment):
    out = cg.code_graph({**params, "workspace": str(ws)})
    assert out.startswith("[ERROR] code_graph:") and fragment in out
    assert runs["calls"] == []


def test_missing_workspace_and_missing_graphify(tmp_path, runs, monkeypatch):
    out = cg.code_graph({"action": "def", "name": "f", "workspace": str(tmp_path / "nope")})
    assert out.startswith("[ERROR] code_graph: el workspace no existe")

    (tmp_path / "graphify-out").mkdir()
    (tmp_path / "graphify-out" / "graph.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(cg, "_graphify_exe", lambda: None)
    out = cg.code_graph({"action": "def", "name": "f", "workspace": str(tmp_path)})
    assert out.startswith("[ERROR] code_graph: graphify no está instalado")
    assert "uv tool install graphifyy" in out


def test_not_found_and_ambiguous_are_answers_not_errors(ws, runs):
    runs["rc"], runs["out"] = 4, "not found: no symbol matching 'zz'"
    out = cg.code_graph({"action": "def", "name": "zz", "workspace": str(ws)})
    assert out.startswith("[GRAPH] action=def returncode=4\n")
    assert not aa._TOOL_FAILURE_START.match(out)


def test_no_match_explained_on_stderr_is_shown(ws, runs, monkeypatch):
    def fake_run(argv, **kw):
        return subprocess.CompletedProcess(argv, 4, "", "not found: no symbol matching 'zz'\n")
    monkeypatch.setattr(cg.subprocess, "run", fake_run)
    out = cg.code_graph({"action": "tests", "name": "zz", "workspace": str(ws)})
    assert out == "[GRAPH] action=tests returncode=4\nnot found: no symbol matching 'zz'"


def test_failure_timeout_and_long_output(ws, runs):
    runs["rc"], runs["out"] = 1, "Traceback: boom"
    assert cg.code_graph({"action": "god_nodes", "workspace": str(ws)}).startswith("[ERROR] code_graph: graphify falló (returncode=1)")

    runs["exc"] = subprocess.TimeoutExpired(["graphify"], 5)
    assert cg.code_graph({"action": "build", "workspace": str(ws), "timeout": 1}).startswith(
        "[ERROR] code_graph: graphify no terminó en 5 s")

    runs["exc"], runs["rc"], runs["out"] = None, 0, "x" * (cg.OUTPUT_MAX + 100)
    out = cg.code_graph({"action": "god_nodes", "workspace": str(ws)})
    assert "[recortado:" in out and len(out) < cg.OUTPUT_MAX + 300


def test_registered_declared_and_offered_to_agent_loop():
    from core.tool_declarations import TOOL_DECLARATIONS
    from core.tool_registry import get_tool

    assert get_tool("code_graph").__wrapped__ is cg.code_graph
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "code_graph")
    assert set(decl["parameters"]["properties"]) >= {"action", "workspace", "name", "to", "query"}
    assert "code_graph" in aa.AGENT_TOOL_NAMES


def test_gate_asks_only_for_build():
    from core.permission_gate import PermissionGate

    gate = PermissionGate()
    needs, risk, _ = gate.assess_risk("code_graph", {"action": "build"})
    assert (needs, risk) == (True, "medium")
    for action in ("def", "query", "god_nodes"):
        assert gate.assess_risk("code_graph", {"action": action})[:2] == (False, "safe")


def test_agent_loop_keeps_code_graph_in_its_workspace(tmp_path):
    outside = tmp_path.parent / "elsewhere"
    assert aa._outside_workspace("code_graph", {"action": "build", "workspace": str(outside)}, str(tmp_path)) \
        == [str(outside)]
    assert aa._outside_workspace("code_graph", {"action": "def", "workspace": str(tmp_path)}, str(tmp_path)) == []
