"""unattended_tasks: leave ERIS a list of tasks to finish while the owner is away.

Actions:
  add   — queue `goals` (one per line or a JSON list), optional `workspace`,
          and start working on them in the background.
  list  — the queue with each task's state.
  start — resume the queue (e.g. after a restart).
"""
from __future__ import annotations

import json

from core import unattended_runner as runner


def _goals(value) -> list[str]:
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        text = str(value or "").strip()
        items = None
        if text.startswith("["):
            try:
                parsed = json.loads(text)
                items = [str(v) for v in parsed] if isinstance(parsed, list) else None
            except ValueError:
                items = None
        if items is None:
            items = text.splitlines()
    return [g.strip() for g in items if g.strip()]


def _list() -> str:
    tasks = runner.list_tasks()
    if not tasks:
        return "No hay tareas desatendidas."
    lines = [f"Tareas desatendidas ({len(tasks)})" +
             (" — trabajando" if runner.is_running() else "") + ":"]
    for t in tasks[-30:]:
        lines.append(f"  [{t['id']}] {t['state']}: {t['goal'][:80]}")
    return "\n".join(lines)


def unattended_tasks(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "list").strip().lower()
    if action == "add":
        goals = _goals(params.get("goals") or params.get("goal"))
        if not goals:
            return "Error: 'goals' vacío (una tarea por línea o una lista JSON)."
        added = runner.add_tasks(goals, params.get("workspace") or None)
        runner.start()
        return (f"Anoté {len(added)} tareas y empiezo a trabajar en ellas sin pedirte "
                "permiso para continuar; lo delicado queda pendiente para tu vuelta.\n"
                + "\n".join(f"  [{t['id']}] {t['goal'][:80]}" for t in added))
    if action == "start":
        resumed = runner.start_if_pending()
        return "Retomé la cola de tareas." if resumed else "No hay tareas en cola (o ya estoy trabajando)."
    if action in ("list", "status"):
        return _list()
    return f"Acción desconocida: {action}. Disponibles: add, list, start"
