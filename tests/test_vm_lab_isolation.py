"""Lab VMs run on an isolated network, where ERIS may run anything; the gate
also sees through disguised shell commands (odd/tasks/eris-vm-lab.md S4-S5)."""
from __future__ import annotations

import subprocess

import pytest

import actions.vm_lab as vm
import core.permission_gate as pg

_REAL_ZONE = pg._zona_desc  # reads config/zone_policy.json, writes nothing


# ── VM side: restore isolates the network, lab_isolated() reads it back ──────

class FakeVBox:
    def __init__(self, nic1="nat", intnet1="", fail_modify=False, extra=""):
        self.calls = []
        self.state = "poweroff"
        self.nic1, self.intnet1 = nic1, intnet1
        self.fail_modify = fail_modify
        self.extra = extra

    def __call__(self, *args, timeout=60):
        self.calls.append(list(args))
        out, rc, err = "", 0, ""
        if args[0] == "showvminfo":
            out = "\n".join([
                f'VMState="{self.state}"', f'nic1="{self.nic1}"', f'intnet1="{self.intnet1}"',
                'nic2="none"', 'clipboard="disabled"', 'draganddrop="disabled"', self.extra,
            ])
        elif args[0] == "modifyvm":
            if self.fail_modify:
                rc, err = 1, "VBoxManage: error: locked"
            else:
                a = list(args)
                self.nic1 = a[a.index("--nic1") + 1]
                self.intnet1 = a[a.index("--intnet1") + 1]
        elif args[0] == "startvm":
            self.state = "running"
        return subprocess.CompletedProcess(list(args), rc, out, err)


@pytest.fixture
def box(monkeypatch):
    fake = FakeVBox()
    monkeypatch.setattr(vm, "_vbox", fake)
    monkeypatch.setattr(vm, "_guest_ready", lambda target, timeout=240: True)
    monkeypatch.setattr(vm.time, "sleep", lambda s: None)
    return fake


def test_restore_moves_the_vm_to_the_lab_network_before_starting(box):
    out = vm.vm_snapshot_restore({"vm": "kali"})
    assert out["ok"] is True
    modify = next(c for c in box.calls if c[0] == "modifyvm")
    assert modify[1] == "kalilinux12"
    assert modify[modify.index("--nic1") + 1] == "intnet"
    assert modify[modify.index("--intnet1") + 1] == vm.LAB_NETWORK
    assert modify[modify.index("--clipboard-mode") + 1] == "disabled"
    assert modify[modify.index("--drag-and-drop") + 1] == "disabled"
    assert box.calls.index(modify) < next(i for i, c in enumerate(box.calls) if c[0] == "startvm")
    assert vm.lab_isolated("kali") is True


def test_restore_never_starts_a_vm_it_could_not_isolate(box):
    box.fail_modify = True
    out = vm.vm_snapshot_restore({"vm": "windows"})
    assert out["ok"] is False and "red" in out["msg"].lower()
    assert not any(c[0] == "startvm" for c in box.calls)


@pytest.mark.parametrize("nic1, intnet1, extra", [
    ("nat", "", ""),
    ("bridged", "", ""),
    ("intnet", "otra_red", ""),
    ("intnet", "eris_lab", 'nic2="nat"'),
    ("intnet", "eris_lab", 'SharedFolderNameMachineMapping1="docs"'),
    ("intnet", "eris_lab", 'clipboard="bidirectional"'),
])
def test_a_vm_that_can_reach_the_host_or_the_home_network_is_not_isolated(box, nic1, intnet1, extra):
    box.nic1, box.intnet1, box.extra = nic1, intnet1, extra
    assert vm.lab_isolated("windows") is False


def test_lab_isolated_fails_closed(monkeypatch):
    def boom(*a, **k):
        raise FileNotFoundError("VBoxManage")
    monkeypatch.setattr(vm, "_vbox", boom)
    assert vm.lab_isolated("windows") is False
    assert vm.lab_isolated("macos") is False


# ── Gate side ────────────────────────────────────────────────────────────────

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


@pytest.mark.parametrize("cmd", [
    "sudo useradd -m labtest", "rm -rf /tmp/x", "apt install -y nmap",
    "del C:\\Windows\\Temp\\x", "shutdown /r /t 0", "net user eris2 x /add",
])
def test_anything_runs_inside_an_isolated_lab_vm_without_asking(cfg, monkeypatch, cmd):
    monkeypatch.setattr(vm, "lab_isolated", lambda name: True)
    assert _gate().check("vm_exec", {"vm": "kali", "cmd": cmd}).allowed


def test_a_lab_vm_on_the_home_network_keeps_the_host_rules(cfg, monkeypatch):
    monkeypatch.setattr(vm, "lab_isolated", lambda name: False)
    monkeypatch.setattr(pg, "_zona_desc", _REAL_ZONE)
    assert not _gate().check("vm_exec", {"vm": "kali", "cmd": "sudo useradd x"}).allowed
    assert _gate().check("vm_exec", {"vm": "kali", "cmd": "whoami"}).allowed


def test_the_owner_can_still_forbid_vm_exec(cfg, monkeypatch):
    monkeypatch.setattr(vm, "lab_isolated", lambda name: True)
    monkeypatch.setattr(pg, "_reload_tool_risk", lambda: {"vm_exec": "deny"})
    assert not _gate().check("vm_exec", {"vm": "kali", "cmd": "whoami"}).allowed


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


def test_a_disguised_command_in_a_lab_vm_on_the_home_network_is_refused(cfg, monkeypatch):
    monkeypatch.setattr(pg, "_zona_desc", _REAL_ZONE)
    monkeypatch.setattr(vm, "lab_isolated", lambda name: False)
    assert not _gate().check("vm_exec", {"vm": "kali", "cmd": "s\\udo useradd x"}).allowed


@pytest.mark.parametrize("cmd", ["ls -la", "echo hola", "dir C:\\Users\\danie", "git status"])
def test_plain_host_commands_keep_their_previous_verdict(cfg, monkeypatch, cmd):
    monkeypatch.setattr(pg, "_zona_desc", lambda name, params: None)
    assert _gate().assess_risk("shell_session", {"command": cmd})[1] != "high"
