"""What ERIS remembers across GUI training runs.

Each run in memory/gui_training.json holds its exercise, outcome and the
lessons from its failed attempts. Before a new run, seed_lessons feeds back
what went wrong the last time (so she does not repeat it) and a reminder when
she has solved it before. summarize gives a readable recap for reflection.
"""
from __future__ import annotations


def _for(exercise_id: str, runs: list) -> list:
    return [r for r in runs if isinstance(r, dict) and r.get("exercise") == exercise_id]


def _at(run: dict) -> str:
    return str(run.get("at") or "")


# Lines that report the vision service failing, not a mistake ERIS made.
_OUTAGE_MARKERS = ("ningún modelo de visión respondió",)


def is_outage(text: str) -> bool:
    """True when ``text`` reports a vision-service outage (nothing to learn)."""
    return any(m in str(text or "") for m in _OUTAGE_MARKERS)


def seed_lessons(exercise_id: str, runs: list, max_lessons: int = 4) -> list:
    """Lessons to start the next run with: the last failed run's lessons, plus a
    hint when this exercise was solved before. Deduped and capped."""
    mine = _for(exercise_id, runs)
    if not mine:
        return []
    seeds: list[str] = []
    passed = [r for r in mine if r.get("passed")]
    if passed:
        best = min((r.get("attempts") or 99) for r in passed)
        seeds.append(f"Ya lograste este ejercicio antes (en {best} intento(s)): repetí lo que te funcionó "
                     "y evitá los errores de abajo.")
    failed = [r for r in mine if not r.get("passed") and r.get("lessons")]
    if failed:
        last = max(failed, key=_at)
        seeds.extend(str(x) for x in last.get("lessons", []) if not is_outage(x))
    out: list[str] = []
    for s in seeds:
        if s and s not in out:
            out.append(s)
    return out[:max_lessons]


def summarize(runs: list, day: str | None = None) -> str:
    """A short recap of training runs, optionally for one day (YYYY-MM-DD)."""
    rows = [r for r in runs if isinstance(r, dict)]
    if day:
        rows = [r for r in rows if _at(r).startswith(day)]
    scope = f"del {day}" if day else "en total"
    if not rows:
        return f"No hay entrenamientos {scope}."
    passed = sum(1 for r in rows if r.get("passed"))
    by_tier: dict[str, list] = {}
    by_app: dict[str, int] = {}
    recurring: dict[str, int] = {}
    for r in rows:
        by_tier.setdefault(r.get("tier", "?"), []).append(bool(r.get("passed")))
        by_app[r.get("app", "?")] = by_app.get(r.get("app", "?"), 0) + 1
        if not r.get("passed"):
            recurring[r.get("exercise", "?")] = recurring.get(r.get("exercise", "?"), 0) + 1
    lines = [f"Entrenamientos {scope}: {len(rows)}, logrados {passed} ({passed * 100 // len(rows)}%)."]
    lines.append("Por nivel: " + ", ".join(
        f"{t} {sum(v)}/{len(v)}" for t, v in sorted(by_tier.items())))
    lines.append("Apps practicadas: " + ", ".join(f"{a} x{n}" for a, n in sorted(by_app.items())))
    if recurring:
        worst = sorted(recurring.items(), key=lambda kv: -kv[1])
        lines.append("Todavía se le resisten: " + ", ".join(f"{e} ({n} fallos)" for e, n in worst))
    return "\n".join(lines)
