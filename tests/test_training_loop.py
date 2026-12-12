"""
tests/test_training_loop.py -- Motor de entrenamiento (contratos P5).
Corre con: .venv/Scripts/python.exe -m pytest tests/test_training_loop.py -q --tb=short

Todos los tests usan mocks: vm_exec/snapshot restaurados por fakes, árbitro
mockeado, archivos de mastery/xp/diario en tmp. Ninguna tool del host corre.
"""
import json
import threading
from contextlib import contextmanager
from unittest.mock import patch

import actions.training_loop as tl
import actions.training_xp as tx


def _exercise(tool, xp_base=10, vm_command="echo hola> %TEMP%\\x.txt"):
    return {
        "tool": tool,
        "description": f"Ejercicio de {tool}",
        "vm_command": vm_command,
        "verify_method": "file_exists",
        "verify_params": {"path": "C:\\Users\\eris\\AppData\\Local\\Temp\\x.txt"},
        "max_attempts": 50,
        "xp_base": xp_base,
        "xp_bonus_first_try": 5,
    }


def _make_curriculum(exercises, group_id="g01"):
    return {
        "version": 2,
        "total_tools": len(exercises),
        "groups": [{
            "id": group_id,
            "name": "Grupo de test",
            "tools": [e["tool"] for e in exercises],
            "exercises": exercises,
        }],
    }


@contextmanager
def _isolated_training(tmp_path, exercises):
    """Parchea todos los paths a tmp, el restore y el estado en memoria."""
    cur_file = tmp_path / "curriculum.json"
    cur_file.write_text(json.dumps(_make_curriculum(exercises)), encoding="utf-8")

    tl._current_state.update({"current_group": None, "current_exercise": None, "running": False})

    with patch.object(tl, "_CURRICULUM_FILE", cur_file), \
         patch.object(tl, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tl, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tx, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tx, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tx, "_DIARY_FILE", tmp_path / "diary.md"), \
         patch.object(tl, "_restore_snapshot", return_value={"ok": True}):
        yield


def _arbiter_mock(pass_on_attempt=1, verdict_on_fail="fail", log=None):
    """Árbitro falso: falla hasta el intento pass_on_attempt, después aprueba."""
    def _fake_run_arbiter(exercise, eris_report, attempt, vm_stdout=None):
        if log is not None:
            log.append({"tool": exercise.get("tool"), "attempt": attempt,
                        "stdout": vm_stdout})
        passed = attempt >= pass_on_attempt
        return {
            "passed": passed,
            "verdict": "pass" if passed else verdict_on_fail,
            "feedback": "ok" if passed else "no está, reintentá",
            "xp_earned": 0,
        }
    return _fake_run_arbiter


def _attempt_mock(log=None):
    """_eris_attempt falso: ejecución VM simulada, con stdout."""
    def _fake_attempt(exercise, attempt, hint=""):
        if log is not None:
            log.append({"attempt": attempt, "hint": hint})
        return {
            "ok": True, "stdout": "hola", "stderr": "", "exit_code": 0,
            "strategy": "comando directo" if attempt <= 1 else f"estrategia variada {attempt}",
            "command": exercise.get("vm_command"),
        }
    return _fake_attempt


# ── 1. Currículum real: contratos P5 ─────────────────────────────────────────

def test_curriculum_loads_with_vm_commands():
    """El curriculum.json real carga: 10 grupos, 34 ejercicios, todos con vm_command."""
    curriculum = tl._load_curriculum()
    assert curriculum is not None
    assert len(curriculum["groups"]) == 10
    n = 0
    for group in curriculum["groups"]:
        for exercise in group.get("exercises", []):
            n += 1
            assert exercise.get("tool"), f"Ejercicio sin 'tool' en {group['id']}"
            assert exercise.get("vm_command"), (
                f"Ejercicio '{exercise.get('tool')}' sin vm_command en {group['id']}"
            )
            assert exercise.get("verify_method") in ("file_exists", "process_running", "output_contains"), (
                f"Ejercicio '{exercise.get('tool')}' con verificación no real"
            )
            assert exercise.get("max_attempts", 50) <= 50
    assert n == 34


def test_curriculum_no_destructive_tools():
    """Ninguna tool destructiva o de host puro en el currículo."""
    banned = {"disk_wiper", "shutdown_eris", "pc_control", "computer_control", "sleep_mode"}
    curriculum = tl._load_curriculum()
    for group in curriculum["groups"]:
        for tool in group.get("tools", []):
            assert tool not in banned, f"Tool destructiva '{tool}' en {group['id']}"
        for ex in group.get("exercises", []):
            assert ex["tool"] not in banned


def test_curriculum_verifies_in_guest_temp():
    """Las rutas de verificación van al %TEMP% del guest, no a C:\\test."""
    curriculum = tl._load_curriculum()
    for group in curriculum["groups"]:
        for ex in group.get("exercises", []):
            path = ex.get("verify_params", {}).get("path", "")
            if path:
                assert "C:\\Users\\eris\\AppData\\Local\\Temp" in path, (
                    f"Ruta fuera del %TEMP% del guest: {path}"
                )
                assert not path.lower().startswith("c:\\test")


# ── 2. Contratos del loop ────────────────────────────────────────────────────

def test_max_attempts_is_50():
    """El tope de seguridad bajó a 50."""
    assert tl._SAFETY_MAX_ATTEMPTS == 50


def test_file_lock_exists():
    """Hay un lock global compartido con training_xp para mastery/xp_log."""
    assert isinstance(tl.FILE_LOCK, type(threading.RLock()))


def test_exercise_loop_with_mocked_arbiter(tmp_path):
    """Con árbitro mockeado, training_start domina los 2 ejercicios del grupo."""
    exercises = [_exercise("tool_a", xp_base=10), _exercise("tool_b", xp_base=20)]

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_eris_attempt", _attempt_mock()), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
        result = tl.training_start({"restore_every": 1})

    assert result["group"] == "g01"
    assert result["mastered"] == 2
    assert result["failed_tools"] == []
    assert result["skipped_tools"] == []

    mastery = json.loads((tmp_path / "mastery.json").read_text(encoding="utf-8"))
    assert mastery["tool_a"]["mastered"] is True
    assert mastery["tool_a"]["attempts"] == 1
    # Guarda la estrategia exitosa, no el último fallo
    assert mastery["tool_a"]["strategy"] == "comando directo"
    assert mastery["tool_a"]["feedback"] == "comando directo"


def test_retry_varies_command_and_uses_real_stdout(tmp_path):
    """Reintentos no idénticos: el comando cambia por intento y el árbitro recibe stdout."""
    exercises = [_exercise("tool_var")]
    exec_cmds = []

    def fake_vm_exec(params):
        cmd = params["cmd"]
        exec_cmds.append(cmd)
        return {"ok": True, "stdout": "hola", "stderr": "", "exit_code": 0,
                "strategy": "x", "command": params["cmd"]}

    import actions.vm_lab as vm_lab

    with _isolated_training(tmp_path, exercises), \
         patch.object(vm_lab, "vm_exec", side_effect=fake_vm_exec), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=4)):
        result = tl.training_start({"restore_every": 1})

    assert result["mastered"] == 1
    assert len(exec_cmds) == 4
    assert exec_cmds[0] == "echo hola> %TEMP%\\x.txt"  # intento 1: comando directo
    assert len(set(exec_cmds)) == 4  # cada reintento varió el comando


def test_retry_until_arbiter_passes(tmp_path):
    """El árbitro rechaza 3 veces y aprueba a la 4ta: attempts==4 y domina igual."""
    exercises = [_exercise("tool_retry", xp_base=10)]
    calls = []
    attempts = []

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_eris_attempt", _attempt_mock(log=attempts)), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=4, log=calls)):
        result = tl.training_start({"restore_every": 1})

    assert result["mastered"] == 1
    assert len(calls) == 4  # 4 verificaciones del árbitro, no más
    assert [c["attempt"] for c in calls] == [1, 2, 3, 4]

    mastery = json.loads((tmp_path / "mastery.json").read_text(encoding="utf-8"))
    assert mastery["tool_retry"]["attempts"] == 4
    assert mastery["tool_retry"]["mastered"] is True
    # Estrategia exitosa del intento 4, no el feedback del fallo
    assert mastery["tool_retry"]["strategy"] == "estrategia variada 4"


def test_capped_at_50_attempts(tmp_path):
    """Árbitro que siempre falla: exactamente 50 intentos y la tool queda fallada."""
    exercises = [_exercise("tool_fail", xp_base=10)]
    attempts = []

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_eris_attempt", _attempt_mock(log=attempts)), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=999)):
        result = tl.training_start({"restore_every": 1})

    assert result["mastered"] == 0
    assert "tool_fail" in result["failed_tools"]
    assert len(attempts) == 50  # cap, no 1000


def test_no_vm_command_marks_skipped(tmp_path):
    """Ejercicio sin vm_command: 'skipped: no VM command' y sigue con el resto."""
    ex_no_cmd = _exercise("tool_nocmd")
    ex_no_cmd.pop("vm_command")
    exercises = [ex_no_cmd, _exercise("tool_next")]

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_eris_attempt", _attempt_mock()), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
        result = tl.training_start({"restore_every": 1})

    assert result["skipped_tools"] == ["tool_nocmd"]
    assert result["mastered"] == 1  # siguió con tool_next

    mastery = json.loads((tmp_path / "mastery.json").read_text(encoding="utf-8"))
    assert mastery["tool_nocmd"]["skipped"] is True
    assert mastery["tool_nocmd"]["reason"] == "no VM command"
    assert mastery["tool_nocmd"]["mastered"] is False


def test_arbiter_skipped_verdict_skips_exercise(tmp_path):
    """Veredicto 'skipped' (screenshot sin OCR): salta, no quema 50 intentos."""
    exercises = [_exercise("tool_shot")]
    attempts = []

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_eris_attempt", _attempt_mock(log=attempts)), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=999, verdict_on_fail="skipped")):
        result = tl.training_start({"restore_every": 1})

    assert result["skipped_tools"] == ["tool_shot"]
    assert len(attempts) == 1  # no reintenta


def test_snapshot_restored_before_each_exercise(tmp_path):
    """restore_every=1: un restore por ejercicio; la restauración se llama ANTES."""
    exercises = [_exercise("tool_a"), _exercise("tool_b"), _exercise("tool_c")]
    order = []

    def fake_restore():
        order.append("restore")
        return {"ok": True}

    def fake_attempt(exercise, attempt, hint=""):
        order.append(("exec", exercise.get("tool")))
        return {"ok": True, "stdout": "x", "stderr": "", "exit_code": 0,
                "strategy": "comando directo"}

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_restore_snapshot", side_effect=fake_restore), \
         patch.object(tl, "_eris_attempt", side_effect=fake_attempt), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
        result = tl.training_start({"restore_every": 1})

    assert result["mastered"] == 3
    assert order.count("restore") == 3
    # Cada restore precede a su ejecución
    assert order == ["restore", ("exec", "tool_a"), "restore", ("exec", "tool_b"),
                     "restore", ("exec", "tool_c")]


def test_restore_every_n_exercises(tmp_path):
    """restore_every=2: un restore cada 2 ejercicios (modo VM lenta)."""
    exercises = [_exercise("tool_a"), _exercise("tool_b"), _exercise("tool_c"), _exercise("tool_d")]
    restores = []

    def fake_restore():
        restores.append(1)
        return {"ok": True}

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_restore_snapshot", side_effect=fake_restore), \
         patch.object(tl, "_eris_attempt", _attempt_mock()), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
        result = tl.training_start({"restore_every": 2})

    assert result["mastered"] == 4
    assert len(restores) == 2


def test_failed_restore_skips_exercise(tmp_path):
    """Restore fallido: el ejercicio no corre, queda en failed_tools."""
    exercises = [_exercise("tool_a"), _exercise("tool_b")]

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_restore_snapshot", return_value={"ok": False, "msg": "guest no responde"}), \
         patch.object(tl, "_eris_attempt", _attempt_mock()), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
        result = tl.training_start({"restore_every": 1})

    assert result["mastered"] == 0
    assert set(result["failed_tools"]) == {"tool_a", "tool_b"}


def test_eris_attempt_calls_vm_exec_never_host(tmp_path):
    """_eris_attempt ejecuta SOLO via vm_lab.vm_exec con el vm_command del ejercicio."""
    import actions.vm_lab as vm_lab

    captured = {}

    def fake_vm_exec(params):
        captured.update(params)
        return {"ok": True, "stdout": "hola", "stderr": "", "exit_code": 0}

    ex = _exercise("tool_exec", vm_command="ver")
    with patch.object(vm_lab, "vm_exec", side_effect=fake_vm_exec):
        result = tl._eris_attempt(ex, 1)

    assert captured["cmd"] == "ver"  # intento 1: comando directo
    assert result["ok"] is True
    assert result["stdout"] == "hola"
    assert result["strategy"] == "comando directo"

    # Intento 3 con hint: el comando varía
    def fake_vm_exec2(params):
        captured.update(params)
        return {"ok": True, "stdout": "", "stderr": "", "exit_code": 0}

    with patch.object(vm_lab, "vm_exec", side_effect=fake_vm_exec2):
        tl._eris_attempt(ex, 3, hint="cambiar_estrategia_completa")
    assert captured["cmd"] != "ver"


def test_xp_awarded_on_mastery(tmp_path):
    """Dominar una tool otorga XP con bonus real; mastery['xp'] = XP real."""
    exercises = [_exercise("tool_xp", xp_base=10)]

    with _isolated_training(tmp_path, exercises), \
         patch.object(tl, "_eris_attempt", _attempt_mock()), \
         patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
        result = tl.training_start({"restore_every": 1})

    # 1 intento => bonus 50% => 10 * 1.5 = 15 XP (calculado SOLO en training_xp)
    assert result["xp_earned"] == 15

    xp_log = json.loads((tmp_path / "xp_log.json").read_text(encoding="utf-8"))
    assert xp_log["total_xp"] == 15
    assert xp_log["history"][0]["tool"] == "tool_xp"
    assert xp_log["history"][0]["xp"] == 15

    mastery = json.loads((tmp_path / "mastery.json").read_text(encoding="utf-8"))
    assert mastery["tool_xp"]["xp"] == 15  # XP real ganado, no xp_base

    diary = (tmp_path / "diary.md").read_text(encoding="utf-8")
    assert "tool_xp" in diary


def test_next_exercise_advances_after_mastery(tmp_path):
    """Tras dominar tool_a, el siguiente ejercicio que queda es tool_b."""
    exercises = [_exercise("tool_a"), _exercise("tool_b"), _exercise("tool_c")]

    with _isolated_training(tmp_path, exercises):
        nxt = tl.training_next_exercise({})
        assert nxt["exercise"]["tool"] == "tool_a"

        with patch.object(tl, "_eris_attempt", _attempt_mock()), \
             patch.object(tl, "_run_arbiter", _arbiter_mock(pass_on_attempt=1)):
            result = tl.training_start({"group_id": "g01", "restore_every": 1})
        assert result["mastered"] == 3

        nxt2 = tl.training_next_exercise({})
        assert "No hay más ejercicios" in nxt2["message"]

        status = tl.training_status({})
        assert status["tools_mastered"] == 3
        assert status["tools_total"] == 3
        assert status["xp_total"] > 0


# ── 3. Tests unitarios de XP (spec) ──────────────────────────────────────────

def test_xp_add_first_try_bonus(tmp_path):
    """Primer intento: xp_base + bonus del 50% (10 -> 15)."""
    with patch.object(tx, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tx, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tx, "_DIARY_FILE", tmp_path / "diary.md"):
        result = tx.xp_add("tool_bonus", 10, 1)
    assert result["xp_earned"] == 15
    assert result["total_xp"] == 15


def test_xp_add_many_attempts_no_bonus(tmp_path):
    """20 intentos: solo xp_base, sin bonus (10 -> 10)."""
    with patch.object(tx, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tx, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tx, "_DIARY_FILE", tmp_path / "diary.md"):
        result = tx.xp_add("tool_slow", 10, 20)
    assert result["xp_earned"] == 10


def test_achievement_first_tool(tmp_path):
    """Al dominar la primera tool, el logro 'Primera tool dominada' se desbloquea."""
    mastery = {"tool_first": {"mastered": True, "attempts": 5, "xp": 10, "group": "g01"}}
    (tmp_path / "mastery.json").write_text(json.dumps(mastery), encoding="utf-8")
    (tmp_path / "xp_log.json").write_text(
        json.dumps({"total_xp": 10, "level": "Principiante", "achievements": [], "history": []}),
        encoding="utf-8")

    with patch.object(tx, "_XP_FILE", tmp_path / "xp_log.json"), \
         patch.object(tx, "_MASTERY_FILE", tmp_path / "mastery.json"), \
         patch.object(tx, "_DIARY_FILE", tmp_path / "diary.md"):
        new = tx.xp_check_achievements("tool_first")

    assert "Primera tool dominada" in new

    xp_log = json.loads((tmp_path / "xp_log.json").read_text(encoding="utf-8"))
    assert "Primera tool dominada" in xp_log["achievements"]


def test_diary_entry_created(tmp_path):
    """xp_diary_entry escribe la entrada con el formato del diario."""
    with patch.object(tx, "_DIARY_FILE", tmp_path / "diary.md"):
        entry = tx.xp_diary_entry("tool_diary", 3, "Usé la ruta corta y verifiqué con dir.")

    diary = (tmp_path / "diary.md").read_text(encoding="utf-8")
    assert "Dominé tool_diary" in diary
    assert "3 intentos" in diary
    assert "Usé la ruta corta" in diary
    assert entry
