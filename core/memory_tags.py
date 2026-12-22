"""Memories she writes herself, and questions she keeps for later.

In the owner's own chats (PC, Telegram, his private Discord chat, the CLI)
the per-turn note (`core.turn_notes`) tells her she may end a reply with
`[RECORDAR: fact]` and `[SEGUIMIENTO: question]`. `GeminiTextChat` takes the
tags out of every reply (`split`), so they never reach a chat or her voice,
and in the owner's chats saves them (`save`):

- a fact goes to the vault, `Recuerdos/<date>.md`, which memory recall
  (`rag_engine`) reads, so he does not have to tell her things twice;
- a question goes to `memory/followups.json`; PC small talk
  (`presence.next_small_talk`) asks it once, 6 h to 14 days later.

Idea from videos of people who built their own AI companion: the model writes
its own memory notes each turn and asks later how something went.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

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
    try:
        data = json.loads(FOLLOWUPS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _write(items: list):
    FOLLOWUPS_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = FOLLOWUPS_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(items[-MAX_KEPT:], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, FOLLOWUPS_PATH)


def save(facts: list, follow: list, now: float | None = None):
    """Keep the facts in the vault and the questions for later; errors are only logged."""
    now = time.time() if now is None else now
    stamp = time.localtime(now)
    try:
        if facts:
            folder = _vault_dir() / "Recuerdos"
            folder.mkdir(parents=True, exist_ok=True)
            note = folder / time.strftime("%Y-%m-%d.md", stamp)
            with _lock:
                head = "" if note.exists() else time.strftime("# Recuerdos del %Y-%m-%d\n\n", stamp)
                with note.open("a", encoding="utf-8") as f:
                    f.write(head + "".join(
                        f"- {time.strftime('%H:%M', stamp)} {fact}\n" for fact in facts))
        if follow:
            with _lock:
                items = _load()
                known = {i.get("text", "").lower() for i in items if i.get("state") == "open"}
                for q in follow:
                    if q.lower() not in known:
                        items.append({"id": uuid.uuid4().hex[:10], "text": q,
                                      "created": now, "state": "open"})
                _write(items)
    except Exception as e:
        print(f"[ERIS] No pude guardar un recuerdo: {e}")


def due_followup(now: float | None = None) -> dict | None:
    """The oldest open question that is 6 h to 14 days old."""
    now = time.time() if now is None else now
    for item in _load():
        age = now - float(item.get("created", 0) or 0)
        if item.get("state") == "open" and MIN_AGE <= age <= MAX_AGE:
            return item
    return None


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
