"""lab_check: the objective judge — a GUI task is done only when a command in the VM proves it."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import lab_check as lc  # noqa: E402


def _runner(verdict):
    calls = []

    def run(name, params, player=None):
        calls.append((name, params))
        return verdict

    run.calls = calls
    return run


def test_exit_zero_passes_without_an_expected_text():
    run = _runner({"exit_code": 0, "stdout": "ok", "stderr": ""})
    r = lc.check_task("windows", "type f.txt", runner=run)
    assert r["passed"] is True and r["exit_code"] == 0
    assert run.calls == [("vm_exec", {"vm": "windows", "cmd": "type f.txt", "timeout": 120})]


def test_nonzero_exit_fails():
    run = _runner({"exit_code": 1, "stdout": "", "stderr": "not found"})
    r = lc.check_task("kali", "grep -q Hola f.txt", runner=run)
    assert r["passed"] is False and "falló" in r["feedback"].lower()


def test_expected_text_must_be_in_the_output():
    run = _runner({"exit_code": 0, "stdout": "Chau mundo", "stderr": ""})
    r = lc.check_task("windows", "type f.txt", expect="Hola", runner=run)
    assert r["passed"] is False and "Hola" in r["feedback"]


def test_expected_text_present_passes():
    run = _runner({"exit_code": 0, "stdout": "xx Hola, soy ERIS xx", "stderr": ""})
    r = lc.check_task("windows", "type f.txt", expect="Hola, soy ERIS", runner=run)
    assert r["passed"] is True


def test_expected_text_is_also_matched_in_stderr():
    run = _runner({"exit_code": 0, "stdout": "", "stderr": "Hola"})
    assert lc.check_task("windows", "c", expect="Hola", runner=run)["passed"] is True


def test_the_vision_report_never_decides_only_the_command_does():
    # Even a glowing report cannot pass a failing check.
    run = _runner({"exit_code": 2, "stdout": "", "stderr": ""})
    r = lc.check_task("windows", "c", expect="x", runner=run, eris_report="¡Lo logré perfecto!")
    assert r["passed"] is False


def test_a_broken_runner_fails_closed():
    def run(name, params, player=None):
        raise RuntimeError("vm gone")

    r = lc.check_task("windows", "c", runner=run)
    assert r["passed"] is False and r["exit_code"] != 0


def test_a_non_dict_result_is_parsed_and_fails_closed_when_unusable():
    run = _runner("algo salió mal")  # a plain string, not a dict
    r = lc.check_task("windows", "c", runner=run)
    assert r["passed"] is False


def test_custom_timeout_is_passed_through():
    run = _runner({"exit_code": 0, "stdout": "", "stderr": ""})
    lc.check_task("kali", "c", runner=run, timeout=300)
    assert run.calls[0][1]["timeout"] == 300
