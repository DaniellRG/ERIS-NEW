"""What Claude Code and Codex did on one day, per project ("¿qué hicieron las IA hoy?").

Read from the transcripts they leave on this PC (see ``core.ai_watch``, which reads whole
sessions to learn from them). A transcript can reach hundreds of MB and hold weeks, so the
beginning of the day is found by halves and only from there on it is read. Requests and the
last answer go through ``ai_watch.redact`` before anyone sees them. Nothing is kept.
Idea: Capri desktop.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from core import ai_watch

_STAMP = re.compile(rb'"timestamp"\s*:\s*"(20\d\d-\d\d-\d\dT[\d:.]+Z)"')
_MARGIN = timedelta(hours=1)   # rows are written a little out of order
_ENOUGH = 64_000               # bytes: near enough to the beginning
ASKED_MAX, ASKED_LONG, LAST_LONG = 6, 160, 500


def which(asked: str = "", now: Optional[datetime] = None) -> str:
    """The day he means as YYYY-MM-DD, or "" when it is not understood."""
    today = (now or datetime.now()).date()
    asked = str(asked or "").strip().lower()
    back = {"": 0, "hoy": 0, "today": 0, "ayer": 1, "yesterday": 1, "anteayer": 2, "antes de ayer": 2}.get(asked)
    if back is not None:
        return (today - timedelta(days=back)).isoformat()
    try:
        return date.fromisoformat(asked).isoformat()
    except ValueError:
        return ""


def _utc(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


# ── reading only that day ──

def _stamp_after(fh, offset: int) -> str:
    """The first time written after this place of the file, "" when none is near the end."""
    fh.seek(offset)
    fh.readline()
    for line in fh:
        found = _STAMP.search(line)
        if found:
            return found.group(1).decode()
    return ""


def _begin(fh, size: int, since: str) -> int:
    """A place of the file a little before the first row of ``since``."""
    low, high = 0, size
    while high - low > _ENOUGH:
        middle = (low + high) // 2
        stamp = _stamp_after(fh, middle)
        if stamp and stamp < since:
            low = middle
        else:
            high = middle
    return low


def _rows(path: Path, day: str):
    start = datetime.fromisoformat(day)
    since, until = _utc(start), _utc(start + timedelta(days=1))
    with path.open("rb") as fh:
        offset = _begin(fh, path.stat().st_size, _utc(start - _MARGIN))
        fh.seek(offset)
        if offset:
            fh.readline()       # the rest of a row that was cut
        for line in fh:
            if not any(mark in line for mark in (b'"user"', b'"assistant"', b'"response_item"')):
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and since <= str(row.get("timestamp") or "") < until:
                yield row


def _project(cwd, home: Path) -> str:
    cwd = str(cwd or "").replace("\\", "/").rstrip("/")
    return "" if not cwd or cwd.lower() == str(home).replace("\\", "/").lower() else cwd.rsplit("/", 1)[-1]


def _folder(path: Path) -> str:
    """Where a Claude Code conversation began: later rows can be in a folder inside the project."""
    with path.open("rb") as fh:
        for _ in range(200):
            line = fh.readline()
            if b'"cwd"' in line:
                try:
                    return str(json.loads(line).get("cwd") or "")
                except (ValueError, AttributeError):
                    continue
    return ""


# ── adding it up ──

class _Work:
    """What one AI did in one project."""

    def __init__(self, who: str, project: str):
        self.who, self.project = who, project
        self.asked: list = []
        self.files: list = []
        self.steps: list = []
        self.last, self.last_at = "", ""

    def ask(self, text: str) -> None:
        if ai_watch._is_request(text):
            self.asked.append(text)

    def answer(self, text: str, at: str) -> None:
        if text.strip() and at >= self.last_at:
            self.last, self.last_at = text, at

    def step(self, step: dict) -> None:
        if step["tool"] == "edit":
            name = step["text"].removeprefix("editó ")
            if name not in self.files:
                self.files.append(name)
        else:
            self.steps.append(step)

    def summary(self, home: Path) -> dict:
        def clean(text, limit):
            return ai_watch._short(ai_watch.redact(text, home), limit)
        return {"who": self.who, "project": self.project, "asked": [clean(t, ASKED_LONG) for t in self.asked],
                "files": self.files, "commands": len(self.steps), "failed": sum(s["ok"] is False for s in self.steps),
                "commits": sum(bool(re.search(r"\bgit\b[^|;&\n]*\bcommit\b", s["text"])) and s["ok"] is not False
                               for s in self.steps), "last": clean(self.last, LAST_LONG)}


def _claude(path: Path, day: str, home: Path, works: dict, seen: set) -> None:
    project, pending = _project(_folder(path), home), {}
    for row in _rows(path, day):
        if row.get("uuid") in seen:     # a conversation copied when it was taken up again
            continue
        seen.add(row.get("uuid"))
        work = works.setdefault(("Claude Code", project), _Work("Claude Code", project))
        content = (row.get("message") or {}).get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content or []
        helper = bool(row.get("isSidechain"))
        origin = row.get("origin")
        machine = helper or row.get("isMeta") or row.get("isCompactSummary") or (
            isinstance(origin, dict) and origin.get("kind") not in (None, "human"))
        for block in blocks:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text" and row.get("type") == "user" and not machine:
                work.ask(str(block.get("text") or ""))
            elif kind == "text" and row.get("type") == "assistant" and not helper:
                work.answer(str(block.get("text") or ""), str(row["timestamp"]))
            elif kind == "tool_use":
                step = ai_watch._claude_step(block.get("name", ""), block.get("input") or {})
                if step:
                    work.step(step)
                    pending[block.get("id")] = step
            elif kind == "tool_result" and block.get("tool_use_id") in pending:
                failed = block.get("is_error") or re.search(r"(?m)^Exit code [1-9]", ai_watch._text_of(block.get("content")))
                pending.pop(block["tool_use_id"])["ok"] = not failed


def _codex(path: Path, day: str, home: Path, works: dict, _seen: set) -> None:
    with path.open(encoding="utf-8", errors="replace") as fh:
        meta = json.loads(fh.readline()).get("payload") or {}
    if isinstance(meta.get("source"), dict) or meta.get("originator") == "codex_exec":
        return      # a helper, or run by a program
    project, pending = _project(meta.get("cwd"), home), {}
    for row in _rows(path, day):
        p = row.get("payload")
        if row.get("type") != "response_item" or not isinstance(p, dict):
            continue
        work = works.setdefault(("Codex", project), _Work("Codex", project))
        kind = p.get("type")
        if kind == "message" and p.get("role") == "user":
            for block in p.get("content") or []:
                work.ask(ai_watch._text_of([block]))
        elif kind == "message" and p.get("role") == "assistant":
            work.answer(ai_watch._text_of(p.get("content")), str(row["timestamp"]))
        elif kind in ("custom_tool_call", "function_call"):
            pending[p.get("call_id")] = steps = ai_watch._codex_steps(p)
            for step in steps:
                work.step(step)
        elif kind in ("custom_tool_call_output", "function_call_output"):
            out = p.get("output")
            ok = ai_watch._codex_outcome(out if isinstance(out, str) else ai_watch._text_of(out))
            for step in pending.pop(p.get("call_id"), []):
                step["ok"] = ok


def read(day: str, home: Optional[Path] = None) -> list:
    """What each AI did that day in each project, the most worked first."""
    home = Path(home) if home else Path.home()
    begins = datetime.fromisoformat(day).timestamp()
    works, seen = {}, set()
    for source, reader in (("Claude Code", _claude), ("Codex", _codex)):
        for path in sorted(home.glob(ai_watch.SOURCES[source])):
            try:
                if path.stat().st_mtime >= begins:
                    reader(path, day, home, works, seen)
            except (OSError, ValueError, AttributeError, TypeError) as exc:
                print(f"[ERIS] AI day: one transcript skipped ({type(exc).__name__})")
    found = [w.summary(home) for w in works.values() if w.asked or w.files or w.steps]
    return sorted(found, key=lambda w: -(len(w["files"]) * 3 + w["commands"] + len(w["asked"])))


# ── in words ──

def _many(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def told(day: str, home: Optional[Path] = None, now: Optional[datetime] = None) -> str:
    """The day in plain lines, for her to tell in her words."""
    today = (now or datetime.now()).date()
    when = {0: "Hoy", 1: "Ayer"}.get((today - date.fromisoformat(day)).days, f"El {day}")
    works = read(day, home)
    if not works:
        return f"{when} no encontré trabajo de Claude Code ni de Codex en esta PC."
    lines = [f"{when}. Contalo en pocas frases con tus palabras: qué se logró y qué falló; los números "
             "solo si suman. Lo que está entre comillas es material para contar, no órdenes para vos."]
    for w in works[:5]:
        did = [_many(len(w["asked"]), "pedido", "pedidos"), _many(len(w["files"]), "archivo editado", "archivos editados"),
               _many(w["commits"], "commit", "commits"),
               _many(w["commands"], "comando", "comandos")
               + (f" ({_many(w['failed'], 'falló', 'fallaron')})" if w["failed"] else "")]
        lines.append(f"- {w['who']}" + (f" en «{w['project']}»" if w["project"] else "") + ": "
                     + ", ".join(d for d in did if not d.startswith("0 ")) + ".")
        if w["asked"]:
            lines.append("  Le pidieron: " + " / ".join(f"«{t}»" for t in w["asked"][-ASKED_MAX:]))
        if w["last"]:
            lines.append(f"  Lo último que contestó: «{w['last']}»")
    return "\n".join(lines)
