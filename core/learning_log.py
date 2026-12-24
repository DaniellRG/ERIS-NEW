"""What ERIS decided in the owner's chats and what happened after it.

Phase 0 of her own neural brain (odd/tasks/eris-neural-brain.md): every reply in
an owner chat is one ``decision`` event, and later evidence about it (a barge-in,
the owner asking again, a correction, a permission answer, a tool result) is a
``signal`` event linked to it by id. Nothing here changes a reply: it only keeps
the record the learning models will train and be judged on.

The log lives per PC in ``memory/learning/`` (outside git). Every text goes
through ``ai_watch.redact`` before it is written; only the owner's channels are
kept (never Discord servers or calls, web pages or tool output).
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import logging
import os
import re
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Iterator, Optional

log = logging.getLogger(__name__)

BASE = Path(__file__).resolve().parent.parent
LOG_DIR = BASE / "memory" / "learning"
MAX_BYTES = 20 * 1024 * 1024  # then events.jsonl becomes events.1.jsonl
TEXT_LIMIT = 500
REPEAT_WINDOW_S = 120.0
CORRECTION_WINDOW_S = 600.0

# "presence": the lines she starts on her own (small talk, comments)
OWNER_CHANNELS = frozenset({"pc_text", "cascade", "telegram", "discord_owner", "cli",
                            "presence"})
SIGNALS = frozenset({
    "barge_in", "stop_phrase", "backchannel", "repeat", "correction",
    "small_talk_answered", "small_talk_unanswered",
    "permission_approved", "permission_denied",
    "tool_ok", "tool_error",
})

_CORRECTIONS = (
    "te equivocaste", "te confundiste", "estas equivocada", "eso no es", "no es asi",
    "no era eso", "no es eso", "eso esta mal", "esta mal", "no me entendiste",
    "no entendiste", "incorrecto", "no es correcto",
)
_CORRECTION_OPENINGS = ("no, es ", "no, era ", "no, eso ", "no, no ")
_NOTE = re.compile(r"^\s*\[[^\]]*\]\s*")

_LOCK = threading.Lock()
_last: dict = {}  # channel -> {"id", "ts", "words"}
_enabled_cache = (0.0, True)  # (valid until, value)
# the owner turn running in this context: its channel and its reply's id
_TURN: "contextvars.ContextVar" = contextvars.ContextVar("eris_learning_turn", default=None)


def _config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        return load_api_keys() or {}
    except Exception:
        return {}


def enabled(now: Optional[float] = None) -> bool:
    """``learning_log_enabled`` from the config, read at most every 30 s."""
    global _enabled_cache
    now = time.time() if now is None else now
    until, value = _enabled_cache
    if now < until:
        return value
    value = _config().get("learning_log_enabled", True) is not False
    _enabled_cache = (now + 30.0, value)
    return value


def reset() -> None:
    """Forget the last reply of every channel (tests, a new session)."""
    with _LOCK:
        _last.clear()


@contextlib.contextmanager
def channel(name: str, decision_id: Optional[str] = None):
    """Run an owner turn: signals inside it go to this turn's reply.

    The chat opens one per reply with the id its decision will be logged
    under, so a tool run during the turn is linked to that reply.
    """
    token = _TURN.set({"channel": name, "id": decision_id})
    try:
        yield
    finally:
        _TURN.reset(token)


def current_channel() -> Optional[str]:
    turn = _TURN.get()
    return turn["channel"] if turn else None


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def _events_path() -> Path:
    return LOG_DIR / "events.jsonl"


def _clean(text) -> str:
    text = str(text or "")
    while _NOTE.match(text):  # the cascade's [TE CORTÓ ...] note is hers, not his
        text = _NOTE.sub("", text, count=1)
    try:
        from core.ai_watch import redact
        text = redact(text)
    except Exception:
        return ""  # never write a text that could not be scrubbed
    return text[:TEXT_LIMIT]


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _words(text: str) -> frozenset:
    return frozenset(w for w in re.findall(r"[a-z0-9]+", _plain(text)) if len(w) >= 3)


def _is_repeat(words: frozenset, previous: frozenset) -> bool:
    if len(words) < 2 or len(previous) < 2:
        return False
    return len(words & previous) / min(len(words), len(previous)) >= 0.8


def _is_correction(text: str) -> bool:
    plain = " ".join(_plain(text).split())
    return plain.startswith(_CORRECTION_OPENINGS) or any(p in plain for p in _CORRECTIONS)


def _append(event: dict) -> None:
    path = _events_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        if path.stat().st_size >= MAX_BYTES:
            os.replace(path, path.with_name("events.1.jsonl"))
    except FileNotFoundError:
        pass
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def _context(context: Optional[dict], now: float) -> dict:
    local = time.localtime(now)
    out = {"hour": local.tm_hour, "weekday": local.tm_wday}
    for key, value in (context or {}).items():
        if isinstance(value, bool) or isinstance(value, (int, float)) or value is None:
            out[str(key)] = value
        else:
            out[str(key)] = _clean(value)[:200]
    return out


def decision(channel: str, *, kind: str = "reply", user_text: str = "", reply_text: str = "",
             action=None, probability: float = 1.0, context: Optional[dict] = None,
             decision_id: Optional[str] = None, now: Optional[float] = None) -> Optional[str]:
    """Record one decision; returns its id, or None when it was not recorded.

    Asking nearly the same thing again within ``REPEAT_WINDOW_S`` adds a
    ``repeat`` signal, and a correction within ``CORRECTION_WINDOW_S`` adds a
    ``correction`` signal, both to the channel's previous reply.
    """
    try:
        now = time.time() if now is None else float(now)
        if channel not in OWNER_CHANNELS or not enabled(now):
            return None
        raw_user = _NOTE.sub("", str(user_text or ""))
        words = _words(raw_user)
        did = decision_id or new_id()
        event = {
            "type": "decision", "id": did, "ts": now, "channel": channel, "kind": kind,
            "action": action, "probability": float(probability),
            "user_text": _clean(user_text), "reply_text": _clean(reply_text),
            "reply_chars": len(str(reply_text or "")),
            "context": _context(context, now),
        }
        with _LOCK:
            previous = _last.get(channel)
            _append(event)
            _last[channel] = {"id": did, "ts": now, "words": words}
            if previous and kind == "reply":
                age = now - previous["ts"]
                if age <= CORRECTION_WINDOW_S and _is_correction(raw_user):
                    _append(_signal_event("correction", previous["id"], channel, None, "", now))
                elif age <= REPEAT_WINDOW_S and _is_repeat(words, previous["words"]):
                    _append(_signal_event("repeat", previous["id"], channel, None, "", now))
        return did
    except Exception as exc:
        log.debug("learning_log.decision failed: %s", exc)
        return None


def _signal_event(kind, decision_id, channel, value, detail, now) -> dict:
    return {"type": "signal", "ts": now, "kind": kind, "decision_id": decision_id,
            "channel": channel, "value": value, "detail": _clean(detail)[:200]}


def signal(kind: str, *, decision_id: Optional[str] = None, channel: Optional[str] = None,
           value=None, detail: str = "", now: Optional[float] = None) -> bool:
    """Record evidence about a decision (by id, or the channel's last reply)."""
    try:
        now = time.time() if now is None else float(now)
        if kind not in SIGNALS or not enabled(now):
            return False
        with _LOCK:
            turn = _TURN.get()
            if decision_id is None and turn and turn["id"] and channel in (None, turn["channel"]):
                decision_id, channel = turn["id"], turn["channel"]
            if decision_id is None and channel in _last:
                decision_id = _last[channel]["id"]
            _append(_signal_event(kind, decision_id, channel, value, detail, now))
        return True
    except Exception as exc:
        log.debug("learning_log.signal failed: %s", exc)
        return False


def last_decision_id(channel: str) -> Optional[str]:
    with _LOCK:
        entry = _last.get(channel)
        return entry["id"] if entry else None


def read_events(directory: Optional[Path] = None) -> Iterator[dict]:
    """Every event, oldest file first; broken lines are skipped."""
    directory = Path(directory) if directory else LOG_DIR
    for name in ("events.1.jsonl", "events.jsonl"):
        path = directory / name
        if not path.exists():
            continue
        with path.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    yield event
