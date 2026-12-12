"""
training_loop.py -- Motor de entrenamiento autónomo de ERIS.

REGLA DE SEGURIDAD: ninguna tool de ERIS del host se ejecuta como parte del
entrenamiento. Cada ejercicio corre DENTRO de la VM "WINDOWS 11" vía
vm_lab.vm_exec (VBoxManage guestcontrol), usando el campo 'vm_command' del
currículo. Un ejercicio sin vm_command se marca 'skipped: no VM command'.

- Tope de seguridad: 50 intentos, y cada reintento varía el comando
  (delay, cmd /c alternativo) guiado por arbiter_feedback: nunca 50 intentos
  idénticos.
- El snapshot se restaura ANTES de cada ejercicio (o cada N, configurable
  via parámetro restore_every o env ERIS_TRAINING_RESTORE_EVERY).
- mastery.json y xp_log.json se escriben bajo FILE_LOCK (threading global).
- mastery[tool] guarda la estrategia exitosa; mastery[tool]['xp'] guarda el
  XP real ganado (el que devuelve xp_add).
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path

from actions.training_xp import FILE_LOCK, xp_add, xp_check_achievements, xp_diary_entry

# Progreso del entrenamiento visible en el log de ERIS (P4).
_LOG = logging.getLogger("eris.training")

_BASE = Path(__file__).resolve().parent.parent
_MASTERY_FILE = _BASE / "data" / "training" / "mastery.json"
_XP_FILE = _BASE / "data" / "training" / "xp_log.json"
_CURRICULUM_FILE = _BASE / "data" / "training" / "curriculum.json"

# Tope de seguridad anti-bucle-infinito. Cada reintento varía la estrategia
# (delay creciente, cmd /c alternativo) alimentado por arbiter_feedback.
_SAFETY_MAX_ATTEMPTS = 50

# Restore de snapshot antes de cada ejercicio (1) o cada N si es lento.
_RESTORE_EVERY = max(1, int(os.environ.get("ERIS_TRAINING_RESTORE_EVERY", "1")))


def _ex_tool(exercise: dict) -> str | None:
    """El curriculum usa 'tool'; algunos ejercicios viejos usaban 'tool_name'."""
    return exercise.get("tool") or exercise.get("tool_name")


def _run_arbiter(exercise: dict, eris_report: str, attempt: int, vm_stdout=None) -> dict:
    """
    Delega la verificación en el árbitro real (actions.training_arbiter).
    Pasa el stdout REAL capturado de vm_exec: output_contains verifica contra
    eso, jamás contra el reporte de ERIS.
    Retorna el dict del árbitro: passed/verdict/feedback/xp_earned.
    En tests se parchea esta función para no tocar la VM.
    """
    from actions import training_arbiter
    return training_arbiter.arbiter_verify({
        "exercise": exercise,
        "eris_report": eris_report,
        "attempt_number": attempt,
        "vm_stdout": vm_stdout,
    })


# Estado en memoria para la sesión actual
_current_state: dict = {
    "current_group": None,
    "current_exercise": None,
    "running": False,
}


# ── Helpers ──────────────────────────────────────────────────────────────────

def _load_mastery() -> dict:
    try:
        if _MASTERY_FILE.exists():
            data = json.loads(_MASTERY_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def _save_mastery(mastery: dict) -> None:
    _MASTERY_FILE.parent.mkdir(parents=True, exist_ok=True)
    with FILE_LOCK:
        _MASTERY_FILE.write_text(
            json.dumps(mastery, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def _load_curriculum() -> dict | None:
    try:
        if _CURRICULUM_FILE.exists():
            return json.loads(_CURRICULUM_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def _load_xp() -> dict:
    try:
        if _XP_FILE.exists():
            data = json.loads(_XP_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {"total_xp": 0, "level": "Principiante", "achievements": [], "history": []}


def _get_next_unmastered_group(mastery: dict, curriculum: dict) -> dict | None:
    """Retorna el primer grupo con al menos un ejercicio no dominado."""
    for group in curriculum.get("groups", []):
        for exercise in group.get("exercises", []):
            tool = _ex_tool(exercise)
            if not mastery.get(tool, {}).get("mastered"):
                return group
    return None


def _command_variant(base_cmd: str, attempt: int, hint: str = "") -> tuple[str, str]:
    """Varía el comando según el intento y el hint del árbitro.

    Retorna (comando, descripcion_de_estrategia). Intento 1: directo.
    Después: delay creciente y cmd /c alternativo, para que 50 intentos no
    sean 50 comandos idénticos.
    """
    if attempt <= 1:
        return base_cmd, "comando directo"
    delay = min(2 + attempt, 8)
    if hint == "cambiar_estrategia_completa":
        return f'cmd /c "{base_cmd}"', "cmd /c alternativo con requote"
    if attempt % 3 == 2:
        return f"ping -n 2 127.0.0.1 >nul & {base_cmd}", "delay 2s antes del comando"
    if attempt % 3 == 0:
        return f'cmd /c "{base_cmd}"', "cmd /c alternativo"
    return f"ping -n {delay} 127.0.0.1 >nul & {base_cmd}", f"delay {delay}s antes del comando"


def _eris_attempt(exercise: dict, attempt: int, hint: str = "") -> dict:
    """
    EJECUCIÓN REAL del ejercicio, dentro de la VM, vía vm_exec.
    PROHIBIDO llamar tools del host: esta función es el único puente.

    Retorna dict con: skipped (motivo) si no hay vm_command, u
    ok/stdout/stderr/exit_code/strategy de vm_exec.
    """
    from actions import vm_lab

    vm_command = exercise.get("vm_command", "")
    if not vm_command:
        return {"skipped": "no VM command"}

    cmd, strategy = _command_variant(vm_command, attempt, hint)
    timeout = int(exercise.get("vm_timeout", 120))
    result = vm_lab.vm_exec({"cmd": cmd, "timeout": timeout})
    result["strategy"] = strategy
    result["command"] = cmd
    return result


def _restore_snapshot() -> dict:
    """Restaura el snapshot baseline antes de un ejercicio."""
    from actions import vm_lab
    return vm_lab.vm_snapshot_restore({})


def _arbiter_feedback(tool_name: str, attempt: int, error: str) -> str:
    """Genera feedback/estrategia para el intento fallido (árbitro real)."""
    from actions import training_arbiter
    try:
        r = training_arbiter.arbiter_feedback({
            "tool_name": tool_name,
            "attempt_number": attempt,
            "error": error,
        })
        return r.get("strategy_hint", "")
    except Exception:
        return ""


# ── Tools públicas ────────────────────────────────────────────────────────────

def training_start(parameters: dict, player=None) -> dict:
    """
    Arranca el loop de entrenamiento para un grupo del currículo.
    group_id: qué grupo practicar (ej: "g01"), default: el siguiente no dominado.
    restore_every: restaurar snapshot cada N ejercicios (default 1 = antes de
    cada ejercicio; usá 5 si el restore es lento).
    """
    group_id: str | None = parameters.get("group_id")
    try:
        restore_every = max(1, int(parameters.get("restore_every", _RESTORE_EVERY)))
    except (TypeError, ValueError):
        restore_every = _RESTORE_EVERY

    curriculum = _load_curriculum()
    if curriculum is None:
        return {"error": "curriculum.json no encontrado en data/training/"}

    mastery = _load_mastery()
    groups_by_id = {g["id"]: g for g in curriculum.get("groups", [])}

    if group_id:
        group = groups_by_id.get(group_id)
        if not group:
            return {"error": f"Grupo '{group_id}' no existe en el currículo."}
    else:
        group = _get_next_unmastered_group(mastery, curriculum)
        if not group:
            return {"message": "¡Todos los grupos están dominados!"}

    group_id = group["id"]
    _current_state["current_group"] = group_id
    _current_state["running"] = True
    _LOG.info("Entrenamiento: arranca grupo %s (restore_every=%d)", group_id, restore_every)

    start_time = time.time()
    mastered_this_run = 0
    xp_earned_this_run = 0
    failed_tools: list[str] = []
    skipped_tools: list[str] = []
    exercises_run = 0

    for exercise in group.get("exercises", []):
        tool_name = _ex_tool(exercise)

        # Saltar si ya dominada
        if mastery.get(tool_name, {}).get("mastered"):
            continue

        # Restore de snapshot cada N ejercicios (default: antes de cada uno)
        if exercises_run % restore_every == 0:
            rr = _restore_snapshot()
            if not rr.get("ok"):
                failed_tools.append(tool_name)
                _LOG.error("Entrenamiento: '%s' sin correr — snapshot restore falló: %s",
                           tool_name, rr.get("msg"))
                continue

        _LOG.info("Entrenamiento: practico '%s' (grupo %s)", tool_name, group_id)
        _current_state["current_exercise"] = tool_name

        if not exercise.get("vm_command"):
            # Sin comando VM no hay nada ejecutable de forma segura: skipped.
            mastery[tool_name] = {
                "mastered": False,
                "skipped": True,
                "reason": "no VM command",
                "date": datetime.now().isoformat(),
                "group": group_id,
            }
            _save_mastery(mastery)
            skipped_tools.append(tool_name)
            _LOG.warning("Entrenamiento: '%s' marcado skipped: no VM command", tool_name)
            exercises_run += 1
            continue

        attempt = 0
        passed = False
        verdict_skipped = False
        skipped_no_cmd = False
        last_error = ""
        hint = ""
        last_strategy = ""

        while not passed and attempt < _SAFETY_MAX_ATTEMPTS:
            attempt += 1
            # Ejecución REAL en la VM (variando el comando según intento/hint)
            attempt_result = _eris_attempt(exercise, attempt, hint)
            if attempt_result.get("skipped"):
                # No debería llegar acá (ya filtramos arriba), pero por si acaso
                skipped_no_cmd = True
                break
            eris_report = (
                f"Ejercicio '{tool_name}' intento {attempt}: "
                f"exit_code={attempt_result.get('exit_code')}, "
                f"stderr={str(attempt_result.get('stderr'))[:200]}"
            )
            verdict = _run_arbiter(exercise, eris_report, attempt,
                                   vm_stdout=attempt_result.get("stdout"))
            passed = bool(verdict.get("passed"))
            if passed:
                last_strategy = attempt_result.get("strategy", "")
                break
            if verdict.get("verdict") in ("skipped", "pending"):
                # screenshot_check sin OCR / manual: no reintable, saltar
                verdict_skipped = True
                break

            # Fallback: el árbitro rechazó. Alimentar al árbitro con el
            # feedback del intento y variar el comando del próximo intento.
            last_error = str(attempt_result.get("stderr") or verdict.get("feedback") or "")[:300]
            hint = _arbiter_feedback(tool_name, attempt, last_error)

        if verdict_skipped:
            mastery[tool_name] = {
                "mastered": False,
                "skipped": True,
                "reason": "verificación no automatizable (screenshot_check sin OCR)",
                "date": datetime.now().isoformat(),
                "group": group_id,
            }
            _save_mastery(mastery)
            skipped_tools.append(tool_name)
            _LOG.warning("Entrenamiento: '%s' saltado por veredicto del árbitro", tool_name)
            exercises_run += 1
            continue

        if skipped_no_cmd or not passed:
            # Tope alcanzado sin aprobación: no se domina, se sigue.
            failed_tools.append(tool_name)
            _LOG.warning("Entrenamiento: '%s' quedó sin dominar tras %d intentos", tool_name, attempt)
            exercises_run += 1
            continue

        # Dominio logrado
        _LOG.info("Entrenamiento: '%s' dominada en %d intento(s)", tool_name, attempt)
        xp_result = xp_add(tool_name, exercise.get("xp_base", 10), attempt, player)
        xp_earned_this_run += xp_result["xp_earned"]

        new_achievements = xp_check_achievements(tool_name, player)

        with FILE_LOCK:
            mastery[tool_name] = {
                "mastered": True,
                "skipped": False,
                "attempts": attempt,
                "xp": xp_result["xp_earned"],  # XP real ganado (con bonus real)
                "date": datetime.now().isoformat(),
                "group": group_id,
                # La estrategia EXITOSA, no el último fallo
                "strategy": last_strategy or "comando directo",
                "feedback": last_strategy or "comando directo",
            }
            _save_mastery(mastery)

        xp_diary_entry(tool_name, attempt, f"Estrategia exitosa: {last_strategy or 'comando directo'}.", player)

        mastered_this_run += 1
        exercises_run += 1

    elapsed_minutes = round((time.time() - start_time) / 60, 1)
    _current_state["running"] = False
    _current_state["current_exercise"] = None
    _LOG.info(
        "Entrenamiento: fin grupo %s — %d dominadas, %d XP, %s min",
        group_id, mastered_this_run, xp_earned_this_run, elapsed_minutes,
    )

    return {
        "group": group_id,
        "mastered": mastered_this_run,
        "xp_earned": xp_earned_this_run,
        "time_minutes": elapsed_minutes,
        "failed_tools": failed_tools,
        "skipped_tools": skipped_tools,
    }


def training_status(parameters: dict, player=None) -> dict:
    """
    Retorna el estado actual del entrenamiento.
    """
    mastery = _load_mastery()
    xp_data = _load_xp()
    curriculum = _load_curriculum()

    tools_total = 0
    if curriculum:
        for group in curriculum.get("groups", []):
            tools_total += len(group.get("exercises", []))

    tools_mastered = sum(1 for v in mastery.values() if v.get("mastered"))

    return {
        "current_group": _current_state.get("current_group"),
        "tools_mastered": tools_mastered,
        "tools_total": tools_total,
        "xp_total": xp_data.get("total_xp", 0),
        "level": xp_data.get("level", "Principiante"),
        "achievements": xp_data.get("achievements", []),
    }


def training_next_exercise(parameters: dict, player=None) -> dict:
    """
    Avanza al siguiente ejercicio sin dominar y lo retorna.
    """
    mastery = _load_mastery()
    curriculum = _load_curriculum()

    if curriculum is None:
        return {"error": "curriculum.json no encontrado"}

    group_id = _current_state.get("current_group")
    if group_id:
        groups = [g for g in curriculum.get("groups", []) if g["id"] == group_id]
    else:
        groups = curriculum.get("groups", [])

    for group in groups:
        for exercise in group.get("exercises", []):
            tool_name = _ex_tool(exercise)
            if not mastery.get(tool_name, {}).get("mastered"):
                _current_state["current_exercise"] = tool_name
                _current_state["current_group"] = group["id"]
                return {"group": group["id"], "exercise": exercise}

    return {"message": "No hay más ejercicios sin dominar."}


def mastery_summary() -> dict:
    """
    Resumen del dominio para el contexto de ERIS (P4).
    Lee mastery.json, xp_log.json y curriculum.json; nunca lanza.
    """
    mastery = _load_mastery()
    xp_data = _load_xp()
    curriculum = _load_curriculum()

    tools_total = 0
    if curriculum:
        for group in curriculum.get("groups", []):
            tools_total += len(group.get("exercises", []))

    mastered_tools = sorted(t for t, v in mastery.items() if v.get("mastered"))

    return {
        "tools_mastered": len(mastered_tools),
        "tools_total": tools_total,
        "level": xp_data.get("level", "Principiante"),
        "xp_total": xp_data.get("total_xp", 0),
        "mastered_tools": mastered_tools,
    }
