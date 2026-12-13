"""Decisions kept for the owner's return.

An unattended run never waits for an answer: a delicate action the
permission gate would not run on its own is recorded here (what, why, which
task) and the run continues. The owner reviews them when back.

Store: `memory/pending_decisions.json`, a list of
{id, task_id, goal, step, tool, params, reason, status, created, resolved}
with status open | approved | rejected. Writes are serialized by a lock and
replace the file atomically. The size cap only drops resolved entries: an
open decision is never lost.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PENDING_FILE = BASE / "memory" / "pending_decisions.json"
MAX_ENTRIES = 200
_LOCK = threading.Lock()


def _load() -> list[dict]:
    try:
        data = json.loads(PENDING_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _capped(entries: list[dict]) -> list[dict]:
    """Keep every open entry; drop the oldest resolved ones past MAX_ENTRIES."""
    extra = len(entries) - MAX_ENTRIES
    if extra <= 0:
        return entries
    kept = []
    for e in entries:
        if extra > 0 and e.get("status") != "open":
            extra -= 1
            continue
        kept.append(e)
    return kept


def _save(entries: list[dict]) -> None:
    PENDING_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(PENDING_FILE.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(_capped(entries), fh, indent=2, ensure_ascii=False)
        os.replace(tmp, PENDING_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _key(task_id: str, tool: str, params_text: str) -> str:
    return hashlib.sha256(f"{task_id}|{tool}|{params_text}".encode("utf-8")).hexdigest()[:12]


def add(task_id: str, step, tool: str, params, reason: str, goal: str = "") -> str:
    """Record a decision for the owner; the same open call is kept once."""
    # The full call is kept: approve re-runs exactly what was deferred.
    params_text = json.dumps(params, ensure_ascii=False, sort_keys=True, default=str)
    pid = _key(str(task_id), tool, params_text)
    with _LOCK:
        entries = _load()
        if any(e.get("id") == pid and e.get("status") == "open" for e in entries):
            return pid
        entries.append({"id": pid, "task_id": str(task_id), "goal": goal[:200], "step": step,
                        "tool": tool, "params": params_text, "reason": str(reason)[:300],
                        "status": "open", "created": datetime.now().isoformat(),
                        "resolved": None})
        _save(entries)
    return pid


def list_open(task_id: str | None = None) -> list[dict]:
    return [e for e in _load() if e.get("status") == "open"
            and (task_id is None or e.get("task_id") == str(task_id))]


def resolve(pid: str, status: str) -> bool:
    """Mark an open decision approved or rejected. False if it is not open."""
    if status not in ("approved", "rejected"):
        raise ValueError("status must be approved or rejected")
    with _LOCK:
        entries = _load()
        for e in entries:
            if e.get("id") == pid and e.get("status") == "open":
                e["status"] = status
                e["resolved"] = datetime.now().isoformat()
                _save(entries)
                return True
    return False
