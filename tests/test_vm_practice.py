"""vm_practice: ERIS works on a goal inside a lab VM, a check decides, and she retries from a clean VM."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.vm_practice as vp  # noqa: E402


class Lab:
    """Fake gated tool runner and model."""

    def __init__(self, check_results, model_turns):
        self.calls = []
        self.check_results = list(check_results)
        self.model_turns = list(model_turns)
        self.prompts = []

    def run_tool(self, name, args, player=None):
        self.calls.append((name, dict(args)))
        if name == "vm_snapshot_restore":
            return {"ok": True, "msg": "restored"}
        if name == "vm_power_off":
            return {"ok": True}
        if name == "vm_exec" and args.get("cmd") == "CHECK":
            code = self.check_results.pop(0)
            return {"ok": code == 0, "stdout": "fine" if code == 0 else "missing", "stderr": "", "exit_code": code}
        return {"ok": True, "stdout": "done", "stderr": "", "exit_code": 0}

    def chat(self, messages, tools=None, max_tokens=2048):
        if len(messages) == 2:
            self.prompts.append(messages[1]["content"])
        self.tools = [t["function"]["name"] for t in tools or []]
        turn = self.model_turns.pop(0) if self.model_turns else {"content": "FINALIZADO", "tool_calls": []}
        return turn


def _call(name, **args):
    return {"content": "", "tool_calls": [{"id": "c1", "name": name, "arguments": args}]}


@pytest.fixture
def lab(monkeypatch, tmp_path):
    def make(check_results, model_turns):
        fake = Lab(check_results, model_turns)
        monkeypatch.setattr(vp, "_run_tool", fake.run_tool)
        monkeypatch.setattr(vp, "_chat", fake.chat)
        monkeypatch.setattr(vp, "_LOG_PATH", tmp_path / "vm_practice.json")
        return fake
    return make


def test_retries_from_a_clean_vm_until_the_check_passes(lab):
    fake = lab([1, 0], [_call("vm_exec", cmd="mkdir C:\\x"), {"content": "FINALIZADO", "tool_calls": []},
                        _call("vm_exec", cmd="mkdir C:\\x\\y"), {"content": "FINALIZADO", "tool_calls": []}])
    out = vp.vm_practice({"goal": "crear C:\\x\\y", "check": "CHECK", "vm": "windows", "max_attempts": 3})
    assert out.startswith("Logrado en el intento 2 de 3")
    restores = [c for c in fake.calls if c[0] == "vm_snapshot_restore"]
    assert len(restores) == 2
    assert "Intento 1" in fake.prompts[1] and "missing" in fake.prompts[1]
    assert fake.calls[-1][0] == "vm_power_off"


def test_only_lab_tools_are_offered_and_every_call_stays_in_the_chosen_vm(lab):
    fake = lab([0], [_call("vm_exec", cmd="id", vm="windows"), _call("shell_executor", command="dir"),
                     {"content": "FINALIZADO", "tool_calls": []}])
    vp.vm_practice({"goal": "ver quién soy", "check": "CHECK", "vm": "kali"})
    assert set(fake.tools) == {"vm_exec", "vm_file_exists", "vm_process_running"}
    ran = [c for c in fake.calls if c[0] not in ("vm_snapshot_restore", "vm_power_off")]
    assert ("shell_executor", {"command": "dir"}) not in ran
    assert all(args.get("vm") == "kali" for _, args in ran)


def test_gives_up_honestly_after_the_last_attempt(lab):
    fake = lab([1, 1], [])
    out = vp.vm_practice({"goal": "imposible", "check": "CHECK", "max_attempts": 2})
    assert out.startswith("No lo logré en 2 intentos")
    assert "missing" in out


def test_goal_and_check_are_required(lab):
    lab([], [])
    assert vp.vm_practice({"check": "CHECK"}).startswith("Error: falta 'goal'")
    assert vp.vm_practice({"goal": "x"}).startswith("Error: falta 'check'")


def test_a_failed_restore_stops_the_practice(lab, monkeypatch):
    fake = lab([], [])
    monkeypatch.setattr(vp, "_run_tool", lambda name, args, player=None: (
        fake.calls.append((name, args)) or {"ok": False, "msg": "no arranca"}))
    out = vp.vm_practice({"goal": "x", "check": "CHECK"})
    assert out.startswith("No pude preparar la VM: no arranca")


def test_each_practice_is_recorded_with_what_worked(lab):
    lab([0], [_call("vm_exec", cmd="echo hola"), {"content": "FINALIZADO", "tool_calls": []}])
    vp.vm_practice({"goal": "saludar", "check": "CHECK", "vm": "kali"})
    record = json.loads(vp._LOG_PATH.read_text(encoding="utf-8"))[-1]
    assert record["goal"] == "saludar" and record["vm"] == "kali" and record["passed"] is True
    assert record["attempts"] == 1 and record["commands"] == ["echo hola"]


def test_the_model_is_told_never_to_disguise_a_denied_command(lab):
    fake = lab([0], [])
    captured = []
    real_chat = fake.chat
    def spy(messages, tools=None, max_tokens=2048):
        captured.append(messages[0]["content"])
        return real_chat(messages, tools, max_tokens)
    vp._chat = spy
    vp.vm_practice({"goal": "x", "check": "CHECK"})
    assert "no lo disfraces" in captured[0]


def _system_prompt(fake, monkeypatch):
    captured = []
    real_chat = fake.chat
    def spy(messages, tools=None, max_tokens=2048):
        captured.append(messages[0]["content"])
        return real_chat(messages, tools, max_tokens)
    monkeypatch.setattr(vp, "_chat", spy)
    return captured


def test_practice_has_internet_by_default_and_is_told_to_use_official_sources(lab, monkeypatch):
    fake = lab([0], [])
    captured = _system_prompt(fake, monkeypatch)
    vp.vm_practice({"goal": "instalar git", "check": "CHECK", "vm": "kali"})
    restore = next(args for name, args in fake.calls if name == "vm_snapshot_restore")
    assert restore == {"vm": "kali", "network": "internet"}
    assert "internet" in captured[0] and "oficial" in captured[0] and "winget" in captured[0]


@pytest.mark.parametrize("value", ["aislada", "sin internet", "isolated"])
def test_practice_can_run_without_internet(lab, monkeypatch, value):
    fake = lab([0], [])
    captured = _system_prompt(fake, monkeypatch)
    vp.vm_practice({"goal": "escanear la otra VM", "check": "CHECK", "network": value})
    restore = next(args for name, args in fake.calls if name == "vm_snapshot_restore")
    assert restore["network"] == "isolated"
    assert "sin internet" in captured[0]


def test_an_unknown_network_is_refused_before_touching_the_vm(lab):
    fake = lab([], [])
    out = vp.vm_practice({"goal": "x", "check": "CHECK", "network": "bridged"})
    assert out.startswith("Error: red desconocida") and fake.calls == []
