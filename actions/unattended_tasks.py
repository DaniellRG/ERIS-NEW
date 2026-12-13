"""unattended_tasks: leave ERIS a list of tasks to finish while the owner is away.

Actions:
  add   — queue `goals` (one per line or a JSON list), optional `workspace`
          and `done_when` (how each task knows it is done), and start
          working on them in the background.
  list  — the queue with each task's state.
  start — resume the queue (e.g. after a restart).
  report — per-task summary for the owner's return: done (evidence), waiting
           for their OK (what, why, how to approve), failed (real reason).
  approve / reject — decide a pending action by `id`. Approve runs the kept
           call through the permission gate; never from an unattended run.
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


_LABELS = {"completed": "HECHA", "waiting_for_user": "ESPERA TU OK", "failed": "FALLÓ",
           "blocked": "BLOQUEADA", "queued": "en cola", "running": "trabajando"}


def _evidence(rec: dict) -> str:
    from core.agent_architecture import _last_runs
    parts = []
    tools = sorted({c["tool"] for c in rec.get("tools_called", [])
                    if c.get("outcome") == "ok" and not c.get("delegated")})
    if tools:
        parts.append("herramientas " + ", ".join(tools))
    runs = _last_runs({"checks": rec.get("checks", [])})
    if runs:
        parts.append("verificaciones: " + "; ".join(
            f"{k}: {'pasó' if r['passed'] else 'falló'}" for k, r in runs.items()))
    if rec.get("artifacts_changed"):
        parts.append("archivos: " + ", ".join(rec["artifacts_changed"][:8]))
    # The workspace diff can include other tasks' changes: show it only when
    # this run changed files itself.
    stat = ((rec.get("diff") or {}).get("stat") or "").strip().splitlines()
    if stat and rec.get("artifacts_changed"):
        parts.append("diff: " + stat[-1].strip())
    return "; ".join(parts) or "sin evidencia registrada"


def _reason(task: dict) -> str:
    for line in str(task.get("result") or "").splitlines():
        if line.startswith("Sin verificar:"):
            return line.split(":", 1)[1].strip()
    tail = [l for l in str(task.get("result") or "").splitlines() if l.strip()]
    return tail[-1][:300] if tail else "sin detalle"


def _short(text, limit: int = 300) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "…"


def _report() -> str:
    from core import pending_decisions
    from core.agent_architecture import _load_loops
    tasks = runner.list_tasks()
    if not tasks:
        return "No hay tareas desatendidas."
    loops = _load_loops()
    counts = {"done": 0, "waiting": 0, "failed": 0, "other": 0}
    body = []
    for t in tasks[-30:]:
        state = t.get("state", "queued")
        rec = loops.get(t.get("loop_id") or "") or {}
        body.append(f"- {t['goal'][:100]} — {_LABELS.get(state, state)}")
        if state == "completed":
            counts["done"] += 1
            body.append(f"    evidencia: {_evidence(rec)}")
        elif state == "waiting_for_user":
            counts["waiting"] += 1
            for p in pending_decisions.list_open(t.get("loop_id")):
                body.append(f"    pendiente [{p['id']}]: {p['tool']} {_short(p['params'])} — {p['reason']}")
                body.append(f"    para aprobar: unattended_tasks action=approve id={p['id']} "
                            f"(o decime 'aprobá {p['id']}'); para descartar: action=reject id={p['id']}")
            for alt in rec.get("alternatives", []):
                if alt.get("choice"):
                    body.append(f"    alternativa elegida: {alt['choice']}")
            if rec:
                body.append(f"    hecho mientras tanto: {_evidence(rec)}")
            # Waiting can also hide steps that failed: say what is unverified.
            body.append(f"    sin verificar: {_reason(t)}")
        elif state in ("failed", "blocked"):
            counts["failed"] += 1
            body.append(f"    motivo: {_reason(t)}")
        else:
            counts["other"] += 1
    head = (f"Informe de tus tareas: {counts['done']} hechas, {counts['waiting']} esperan tu OK, "
            f"{counts['failed']} fallaron, {counts['other']} sin terminar"
            + (" (sigo trabajando)" if runner.is_running() else ""))
    return "\n".join([head] + body)


def _decide(pid: str, approve: bool) -> str:
    import json as _json
    from core import pending_decisions
    from core.permission_gate import is_unattended
    pending = next((p for p in pending_decisions.list_open() if p["id"] == pid), None)
    if pending is None:
        return f"Error: no hay una acción pendiente con id '{pid}'."
    if is_unattended():
        return ("Error: una tarea desatendida no puede aprobar ni descartar acciones "
                "pendientes; eso lo decide el dueño.")
    if not approve:
        pending_decisions.resolve(pid, "rejected")
        return f"Acción {pid} descartada: {pending['tool']} {_short(pending['params'])}"
    try:
        args = _json.loads(pending["params"])
    except ValueError:
        return f"Error: no pude recuperar los parámetros de {pid}; hacelo a mano: {pending['params']}"
    from core.agent_architecture import _run_tool, _tool_outcome
    result = _run_tool(pending["tool"], args)
    if _tool_outcome(result) != "ok":
        # Still open: the owner can retry once whatever refused it is fixed.
        return (f"La acción {pid} ({pending['tool']}) no se ejecutó; sigue pendiente. "
                f"Resultado: {result}")
    pending_decisions.resolve(pid, "approved")
    return f"Aprobada {pid} ({pending['tool']}). Resultado: {result}"


def unattended_tasks(parameters: dict = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "list").strip().lower()
    if action == "add":
        from core.permission_gate import is_unattended
        if is_unattended():
            # Queuing more unattended work is the owner's call, not the run's.
            return "Error: una tarea desatendida no puede encolar más tareas desatendidas."
        goals = _goals(params.get("goals") or params.get("goal"))
        if not goals:
            return "Error: 'goals' vacío (una tarea por línea o una lista JSON)."
        done_when = str(params.get("done_when") or "").strip() or None
        added = runner.add_tasks(goals, params.get("workspace") or None, done_when)
        runner.start()
        criterion = (f"Cada una termina cuando: {added[0]['done_when']}.\n"
                     if added and added[0]["done_when"] else "")
        return (f"Anoté {len(added)} tareas y empiezo a trabajar en ellas sin pedirte "
                "permiso para continuar; lo delicado queda pendiente para tu vuelta.\n"
                + criterion
                + "\n".join(f"  [{t['id']}] {t['goal'][:80]}" for t in added))
    if action == "start":
        resumed = runner.start_if_pending()
        return "Retomé la cola de tareas." if resumed else "No hay tareas en cola (o ya estoy trabajando)."
    if action in ("list", "status"):
        return _list()
    if action in ("report", "informe"):
        return _report()
    if action in ("approve", "reject"):
        pid = str(params.get("id") or "").strip()
        if not pid:
            return "Error: falta 'id' de la acción pendiente."
        return _decide(pid, action == "approve")
    return f"Acción desconocida: {action}. Disponibles: add, list, start, report, approve, reject"
