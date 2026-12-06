"""
Sistema de pendientes inteligente para ERIS.
Reglas:
- ERIS nunca arranca una tarea pendiente sin avisarle al usuario primero.
- Al inicio de sesión (o cuando el usuario pregunta), ERIS avisa qué hay pendiente.
- El usuario puede: retomar, eliminar, pedir detalle, o ignorar.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

_BASE = Path(__file__).resolve().parent.parent
_PENDING_FILE = _BASE / "data" / "pending_tasks.json"


def _load() -> list:
    try:
        if _PENDING_FILE.exists():
            raw = _PENDING_FILE.read_text(encoding="utf-8").strip()
            if not raw or raw == "{}":
                return []
            data = json.loads(raw)
            if isinstance(data, list):
                return data
    except Exception:
        pass
    return []


def _save(tasks: list) -> None:
    _PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
    _PENDING_FILE.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding="utf-8")


def _pending_only(tasks: list) -> list:
    return [t for t in tasks if t.get("status") == "pending"]


def _resolve_task(tasks: list, params: dict) -> tuple[int, dict] | tuple[None, None]:
    """Devuelve (índice_en_lista_completa, tarea) a partir de id o index."""
    task_id = params.get("id")
    index = params.get("index")

    if task_id:
        for i, t in enumerate(tasks):
            if t.get("id") == task_id:
                return i, t

    if index is not None:
        # index es 1-based sobre las tareas pendientes
        pending = [(i, t) for i, t in enumerate(tasks) if t.get("status") == "pending"]
        try:
            idx = int(index) - 1
            if 0 <= idx < len(pending):
                return pending[idx]
        except (ValueError, TypeError):
            pass

    return None, None


# ── API pública ────────────────────────────────────────────────────────────────

def pending_add(parameters: dict, player=None) -> str:
    task_text = parameters.get("task", "").strip()
    if not task_text:
        return "Error: falta el parámetro 'task'."

    context = parameters.get("context", "")
    date = parameters.get("date") or datetime.now().isoformat()

    tasks = _load()
    entry = {
        "id": str(uuid.uuid4()),
        "task": task_text,
        "context": context,
        "date": date,
        "status": "pending",
    }
    tasks.append(entry)
    _save(tasks)
    return f"Tarea guardada: \"{task_text}\"."


def pending_list(parameters: dict, player=None) -> str:
    tasks = _load()
    pending = _pending_only(tasks)
    if not pending:
        return "No tenés tareas pendientes."

    lines = [f"Tenés {len(pending)} tarea(s) pendiente(s):"]
    for i, t in enumerate(pending, 1):
        try:
            date_str = datetime.fromisoformat(t["date"]).strftime("%d/%m %H:%M")
        except Exception:
            date_str = t.get("date", "")[:10]
        lines.append(f"{i}. [{date_str}] {t['task']}")
    return "\n".join(lines)


def pending_get(parameters: dict, player=None) -> str:
    tasks = _load()
    _, task = _resolve_task(tasks, parameters)
    if task is None:
        return "No encontré esa tarea. Usá 'id' o 'index'."

    try:
        date_str = datetime.fromisoformat(task["date"]).strftime("%d/%m/%Y %H:%M")
    except Exception:
        date_str = task.get("date", "")

    lines = [
        f"Tarea: {task['task']}",
        f"Fecha: {date_str}",
        f"Estado: {task.get('status', 'pending')}",
        f"Contexto: {task.get('context') or '(sin contexto guardado)'}",
    ]
    return "\n".join(lines)


def pending_delete(parameters: dict, player=None) -> str:
    tasks = _load()

    # Soporte para date como "hoy", "ayer", índice o ISO
    date_param = parameters.get("date")
    if date_param and not parameters.get("id") and parameters.get("index") is None:
        date_lower = str(date_param).lower().strip()
        from datetime import date as _date, timedelta
        today = _date.today()
        if date_lower in ("hoy", "today"):
            target_date = today.isoformat()
        elif date_lower in ("ayer", "yesterday"):
            target_date = (today - timedelta(days=1)).isoformat()
        else:
            target_date = date_lower[:10]  # primeros 10 chars = YYYY-MM-DD

        matched = []
        for i, t in enumerate(tasks):
            if t.get("status") == "pending" and t.get("date", "")[:10] == target_date:
                matched.append(i)

        if not matched:
            return f"No encontré tareas pendientes del {target_date}."
        for i in matched:
            tasks[i]["status"] = "done"
        _save(tasks)
        return f"{len(matched)} tarea(s) marcada(s) como listas (fecha: {target_date})."

    idx, task = _resolve_task(tasks, parameters)
    if task is None:
        return "No encontré esa tarea. Usá 'id', 'index' o 'date'."

    tasks[idx]["status"] = "done"
    _save(tasks)
    return f"Tarea completada: \"{task['task']}\"."


def pending_resume(parameters: dict, player=None) -> str:
    tasks = _load()
    idx, task = _resolve_task(tasks, parameters)
    if task is None:
        return "No encontré esa tarea. Usá 'id' o 'index'."

    tasks[idx]["status"] = "active"
    _save(tasks)

    context = task.get("context") or "No tengo contexto guardado de esta tarea."
    try:
        date_str = datetime.fromisoformat(task["date"]).strftime("%d/%m/%Y")
    except Exception:
        date_str = task.get("date", "")[:10]

    return (
        f"Claro, te cuento: estábamos trabajando en \"{task['task']}\" "
        f"(guardado el {date_str}).\n"
        f"Contexto: {context}"
    )
