"""gui_train: the runner — restore, setup, computer_use(goal) with lessons, objective check, retry."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import actions.gui_train as gt  # noqa: E402
from core import gui_curriculum as gc  # noqa: E402
from core import gui_prepare as gp  # noqa: E402


class Fake:
    """Routes _run_tool calls; check verdicts and computer_use outcomes are scripted per attempt."""

    def __init__(self, exercise, checks, cu=None, restore_ok=True, app_checks=None):
        self.check_cmd = exercise["check"]
        self.app_check_cmd = exercise.get("app_check")
        self.install_cmd = exercise.get("install")
        self.checks = list(checks)            # [{"exit_code":..,"stdout":..}, ...]
        self.app_checks = list(app_checks or [])  # exit codes returned by app_check, in order
        self.cu = list(cu or [])              # computer_use outcome strings
        self.restore_ok = restore_ok
        self.calls = []

    def __call__(self, name, params, player=None):
        self.calls.append((name, dict(params)))
        if name == "vm_snapshot_restore":
            return {"ok": self.restore_ok, "msg": "listo" if self.restore_ok else "falló"}
        if name == "computer_use":
            return self.cu.pop(0) if self.cu else "No lo logré: se acabó el presupuesto."
        if name == "vm_exec":
            cmd = params.get("cmd")
            if cmd == self.check_cmd:
                return self.checks.pop(0) if self.checks else {"exit_code": 1, "stdout": "", "stderr": ""}
            if self.app_check_cmd and cmd == self.app_check_cmd:
                return {"exit_code": self.app_checks.pop(0) if self.app_checks else 0, "stdout": "", "stderr": ""}
            return {"exit_code": 0, "stdout": "", "stderr": ""}  # setup or install
        if name == "vm_power_off":
            return {"ok": True}
        return {"ok": True}


@pytest.fixture
def run(monkeypatch, tmp_path):
    def build(exercise, checks, cu=None, restore_ok=True, app_checks=None):
        fake = Fake(exercise, checks, cu, restore_ok, app_checks)
        monkeypatch.setattr(gt, "_run_tool", fake)
        monkeypatch.setattr(gt, "_LOG_PATH", tmp_path / "gui_training.json")
        monkeypatch.setattr(gp, "_STATE_PATH", tmp_path / "gui_prepared.json")
        monkeypatch.setattr(gp, "_JOBS", {})
        return fake
    return build


def _record(tmp_path):
    return json.loads((tmp_path / "gui_training.json").read_text(encoding="utf-8"))[-1]


EX = gc.get("win-medio-notepad-save")


def test_success_on_the_first_attempt(run, tmp_path):
    f = run(EX, [{"exit_code": 0, "stdout": "Hola, soy ERIS", "stderr": ""}], cu=["Listo en 4 pasos"])
    out = gt.gui_train({"exercise": EX["id"]})
    assert out.startswith("Logrado")
    names = [c[0] for c in f.calls]
    assert names.count("vm_snapshot_restore") == 1
    assert ("vm_exec", {"vm": "windows", "cmd": EX["setup"], "timeout": 60}) in f.calls
    assert "vm_power_off" in names
    rec = _record(tmp_path)
    assert rec["passed"] is True and rec["attempts"] == 1 and rec["exercise"] == EX["id"]


def test_retry_feeds_the_lesson_into_the_next_computer_use(run, tmp_path):
    f = run(EX, [{"exit_code": 1, "stdout": "", "stderr": ""},
                 {"exit_code": 0, "stdout": "Hola, soy ERIS", "stderr": ""}],
            cu=["No lo logré: me perdí", "Listo en 6 pasos"])
    out = gt.gui_train({"exercise": EX["id"]})
    assert "intento 2" in out
    cu_calls = [c[1] for c in f.calls if c[0] == "computer_use"]
    assert len(cu_calls) == 2
    assert cu_calls[0]["lessons"] == []            # first attempt has no lessons yet
    assert cu_calls[1]["lessons"] and any("chequeo" in x.lower() for x in cu_calls[1]["lessons"])
    assert f.calls.count(("vm_snapshot_restore", {"vm": "windows", "network": "isolated"})) == 2


def test_all_attempts_fail(run, tmp_path):
    f = run(EX, [{"exit_code": 1}] * 3, cu=["no"] * 3)
    out = gt.gui_train({"exercise": EX["id"], "max_attempts": 3})
    assert out.startswith("No logré")
    rec = _record(tmp_path)
    assert rec["passed"] is False and rec["attempts"] == 3 and len(rec["lessons"]) == 3


def test_pick_by_os_and_tier_when_no_id(run):
    want = gc.exercises(os="kali", tier="facil")[0]
    f = run(want, [{"exit_code": 0, "stdout": "", "stderr": ""}])
    out = gt.gui_train({"os": "kali", "tier": "facil"})
    assert out.startswith("Logrado")
    assert f.calls[0] == ("vm_snapshot_restore", {"vm": "kali", "network": "isolated"})


def test_unknown_exercise_is_refused_without_touching_a_vm(run):
    f = run(EX, [])
    out = gt.gui_train({"exercise": "no-existe"})
    assert "Error" in out and not f.calls


def test_a_restore_failure_stops_before_computer_use(run, tmp_path):
    f = run(EX, [], cu=["x"], restore_ok=False)
    out = gt.gui_train({"exercise": EX["id"]})
    assert "No pude preparar" in out
    assert "computer_use" not in [c[0] for c in f.calls]


def test_keep_running_does_not_power_off(run):
    f = run(EX, [{"exit_code": 0, "stdout": "Hola, soy ERIS"}], cu=["ok"])
    gt.gui_train({"exercise": EX["id"], "keep_running": True})
    assert "vm_power_off" not in [c[0] for c in f.calls]


def test_internet_network_is_passed_through(run):
    f = run(EX, [{"exit_code": 0, "stdout": "Hola, soy ERIS"}], cu=["ok"])
    gt.gui_train({"exercise": EX["id"], "network": "internet"})
    assert f.calls[0][1]["network"] == "internet"


def test_missing_selection_is_an_error(run):
    f = run(EX, [])
    assert "Error" in gt.gui_train({}) and not f.calls


def test_lessons_from_a_past_failed_run_seed_the_next_run(run, tmp_path):
    (tmp_path / "gui_training.json").write_text(json.dumps([
        {"exercise": EX["id"], "passed": False, "at": "2026-12-14 09:00:00",
         "tier": EX["tier"], "app": EX["app"], "attempts": 3,
         "lessons": ["- la vez pasada se abrió la ventana equivocada"]}
    ]), encoding="utf-8")
    f = run(EX, [{"exit_code": 0, "stdout": "Hola, soy ERIS"}], cu=["ok"])
    gt.gui_train({"exercise": EX["id"]})
    first = [c[1] for c in f.calls if c[0] == "computer_use"][0]
    assert any("ventana equivocada" in x for x in first["lessons"])


def test_xp_is_awarded_on_success(run, tmp_path, monkeypatch):
    awards = []
    monkeypatch.setattr(gt, "xp_add", lambda tool, base, attempts, player=None: awards.append((tool, attempts)) or {"xp_earned": base})
    run(EX, [{"exit_code": 0, "stdout": "Hola, soy ERIS"}], cu=["ok"])
    gt.gui_train({"exercise": EX["id"]})
    assert awards and awards[0][1] == 1
    assert _record(tmp_path).get("xp")


def test_no_xp_when_the_task_is_not_achieved(run, tmp_path, monkeypatch):
    awards = []
    monkeypatch.setattr(gt, "xp_add", lambda *a, **k: awards.append(a) or {"xp_earned": 0})
    run(EX, [{"exit_code": 1}] * 3, cu=["no"] * 3)
    gt.gui_train({"exercise": EX["id"], "max_attempts": 3})
    assert awards == [] and not _record(tmp_path).get("xp")


def test_report_tool_summarizes_the_log(run, tmp_path):
    (tmp_path / "gui_training.json").write_text(json.dumps([
        {"exercise": "a", "passed": True, "at": "2026-12-14 10:00:00", "tier": "facil", "app": "Calc", "attempts": 1},
        {"exercise": "b", "passed": False, "at": "2026-12-14 11:00:00", "tier": "medio", "app": "Notepad", "attempts": 3},
    ]), encoding="utf-8")
    run(EX, [])
    out = gt.gui_training_report({"day": "2026-12-14"})
    assert "2" in out and "Calc" in out


INSTALL_EX = gc.get("win-dificil-libre-writer")


def test_a_missing_app_is_installed_then_the_task_runs(run):
    f = run(INSTALL_EX, [{"exit_code": 0, "stdout": "Informe de ERIS"}], cu=["ok"], app_checks=[1, 0])
    out = gt.gui_train({"exercise": INSTALL_EX["id"]})
    assert out.startswith("Logrado")
    assert ("vm_exec", {"vm": "windows", "cmd": INSTALL_EX["install"], "timeout": 1200}) in f.calls
    # install needs internet
    assert f.calls[0][1]["network"] == "internet"


def test_a_present_app_is_not_reinstalled(run):
    f = run(INSTALL_EX, [{"exit_code": 0, "stdout": "Informe de ERIS"}], cu=["ok"], app_checks=[0])
    gt.gui_train({"exercise": INSTALL_EX["id"]})
    assert not any(c[0] == "vm_exec" and c[1].get("cmd") == INSTALL_EX["install"] for c in f.calls)


def test_giving_up_when_the_app_cannot_be_installed(run, tmp_path):
    f = run(INSTALL_EX, [], cu=["x"], app_checks=[1, 1])  # missing, and still missing after install
    out = gt.gui_train({"exercise": INSTALL_EX["id"]})
    assert "instalada" in out.lower()
    assert "computer_use" not in [c[0] for c in f.calls]


# ── C7: prepared copies (install once, in the background) ────────────────────

WRITER = gc.get("win-dificil-libre-writer")
CALC = gc.get("win-dificil-libre-calc")
_OK = {"exit_code": 0, "stdout": "Informe de ERIS 42", "stderr": ""}


def _restores(fake):
    return [p for n, p in fake.calls if n == "vm_snapshot_restore"]


def test_a_prepared_copy_is_restored_offline_and_nothing_is_installed(run, tmp_path):
    f = run(WRITER, [_OK], cu=["ok"])
    gp._update("windows", "LibreOffice", status="ready", snapshot="eris_lab_libreoffice")
    out = gt.gui_train({"exercise": WRITER["id"]})
    assert out.startswith("Logrado")
    assert _restores(f) == [{"vm": "windows", "network": "isolated", "snapshot": "eris_lab_libreoffice"}]
    assert not any(p.get("cmd") == WRITER["install"] for n, p in f.calls)
    assert _record(tmp_path)["prepared"] == "eris_lab_libreoffice"


def test_writer_and_calc_share_one_prepared_copy(run):
    f = run(CALC, [_OK], cu=["ok"])
    gp._update("windows", "LibreOffice", status="ready", snapshot="eris_lab_libreoffice")
    gt.gui_train({"exercise": CALC["id"]})
    assert _restores(f)[0]["snapshot"] == "eris_lab_libreoffice"


def test_without_a_prepared_copy_it_still_installs_online(run):
    f = run(WRITER, [_OK], cu=["ok"], app_checks=[1, 0])
    gt.gui_train({"exercise": WRITER["id"]})
    assert _restores(f) == [{"vm": "windows", "network": "internet"}]
    assert any(p.get("cmd") == WRITER["install"] for n, p in f.calls)


def test_training_waits_while_the_vm_is_being_prepared(run, monkeypatch):
    f = run(WRITER, [])
    monkeypatch.setattr(gp, "busy", lambda vm: vm == "windows")
    out = gt.gui_train({"exercise": WRITER["id"]})
    assert "preparando" in out and f.calls == []


def test_prepare_app_starts_the_background_job(run, monkeypatch):
    run(WRITER, [])
    started = []
    monkeypatch.setattr(gp, "start", lambda vm, app, install, check, **kw: started.append(
        (vm, app, install, check)) or "Empecé en segundo plano")
    assert gt.gui_prepare_app({"exercise": WRITER["id"]}) == "Empecé en segundo plano"
    assert started == [("windows", "LibreOffice", WRITER["install"], WRITER["app_check"])]


def test_prepare_app_does_not_redo_a_ready_copy_unless_forced(run, monkeypatch):
    run(WRITER, [])
    gp._update("windows", "LibreOffice", status="ready", snapshot="eris_lab_libreoffice")
    monkeypatch.setattr(gp, "start", lambda *a, **kw: "restarted")
    assert "ya está lista" in gt.gui_prepare_app({"exercise": WRITER["id"]})
    assert gt.gui_prepare_app({"exercise": WRITER["id"], "force": True}) == "restarted"


def test_prepare_app_refuses_an_exercise_without_install(run):
    run(EX, [])
    assert "no necesita" in gt.gui_prepare_app({"exercise": EX["id"]})


def test_prepare_app_status_reports_each_copy(run):
    run(WRITER, [])
    assert gt.gui_prepare_app({"action": "status"}) == "No hay apps preparadas todavía."
    gp._update("windows", "LibreOffice", status="ready", snapshot="eris_lab_libreoffice")
    gp._update("kali", "Blender", status="failed", error="sin espacio")
    out = gt.gui_prepare_app({"action": "status"})
    assert "LibreOffice en windows: lista" in out and "Blender en kali: falló (sin espacio)" in out


def _with_locate(f, stdout):
    orig = f.__call__

    def call(name, params, player=None):
        if name == "vm_exec" and str(params.get("cmd", "")).startswith("echo TARGET="):
            f.calls.append((name, dict(params)))
            return {"exit_code": 0, "stdout": stdout, "stderr": ""}
        return orig(name, params, player)
    gt._run_tool = call


def test_a_failed_save_lesson_says_where_the_file_went_and_how_to_aim(run):
    writer = gc.get("win-dificil-libre-writer")
    f = run(writer, [], cu=["Listo"])
    _with_locate(f, "TARGET=C:\\Users\\eris\\Desktop\\informe.txt\r\nC:\\Users\\eris\\Pictures\\informe.txt\r\n")
    out = gt.gui_train({"exercise": writer["id"], "max_attempts": 1})
    assert "quedó en: C:\\Users\\eris\\Pictures\\informe.txt" in out
    assert "ruta completa C:\\Users\\eris\\Desktop\\informe.txt" in out
    assert "quedó en: TARGET" not in out


def test_a_missing_file_lesson_says_it_was_never_saved(run):
    writer = gc.get("win-dificil-libre-writer")
    f = run(writer, [], cu=["Listo"])
    _with_locate(f, "TARGET=C:\\Users\\eris\\Desktop\\informe.txt\r\n")
    out = gt.gui_train({"exercise": writer["id"], "max_attempts": 1})
    assert "No apareció informe.txt" in out
    assert "ruta completa C:\\Users\\eris\\Desktop\\informe.txt" in out


def test_a_vision_outage_teaches_no_lesson(run, tmp_path):
    outage = ("No lo logré: no pude decidir el siguiente paso (ningún modelo de visión respondió: "
              "gemini-flash-latest HTTP 429).")
    run(EX, [], cu=[outage])
    gt.gui_train({"exercise": EX["id"], "max_attempts": 1})
    assert _record(tmp_path)["lessons"] == []


def test_a_file_in_the_right_place_with_wrong_content_teaches_the_format(run):
    writer = gc.get("win-dificil-libre-writer")
    f = run(writer, [{"exit_code": 0, "stdout": "PK\x03\x04 mimetype", "stderr": ""}], cu=["Listo"])
    _with_locate(f, "TARGET=C:\\Users\\eris\\Desktop\\informe.txt \r\nC:\\Users\\eris\\Desktop\\informe.txt\r\n")
    out = gt.gui_train({"exercise": writer["id"], "max_attempts": 1})
    assert "está en el lugar correcto" in out
    assert "no donde pedía el objetivo" not in out
    assert "Texto" in out
