"""What Eris's bar keeps for its owner: notes, files at hand, what was copied and the month.

Notes, files and pinned texts are in ``data/bar_*.json`` (per PC). The files are only paths, the
file itself never moves. What is copied lives in memory and ends with her, except what is pinned;
passwords and keys are never taken. The calendar adds nothing new: it reads the reminders, the
events of ``calendar_manager`` and the tasks with a date, the same ones Eris uses.
"""
from __future__ import annotations

import os
import re
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
NOTES, SHELF, PINS = "bar_notes.json", "bar_files.json", "bar_pins.json"
_lock = threading.RLock()


def _load(name: str) -> dict:
    from core import safe_json
    return safe_json.load(DATA / name)


def _save(name: str, what: dict) -> None:
    from core import safe_json
    safe_json.save(DATA / name, what)


# ── notes: one sheet ─────────────────────────────────────────────────────────

def notes() -> str:
    with _lock:
        return str(_load(NOTES).get("text") or "")


def write_notes(text: str) -> None:
    with _lock:
        _save(NOTES, {"text": text[:50_000]})


def add_note(line: str) -> None:
    line = line.strip()
    if line:
        with _lock:
            before = notes().rstrip()
            write_notes(f"{before}\n{line}" if before else line)


# ── files at hand ────────────────────────────────────────────────────────────

SHELF_MAX = 40


def files() -> list:
    """[{path, name, size, folder}] of what is still there."""
    with _lock:
        paths = [p for p in _load(SHELF).get("files", []) if isinstance(p, str)]
    found = []
    for path in paths:
        try:
            info = os.stat(path)
        except OSError:
            continue
        found.append({"path": path, "name": os.path.basename(path.rstrip("\\/")) or path, "size": info.st_size, "folder": os.path.isdir(path)})
    return found


def add_files(paths: list) -> int:
    """How many were put on the shelf, the newest first; one that is there already moves to the front."""
    new = [os.path.abspath(p) for p in paths if p and os.path.exists(p)]
    with _lock:
        old = [f["path"] for f in files()]
        _save(SHELF, {"files": list(dict.fromkeys(new + old))[:SHELF_MAX]})
    return len(new)


def drop_file(path: str) -> None:
    with _lock:
        _save(SHELF, {"files": [f["path"] for f in files() if f["path"] != path]})


def clear_files() -> None:
    with _lock:
        _save(SHELF, {"files": []})


PHONE_MAX = 49 * 1024 * 1024  # what Telegram lets a bot send


def to_phone(path: str) -> str:
    """Send one file to the owner's own Telegram, and say how it went."""
    from core import telegram_channel
    name = os.path.basename(path)
    if not os.path.isfile(path):
        return f"No encuentro {name}." if not os.path.isdir(path) else "Una carpeta no se puede mandar: comprimila primero."
    if os.path.getsize(path) > PHONE_MAX:
        return f"{name} pesa más de 49 MB y Telegram no lo deja pasar."
    return telegram_channel.send_file(path)


def size_said(size: int) -> str:
    for unit in ("B", "KB", "MB"):
        if size < 1024:
            return f"{size:.0f} {unit}"
        size /= 1024
    return f"{size:.1f} GB".replace(".", ",")


# ── what was copied ──────────────────────────────────────────────────────────

_COLOR = re.compile(r"#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})\Z")
_LINK = re.compile(r"(?:https?://|www\.)\S+\Z", re.I)
_CODE = re.compile(r"^\s*(def |class |import |from \w+ import|function |const |let |var |public |#include|<\w+[^>]*>|SELECT |\$ )|[;{}]\s*$|=>|</\w+>", re.M)


def kind_of(text: str) -> str:
    text = text.strip()
    return "color" if _COLOR.match(text) else "link" if _LINK.match(text) else "code" if _CODE.search(text) else "text"


def ago(seconds: float) -> str:
    minutes = int(seconds // 60)
    return "recién" if minutes < 1 else f"hace {minutes} min" if minutes < 60 else f"hace {minutes // 60} h" if minutes < 1440 else f"hace {minutes // 1440} d"


class Clips:
    """The copied things, newest first: {id, kind, text, picture, at, pinned}."""

    KEEP, PICTURES, LONGEST = 40, 12, 100_000

    def __init__(self):
        self._items, self._next, self._guard = [], 1, threading.RLock()
        for text in reversed(_load(PINS).get("texts", [])):
            if isinstance(text, str) and text:
                self._put(kind_of(text), text, None, pinned=True)

    def _put(self, kind, text, picture, pinned=False) -> dict:
        item = {"id": self._next, "kind": kind, "text": text, "picture": picture, "at": time.time(), "pinned": pinned}
        self._next += 1
        self._items.insert(0, item)
        return item

    def add_text(self, text: str) -> bool:
        from core.ai_watch import redact
        if not text.strip() or len(text) > self.LONGEST or "[REDACTED]" in redact(text):
            return False
        with self._guard:
            old = next((i for i in self._items if i["text"] == text), None)
            if old:
                self._items.remove(old)
            self._put(kind_of(text), text, None, pinned=bool(old and old["pinned"]))
            self._trim()
        return True

    def add_picture(self, png: bytes) -> bool:
        with self._guard:
            if not png or any(i["picture"] == png for i in self._items):
                return False
            self._put("image", "", png)
            self._trim()
        return True

    def _trim(self) -> None:
        for only, most in ((lambda i: i["kind"] == "image", self.PICTURES), (lambda i: True, self.KEEP)):
            loose = [i for i in self._items if only(i) and not i["pinned"]]
            for item in loose[most:]:
                self._items.remove(item)

    def items(self, kind: str = "", words: str = "") -> list:
        words = words.lower().strip()
        with self._guard:
            return [i for i in self._items if (not kind or (i["pinned"] if kind == "pinned" else i["kind"] == kind))
                    and (not words or words in i["text"].lower())]

    def get(self, ident: int) -> dict | None:
        with self._guard:
            return next((i for i in self._items if i["id"] == ident), None)

    def pin(self, ident: int) -> None:
        item = self.get(ident)
        if item:
            with self._guard:
                item["pinned"] = not item["pinned"]
                self._keep_pins()

    def drop(self, ident: int) -> None:
        item = self.get(ident)
        if item:
            with self._guard:
                self._items.remove(item)
                if item["pinned"]:
                    self._keep_pins()

    def clear(self) -> None:
        """All but what is pinned."""
        with self._guard:
            self._items = [i for i in self._items if i["pinned"]]

    def _keep_pins(self) -> None:  # a picture stays pinned until she closes
        with _lock:
            _save(PINS, {"texts": [i["text"] for i in self._items if i["pinned"] and i["text"]]})


_clips: Clips | None = None


def clips() -> Clips:
    global _clips
    if _clips is None:
        _clips = Clips()
    return _clips


# ── the month ────────────────────────────────────────────────────────────────

_HOUR = re.compile(r"\ba\s+las?\s+(\d{1,2})(?:[:.](\d{2}))?\b(?:\s*hs?\b)?|\b(\d{1,2}):(\d{2})\b(?:\s*hs?\b)?|\b(\d{1,2})\s*hs?\b", re.I)


def _moment(text) -> tuple:
    """(datetime, whole day) of what the files hold, or (None, False)."""
    text = str(text or "").strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "")[:19]), len(text) == 10
    except ValueError:
        return None, False


def agenda(first: date, last: date) -> list:
    """[{source, id, title, day, hour}] between two days, both inside; hour is "" for the whole day."""
    from actions import calendar_manager, task_manager
    from core import reminder_engine
    found = []

    def add(source, ident, title, moment):
        at, whole = moment
        if at and first <= at.date() <= last:
            found.append({"source": source, "id": ident, "title": str(title or "Sin nombre"), "day": at.date().isoformat(),
                          "hour": "" if whole else at.strftime("%H:%M")})

    def every(look):
        try:
            return [e for e in look() if isinstance(e, dict)]
        except Exception:  # one store that cannot be read does not empty the month
            return []
    for entry in every(reminder_engine.active):
        add("reminder", entry.get("id"), entry.get("text") or entry.get("name"), _moment(entry.get("trigger_at")))
    for entry in every(calendar_manager._load_events):
        add("event", entry.get("id"), entry.get("title"), _moment(entry.get("start") or entry.get("datetime_iso")))
    for entry in every(task_manager._load):
        if entry.get("state") != "done" and entry.get("deadline"):
            add("task", entry.get("id"), entry.get("title"), _moment(entry.get("deadline")))
    return sorted(found, key=lambda e: (e["day"], e["hour"], e["title"].lower()))


def split_hour(text: str) -> tuple:
    """('dentista', '15:00') of '15:00 dentista', 'dentista a las 15' or 'dentista 15 hs'; '' when no hour is said."""
    said = _HOUR.search(text)
    if said:
        hour, minute = int(said[1] or said[3] or said[5]), int(said[2] or said[4] or 0)
        if hour < 24 and minute < 60:
            left = " ".join((text[:said.start()] + " " + text[said.end():]).split()).strip(" ,.-")
            return left, f"{hour:02d}:{minute:02d}"
    return " ".join(text.split()), ""


def add_to_day(day: str, text: str, now: datetime | None = None) -> str:
    """With an hour that did not pass Eris will say it; otherwise it is only written on that day."""
    title, hour = split_hour(text)
    if not title:
        return ""
    if hour and datetime.fromisoformat(f"{day}T{hour}") > (now or datetime.now()):
        from core import reminder_engine
        return reminder_engine.add(title, f"{day} {hour}")
    from actions import calendar_manager
    return calendar_manager._create_event({"title": title, "start": f"{day}T{hour}" if hour else day})


def drop_from_day(source: str, ident) -> None:
    if source == "reminder":
        from core import reminder_engine
        reminder_engine.change(ident, "remove")
    elif source == "event":
        from actions import calendar_manager
        calendar_manager._delete_event({"event_id": ident})
    else:
        from actions.task_manager import task_manager
        task_manager({"action": "delete", "task_id": ident})


def month_days(year: int, month: int) -> list:
    """The 42 days a month's page shows, from a Monday."""
    first = date(year, month, 1)
    start = first - timedelta(days=first.weekday())
    return [start + timedelta(days=n) for n in range(42)]
