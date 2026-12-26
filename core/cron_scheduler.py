"""cron_scheduler: hourly, daily and weekly notices (core.reminder_engine).

It used to store jobs that nothing ever fired. She says the job at its time;
no command is run.
"""
from __future__ import annotations

import json

from core import reminder_engine


def _public(entry: dict) -> dict:
    return {k: entry.get(k) for k in ("id", "name", "text", "trigger_at", "repeat", "paused")}


def cron_scheduler_tool(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "status").lower()
    name = str(params.get("name") or "")
    if action == "status":
        return json.dumps({"jobs": len(reminder_engine.active())})
    if action == "add":
        schedule = str(params.get("schedule") or "daily").lower()
        when = schedule if schedule == "hourly" else f"{schedule} a las {params.get('time') or '09:00'}"
        return reminder_engine.add(name or params.get("command"), when, name=name)
    if action in ("list", "check_due"):
        return json.dumps({"jobs": [_public(r) for r in reminder_engine.active()]}, ensure_ascii=False)
    if action == "remove":
        return reminder_engine.change(name, "remove")
    return "Acciones: status, add, list, remove"
