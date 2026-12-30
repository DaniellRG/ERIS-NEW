"""Correlated reversible self-defense watcher for ERIS (S6).

Owner policy (hard constraint):
- Reversible containment actions allowed automatically: ``quarantine_file``,
  ``block_connection``, ``pause_tool``.
- Irreversible actions ALWAYS require explicit owner approval and are never
  executed automatically: ``delete_file``, ``kill_process``, ``modify_own_code``.

Every detection is correlated into a persisted incident with its evidence,
applied reversible responses, pending owner approvals, outcome, bounded lesson,
and owner notification. Learning is strictly bounded and never weakens
``core/permission_gate.py`` or authorizes irreversible actions.
"""
from __future__ import annotations

import ipaddress
import os
import secrets
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from core import own_code, safe_json

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
INCIDENTS_FILE = DATA_DIR / "self_defense_incidents.json"
LESSONS_FILE = DATA_DIR / "self_defense_lessons.json"
PAUSED_FILE = DATA_DIR / "self_defense_paused_tools.json"
BLOCKS_FILE = DATA_DIR / "self_defense_blocks.json"

REVERSIBLE_ACTIONS = frozenset({"quarantine_file", "block_connection", "pause_tool"})
FORBIDDEN_AUTO_ACTIONS = frozenset({"delete_file", "kill_process", "modify_own_code"})
UNPAUSABLE_TOOLS = frozenset({
    "auto_defensa",
    "undo",
    "security_scanner",
    "ransomware_shield",
    "permission_gate",
})

MAX_INCIDENTS = 200
MAX_LESSONS = 50
SUPPRESS_AFTER_UNDO = 2

_LOCK = threading.RLock()
_notifier: Callable[[str], Any] | None = None
_block_fn: Callable[[str], tuple[bool, str]] | None = None
_unblock_fn: Callable[[str], tuple[bool, str]] | None = None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _notify(text: str) -> None:
    cb = _notifier
    if cb is not None:
        try:
            cb(text)
        except Exception:
            pass
        return
    try:
        from core.todo_yo import registrar_novedad
        registrar_novedad(text)
    except Exception:
        pass


def _default_block(ip: str) -> tuple[bool, str]:
    try:
        from actions.active_firewall import active_firewall
        out = active_firewall({"action": "block_ip", "ip": ip, "name": "ERIS_SelfDefense"})
        ok = "bloqueada" in str(out).lower()
        return ok, str(out)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _default_unblock(ip: str) -> tuple[bool, str]:
    try:
        from actions.active_firewall import active_firewall
        out = active_firewall({"action": "unblock_ip", "ip": ip, "name": "ERIS_SelfDefense"})
        out_s = str(out).lower()
        ok = "desbloqueada" in out_s and not out_s.startswith("error")
        return ok, str(out)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def _load_dict(path: Path, default: dict) -> dict:
    data = safe_json.load(path, dict)
    return data if data else dict(default)


def _save_dict(path: Path, data: dict) -> None:
    safe_json.save(path, data)


def _valid_block_ip(target: str) -> tuple[bool, str]:
    try:
        addr = ipaddress.ip_address(str(target).strip())
    except ValueError:
        return False, f"Invalid IP address: {target}"
    if addr.is_loopback or addr.is_unspecified or addr.is_multicast or addr.is_link_local:
        return False, f"Refusing to block protected address: {addr}"
    return True, str(addr)


def _is_own_code_target(target: str) -> bool:
    try:
        resolved = Path(target).resolve()
        base = BASE_DIR.resolve()
        norm_base = os.path.normcase(str(base))
        norm_full = os.path.normcase(str(resolved))
        if norm_full == norm_base or norm_full.startswith(norm_base + os.sep):
            rel = Path(str(resolved)[len(str(base)):].lstrip(os.sep))
            return own_code.is_hers(rel, BASE_DIR)
    except Exception:
        return False
    return False


def _load_lessons() -> list[dict]:
    data = _load_dict(LESSONS_FILE, {"lessons": []})
    items = data.get("lessons")
    return items if isinstance(items, list) else []


def _save_lessons(lessons: list[dict]) -> None:
    _save_dict(LESSONS_FILE, {"lessons": lessons[-MAX_LESSONS:]})


def _record_lesson(
    kind: str,
    pattern_key: str,
    outcome: str,
    summary: str,
    *,
    severity: str = "",
    undone: bool = False,
) -> dict:
    lessons = _load_lessons()
    existing = next((item for item in lessons if item.get("pattern_key") == pattern_key), None)
    now = _now()
    if existing is None:
        existing = {
            "pattern_key": pattern_key,
            "kind": kind,
            "severity": severity or "medium",
            "count": 0,
            "undone_count": 0,
            "suppress_auto": False,
            "last_outcome": outcome,
            "last_seen": now,
            "summary": str(summary)[:240],
        }
        lessons.append(existing)
    existing["kind"] = kind
    if severity == "critical":
        existing["severity"] = "critical"
        existing["suppress_auto"] = False
    elif severity and existing.get("severity") != "critical":
        existing["severity"] = severity
    existing["count"] = int(existing.get("count", 0)) + 1
    existing["last_outcome"] = outcome
    existing["last_seen"] = now
    existing["summary"] = str(summary)[:240]
    if undone:
        existing["undone_count"] = int(existing.get("undone_count", 0)) + 1
        if existing["undone_count"] >= SUPPRESS_AFTER_UNDO and existing.get("severity") != "critical":
            existing["suppress_auto"] = True
    # Keep most recently updated entries within MAX_LESSONS.
    lessons = [item for item in lessons if item is not existing] + [existing]
    _save_lessons(lessons)
    return existing


def _is_auto_suppressed(pattern_key: str, severity: str) -> bool:
    if severity == "critical":
        return False
    lesson = next((item for item in _load_lessons() if item.get("pattern_key") == pattern_key), None)
    return bool(lesson and lesson.get("suppress_auto"))


def _pause_tool(tool_name: str, reason: str, incident_id: str) -> tuple[bool, str, str]:
    name = str(tool_name).strip().lower()
    if not name:
        return False, "skipped", "Empty tool name"
    if name in UNPAUSABLE_TOOLS:
        return False, "skipped", f"Safety tool '{name}' cannot be paused"
    with _LOCK:
        paused = _load_dict(PAUSED_FILE, {"tools": {}})
        tools = paused.setdefault("tools", {})
        tools[name] = {
            "reason": str(reason)[:240],
            "incident_id": incident_id,
            "paused_at": _now(),
        }
        _save_dict(PAUSED_FILE, paused)
    return True, "applied", f"Paused tool '{name}'"


def resume_tool(tool_name: str) -> bool:
    name = str(tool_name).strip().lower()
    with _LOCK:
        paused = _load_dict(PAUSED_FILE, {"tools": {}})
        tools = paused.get("tools") or {}
        if name not in tools:
            return False
        tools.pop(name, None)
        _save_dict(PAUSED_FILE, paused)
        return True


def is_tool_paused(tool_name: str) -> tuple[bool, str]:
    name = str(tool_name).strip().lower()
    if not name or name in UNPAUSABLE_TOOLS:
        return False, ""
    with _LOCK:
        if not PAUSED_FILE.exists():
            return False, ""
        paused = _load_dict(PAUSED_FILE, {"tools": {}})
        entry = (paused.get("tools") or {}).get(name)
        if not isinstance(entry, dict):
            return False, ""
        why = entry.get("reason") or "paused by self-defense watcher"
        inc_id = entry.get("incident_id") or ""
        return True, f"{why} ({inc_id})" if inc_id else why


def _record_block(ip: str, incident_id: str, detail: str) -> None:
    with _LOCK:
        blocks = _load_dict(BLOCKS_FILE, {"ips": {}})
        blocks.setdefault("ips", {})[ip] = {
            "incident_id": incident_id,
            "blocked_at": _now(),
            "detail": str(detail)[:240],
        }
        _save_dict(BLOCKS_FILE, blocks)


def _remove_block(ip: str) -> None:
    with _LOCK:
        blocks = _load_dict(BLOCKS_FILE, {"ips": {}})
        ips = blocks.get("ips") or {}
        if ip in ips:
            ips.pop(ip, None)
            _save_dict(BLOCKS_FILE, blocks)


def _execute_reversible(action: dict, incident_id: str, summary: str) -> dict:
    kind = str(action.get("kind", "")).strip().lower()
    target = str(action.get("target", "")).strip()
    record = {
        "action_id": f"{incident_id}-{secrets.token_hex(3)}",
        "kind": kind,
        "target": target,
        "reversible": True,
        "status": "skipped",
        "detail": "",
        "undo_ref": "",
        "at": _now(),
    }

    if kind == "quarantine_file":
        if not target or _is_own_code_target(target):
            record["detail"] = "Refused to auto-quarantine empty path or ERIS own code"
            return record
        from actions import security_scanner as ss
        result = ss.quarantine_file(target, reason=f"{incident_id}: {summary}")
        if result.get("ok"):
            record["status"] = "applied"
            record["undo_ref"] = result["id"]
            record["detail"] = f"Quarantined to {result['quarantine_path']}"
        else:
            record["status"] = "failed"
            record["detail"] = str(result.get("error") or "quarantine failed")
        return record

    if kind == "block_connection":
        ok_ip, normalized = _valid_block_ip(target)
        if not ok_ip:
            record["detail"] = normalized
            return record
        fn = _block_fn or _default_block
        ok, detail = fn(normalized)
        record["target"] = normalized
        record["status"] = "applied" if ok else "failed"
        record["undo_ref"] = normalized if ok else ""
        record["detail"] = str(detail)[:240]
        if ok:
            _record_block(normalized, incident_id, detail)
        return record

    if kind == "pause_tool":
        ok, status, detail = _pause_tool(target, summary, incident_id)
        record["status"] = status
        record["undo_ref"] = target.strip().lower() if ok else ""
        record["detail"] = detail
        return record

    record["detail"] = f"Unsupported reversible action: {kind}"
    return record


def _undo_action_record(record: dict) -> tuple[bool, str]:
    kind = record.get("kind")
    undo_ref = record.get("undo_ref") or record.get("target") or ""
    if kind == "quarantine_file":
        from actions import security_scanner as ss
        res = ss.restore_quarantined(undo_ref)
        if res.get("ok"):
            return True, f"Restored to {res['restored_to']}"
        return False, str(res.get("error") or "restore failed")
    if kind == "block_connection":
        fn = _unblock_fn or _default_unblock
        ok, detail = fn(undo_ref)
        if ok:
            _remove_block(undo_ref)
        return ok, str(detail)[:240]
    if kind == "pause_tool":
        removed = resume_tool(undo_ref)
        return removed, f"Resumed tool '{undo_ref}'" if removed else f"Tool '{undo_ref}' was not paused"
    return False, f"No undo handler for {kind}"


def handle_detection(
    kind: str,
    severity: str = "medium",
    summary: str = "",
    evidence: list[dict] | None = None,
    responses: list[dict] | None = None,
    pattern_key: str | None = None,
) -> dict:
    """Correlate a security detection with allowed reversible containment and owner reporting."""
    sev = str(severity or "medium").lower()
    if sev not in ("low", "medium", "high", "critical"):
        sev = "medium"
    pat_key = pattern_key or f"{kind}:{sev}"
    requested = list(responses or [])

    with _LOCK:
        store = _load_dict(INCIDENTS_FILE, {"next": 1, "incidents": []})
        inc_num = int(store.get("next", 1))
        incident_id = f"inc-{inc_num}"
        store["next"] = inc_num + 1

        suppressed = _is_auto_suppressed(pat_key, sev)
        initial_records: list[dict] = []
        pending_owner: list[dict] = []
        to_execute: list[dict] = []

        for req in requested:
            action_kind = str(req.get("kind", "")).strip().lower()
            target = str(req.get("target", "")).strip()
            if action_kind in FORBIDDEN_AUTO_ACTIONS or action_kind not in REVERSIBLE_ACTIONS:
                pending_owner.append({
                    "kind": action_kind,
                    "target": target,
                    "reason": "Requires explicit owner approval before execution",
                    "at": _now(),
                })
                continue
            if suppressed:
                initial_records.append({
                    "action_id": f"{incident_id}-{secrets.token_hex(3)}",
                    "kind": action_kind,
                    "target": target,
                    "reversible": True,
                    "status": "skipped",
                    "detail": "Auto-containment suppressed after repeated undo; awaiting owner review",
                    "undo_ref": "",
                    "at": _now(),
                })
                continue
            to_execute.append(req)

        incident = {
            "id": incident_id,
            "created_at": _now(),
            "updated_at": _now(),
            "kind": kind,
            "severity": sev,
            "pattern_key": pat_key,
            "summary": summary or f"{kind} ({sev})",
            "evidence": list(evidence or [])[:50],
            "responses": list(initial_records),
            "pending_owner_approval": pending_owner,
            "outcome": "pending" if to_execute else ("awaiting_owner" if pending_owner else "observed"),
            "reported": False,
        }
        incidents = store.setdefault("incidents", [])
        incidents.append(incident)
        store["incidents"] = incidents[-MAX_INCIDENTS:]
        _save_dict(INCIDENTS_FILE, store)

    # Execute slow or external containment actions outside _LOCK so queries/undo stay responsive.
    executed_records = [_execute_reversible(req, incident_id, summary) for req in to_execute]

    with _LOCK:
        store = _load_dict(INCIDENTS_FILE, {"next": inc_num + 1, "incidents": []})
        all_records = initial_records + executed_records
        has_applied = any(r["status"] == "applied" for r in all_records)
        has_failed = any(r["status"] == "failed" for r in all_records)
        if pending_owner and not has_applied:
            outcome = "awaiting_owner"
        elif has_applied:
            outcome = "contained"
        elif has_failed:
            outcome = "failed"
        else:
            outcome = "observed"

        _record_lesson(kind, pat_key, outcome, summary, severity=sev, undone=False)
        for item in store.get("incidents", []):
            if item.get("id") == incident_id:
                item["responses"] = all_records
                item["outcome"] = outcome
                item["updated_at"] = _now()
                incident = dict(item)
                break
        _save_dict(INCIDENTS_FILE, store)

    msg = _format_report(incident)
    _notify(msg)
    with _LOCK:
        store = _load_dict(INCIDENTS_FILE, {"next": inc_num + 1, "incidents": []})
        for item in store.get("incidents", []):
            if item.get("id") == incident_id:
                item["reported"] = True
                incident["reported"] = True
                break
        _save_dict(INCIDENTS_FILE, store)
    return incident


def undo_incident(target_id: str) -> dict:
    """Undo all applied reversible actions for an incident ID or a specific action ID."""
    tid = str(target_id or "").strip()
    if not tid:
        return {"ok": False, "error": "Missing incident or action id"}
    with _LOCK:
        store = _load_dict(INCIDENTS_FILE, {"next": 1, "incidents": []})
        target_inc = None
        only_action_id = None
        for inc in store.get("incidents", []):
            if inc.get("id") == tid:
                target_inc = inc
                break
            for resp in inc.get("responses", []):
                if resp.get("action_id") == tid:
                    target_inc = inc
                    only_action_id = tid
                    break
            if target_inc is not None:
                break
        if target_inc is None:
            return {"ok": False, "error": f"Incident or action not found: {tid}"}
        incident_id = target_inc["id"]
        to_undo = [
            dict(resp)
            for resp in target_inc.get("responses", [])
            if (not only_action_id or resp.get("action_id") == only_action_id)
            and resp.get("status") == "applied"
        ]

    # Run undo handlers outside _LOCK so slow firewall calls never stall other callers.
    outcomes: dict[str, tuple[bool, str]] = {}
    results = []
    for resp in to_undo:
        ok, detail = _undo_action_record(resp)
        outcomes[resp["action_id"]] = (ok, detail)
        results.append({"action_id": resp["action_id"], "kind": resp["kind"], "ok": ok, "detail": detail})

    any_undone = any(ok for ok, _ in outcomes.values())
    with _LOCK:
        store = _load_dict(INCIDENTS_FILE, {"next": 1, "incidents": []})
        target_inc = next((i for i in store.get("incidents", []) if i.get("id") == incident_id), None)
        if target_inc is None:
            return {"ok": False, "error": f"Incident not found during update: {incident_id}"}
        for resp in target_inc.get("responses", []):
            if resp.get("action_id") not in outcomes:
                continue
            ok, detail = outcomes[resp["action_id"]]
            if ok:
                resp["status"] = "undone"
                resp["undone_at"] = _now()
            resp["undo_detail"] = detail
        if any_undone:
            still_applied = any(r.get("status") == "applied" for r in target_inc.get("responses", []))
            target_inc["outcome"] = "contained" if still_applied else "undone"
            target_inc["updated_at"] = _now()
            _record_lesson(
                target_inc.get("kind", "unknown"),
                target_inc.get("pattern_key", target_inc.get("kind", "unknown")),
                target_inc["outcome"],
                f"Undone by owner: {target_inc.get('summary', '')}",
                undone=True,
            )
        _save_dict(INCIDENTS_FILE, store)

    if any_undone:
        _notify(f"Auto-defensa deshecho ({target_inc['id']}): {len([r for r in results if r['ok']])} acción(es) revertida(s).")
    return {"ok": any_undone, "results": results, "incident": target_inc}


def list_incidents(limit: int = 20) -> list[dict]:
    with _LOCK:
        store = _load_dict(INCIDENTS_FILE, {"next": 1, "incidents": []})
        items = store.get("incidents", [])
        return list(items[-max(1, int(limit)):])


def list_lessons() -> list[dict]:
    with _LOCK:
        return list(_load_lessons())


def list_blocked_connections() -> list[dict]:
    with _LOCK:
        data = _load_dict(BLOCKS_FILE, {"ips": {}})
        return [{"ip": ip, **meta} for ip, meta in (data.get("ips") or {}).items()]


def _format_report(incident: dict) -> str:
    parts = [f"Auto-defensa [{incident['id']}] ({incident['severity']}): {incident['summary']}"]
    applied = [r for r in incident.get("responses", []) if r.get("status") == "applied"]
    if applied:
        parts.append("Contención reversible: " + ", ".join(f"{r['kind']}={r['target']}" for r in applied))
        parts.append(f"Deshacer: auto_defensa action=undo id={incident['id']}")
    pending = incident.get("pending_owner_approval") or []
    if pending:
        parts.append("Requiere aprobación del dueño: " + ", ".join(f"{p['kind']}={p['target']}" for p in pending))
    return " | ".join(parts)
