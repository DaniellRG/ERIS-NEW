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


# ── the quiet switch: nothing on her own until told ──

def test_quiet_lasts_until_told(said):
    assert not fm.quiet(T0)
    fm.hush(now=T0)
    assert fm.quiet(T0) and fm.quiet(T0 + 30 * 86400)
    assert fm.speak_again() is True
    assert not fm.quiet(T0) and fm.speak_again() is False


def test_quiet_with_minutes_ends_by_itself_and_says_nothing(said):
    fm.hush(30, now=T0)
    assert fm.quiet(T0 + 29 * 60) and not fm.quiet(T0 + 30 * 60)
    assert fm.hushed(T0 + 31 * 60) is None and said == []


def test_quiet_survives_a_restart_and_is_apart_from_a_session(said, monkeypatch):
    fm.start(25, now=T0)
    fm.hush(now=T0)
    monkeypatch.setattr(fm, "_state", None)
    assert fm.hushed(T0) and fm.current()
    fm.stop(now=T0 + 60)
    assert fm.quiet(T0 + 60)


@pytest.mark.parametrize("broken", ["si", {"until": "x"}, {"since": "x"}, [1]])
def test_a_damaged_quiet_is_no_quiet(said, broken):
    fm.DATA_FILE.write_text(json.dumps({"hush": broken}), encoding="utf-8")
    assert not fm.quiet(T0)


def test_the_switch_changes_it(said):
    assert fm.toggle_hush() is True and fm.quiet()
    assert fm.toggle_hush() is False and not fm.quiet()


def test_the_note_says_that_quiet_is_only_about_starting(said):
    fm.hush()
    assert "[TRANQUILA]" in fm.note() and "contestá" in fm.note().lower()
    fm.start(25, "física")
    assert "[TRANQUILA]" in fm.note() and "física" in fm.note()


def test_the_tool_turns_quiet_on_and_off(said):
    answer = tool({"action": "quiet"})
    assert fm.hushed() and "hasta que" in answer
    assert "tranquila" in tool({"action": "status"}).lower()
    assert fm._clock(fm.hush(40)["until"]) in tool({"action": "quiet", "minutes": 40})
    assert "vuelvo" in tool({"action": "talk"}).lower() and not fm.hushed()
    assert "no estaba" in tool({"action": "talk"}).lower()


def test_the_shortcut_is_ctrl_alt_p_and_can_be_turned_off(monkeypatch):
    from core import hotkeys
    asked = []
    monkeypatch.setattr(hotkeys, "register", lambda *a, **k: asked.append(a) or True)
    monkeypatch.setattr(fm, "_config", lambda: {})
    monkeypatch.setattr(fm.os, "name", "nt")
    assert fm.start_hotkey(lambda: None)
    assert asked[0][1] == hotkeys.MOD_CONTROL | hotkeys.MOD_ALT | hotkeys.MOD_NOREPEAT and asked[0][2] == ord("P")
    monkeypatch.setattr(fm, "_config", lambda: {"quiet_hotkey_enabled": False})
    assert not fm.start_hotkey(lambda: None) and len(asked) == 1


# ── the notices of the tray: they looked for an icon that was not there ──

class _Tray:
    def __init__(self):
        self.shown = []

    def showMessage(self, title, text):
        self.shown.append(text)


def _host(monkeypatch):
    from types import SimpleNamespace

    from core.runtime.startup import StartupMixin
    monkeypatch.setattr("core.gui_thread.run_on_gui", lambda fn, timeout=5.0: fn())
    tray, log = _Tray(), []
    host = SimpleNamespace(ui=SimpleNamespace(tray_icon=tray, write_log=log.append, _win=SimpleNamespace()))
    host._tray_message = lambda text: StartupMixin._tray_message(host, text)
    return StartupMixin, host, tray, log


def test_the_switch_is_seen_and_not_said(said, monkeypatch):
    mixin, host, tray, log = _host(monkeypatch)
    mixin._toggle_quiet(host)
    mixin._toggle_quiet(host)
    assert [("tranquila" in line) for line in tray.shown] == [True, False] and len(log) == 2


def test_a_notice_without_a_tray_never_fails(monkeypatch):
    mixin, host, tray, _ = _host(monkeypatch)
    host.ui.tray_icon = None
    mixin._tray_message(host, "hola")
    assert tray.shown == []


def test_the_window_really_has_the_icon_the_notices_ask_for():
    import inspect

    from core.runtime import startup
    from gui.widgets.eris_ui import ErisUI
    assert isinstance(ErisUI.tray_icon, property)
    assert '_win", None), "tray_icon"' not in inspect.getsource(startup)
