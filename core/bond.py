"""How close ERIS and her owner are, counted from what they really did together.

Days they shared, talks and jobs she finished come from the learning log
(``core.learning_log``); the days before that log began come from her own feelings
(``memory/emotional_core.json``). They are added up per year in ``data/bond.json``
(per PC, only numbers and dates, never a word of a talk), so they outlive the log.

The level only grows: being away, a bad day or a rough word never lower it, and she
never complains about them nor says how much is missing to keep the owner around.
``peek`` is what her prompt uses (it does not read the log). Idea: Capri desktop.
"""
from __future__ import annotations

import json
import math
import re
import threading
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Iterator, Optional

from core import safe_json

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "data" / "bond.json"
_FEELINGS = BASE / "memory" / "emotional_core.json"
_LOCK = threading.RLock()
_DAY = re.compile(r"20\d\d-\d\d-\d\d")
_SLOW = 120.0              # points to reach 63 of 100
YEAR_TALKS = 20            # a year with fewer talks is not told by herself

# From this level on: (level, name, how she says it)
STAGES = (
    (0, "Recién nos conocemos", "recién nos estamos conociendo"),
    (10, "Nos vamos conociendo", "nos vamos conociendo"),
    (25, "Hay confianza", "ya hay confianza"),
    (45, "Hay amistad", "ya es una amistad"),
    (65, "Mucha amistad", "es una amistad de las buenas"),
    (85, "Uña y carne", "somos uña y carne"),
)


# ── counting ──

def _events() -> Iterator[dict]:
    from core import learning_log
    return learning_log.read_events()


def _new_year() -> dict:
    return {"days": [], "talks": 0, "together": {}}


def _seed() -> dict:
    """The days they shared before the learning log began."""
    data = {"upto": 0.0, "years": {}, "told": 0}
    try:
        days = json.loads(_FEELINGS.read_text(encoding="utf-8")).get("days") or {}
    except (OSError, ValueError, AttributeError):
        days = {}
    for day in sorted(d for d in days if _DAY.fullmatch(str(d))):
        data["years"].setdefault(day[:4], _new_year())["days"].append(day)
    return data


def _load() -> dict:
    data = safe_json.load(FILE)
    return data if isinstance(data.get("years"), dict) else _seed()


def _fold(data: dict) -> bool:
    """Add what the log holds since the last time. True when there was something."""
    from core.informe_semanal import _TOGETHER
    upto = newest = float(data.get("upto") or 0)
    for event in _events():
        try:
            at = float(event.get("ts") or 0)
        except (TypeError, ValueError):
            continue
        if at <= upto:
            continue
        newest = max(newest, at)
        day = datetime.fromtimestamp(at).date().isoformat()
        talk = event.get("type") == "decision" and event.get("channel") != "presence"
        job = event.get("kind") == "tool_ok" and event.get("detail") in _TOGETHER
        if not (talk or job):
            continue
        year = data["years"].setdefault(day[:4], _new_year())
        if talk:
            data.setdefault("counting", day)     # talks are known from this day on
            year["talks"] += 1
            if day not in year["days"]:
                year["days"].append(day)
        else:
            name = _TOGETHER[event["detail"]][0]
            year["together"][name] = year["together"].get(name, 0) + 1
    data["upto"] = newest
    return newest > upto


def _current() -> dict:
    with _LOCK:
        try:
            data, safe = _load(), True
        except OSError:         # another program holds the file: count, but write nothing over it
            data, safe = _seed(), False
        if (_fold(data) or not FILE.exists()) and safe:
            try:
                safe_json.save(FILE, data)
            except OSError as exc:
                print(f"[ERIS] Bond not saved: {type(exc).__name__}")
        return data


def level(days: int, talks: int, jobs: int) -> int:
    """0 to 100: a day together weighs as much as ten talks or five jobs."""
    points = days + talks / 10 + jobs / 5
    return min(100, round(100 * (1 - math.exp(-points / _SLOW))))


def stage(of_level: int) -> int:
    return max(i for i, (needs, *_rest) in enumerate(STAGES) if of_level >= needs)


def _summary(data: dict) -> dict:
    days = sorted({d for year in data["years"].values() for d in year["days"]})
    talks = sum(year["talks"] for year in data["years"].values())
    together: Counter = Counter()
    for year in data["years"].values():
        together.update(year["together"])
    now = level(len(days), talks, sum(together.values()))
    return {"level": now, "step": stage(now), "stage": STAGES[stage(now)][1], "days": len(days),
            "since": days[0] if days else "", "counting": data.get("counting", ""), "talks": talks, "together": dict(together)}


def count(now: Optional[float] = None) -> dict:
    """Everything up to now, with what the log added since the last time."""
    return _summary(_current())


def peek() -> dict:
    """The last count, without reading the log."""
    with _LOCK:
        try:
            if FILE.exists():
                return _summary(_load())
        except OSError:
            pass
        return count()


# ── the year ──

def _minutes(since: str, until: str) -> dict:
    """Minutes of focus and of study between two days, both included."""
    out = {"focus": 0, "study": 0}
    try:
        from core import focus_mode, study
        out["focus"] = sum(r["minutes"] for r in focus_mode.rounds_since(since) if r["day"] <= until)
        out["study"] = round(sum(sum(titles.values()) for day, titles in study.progress()["minutes"].items()
                                 if since <= day <= until and isinstance(titles, dict)))
    except Exception as exc:
        print(f"[ERIS] Bond, minutes: {type(exc).__name__}")
    return out


def year(of: int, now: Optional[float] = None) -> dict:
    data = _current()
    found = data["years"].get(str(of)) or _new_year()
    months = Counter(day[5:7] for day in found["days"])
    return {"year": of, "since": min(found["days"], default=""), "counting": data.get("counting", ""), "days": len(set(found["days"])), "talks": found["talks"], "together": dict(found["together"]),
            "month": int(months.most_common(1)[0][0]) if len(months) > 1 else 0,
            **_minutes(f"{of}-01-01", f"{of}-12-31")}


_MONTHS = ("", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
           "octubre", "noviembre", "diciembre")


def _many(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _since_when(found: dict) -> str:
    """Talks were not counted at first: say so instead of telling a low number as the whole."""
    counting = found["counting"]
    if not counting or counting <= found["since"]:
        return ""
    day = date.fromisoformat(counting)
    return f" (las cuento desde el {day.day} de {_MONTHS[day.month]})"


def together_told(together: dict, most: int = 4) -> str:
    from core.informe_semanal import _TOGETHER, _and
    plural = dict(_TOGETHER.values())
    top = sorted(together.items(), key=lambda item: -item[1])[:most]
    return _and([_many(n, one, plural.get(one, one)) for one, n in top]) if top else ""


def year_told(of: int, now: Optional[float] = None) -> str:
    """The year in a few sentences, or "" when there is nothing to tell."""
    from core.informe_semanal import _spent
    found = year(of, now)
    if not found["days"]:
        return ""
    lines = [f"En {of} estuvimos juntos {_many(found['days'], 'día', 'días')}"
             + (f" y charlamos {_many(found['talks'], 'vez', 'veces')}{_since_when(found)}." if found["talks"] else ".")]
    if found["month"]:
        lines.append(f"El mes que más nos vimos fue {_MONTHS[found['month']]}.")
    if found["together"]:
        lines.append(f"Entre lo que hicimos: {together_told(found['together'])}.")
    if found["focus"]:
        lines.append(f"Te concentraste {_spent(found['focus'])}.")
    if found["study"]:
        lines.append(f"Estudiamos {_spent(found['study'])}.")
    return " ".join(lines)


def tell_year_if_due(say: Callable[[str], None], now: Optional[float] = None) -> bool:
    """Once a year, from December 30 to January 7."""
    today = date.fromtimestamp(now) if now is not None else date.today()
    of = (today - timedelta(days=7)).year
    if not ((today.month, today.day) >= (12, 30) or (today.month == 1 and today.day <= 7)):
        return False
    with _LOCK:
        data = _current()
        found = data["years"].get(str(of))
        if int(data.get("told") or 0) >= of or not found or found["talks"] < YEAR_TALKS:
            return False
        data["told"] = of
        try:
            safe_json.save(FILE, data)      # marked first: never told twice
        except OSError:
            return False
    say(year_told(of, now) + " Gracias por este año.")
    return True


# ── in words ──

def told(found: Optional[dict] = None) -> str:
    """What she answers to 'how close are we?'."""
    found = count() if found is None else found
    line = f"Para mí, {STAGES[found['step']][2]}."
    if found["days"]:
        since = date.fromisoformat(found["since"])
        line += (f" Llevamos {_many(found['days'], 'día', 'días')} compartidos desde el {since.day} de "
                 f"{_MONTHS[since.month]} de {since.year}")
        line += f" y {_many(found['talks'], 'charla', 'charlas')}{_since_when(found)}." if found["talks"] else "."
    did = together_told(found["together"])
    return line + (f" Entre lo que hicimos: {did}." if did else "")
