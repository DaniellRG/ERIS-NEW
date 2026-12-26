"""ERIS never believes she crashed while she is running (she opened a second copy of herself)."""
import json
from types import SimpleNamespace

import psutil

from core import crash_recovery as cr


def _process(pid, cmdline, cwd=""):
    return SimpleNamespace(info={"pid": pid, "cmdline": cmdline}, cwd=lambda: cwd)


def test_she_finds_herself_by_her_own_program(monkeypatch):
    here = str(cr._BASE)
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [
        _process(1, ["python.exe", "other.py"]),
        _process(2, ["pythonw.exe", str(cr._BASE / "run.py"), "--minimized"]),
        _process(3, ["python", "main.py"], cwd=here),
        _process(4, ["python", "main.py"], cwd="/somewhere/else"),
        _process(5, None),
    ])
    found = json.loads(cr.crash_recovery_tool({"action": "check"}))
    assert found["running"] is True and found["pids"] == [2, 3]


def test_no_eris_is_not_running(monkeypatch):
    monkeypatch.setattr(psutil, "process_iter", lambda attrs: [_process(1, ["python.exe", "other.py"])])
    assert cr.check_eris_running()["running"] is False


def test_a_failed_look_is_not_a_crash(monkeypatch):
    def broken(attrs):
        raise OSError("no list")
    monkeypatch.setattr(psutil, "process_iter", broken)
    assert cr.check_eris_running()["running"] is None
