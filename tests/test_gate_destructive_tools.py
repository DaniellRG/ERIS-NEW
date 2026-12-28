"""Actions that destroy something or start a program are never judged safe."""

import pytest

import core.permission_gate as pg


@pytest.fixture
def risk(monkeypatch):
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {})
    monkeypatch.setattr(pg, "_reload_rules", lambda: {})
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    monkeypatch.setattr(pg, "_lab_vm_network", lambda params: None)
    gate = pg.PermissionGate()
    return lambda tool, **params: gate.assess_risk(tool, params)[1]


@pytest.mark.parametrize("action", ["wipe_file", "wipe_folder", "wipe_free", "wipe_disk", "WIPE_DISK"])
def test_wiping_is_critical_even_with_confirm(risk, action):
    assert risk("disk_wiper", action=action, drive="D:", path="x", confirm=True) == "critical"


@pytest.mark.parametrize(
    "tool, params",
    [
        ("res_protect", {"action": "kill", "name": "x"}),
        ("system_monitor", {"action": "kill", "pid": 1}),
        ("security_scanner", {"action": "delete", "path": "x"}),
        ("security_scanner", {"action": "eliminar", "path": "x"}),
        ("security_scanner", {"action": "quarantine", "path": "x"}),
        ("app_installer", {"action": "run", "app_name": "x"}),
        ("mcp_tool", {"action": "connect_standard", "server": "x", "command": "y"}),
        ("backup_system", {"action": "delete", "name": "x"}),
        ("file_system", {"action": "delete", "path": "x"}),
        ("skill_system", {"action": "load_plugin", "name": "x"}),
    ],
)
def test_destroying_or_launching_needs_the_owner(risk, tool, params):
    assert risk(tool, **params) == "high"


@pytest.mark.parametrize(
    "tool, action",
    [("disk_wiper", "info"), ("res_protect", "check"), ("system_monitor", "cpu"), ("security_scanner", "status"),
     ("mcp_tool", "servers"), ("backup_system", "list"), ("file_system", "list"), ("skill_system", "search")],
)
def test_looking_stays_free(risk, tool, action):
    assert risk(tool, action=action) == "safe"
