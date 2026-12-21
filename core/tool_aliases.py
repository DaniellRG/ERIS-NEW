"""Old tool names that now run another tool (eris-foundations S6).

A merged tool leaves ``core/tool_registry.py`` and ``core/tool_declarations.py``,
so the model is offered only the canonical tool, but its old name keeps working
for skills, routines and saved plans. ``resolve`` turns an old call into the
canonical one; the dispatcher and ``agent_architecture._run_tool`` call it
before the permission gate, so the gate judges the tool that really runs, and
``tool_registry.get_tool`` returns a wrapper for direct callers.
"""
from __future__ import annotations

from typing import Callable

_SEARCH_ACTIONS = {
    "search": "search", "buscar": "search",
    "news": "news", "noticias": "news",
    "images": "images", "imagenes": "images",
    "videos": "videos",
    "definition": "definition", "definicion": "definition",
    "local": "local",
}


def _search_info(params: dict) -> tuple[str, dict]:
    """``search_info`` was a thin wrapper over ``web_search``."""
    query = params.get("query") or params.get("text") or params.get("search") or ""
    action = str(params.get("action", "search")).lower()
    try:
        num = int(params.get("num_results") or params.get("count") or 5)
    except (TypeError, ValueError):
        num = 5
    return "web_search", {"query": query, "action": _SEARCH_ACTIONS.get(action, "search"),
                          "num_results": num}


def _memory_search(params: dict) -> tuple[str, dict]:
    """``memory_search`` ran the consolidation tool, which cannot search."""
    action = str(params.get("action", "search")).strip().lower()
    if action in ("search", "buscar", "query", "facts"):
        out = {"action": "search", "query": params.get("query") or params.get("q") or ""}
        return "memory_unified", out
    return "memory_consolidation", dict(params)


ALIASES: dict[str, Callable[[dict], tuple[str, dict]]] = {
    "search_info": _search_info,
    "memory_search": _memory_search,
    # Same callable as self_modify (core.self_modify.self_modify_tool).
    "self_improve": lambda params: ("self_modify", dict(params)),
    # Same callable as flow_recorder (actions.flow_recorder), same declaration.
    "action_history": lambda params: ("flow_recorder", dict(params)),
}


def resolve(name: str, params) -> tuple[str, dict]:
    """(canonical name, its parameters); unknown names come back unchanged."""
    mapper = ALIASES.get(name)
    if mapper is None:
        return name, params
    return mapper(dict(params) if isinstance(params, dict) else {})
