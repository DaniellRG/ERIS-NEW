"""ERIS talks a little on her own while the owner is at the PC, and stays quiet while he is away."""
from __future__ import annotations

import random

import pytest

from core import observer, presence

MIN = 60.0


def _ok(**over):
    args = dict(quiet_s=30 * MIN, input_idle_s=5.0, away=False, muted=False, busy=False,
                gaming=False, cfg={})
    args.update(over)
    return presence.should_small_talk(**args)


def test_she_speaks_after_a_long_quiet_while_the_owner_uses_the_pc():
    assert _ok()


def test_she_waits_until_the_quiet_is_long_enough():
    assert not _ok(quiet_s=5 * MIN)


def test_the_quiet_time_can_be_set_in_the_config():
    assert _ok(quiet_s=6 * MIN, cfg={"small_talk_minutes": 5})


@pytest.mark.parametrize("over", [
    {"input_idle_s": 10 * MIN},  # nobody touched the mouse or keyboard: he is not there
    {"away": True},              # he did not answer her last line
    {"muted": True},
    {"busy": True},               # she is speaking or thinking
    {"gaming": True},             # full-screen game
    {"cfg": {"small_talk_enabled": False}},
    {"cfg": {"proactive_voice_enabled": False}},
])
def test_she_stays_quiet_when_she_should(over):
    assert not _ok(**over)


def test_small_talk_lines_fit_the_time_of_day_and_do_not_repeat_back_to_back():
    rng = random.Random(1)
    lines = [presence.small_talk_line(hour=23, rng=rng) for _ in range(6)]
    assert all(lines)
    assert all(a != b for a, b in zip(lines, lines[1:]))
    night = set(presence._LINES["noche"]) | set(presence._LINES["siempre"])
    assert set(lines) <= night


@pytest.fixture
def state(monkeypatch, tmp_path):
    monkeypatch.setattr(observer, "_STATE_FILE", tmp_path / "observer.json")
    observer._said_about.clear()
    yield
    observer._said_about.clear()


def test_after_an_unanswered_line_she_knows_he_is_away_until_he_speaks_again(state):
    assert not observer.is_away()
    observer.record_comment("¿Cómo vas?", voice=True)
    assert observer.pop_pending_mimo(idle_seconds=10 * MIN)  # one goodbye line
    assert observer.is_away()
    assert observer.pop_pending_mimo(idle_seconds=20 * MIN) is None  # never repeated
    observer.user_active()
    assert not observer.is_away()


def test_while_he_is_away_she_never_starts_talking_on_her_own(state, monkeypatch):
    monkeypatch.setattr(observer, "_context_hash", lambda: "ctx")
    observer.enter_silence("leer")
    assert observer.should_voice(cooldown_min=0) is False


def test_last_comment_time_is_known(state):
    assert observer.last_comment_at() == 0.0
    observer.record_comment("hola", voice=True)
    assert observer.last_comment_at() > 0
