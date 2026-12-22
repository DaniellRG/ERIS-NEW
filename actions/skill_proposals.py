"""Tool: review skill proposals drafted from mature instincts.

list (default) shows them, view prints one SKILL.md draft, approve installs it
into skills/user_created/ (medium risk: the gate asks the owner), reject drops it.
"""
from __future__ import annotations

from core import skill_proposals as sp


def skill_proposals(parameters: dict | None = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action", "list") or "list").strip().lower()
    pid = str(params.get("id", "") or "").strip()

    if action == "list":
        sp.refresh()
        items = sp.list_proposals()
        if not items:
            return "No hay propuestas de skill: ningún instinto maduró y ninguna tarea larga terminó bien todavía."
        lines = [f"Propuestas de skill ({len(items)}):"]
        for p in items:
            lines.append(f"- {p['id']} [{p.get('status')}] {p.get('slug')}: "
                         f"{p.get('trigger')} -> {p.get('action')}")
        return "\n".join(lines)
    if action in ("view", "approve", "reject") and not pid:
        return "Especificá 'id' de la propuesta (ver action=list)."
    if action == "view":
        proposal = sp.get_proposal(pid)
        if proposal is None:
            return f"No existe la propuesta '{pid}'."
        return f"[{proposal.get('status')}] {proposal['id']}\n\n{proposal['content']}"
    if action == "approve":
        return sp.approve(pid, name=str(params.get("name", "") or ""))
    if action == "reject":
        return sp.reject(pid)
    return f"Acción '{action}' desconocida. Usá list, view, approve o reject."
