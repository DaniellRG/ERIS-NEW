"""ERIS tells the owner when Claude Code or Codex finishes a job or needs him.

Both programs leave their state on this PC and she only reads it:

- Claude Code keeps one small file per open session (``~/.claude/sessions/<pid>.json``)
  with ``status``: ``busy``, ``waiting`` (for a permission or an answer) or ``idle``.
- Codex writes in its session file when a turn starts and when it ends, with how long it
  took. It does not write that it waits for an approval, so only its questions are noticed.

She never approves, types or reads aloud anything from those programs. What was already
there when she starts is not announced. ``ai_notice_enabled: false`` turns it off;
``ai_notice_min_seconds`` (default 60) is the shortest job worth a notice.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable, Iterator, Optional

CHECK_SECONDS = 5
SETTLE_S = 5          # a state counts once it lasted this long: he may be answering, or it goes on
MIN_SECONDS = 60
TAIL_BYTES = 256_000  # transcripts reach hundreds of MB: only their end is read
RECENT_S = 1800       # a Codex turn whose file is quieter than this is no longer "working"

CLAUDE, CODEX = "Claude Code", "Codex"
_WHY = {
    "permission prompt": "necesita tu permiso",
    "sandbox request": "necesita tu permiso",
    "worker request": "necesita tu permiso",
    "input needed": "te hizo una pregunta",
    "dialog open": "tiene una ventana abierta esperándote",
}
_FINISHED = (
    "{who} terminó{where}{took}.",
    "Che, {who} ya terminó{where}{took}.",
    "Listo, {who} terminó{where}{took}. Andá a ver cómo quedó.",
)
_NEEDS_HIM = (
    "{who} te está esperando{where}: {why}.",
    "Che, {who} se frenó{where}: {why}.",
)

_notifier: Optional[Callable[[str], None]] = None
_active: Optional["AiNoticeWatcher"] = None


def set_notifier(fn: Optional[Callable[[str], None]]) -> None:
    """The runtime's way to tell the owner something (voice, log and tray)."""
    global _notifier
    _notifier = fn


def _notify(text: str) -> None:
    try:
        if _notifier is not None:
            _notifier(text)
        else:
            print(f"[ERIS] [IA] {text}")
    except Exception as exc:
        print(f"[ERIS] AI notice could not speak: {exc}")
    try:  # he left the PC: the phone gets it too
        from core import presence
        if presence.system_idle_seconds() >= 300:
            from core import telegram_channel
            telegram_channel.notify(text)
    except Exception:
        pass


def _config() -> dict:
    try:
        from core.audio_config import get_config
        return get_config() or {}
    except Exception:
        return {}


def _alive(pid: int, start) -> bool:
    """Whether that program still runs (Windows gives an old number to a new program)."""
    try:
        import psutil
        born = psutil.Process(pid).create_time()
    except Exception:
        return False
    try:
        if os.name == "nt" and start:
            return abs(int(start) / 1e7 - 11_644_473_600 - born) < 5
    except (TypeError, ValueError):
        pass
    return True


def _tail(path: Path) -> list[str]:
    with path.open("rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        fh.seek(max(0, size - TAIL_BYTES))
        lines = fh.read().decode("utf-8", "replace").splitlines()
    return lines[1:] if size > TAIL_BYTES else lines


def _objects(lines) -> Iterator[dict]:
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            yield row


def _took(seconds: float) -> str:
    minutes = round(seconds / 60)
    if minutes < 2:
        return ""
    if minutes < 60:
        return f"{minutes} minutos"
    hours, rest = divmod(minutes, 60)
    text = "1 hora" if hours == 1 else f"{hours} horas"
    return text + (f" y {rest} minutos" if rest > 1 else "")


class AiNoticeWatcher:
    def __init__(self, home: Optional[Path] = None, clock: Callable[[], float] = time.time,
                 alive: Callable = _alive, tell: Callable[[str], None] = None,
                 config: Callable[[], dict] = None) -> None:
        self.home = home or Path.home()
        self._clock, self._alive = clock, alive
        self._tell = tell or _notify
        self._config = config or (lambda: _config())
        self._claude: dict = {}   # session id -> {"since": start of the job, "told": last wait said}
        self._codex: dict = {}    # path -> {"offset", "project", "his", "since"}
        self._first = True
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # --- words -------------------------------------------------------------------------------
    def _project(self, cwd) -> str:
        cwd = str(cwd or "").rstrip("\\/")
        if not cwd or cwd.replace("\\", "/").lower() == str(self.home).replace("\\", "/").lower():
            return ""  # his own folder carries his name
        return re.split(r"[\\/]", cwd)[-1]

    def _say(self, key: str, lines, who: str, project: str, **words) -> None:
        if self._config().get("ai_notice_enabled") is False:
            return
        from core.variety import pick
        where = f" en {project}" if project else ""
        self._tell(pick(f"ai_notice_{key}", lines).format(who=who, where=where, **words))

    def _finished(self, who: str, project: str, seconds: float) -> None:
        try:
            least = float(self._config().get("ai_notice_min_seconds", MIN_SECONDS))
        except (TypeError, ValueError):
            least = MIN_SECONDS
        if seconds >= least:
            took = _took(seconds)
            self._say("finished", _FINISHED, who, project, took=f", después de {took}" if took else "")

    def _needs_him(self, who: str, project: str, why: str) -> None:
        self._say("waiting", _NEEDS_HIM, who, project, why=why)

    # --- Claude Code -------------------------------------------------------------------------
    def _claude_sessions(self) -> Iterator[dict]:
        for path in (self.home / ".claude" / "sessions").glob("*.json"):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
                session = {"id": str(row["sessionId"]), "status": str(row["status"]),
                           "changed": float(row.get("statusUpdatedAt") or row["updatedAt"]) / 1000,
                           "project": self._project(row.get("cwd")),
                           "why": _WHY.get(row.get("waitingFor"), "necesita algo tuyo")}
                if self._alive(int(row["pid"]), row.get("procStart")):
                    yield session
            except (OSError, ValueError, KeyError, TypeError):
                continue  # half written, or another version's format

    def _he_stopped_it(self, session_id: str) -> bool:
        """The last thing in the session is his own interruption."""
        try:
            path = next((self.home / ".claude" / "projects").glob(f"*/{session_id}.jsonl"), None)
            rows = [r for r in _objects(_tail(path)) if r.get("type") in ("user", "assistant")] if path else []
        except OSError:
            return False
        return bool(rows) and rows[-1]["type"] == "user" and "[Request interrupted" in json.dumps(rows[-1])

    def _look_at_claude(self, now: float) -> None:
        live = set()
        for s in self._claude_sessions():
            live.add(s["id"])
            seen = self._claude.get(s["id"])
            if seen is None:
                old_wait = self._first and s["status"] == "waiting"
                seen = self._claude[s["id"]] = {"since": None, "told": s["changed"] if old_wait else None}
            if s["status"] in ("busy", "waiting") and seen["since"] is None:
                seen["since"] = s["changed"]
            if now - s["changed"] < SETTLE_S:
                continue
            if s["status"] == "waiting" and seen["told"] != s["changed"]:
                seen["told"] = s["changed"]
                self._needs_him(CLAUDE, s["project"], s["why"])
            elif s["status"] == "idle" and seen["since"] is not None:
                worked, seen["since"] = s["changed"] - seen["since"], None
                if not self._he_stopped_it(s["id"]):
                    self._finished(CLAUDE, s["project"], worked)
        for gone in set(self._claude) - live:
            del self._claude[gone]

    # --- Codex -------------------------------------------------------------------------------
    def _codex_session(self, path: Path) -> dict:
        with path.open(encoding="utf-8", errors="replace") as fh:
            meta = next(_objects([fh.readline()]), {}).get("payload") or {}
        his = not isinstance(meta.get("source"), dict) and meta.get("originator") != "codex_exec"
        return {"offset": 0, "project": self._project(meta.get("cwd")), "his": his, "since": None}

    def _look_at_codex(self, now: float) -> None:
        for path in (self.home / ".codex" / "sessions").rglob("*.jsonl"):
            try:
                stat = path.stat()
                known = self._codex.get(path)
                if known and stat.st_size == known["offset"]:
                    continue
                if self._first and time.time() - stat.st_mtime > RECENT_S:
                    self._codex[path] = {"offset": stat.st_size, "project": None}
                    continue
                if known is None or known["project"] is None:  # new, or an old one he took up again
                    fresh = self._codex_session(path)
                    fresh["offset"] = known["offset"] if known else 0
                    known = self._codex[path] = fresh
                self._read_codex(path, known, stat.st_size, now)
            except (OSError, AttributeError):
                continue

    def _read_codex(self, path: Path, known: dict, size: int, now: float) -> None:
        start = max(known["offset"], size - 8 * TAIL_BYTES)
        with path.open("rb") as fh:
            fh.seek(start)
            data = fh.read(size - start)
        end = data.rfind(b"\n") + 1  # the last line may still be on its way
        known["offset"] = start + end
        if not known["his"]:
            return
        for row in _objects(data[:end].decode("utf-8", "replace").splitlines()):
            event = row.get("payload")
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "task_started":
                known["since"] = now
            elif kind in ("task_complete", "turn_aborted"):
                known["since"] = None
                if kind == "task_complete" and not self._first:
                    self._finished(CODEX, known["project"], (event.get("duration_ms") or 0) / 1000)
            elif (kind == "function_call" and not self._first
                  and str(event.get("name")).startswith("request_user_input")):
                self._needs_him(CODEX, known["project"], _WHY["input needed"])

    # --- running -----------------------------------------------------------------------------
    def tick(self) -> None:
        now = self._clock()
        self._look_at_claude(now)
        self._look_at_codex(now)
        self._first = False

    def sessions(self) -> list[dict]:
        """{who, project, why it waits for him or "", seconds at work} per session that has something to do."""
        now, found = self._clock(), []
        for s in self._claude_sessions():
            if s["status"] in ("waiting", "busy"):
                since = (self._claude.get(s["id"]) or {}).get("since") or s["changed"]
                found.append({"who": CLAUDE, "project": s["project"], "why": s["why"] if s["status"] == "waiting" else "",
                              "seconds": now - since})
        for path, known in list(self._codex.items()):
            try:
                if known.get("since") and time.time() - path.stat().st_mtime < RECENT_S:
                    found.append({"who": CODEX, "project": known["project"], "why": "", "seconds": now - known["since"]})
            except OSError:
                continue
        return found

    def now_working(self) -> list[str]:
        """One line per session at work or waiting for him."""
        lines = []
        for s in self.sessions():
            where = f" en {s['project']}" if s["project"] else ""
            lines.append(f"{s['who']}{where}: {s['why']}" if s["why"] else self._working_line(s["who"], where, s["seconds"]))
        return lines

    @staticmethod
    def _working_line(who: str, where: str, seconds: float) -> str:
        took = _took(seconds)
        return f"{who}{where}: trabajando" + (f" hace {took}" if took else ", recién empieza")

    def start(self) -> None:
        global _active
        if self._thread is not None and self._thread.is_alive():
            return
        _active = self
        self._stop.clear()

        def loop() -> None:
            failed = False
            while True:
                try:
                    self.tick()
                    failed = False
                except Exception as exc:
                    if not failed:  # once, not every 5 s
                        print(f"[ERIS] AI notice check failed: {type(exc).__name__}: {exc}")
                    failed = True
                if self._stop.wait(CHECK_SECONDS):
                    return
        self._thread = threading.Thread(target=loop, daemon=True, name="eris-ai-notice")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()


def sessions() -> list[dict]:
    """The AIs at work now, as her own watcher sees them; nothing while it does not run."""
    return _active.sessions() if _active is not None else []


def now_working() -> list[str]:
    """What the AIs on this PC are doing, also when ERIS's own watcher is not running."""
    watcher = _active
    if watcher is None:
        watcher = AiNoticeWatcher(tell=lambda _text: None)
        watcher.tick()
    return watcher.now_working()


def set_enabled(on: bool, min_seconds: Optional[float] = None) -> None:
    from memory.config_manager import load_api_keys, save_api_keys
    keys = load_api_keys()
    keys["ai_notice_enabled"] = bool(on)
    if min_seconds is not None:
        keys["ai_notice_min_seconds"] = min_seconds
    save_api_keys(keys)
