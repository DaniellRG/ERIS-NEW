"""vm_lab drives the owner's VirtualBox VMs: choose the VM, its credentials, Linux guests."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.vm_lab as vm  # noqa: E402


class FakeVBox:
    """Records VBoxManage calls and answers from a small VM model."""

    def __init__(self, state="poweroff", storage=None):
        self.calls = []
        self.state = state
        self.storage = storage or {}

    def __call__(self, *args, timeout=60):
        self.calls.append(list(args))
        out, rc = "", 0
        if args[0] == "showvminfo":
            lines = [f'VMState="{self.state}"']
            lines += [f'"{k}"="{v}"' for k, v in self.storage.items()]
            out = "\n".join(lines)
        elif args[0] == "startvm":
            self.state = "running"
        elif args[0] == "controlvm" and args[2] in ("poweroff", "acpipowerbutton"):
            self.state = "poweroff"
        elif args[0] == "guestcontrol":
            out = "ok-out"
        return subprocess.CompletedProcess(list(args), rc, out, "")


@pytest.fixture
def fake(monkeypatch, tmp_path):
    box = FakeVBox()
    monkeypatch.setattr(vm, "_vbox", box)
    cfg = tmp_path / "api_keys.json"
    cfg.write_text(json.dumps({"vm_lab_credentials": {
        "WINDOWS 11": {"user": "eris", "password": "win-secret"},
        "kalilinux12": {"user": "kali", "password": "kali-secret"},
    }}), encoding="utf-8")
    monkeypatch.setattr(vm, "_CONFIG_PATH", cfg)
    monkeypatch.setattr(vm.time, "sleep", lambda s: None)
    monkeypatch.setattr(vm, "_host_firewall_ok", lambda: True)  # never ask the real firewall
    monkeypatch.setattr(vm, "_protect", lambda target, mode: "")  # covered by test_vm_lab_isolation.py
    return box


def test_exec_runs_in_windows_by_default_with_saved_credentials(fake):
    out = vm.vm_exec({"cmd": "whoami"})
    call = fake.calls[-1]
    assert out["ok"] is True and out["stdout"] == "ok-out"
    assert call[:2] == ["guestcontrol", "WINDOWS 11"]
    assert call[call.index("--username") + 1] == "eris"
    assert call[call.index("--password") + 1] == "win-secret"
    assert call[call.index("--exe") + 1].lower().endswith("cmd.exe")
    assert call[-2:] == ["/c", "whoami"]


def test_exec_runs_in_kali_through_the_shell(fake):
    vm.vm_exec({"vm": "kali", "command": "uname -a"})
    call = fake.calls[-1]
    assert call[:2] == ["guestcontrol", "kalilinux12"]
    assert call[call.index("--username") + 1] == "kali"
    assert call[call.index("--exe") + 1] == "/bin/sh"
    assert call[-2:] == ["-c", "uname -a"]


def test_an_unknown_vm_is_refused_with_the_known_ones(fake):
    out = vm.vm_exec({"vm": "macos", "cmd": "ls"})
    assert out["ok"] is False and fake.calls == []
    assert "windows" in out["stderr"] and "kali" in out["stderr"]


def test_restore_uses_the_lab_snapshot_and_empties_missing_media(fake, monkeypatch):
    fake.storage = {"SATA-0-0": "C:\\vms\\disk.vdi", "SATA-1-0": "C:\\gone\\install.iso"}
    monkeypatch.setattr(vm.os.path, "exists", lambda p: not str(p).endswith(".iso"))
    monkeypatch.setattr(vm, "_guest_ready", lambda target, timeout=240: True)
    out = vm.vm_snapshot_restore({})
    assert out["ok"] is True
    assert ["snapshot", "WINDOWS 11", "restore", "eris_lab_limpio"] in fake.calls
    assert ["storageattach", "WINDOWS 11", "--storagectl", "SATA", "--port", "1", "--device", "0",
            "--type", "dvddrive", "--medium", "emptydrive"] in fake.calls
    restore_at = fake.calls.index(["snapshot", "WINDOWS 11", "restore", "eris_lab_limpio"])
    start_at = next(i for i, c in enumerate(fake.calls) if c[0] == "startvm")
    assert restore_at < start_at


def test_power_off_turns_the_vm_off(fake):
    fake.state = "running"
    out = vm.vm_power_off({"vm": "windows"})
    assert out["ok"] is True
    assert any(c[:3] == ["controlvm", "WINDOWS 11", "acpipowerbutton"] for c in fake.calls)


def test_power_off_asks_linux_from_inside_when_the_button_is_ignored(fake, monkeypatch):
    # Kali's login screen ignores the ACPI button.
    fake.state = "running"
    real = fake.__call__

    def stubborn(*args, timeout=60):
        if args[0] == "controlvm" and args[2] == "acpipowerbutton":
            fake.calls.append(list(args))
            return subprocess.CompletedProcess(list(args), 0, "", "")
        if args[0] == "guestcontrol" and "systemctl poweroff" in args[-1]:
            fake.state = "poweroff"
        return real(*args, timeout=timeout)

    monkeypatch.setattr(vm, "_vbox", stubborn)
    monkeypatch.setattr(vm, "_OFF_WAIT", 0)
    out = vm.vm_power_off({"vm": "kali"})
    assert out["ok"] is True
    assert any(c[0] == "guestcontrol" and c[-1] == "sudo -n systemctl poweroff" for c in fake.calls)


def test_status_names_the_vm_and_its_snapshot(fake):
    fake.state = "running"
    assert vm.vm_status({"vm": "kali"}) == {
        "vm": "kalilinux12", "state": "running", "vrde_port": vm._VRDE_PORT, "snapshot": "eris_lab_limpio"}


def test_process_running_in_kali_uses_pgrep(fake):
    vm.vm_process_running({"vm": "kali", "process_name": "sshd"})
    assert fake.calls[-1][-2:] == ["-c", "pgrep -x sshd"]


def test_windows_guest_output_in_its_console_code_page_is_read(monkeypatch):
    # A Spanish Windows guest prints cp850 bytes ("Versión", "Configuración").
    raw = "Microsoft Windows [Versión 10.0.26200]\n".encode("cp850")
    monkeypatch.setattr(vm.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, raw, b""))
    r = vm._vbox("guestcontrol", "WINDOWS 11", "run")
    assert r.stdout == "Microsoft Windows [Versión 10.0.26200]\n"


def test_utf8_output_from_linux_guests_stays_intact(monkeypatch):
    raw = "contraseña lista ✓\n".encode("utf-8")
    monkeypatch.setattr(vm.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, raw, b""))
    assert vm._vbox("guestcontrol", "kalilinux12", "run").stdout == "contraseña lista ✓\n"


def test_a_windows_command_with_quotes_runs_from_a_batch_file(fake, monkeypatch):
    # VBoxManage escapes inner quotes as \" which cmd.exe does not understand.
    copied = {}

    def capture(*args, timeout=60):
        if args[0] == "guestcontrol" and args[2] == "copyto":
            copied["text"] = Path(args[-1]).read_text(encoding="cp850")
            copied["dir"] = [a for a in args if a.startswith("--target-directory=")][0]
        return FakeVBox.__call__(fake, *args, timeout=timeout)

    monkeypatch.setattr(vm, "_vbox", capture)
    vm.vm_exec({"cmd": 'tasklist /FI "IMAGENAME eq explorer.exe"'})
    run, cleanup = fake.calls[-2], fake.calls[-1]
    assert '"IMAGENAME eq explorer.exe"' in copied["text"]
    assert copied["dir"] == "--target-directory=C:\\Users\\Public\\"
    assert run[-2] == "/c" and run[-1].startswith("C:\\Users\\Public\\eris_cmd_") and run[-1].endswith(".cmd")
    # removed from outside even when the command exits the batch early
    assert cleanup[-2:] == ["/c", f"del {run[-1]}"]


def test_the_guest_exit_code_is_reported_not_vboxmanage_offset(fake, monkeypatch):
    monkeypatch.setattr(vm, "_vbox", lambda *a, timeout=60: subprocess.CompletedProcess(a, 35, "", ""))
    out = vm.vm_exec({"cmd": "exit /b 3"})
    assert out["ok"] is False and out["exit_code"] == 3


def test_a_windows_command_without_quotes_runs_directly(fake):
    vm.vm_exec({"cmd": "dir C:\\"})
    assert not any(c[2] == "copyto" for c in fake.calls if c[0] == "guestcontrol")
    assert fake.calls[-1][-2:] == ["/c", "dir C:\\"]
