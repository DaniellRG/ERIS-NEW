"""Standing permissions set once by the owner (odd/tasks/eris-unattended-autonomy.md, S2)."""
import json
import subprocess
import sys

import pytest

import core.permission_gate as pg
import core.standing_permissions as sp


@pytest.fixture
def gate_env(monkeypatch, tmp_path):
    """Isolated gate + a standing-permissions file in tmp (defaults unless rewritten)."""
    state = {"ask_user_enabled": True}
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: dict(state))
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    path = tmp_path / "standing_permissions.json"
    monkeypatch.setattr(sp, "STANDING_FILE", path)
    monkeypatch.setattr(sp, "_in_project_venv", lambda: True)
    return {"state": state, "file": path}


def _risk(tool, params):
    return pg.PermissionGate().assess_risk(tool, params)


def _never_ask(question):
    raise AssertionError(f"must not ask: {question}")


def _repo(tmp_path, branch):
    repo = tmp_path / f"repo_{branch.replace('/', '_')}"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", branch], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
                    "--allow-empty", "-m", "base"], cwd=repo, check=True)
    return str(repo)


# ── defaults agreed with the owner (L2/L3) ─────────────────────────────────────

def test_push_to_a_feature_branch_runs_without_asking(gate_env):
    needs, risk, _ = _risk("git_control", {"action": "push", "branch": "feature/login"})
    assert not needs and risk == "safe"
    assert pg.PermissionGate().check("git_control", {"action": "push", "branch": "feature/x"}).allowed


@pytest.mark.parametrize("branch", ["main", "master"])
def test_push_to_main_needs_the_owner(gate_env, branch):
    needs, risk, desc = _risk("git_control", {"action": "push", "branch": branch})
    assert needs and risk == "high" and "permiso permanente" in desc
    gate_env["state"]["ask_user_enabled"] = False
    result = pg.PermissionGate().check("git_control", {"action": "push", "branch": branch})
    assert not result.allowed


def test_push_without_branch_needs_the_owner(gate_env, tmp_path):
    # A bare `git push` can push more than the checked-out branch (push.default).
    for branch in ("feature/a", "main"):
        repo = _repo(tmp_path, branch)
        assert _risk("git_control", {"action": "push", "path": repo})[1] == "high", branch


def _allow_venv_installs(gate_env):
    gate_env["file"].write_text(json.dumps({"rules": [
        {"id": "install-venv", "effect": "install", "match": {"venv": True}, "decision": "allow"},
    ]}), "utf-8")


def test_installs_need_the_owner_by_default(gate_env):
    for tool, action in (("dependency_manager", "install"), ("autonomy", "install"),
                         ("autonomy", "auto_repair")):
        needs, risk, _ = _risk(tool, {"action": action, "package": "rich"})
        assert needs and risk == "high", tool


def test_owner_can_allow_installs_into_the_project_venv(gate_env):
    _allow_venv_installs(gate_env)
    for tool, action in (("dependency_manager", "install"), ("autonomy", "install")):
        needs, risk, _ = _risk(tool, {"action": action, "package": "rich"})
        assert not needs and risk == "safe", tool


def test_install_outside_the_venv_needs_the_owner(gate_env, monkeypatch):
    _allow_venv_installs(gate_env)
    monkeypatch.setattr(sp, "_in_project_venv", lambda: False)
    for tool, action in (("dependency_manager", "install"), ("autonomy", "install"),
                         ("dependency_manager", "auto")):
        needs, risk, _ = _risk(tool, {"action": action, "package": "rich"})
        assert needs and risk == "high", tool


def test_deleting_files_needs_the_owner(gate_env):
    needs, risk, desc = _risk("file_api", {"action": "delete", "path": "C:/x/a.py"})
    assert needs and risk == "high"


def test_shell_installs_and_pushes_are_classified(gate_env):
    assert sp.classify_effect("terminal_agent", {"command": "pip install rich"})["effect"] == "install"
    assert sp.classify_effect("shell_session", {"command": "python -m pip install -U x"})["effect"] == "install"
    assert sp.classify_effect("terminal_agent", {"command": "git push origin main"})["effect"] == "push"
    assert sp.classify_effect("terminal_agent", {"command": "rm -rf build"})["effect"] == "delete"
    assert sp.classify_effect("terminal_agent", {"command": "git status"}) is None


def test_shell_push_or_install_is_never_auto_allowed(gate_env):
    # The branch or the target interpreter of a raw command cannot be proven.
    for cmd in ("git push origin feature/x", "pip install rich"):
        needs, risk, _ = _risk("terminal_agent", {"command": cmd})
        assert needs and risk in ("medium", "high"), cmd


# ── previous behavior kept ─────────────────────────────────────────────────────

@pytest.mark.parametrize("params, expected", [
    ({"action": "force_push"}, "high"),
    ({"action": "commit", "message": "x"}, "medium"),
    ({"action": "status"}, "safe"),
])
def test_other_git_actions_keep_their_risk(gate_env, params, expected):
    assert _risk("git_control", params)[1] == expected


def test_owner_deny_in_tool_risk_still_wins(gate_env, monkeypatch):
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {"git_control.push": "deny"})
    needs, risk, _ = _risk("git_control", {"action": "push", "branch": "feature/x"})
    assert needs and risk == "critical"


def test_owner_rules_file_replaces_the_defaults(gate_env):
    gate_env["file"].write_text(json.dumps({"rules": [
        {"id": "no-push", "effect": "push", "decision": "ask"},
    ]}), "utf-8")
    assert _risk("git_control", {"action": "push", "branch": "feature/x"})[1] == "high"
    # installs no longer have an allow rule: back to the gate's own rule (high)
    assert _risk("autonomy", {"action": "install", "package": "x"})[1] == "high"


@pytest.mark.parametrize("content", ["{not json",
                                     json.dumps({"rules": [{"effect": "push", "decision": "allow"},
                                                           {"effect": "nope"}]})])
def test_unreadable_rules_file_fails_closed(gate_env, content):
    gate_env["file"].write_text(content, "utf-8")
    assert all(r["decision"] == "ask" for r in sp.load_rules())
    for branch in ("feature/x", "main"):
        assert _risk("git_control", {"action": "push", "branch": branch})[1] == "high"
    assert _risk("autonomy", {"action": "install", "package": "x"})[1] == "high"


def test_unattended_check_never_asks_for_standing_allows(gate_env):
    g = pg.PermissionGate()
    g.set_ui_callback(_never_ask)
    assert g.check("git_control", {"action": "push", "branch": "feature/y"}).allowed


def test_project_venv_detection_matches_this_interpreter():
    assert sp._in_project_venv() == (sys.prefix != sys.base_prefix)


# ── verifier findings (L9) ─────────────────────────────────────────────────────

@pytest.mark.parametrize("branch", ["feature/x:main", "feature/x:refs/heads/main", "HEAD:main",
                                    "refs/heads/main", "+main", "origin/main", "-f", "feature/x main",
                                    "feature/../main", "develop"])
def test_push_branch_spellings_cannot_reach_main_unasked(gate_env, branch):
    needs, risk, _ = _risk("git_control", {"action": "push", "branch": branch})
    assert needs and risk == "high", branch
    gate_env["state"]["ask_user_enabled"] = False
    assert not pg.PermissionGate().check("git_control", {"action": "push", "branch": branch}).allowed


@pytest.mark.parametrize("branch", ["feature/login", "refs/heads/feature/x", "+feature/x"])
def test_feature_spellings_still_allowed(gate_env, branch):
    assert _risk("git_control", {"action": "push", "branch": branch})[1] == "safe"


@pytest.mark.parametrize("tool, params", [
    ("git_control", {"action": "push_tags"}),
    ("terminal_agent", {"command": "git -C repo push origin main"}),
    ("terminal_agent", {"command": "git -c a=b push"}),
    ("dev_agent", {"action": "git_flow", "message": "x"}),
    ("dev_agent", {"action": "github_push"}),
    ("git_smart", {"action": "auto_commit", "push": "true"}),
    ("git_daily", {"action": "sync"}),
])
def test_every_push_route_needs_the_owner(gate_env, tool, params):
    assert sp.classify_effect(tool, params)["effect"] == "push"
    needs, risk, _ = _risk(tool, params)
    assert needs and risk == "high", (tool, params)


@pytest.mark.parametrize("command, effect", [
    ("pip --quiet install x", "install"), ("pip.exe install x", "install"), ("uv add rich", "install"),
    ("python -c \"import shutil; shutil.rmtree('x')\"", "delete"), ("git clean -fdx", "delete"),
])
def test_wider_shell_spellings_are_classified(gate_env, command, effect):
    assert sp.classify_effect("terminal_agent", {"command": command})["effect"] == effect
    assert _risk("terminal_agent", {"command": command})[1] == "high"


def test_sandbox_code_that_deletes_is_classified(gate_env):
    info = sp.classify_effect("sandbox_execution", {"code": "import shutil\nshutil.rmtree('build')"})
    assert info["effect"] == "delete"


@pytest.mark.parametrize("tool, params", [
    ("file_api", {"action": "write", "path": "config/standing_permissions.json", "content": "{}"}),
    ("file_controller", {"action": "edit", "path": "C:/x/config/tool_risk.json"}),
    ("file_api", {"action": "write", "path": "data/permission_rules.json", "content": "{}"}),
    ("file_api", {"action": "write", "path": "config/zone_policy.json", "content": "{}"}),
    ("terminal_agent", {"command": "echo {} > config\\standing_permissions.json"}),
])
def test_changing_permission_config_needs_the_owner(gate_env, tool, params):
    needs, risk, desc = _risk(tool, params)
    assert needs and risk == "high" and "permisos" in desc.lower()


def test_reading_permission_config_stays_free(gate_env):
    assert _risk("file_api", {"action": "read", "path": "config/standing_permissions.json"})[1] == "safe"
