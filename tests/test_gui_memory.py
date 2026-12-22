"""gui_memory: ERIS remembers across training runs — past lessons seed the next run."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import gui_memory as gm  # noqa: E402


def _run(exercise, passed, lessons=None, at="2026-12-14 10:00:00", tier="facil", app="Calc", attempts=1):
    return {"exercise": exercise, "passed": passed, "lessons": lessons or [], "at": at,
            "tier": tier, "app": app, "attempts": attempts}


def test_no_history_gives_no_seed():
    assert gm.seed_lessons("x", []) == []


def test_lessons_from_the_last_failed_run_are_recalled():
    runs = [_run("x", False, ["- fallo: no encontré el botón", "- fallo: se abrió la Store"])]
    seeds = gm.seed_lessons("x", runs)
    assert any("Store" in s for s in seeds)


def test_a_past_success_adds_a_winning_hint():
    runs = [_run("x", True, attempts=2)]
    seeds = gm.seed_lessons("x", runs)
    assert any("lograste" in s.lower() for s in seeds)


def test_other_exercises_are_ignored():
    runs = [_run("y", False, ["- fallo ajeno"])]
    assert gm.seed_lessons("x", runs) == []


def test_only_the_most_recent_failed_run_is_used():
    runs = [_run("x", False, ["- viejo"], at="2026-12-01 09:00:00"),
            _run("x", False, ["- nuevo"], at="2026-12-14 09:00:00")]
    seeds = gm.seed_lessons("x", runs)
    assert any("nuevo" in s for s in seeds) and not any("viejo" in s for s in seeds)


def test_seeds_are_capped_and_deduped():
    runs = [_run("x", False, ["- a", "- a", "- b", "- c", "- d", "- e"])]
    seeds = gm.seed_lessons("x", runs, max_lessons=3)
    assert len(seeds) <= 3 and len(seeds) == len(set(seeds))


def test_summary_counts_passed_and_total_for_a_day():
    runs = [_run("a", True, at="2026-12-14 10:00:00"),
            _run("b", False, at="2026-12-14 11:00:00"),
            _run("c", True, at="2026-12-13 10:00:00")]
    text = gm.summarize(runs, day="2026-12-14")
    assert "2" in text and "1" in text  # 2 run that day, 1 passed


def test_summary_without_a_day_covers_everything():
    runs = [_run("a", True), _run("b", True)]
    assert "2" in gm.summarize(runs)


def test_summary_handles_no_runs():
    assert gm.summarize([]) and gm.summarize([], day="2026-12-14")


def test_seed_lessons_drops_vision_outages():
    runs = [{"exercise": "x", "passed": False, "at": "2026-12-15 10:00:00", "lessons": [
        "- Intento 1: Lo que hizo ERIS: No lo logré: no pude decidir el siguiente paso (ningún modelo de visión respondió: HTTP 429)",
        "- Intento 2: El archivo quedó en Documentos."]}]
    assert gm.seed_lessons("x", runs) == ["- Intento 2: El archivo quedó en Documentos."]
