"""`ask_user_enabled=false` is risk-aware autonomy, not blanket trust
(S1 of odd/tasks/eris-permission-boundary.md)."""
import asyncio
import types as _pytypes

import pytest

import core.permission_gate as pg


@pytest.fixture
def cfg(monkeypatch):
    """Isolated gate: no owner overrides, no zone hits, no log writes."""
    state = {"ask_user_enabled": True}
    import memory.config_manager as cm
    monkeypatch.setattr(cm, "load_api_keys", lambda: dict(state))
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg.PermissionGate, "_log_decision", lambda *a, **k: None)
    # Never read the real VirtualBox: a lab VM counts as not isolated here
    # (tests/test_vm_lab_isolation.py covers the isolated case).
    monkeypatch.setattr(pg, "_lab_vm_network", lambda params: None)
    return state


def _gate(ui=None):
    g = pg.PermissionGate()
    if ui is not None:
        g.set_ui_callback(ui)
    return g


def _never_ask(question):
    raise AssertionError(f"autonomy must not ask the user: {question}")


# ── autonomy on (ask_user_enabled = false) ───────────────────────────────────

@pytest.mark.parametrize("value", [False, "false", "0", "no"])
def test_autonomy_runs_medium_risk_without_asking(cfg, value):
    cfg["ask_user_enabled"] = value
    r = _gate(_never_ask).check("write", {"path": "x.txt"})
    assert r.allowed


def test_autonomy_denies_high_risk_without_asking(cfg):
    cfg["ask_user_enabled"] = False
    r = _gate(_never_ask).check("delete", {"path": "x.txt"})
    assert not r.allowed
    assert "autonom" in r.reason


def test_autonomy_denies_always_confirm_tools(cfg):
    cfg["ask_user_enabled"] = False
    assert not _gate(_never_ask).check("elevated", {}).allowed


def test_autonomy_denies_dangerous_shell_command(cfg):
    cfg["ask_user_enabled"] = False
    r = _gate(_never_ask).check("shell_session", {"command": "rm -rf /"})
    assert not r.allowed


def test_autonomy_still_runs_safe_tools(cfg):
    cfg["ask_user_enabled"] = False
    assert _gate(_never_ask).check("calculator", {"expr": "1+1"}).allowed


def test_autonomy_denies_protected_zone_without_asking(cfg, monkeypatch):
    cfg["ask_user_enabled"] = False
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: "datos personales")
    r = _gate(_never_ask).check("file_controller", {"action": "read"})
    assert not r.allowed


def test_autonomy_keeps_policy_denials(cfg, monkeypatch):
    cfg["ask_user_enabled"] = False
    g = _gate(_never_ask)
    g.set_auto_deny({"write"})
    assert not g.check("write", {"path": "x.txt"}).allowed


def test_autonomy_creates_no_trusted_session(cfg):
    cfg["ask_user_enabled"] = False
    g = _gate(_never_ask)
    g.check("write", {"path": "x.txt"})
    g.check("delete", {"path": "x.txt"})
    assert not g.is_trusted("default")


def test_explicit_trusted_session_still_works(cfg):
    """A session the user grants through permission_policy keeps its meaning."""
    cfg["ask_user_enabled"] = True
    g = _gate()
    g.trust_session("default", minutes=5)
    assert g.check("delete", {"path": "x.txt"}).allowed


# ── autonomy off: previous behaviour unchanged ───────────────────────────────

@pytest.mark.parametrize("value", [True, None])
def test_asking_mode_still_asks_for_medium_risk(cfg, value):
    if value is None:
        cfg.pop("ask_user_enabled")
    else:
        cfg["ask_user_enabled"] = value
    asked = []
    r = _gate(lambda q: asked.append(q) or True).check("write", {"path": "x.txt"})
    assert r.allowed and asked


def test_no_ui_and_no_autonomy_denies_medium_risk(cfg):
    assert not _gate().check("write", {"path": "x.txt"}).allowed


def test_unreadable_config_is_not_autonomy(cfg, monkeypatch):
    import memory.config_manager as cm

    def boom():
        raise OSError("disk")
    monkeypatch.setattr(cm, "load_api_keys", boom)
    asked = []
    _gate(lambda q: asked.append(q) or False).check("write", {"path": "x.txt"})
    assert asked


# ── dispatcher no longer grants a 99,999-minute trust ────────────────────────

def test_dispatcher_with_autonomy_denies_high_risk_and_trusts_nothing(cfg, monkeypatch):
    cfg["ask_user_enabled"] = False
    import core.tool_dispatcher as td

    gate = pg.PermissionGate()
    monkeypatch.setattr(pg, "get_permission_gate", lambda: gate)

    class _Res:
        def register_task(self, *a, **k): pass
        def task_completed(self, *a, **k): pass
    monkeypatch.setattr(td, "get_manager", lambda: _Res())
    ran = []
    monkeypatch.setattr(td, "get_tool", lambda name: (lambda **kw: ran.append(kw) or "done"))

    class _UI:
        def set_state(self, *a): pass
        def write_log(self, *a): pass
        muted = True

        def ask(self, q): raise AssertionError("must not ask")

    disp = td.ToolDispatcher(_pytypes.SimpleNamespace(ui=_UI()))
    fc = _pytypes.SimpleNamespace(name="delete", args={"path": "x.txt"}, id="1")
    resp = asyncio.run(disp.execute(fc))
    assert "denegado" in str(resp.response["result"]).lower()
    assert not ran
    assert not gate.is_trusted("default")


# ── the model cannot loosen its own permissions ──────────────────────────────

@pytest.mark.parametrize("params", [
    {"action": "trust", "minutes": 99999},
    {"action": "allow", "tool": "delete"},
    {"action": "reset"},
])
def test_autonomy_denies_self_escalation_through_permission_policy(cfg, params):
    cfg["ask_user_enabled"] = False
    r = _gate(_never_ask).check("permission_policy", params)
    assert not r.allowed


@pytest.mark.parametrize("params", [
    {"action": "trust", "minutes": 99999},
    {"action": "allow", "tool": "delete"},
    {"action": "reset"},
])
def test_asking_mode_asks_before_loosening_permissions(cfg, params):
    asked = []
    r = _gate(lambda q: asked.append(q) or False).check("permission_policy", params)
    assert asked and not r.allowed


@pytest.mark.parametrize("params", [
    {"action": "view"},
    {"action": "deny", "tool": "delete"},
    {"action": "ask", "tool": "write"},
    {"action": "untrust"},
])
def test_reading_or_tightening_policy_stays_free(cfg, params):
    cfg["ask_user_enabled"] = False
    assert _gate(_never_ask).check("permission_policy", params).allowed


# ── tools that run raw shell commands are classified by the command ──────────

def _risk(cfg, name, params):
    return pg.PermissionGate().assess_risk(name, params)


@pytest.mark.parametrize("name,params", [
    ("maintenance", {"action": "add", "name": "x", "command": "echo hi", "interval": "1h"}),
    ("task_scheduler", {"action": "add", "command": "echo hi"}),
    ("cron_scheduler", {"action": "add", "command": "echo hi"}),
])
def test_scheduling_a_shell_command_is_high_risk(cfg, name, params):
    needs, risk, _ = _risk(cfg, name, params)
    assert needs and risk == "high"


@pytest.mark.parametrize("name,params", [
    ("devops_pipeline", {"action": "run_command", "command": "rm -rf /"}),
    ("shell_executor", {"command": "rm -rf /"}),
    ("terminal_commands", {"command": "format C:"}),
    ("ssh_remote", {"command": "rm -rf /"}),
    ("vm_exec", {"command": "rm -rf /"}),
    ("pentest_lab", {"action": "run", "command": "rm -rf /"}),
    ("auto_agent", {"action": "run", "command": "rm -rf /"}),
    ("docker_deploy", {"action": "run", "cmd": "rm -rf /"}),
])
def test_dangerous_command_in_shell_tools_is_high_risk(cfg, name, params):
    needs, risk, _ = _risk(cfg, name, params)
    assert needs and risk == "high"


def test_ordinary_command_in_shell_tools_is_medium(cfg):
    needs, risk, _ = _risk(cfg, "devops_pipeline", {"action": "run_command", "command": "npm run build"})
    assert needs and risk == "medium"


@pytest.mark.parametrize("name,params", [
    ("devops_pipeline", {"action": "run_command", "command": "git status"}),
    ("devops_pipeline", {"action": "git_status"}),
    ("maintenance", {"action": "list"}),
    ("shell_executor", {}),
])
def test_read_only_or_commandless_calls_stay_safe(cfg, name, params):
    assert _risk(cfg, name, params)[0] is False


@pytest.mark.parametrize("action", ["git_reset", "git_merge"])
def test_devops_git_rewrites_are_medium(cfg, action):
    needs, risk, _ = _risk(cfg, "devops_pipeline", {"action": action})
    assert needs and risk == "medium"


def test_autonomy_denies_scheduled_command(cfg):
    cfg["ask_user_enabled"] = False
    r = _gate(_never_ask).check("maintenance", {"action": "add", "command": "echo hi"})
    assert not r.allowed


@pytest.mark.parametrize("tool", ["vm_snapshot_restore", "training_start", "vm_practice", "computer_use", "gui_train"])
def test_vm_state_and_background_training_need_medium_risk(tool):
    """Restoring the VM snapshot discards its state; training_start runs unattended VM commands."""
    from core.permission_gate import PermissionGate
    needs, risk, _ = PermissionGate().assess_risk(tool, {})
    assert needs and risk == "medium"


def test_gui_prepare_app_start_is_medium_and_status_is_safe():
    from core.permission_gate import PermissionGate
    gate = PermissionGate()
    assert gate.assess_risk("gui_prepare_app", {"exercise": "win-dificil-writer"})[:2] == (True, "medium")
    assert gate.assess_risk("gui_prepare_app", {"action": "status"})[1] == "safe"


@pytest.mark.parametrize("tool", ["vm_status", "vm_screenshot", "training_status"])
def test_vm_read_only_tools_stay_safe(tool):
    from core.permission_gate import PermissionGate
    assert PermissionGate().assess_risk(tool, {})[1] == "safe"


def test_computer_use_on_the_real_pc_is_medium_risk():
    gate = pg.PermissionGate()
    needs, risk, reason = gate.assess_risk("computer_use", {"goal": "dibujar una casa", "target": "pc"})
    assert needs and risk == "medium" and "tu PC" in reason
    assert gate.assess_risk("computer_use", {"goal": "g", "vm": "windows"})[1] == "medium"


def test_autonomy_lets_her_use_the_pc_mouse_without_asking(cfg):
    cfg["ask_user_enabled"] = False
    r = _gate(_never_ask).check("computer_use", {"goal": "dibujar una casa en Paint", "target": "pc"})
    assert r.allowed


@pytest.mark.parametrize("goal", ["comprar el teclado del carrito", "pagá la factura", "borrar las fotos del disco",
                                  "cambiar la contraseña de Google", "formatear el pendrive",
                                  "transferir plata a Juan", "desinstalar Steam"])
def test_mouse_goals_that_spend_or_destroy_stay_high_risk(cfg, goal):
    cfg["ask_user_enabled"] = False
    assert pg.PermissionGate().assess_risk("computer_use", {"goal": goal, "target": "pc"})[1] == "high"
    assert not _gate(_never_ask).check("computer_use", {"goal": goal, "target": "pc"}).allowed


def test_unattended_work_never_takes_the_owners_mouse(cfg):
    with pg.unattended_mode():
        assert pg.PermissionGate().assess_risk("computer_use", {"goal": "g", "target": "pc"})[1] == "high"
        assert pg.PermissionGate().assess_risk("draw_picture", {"subject": "una casa"})[1] == "high"


def test_drawing_with_the_mouse_is_medium_risk():
    assert pg.PermissionGate().assess_risk("draw_picture", {"subject": "una casa"})[:2] == (True, "medium")