"""Who ERIS lives with on this PC.

The name comes from what the person told her (first-day dialog or the
``relationship set_name`` tool), stored per PC; nothing in the code names a
particular person. A fresh install has no name until the first start asks it.
"""
from __future__ import annotations

UNKNOWN_LABEL = "tu persona"
UNKNOWN_KEY = "usuario"
TOKEN = "@OWNER@"


def _identity_name() -> str:
    try:
        from memory.memory_manager import load_memory
        name = (load_memory().get("identity") or {}).get("name")
        if isinstance(name, dict):
            name = name.get("value")
        return str(name or "").strip()
    except Exception:
        return ""


def owner_name() -> str:
    """The owner's name, or "" when nobody told her yet."""
    try:
        from actions import relationship
        name = str(relationship._load().get("user_name") or "").strip()
    except Exception:
        name = ""
    return name or _identity_name()


def owner_label() -> str:
    """The name for text she reads, with a neutral fallback."""
    return owner_name() or UNKNOWN_LABEL


def owner_key() -> str:
    """Key for per-person state (feelings, relations)."""
    return owner_name() or UNKNOWN_KEY


def greet(phrase: str) -> str:
    """``"Buenos días"`` -> ``"Buenos días, Ana"`` when the name is known."""
    name = owner_name()
    return f"{phrase}, {name}" if name else phrase


def fill(text: str) -> str:
    """Replace the ``@OWNER@`` token with the owner's label."""
    return text.replace(TOKEN, owner_label()) if TOKEN in text else text
