"""reminders: add, list, remove, pause and resume (core.reminder_engine)."""
from core import reminder_engine


def reminders(parameters: dict, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "list").lower()
    text = params.get("text") or params.get("message") or ""
    ident = params.get("id") or text
    if action in ("add", "create", "crear", "agregar"):
        return reminder_engine.add(text, params.get("time") or params.get("duration") or "")
    if action in ("list", "listar", "mostrar"):
        return reminder_engine.listing()
    if action in ("remove", "delete", "cancel", "cancelar", "eliminar"):
        return reminder_engine.change(ident, "remove")
    if action in ("pause", "pausar", "resume", "reanudar"):
        return reminder_engine.change(ident, "pause" if action.startswith("pau") else "resume")
    if action in ("clear", "limpiar"):
        return reminder_engine.clear()
    return "Acciones: add, list, remove, pause, resume, clear"
