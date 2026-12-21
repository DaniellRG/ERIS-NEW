"""Game mode: a full-screen game frees the graphics card and ERIS speaks with Gemini's voice.

No real window, GPU, voice server or Gemini call: everything is faked.
"""
from __future__ import annotations

import base64
import io
import json
import wave

import pytest

from core import game_mode, gemini_voice
from core import voice_clone_client as vc


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    game_mode._ACTIVE.clear()
    gemini_voice._COOLDOWN.clear()
    monkeypatch.setattr(game_mode, "_config", lambda: {"tts_backend": "qwen_clone"})
    yield
    game_mode._ACTIVE.clear()


def _watcher(detections, monkeypatch, cfg=None):
    if cfg is not None:
        monkeypatch.setattr(game_mode, "_config", lambda: cfg)
    seen = iter(detections)
    calls = []
    monkeypatch.setattr(vc, "stop_server", lambda: calls.append("stop") or "parada")
    monkeypatch.setattr(vc, "ensure_server", lambda cfg=None: calls.append("start") or "iniciando")
    w = game_mode.GameModeWatcher(detect=lambda: next(seen), enter_after=2, leave_after=2,
                                  restart=lambda fn: fn())
    return w, calls


# ── Entering and leaving ──

def test_a_full_screen_game_turns_game_mode_on_and_frees_the_voice_server(monkeypatch):
    w, calls = _watcher(["aion2.exe", "aion2.exe"], monkeypatch)
    w.tick()
    assert not game_mode.active()  # one look is not enough
    w.tick()
    assert game_mode.active()
    assert calls == ["stop"]


def test_app_shutdown_stops_game_watcher_then_voice_server_start_and_server(monkeypatch):
    events = []

    class Watcher:
        def stop(self):
            events.append("watcher")

    class StartupThread:
        def is_alive(self):
            return True

        def join(self, timeout=None):
            events.append("startup_joined")

    monkeypatch.setattr(vc, "begin_shutdown", lambda: events.append("block_starts"))
    monkeypatch.setattr(vc, "shutdown_server", lambda: events.append("server") or "parada")

    result = game_mode.shutdown(Watcher(), StartupThread())

    assert result == "parada"
    assert events == ["block_starts", "watcher", "startup_joined", "server"]


def test_closing_the_game_turns_it_off_and_brings_the_cloned_voice_back(monkeypatch):
    w, calls = _watcher(["aion2.exe", "aion2.exe", None, None], monkeypatch)
    for _ in range(4):
        w.tick()
    assert not game_mode.active()
    assert calls == ["stop", "start"]


def test_a_short_alt_tab_does_not_flip_game_mode(monkeypatch):
    w, calls = _watcher(["aion2.exe", "aion2.exe", None, "aion2.exe", None], monkeypatch)
    for _ in range(5):
        w.tick()
    assert game_mode.active()
    assert calls == ["stop"]


def test_game_mode_can_be_turned_off_in_the_settings(monkeypatch):
    w, calls = _watcher(["aion2.exe"] * 3, monkeypatch,
                        cfg={"tts_backend": "qwen_clone", "game_mode_enabled": False})
    for _ in range(3):
        w.tick()
    assert not game_mode.active()
    assert calls == []


def test_leaving_does_not_start_the_cloned_voice_when_it_is_not_the_chosen_voice(monkeypatch):
    w, calls = _watcher(["aion2.exe", "aion2.exe", None, None], monkeypatch, cfg={"tts_backend": "edge"})
    for _ in range(4):
        w.tick()
    assert calls == ["stop"]


# ── Which windows count as a game ──

@pytest.mark.parametrize("name", ["explorer.exe", "msedge.exe", "chrome.exe", "Firefox.exe",
                                  "LockApp.exe", "SnippingTool.exe", "ScreenClippingHost.exe"])
def test_the_desktop_and_full_screen_browsers_are_not_games(name):
    assert not game_mode.is_game_program(name, pid=1234, own_pid=1)


def test_erIS_itself_is_not_a_game():
    assert not game_mode.is_game_program("python.exe", pid=7, own_pid=7)


def test_any_other_full_screen_program_is_a_game():
    assert game_mode.is_game_program("AION2.exe", pid=1234, own_pid=1)


def test_a_window_counts_as_full_screen_only_when_it_covers_its_monitor():
    monitor = (0, 0, 1920, 1080)
    assert game_mode.covers_monitor((0, 0, 1920, 1080), monitor)
    assert game_mode.covers_monitor((-8, -8, 1928, 1088), monitor)  # borderless with a frame
    assert not game_mode.covers_monitor((0, 0, 1920, 1040), monitor)  # maximized above the taskbar
    assert not game_mode.covers_monitor((100, 100, 900, 700), monitor)


# ── The cloned-voice server is stopped only when ERIS started it ──

def _state(monkeypatch, tmp_path, pid):
    monkeypatch.setattr(vc, "_STATE_FILE", tmp_path / "state.json")
    (tmp_path / "state.json").write_text(json.dumps({"port": 8799, "token": "t", "pid": pid}),
                                         encoding="utf-8")


def test_stop_server_stops_the_server_erIS_started(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path, pid=77)
    stopped = []
    monkeypatch.setattr(vc, "_health", lambda timeout=0.5: None if stopped else {"pid": 78, "ppid": 77})
    monkeypatch.setattr(vc, "_terminate", stopped.append)
    monkeypatch.setattr(vc, "STOP_WAIT", 0.3)
    vc.stop_server()
    assert stopped == [78]
    assert not (tmp_path / "state.json").exists()


def test_stop_server_never_stops_a_process_erIS_did_not_start(monkeypatch, tmp_path):
    _state(monkeypatch, tmp_path, pid=77)
    monkeypatch.setattr(vc, "_health", lambda timeout=0.5: {"pid": 500, "ppid": 4})
    monkeypatch.setattr(vc, "_terminate", lambda pid: pytest.fail("must not stop it"))
    assert "no" in vc.stop_server().lower()


def test_ensure_server_waits_while_a_game_runs(monkeypatch):
    game_mode._ACTIVE.set()
    monkeypatch.setattr(vc.subprocess, "Popen", lambda *a, **k: pytest.fail("must not launch"))
    assert "juego" in vc.ensure_server({"voice_clone_python": "x", "voice_clone_ref_audio": "y"})


# ── ERIS speaks with Gemini's voice during game mode ──

def test_in_game_mode_every_cloned_voice_reply_uses_gemini(monkeypatch):
    game_mode._ACTIVE.set()
    monkeypatch.setattr(vc, "_connection", lambda: pytest.fail("must not call the voice server"))
    monkeypatch.setattr(gemini_voice, "synthesize_pcm", lambda text: b"\x01\x00" * 3000)
    got = []
    assert vc.feed_queue("hola", got.append)
    assert b"".join(got) == b"\x01\x00" * 3000
    assert vc.synthesize_pcm("hola") == b"\x01\x00" * 3000


def test_when_gemini_cannot_speak_the_caller_falls_back_to_edge(monkeypatch):
    game_mode._ACTIVE.set()
    monkeypatch.setattr(gemini_voice, "synthesize_pcm", lambda text: b"")
    assert vc.speak("hola", player=lambda chunks: pytest.fail("nothing to play")) is False
    assert vc.feed_queue("hola", lambda c: pytest.fail("nothing to play")) is False


# ── Gemini voice client ──

def _wav(pcm: bytes, rate: int = 24000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


class _Resp:
    def __init__(self, status, data=b"", mime="audio/wav"):
        self.status_code = status
        self._data, self._mime = data, mime

    def json(self):
        return {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": self._mime, "data": base64.b64encode(self._data).decode()}}]}}]}


def _gemini(monkeypatch, answers, cfg=None):
    sent = []
    cfg = cfg or {"gemini_api_key": "k"}
    monkeypatch.setattr(gemini_voice, "_config", lambda: cfg)

    def post(url, json=None, headers=None, timeout=None):
        sent.append((url.split("/models/")[1].split(":")[0], json, headers))
        return answers.pop(0)
    monkeypatch.setattr(gemini_voice.requests, "post", post)
    return sent


def test_gemini_voice_returns_pcm_from_a_wav_answer(monkeypatch):
    sent = _gemini(monkeypatch, [_Resp(200, _wav(b"\x07\x00" * 100))])
    assert gemini_voice.synthesize_pcm("hola") == b"\x07\x00" * 100
    model, body, headers = sent[0]
    assert headers == {"x-goog-api-key": "k"}
    assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"]


def test_gemini_voice_reads_raw_pcm_answers_too(monkeypatch):
    _gemini(monkeypatch, [_Resp(200, b"\x09\x00" * 50, mime="audio/L16;codec=pcm;rate=24000")])
    assert gemini_voice.synthesize_pcm("hola") == b"\x09\x00" * 50


def test_gemini_voice_resamples_to_24_khz(monkeypatch):
    _gemini(monkeypatch, [_Resp(200, _wav(b"\x01\x00" * 100, rate=48000))])
    assert len(gemini_voice.synthesize_pcm("hola")) == 100  # 50 samples


def test_a_model_out_of_quota_is_skipped_for_the_next_one(monkeypatch):
    sent = _gemini(monkeypatch, [_Resp(429), _Resp(200, _wav(b"\x02\x00" * 10)),
                                 _Resp(200, _wav(b"\x03\x00" * 10))])
    assert gemini_voice.synthesize_pcm("hola") == b"\x02\x00" * 10
    assert gemini_voice.synthesize_pcm("chau") == b"\x03\x00" * 10
    first = sent[0][0]
    assert sent[1][0] != first and sent[2][0] != first  # not asked again for a while


def test_gemini_voice_without_a_key_stays_silent(monkeypatch):
    _gemini(monkeypatch, [], cfg={})
    assert gemini_voice.synthesize_pcm("hola") == b""


def test_gemini_voice_survives_a_network_error(monkeypatch):
    monkeypatch.setattr(gemini_voice, "_config", lambda: {"gemini_api_key": "k"})

    def boom(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(gemini_voice.requests, "post", boom)
    assert gemini_voice.synthesize_pcm("hola") == b""
