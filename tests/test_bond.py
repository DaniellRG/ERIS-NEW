"""How close she feels: real things done together, never lowered, never a complaint."""
import json
from datetime import datetime

import pytest

from core import bond


def _ts(day, hour=12):
    return datetime.fromisoformat(f"{day}T{hour:02d}:00:00").timestamp()


def _talk(day, channel="cascade", hour=12):
    return {"type": "decision", "channel": channel, "ts": _ts(day, hour)}


def _job(day, tool, hour=12):
    return {"type": "signal", "kind": "tool_ok", "detail": tool, "ts": _ts(day, hour)}


@pytest.fixture
def life(tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr(bond, "FILE", tmp_path / "bond.json")
    monkeypatch.setattr(bond, "_FEELINGS", tmp_path / "emotional_core.json")
    monkeypatch.setattr(bond, "_events", lambda: iter(events))
    monkeypatch.setattr(bond, "_minutes", lambda since, until: {"focus": 0, "study": 0})
    return events


def test_nothing_yet_is_a_beginning(life):
    now = bond.count(now=_ts("2026-12-28"))
    assert now["level"] == 0 and now["days"] == 0 and now["stage"] == bond.STAGES[0][1]
    assert "recién" in bond.told(now).lower()


def test_days_talks_and_jobs_are_counted_once(life):
    life += [_talk("2026-12-24"), _talk("2026-12-24", hour=13), _talk("2026-12-26"),
             _talk("2026-12-26", channel="presence"), _job("2026-12-26", "draw_picture"),
             _job("2026-12-26", "window_manager")]
    first = bond.count(now=_ts("2026-12-28"))
    assert (first["days"], first["talks"], first["together"]) == (2, 3, {"dibujo": 1})
    assert bond.count(now=_ts("2026-12-28")) == first
    life.append(_talk("2026-12-28"))
    assert bond.count(now=_ts("2026-12-28", 14))["talks"] == 4


def test_what_was_counted_stays_when_the_log_is_gone_and_never_goes_down(life):
    life += [_talk(f"2026-11-{d:02d}") for d in range(1, 29)]
    before = bond.count(now=_ts("2026-11-28", 14))
    life.clear()
    after = bond.count(now=_ts("2027-06-01"))
    assert after["level"] == before["level"] > 0 and after["days"] == 28


def test_the_days_before_the_log_come_from_her_feelings(life):
    bond._FEELINGS.write_text(json.dumps({"days": {"2026-11-12": {}, "2026-11-18": {}, "nonsense": {}}}), encoding="utf-8")
    life.append(_talk("2026-12-24"))
    now = bond.count(now=_ts("2026-12-28"))
    assert now["days"] == 3 and now["since"] == "2026-11-12"


def test_the_level_grows_slowly_and_has_a_stage_for_every_step(life):
    levels = [bond.level(days, days * 10, days) for days in (0, 1, 30, 120, 365, 2000)]
    assert levels == sorted(levels) and levels[0] == 0 and levels[1] < 10 and levels[-1] <= 100
    assert 20 < levels[2] < 50 and levels[4] > 85
    assert [bond.stage(n) for n in (0, 100)] == [0, len(bond.STAGES) - 1]
    from actions.emotional_growth import RELATIONSHIP_STAGES
    assert len(bond.STAGES) == len(RELATIONSHIP_STAGES)


def test_the_year_is_only_that_year(life):
    life += [_talk("2026-12-30"), _talk("2026-12-31"), _talk("2027-01-02"), _job("2027-01-02", "flow_image")]
    now = _ts("2027-01-03")
    assert bond.year(2026, now=now)["days"] == 2 and bond.year(2027, now=now)["together"] == {"imagen": 1}
    said = bond.year_told(2026, now=now)
    assert "2026" in said and "2 días" in said and "imagen" not in said
    assert bond.year_told(2025, now=now) == ""


def test_the_year_is_told_once_at_its_end(life):
    life += [_talk(f"2026-12-{d:02d}", hour=h) for d in range(1, 21) for h in (10, 12)]
    said = []
    assert not bond.tell_year_if_due(said.append, now=_ts("2026-12-29"))
    assert bond.tell_year_if_due(said.append, now=_ts("2026-12-31"))
    assert not bond.tell_year_if_due(said.append, now=_ts("2027-01-02"))
    assert len(said) == 1 and "2026" in said[0]


def test_a_pc_that_was_off_tells_the_old_year_in_january(life):
    life += [_talk(f"2026-12-{d:02d}", hour=h) for d in range(1, 21) for h in (10, 12)]
    said = []
    assert bond.tell_year_if_due(said.append, now=_ts("2027-01-04")) and "2026" in said[0]
    assert not bond.tell_year_if_due(said.append, now=_ts("2027-01-20"))


def test_a_year_with_almost_nothing_is_not_told(life):
    life.append(_talk("2026-12-30"))
    assert not bond.tell_year_if_due(lambda _: None, now=_ts("2026-12-31"))


def test_being_away_is_never_held_against_anyone(life):
    life += [_talk("2026-11-01"), _talk("2026-11-02")]
    said = bond.told(bond.count(now=_ts("2027-05-01"))).lower()
    assert not any(word in said for word in ("extrañ", "abandon", "hace mucho", "bajó", "perd"))


def test_a_file_in_use_changes_nothing(life, monkeypatch):
    life.append(_talk("2026-12-24"))
    monkeypatch.setattr(bond.safe_json, "load", lambda *a, **k: (_ for _ in ()).throw(OSError("busy")))
    saved = []
    monkeypatch.setattr(bond.safe_json, "save", lambda *a, **k: saved.append(a))
    assert bond.count(now=_ts("2026-12-28"))["talks"] == 1 and saved == []


# ── what her brain is told ──

def test_her_prompt_says_the_real_relationship(life, monkeypatch, tmp_path):
    from actions import emotional_growth as eg
    monkeypatch.setattr(eg, "STATE_FILE", tmp_path / "growth.json")
    life += [_talk(f"2026-{m:02d}-{d:02d}") for m in (9, 10, 11) for d in range(1, 29)]
    said = eg.get_prompt_injection(eg._load())
    assert "Desconocida" not in said and "84 dias" in said and "formal" not in said


def test_the_tool_answers_and_opens_the_window(life, monkeypatch):
    from actions.relationship import relationship
    from gui.widgets import bond_window
    opened = []
    monkeypatch.setattr(bond_window, "show", lambda: opened.append(1))
    life.append(_talk("2026-12-24"))
    assert "1 día" in relationship({"action": "bond"}) and not opened
    relationship({"action": "bond_window"})
    assert opened == [1]


def test_the_weekly_tool_tells_the_year(life):
    from core.informe_semanal import informe_semanal
    life += [_talk("2026-12-24"), _talk("2026-12-25")]
    assert "2 días" in informe_semanal({"action": "anio", "year": 2026})
    assert "nada anotado" in informe_semanal({"action": "anio", "year": 2020})


# ── the window ──

@pytest.fixture(scope="module")
def app():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication

    import ui  # noqa: F401  (Qt setup used by the other GUI tests)
    return QApplication.instance() or QApplication([])


def test_the_window_shows_the_count(app, life, monkeypatch):
    from gui.widgets import bond_window as bw
    monkeypatch.setattr(bw, "_feeling", lambda: "Ahora mismo se siente tranquila.")
    life += [_talk("2026-12-24"), _job("2026-12-24", "draw_picture")]
    window = bw.BondWindow()
    texts = {label.text() for label in window.findChildren(bw.QWidget) if hasattr(label, "text")}
    assert {"Eris y vos", "1", "día juntos", "charla", "cosa hecha", bond.STAGES[0][1]} <= texts
    assert window.heart.level == bond.count()["level"] and not window.grab().isNull()
    window.deleteLater()


@pytest.mark.parametrize("level", [0, 50, 100])
def test_the_heart_fills_with_the_level(app, level):
    from gui.widgets import bond_window as bw
    heart = bw.Heart(level)
    picture = heart.grab().toImage()
    ratio = picture.devicePixelRatio()
    low = picture.pixelColor(int(56 * ratio), int(80 * ratio))
    high = picture.pixelColor(int(25 * ratio), int(20 * ratio))
    assert (low.name() == bw._ROSE) is (level >= 50) and (high.name() == bw._ROSE) is (level == 100)


def test_it_opens_only_with_erises_window(app, life, monkeypatch):
    from gui.widgets import bond_window as bw
    monkeypatch.setattr(bw, "_bridge", None)
    assert bw.show() is False


def test_talks_not_counted_at_first_are_said(life):
    bond._FEELINGS.write_text(json.dumps({"days": {"2026-11-12": {}}}), encoding="utf-8")
    life.append(_talk("2026-12-24"))
    now = _ts("2026-12-28")
    assert "desde el 24 de diciembre" in bond.year_told(2026, now=now) and "24 de diciembre" in bond.told()
    life.append(_talk("2027-02-01"))
    assert "cuento" not in bond.year_told(2027, now=_ts("2027-02-02"))


def test_messages_and_tools_at_once_lose_nothing(life, monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from actions import emotional_growth as eg
    monkeypatch.setattr(eg, "STATE_FILE", tmp_path / "growth.json")
    with ThreadPoolExecutor(8) as pool:
        for i in range(40):
            pool.submit(eg.on_user_message, None, "no, poné otra") if i % 2 else pool.submit(eg.on_tool_result, None, "x", True)
    state = eg._load()
    assert state["total_interactions"] == 20 and len(state["emotional_episodes"]) == 20


def test_an_ordinary_no_is_not_a_bad_treatment(life, monkeypatch, tmp_path):
    from actions import emotional_growth as eg
    monkeypatch.setattr(eg, "STATE_FILE", tmp_path / "growth.json")
    for _ in range(5):
        state = eg.on_user_message(None, "no para nada error")
    assert state["daily_mood"]["positivity_today"] >= 0.5
