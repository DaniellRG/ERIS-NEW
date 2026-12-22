"""Background app preparation: install once, keep the VM as eris_lab_<app>,
tell ERIS when it ends (odd/tasks/eris-gui-training.md C7)."""
from __future__ import annotations

import threading

import pytest

import core.gui_prepare as gp


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setattr(gp, "_STATE_PATH", tmp_path / "gui_prepared.json")
    monkeypatch.setattr(gp, "_JOBS", {})
    return tmp_path / "gui_prepared.json"


class Runner:
    def __init__(self, installed=(False, True), restore_ok=True):
        self.calls = []
        self.installed = list(installed)
        self.restore_ok = restore_ok

    def __call__(self, name, params, player=None):
        self.calls.append((name, dict(params)))
        if name == "vm_snapshot_restore":
            return {"ok": self.restore_ok, "msg": "restored" if self.restore_ok else "boom"}
        if params.get("cmd") == "CHECK":
            ok = self.installed.pop(0) if self.installed else True
            return {"exit_code": 0 if ok else 1}
        return {"exit_code": 0}


def _taker(log, err=""):
    def take(vm, name):
        log.append((vm, name))
        return err
    return take


def test_prepare_installs_checks_and_saves_the_copy():
    runner, taken = Runner(), []
    out = gp.prepare("windows", "LibreOffice", "INSTALL", "CHECK", runner=runner, taker=_taker(taken))
    assert out["ok"] is True and out["snapshot"] == "eris_lab_libreoffice"
    assert runner.calls[0] == ("vm_snapshot_restore", {"vm": "windows", "network": "internet"})
    assert ("vm_exec", {"vm": "windows", "cmd": "INSTALL", "timeout": gp._INSTALL_TIMEOUT}) in runner.calls
    assert taken == [("windows", "eris_lab_libreoffice")]
    assert gp.ready_snapshot("windows", "LibreOffice") == "eris_lab_libreoffice"


def test_prepare_skips_the_install_when_the_app_is_already_there():
    runner, taken = Runner(installed=(True,)), []
    out = gp.prepare("kali", "Blender", "INSTALL", "CHECK", runner=runner, taker=_taker(taken))
    assert out["ok"] is True
    assert not any(p.get("cmd") == "INSTALL" for _, p in runner.calls)
    assert taken == [("kali", "eris_lab_blender")]


def test_a_failed_install_is_recorded_and_nothing_is_saved():
    runner, taken = Runner(installed=(False, False)), []
    out = gp.prepare("windows", "LibreOffice", "INSTALL", "CHECK", runner=runner, taker=_taker(taken))
    assert out["ok"] is False
    assert taken == []
    assert gp.ready_snapshot("windows", "LibreOffice") is None
    assert gp.status()[0]["status"] == "failed"


def test_a_failed_restore_stops_before_installing():
    runner, taken = Runner(restore_ok=False), []
    out = gp.prepare("windows", "LibreOffice", "INSTALL", "CHECK", runner=runner, taker=_taker(taken))
    assert out["ok"] is False and "boom" in out["msg"]
    assert len(runner.calls) == 1 and taken == []


def test_a_failed_snapshot_is_a_failure():
    out = gp.prepare("windows", "LibreOffice", "INSTALL", "CHECK", runner=Runner(),
                     taker=_taker([], err="locked"))
    assert out["ok"] is False and gp.status()[0]["error"] == "locked"


def test_start_returns_at_once_and_tells_eris_when_done():
    gate = threading.Event()

    def slow_runner(name, params, player=None):
        gate.wait(5)
        return Runner(installed=(True,))(name, params) if name != "vm_exec" else {"exit_code": 0}

    msg = gp.start("windows", "LibreOffice", "INSTALL", "CHECK", runner=slow_runner, taker=_taker([]))
    assert "segundo plano" in msg
    assert gp.busy("windows") is True
    assert "ya se está preparando" in gp.start("windows", "Blender", "I", "C", runner=slow_runner)
    assert gp.pending_hint() == ""  # not finished yet
    gate.set()
    gp._JOBS[("windows", "LibreOffice")].join(5)
    assert gp.busy("windows") is False
    hint = gp.pending_hint()
    assert "LibreOffice en windows: lista" in hint
    rows = gp.status()
    assert rows[0]["status"] == "ready"
    assert gp.pending_hint() == ""  # reading the status clears the notice


def test_a_preparing_entry_without_a_live_job_reads_as_interrupted():
    gp._update("kali", "Blender", status="preparing", snapshot="eris_lab_blender")
    assert gp.status()[0]["status"] == "interrupted"
    assert gp.ready_snapshot("kali", "Blender") is None


def test_prepared_name_is_a_lab_snapshot():
    from actions.vm_lab import _is_lab_snapshot
    assert gp.prepared_name("LibreOffice Writer") == "eris_lab_libreoffice_writer"
    assert _is_lab_snapshot(gp.prepared_name("x"))
