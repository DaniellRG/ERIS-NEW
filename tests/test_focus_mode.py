"""'Concentración 25 minutos': she is quiet while he works, announces the rest and goes on."""
import json

import pytest

from actions.focus_mode import focus_mode as tool
from core import focus_mode as fm

T0 = 1_800_000_000.0


@pytest.fixture
def said(tmp_path, monkeypatch):
    monkeypatch.setattr(fm, "DATA_FILE", tmp_path / "focus.json")
    monkeypatch.setattr(fm, "_state", None)
    monkeypatch.setattr(fm, "_ensure_thread", lambda: None)
    monkeypatch.setattr("core.eris_body.get", lambda: None)
    lines = []
    monkeypatch.setattr(fm, "_notifier", lines.append)
    return lines


def test_a_whole_session(said):
    fm.start(25, "matemática", rounds=2, now=T0)
    assert fm.quiet(T0 + 60)
    fm.tick(T0 + 24 * 60)
    assert said == []
    fm.tick(T0 + 25 * 60)
    assert "Descansá 5" in said[0] and not fm.quiet(T0 + 25 * 60 + 1)
    fm.tick(T0 + 30 * 60)
    assert "ronda 2 de 2" in said[1] and fm.quiet(T0 + 30 * 60 + 1)
    fm.tick(T0 + 55 * 60)
    assert "terminaste" in said[2] and "50 minutos" in said[2]
    assert fm.current() is None and len(said) == 3
    assert [(r["minutes"], r["topic"], r["finished"]) for r in fm.rounds_since("2000-01-01")] == [
        (25, "matemática", True)] * 2


def test_stopping_keeps_what_he_did(said):
    fm.start(25, now=T0)
    assert fm.stop(now=T0 + 10 * 60 + 5) == 10
    assert fm.stop() is None
    assert fm.rounds_since("2000-01-01")[0]["finished"] is False
    fm.start(25, now=T0)
    assert fm.stop(now=T0 + 20) == 0 and len(fm.rounds_since("2000-01-01")) == 1


def test_stopping_during_the_rest_counts_nothing_twice(said):
    fm.start(25, now=T0)
    fm.tick(T0 + 25 * 60)
    assert fm.stop(now=T0 + 27 * 60) == 0
    assert len(fm.rounds_since("2000-01-01")) == 1


def test_a_new_one_replaces_the_old_and_keeps_its_minutes(said):
    fm.start(25, "uno", now=T0)
    fm.start(50, "dos", now=T0 + 12 * 60)
    assert fm.current()["topic"] == "dos" and fm.current()["rest"] == fm.LONG_REST
    assert [r["minutes"] for r in fm.rounds_since("2000-01-01")] == [12]


def test_a_restart_goes_on_and_a_pc_that_was_off_closes_it_quietly(said, monkeypatch):
    fm.start(25, now=T0)
    monkeypatch.setattr(fm, "_state", None)  # another process reads the file
    assert fm.current()["work"] == 25
    fm.tick(T0 + 5 * 3600)
    assert said == [] and fm.current() is None
    assert [r["minutes"] for r in fm.rounds_since("2000-01-01")] == [25]


@pytest.mark.parametrize("asked,work", [(None, 25), ("abc", 25), (0, 25), (9999, 180), ("40", 40)])
def test_strange_minutes(said, asked, work):
    assert fm.start(asked, now=T0)["work"] == work


def test_a_broken_file_is_an_empty_one(said):
    fm.DATA_FILE.write_text("[1, 2", encoding="utf-8")
    assert fm.current() is None and not fm.quiet()
    fm._state = None
    fm.DATA_FILE.write_text(json.dumps({"current": {"x": 1}, "history": "no"}), encoding="utf-8")
    assert fm.current() is None and fm.rounds_since("2000-01-01") == []


def test_the_note_says_until_when_and_to_be_brief(said):
    assert fm.note() == ""
    fm.start(25, "física")
    assert "física" in fm.note() and "ronda 1 de 4" in fm.note()


def test_the_tool(said):
    assert "4 rondas de 25 min con 5" in tool({"minutes": 25})
    assert "faltan 25 min (ronda 1 de 4)" in tool({"action": "status"})
    assert "Terminé la concentración" in tool({"action": "stop"})
    assert "ninguna concentración" in tool({"action": "stop"})
    assert "Acciones" in tool({"action": "bailar"})
    assert "Concentración empezada: 40 min," in tool({"minutes": 40, "rounds": 1})


def test_she_starts_nothing_while_he_works(said, monkeypatch):
    from types import SimpleNamespace

    from core.runtime.proactive_loops import ProactiveMixin
    from core import observer
    spoken, log = [], []
    host = SimpleNamespace(ui=SimpleNamespace(_state="LISTENING", muted=False, write_log=log.append),
                           _is_speaking=False, _last_user_interaction=0.0, _announce=spoken.append)
    monkeypatch.setattr(observer, "poll", lambda: [])
    monkeypatch.setattr(observer, "pop_pending_mimo", lambda idle: "¿seguís ahí?")
    monkeypatch.setattr("core.audio_config.get_config", lambda: {})
    fm.start(25)
    ProactiveMixin._proactive_observation(host)
    ProactiveMixin._guard_say(host, "error en la línea 3")
    assert spoken == [] and any("GUARDIÁN" in line for line in log)
