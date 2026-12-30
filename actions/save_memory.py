"""Tool ``save_memory``: her lessons go to long-term memory, facts about her owner to `core.owner_facts`."""
_LESSONS = frozenset({"lecciones", "lessons"})
_NAME_KEYS = frozenset({"name", "nombre", "user_name", "owner_name"})
_KINDS = {"preferences": "gusto", "likes": "gusto", "projects": "proyecto", "user_info": "quien", "identity": "quien", "habits": "quien"}


def save_memory(parameters: dict = None, player=None) -> str:
    p = parameters or {}
    key, value = (" ".join(str(p.get(name) or "").split()) for name in ("key", "value"))
    category = str(p.get("category") or "notes").strip().lower()
    if not key or not value:
        return "Error: Debes especificar 'key' y 'value' para guardar en memoria."
    if category in _LESSONS:
        from memory.memory_manager import remember
        remember(category, key, value)
        return f"Recordado: {category} / {key} = {value[:100]}"
    from core import owner_facts
    if key.lower() in _NAME_KEYS:
        owner_facts.rename(value)
        return f"Listo, te llamás {value}."
    text = value if len(value.split()) >= 3 else f"{key.replace('_', ' ')}: {value}"
    kept = owner_facts.add(text, _KINDS.get(category, "cosa"), said=value)
    return f"Listo, me lo guardé: {kept.text}" if kept else owner_facts.refusal(text)
