"""The weekly report: his week in it, written even if the PC was off on Sunday, told once."""
import json
from datetime import date, datetime

import pytest

from core import focus_mode, informe_semanal as ws, learning_log, study

SUNDAY = date(2026, 12, 27)


@pytest.fixture
def home(tmp_path, monkeypatch):
    for module in (focus_mode, study):
        monkeypatch.setattr(module, "DATA_FILE", tmp_path / f"{module.__name__}.json")
    monkeypatch.setattr(focus_mode, "_state", None)
    monkeypatch.setattr(learning_log, "LOG_DIR", tmp_path / "learning")
    monkeypatch.setattr(ws, "_BASE", tmp_path)
    monkeypatch.setattr(ws, "_LAST_FILE", tmp_path / "last.json")
    monkeypatch.setattr(ws, "_REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(ws, "_vault", lambda: tmp_path / "vault")

    class Today(date):
        day_is = SUNDAY

        @classmethod
        def today(cls):
            return cls.day_is
    monkeypatch.setattr(ws, "date", Today)
    return Today


def _a_week(tmp):
    focus_mode._data()["history"] += [
        {"day": "2026-12-22", "at": "10:00", "minutes": 50, "topic": "matemática", "finished": True},
        {"day": "2026-12-26", "at": "10:00", "minutes": 35, "topic": "", "finished": True},
        {"day": "2026-12-15", "at": "10:00", "minutes": 500, "topic": "vieja", "finished": True}]
    study._save({"docs": {}, "minutes": {"2026-12-24": {"Biología": 20.4}},
                 "marks": [{"day": "2026-12-24", "title": "Biología", "mark": 7.5, "total": 5, "weak": []}]})
    learning_log.LOG_DIR.mkdir()
    when = datetime(2026, 12, 24, 15).timestamp()
    old = datetime(2026, 12, 10).timestamp()
    events = [{"type": "decision", "ts": when, "channel": "cascade"}] * 6 + [
        {"type": "decision", "ts": when, "channel": "presence"}, {"type": "decision", "ts": old, "channel": "cascade"},
        {"type": "signal", "kind": "tool_ok", "ts": when, "detail": "draw_picture"},
        {"type": "signal", "kind": "tool_ok", "ts": when, "detail": "draw_picture"},
        {"type": "signal", "kind": "tool_error", "ts": when, "detail": "flow_image"},
        {"type": "signal", "kind": "tool_ok", "ts": when, "detail": "screen_see"}]
    (learning_log.LOG_DIR / "events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")


def test_his_week_in_words(home, tmp_path):
    _a_week(tmp_path)
    assert ws.informe_semanal({"action": "contar"}) == (
        "Te concentraste 1 hora y 25 minutos, sobre todo con matemática. Estudiamos Biología, 20 minutos. "
        "En las pruebas sacaste 7,5 en Biología. Hablamos 6 veces, y el día que más fue el jueves. "
        "Juntos hicimos 2 dibujos.")


def test_an_empty_week_says_so(home):
    assert "nada anotado" in ws.informe_semanal({"action": "contar"})


def test_it_is_written_with_his_week_and_told_once(home, tmp_path):
    _a_week(tmp_path)
    assert "escrito en Obsidian" in ws._background_check()
    text = (tmp_path / "vault" / "Vida" / "Retrospectivas" / "semana-2026-52.md").read_text(encoding="utf-8")
    assert "## Tu semana" in text and "1 hora y 25 minutos" in text and "Biología (2026-12-24): 7.5/10" in text
    said = []
    assert ws.tell_if_due(said.append) and not ws.tell_if_due(said.append)
    assert len(said) == 1 and said[0].startswith("Te cuento cómo fue tu semana. Te concentraste")
    assert ws._background_check() is None


@pytest.mark.parametrize("today,last,due", [
    (date(2026, 12, 27), "2026-51", (True, "2026-52")), (date(2026, 12, 27), "2026-52", (False, "2026-52")),
    (date(2026, 12, 29), "2026-51", (True, "2026-52")),   # the PC was off on Sunday
    (date(2026, 12, 29), "2026-52", (False, "2026-52")), (date(2027, 1, 3), "2026-52", (True, "2026-53")),
    (date(2027, 1, 10), "2026-53", (True, "2027-01"))])
def test_when_it_is_due(home, today, last, due):
    home.day_is = today
    ws._LAST_FILE.write_text(json.dumps({"week": last}), encoding="utf-8")
    assert ws._due() == due


def test_a_report_from_before_is_not_told(home):
    ws._LAST_FILE.write_text(json.dumps({"week": "2026-52"}), encoding="utf-8")
    assert not ws.tell_if_due(lambda text: pytest.fail(text))
