"""gui_train — ERIS trains on a graded GUI exercise in a lab VM.

One exercise per run: restore a clean snapshot, run the optional setup, let
computer_use pursue the visual goal, then judge the result with a command
inside the VM (core.lab_check). On failure it keeps the lesson and retries,
feeding every lesson into the next computer_use so the eyes change strategy.
Nothing counts as done unless the in-VM check proves it. Runs are recorded in
memory/gui_training.json.
"""
from __future__ import annotations

import ast
import json
import threading
import time
from pathlib import Path

from core.agent_architecture import _run_tool
from core.lab_check import check_task
from core import gui_curriculum as gc
from core import gui_memory as gm
from core import gui_prepare as gp

try:
    from actions.training_xp import xp_add
except Exception:  # pragma: no cover - xp is best-effort
    xp_add = None  # type: ignore[assignment]

_XP_BY_TIER = {"facil": 10, "medio": 20, "dificil": 35, "extra": 50}

_BASE = Path(__file__).resolve().parent.parent
_LOG_PATH = _BASE / "memory" / "gui_training.json"
_LOG_LOCK = threading.Lock()
_LOG_KEEP = 200


def _as_dict(result) -> dict:
    if isinstance(result, dict):
        return result
    text = str(result)
    for parse in (json.loads, ast.literal_eval):
        try:
            value = parse(text)
            if isinstance(value, dict):
                return value
        except Exception:
            continue
    return {"ok": False, "stdout": "", "stderr": text, "exit_code": -1}


def _record(entry: dict) -> None:
    with _LOG_LOCK:
        try:
            data = json.loads(_LOG_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                data = []
        except Exception:
            data = []
        data.append(entry)
        _LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _LOG_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data[-_LOG_KEEP:], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(_LOG_PATH)


def _load_runs() -> list:
    try:
        data = json.loads(_LOG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _award_xp(exercise: dict, attempts: int, player=None) -> int:
    if xp_add is None:
        return 0
    try:
        base = _XP_BY_TIER.get(exercise.get("tier"), 10)
        result = xp_add(exercise["id"], base, attempts, player)
        return int((result or {}).get("xp_earned", 0)) if isinstance(result, dict) else 0
    except Exception:
        return 0


def _where_is(ex: dict, vm: str, player=None) -> str:
    """After a failed save: where the file really went and the exact path to
    type in the Save As box, as a lesson line."""
    cmd = gc.locate_command(ex)
    if not cmd:
        return ""
    out = _as_dict(_run_tool("vm_exec", {"vm": vm, "cmd": cmd, "timeout": 60}, player))
    lines = [p.strip() for p in str(out.get("stdout") or "").splitlines() if p.strip()]
    target = next((ln[len("TARGET="):] for ln in lines if ln.startswith("TARGET=")), "")
    paths = [ln for ln in lines if not ln.startswith("TARGET=")][:5]
    aim = (f" En Guardar como escribí la ruta completa {target} en el cuadro del nombre y apretá Enter."
           if target else " En Guardar como, mirá la carpeta de destino antes de guardar.")
    if target and any(p.lower() == target.lower() for p in paths):
        return (f"El archivo {ex['file']} está en el lugar correcto ({target}) pero no tiene lo que pide "
                "el objetivo: escribí el contenido antes de guardar, y en Guardar como elegí en Tipo el "
                "formato del nombre (Texto para .txt, Texto CSV para .csv) y confirmá 'Usar formato Texto' "
                "si LibreOffice lo pregunta.")
    if paths:
        return f"El archivo {ex['file']} quedó en: {', '.join(paths)}, no donde pedía el objetivo." + aim
    return f"No apareció {ex['file']} en ninguna carpeta del usuario: no se guardó o quedó con otro nombre." + aim


def _resolve(params: dict):
    """The exercise to run: by id, or the first one matching os (+ tier). Str = error."""
    ex_id = str(params.get("exercise") or params.get("id") or "").strip()
    if ex_id:
        ex = gc.get(ex_id)
        return ex if ex else f"Error: no existe el ejercicio '{ex_id}'."
    os_ = str(params.get("os") or "").strip().lower() or None
    tier = str(params.get("tier") or "").strip().lower() or None
    if os_ is None and tier is None:
        return "Error: falta 'exercise' (id) o al menos 'os' (windows/kali) y opcional 'tier'."
    try:
        matches = gc.exercises(os=os_, tier=tier)
    except ValueError as e:
        return f"Error: {e}"
    return matches[0] if matches else f"Error: no hay ejercicios para os={os_}, tier={tier}."


def gui_train(parameters: dict = None, player=None) -> str:
    """Train on one graded GUI exercise until its in-VM check passes or attempts run out."""
    params = parameters or {}
    ex = _resolve(params)
    if isinstance(ex, str):
        return ex
    vm = ex["os"]  # "windows" or "kali"
    if gp.busy(vm):
        return (f"La VM {vm} se está preparando en segundo plano (instalando una app). "
                "Esperá a que termine: te aviso y ahí entrenamos.")
    prepared = gp.ready_snapshot(vm, gp.bundle_of(ex)) if ex.get("install") else None
    # A prepared copy already has the app: no internet needed.
    default_net = "internet" if ex.get("install") and not prepared else "aislada"
    network = str(params.get("network") or default_net).strip().lower()
    from actions.vm_lab import _network_mode
    network = _network_mode({"network": network})
    if network is None:
        return "Error: red desconocida. Usá network='aislada' (por defecto) o 'internet'."
    max_attempts = max(1, min(int(params.get("max_attempts") or 3), 10))
    keep_running = bool(params.get("keep_running"))

    lessons = list(gm.seed_lessons(ex["id"], _load_runs()))
    outcome, passed, attempt, xp = "", False, 0, 0
    started = time.time()
    try:
        for attempt in range(1, max_attempts + 1):
            restore = {"vm": vm, "network": network}
            if prepared:
                restore["snapshot"] = prepared
            restored = _as_dict(_run_tool("vm_snapshot_restore", restore, player))
            if not restored.get("ok"):
                outcome = f"No pude preparar la VM: {restored.get('msg') or restored.get('stderr') or restored}"
                attempt -= 1
                break
            if ex.get("app_check"):
                chk = _as_dict(_run_tool("vm_exec", {"vm": vm, "cmd": ex["app_check"], "timeout": 60}, player))
                if chk.get("exit_code") != 0 and ex.get("install"):
                    _run_tool("vm_exec", {"vm": vm, "cmd": ex["install"], "timeout": 1200}, player)
                    chk = _as_dict(_run_tool("vm_exec", {"vm": vm, "cmd": ex["app_check"], "timeout": 60}, player))
                if chk.get("exit_code") != 0:
                    outcome = (f"No pude dejar {ex['app']} instalada en la VM; sin eso no puedo entrenar "
                               "este ejercicio.")
                    attempt -= 1
                    break
            if ex.get("setup"):
                _run_tool("vm_exec", {"vm": vm, "cmd": ex["setup"], "timeout": 60}, player)
            cu_out = str(_run_tool("computer_use",
                                   {"vm": vm, "goal": ex["goal"], "max_steps": ex["max_steps"],
                                    "lessons": list(lessons)}, player))
            verdict = check_task(vm, ex["check"], ex.get("expect", ""), runner=_run_tool, player=player)
            if verdict["passed"]:
                passed = True
                xp = _award_xp(ex, attempt, player)
                outcome = f"Logrado '{ex['id']}' en el intento {attempt} de {max_attempts}."
                break
            if gm.is_outage(cu_out):
                continue  # the vision service failed, not ERIS: nothing to learn
            where = _where_is(ex, vm, player)
            lessons.append(f"- Intento {attempt}: el chequeo falló ({verdict['feedback']}) "
                           + (f"{where} " if where else "")
                           + f"Lo que hizo ERIS: {cu_out[:200]}")
        else:
            outcome = f"No logré '{ex['id']}' en {max_attempts} intentos."
    finally:
        if not keep_running:
            _run_tool("vm_power_off", {"vm": vm}, player)

    _record({"exercise": ex["id"], "os": ex["os"], "tier": ex["tier"], "app": ex["app"],
             "goal": ex["goal"], "check": ex["check"], "network": network, "passed": passed,
             "attempts": attempt, "lessons": lessons, "xp": xp, "prepared": prepared or "",
             "seconds": round(time.time() - started), "at": time.strftime("%Y-%m-%d %H:%M:%S")})
    lines = [outcome]
    if passed and xp:
        lines.append(f"+{xp} XP.")
    if not passed and lessons:
        lines.append("Lo que pasó:\n" + "\n".join(lessons))
    return "\n".join(lines)


_STATUS_WORDS = {"ready": "lista", "preparing": "preparándose", "failed": "falló",
                 "interrupted": "interrumpida (ERIS se reinició; volvé a prepararla)"}


def gui_prepare_app(parameters: dict = None, player=None) -> str:
    """Install the app an exercise needs once, in the background, and keep the
    VM as a ready copy; or report how the preparations are going."""
    params = parameters or {}
    if str(params.get("action") or "start").strip().lower() == "status":
        rows = gp.status()
        if not rows:
            return "No hay apps preparadas todavía."
        return "\n".join(
            f"- {r['app']} en {r['vm']}: {_STATUS_WORDS.get(r['status'], r['status'])}"
            + (f" ({r['error']})" if r["error"] and r["status"] == "failed" else "")
            for r in rows)
    ex = _resolve(params)
    if isinstance(ex, str):
        return ex
    if not ex.get("install"):
        return f"'{ex['id']}' no necesita preparar nada: {ex['app']} ya viene en la VM."
    vm, bundle = ex["os"], gp.bundle_of(ex)
    if gp.ready_snapshot(vm, bundle) and not params.get("force"):
        return (f"{bundle} ya está lista en la VM {vm}: los entrenamientos arrancan con la app "
                "instalada. Usá force=true para volver a prepararla.")
    return gp.start(vm, bundle, ex["install"], ex["app_check"], runner=_run_tool, player=player)


def gui_training_report(parameters: dict = None, player=None) -> str:
    """A recap of ERIS's GUI training, optionally for one day (YYYY-MM-DD)."""
    params = parameters or {}
    day = str(params.get("day") or "").strip() or None
    return gm.summarize(_load_runs(), day)
