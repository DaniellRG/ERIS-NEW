"""One yes of the owner is enough, for that change only; without a dialog the change is kept, not run."""
import asyncio
import contextvars
import threading
from types import SimpleNamespace

import pytest

from core import change_guard, permission_gate as pg, tool_registry, turn_guard
from core.agent_architecture import _run_tool

EDIT = {"action": "edit_file", "file": "core/gustos.py", "old_text": "a", "new_text": "b"}
OTHER = {**EDIT, "new_text": "c"}


@pytest.fixture
def gate(tmp_path, monkeypatch):
    """A gate that asks; every question is kept, and the owner says what ``answer`` holds."""
    g = pg.PermissionGate()
    g.answer, g.questions = "sí", []

    def ask(question):
        g.questions.append(question)
        return g.answer
    g.set_ui_callback(ask)
    monkeypatch.setattr(g, "_log_decision", lambda *a: None)
    monkeypatch.setattr(pg, "_gate", g)
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: False)
    monkeypatch.setattr(change_guard, "STORE", tmp_path / "change_proposals.json")
    monkeypatch.setattr(change_guard, "_notifier", lambda text: None)
    monkeypatch.setattr(turn_guard, "_RUNNING", [])
    return g


@pytest.fixture
def tools(monkeypatch):
    """Fake tools: each call keeps (name, new_text, was it allowed to change her code)."""
    ran = []

    def fake(name, inner=None):
        def tool(parameters=None, player=None):
            ran.append((name, parameters.get("new_text") or parameters.get("command"), change_guard.allowed()))
            if inner:
                inner()
            return "Listo: hecho."
        monkeypatch.setitem(tool_registry._cache, name, change_guard.answered(name, tool))
    fake.ran = ran
    fake("self_edit")
    fake("terminal_agent")
    return fake


def says(monkeypatch, text):
    monkeypatch.setattr(turn_guard, "_RUNNING", [turn_guard.TurnWork(text)])


# ── one yes ──

def test_the_yes_of_the_dialog_is_enough(gate, tools):
    _run_tool("self_edit", dict(EDIT))
    assert tools.ran == [("self_edit", "b", True)] and len(gate.questions) == 1
    assert not change_guard.allowed()


def test_the_yes_serves_once_and_only_for_that_change(gate, tools):
    assert gate.check("self_edit", EDIT).allowed
    tool = tool_registry.get_tool("self_edit")
    tool(dict(OTHER))   # another change
    tool(dict(EDIT))    # the yes was dropped with that call
    assert gate.check("self_edit", EDIT).allowed
    tool(dict(EDIT))
    tool(dict(EDIT))    # a second time
    assert [ok for _, _, ok in tools.ran] == [False, False, True, False]


def test_what_was_approved_cannot_be_changed_afterwards(gate, tools):
    params = {**EDIT, "edits": [{"a": 1}]}
    assert gate.check("self_edit", params).allowed
    params["edits"][0]["a"] = 2
    tool_registry.get_tool("self_edit")(params)
    assert tools.ran[-1][2] is False


def test_the_yes_stays_in_its_thread(gate, tools):
    assert gate.check("self_edit", EDIT).allowed
    thread = threading.Thread(target=lambda: tool_registry.get_tool("self_edit")(dict(EDIT)))
    thread.start(), thread.join()
    assert tools.ran[-1][2] is False


def test_nothing_that_the_approved_change_starts_inherits_the_yes(gate, tools):
    seen, copies = [], []

    def inner():
        tool_registry.get_tool("terminal_agent")({"action": "run", "command": "git pull"})
        context = contextvars.copy_context()
        copies.append(context)
        thread = threading.Thread(target=lambda: seen.append(context.run(change_guard.allowed)))
        thread.start(), thread.join()
        assert change_guard.allowed()  # and the approved one goes on
    tools("self_edit", inner)
    _run_tool("self_edit", dict(EDIT))
    assert tools.ran == [("self_edit", "b", True), ("terminal_agent", "git pull", False)]
    assert seen == [False] and copies[0].run(change_guard.allowed) is False


def test_an_old_yes_expires(gate, tools, monkeypatch):
    assert gate.check("self_edit", EDIT).allowed
    now = change_guard.time.monotonic()
    monkeypatch.setattr(change_guard.time, "monotonic", lambda: now + 3600)
    tool_registry.get_tool("self_edit")(dict(EDIT))
    assert tools.ran[-1][2] is False


def test_a_question_that_said_nothing_of_her_code_gives_no_yes(gate, tools):
    _run_tool("terminal_agent", {"action": "run", "command": "ping -n 1 localhost"})
    assert gate.questions and tools.ran[-1][2] is False


def test_the_question_tells_what_the_command_changes(gate, tools):
    _run_tool("terminal_agent", {"action": "run", "command": "pip install pillow"})
    assert tools.ran[-1][2] is True and "instalar" in gate.questions[0].lower()


@pytest.mark.parametrize("answer", ["no", "", None, "sí, pero otro día", "¿qué cambia?"])
def test_no_yes_no_change(gate, tools, answer):
    gate.answer = answer
    assert "DENEGADO" in _run_tool("self_edit", dict(EDIT))
    tool_registry.get_tool("self_edit")(dict(EDIT))
    assert tools.ran == [("self_edit", "b", False)]


def test_a_trusted_session_is_not_a_yes(gate, tools):
    gate.trust_session("default", 5)
    gate.answer = "no"
    _run_tool("self_edit", dict(EDIT))
    assert tools.ran == [] and gate.questions


def test_the_dispatcher_takes_the_yes_to_the_thread_of_the_tool(gate, tools, monkeypatch):
    from core.tool_dispatcher import ToolDispatcher
    ui = SimpleNamespace(set_state=lambda s: None, write_log=lambda t: None, muted=True, ask=gate._ui_callback)
    dispatcher = ToolDispatcher(SimpleNamespace(ui=ui, speak=None, is_sleeping=False))

    async def both():
        await dispatcher.execute(SimpleNamespace(id="1", name="self_edit", args=dict(EDIT)))
        gate.answer = "no"
        await dispatcher.execute(SimpleNamespace(id="2", name="self_edit", args=dict(OTHER)))
        loop = asyncio.get_event_loop()  # nothing stays in the threads that were used
        return await asyncio.gather(*(loop.run_in_executor(None, change_guard.take_yes) for _ in range(8)))
    assert asyncio.run(both()) == [None] * 8
    assert tools.ran == [("self_edit", "b", True)]


# ── nobody to ask: kept, never run ──

@pytest.mark.parametrize("call", [("self_edit", EDIT), ("terminal_agent", {"action": "run", "command": "git pull"}),
                                  ("terminal_agent", {"action": "run", "command": "pip install pillow"}),
                                  ("file_editor", {"action": "write", "path": "core/x.py", "content": "x = 1"})])
@pytest.mark.parametrize("why", ["off", "unattended"])
def test_a_change_nobody_can_approve_now_is_kept(gate, tools, monkeypatch, call, why):
    if why == "off":
        monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
        result = gate.check(*call)
        assert result.reason.startswith("deny_autonomous")
    else:
        with pg.unattended_mode():
            result = gate.check(*call)
        assert result.reason.startswith("deferred")
    assert not result.allowed and change_guard.MARK in result.reason
    [kept] = change_guard.pending()
    assert kept["what"] == {"tool": call[0], "params": call[1]}
    assert tools.ran == [] and not gate.questions


def test_what_was_kept_runs_after_his_words(gate, tools, monkeypatch):
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    assert "DENEGADO" in _run_tool("self_edit", dict(EDIT))
    approve = {"action": "approve", "id": 1}
    assert not gate.check("self_modify", approve).allowed
    assert len(change_guard.pending()) == 1  # approving is not a change to keep
    says(monkeypatch, "aprobá el cambio 1")
    assert gate.check("self_modify", approve).allowed
    assert "hecho" in _run_tool("self_modify", approve)
    assert tools.ran == [("self_edit", "b", True)] and change_guard.pending() == []


def test_other_refusals_are_not_kept(gate, tools, monkeypatch):
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    assert not gate.check("file_controller", {"action": "delete", "path": "C:/fotos/a.png"}).allowed
    assert change_guard.pending() == []


def test_a_password_is_never_kept(gate, tools, monkeypatch):
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    assert not gate.check("self_edit", {**EDIT, "password": "hunter2"}).allowed
    assert change_guard.pending() == []


# ── approving and the keys ──

def test_the_dialog_approves_a_kept_change_and_says_which(gate, tools, monkeypatch):
    change_guard.propose_call("self_edit", dict(EDIT), "cambiar gustos")
    says(monkeypatch, "qué hora es")
    gate.answer = "no"
    assert "DENEGADO" in _run_tool("self_modify", {"action": "approve", "id": 1})
    assert "cambiar gustos" in gate.questions[0] and tools.ran == []
    gate.answer = "dale"
    assert "hecho" in _run_tool("self_modify", {"action": "approve", "id": 1})
    assert tools.ran == [("self_edit", "b", True)]


@pytest.mark.parametrize("words,free", [
    ("restaurá las claves de cifrado", True), ("podés recuperar mis claves desde la copia?", True), ("", False),
    ("no restaures las claves", False), ("qué pasa si restauro las claves", False), ("hacé una copia de las claves", False),
    ("restaurá la foto", False)])
def test_restoring_keys_needs_his_words(gate, monkeypatch, words, free):
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    says(monkeypatch, words)
    params = {"action": "restore_keys", "filepath": "C:/copia/claves.json", "password": "x"}
    assert gate.check("data_encryption", params).allowed is free
    with pg.unattended_mode():
        assert not gate.check("data_encryption", params).allowed


def test_a_copy_of_the_keys_and_the_lists(gate):
    assert gate.assess_risk("data_encryption", {"action": "backup_keys", "password": "x"})[1] == "medium"
    assert gate.assess_risk("self_modify", {"action": "proposals"})[1] == "safe"
    assert gate.assess_risk("self_modify", {"action": "reject", "id": 1})[1] == "safe"


def test_a_step_of_a_plan_uses_the_yes_to_its_command(gate, monkeypatch):
    import subprocess
    from actions import auto_agent
    ran = []

    def run(cmd, **kwargs):
        ran.append((cmd, change_guard.allowed()))
        return subprocess.CompletedProcess(cmd, 0, "ok", "")
    monkeypatch.setattr(auto_agent.subprocess, "run", run)
    step = {"tool_to_use": "shell", "parameters": {"command": "git pull"}}
    assert auto_agent._run_step(step)["success"]
    gate.answer = "no"
    assert not auto_agent._run_step(step)["success"]
    assert ran == [("git pull", True)]
