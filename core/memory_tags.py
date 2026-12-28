"""Memories she writes herself, and questions she keeps for later.

In the owner's own chats (PC, Telegram, his private Discord chat, the CLI)
the per-turn note (`core.turn_notes`) tells her she may end a reply with
`[RECORDAR: fact]` and `[SEGUIMIENTO: question]`. `GeminiTextChat` takes the
tags out of every reply (`split`), so they never reach a chat or her voice,
and in the owner's chats saves them (`save`):

- a fact goes to what she knows about her owner (`core.owner_facts`), which
  every turn of these chats carries and they can see, correct and delete;
- a question goes to `memory/followups.json`; PC small talk
  (`presence.next_small_talk`) asks it once, 6 h to 14 days later, or after the
  day it is about.

Idea from videos of people who built their own AI companion: the model writes
its own memory notes each turn and asks later how something went.
"""
from __future__ import annotations

import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from core import safe_json

BASE = Path(__file__).resolve().parent.parent
FOLLOWUPS_PATH = BASE / "memory" / "followups.json"
MIN_AGE = 6 * 3600        # ask "how did it go" after this long
MAX_AGE = 14 * 86400      # an older question is stale and never asked
MAX_KEPT = 30

_TAG = re.compile(r"\[\s*(RECORDAR|SEGUIMIENTO)\s*:\s*([^\]\n]{2,300})\]", re.IGNORECASE)
_ONLY_TAG = ("Me lo guardo.", "Anotado.", "Ya me lo apunté.", "Queda guardado.")
_lock = threading.Lock()

HINT = ("[MEMORIA PROPIA] Si te cuenta algo que valga recordar (planes, fechas, gustos, "
        "personas, cosas que le pasaron), agregá al final de tu respuesta "
        "[RECORDAR: el hecho en pocas palabras]. Si tiene algo pendiente y conviene "
        "preguntarle después cómo le fue, agregá [SEGUIMIENTO: la pregunta tal como se "
        "la harías]. Usalo poco, solo para cosas que importan, y nunca lo menciones: "
        "esas marcas no se ven ni se escuchan.")


def split(reply: str) -> tuple[list, list, str]:
    """(facts, questions, reply without the tags)."""
    text = reply or ""
    facts, follow = [], []
    for kind, body in _TAG.findall(text):
        (facts if kind.upper() == "RECORDAR" else follow).append(body.strip())
    if not facts and not follow:
        return [], [], text
    clean = _TAG.sub(" ", text)
    clean = re.sub(r"[ \t]+([.,!?;:])", r"\1", clean)
    clean = re.sub(r"[ \t]{2,}", " ", clean).strip()
    if not clean:
        from core import variety
        clean = variety.pick("memory_tags.only_tag", _ONLY_TAG)
    return facts, follow, clean


def _vault_dir() -> Path:
    env = os.environ.get("ERIS_OBSIDIAN_VAULT")
    if env:
        return Path(env)
    from core.logging_setup import get_obsidian_vault
    return Path(get_obsidian_vault())


def _load() -> list:
    return safe_json.load(FOLLOWUPS_PATH, list)


def _write(items: list):
    safe_json.save(FOLLOWUPS_PATH, items[-MAX_KEPT:])


def save(facts: list, follow: list, now: float | None = None, about: str = ""):
    """Keep the facts about the owner and the questions for later; errors are only logged.

    ``about`` is the day the questions are about (2027-01-20): they wait until it is over."""
    now = time.time() if now is None else now
    try:
        if facts:
            from core import owner_facts
            for fact in facts:
                owner_facts.add(fact, now=now)
        if follow:
            with _lock:
                items = _load()
                known = {i.get("text", "").lower() for i in items if i.get("state") == "open"}
                for q in follow:
                    if q.lower() not in known:
                        items.append({"id": uuid.uuid4().hex[:10], "text": q, "created": now, "state": "open",
                                      **({"about": about} if about else {})})
                _write(items)
    except Exception as e:
        print(f"[ERIS] No pude guardar un recuerdo: {e}")


def _since(item: dict) -> float:
    """When a question starts to make sense: 6 h after the talk, or once the day it is about is over."""
    moment = float(item.get("created", 0) or 0) + MIN_AGE
    try:
        return max(moment, (datetime.fromisoformat(str(item.get("about") or "")) + timedelta(days=1)).timestamp())
    except ValueError:
        return moment


def due_followup(now: float | None = None) -> dict | None:
    """The first open question whose time has come and is not old news yet."""
    now = time.time() if now is None else now
    return next((item for item in _load()
                 if item.get("state") == "open" and 0 <= now - _since(item) <= MAX_AGE - MIN_AGE), None)


def put(item_id: str, text: str) -> str:
    """One question with other words, or back again after it was dropped; its id."""
    with _lock:
        items = _load()
        item = next((i for i in items if i.get("id") == item_id), None)
        if item is None:
            item = {"id": item_id or uuid.uuid4().hex[:10], "created": time.time(), "state": "open"}
            items.append(item)
        item["text"] = text
        _write(items)
        return item["id"]


def drop(item_id: str = "") -> None:
    """Forget one question, or all of them, also the ones already asked."""
    with _lock:
        items = _load()
        kept = [i for i in items if item_id and i.get("id") != item_id]
        if len(kept) != len(items):
            _write(kept)


def mark_asked(item_id: str):
    with _lock:
        items = _load()
        for item in items:
            if item.get("id") == item_id:
                item["state"], item["asked"] = "asked", time.time()
        try:
            _write(items)
        except Exception as e:
            print(f"[ERIS] No pude marcar la pregunta: {e}")
