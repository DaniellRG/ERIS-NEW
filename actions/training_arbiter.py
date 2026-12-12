"""
actions/training_arbiter.py -- Árbitro de entrenamiento ERIS.
Verifica resultados INDEPENDIENTEMENTE de lo que diga ERIS.
El árbitro nunca cree la palabra de ERIS: chequea los hechos.

Reglas de honestidad:
- output_contains verifica CONTRA el stdout real capturado de vm_exec
  (parámetro `vm_stdout`), nunca contra el reporte de ERIS. Sin stdout real
  => fail, no pass.
- screenshot_check: sin OCR implementado => verdict 'skipped' (no entra en
  loop pending-fail infinito).
- El bonus de XP por primer intento vive SOLO en training_xp.xp_add; el
  árbitro reporta xp_base sin bonus.
"""
from __future__ import annotations

from pathlib import Path

# Import diferido: vm_lab se importa al usarlo para no romper tests sin VirtualBox.
import importlib

_BASE = Path(__file__).resolve().parent.parent
_SCREENSHOTS_DIR = _BASE / "data" / "training" / "screenshots"


def _vm():
    """Carga (o recarga en tests con patch) el módulo actions.vm_lab."""
    return importlib.import_module("actions.vm_lab")


# ─────────────────────────────────────────────────────────────────────────────
# 1. arbiter_verify
# ─────────────────────────────────────────────────────────────────────────────

def arbiter_verify(parameters: dict, player=None) -> dict:
    """Verifica un ejercicio del curriculum contra los hechos de la VM.

    parameters:
      - exercise: dict del ejercicio del curriculum
      - eris_report: string con lo que dice ERIS que hizo (NO usado para aprobar)
      - attempt_number: int, número de intento (default 1)
      - vm_stdout: stdout REAL capturado de vm_exec para output_contains.
        Sin stdout real el veredicto es fail: no se aprueba con el reporte.
    """
    exercise = parameters.get("exercise") or {}
    eris_report = parameters.get("eris_report", "")
    vm_stdout = parameters.get("vm_stdout")
    attempt_number = int(parameters.get("attempt_number", 1))
    method = exercise.get("verify_method", "manual")
    verify_params = exercise.get("verify_params", {})
    xp_base = int(exercise.get("xp_base", 10))

    try:
        if method == "file_exists":
            return _verify_file_exists(exercise, verify_params, attempt_number, xp_base)
        if method == "process_running":
            return _verify_process_running(exercise, verify_params, attempt_number, xp_base)
        if method == "output_contains":
            return _verify_output_contains(exercise, verify_params, vm_stdout, attempt_number, xp_base)
        if method == "screenshot_check":
            return _verify_screenshot(exercise, verify_params, attempt_number, xp_base)
        # manual
        return {
            "passed": False,
            "verdict": "pending",
            "feedback": "Ejercicio de verificación manual: requiere revisión humana.",
            "xp_earned": 0,
        }
    except Exception as e:
        return {
            "passed": False,
            "verdict": "fail",
            "feedback": f"Error del árbitro al verificar: {e}",
            "xp_earned": 0,
        }


def _verify_file_exists(exercise, verify_params, attempt_number, xp_base):
    path = verify_params.get("path", "")
    result = _vm().vm_file_exists({"path": path})
    exists = bool(result.get("exists"))
    return {
        "passed": exists,
        "verdict": "pass" if exists else "fail",
        "feedback": (
            f"Verificado: {path} existe. Reporte de ERIS ignorado, el archivo está."
            if exists else
            f"Verificado: {path} NO existe. Lo que dijo ERIS no cambia el hecho. "
            f"El archivo tiene que crearse de verdad en la VM."
        ),
        "xp_earned": _xp(exists, xp_base),
    }


def _verify_process_running(exercise, verify_params, attempt_number, xp_base):
    process_name = verify_params.get("process_name", "")
    result = _vm().vm_process_running({"process_name": process_name})
    running = bool(result.get("running"))
    return {
        "passed": running,
        "verdict": "pass" if running else "fail",
        "feedback": (
            f"Verificado: el proceso '{process_name}' está corriendo (pid={result.get('pid')})."
            if running else
            f"Verificado: el proceso '{process_name}' NO está corriendo en la VM. "
            f"Hay que lanzarlo de verdad y esperar a que arranque."
        ),
        "xp_earned": _xp(running, xp_base),
    }


def _verify_output_contains(exercise, verify_params, vm_stdout, attempt_number, xp_base):
    keyword = str(verify_params.get("keyword", "")).lower()
    # Solo stdout REAL capturado de vm_exec. El reporte de ERIS (eris_report)
    # y el stdout estático del currículo NO cuentan: aprobar con ellos sería
    # aprobar sin tocar la VM.
    if vm_stdout is None or not str(vm_stdout).strip():
        return {
            "passed": False,
            "verdict": "fail",
            "feedback": (
                "Sin stdout real de vm_exec no hay nada que verificar: fail. "
                "El reporte de ERIS no reemplaza la salida del comando."
            ),
            "xp_earned": 0,
        }
    text = str(vm_stdout).lower()
    if keyword and keyword in text:
        return {
            "passed": True,
            "verdict": "pass",
            "feedback": f"Verificado contra stdout real de la VM: contiene '{keyword}'.",
            "xp_earned": _xp(True, xp_base),
        }
    return {
        "passed": False,
        "verdict": "fail",
        "feedback": f"El stdout real de la VM NO contiene '{keyword}'.",
        "xp_earned": 0,
    }


def _verify_screenshot(exercise=None, verify_params=None, attempt_number=1, xp_base=10):
    # Sin OCR no hay forma honesta de aprobar: skipped, para que el loop
    # pase al siguiente ejercicio en vez de reintentar sin esperanza.
    return {
        "passed": False,
        "verdict": "skipped",
        "feedback": (
            "screenshot_check sin OCR implementado: ejercicio saltado. "
            "shortcut: falta OCR sobre el PNG; agregar cuando haya tesseract en el host."
        ),
        "xp_earned": 0,
    }


def _screenshot():
    try:
        result = _vm().vm_screenshot({})
        path = result.get("path") or result.get("file") or result.get("screenshot")
        if path and Path(path).exists():
            return str(path)
        if isinstance(result, dict) and result.get("ok") is False:
            return None
    except Exception:
        pass
    return None


def _xp(passed: bool, xp_base: int) -> int:
    """XP reportado por el árbitro: xp_base si pasó, 0 si no.
    Sin bonus: el bonus de primer intento lo calcula SOLO training_xp.xp_add."""
    return xp_base if passed else 0


# ─────────────────────────────────────────────────────────────────────────────
# 2. arbiter_feedback
# ─────────────────────────────────────────────────────────────────────────────

def arbiter_feedback(parameters: dict, player=None) -> dict:
    """Genera feedback para que ERIS cambie de estrategia según el intento.

    parameters:
      - tool_name: nombre de la tool
      - attempt_number: número de intento
      - error: string con el error
    """
    tool_name = parameters.get("tool_name", "")
    attempt = int(parameters.get("attempt_number", 1))
    error = str(parameters.get("error", ""))

    if attempt <= 3:
        feedback = (
            f"El intento {attempt} con {tool_name} falló. "
            f"Intentá otro método para lograr lo mismo."
        )
        strategy_hint = "probar_una_tool_diferente"
    elif attempt <= 10:
        feedback = (
            f"Ya van {attempt} intentos con {tool_name} y sigue fallando. "
            f"Esta estrategia no funciona, buscá una diferente."
        )
        strategy_hint = "cambiar_estrategia_completa"
    else:
        feedback = (
            f"{attempt} intentos fallidos con {tool_name}. "
            f"Analizá desde cero qué podría estar fallando."
        )
        strategy_hint = "diagnostico_desde_cero"

    if error:
        feedback += f" Último error: {error[:300]}"

    return {"feedback": feedback, "strategy_hint": strategy_hint}
