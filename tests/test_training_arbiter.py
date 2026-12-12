"""
tests/test_training_arbiter.py -- Árbitro de entrenamiento (contratos P5).
Corre con: .venv/Scripts/python.exe -m pytest tests/test_training_arbiter.py -q --tb=short

output_contains verifica CONTRA el stdout real de vm_exec (vm_stdout),
nunca contra el reporte de ERIS. Sin stdout real = fail.
"""
from unittest.mock import MagicMock, patch


_EXERCISE_FILE = {
    "tool": "file_api",
    "description": "Crear eris_test.txt en %TEMP% del guest",
    "vm_command": "echo hola> %TEMP%\\eris_test.txt",
    "verify_method": "file_exists",
    "verify_params": {"path": "C:\\Users\\eris\\AppData\\Local\\Temp\\eris_test.txt"},
    "max_attempts": 50,
    "xp_base": 10,
    "xp_bonus_first_try": 5,
}

_EXERCISE_OUTPUT = {
    "tool": "system_reader",
    "description": "ver",
    "vm_command": "ver",
    "verify_method": "output_contains",
    "verify_params": {"keyword": "windows"},
    "max_attempts": 50,
    "xp_base": 20,
    "xp_bonus_first_try": 10,
}


def _mock_vm(exists=True):
    vm = MagicMock()
    vm.vm_file_exists = MagicMock(return_value={"exists": exists})
    vm.vm_process_running = MagicMock(return_value={"running": False, "pid": None})
    vm.vm_screenshot = MagicMock(return_value={"ok": False})
    return vm


def test_verify_file_exists_pass():
    """vm_file_exists -> exists=True => passed=True y xp_base ganado."""
    from actions.training_arbiter import arbiter_verify

    with patch("actions.training_arbiter._vm", return_value=_mock_vm(exists=True)):
        result = arbiter_verify({"exercise": _EXERCISE_FILE, "eris_report": "listo"})

    assert result["passed"] is True
    assert result["verdict"] == "pass"
    assert result["xp_earned"] == 10  # xp_base, sin bonus (el bonus vive en training_xp)
    assert "eris_test.txt" in result["feedback"]


def test_verify_file_exists_fail():
    """vm_file_exists -> exists=False => passed=False, xp_earned=0."""
    from actions.training_arbiter import arbiter_verify

    with patch("actions.training_arbiter._vm", return_value=_mock_vm(exists=False)):
        result = arbiter_verify({"exercise": _EXERCISE_FILE, "eris_report": "listo"})

    assert result["passed"] is False
    assert result["verdict"] == "fail"
    assert result["xp_earned"] == 0


def test_output_contains_against_real_stdout():
    """vm_stdout real con la keyword => pass."""
    from actions.training_arbiter import arbiter_verify

    with patch("actions.training_arbiter._vm", return_value=_mock_vm()):
        result = arbiter_verify({
            "exercise": _EXERCISE_OUTPUT,
            "eris_report": "",
            "vm_stdout": "Microsoft Windows [Versión 10.0.26100.1]",
        })

    assert result["passed"] is True
    assert result["verdict"] == "pass"
    assert "stdout real" in result["feedback"]


def test_output_contains_fails_without_stdout():
    """Sin vm_stdout: fail, aunque el reporte de ERIS tenga la keyword."""
    from actions.training_arbiter import arbiter_verify

    with patch("actions.training_arbiter._vm", return_value=_mock_vm()):
        result = arbiter_verify({
            "exercise": _EXERCISE_OUTPUT,
            "eris_report": "windows windows windows, lo logré",
            "vm_stdout": None,
        })

    assert result["passed"] is False
    assert result["verdict"] == "fail"
    assert result["xp_earned"] == 0


def test_output_contains_fails_on_wrong_stdout():
    """stdout real SIN la keyword => fail (no screenshot pending)."""
    from actions.training_arbiter import arbiter_verify

    with patch("actions.training_arbiter._vm", return_value=_mock_vm()):
        result = arbiter_verify({
            "exercise": _EXERCISE_OUTPUT,
            "eris_report": "windows",
            "vm_stdout": "comando no reconocido",
        })

    assert result["passed"] is False
    assert result["verdict"] == "fail"


def test_screenshot_check_returns_skipped():
    """screenshot_check sin OCR => verdict 'skipped', no pending ni loop."""
    from actions.training_arbiter import arbiter_verify

    ex = dict(_EXERCISE_FILE, verify_method="screenshot_check",
              verify_params={"expected_text": "Google"})
    with patch("actions.training_arbiter._vm", return_value=_mock_vm()):
        result = arbiter_verify({"exercise": ex, "eris_report": "x", "vm_stdout": ""})

    assert result["verdict"] == "skipped"
    assert result["passed"] is False
    assert result["xp_earned"] == 0


def test_verify_manual_pending():
    """verify_method manual => verdict pending, xp 0."""
    from actions.training_arbiter import arbiter_verify

    ex = dict(_EXERCISE_FILE, verify_method="manual")
    with patch("actions.training_arbiter._vm", return_value=_mock_vm()):
        result = arbiter_verify({"exercise": ex, "eris_report": "x"})

    assert result["verdict"] == "pending"
    assert result["xp_earned"] == 0


def test_no_doubled_xp_bonus():
    """El árbitro NO agrega bonus de primer intento: solo xp_base."""
    from actions.training_arbiter import arbiter_verify, _xp

    assert _xp(True, 10) == 10
    assert _xp(False, 10) == 0
    with patch("actions.training_arbiter._vm", return_value=_mock_vm(exists=True)):
        result = arbiter_verify({"exercise": _EXERCISE_FILE, "eris_report": "x", "attempt_number": 1})
    assert result["xp_earned"] == 10  # NO 15: el bonus vive solo en training_xp.xp_add


def test_feedback_early_attempts():
    """Intento 2 => feedback de primer tipo ('otro método')."""
    from actions.training_arbiter import arbiter_feedback

    result = arbiter_feedback({
        "tool_name": "file_api",
        "attempt_number": 2,
        "error": "FileNotFoundError",
    })

    assert "otro método" in result["feedback"]
    assert result["strategy_hint"] == "probar_una_tool_diferente"


def test_feedback_mid_attempts():
    """Intento 7 => feedback del medio ('estrategia diferente')."""
    from actions.training_arbiter import arbiter_feedback

    result = arbiter_feedback({
        "tool_name": "browser",
        "attempt_number": 7,
        "error": "",
    })

    assert "estrategia" in result["feedback"]
    assert result["strategy_hint"] == "cambiar_estrategia_completa"


def test_feedback_late_attempts():
    """Intento 15 => feedback de tercer tipo ('desde cero')."""
    from actions.training_arbiter import arbiter_feedback

    result = arbiter_feedback({
        "tool_name": "file_api",
        "attempt_number": 15,
        "error": "PermissionError",
    })

    assert "desde cero" in result["feedback"]
    assert result["strategy_hint"] == "diagnostico_desde_cero"
