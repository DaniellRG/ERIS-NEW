"""Skill proposals from mature instincts (idea adapted from task-observer).

When an instinct matures (confidence >= MATURE_CONF and hits >= MATURE_HITS,
see `core.instincts`), ERIS drafts a SKILL.md with the instinct's evidence and
keeps it pending under `<instincts store>/skill_proposals/<id>.json`. Nothing
is installed until the owner approves it; approval installs it into
`skills/user_created/<slug>/` through `skill_manage create`. A rejected or
approved proposal is never proposed again.

Successful ``agent_loop`` runs (eris-foundations S9) are proposed the same way:
a completed run with at least ``RUN_MIN_STEPS`` steps and ``RUN_MIN_TOOLS``
different tools that worked becomes ``run-<task_id>``, with its goal, its steps
and the tools that worked. A run whose goal is close to an earlier run proposal
(any status) is skipped, and at most ``RUN_MAX_PER_REFRESH`` are drafted at once.

Lessons from watching other AIs work (``core.ai_watch``, kind ``ai_lesson``)
arrive through ``add_lesson``: same pending state, same owner approval.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import unicodedata
from pathlib import Path
from typing import Any, Optional

from core import instincts as _inst

_LOCK = threading.RLock()
_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")
_TEXT_MAX = 400
_EVIDENCE_MAX = 10
RUN_MIN_STEPS = 2
RUN_MIN_TOOLS = 2
RUN_MAX_PER_REFRESH = 3
RUN_SIMILAR = 0.6  # word overlap that counts as the same kind of task


def _load_runs() -> dict:
    """agent_loop records by id (read only)."""
    from core.agent_architecture import _load_loops
    return _load_loops()


def _dir() -> Path:
    return _inst._store_dir() / "skill_proposals"


def _path(pid: str) -> Optional[Path]:
    if not isinstance(pid, str) or not _ID_RE.match(pid) or pid.startswith("."):
        return None
    return _dir() / f"{pid}.json"


def _clean(value: Any, limit: int = _TEXT_MAX) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def _words(text: str) -> list[str]:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return [w for w in re.findall(r"[a-z0-9]+", ascii_text.lower())
            if len(w) > 2 and w not in _inst._STOPWORDS]


def _default_slug(instinct: dict) -> str:
    words = _words(str(instinct.get("action", "")))[:5]
    slug = "instinto-" + "-".join(words) if words else ""
    slug = slug[:60].rstrip("-")
    if not _SLUG_RE.match(slug):
        slug = "instinto-" + re.sub(r"[^a-z0-9]", "", str(instinct.get("id", "")).lower())[-12:]
    return slug


def _render(slug: str, proposal: dict) -> str:
    if proposal.get("kind") == "agent_run":
        return _render_run(slug, proposal)
    if proposal.get("kind") == "ai_lesson":
        return _render_lesson(slug, proposal)
    trigger, action = proposal["trigger"], proposal["action"]
    tags: list[str] = []
    for word in _words(f"{trigger} {action}"):
        if word not in tags:
            tags.append(word)
    description = _clean(f"Instinto aprendido de las correcciones del dueño: {trigger} -> {action}", 240)
    evidence = proposal.get("evidence") or []
    lines = [
        "---",
        f"name: {slug}",
        f"description: {json.dumps(description, ensure_ascii=False)}",
        f"tags: [{', '.join(['instinto', *tags[:6]])}]",
        "---",
        f"# {slug}",
        "",
        "## Cuándo usarla",
        trigger,
        "",
        "## Qué hacer",
        action,
        "",
        "## Evidencia",
        *([f"- {e}" for e in evidence] or ["- (sin notas)"]),
        "",
        (f"Propuesta por ERIS desde el instinto {proposal['instinct_id']} "
         f"(confianza {proposal['confidence']:.1f}, {proposal['hits']} confirmaciones); "
         "instalada solo con aprobación del dueño."),
        "",
    ]
    return "\n".join(lines)


def _load(pid: str) -> Optional[dict]:
    path = _path(pid)
    if path is None or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception as exc:
        _inst._log(f"skill_proposals: no se pudo leer {path.name}: {exc}")
        return None


def _save(proposal: dict) -> None:
    path = _path(proposal["id"])
    if path is None:
        raise ValueError("id de propuesta inválido")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(proposal, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _ok_tools(run: dict) -> list[str]:
    tools: list[str] = []
    for call in run.get("tools_called") or []:
        if (isinstance(call, dict) and call.get("outcome") == "ok" and not call.get("delegated")
                and call.get("tool") and call["tool"] not in tools):
            tools.append(str(call["tool"]))
    return tools


def _similar(a: str, b: str) -> bool:
    wa, wb = set(_words(a)), set(_words(b))
    if not wa or not wb:
        return False
    return len(wa & wb) / len(wa | wb) >= RUN_SIMILAR


def _render_run(slug: str, proposal: dict) -> str:
    tags: list[str] = []
    for word in _words(proposal["trigger"]):
        if word not in tags:
            tags.append(word)
    description = _clean(f"Cómo resolví antes: {proposal['trigger']}", 240)
    lines = [
        "---",
        f"name: {slug}",
        f"description: {json.dumps(description, ensure_ascii=False)}",
        f"tags: [{', '.join(['tarea-resuelta', *tags[:6]])}]",
        "---",
        f"# {slug}",
        "",
        "## Cuándo usarla",
        f"Cuando el pedido se parezca a: {proposal['trigger']}",
        "",
        "## Pasos que funcionaron",
        *[f"{i}. {s}" for i, s in enumerate(proposal.get("steps") or [], 1)],
        "",
        "## Herramientas que funcionaron",
        ", ".join(proposal.get("tools") or []) or "(ninguna)",
        "",
    ]
    if proposal.get("done_when"):
        lines += ["## Cómo saber que terminó", proposal["done_when"], ""]
    lines += [
        "## Evidencia",
        f"- Tarea {proposal['run_id']} ({proposal.get('run_date', '')}) terminó completa.",
        "",
        "Propuesta por ERIS desde una tarea que terminó bien; instalada solo con aprobación del dueño.",
        "",
    ]
    return "\n".join(lines)


def _run_slug(goal: str, run_id: str) -> str:
    words = _words(goal)[:5]
    slug = ("tarea-" + "-".join(words))[:60].rstrip("-") if words else ""
    if not _SLUG_RE.match(slug):
        slug = "tarea-" + re.sub(r"[^a-z0-9]", "", run_id.lower())[-12:]
    return slug


def _refresh_runs() -> list[dict]:
    """Draft proposals from successful agent_loop runs; never raises."""
    try:
        runs = _load_runs() or {}
    except Exception as exc:
        _inst._log(f"skill_proposals: no pude leer las tareas del agente: {exc}")
        return []
    records = list(runs.values()) if isinstance(runs, dict) else list(runs)
    known = [p for p in list_proposals() if p.get("kind") == "agent_run"]
    created: list[dict] = []
    for run in records:
        if len(created) >= RUN_MAX_PER_REFRESH:
            break
        if not isinstance(run, dict) or run.get("state") != "completed":
            continue
        run_id = re.sub(r"[^A-Za-z0-9_.-]", "", str(run.get("task_id") or run.get("id") or ""))[:70]
        goal = _clean(run.get("goal"))
        steps = [_clean(s.get("description"), 240) for s in run.get("plan") or []
                 if isinstance(s, dict) and s.get("description")]
        tools = _ok_tools(run)
        if (not run_id or not goal or len(steps) < RUN_MIN_STEPS
                or len(tools) < RUN_MIN_TOOLS):
            continue
        pid = f"run-{run_id}"
        path = _path(pid)
        if path is None or path.exists() or any(_similar(goal, p.get("trigger", "")) for p in known):
            continue
        proposal = {
            "id": pid, "kind": "agent_run", "run_id": run_id, "status": "pending",
            "created": _inst._now_iso(), "run_date": str(run.get("created", ""))[:10],
            "trigger": goal, "action": f"{len(steps)} pasos con {', '.join(tools[:4])}",
            "steps": steps[:12], "tools": tools[:10],
            "done_when": _clean(run.get("done_when")) if run.get("done_when") else "",
        }
        proposal["slug"] = _run_slug(goal, run_id)
        proposal["content"] = _render(proposal["slug"], proposal)
        try:
            _save(proposal)
        except Exception as exc:
            _inst._log(f"skill_proposals: no se pudo proponer {pid}: {exc}")
            continue
        known.append(proposal)
        created.append(proposal)
    return created


def _render_lesson(slug: str, proposal: dict) -> str:
    tags: list[str] = []
    for word in _words(proposal["trigger"]):
        if word not in tags:
            tags.append(word)
    description = _clean(f"Aprendido mirando a {proposal['source']}: {proposal['trigger']}", 240)
    lines = [
        "---",
        f"name: {slug}",
        f"description: {json.dumps(description, ensure_ascii=False)}",
        f"tags: [{', '.join(['aprendido', *tags[:6]])}]",
        "---",
        f"# {slug}",
        "",
        "## Cuándo usarla",
        proposal["trigger"],
        "",
        "## Pasos que funcionaron",
        *[f"{i}. {s}" for i, s in enumerate(proposal.get("steps") or [], 1)],
        "",
    ]
    if proposal.get("action"):
        lines += ["## Por qué", proposal["action"], ""]
    lines += [
        "## Evidencia",
        f"- Lo vi hacer a {proposal['source']} en una sesión del {proposal.get('run_date') or '?'}.",
        "",
        "Propuesta por ERIS mirando cómo trabaja otra IA en esta PC; instalada solo con aprobación del dueño.",
        "",
    ]
    return "\n".join(lines)


def _lesson_slug(trigger: str, pid: str) -> str:
    words = [w for w in _words(trigger) if w not in ("cuando", "redacted", "usuario", "email")][:5]
    slug = ("aprendido-" + "-".join(words))[:60].rstrip("-") if words else ""
    if not _SLUG_RE.match(slug):
        slug = "aprendido-" + pid[-12:]
    return slug


def add_lesson(trigger: str, steps: list, why: str = "", source: str = "", date: str = "") -> Optional[dict]:
    """Stage a lesson seen in another AI's session as a pending proposal.

    None when it is malformed, already proposed, or close to an earlier lesson
    (any status). Nothing is installed until the owner approves it."""
    from core.ai_watch import redact  # every caller's text is scrubbed again here
    trigger = _clean(redact(trigger))
    steps = [_clean(redact(s), 240) for s in steps or [] if str(s or "").strip()][:12]
    why, source, date = redact(why), redact(source), redact(date)
    if len(trigger) < 8 or not steps:
        return None
    pid = "ai-" + hashlib.sha1(trigger.lower().encode("utf-8")).hexdigest()[:12]
    with _LOCK:
        path = _path(pid)
        known = [p for p in list_proposals() if p.get("kind") == "ai_lesson"]
        if path is None or path.exists() or any(_similar(trigger, p.get("trigger", "")) for p in known):
            return None
        proposal = {
            "id": pid, "kind": "ai_lesson", "status": "pending", "created": _inst._now_iso(),
            "run_date": _clean(date, 10), "source": _clean(source, 40) or "otra IA",
            "trigger": trigger, "action": _clean(why), "steps": steps,
        }
        proposal["slug"] = _lesson_slug(trigger, pid)
        proposal["content"] = _render(proposal["slug"], proposal)
        try:
            _save(proposal)
        except Exception as exc:
            _inst._log(f"skill_proposals: no se pudo proponer {pid}: {exc}")
            return None
        return proposal


def refresh() -> list[dict]:
    """Stage a pending proposal for every mature active instinct without one,
    and for successful agent_loop runs (see module docstring)."""
    created: list[dict] = []
    with _LOCK:
        for instinct in _inst.list_instincts(scope=None):
            pid = str(instinct.get("id", ""))
            path = _path(pid)
            if not instinct.get("mature") or path is None or path.exists():
                continue
            trigger = _clean(instinct.get("trigger"))
            action = _clean(instinct.get("action"))
            if not trigger or not action:
                continue
            try:
                proposal = _draft(pid, trigger, action, instinct)
                _save(proposal)
            except Exception as exc:
                _inst._log(f"skill_proposals: no se pudo proponer {pid}: {exc}")
                continue
            created.append(proposal)
        created.extend(_refresh_runs())
    return created


def _draft(pid: str, trigger: str, action: str, instinct: dict) -> dict:
    """Build one pending proposal; raises on malformed instinct data."""
    evidence = [
        _clean(f"{e.get('ts', '')} ({e.get('kind', '')}): {e.get('note', '')}".strip(), 240)
        for e in (instinct.get("evidence") or [])[-_EVIDENCE_MAX:]
        if isinstance(e, dict)
    ]
    proposal = {
        "id": pid,
        "instinct_id": pid,
        "status": "pending",
        "created": _inst._now_iso(),
        "trigger": trigger,
        "action": action,
        "confidence": float(instinct.get("confidence", 0)),
        "hits": int(instinct.get("hits", 0)),
        "evidence": evidence,
    }
    proposal["slug"] = _default_slug(instinct)
    proposal["content"] = _render(proposal["slug"], proposal)
    return proposal


def list_proposals(status: Optional[str] = None) -> list[dict]:
    folder = _dir()
    if not folder.exists():
        return []
    out = [p for f in sorted(folder.glob("*.json")) if (p := _load(f.stem))]
    if status:
        out = [p for p in out if p.get("status") == status]
    return sorted(out, key=lambda p: str(p.get("created", "")), reverse=True)


def get_proposal(pid: str) -> Optional[dict]:
    return _load(pid)


def approve(pid: str, name: str = "") -> str:
    """Install a pending proposal as a user skill. Only the owner calls this."""
    with _LOCK:
        proposal = _load(pid)
        if proposal is None:
            return f"No se pudo aprobar: no existe la propuesta '{pid}'."
        if proposal.get("status") != "pending":
            return f"La propuesta '{pid}' ya fue {proposal.get('status')}."
        slug = proposal["slug"]
        content = proposal["content"]
        if name:
            slug = str(name).strip().lower().replace(" ", "-")
            if not _SLUG_RE.match(slug):
                return (f"No se pudo aprobar: '{name}' no es un nombre válido "
                        "(minúsculas, números y guiones).")
            content = _render(slug, proposal)
        from skills import skill_registry
        try:
            result = skill_registry.skill_manage({"action": "create", "name": slug, "content": content})
        except Exception as exc:
            result = f"{type(exc).__name__}: {exc}"
        if not str(result).startswith(f"Skill '{slug}' creada"):
            return f"No se pudo instalar la propuesta '{pid}': {result}"
        proposal.update(status="approved", slug=slug, content=content, decided=_inst._now_iso())
        try:
            _save(proposal)
        except Exception as exc:
            _inst._log(f"skill_proposals: {pid} instalada pero sin guardar su estado: {exc}")
        return f"Skill '{slug}' instalada desde la propuesta '{pid}'."


def reject(pid: str) -> str:
    with _LOCK:
        proposal = _load(pid)
        if proposal is None:
            return f"No se pudo rechazar: no existe la propuesta '{pid}'."
        if proposal.get("status") != "pending":
            return f"La propuesta '{pid}' ya fue {proposal.get('status')}."
        proposal.update(status="rejected", decided=_inst._now_iso())
        _save(proposal)
        return f"Propuesta '{pid}' rechazada; no se vuelve a proponer."


def pending_hint() -> str:
    """One prompt line when proposals wait for the owner; never raises."""
    try:
        refresh()
        count = len(list_proposals("pending"))
    except Exception as exc:
        _inst._log(f"skill_proposals.pending_hint: {exc}")
        return ""
    if not count:
        return ""
    return (f"[PROPUESTAS DE SKILL] Hay {count} propuesta(s) de skill aprendidas de tus "
            "correcciones, de tareas que terminé bien o de lo que vi hacer a otras IA, "
            "esperando aprobación "
            "(herramienta skill_proposals, action=list).")
