"""Reminders are understood, survive a restart and are said out loud.

Six tools kept their own timers: none spoke, "14:30" became one minute in two
of them, one only stored the job and another imported functions that did not
exist. They all use `core.reminder_engine` now.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from core import reminder_engine as eng

NOW = datetime(2026, 12, 26, 14, 0, 0)  # a Saturday


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    clock = {"now": NOW}
    said: list[str] = []
    monkeypatch.setattr(eng, "DATA_FILE", tmp_path / "reminders.json")
    monkeypatch.setattr(eng, "_now", lambda: clock["now"])
    monkeypatch.setattr(eng, "_ensure_thread", lambda: None)
    monkeypatch.setattr(eng, "_sound", lambda kind: None)
    monkeypatch.setattr(eng, "_to_phone", lambda text: None)
    monkeypatch.setattr(eng, "_notifier", said.append)
    monkeypatch.setattr(eng, "_ready_at", 0.0)

    def go(**delta):
        clock["now"] += timedelta(**delta)
        eng.tick()
        return said

    return go


@pytest.mark.parametrize("text, expected", [
    ("en 30 minutos", "2026-12-26 14:30"),
    ("in 30 minutes", "2026-12-26 14:30"),
    ("30m", "2026-12-26 14:30"),
    ("1h30m", "2026-12-26 15:30"),
    ("en media hora", "2026-12-26 14:30"),
    ("en una hora", "2026-12-26 15:00"),
    ("en una hora y media", "2026-12-26 15:30"),
    ("dentro de dos horas", "2026-12-26 16:00"),
    ("un cuarto de hora", "2026-12-26 14:15"),
    ("en 2 días a las 9", "2026-12-28 09:00"),
    ("14:30", "2026-12-26 14:30"),
    ("08:30", "2026-12-27 08:30"),
    ("a las 5", "2026-12-26 17:00"),
    ("a las 8 de la noche", "2026-12-26 20:00"),
    ("a las 8 y media de la noche", "2026-12-26 20:30"),
    ("8pm", "2026-12-26 20:00"),
    ("8:15 p.m.", "2026-12-26 20:15"),
    ("mañana a las 10", "2026-12-27 10:00"),
    ("mañana a las 8 de la mañana", "2026-12-27 08:00"),
    ("mañana", "2026-12-27 09:00"),
    ("mañana a la tarde", "2026-12-27 16:00"),
    ("pasado mañana a las 18", "2026-12-28 18:00"),
    ("esta noche", "2026-12-26 21:00"),
    ("el lunes a las 9", "2026-12-28 09:00"),
    ("el sábado a las 10", "2027-01-02 10:00"),
    ("5 de enero a las 11", "2027-01-05 11:00"),
    ("2026-12-31 23:00", "2026-12-31 23:00"),
    ("2026-12-31T23:00:00", "2026-12-31 23:00"),
    ("31/12 a las 20", "2026-12-31 20:00"),
    ("al mediodía", "2026-12-27 12:00"),
])
def test_when(text, expected):
    when, repeat = eng.parse_when(text, NOW)
    assert when.strftime("%Y-%m-%d %H:%M") == expected
    assert repeat is None


@pytest.mark.parametrize("text", ["", "cuando puedas", "hoy a las 10 de la mañana", "a las 27", "32/13 a las 9"])
def test_an_unknown_or_past_time_is_never_guessed(text):
    assert eng.parse_when(text, NOW)[0] is None


@pytest.mark.parametrize("text, first, then", [
    ("todos los días a las 8", "2026-12-27 08:00", "2026-12-28 08:00"),
    ("cada 2 horas", "2026-12-26 16:00", "2026-12-26 18:00"),
    ("cada hora", "2026-12-26 15:00", "2026-12-26 16:00"),
    ("cada lunes a las 9", "2026-12-28 09:00", "2027-01-04 09:00"),
    ("de lunes a viernes a las 7", "2026-12-28 07:00", "2026-12-29 07:00"),
])
def test_repeating(text, first, then):
    when, repeat = eng.parse_when(text, NOW)
    assert when.strftime("%Y-%m-%d %H:%M") == first
    assert eng.next_time(when, repeat, when).strftime("%Y-%m-%d %H:%M") == then


def test_a_reminder_is_said_once_at_its_time(store):
    from actions.reminder import reminder
    out = reminder({"message": "sacar la basura", "time": "en 10 minutos"})
    assert "14:10" in out
    assert store(minutes=9) == []
    said = store(minutes=1)
    assert len(said) == 1 and "sacar la basura" in said[0]
    assert store(hours=5) == said


def test_an_unclear_time_schedules_nothing(store):
    from actions.reminder import reminder
    out = reminder({"message": "llamar a mamá", "time": "cuando puedas"})
    assert "No programé nada" in out
    assert eng.active() == []


def test_one_that_was_due_while_she_was_off_is_told_late(store):
    eng.add("tomar la pastilla", "a las 15:00")
    said = store(hours=20)  # nothing ran meanwhile
    assert len(said) == 1
    assert "15:00" in said[0] and "tomar la pastilla" in said[0]


def test_a_daily_one_comes_back_tomorrow(store):
    eng.add("tomar agua", "todos los días a las 15:00")
    assert len(store(hours=1)) == 1
    assert len(store(hours=23)) == 1
    assert len(store(hours=1)) == 2
    assert len(eng.active()) == 1


def test_a_missed_every_two_hours_is_said_once_not_ten_times(store):
    eng.add("estirarse", "cada 2 horas")
    assert len(store(hours=21)) == 1


def test_nothing_is_said_before_her_voice_is_ready(store, monkeypatch):
    eng.add("x", "en 1 minuto")
    monkeypatch.setattr(eng, "_ready_at", eng.time.monotonic() + 100)
    assert store(minutes=5) == []
    monkeypatch.setattr(eng, "_ready_at", 0.0)
    assert len(store(seconds=1)) == 1


def test_starting_up_waits_for_her_voice(store, monkeypatch):
    monkeypatch.setattr(eng, "_notifier", None)
    eng.start()
    assert eng._ready_at > eng.time.monotonic()


def test_list_pause_resume_and_remove(store):
    from actions.reminders import reminders
    reminders({"action": "add", "text": "regar", "time": "en 1 hora"})
    assert "regar" in reminders({"action": "list"})
    assert "pausa" in reminders({"action": "pause", "id": "1"}).lower()
    assert store(hours=2) == []
    reminders({"action": "resume", "id": "1"})
    assert len(store(seconds=1)) == 1
    reminders({"action": "add", "text": "comprar pan", "time": "en 1 hora"})
    assert "comprar pan" in reminders({"action": "remove", "id": "comprar pan"})
    assert eng.active() == []


def test_scheduler_understands_a_clock_time(store):
    from actions.scheduler import scheduler
    assert "14:30" in scheduler({"action": "add", "task": "reunión", "time": "14:30"})
    assert len(store(minutes=30)) == 1


def test_alarm_set_list_snooze_and_cancel(store):
    from actions.alarm_manager import alarm_manager
    alarm_manager({"action": "set_timer", "minutes": 5, "name": "fideos"})
    assert "fideos" in alarm_manager({"action": "list"})
    assert len(store(minutes=5)) == 1
    assert "14:10" in alarm_manager({"action": "snooze"})
    assert len(store(minutes=5)) == 2
    alarm_manager({"action": "set_alarm", "time": "18:00", "name": "gym"})
    assert "gym" in alarm_manager({"action": "cancel", "name": "gym"})
    assert eng.active() == []


def test_task_scheduler_actions_the_model_is_told_about_work(store):
    from core.tool_registry import get_tool
    tool = get_tool("task_scheduler")
    assert "10:00" in tool({"action": "add", "name": "informe", "schedule": "todos los días a las 10"})
    assert "informe" in tool({"action": "list"})
    assert "informe" in tool({"action": "remove", "task_id": "1"})
    assert "14:20" in tool({"action": "reminder", "description": "té", "minutes": 20})
    tool({"action": "recurring", "description": "parpadear", "interval_seconds": 600, "max_runs": 2})
    for _ in range(12):
        said = store(minutes=10)
    assert sum("parpadear" in s for s in said) == 2


def test_cron_scheduler_jobs_really_fire(store):
    from core.cron_scheduler import cron_scheduler_tool
    cron_scheduler_tool({"action": "add", "name": "backup", "schedule": "daily", "time": "15:00"})
    assert json.loads(cron_scheduler_tool({"action": "status"}))["jobs"] == 1
    assert any("backup" in s for s in store(hours=1))


def test_a_stored_command_is_never_run(store, monkeypatch):
    import subprocess
    from core.tool_registry import get_tool
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("ran a command"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("ran a command"))
    get_tool("task_scheduler")({"action": "add", "name": "x", "command": "del *", "schedule": "en 1 minuto"})
    assert len(store(minutes=1)) == 1


def test_a_failing_voice_does_not_stop_the_next_one(store, monkeypatch):
    eng.add("uno", "en 1 minuto")
    eng.add("dos", "en 1 minuto")
    said = []

    def voice(text):
        said.append(text)
        raise RuntimeError("speaker")

    monkeypatch.setattr(eng, "_notifier", voice)
    store(minutes=1)
    assert len(said) == 2


def test_a_broken_store_is_kept_aside(store):
    eng.DATA_FILE.write_text("{broken", encoding="utf-8")
    eng.add("nuevo", "en 1 hora")
    assert [r["text"] for r in eng.active()] == ["nuevo"]
    assert eng.DATA_FILE.with_suffix(".broken").exists()
