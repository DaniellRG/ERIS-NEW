"""'Eris, concentración 25 minutos': he works, she keeps quiet and minds the clock.

A session is rounds of work and rest. While he works she starts nothing on her
own (small talk, comments, alerts); what he asked for still sounds (reminders,
"avisame cuando") and she answers when he talks to her. She tells him when each
rest begins and ends. The minutes of every round stay in ``data/focus.json`` (per
PC) for the weekly report. A session survives a restart; one whose round ended
while the PC was off is closed without a word. Idea: Capri.
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

BASE = Path(__file__).resolve().parent.parent
DATA_FILE = BASE / "data" / "focus.json"
MINUTE = 60.0              # seconds in a minute (tests shorten it)
WORK, REST = 25, 5         # default minutes
LONG_WORK, LONG_REST = 50, 10
MAX_WORK, MAX_REST, MAX_ROUNDS, ROUNDS = 180, 60, 12, 4
LATE_S = 600.0             # a change of round missed by more than this: the PC was off or asleep
KEEP = 2000                # rounds kept in the file
POSE_EVERY_S = 30.0        # how often she tries to sit down to read while he works

_LOCK = threading.RLock()
_state: Optional[dict] = None
_thread: Optional[threading.Thread] = None
_notifier: Optional[Callable[[str], None]] = None
_pose_at = 0.0


def set_notifier(fn: Optional[Callable[[str], None]]) -> None:
    global _notifier
    _notifier = fn


def _tell(text: str) -> None:
    try:
        (_notifier or (lambda line: print(f"[ERIS] {line}")))(text)
    except Exception as exc:
        print(f"[ERIS] Focus could not speak: {exc}")


# ── the file ──

def _data() -> dict:
    global _state
    if _state is None:
        try:
            data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        history = data.get("history")
        current = data.get("current")
        _state = {"current": current if isinstance(current, dict) and "until" in current else None,
                  "history": [h for h in history if isinstance(h, dict)] if isinstance(history, list) else []}
    return _state


def _save() -> None:
    data = _data()
    data["history"] = data["history"][-KEEP:]
    try:
        DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = DATA_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, DATA_FILE)
    except OSError as exc:
        print(f"[ERIS] Focus not saved: {exc}")


def _count(minutes: float, finished: bool) -> int:
    """Keep the minutes of this round; under one minute is nothing."""
    minutes = int(minutes)
    if minutes < 1:
        return 0
    current = _data()["current"]
    began = datetime.fromtimestamp(current["began"])
    _data()["history"].append({"day": began.strftime("%Y-%m-%d"), "at": began.strftime("%H:%M"),
                               "minutes": minutes, "topic": current["topic"], "finished": finished})
    return minutes


# ── what he asks ──

def _number(value, default: int, top: int) -> int:
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return default
    return max(1, min(top, number)) if number > 0 else default


def _clock(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%H:%M")


def start(minutes=None, topic: str = "", rest=None, rounds=None, now: Optional[float] = None) -> dict:
    now = time.time() if now is None else now
    work = _number(minutes, WORK, MAX_WORK)
    with _LOCK:
        if _data()["current"]:
            _close(now)
        current = {"topic": " ".join(str(topic or "").split())[:80], "work": work,
                   "rest": _number(rest, LONG_REST if work >= LONG_WORK else REST, MAX_REST),
                   "rounds": _number(rounds, ROUNDS, MAX_ROUNDS), "round": 1, "phase": "work",
                   "began": now, "until": now + work * MINUTE}
        _data()["current"] = current
        _save()
        _ensure_thread()
        return dict(current)


def _close(now: float) -> int:
    """End the session, keeping what he did of this round. Its minutes."""
    current = _data()["current"]
    done = 0
    if current["phase"] == "work":
        done = _count(min(now, current["until"]) / MINUTE - current["began"] / MINUTE, False)
    _data()["current"] = None
    _save()
    return done


def stop(now: Optional[float] = None) -> Optional[int]:
    """Minutes of the round he left, or None when there was no session."""
    with _LOCK:
        if not _data()["current"]:
            return None
        minutes = _close(time.time() if now is None else now)
    _stand_up()
    return minutes


def current() -> Optional[dict]:
    with _LOCK:
        found = _data()["current"]
        return dict(found) if found else None


def quiet(now: Optional[float] = None) -> bool:
    """He is working: she starts nothing on her own."""
    try:
        found = current()
    except Exception:
        return False
    return bool(found and found["phase"] == "work" and (time.time() if now is None else now) < found["until"])


def left(session: dict, now: Optional[float] = None) -> int:
    """Whole minutes to the end of this phase, never under 1."""
    return max(1, round((session["until"] - (time.time() if now is None else now)) / MINUTE))


def note() -> str:
    """What her brain should know this turn."""
    found = current()
    if not found:
        return ""
    about = f" con «{found['topic']}»" if found["topic"] else ""
    if found["phase"] == "rest":
        return (f"[CONCENTRACIÓN] Está en el descanso{about} hasta las {_clock(found['until'])} "
                f"(ronda {found['round']} de {found['rounds']}).")
    return (f"[CONCENTRACIÓN] Está concentrado{about} hasta las {_clock(found['until'])} (ronda {found['round']} "
            f"de {found['rounds']}). Contestá en una o dos frases y no abras otro tema.")


def rounds_since(day: str) -> list:
    """The rounds from that day (YYYY-MM-DD) on."""
    with _LOCK:
        return [dict(h) for h in _data()["history"] if str(h.get("day", "")) >= day]


# ── the clock ──

def tick(now: Optional[float] = None) -> None:
    now = time.time() if now is None else now
    line = ""
    with _LOCK:
        found = _data()["current"]
        if not found or now < found["until"]:
            return
        late = now - found["until"] > LATE_S
        about = f" con «{found['topic']}»" if found["topic"] else ""
        if found["phase"] == "work":
            _count(found["work"], True)
            last = found["round"] >= found["rounds"]
            if late or last:
                _data()["current"] = None
                total = found["work"] * found["rounds"]
                line = "" if late else (f"Listo, terminaste{about}: {found['rounds']} "
                                        f"ronda{'s' if found['rounds'] > 1 else ''}, {total} minutos. Muy bien.")
            else:
                found.update(phase="rest", until=now + found["rest"] * MINUTE)
                line = (f"Se cumplieron los {found['work']} minutos. Descansá {found['rest']}, "
                        "yo te aviso para seguir.")
        elif late:
            _data()["current"] = None
        else:
            found.update(phase="work", round=found["round"] + 1, began=now, until=now + found["work"] * MINUTE)
            line = f"Se terminó el descanso. Vamos con la ronda {found['round']} de {found['rounds']}{about}."
        _save()
    if line:
        _tell(line)
        if not quiet(now):
            _stand_up()


# ── her body keeps him company ──

def _sit_and_read(now: float) -> None:
    """While he works she reads next to him; she gets up by herself when he talks to her."""
    global _pose_at
    if now < _pose_at:
        return
    _pose_at = now + POSE_EVERY_S
    try:
        from core import eris_body
        body = eris_body.get()
        found = current()
        if body is not None and found and now - found["began"] > POSE_EVERY_S and body.at_ease():
            body.do("leer", seconds=min(1800.0, max(30.0, found["until"] - now)), own=True)
    except Exception as exc:
        print(f"[ERIS] Focus pose: {type(exc).__name__}: {exc}")


def _stand_up() -> None:
    try:
        from core import eris_body
        body = eris_body.get()
        if body is not None and body.online:
            body.order("stop")
    except Exception as exc:
        print(f"[ERIS] Focus pose: {type(exc).__name__}: {exc}")


def _loop() -> None:
    global _thread
    while True:
        try:
            tick()
            if quiet():
                _sit_and_read(time.time())
        except Exception as exc:
            print(f"[ERIS] Focus: {type(exc).__name__}: {exc}")
        with _LOCK:
            if not _data()["current"]:
                _thread = None
                return
        time.sleep(1.0)


def _ensure_thread() -> None:
    global _thread
    with _LOCK:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, daemon=True, name="eris-focus")
            _thread.start()


def resume() -> None:
    """At her start: go on with the session a restart cut."""
    if current():
        _ensure_thread()
