"""ERIS's first day on a new PC: learn who she lives with.

The first-start dialog (``gui/first_day_dialog.py``) asks the person's name and
what they do or need; ``welcome`` keeps both on this PC only: the name in
long-term memory and the relationship memory, the answers as the first things
she knows about them (`core.owner_facts`).
"""
from __future__ import annotations

import re

from core import owner


def needs_owner() -> bool:
    """True until someone told her their name on this PC."""
    return not owner.owner_name()


def welcome(name: str, about: str = "") -> None:
    name = " ".join((name or "").split())
    about = " ".join((about or "").split())
    if not name:
        raise ValueError("name is required")

    from memory import memory_manager
    memory = memory_manager.load_memory()
    memory.setdefault("identity", {}).setdefault("name", {})["value"] = name
    memory_manager.save_memory(memory)
    with memory_manager._lock:
        memory_manager._flush_pending()

    from actions import relationship
    relationship.set_user_name(name)

    from core import owner_facts
    for said in re.split(r"(?<=[.!?])\s+", about):
        if said:
            owner_facts.add(f"El primer día contó: {said}", "quien", said=said)
