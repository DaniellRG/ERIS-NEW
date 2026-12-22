"""The cloned voice frees its memory after a while without speaking and comes back when needed.

No real voice server: health, stop and start are faked.
"""
from __future__ import annotations

import pytest

from core import game_mode, voice_idle
from core import voice_clone_client as vc


@pytest.fixture
def server(monkeypatch):
    state = {"running": True, "stops": 0, "starts": 0}

    def health(timeout=0.5):
        return {"ready": True, "pid": 1, "ppid": 0} if state["running"] else None

    def stop():
        state["running"] = False
        state["stops"] += 1
        return "Voz clonada detenida: liberé la memoria de la placa de video."

    def start(cfg=None):
        state["running"] = True
        state["starts"] += 1
        return "Voz clonada iniciándose."

    monkeypatch.setattr(vc, "_health", health)
    monkeypatch.setattr(vc, "_stop_server", stop)
    monkeypatch.setattr(vc, "ensure_server", start)
    monkeypatch.setattr(vc, "_in_background", lambda fn: fn())
    vc._IDLE_STOPPED.clear()
    game_mode._ACTIVE.clear()
    yield state
    vc._IDLE_STOPPED.clear()
    game_mode._ACTIVE.clear()


def test_a_quiet_voice_is_stopped_after_the_limit(server):
    vc.touch(now=1000.0)
    assert vc.stop_if_idle(20 * 60, now=1000.0 + 20 * 60 + 1).startswith("Voz clonada detenida")
    assert server["stops"] == 1 and vc._IDLE_STOPPED.is_set()


def test_a_voice_used_recently_keeps_running(server):
    vc.touch(now=1000.0)
    assert vc.stop_if_idle(20 * 60, now=1000.0 + 60) is None
    assert server["stops"] == 0


def test_game_mode_owns_the_server_meanwhile(server):
    vc.touch(now=0.0)
    game_mode._ACTIVE.set()
    assert vc.stop_if_idle(60, now=10_000.0) is None
    assert server["stops"] == 0


def test_nothing_to_stop_when_the_server_is_off(server):
    server["running"] = False
    vc.touch(now=0.0)
    assert vc.stop_if_idle(60, now=10_000.0) is None
    assert server["stops"] == 0 and not vc._IDLE_STOPPED.is_set()


def test_talking_again_brings_the_voice_back(server):
    vc.touch(now=0.0)
    vc.stop_if_idle(60, now=10_000.0)
    assert vc.wake() is True
    assert server["starts"] == 1 and server["running"]
    assert not vc._IDLE_STOPPED.is_set()
    assert vc.wake() is False and server["starts"] == 1


def test_wake_does_nothing_when_the_voice_was_not_put_to_sleep(server):
    assert vc.wake() is False
    assert server["starts"] == 0


def test_a_reply_while_asleep_wakes_the_voice_and_falls_back(server, monkeypatch):
    vc.touch(now=0.0)
    vc.stop_if_idle(60, now=10_000.0)
    monkeypatch.setattr(vc, "_connection", lambda: None)
    with pytest.raises(vc.VoiceCloneUnavailable):
        vc.stream_pcm("hola")
    assert server["starts"] == 1


def test_the_watcher_follows_the_config(server, monkeypatch):
    vc.touch(now=0.0)
    calls = []
    monkeypatch.setattr(vc, "stop_if_idle", lambda limit, now=None: calls.append(limit))
    for cfg, expected in (({"tts_backend": "qwen_clone"}, [1200]),
                          ({"tts_backend": "qwen_clone", "voice_clone_idle_minutes": 5}, [300]),
                          ({"tts_backend": "qwen_clone", "voice_clone_idle_minutes": 0}, []),
                          ({"tts_backend": "edge"}, [])):
        calls.clear()
        voice_idle.VoiceIdleWatcher(config=lambda c=cfg: c).tick()
        assert calls == expected, cfg


def test_leaving_game_mode_restarts_the_idle_clock(server, monkeypatch):
    vc.touch(now=0.0)
    watcher = game_mode.GameModeWatcher(detect=lambda: None, restart=lambda fn: fn())
    game_mode._ACTIVE.set()
    watcher._leave({"tts_backend": "qwen_clone"})
    assert vc.stop_if_idle(20 * 60) is None
    assert server["stops"] == 0


def test_speaking_in_game_mode_counts_as_use(server, monkeypatch):
    from core import gemini_voice
    vc.touch(now=0.0)
    game_mode._ACTIVE.set()
    monkeypatch.setattr(gemini_voice, "synthesize_pcm", lambda text: b"\x00\x00" * 10)
    list(vc.stream_pcm("hola"))
    game_mode._ACTIVE.clear()
    assert vc.stop_if_idle(20 * 60) is None


def test_a_reply_that_starts_while_checking_keeps_the_voice(server, monkeypatch):
    vc.touch(now=0.0)
    real_health = vc._health

    def health(timeout=0.5):
        vc.touch()  # a reply starts right after the idle check
        return real_health(timeout)

    monkeypatch.setattr(vc, "_health", health)
    assert vc.stop_if_idle(60) is None
    assert server["stops"] == 0


def test_many_wakes_at_once_start_one_server(server):
    import threading
    vc._IDLE_STOPPED.set()
    started = []
    barrier = threading.Barrier(8)

    def go():
        barrier.wait()
        started.append(vc.wake())

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert started.count(True) == 1 and server["starts"] == 1
