"""task_scheduler: scheduled notices in natural language (core.reminder_engine).

She says the task at its time. No command is run: that is what `rutinas`,
`unattended_tasks` and `maintenance` are for, behind the permission gate.
"""
from core import reminder_engine

_BY_TYPE = {"daily": "todos los días", "weekly": "cada semana", "interval": ""}


def _when(params: dict) -> str:
    if params.get("schedule"):
        return str(params["schedule"])
    if params.get("minutes"):
        return f"{params['minutes']} minutos"
    if params.get("interval_seconds"):
        return f"cada {params['interval_seconds']} segundos"
    return _BY_TYPE.get(str(params.get("task_type") or "").lower(), "")


def task_scheduler(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "list").lower()
    ident = params.get("task_id") or params.get("name") or params.get("description") or ""
    if action in ("add", "create", "reminder", "recurring"):
        text = params.get("description") or params.get("name") or params.get("command") or ""
        try:
            runs = int(params.get("max_runs") or 0)
        except (TypeError, ValueError):
            runs = 0
        return reminder_engine.add(text, _when(params), name=params.get("name") or "", runs=runs)
    if action in ("list", "active", "due", "history"):
        return reminder_engine.listing()
    if action in ("pause", "resume"):
        return reminder_engine.change(ident, action)
    if action in ("remove", "cancel", "delete", "mark_done"):
        return reminder_engine.change(ident, "remove")
    return "Acciones: add, list, pause, resume, remove"
