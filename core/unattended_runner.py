"""Unattended task queue: the owner leaves tasks, ERIS works through them.

Each task is one `agent_loop` run with `unattended=True`: the gate never asks,
delicate actions are kept as pending decisions, and the next task starts when
the previous one ends, whatever its outcome. One daemon thread runs the queue;
tasks persist in `memory/unattended_tasks.json` so a restart resumes them
(a task left `running` by a crash is queued again, at most `MAX_ATTEMPTS`).

Task: {id, goal, workspace, done_when, state, attempts, loop_id, created,
started, finished, result}. state: queued | running | completed | failed | blocked |
waiting_for_user.
"""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path

log = logging.getLogger(__name__)

BASE = Path(__file__).resolve().parent.parent
TASKS_FILE = BASE / "memory" / "unattended_tasks.json"
MAX_ATTEMPTS = 2
MAX_TASKS = 200
FINAL_STATES = ("completed", "failed", "blocked", "waiting_for_user")
_LOOP_ID = re.compile(r"Agente \[([^\]]+)\]")

_LOCK = threading.Lock()          # the tasks file
_THREAD_LOCK = threading.Lock()   # the runner thread
_thread: threading.Thread | None = None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _load() -> list[dict]:
    try:
        data = json.loads(TASKS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _capped(tasks: list[dict]) -> list[dict]:
    """Keep every queued or running task; drop the oldest finished ones past MAX_TASKS."""
    extra = len(tasks) - MAX_TASKS
    if extra <= 0:
        return tasks
    kept = []
    for t in tasks:
        if extra > 0 and t.get("state") not in ("queued", "running"):
            extra -= 1
            continue
        kept.append(t)
    return kept


def _save(tasks: list[dict]) -> None:
    TASKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(TASKS_FILE.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(_capped(tasks), fh, indent=2, ensure_ascii=False)
        os.replace(tmp, TASKS_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _update(task_id: str, **fields) -> None:
    with _LOCK:
        tasks = _load()
        for task in tasks:
            if task["id"] == task_id:
                task.update(fields)
        _save(tasks)


def add_tasks(goals: list[str], workspace: str | None = None,
              done_when: str | None = None) -> list[dict]:
    """Queue goals in order. Empty goals are ignored. `done_when` (how the
    agent knows a task is done) applies to every goal of this call."""
    done_when = (done_when or "").strip()[:500] or None
    new = [{"id": uuid.uuid4().hex[:10], "goal": g.strip(), "workspace": workspace or None,
            "done_when": done_when,
            "state": "queued", "attempts": 0, "loop_id": None, "created": _now(),
            "started": None, "finished": None, "result": ""}
           for g in goals if isinstance(g, str) and g.strip()]
    if new:
        with _LOCK:
            _save(_load() + new)
    return new


def list_tasks() -> list[dict]:
    return _load()


def recover_interrupted() -> int:
    """Queue again tasks a crash left `running`; fail them after MAX_ATTEMPTS."""
    changed = 0
    with _LOCK:
        tasks = _load()
        for task in tasks:
            if task.get("state") == "running":
                changed += 1
                if task.get("attempts", 0) >= MAX_ATTEMPTS:
                    task.update(state="failed", finished=_now(),
                                result=f"interrumpida {task['attempts']} veces (reinicio de ERIS)")
                else:
                    task["state"] = "queued"
        if changed:
            _save(tasks)
    return changed


def _claim_next() -> dict | None:
    with _LOCK:
        tasks = _load()
        for task in tasks:
            if task.get("state") == "queued":
                task.update(state="running", started=_now(),
                            attempts=task.get("attempts", 0) + 1)
                _save(tasks)
                return dict(task)
    return None


def _has_queued() -> bool:
    return any(t.get("state") == "queued" for t in _load())


def _run_task(goal: str, workspace: str | None, done_when: str | None = None) -> str:
    from core.agent_architecture import agent_loop
    from core.permission_gate import unattended_mode
    params = {"action": "run", "goal": goal}
    if workspace:
        params["workspace"] = workspace
    if done_when:
        params["done_when"] = done_when
    with unattended_mode():
        return agent_loop(params)


def _loop_state(loop_id: str | None) -> str | None:
    if not loop_id:
        return None
    try:
        from core.agent_architecture import _load_loops
        return (_load_loops().get(loop_id) or {}).get("state")
    except Exception:
        return None


def run_pending() -> int:
    """Run queued tasks one after another until none is left. Returns how many ran."""
    ran = 0
    while True:
        task = _claim_next()
        if task is None:
            return ran
        ran += 1
        try:
            output = str(_run_task(task["goal"], task.get("workspace"), task.get("done_when")))
        except Exception as exc:
            log.exception("unattended task %s crashed", task["id"])
            _update(task["id"], state="failed", finished=_now(),
                    result=f"error: {type(exc).__name__}: {exc}"[:1500])
            continue
        match = _LOOP_ID.search(output)
        loop_id = match.group(1) if match else None
        state = _loop_state(loop_id)
        if state not in FINAL_STATES:
            # No record (agent_loop refused to start, e.g. a missing workspace).
            state = "failed"
        _update(task["id"], state=state, loop_id=loop_id, finished=_now(),
                result=output[-1500:])


def _worker() -> None:
    global _thread
    while True:
        try:
            run_pending()
        except Exception:
            log.exception("unattended runner stopped by an error")
        with _THREAD_LOCK:
            if not _has_queued():
                _thread = None
                return


def start() -> bool:
    """Start the runner thread unless it is already running."""
    global _thread
    with _THREAD_LOCK:
        if _thread is not None and _thread.is_alive():
            return False
        _thread = threading.Thread(target=_worker, name="eris-unattended", daemon=True)
        _thread.start()
        return True


def is_running() -> bool:
    return _thread is not None and _thread.is_alive()


def start_if_pending() -> bool:
    """At startup: resume what a restart interrupted, then run the queue."""
    recover_interrupted()
    return start() if _has_queued() else False
