"""How a tool's arguments are built from the model's dict, by the tool's real
signature. One rule for the chat dispatcher (core/tool_dispatcher.py) and for
agent work (core/agent_architecture._run_tool), so both call a tool the same
way (odd/tasks/eris-architecture-consolidation.md T5).
"""
from __future__ import annotations

import inspect


def build_kwargs(func, args: dict, player=None, speak=None) -> dict:
    """Keyword arguments for ``func`` from the dict ``args``.

    Most tools take ``parameters=<dict>``; some name it ``params`` or another
    first argument; a tool with no parameters gets nothing. ``player`` and
    ``speak`` are passed only when the signature asks for them (``speak`` only
    when given). A tool with several required named arguments (for example
    ``safe_edit(filepath, old_text, new_text)``) gets each one from the dict.
    """
    try:
        sig = inspect.signature(func)
    except (TypeError, ValueError):
        return {"parameters": args, "player": player}
    params = list(sig.parameters)
    if not params:
        return {}
    first = params[0]
    if first == "parameters" or "parameters" in sig.parameters:
        # e.g. openrouter_agent(query=None, ..., parameters=None) reads the dict
        first = "parameters"
        kwargs = {"parameters": args}
    elif first == "params":
        kwargs = {"params": args}
    else:
        kwargs = {first: args}
    if "player" in sig.parameters:
        kwargs["player"] = player
    if "speak" in sig.parameters and speak is not None:
        kwargs["speak"] = speak

    named = [p for p in params if p not in ("player", "speak", "self")]
    if first not in ("parameters", "params") and len(named) > 1 and isinstance(args, dict):
        required = [
            p for p in named
            if sig.parameters[p].default is inspect.Parameter.empty
            and sig.parameters[p].kind in (
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                inspect.Parameter.KEYWORD_ONLY,
            )
        ]
        if len(required) > 1:
            mapped = {}
            for p in named:
                if p in args:
                    mapped[p] = args[p]
                elif p == first and not args:
                    mapped[p] = ""
            if "player" in sig.parameters:
                mapped["player"] = player
            if "speak" in sig.parameters and speak is not None:
                mapped["speak"] = speak
            if all(p in mapped for p in required):
                return mapped
    return kwargs
