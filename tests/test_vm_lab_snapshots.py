"""Named lab snapshots: ERIS can restore a prepared copy (eris_lab_<app>) and
save one, but never touches the owner's own snapshots (baseline_limpio,
antes_de_eris_*) (odd/tasks/eris-gui-training.md C7)."""
from __future__ import annotations

import subprocess

import pytest

import actions.vm_lab as vm


class FakeVBox:
    def __init__(self, snapshots=("eris_lab_limpio",)):
        self.calls = []
        self.state = "poweroff"
        self.snapshots = list(snapshots)

    def __call__(self, *args, timeout=60):
        self.calls.append(list(args))
        out, rc, err = "", 0, ""
        if args[0] == "showvminfo":
            out = f'VMState="{self.state}"\nnic1="nat"\nintnet1=""\n'
        elif args[0] == "startvm":
            self.state = "running"
        elif args[0] == "snapshot":
            sub = args[2]
            if sub == "list":
                out = "\n".join(f'SnapshotName{"" if i == 0 else f"-{i}"}="{n}"'
                                for i, n in enumerate(self.snapshots)) or "This machine does not have any snapshots"
            elif sub == "take":
                self.snapshots.append(args[3])
            elif sub == "delete":
                if args[3] in self.snapshots:
                    self.snapshots.remove(args[3])
            # restore is a no-op that succeeds
        return subprocess.CompletedProcess(list(args), rc, out, err)


@pytest.fixture
def box(monkeypatch):
    fake = FakeVBox()
    monkeypatch.setattr(vm, "_vbox", fake)
    monkeypatch.setattr(vm, "_guest_ready", lambda target, timeout=240: True)
    monkeypatch.setattr(vm, "_desktop_ready", lambda target: True)
    monkeypatch.setattr(vm, "_host_firewall_ok", lambda: True)
    monkeypatch.setattr(vm, "_protect", lambda target, mode: "")
    monkeypatch.setattr(vm, "_empty_missing_media", lambda target: None)
    monkeypatch.setattr(vm.time, "sleep", lambda s: None)
    return fake


def _restore_call(box):
    return next(c for c in box.calls if c[0] == "snapshot" and c[2] == "restore")


# ── restore a named prepared copy ────────────────────────────────────────────

def test_restore_defaults_to_the_clean_base(box):
    out = vm.vm_snapshot_restore({"vm": "windows"})
    assert out["ok"] is True
    assert _restore_call(box)[3] == "eris_lab_limpio"


def test_restore_accepts_a_prepared_copy(box):
    out = vm.vm_snapshot_restore({"vm": "windows", "snapshot": "eris_lab_libreoffice"})
    assert out["ok"] is True
    assert _restore_call(box)[3] == "eris_lab_libreoffice"


@pytest.mark.parametrize("name", ["baseline_limpio", "antes_de_eris_2026-12-14", "Snapshot 1"])
def test_restore_refuses_the_owners_own_snapshots(box, name):
    out = vm.vm_snapshot_restore({"vm": "windows", "snapshot": name})
    assert out["ok"] is False
    assert box.calls == []  # nothing touched


# ── save a reusable prepared copy ────────────────────────────────────────────

def test_take_saves_a_lab_snapshot_after_powering_off(box):
    err = vm.snapshot_take(vm._VMS["windows"], "eris_lab_libreoffice")
    assert err == ""
    assert "eris_lab_libreoffice" in box.snapshots
    take = next(c for c in box.calls if c[0] == "snapshot" and c[2] == "take")
    assert take[3] == "eris_lab_libreoffice"


def test_take_replaces_a_previous_copy_of_the_same_name(box):
    box.snapshots.append("eris_lab_libreoffice")
    err = vm.snapshot_take(vm._VMS["windows"], "eris_lab_libreoffice")
    assert err == ""
    assert box.snapshots.count("eris_lab_libreoffice") == 1
    assert any(c[0] == "snapshot" and c[2] == "delete" for c in box.calls)


@pytest.mark.parametrize("name", ["eris_lab_limpio", "baseline_limpio", "antes_de_eris_x", "mia"])
def test_take_refuses_protected_or_non_lab_names(box, name):
    err = vm.snapshot_take(vm._VMS["windows"], name)
    assert err != ""
    assert not any(c[0] == "snapshot" and c[2] == "take" for c in box.calls)


def test_is_lab_snapshot_guard():
    assert vm._is_lab_snapshot("eris_lab_limpio")
    assert vm._is_lab_snapshot("eris_lab_blender")
    assert not vm._is_lab_snapshot("baseline_limpio")
    assert not vm._is_lab_snapshot("antes_de_eris_2026-12-14")
    assert not vm._is_lab_snapshot("")
