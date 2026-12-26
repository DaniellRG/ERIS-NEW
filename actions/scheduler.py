"""scheduler: timed notices (core.reminder_engine)."""
from core import reminder_engine


def scheduler(parameters: dict, player=None, speak=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "add").lower()
    ident = params.get("task_id") or params.get("id") or params.get("name") or ""
    text = params.get("message") or params.get("task") or ""
    if action in ("add", "schedule"):
        when = params.get("time") or params.get("when") or params.get("delay") or ""
        return reminder_engine.add(text or ident, when, name=ident)
    if action in ("remove", "delete", "cancel"):
        return reminder_engine.change(ident or text, "remove")
    if action == "list":
        return reminder_engine.listing()
    if action == "clear":
        return reminder_engine.clear()
    return "Acciones: add, remove, list, clear"


def start_runner(player=None, speak=None) -> None:
    """Arm the stored reminders at startup."""
    reminder_engine.start()
