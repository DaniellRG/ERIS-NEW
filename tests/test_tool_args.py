"""Tools get their arguments the same way from the chat dispatcher and from
agent work (odd/tasks/eris-architecture-consolidation.md T5, S5)."""
from __future__ import annotations

import pytest

from core import agent_architecture as aa
from core import tool_args
from core import tool_registry as tr
from core import tool_wrappers as tw


def _dict_tool(parameters=None, player=None):
    return parameters, player


def _params_tool(params, player=None):
    return params


def _bare():
    return "bare"


def _two(url, task="", player=None):
    return url, task


# One rule for both paths ------------------------------------------------------

def test_a_dict_tool_gets_parameters_and_player():
    kw = tool_args.build_kwargs(_dict_tool, {"a": 1}, player="P")
    assert kw == {"parameters": {"a": 1}, "player": "P"}


def test_a_params_tool_and_a_bare_tool():
    assert tool_args.build_kwargs(_params_tool, {"a": 1}) == {"params": {"a": 1}, "player": None}
    assert tool_args.build_kwargs(_bare, {"a": 1}) == {}


def test_named_arguments_are_taken_from_the_dict():
    def safe(filepath, old_text, new_text):
        return filepath
    kw = tool_args.build_kwargs(safe, {"filepath": "a.py", "old_text": "x", "new_text": "y"})
    assert kw == {"filepath": "a.py", "old_text": "x", "new_text": "y"}


def test_speak_is_passed_only_when_the_tool_asks_for_it():
    def talker(parameters=None, speak=None):
        return speak
    assert "speak" not in tool_args.build_kwargs(_dict_tool, {}, speak=print)
    assert tool_args.build_kwargs(talker, {}, speak=print)["speak"] is print


def test_the_dispatcher_uses_the_shared_rule():
    from types import SimpleNamespace as NS

    from core.tool_dispatcher import ToolDispatcher
    disp = ToolDispatcher.__new__(ToolDispatcher)
    disp._eris = NS(speak=print, ui="UI")
    assert disp._build_kwargs(_dict_tool, {"a": 1}) == tool_args.build_kwargs(
        _dict_tool, {"a": 1}, player="UI", speak=print)


def test_agent_work_maps_named_arguments_too(monkeypatch):
    def search(query, limit, player=None):
        return f"{query}/{limit}"
    monkeypatch.setattr(tr, "get_tool", lambda name: search)
    assert aa._run_tool("x", {"query": "gatos", "limit": 3}, gated=False) == "gatos/3"


# Tools that only worked through the dispatcher's special cases -----------------

@pytest.mark.parametrize("name, wrapper", [
    ("browser_navigate", "browser_navigate"), ("browser_search", "browser_search"),
    ("stt_transcribe", "stt_transcribe"), ("desktop_companion", "desktop_companion"),
    ("live_reactions", "live_reactions"), ("screen_companion", "screen_companion"),
    ("ast_analyze", "ast_analyze"), ("task_engine", "task_engine")])
def test_the_registry_points_at_a_wrapper_that_takes_the_dict(name, wrapper):
    assert tr._TOOLS[name] == ("core.tool_wrappers", wrapper)


def test_browser_search_from_agent_work_sends_the_query(monkeypatch):
    import actions.browser_tools as bt
    seen = []
    monkeypatch.setattr(bt, "search_web_sync", lambda q: seen.append(q) or "resultados")
    assert aa._run_tool("browser_search", {"query": "gatos"}, gated=False) == "resultados"
    assert seen == ["gatos"]


def test_browser_navigate_sends_url_and_task(monkeypatch):
    import actions.browser_tools as bt
    monkeypatch.setattr(bt, "browse_url_sync", lambda url, task: None)
    assert tw.browser_navigate({"url": "https://a.org", "task": "leer"}) == \
        "Navegación completada: https://a.org"


def test_stt_transcribe_runs_the_async_transcriber(monkeypatch):
    import core.stt_engine as stt

    async def fake(path, language="es"):
        return f"{path}:{language}"
    monkeypatch.setattr(stt, "transcribe_file", fake)
    assert tw.stt_transcribe({"audio_path": "a.wav", "language": "en"}) == "a.wav:en"
    assert tw.stt_transcribe({"action": "otra"}) == "Acción no soportada: otra"


def test_desktop_companion_and_reactions_dispatch_by_action(monkeypatch):
    import actions.desktop_companion as dc
    import actions.live_reactions as lr
    monkeypatch.setattr(dc, "head_pat", lambda: "mimos")
    monkeypatch.setattr(lr, "show_reaction", lambda text, context: f"{text}@{context}")
    assert tw.desktop_companion({"action": "head_pat"}) == "mimos"
    assert tw.live_reactions({"action": "react", "text": "jaja"}) == "jaja@game"
    assert tw.desktop_companion({"action": "nada"}) == "Acción no soportada: nada"


def test_screen_companion_dispatches_by_action(monkeypatch):
    import actions.screen_companion as sc
    monkeypatch.setattr(sc, "get_game_controls", lambda game: f"controles de {game}")
    assert tw.screen_companion({"action": "get_controls", "game_name": "Celeste"}) == \
        "controles de Celeste"


def test_ast_analyze_reads_the_file(tmp_path):
    src = tmp_path / "m.py"
    src.write_text("import os\n\nclass A:\n    pass\n\ndef f():\n    return 1\n", encoding="utf-8")
    out = tw.ast_analyze({"action": "list_functions", "file": str(src)})
    assert "f" in out and "A" not in out
    assert "A" in tw.ast_analyze({"action": "list_classes", "file": str(src)})
    assert "os" in tw.ast_analyze({"action": "list_imports", "file": str(src)})
    full = tw.ast_analyze({"action": "analyze", "file": str(src)})
    assert "functions" in full and "classes" in full
    assert tw.ast_analyze({"action": "analyze"}).startswith("Especificá file")


def test_task_engine_lists_and_shows_tasks(tmp_path, monkeypatch):
    import json

    import core.task_engine as te
    monkeypatch.setattr(te, "_TASKS_DIR", tmp_path)
    (tmp_path / "task_1.json").write_text(json.dumps(
        {"id": "task_1", "goal": "ordenar fotos", "status": "done", "steps": []}), encoding="utf-8")
    assert "task_1" in tw.task_engine({"action": "list"}) and "ordenar fotos" in tw.task_engine({"action": "list"})
    assert "ordenar fotos" in tw.task_engine({"action": "status", "task_id": "task_1"})
    assert "No encontré" in tw.task_engine({"action": "status", "task_id": "nope"})
    assert "agent_loop" in tw.task_engine({"action": "create"})


def test_vm_snapshot_restore_declares_the_snapshot_it_reads():
    from core.tool_declarations import TOOL_DECLARATIONS
    decl = next(d for d in TOOL_DECLARATIONS if d["name"] == "vm_snapshot_restore")
    assert "snapshot" in decl["parameters"]["properties"]


def test_a_parameters_argument_wins_even_when_it_is_not_first():
    def agent(query=None, model="m", parameters=None, player=None):
        return query, parameters
    assert tool_args.build_kwargs(agent, {"query": "hola"}, player="P") == {
        "parameters": {"query": "hola"}, "player": "P"}


def test_pipecat_voice_never_blocks_agent_work():
    assert tr._TOOLS["pipecat_voice"] == ("core.tool_wrappers", "pipecat_voice")
    assert "desde la charla" in aa._run_tool("pipecat_voice", {"action": "start"}, gated=False)


def test_the_audit_flags_only_tools_that_get_the_dict_in_the_wrong_argument(monkeypatch):
    import importlib
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(tr.__file__).resolve().parent.parent / "tools"))
    audit = importlib.import_module("tool_audit")
    probe = {"__probe__": True}
    assert any(v is probe for v in tool_args.build_kwargs(lambda filepath: 0, probe).values())
    assert not any(v is probe for k, v in tool_args.build_kwargs(_params_tool, probe).items()
                   if k not in ("parameters", "params"))
    assert audit.build_kwargs is tool_args.build_kwargs


# Declarations that matched nothing the function reads --------------------------

def _decl(name):
    from core.tool_declarations import TOOL_DECLARATIONS
    return next(d for d in TOOL_DECLARATIONS if d["name"] == name)["parameters"]


def test_code_sandbox_declares_what_it_reads():
    decl = _decl("code_sandbox")
    assert set(decl["properties"]) == {"code", "language", "timeout"}
    assert decl["required"] == ["code"]


def test_workflow_engine_declares_what_it_reads_without_array_types():
    decl = _decl("workflow_engine")
    assert set(decl["properties"]) == {"action", "name", "trigger", "config", "condition",
                                       "actions", "enabled", "limit"}
    assert all(p["type"] in ("STRING", "INTEGER") for p in decl["properties"].values())


def test_a_workflow_run_never_claims_it_ran_tools(tmp_path, monkeypatch):
    import core.workflow_engine as we
    monkeypatch.setattr(we, "_WORKFLOWS_FILE", tmp_path / "workflows.json")
    monkeypatch.setattr(we, "_LOG_FILE", tmp_path / "log.json")
    we.workflow_engine_tool({"action": "create", "name": "mañana",
                             "actions": '[{"type": "open_app", "description": "abrir Spotify"}]'})
    out = we.workflow_engine_tool({"action": "run", "name": "mañana"})
    assert "ejecutadas" not in out and "no ejecuta" in out and "abrir Spotify" in out


def test_action_history_is_an_old_name_of_flow_recorder():
    from core.tool_aliases import resolve
    from core.tool_declarations import TOOL_DECLARATIONS
    assert resolve("action_history", {"action": "list"}) == ("flow_recorder", {"action": "list"})
    assert "action_history" not in tr._TOOLS
    assert not any(d["name"] == "action_history" for d in TOOL_DECLARATIONS)
    assert tr.get_tool("action_history") is not None
