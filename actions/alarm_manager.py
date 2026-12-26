"""alarm_manager: alarms and timers with sound and voice (core.reminder_engine)."""
from core import reminder_engine


def _seconds(params: dict) -> int:
    total = 0
    for key, size in (("seconds", 1), ("minutes", 60)):
        try:
            total += int(float(params.get(key) or 0)) * size
        except (TypeError, ValueError):
            pass
    return total


def alarm_manager(parameters: dict, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "list").lower()
    name = str(params.get("name") or params.get("label") or params.get("alarm_id") or "")
    if action in ("set", "set_alarm", "set_timer"):
        seconds = _seconds(params)
        when = params.get("time") or (f"{seconds} segundos" if seconds else "")
        return reminder_engine.add(params.get("message") or name or "se cumplió el tiempo", when, "alarm", name)
    if action == "cancel":
        return reminder_engine.change(name, "remove")
    if action == "snooze":
        return reminder_engine.snooze(name, max(1, _seconds(params) // 60) if _seconds(params) else 5)
    if action == "list":
        return reminder_engine.listing("alarm")
    if action == "clear":
        return reminder_engine.clear("alarm")
    return "Acciones: set_alarm, set_timer, list, cancel, snooze"
