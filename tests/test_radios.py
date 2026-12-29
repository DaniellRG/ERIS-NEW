"""Wi-Fi and Bluetooth (core/radios.py). The radios of this PC are never touched here."""
import subprocess
import types

import pytest

from actions import pc_control
from core import radios


@pytest.fixture
def pc(monkeypatch):
    """A made-up PC: what it has, what it was asked and whether it obeys."""
    made = types.SimpleNamespace(has={"wifi": True, "bluetooth": False}, asked=[], obeys=True)

    def set_one(what, on):
        made.asked.append((what, on))
        if made.obeys:
            made.has[what] = on
        return True
    monkeypatch.setattr(radios, "_read", lambda: dict(made.has))
    monkeypatch.setattr(radios, "_set", set_one)
    monkeypatch.setattr(radios, "SETTLE", 0.05)
    return made


def test_it_says_nothing_when_it_was_done(pc):
    assert radios.look() == {"wifi": True, "bluetooth": False}
    assert radios.turn("wifi", False) == "" and pc.has["wifi"] is False
    assert radios.turn("bluetooth", True) == "" and pc.asked == [("wifi", False), ("bluetooth", True)]


def test_what_is_already_so_is_not_asked_again(pc):
    assert radios.turn("wifi", True) == "" and not pc.asked


def test_it_never_says_done_when_the_system_did_not_obey(pc):
    pc.obeys = False
    assert "No pude apagar el Wi-Fi" in radios.turn("wifi", False)
    del pc.has["bluetooth"]
    assert radios.turn("bluetooth", True) == "Esta PC no tiene Bluetooth."


def test_a_refusal_or_an_error_is_said(pc, monkeypatch):
    monkeypatch.setattr(radios, "_set", lambda what, on: False)
    assert "Privacidad" in radios.turn("wifi", False)

    def broken(*_):
        raise OSError("no")
    monkeypatch.setattr(radios, "_set", broken)
    assert "No pude apagar" in radios.turn("wifi", False)
    monkeypatch.setattr(radios, "_read", broken)
    assert radios.look() == {}


def test_by_voice_it_is_the_same_switch_and_the_truth(pc):
    assert pc_control.pc_control({"action": "bluetooth_on"}) == "Bluetooth encendido."
    assert pc_control.pc_control({"action": "bluetooth_status"}) == "Bluetooth encendido."
    pc.obeys = False
    assert "No pude" in pc_control.pc_control({"action": "bluetooth_off"})
    pc.obeys = True
    said = pc_control.pc_control({"action": "wifi_off"})
    assert said.startswith("Wi-Fi apagado.") and "internet" in said
    assert pc_control.pc_control({"action": "wifi_status"}) == "Wi-Fi apagado."


def test_turning_one_off_goes_through_the_gate():
    from core.permission_gate import PermissionGate
    gate = PermissionGate()
    for action in ("wifi_off", "bluetooth_off", "apagar wifi"):
        assert gate.assess_risk("pc_control", {"action": action})[:2] == (True, "medium")
    for action in ("wifi_on", "wifi_status", "bluetooth_status"):
        assert gate.assess_risk("pc_control", {"action": action})[1] == "safe"


def test_linux_reads_and_sets_with_its_own_programs(monkeypatch, tmp_path):
    ran = []

    def run(args, **_):
        ran.append(args)
        out = {"nmcli": "disabled\n", "rfkill": "0: hci0: Bluetooth\n\tSoft blocked: no\n\tHard blocked: no\n"}[args[0]]
        return subprocess.CompletedProcess(args, 0, out, "")
    monkeypatch.setattr(radios.subprocess, "run", run)
    monkeypatch.setattr(radios.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(radios, "SYS", tmp_path)
    assert radios._linux_read() == {}
    (tmp_path / "net" / "wlan0" / "wireless").mkdir(parents=True)
    (tmp_path / "bluetooth" / "hci0").mkdir(parents=True)
    assert radios._linux_read() == {"wifi": False, "bluetooth": True}
    assert radios._linux_set("wifi", True) and ran[-1] == ["nmcli", "radio", "wifi", "on"]
    assert radios._linux_set("bluetooth", False) and ran[-1] == ["rfkill", "block", "bluetooth"]
