"""ERIS asks before changing her own code, a call cannot choose who makes it, and a
trusted session covers only what the gate knows. Nothing is executed: the gate only judges."""

import os
from pathlib import PurePosixPath

import pytest

from core import permission_gate as pg
from tests.test_gate_fail_closed import ask_count, gate  # noqa: F401 - the isolated gate

FILE = {"file": "core/gustos.py", "reason": "x"}
WRITES = [
    {"action": "apply", "old_code": "a", "new_code": "b", **FILE},
    {"action": "modify", "old_code": "a", "new_code": "b", **FILE},
    {"action": "add_function", "function_code": "def f(): pass", **FILE},
    {"action": "add_import", "import_line": "import os", **FILE},
    {"action": "rollback"},
    # it writes the file and runs it before putting the old one back
    {"action": "apply", "old_code": "a", "new_code": "b", "dry_run": "true", **FILE},
    {"action": " APPLY ", "old_code": "a", "new_code": "b", **FILE},
]


@pytest.mark.parametrize("params", WRITES, ids=lambda p: p["action"] + str(p.get("dry_run", "")))
@pytest.mark.parametrize("tool", ["self_modify", "self_improve"])
def test_changing_her_own_code_asks(gate, monkeypatch, tool, params):  # noqa: F811
    result, asked = ask_count(gate, tool, params)
    assert not result.allowed and len(asked) == 1 and "código" in asked[0]
    assert ask_count(gate, tool, params, answer=True)[0].allowed
    with pg.unattended_mode():
        result, asked = ask_count(gate, tool, params, answer=True)
    assert result.reason.startswith("deferred") and not asked
    monkeypatch.setattr(pg, "_autonomy_enabled", lambda: True)
    assert gate.check(tool, params).reason.startswith("deny_autonomous")


@pytest.mark.parametrize("action", ["read_first", "analyze", "status", "self_improve"])
def test_reading_and_proposing_stay_free(gate, action):  # noqa: F811
    result, asked = ask_count(gate, "self_modify", {"action": action, "file": "core/gustos.py"})
    assert result.allowed and not asked


# ── who makes the call ──────────────────────────────────────────────────────

def test_a_call_cannot_choose_its_agent(gate):  # noqa: F811
    gate._cap_policy.deny("default", "*")
    gate._cap_policy.grant("admin", "*")
    result = gate.check("goals", {"action": "list", "agent_id": "admin"})
    assert not result.allowed and result.reason.startswith("denied_by_capability")
    assert gate.check("goals", {"action": "list"}, user="admin").allowed


def test_the_agent_the_runtime_names_cannot_be_hidden(gate):  # noqa: F811
    gate._cap_policy.deny("reader", "*")
    assert not gate.check("goals", {"action": "list", "agent_id": "default"}, user="reader").allowed


# ── the trusted session ─────────────────────────────────────────────────────

def trusted(gate, tool, params):  # noqa: F811
    """(result, questions) at the desktop, inside a trusted session."""
    asked = []
    gate.set_ui_callback(lambda q: asked.append(q) or False)
    gate.trust_session("default", 5)
    return gate.check(tool, params), asked


@pytest.mark.parametrize("tool,params", [
    ("a_tool_nobody_classified", {}),
    ("a_tool_nobody_classified", {"command": "pip install x"}),  # judged earlier as an install
    ("goals", {"action": "launch_missiles"}),
    ("auto_agent", {"action": "nope", "command": "rm -rf x"}),
    *[("self_modify", p) for p in WRITES],
    ("self_edit", {"action": "edit_file", "file": "core/gustos.py"}),
    ("self_extend", {"action": "implement", "name": "x"}),
    ("tool_creator", {"name": "x"}),
    ("file_editor", {"action": "edit", "path": "core/gustos.py"}),
    ("file_controller", {"action": "write", "path": str(pg._BASE / "core" / "permission_gate.py")}),
    ("file_manager", {"action": "move", "source": "C:/x/new.py", "destination": str(pg._BASE / "actions")}),
    ("code_engineer", {"action": "edit", "file_path": "core/../core/gustos.py"}),
    ("terminal_agent", {"command": "sed -i s/a/b/ core/gustos.py"}),
    ("code_engineer", {"action": "multi_edit", "edits": [{"file": "CORE\\gustos.py"}]}),
    ("code_copilot", {"action": "organize", "path": "."}),
    ("refactoring_engine", {"action": "bulk_rename", "old_name": "a", "new_name": "b"}),
    ("terminal_agent", {"command": f'del "{pg._BASE}\\main.py"'}),
], ids=lambda v: str(v)[:50])
def test_a_trusted_session_still_asks_for_the_unknown_and_her_code(gate, tool, params):  # noqa: F811
    result, asked = trusted(gate, tool, params)
    assert not result.allowed and len(asked) == 1


@pytest.mark.parametrize("tool,params", [
    ("delete", {"path": "x.txt"}),
    ("send_message", {"receiver": "Ana"}),
    ("terminal_agent", {"command": "npm run build"}),
    ("process_manager", {"action": "terminate", "pid": 1}),
    ("git_control", {"action": "commit", "message": "x"}),
    ("app_installer", {"action": "install", "app_name": "x"}),
    ("file_editor", {"action": "edit", "path": ("C:/otro/proyecto" if os.name == "nt" else "/srv/otro/proyecto") + "/core/x.py"}),
    ("file_editor", {"action": "edit", "path": str(pg._BASE / "data" / "nota.md")}),
], ids=lambda v: str(v)[:50])
def test_a_trusted_session_is_the_same_for_what_is_known(gate, tool, params):  # noqa: F811
    result, asked = trusted(gate, tool, params)
    assert result.allowed and result.reason == "trusted_session" and not asked


def test_a_check_that_breaks_is_not_covered_by_trust(gate, monkeypatch):  # noqa: F811
    from core import standing_permissions as sp

    def broken(*a, **k):
        raise RuntimeError("roto")

    monkeypatch.setattr(sp, "standing_decision", broken)
    result, asked = trusted(gate, "send_message", {"receiver": "Ana"})
    assert not result.allowed and len(asked) == 1


def test_a_tool_the_owner_marked_is_known(gate, tmp_path):  # noqa: F811
    (tmp_path / "tool_risk.json").write_text('{"a_new_tool": "ask"}', encoding="utf-8")
    assert trusted(gate, "a_new_tool", {})[0].allowed


def test_names_code_preserves_case_on_posix_with_mixed_separators(monkeypatch):
    from core import own_code

    posix_base = PurePosixPath("/home/runner/work/ERIS-NEW/ERIS-NEW")
    seen = []
    monkeypatch.setattr(own_code, "BASE", posix_base)
    monkeypatch.setattr(own_code.os, "name", "posix")
    monkeypatch.setattr(
        own_code,
        "is_code",
        lambda place, cwd=None: seen.append(str(place)) or str(place).startswith(posix_base.as_posix()),
    )

    assert own_code._names_code(r'del "/home/runner/work/ERIS-NEW/ERIS-NEW\main.py"', pg._BASE)
    assert own_code._names_code(r'Set-Content -Path "/home/runner/work/ERIS-NEW/ERIS-NEW\ui.py" -Value 1', pg._BASE)
    assert f"{posix_base.as_posix()}/main.py" in seen
    assert f"{posix_base.as_posix()}/ui.py" in seen
