"""reminder: one spoken reminder (core.reminder_engine)."""
from core import reminder_engine


def reminder(parameters: dict, response=None, player=None) -> str:
    params = parameters or {}
    return reminder_engine.add(params.get("message") or params.get("text"), params.get("time") or "")
