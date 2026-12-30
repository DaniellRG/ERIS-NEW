"""One engine for every reminder, alarm and scheduled notice.

`reminder`, `reminders`, `scheduler`, `alarm_manager`, `task_scheduler` and
`cron_scheduler` are thin adapters over it. Entries live in
``data/reminders.json``, one daemon thread fires them, and the runtime's
notifier (`set_notifier`, core/runtime/startup.py) says them out loud. A time
that is not understood schedules nothing. A stored text is only spoken: no
command is ever run from here.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Optional

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "reminders.json"
LATE_AFTER = 120      # seconds past its time that count as "she was off"
KEEP_DONE = 100       # finished entries kept in the store
VOICE_READY_S = 40    # her voice needs this long after start; due ones wait

_LOCK = threading.RLock()
_wake = threading.Event()
_thread: Optional[threading.Thread] = None
_notifier: Optional[Callable[[str], None]] = None
_ready_at = 0.0  # time.monotonic() from which due entries may be said


def _now() -> datetime:
    return datetime.now()


# ── Understanding a time ──

_NUMBERS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6,
            "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12, "quince": 15,
            "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
            "one": 1, "two": 2, "three": 3, "five": 5, "ten": 10}
_WEEKDAYS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6,
             "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_MONTHS = {m: i for i, m in enumerate(
    ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
     "octubre", "noviembre", "diciembre"), 1)}
_DAY = "|".join(_WEEKDAYS)
_UNITS = (("semanas?|weeks?", 604800), ("dias?|days?|d", 86400), ("horas?|hours?|hrs?|hs?", 3600),
          ("minutos?|minutes?|mins?|m", 60), ("segundos?|seconds?|segs?|secs?|s", 1))
_DAY_NAMES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def _plain(text: Any) -> str:
    t = unicodedata.normalize("NFD", str(text or "").lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"\b([ap])\.?\s?m\b\.?", r"\1m", t)
    t = re.sub(r"\b(" + "|".join(_NUMBERS) + r")\b", lambda m: str(_NUMBERS[m[1]]), t)
    return re.sub(r"\s+", " ", t).strip()


def _duration(t: str) -> int:
    """Seconds in "1h30m", "2 horas y media", "media hora"... 0 when there is none."""
    total = 0.0
    if re.search(r"(?<!y )\bmedia hora\b|\bhalf an hour\b", t):
        total += 1800
    if re.search(r"\b(1 )?cuarto de hora\b", t):
        total += 900
        t = re.sub(r"\b(1 )?cuarto de hora\b", " ", t)
    for units, seconds in _UNITS:
        for m in re.finditer(r"(\d+(?:[.,]\d+)?)\s*(?:" + units + r")(?![a-z])( y media| y cuarto)?", t):
            total += float(m[1].replace(",", ".")) * seconds
            total += {" y media": 0.5, " y cuarto": 0.25}.get(m[2] or "", 0) * seconds
    return int(total)


def _clock(t: str) -> Optional[tuple]:
    """(hour, minute, sure) said in ``t``; ``sure`` is False for a bare "a las 5"."""
    if re.search(r"\bmediodia\b|\bnoon\b", t):
        return 12, 0, True
    if re.search(r"\bmedianoche\b|\bmidnight\b", t):
        return 0, 0, True
    m = (re.search(r"\b(\d{1,2}):(\d{2})(?::\d{2})?()()(?!\d)", t)
         or re.search(r"\b(?:a las?|para las?|sobre las?|tipo|at) (\d{1,2})(?:\.(\d{2}))?"
                      r"(?: ?hs?\b| horas\b)?(?: (y media|y cuarto|menos cuarto)|(?: y (\d{1,2})\b))?", t)
         or re.search(r"\b(\d{1,2})()()()(?= ?[ap]m\b)", t))
    if not m:
        return None
    hour, minute = int(m[1]), int(m[2] or m[4] or 0)
    if m[3]:
        extra = {"y media": 30, "y cuarto": 15, "menos cuarto": -15}[m[3]]
        hour, minute = (hour, extra) if extra > 0 else (hour - 1, 45)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return -1, 0, True
    if re.search(r"\d ?pm\b|(de|a|por) la (tarde|noche)|esta (tarde|noche)", t):
        if hour == 12 and "noche" in t:
            hour = 0
        elif hour < 12:
            hour += 12
        return hour, minute, True
    if re.search(r"\d ?am\b|(de|a|por) la (manana|madrugada)", t):
        return hour % 12 if hour == 12 else hour, minute, True
    # "08:30" and "14:30" are 24 h times; "a las 5" may be either half of the day
    return hour, minute, hour == 0 or hour >= 12 or bool(re.search(r"\b\d{2}:\d{2}", t))


def _date(t: str, now: datetime) -> Optional[datetime]:
    """The day said in ``t`` (at midnight), ``None`` without one; ValueError if impossible."""
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    m = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        return datetime(int(m[1]), int(m[2]), int(m[3]))
    m = (re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", t)
         or re.search(r"\b(\d{1,2}) de (" + "|".join(_MONTHS) + r")(?: (?:de|del) (\d{4}))?", t))
    if m:
        month = _MONTHS.get(m[2]) or int(m[2])
        day = datetime(int(m[3] or now.year), month, int(m[1]))
        return day.replace(year=day.year + 1) if day < today and not m[3] else day
    if re.search(r"\bpasado manana\b", t):
        return today + timedelta(days=2)
    if re.search(r"(?<!la )\bmanana\b|\btomorrow\b", t):
        return today + timedelta(days=1)
    if re.search(r"\bhoy\b|\btoday\b|\besta (tarde|noche|manana)\b", t):
        return today
    return None


def _part_of_day(t: str) -> tuple:
    if re.search(r"\bnoche\b", t):
        return 21, 0
    if re.search(r"\btarde\b", t):
        return 16, 0
    return 9, 0


def _parse_repeat(t: str) -> Optional[str]:
    if re.search(r"de lunes a viernes|dias de semana|dias habiles|\bweekdays?\b", t):
        return "weekdays"
    m = re.search(r"\b(?:cada|todos los|every) (" + _DAY + r")\b", t)
    if m:
        return "weekly"
    if re.search(r"todos los dias|todas las (noches|mananas|tardes)|cada (dia|noche|manana|tarde)\b"
                 r"|\bdiari(o|a|amente)\b|\bdaily\b|\bevery day\b", t):
        return "daily"
    if re.search(r"\bsemanal(mente)?\b|\bcada semana\b|\btodas las semanas\b|\bweekly\b|\bevery week\b", t):
        return "weekly"
    if re.search(r"\bcada hora\b|\bhourly\b|\bevery hour\b", t):
        return "every:3600"
    if re.search(r"\b(cada|every) ", t):
        seconds = _duration(t)
        if seconds:
            return f"every:{max(60, seconds)}"
    return None


def next_time(when: datetime, repeat: Optional[str], now: datetime) -> Optional[datetime]:
    """The first time after ``now`` of an entry that was due at ``when``."""
    if not repeat:
        return None
    if repeat.startswith("every:"):
        step = int(repeat.split(":")[1])
        missed = max(0, int((now - when).total_seconds() // step))
        return when + timedelta(seconds=step * (missed + 1))
    step = timedelta(days=7 if repeat == "weekly" else 1)
    after = when + step
    while after <= now or (repeat == "weekdays" and after.weekday() >= 5):
        after += step
    return after


def parse_when(text: Any, now: Optional[datetime] = None) -> tuple:
    """(datetime, repeat) said in ``text``; (None, None) when it is not clear or already past."""
    now = now or _now()
    t = _plain(text)
    if not t:
        return None, None
    repeat = _parse_repeat(t)
    clock = _clock(re.sub(r"\d{4}-\d{1,2}-\d{1,2}t?", " ", t))
    if clock and clock[0] < 0:
        return None, None
    if repeat and repeat.startswith("every:") and not clock:
        return now + timedelta(seconds=int(repeat.split(":")[1])), repeat
    try:
        day = _date(t, now)
    except ValueError:
        return None, None

    weekday = re.search(r"\b(" + _DAY + r")\b", t)
    if weekday and repeat != "weekdays" and day is None:
        ahead = (_WEEKDAYS[weekday[1]] - now.weekday()) % 7
        day = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=ahead)
    else:
        weekday = None

    seconds = 0 if repeat else _duration(re.sub(r"\ba las?\b.*", " ", t) if clock else t)
    if not clock and day is None and not repeat:
        if re.fullmatch(r"\d+", t):  # a bare number is minutes
            seconds = int(t) * 60
        return (now + timedelta(seconds=seconds), None) if seconds else (None, None)
    if clock and day is None and seconds >= 86400:  # "en 2 días a las 9"
        day = (now + timedelta(seconds=seconds)).replace(hour=0, minute=0, second=0, microsecond=0)

    hour, minute, sure = clock or (*_part_of_day(t), True)
    base = day or now.replace(hour=0, minute=0, second=0, microsecond=0)
    when = base.replace(hour=hour, minute=minute)
    if not sure:
        if base.date() == now.date() and not repeat and not weekday:
            if when <= now and when + timedelta(hours=12) > now:
                when += timedelta(hours=12)  # "a las 5" said at 14:00 is 17:00
        elif hour <= 5:
            when += timedelta(hours=12)      # "mañana a las 3" is the afternoon
    if when <= now:
        if weekday:
            when += timedelta(days=7)
        elif repeat:
            when = next_time(when, "daily" if repeat == "weekdays" else repeat, now)
        elif day is None:
            when += timedelta(days=1)
        else:
            return None, None
    while repeat == "weekdays" and when.weekday() >= 5:
        when += timedelta(days=1)
    return when, repeat


def say_when(when: datetime, repeat: Optional[str] = None, now: Optional[datetime] = None) -> str:
    """The exact time in her words, so a misheard hour is noticed at once."""
    now = now or _now()
    clock = when.strftime("%H:%M")
    if repeat == "daily":
        return f"todos los días a las {clock}"
    if repeat == "weekdays":
        return f"de lunes a viernes a las {clock}"
    if repeat == "weekly":
        return f"todos los {_DAY_NAMES[when.weekday()].removesuffix('s') + 's'} a las {clock}"
    if repeat:
        seconds = int(repeat.split(":")[1])
        size = f"{seconds // 3600} h" if seconds % 3600 == 0 else f"{seconds // 60} min"
        return f"cada {size} (la próxima a las {clock})"
    days = (when.date() - now.date()).days
    if days == 0:
        return f"hoy a las {clock}"
    if days == 1:
        return f"mañana a las {clock}"
    return f"el {_DAY_NAMES[when.weekday()]} {when.day}/{when.month} a las {clock}"


# ── Store ──

def _load() -> list:
    try:
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except ValueError:  # keep the unreadable file: it may hold his reminders
        try:
            os.replace(DATA_FILE, DATA_FILE.with_suffix(".broken"))
        except OSError:
            pass
        print("[ERIS] Recordatorios: archivo ilegible, lo aparté como reminders.broken")
        return []
    except OSError:
        return []


def _save(entries: list) -> None:
    done = [r for r in entries if not r.get("active")]
    drop = {id(r) for r in done[:-KEEP_DONE]}
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = DATA_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps([r for r in entries if id(r) not in drop], indent=2, ensure_ascii=False),
                   encoding="utf-8")
    os.replace(tmp, DATA_FILE)


def _when(entry: dict) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(entry["trigger_at"])
    except (KeyError, TypeError, ValueError):
        return None


def active() -> list:
    with _LOCK:
        return [r for r in _load() if r.get("active")]


def add(text: str, when_text: Any, kind: str = "reminder", name: str = "", runs: int = 0) -> str:
    text, name = str(text or "").strip(), str(name or "").strip()
    if not text:
        return "Falta qué recordar. No programé nada: preguntale qué quiere que le recuerdes."
    now = _now()
    when, repeat = parse_when(when_text, now)
    if when is None:
        return (f"No programé nada: no entendí cuándo ('{when_text}') o esa hora ya pasó. "
                "Preguntale el día y la hora.")
    with _LOCK:
        entries = _load()
        if name:  # setting the same alarm again moves it
            for r in entries:
                if r.get("active") and r.get("name", "").lower() == name.lower():
                    r["active"] = False
        number = max((int(r.get("id") or 0) for r in entries), default=0) + 1
        entry = {"id": number, "text": text, "trigger_at": when.isoformat(timespec="seconds"),
                 "created_at": now.isoformat(timespec="seconds"), "active": True,
                 "kind": kind, "name": name, "repeat": repeat}
        if runs and repeat:
            entry["runs_left"] = int(runs)
        entries.append(entry)
        _save(entries)
    _ensure_thread()
    _wake.set()
    return f"Listo, #{number}: aviso {say_when(when, repeat, now)}: {_label(entry)}."


def _label(entry: dict) -> str:
    name, text = entry.get("name") or "", entry.get("text") or ""
    return f"{name}: {text}" if name and name.lower() not in text.lower() else text


def find(entries: list, ident: Any) -> Optional[dict]:
    """The active entry with this number, name or text (a part of it is enough)."""
    key = _plain(str(ident or "").lstrip("#"))
    alive = [r for r in entries if r.get("active")]
    if not key:
        return alive[0] if len(alive) == 1 else None
    for test in (lambda r: str(r.get("id")) == key,
                 lambda r: key in (_plain(r.get("name")), _plain(r.get("text"))),
                 lambda r: key in _plain(_label(r))):
        for r in alive:
            if test(r):
                return r
    return None


def change(ident: Any, action: str) -> str:
    """``remove``, ``pause`` or ``resume`` one entry."""
    with _LOCK:
        entries = _load()
        entry = find(entries, ident)
        if entry is None:
            return f"No encontré ese aviso ('{ident or ''}'). " + listing()
        if action == "remove":
            entry["active"] = False
        else:
            entry["paused"] = action == "pause"
        _save(entries)
    _wake.set()
    done = {"remove": "Cancelé", "pause": "Dejé en pausa", "resume": "Reactivé"}[action]
    return f"{done} #{entry['id']}: {_label(entry)}."


def clear(kind: Optional[str] = None) -> str:
    with _LOCK:
        entries = _load()
        chosen = [r for r in entries if r.get("active") and (kind is None or r.get("kind") == kind)]
        for r in chosen:
            r["active"] = False
        _save(entries)
    return f"Cancelé {len(chosen)} aviso(s)."


def snooze(ident: Any = "", minutes: int = 5) -> str:
    """Again in ``minutes``: the named one, else the last alarm that rang."""
    with _LOCK:
        entries = _load()
        rang = sorted((r for r in entries if r.get("fired_at")), key=lambda r: r["fired_at"])
        entry = find(entries, ident) if ident else None
        if entry is None and rang:
            key = _plain(ident)
            entry = next((r for r in reversed(rang) if not key or key in _plain(_label(r))), None)
    if entry is None:
        return "No hay ninguna alarma para posponer."
    if entry.get("active") and not entry.get("repeat"):
        change(entry["id"], "remove")
    return add(entry["text"], f"{max(1, int(minutes))} minutos", entry.get("kind") or "alarm",
               "" if entry.get("repeat") else entry.get("name") or "")


def listing(kind: Optional[str] = None) -> str:
    now = _now()
    lines = []
    for r in active():
        when = _when(r)
        if when is None or (kind and r.get("kind") != kind):
            continue
        paused = " (en pausa)" if r.get("paused") else ""
        lines.append(f"#{r['id']}: {_label(r)}, {say_when(when, r.get('repeat'), now)}{paused}")
    return f"Avisos activos ({len(lines)}):\n" + "\n".join(lines) if lines else "No hay avisos activos."


# ── Firing ──

def set_notifier(fn: Optional[Callable[[str], None]]) -> None:
    """The runtime's way to tell the owner (voice, log and tray). Due entries
    wait ``VOICE_READY_S`` so one that is late is not said before her voice loads."""
    global _notifier, _ready_at
    _notifier = fn
    _ready_at = time.monotonic() + VOICE_READY_S


def _sound(kind: str) -> None:
    def play():
        try:
            import winsound
            if kind == "alarm":
                for _ in range(5):
                    winsound.Beep(800, 200)
                    winsound.Beep(1000, 200)
            else:
                winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
        except Exception:
            pass
    threading.Thread(target=play, daemon=True).start()


def _to_phone(text: str) -> None:
    """He left the PC (5 min without mouse or keyboard): the phone gets it too."""
    try:
        from core import presence
        if presence.system_idle_seconds() >= 300:
            from core import telegram_channel
            telegram_channel.notify(text)
    except Exception:
        pass


def _deliver(entry: dict, late: Optional[datetime]) -> None:
    text = _label(entry)
    if late is not None:
        line = f"Esto era para {say_when(late).replace('hoy a', 'a')} y no pude avisarte antes: {text}."
    elif entry.get("kind") == "alarm":
        line = f"¡Alarma! {text}."
    else:
        line = f"Te recuerdo: {text}."
    line = re.sub(r"([.!?])\.$", r"\1", line)
    print(f"[ERIS] [RECORDATORIO] #{entry.get('id')}")
    _sound(entry.get("kind") or "reminder")
    try:
        if _notifier is not None:
            _notifier(line)
        else:
            print(f"[ERIS] {line}")
    except Exception as exc:
        print(f"[ERIS] Recordatorio sin voz: {type(exc).__name__}")
    _to_phone(line)


def tick() -> None:
    """Fire what is due: marked in the store first, so it is never said twice."""
    if time.monotonic() < _ready_at:
        return
    now, due = _now(), []
    with _LOCK:
        entries = _load()
        for r in entries:
            when = _when(r)
            if not r.get("active") or r.get("paused") or when is None or when > now:
                continue
            late = when if (now - when).total_seconds() > LATE_AFTER else None
            due.append((dict(r), late))
            r["fired_at"] = now.isoformat(timespec="seconds")
            after = next_time(when, r.get("repeat"), now)
            if "runs_left" in r:
                r["runs_left"] -= 1
                after = after if r["runs_left"] > 0 else None
            if after is None:
                r["active"] = False
            else:
                r["trigger_at"] = after.isoformat(timespec="seconds")
        if due:
            _save(entries)
    for entry, late in due:
        _deliver(entry, late)


def _loop() -> None:
    while True:
        wait = 30.0  # bounded: the PC may sleep or change its clock meanwhile
        try:
            tick()
            now = _now()
            times = [w for r in active() if not r.get("paused") and (w := _when(r))]
            if times:
                wait = min(wait, max(0.5, (min(times) - now).total_seconds()))
        except Exception as exc:
            print(f"[ERIS] Recordatorios: {type(exc).__name__}: {str(exc)[:120]}")
        _wake.wait(wait)
        _wake.clear()


def _ensure_thread() -> None:
    global _thread
    with _LOCK:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="eris-reminders", daemon=True)
            _thread.start()


def start() -> None:
    """Arm the stored entries at startup (they wait for the runtime's notifier)."""
    global _ready_at
    if _notifier is None:
        _ready_at = max(_ready_at, time.monotonic() + VOICE_READY_S)
    _ensure_thread()
