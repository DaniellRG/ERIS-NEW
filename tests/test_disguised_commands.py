"""The gate sees through disguised shell commands (core/shell_unmask.py)."""
from __future__ import annotations

import pytest

import core.permission_gate as pg

_REAL_ZONE = pg._zona_desc  # reads config/zone_policy.json, writes nothing


@pytest.fixture
def cfg(monkeypatch):
    state = {"ask_user_enabled": False}
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: dict(state))
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: "Zona protegida del sistema")
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    return state


def _never_ask(question):
    raise AssertionError(f"must not ask: {question}")


def _gate():
    g = pg.PermissionGate()
    g.set_ui_callback(_never_ask)
    return g


@pytest.mark.parametrize("tool, cmd", [
    ("shell_session", "s\\udo whoami"),
    ("shell_session", "s''udo whoami"),
    ("shell_session", 's"u"do whoami'),
    ("shell_executor", "r^m -rf build"),
    ("shell_executor", "python3 -c \"import os; os.system('s' + 'udo id')\""),
    ("terminal_agent", "r\\m -r ~/docs"),
    ("shell_session", "s$'u'do id"),
    ("shell_session", "su$()do id"),
])
def test_a_disguised_dangerous_command_is_judged_like_the_plain_one(cfg, monkeypatch, tool, cmd):
    monkeypatch.setattr(pg, "_zona_desc", _REAL_ZONE)
    needs, level, _desc = _gate().assess_risk(tool, {"command": cmd})
    assert needs and level == "high"
    assert not _gate().check(tool, {"command": cmd}).allowed


@pytest.mark.parametrize("cmd", ["ls -la", "echo hola", "dir C:\\Users\\danie", "git status"])
def test_plain_host_commands_keep_their_previous_verdict(cfg, monkeypatch, cmd):
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    assert _gate().assess_risk("shell_session", {"command": cmd})[1] != "high"
