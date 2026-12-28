"""Cloned voice: local voice server + ERIS client (no GPU, no model: fake engine)."""
from __future__ import annotations

import asyncio
import http.client
import importlib.util
import json
import os
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("voice_clone_server", ROOT / "tools" / "voice_clone_server.py")
server_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(server_mod)

from core import voice_clone_client as vc  # noqa: E402

TOKEN = "test-token"


class FakeEngine:
    def __init__(self, ready=True, fail=False):
        self.ready = ready
        self.fail = fail
        self.texts = []

    def stream(self, text):
        if self.fail:
            raise RuntimeError("gpu on fire")
        self.texts.append(text)
        yield b"\x01\x00" * 100
        yield b"\x02\x00" * 50


@pytest.fixture
def server():
    engine = FakeEngine()
    srv = server_mod.build_server(engine, TOKEN, port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv, engine
    srv.shutdown()
    srv.server_close()


def _post(srv, body, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    base = {"Content-Type": "application/json", "X-ERIS-Voice-Token": TOKEN}
    base.update(headers or {})
    conn.request("POST", "/speak", body=body if isinstance(body, bytes) else json.dumps(body).encode(),
                 headers={k: v for k, v in base.items() if v is not None})
    resp = conn.getresponse()
    return resp.status, resp.read()


# ── server ──

def test_server_binds_localhost_and_reports_health(server):
    srv, _ = server
    assert srv.server_address[0] == "127.0.0.1"
    conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
    conn.request("GET", "/health")
    resp = conn.getresponse()
    assert resp.status == 200 and json.loads(resp.read()) == {"ok": True, "ready": True, "pid": os.getpid(), "ppid": os.getppid()}


def test_server_streams_the_engine_pcm(server):
    srv, engine = server
    status, body = _post(srv, {"text": "Hola, soy Eris."})
    assert status == 200
    assert body == b"\x01\x00" * 100 + b"\x02\x00" * 50
    assert engine.texts == ["Hola, soy Eris."]


@pytest.mark.parametrize("headers, body, status", [
    ({"X-ERIS-Voice-Token": None}, {"text": "hola"}, 401),
    ({"X-ERIS-Voice-Token": "wrong"}, {"text": "hola"}, 401),
    ({"Origin": "http://evil.example"}, {"text": "hola"}, 403),
    ({"Content-Type": "text/plain"}, {"text": "hola"}, 415),
    ({}, {"text": ""}, 400),
    ({}, {"text": 5}, 400),
    ({}, {"text": "a" * (server_mod.MAX_TEXT_CHARS + 1)}, 400),
    ({}, b"not json", 400),
])
def test_server_refuses_bad_requests(server, headers, body, status):
    srv, engine = server
    assert _post(srv, body, headers)[0] == status
    assert engine.texts == []


def test_server_answers_503_while_loading_and_500_on_engine_failure():
    for engine, expected in ((FakeEngine(ready=False), 503), (FakeEngine(fail=True), 500)):
        srv = server_mod.build_server(engine, TOKEN, port=0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            assert _post(srv, {"text": "hola"})[0] == expected
        finally:
            srv.shutdown()
            srv.server_close()


# ── client ──

@pytest.fixture
def client_on(server, monkeypatch):
    srv, engine = server
    monkeypatch.setattr(vc, "_connection", lambda: (srv.server_address[1], TOKEN))
    return engine


def test_client_streams_and_synthesizes(client_on):
    assert b"".join(vc.stream_pcm("Hola")) == b"\x01\x00" * 100 + b"\x02\x00" * 50
    assert vc.synthesize_pcm("Hola") == b"\x01\x00" * 100 + b"\x02\x00" * 50
    assert vc.is_ready() is True


def test_client_without_server_is_unavailable(monkeypatch):
    monkeypatch.setattr(vc, "_connection", lambda: None)
    with pytest.raises(vc.VoiceCloneUnavailable):
        vc.stream_pcm("Hola")
    assert vc.synthesize_pcm("Hola") == b""
    assert vc.is_ready() is False
    assert vc.speak("Hola", player=lambda chunks: None) is False


def test_client_with_a_dead_port_is_unavailable(monkeypatch):
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    monkeypatch.setattr(vc, "_connection", lambda: (port, TOKEN))
    assert vc.synthesize_pcm("Hola") == b""


def test_speak_plays_every_chunk(client_on):
    played = []
    assert vc.speak("Hola", player=lambda chunks: played.extend(chunks)) is True
    assert b"".join(played) == b"\x01\x00" * 100 + b"\x02\x00" * 50


def test_long_text_is_cut_at_a_sentence_before_the_limit(client_on):
    text = ("Primera frase corta. " * 200).strip()
    vc.synthesize_pcm(text)
    sent = client_on.texts[0]
    assert len(sent) <= vc.MAX_TEXT_CHARS and sent.endswith(".")


# ── launching the server ──

def test_ensure_server_needs_its_settings(monkeypatch, tmp_path):
    monkeypatch.setattr(vc, "_STATE_FILE", tmp_path / "state.json")
    out = vc.ensure_server({"voice_clone_python": "", "voice_clone_ref_audio": ""})
    assert out.startswith("No se pudo")


def test_ensure_server_launches_a_fixed_argv_with_a_token(monkeypatch, tmp_path):
    py = tmp_path / "python.exe"
    ref = tmp_path / "ref.wav"
    py.write_text("x")
    ref.write_text("x")
    calls = {}

    class FakePopen:
        pid = 4242

        def __init__(self, argv, **kw):
            calls["argv"], calls["kw"] = argv, kw

    monkeypatch.setattr(vc, "_STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(vc, "is_ready", lambda: False)
    monkeypatch.setattr(vc.subprocess, "Popen", FakePopen)
    out = vc.ensure_server({"voice_clone_python": str(py), "voice_clone_ref_audio": str(ref),
                            "voice_clone_ref_text": "Hola.", "voice_clone_port": 8799})
    argv, kw = calls["argv"], calls["kw"]
    assert argv[0] == str(py) and argv[1] == "-I" and argv[2].endswith("voice_clone_server.py")
    assert argv[argv.index("--ref-audio") + 1] == str(ref)
    assert argv[argv.index("--port") + 1] == "8799"
    assert kw.get("shell") in (None, False)
    token = kw["env"]["ERIS_VOICE_TOKEN"]
    assert len(token) >= 32 and token not in " ".join(argv)
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    assert {k: state[k] for k in ("port", "token", "pid")} == {"port": 8799, "token": token, "pid": 4242}
    assert isinstance(state["started"], float)
    assert "8799" in out


def test_ensure_server_reuses_a_running_server(monkeypatch, tmp_path):
    monkeypatch.setattr(vc, "_STATE_FILE", tmp_path / "state.json")
    (tmp_path / "state.json").write_text(json.dumps({"port": 8799, "token": "t", "pid": 1}), encoding="utf-8")
    monkeypatch.setattr(vc, "is_ready", lambda: True)
    monkeypatch.setattr(vc.subprocess, "Popen", lambda *a, **k: pytest.fail("must not launch"))
    assert "ya" in vc.ensure_server({"voice_clone_python": "x", "voice_clone_ref_audio": "y"})


# ── ERIS wiring ──

def test_tts_engine_uses_the_cloned_voice(monkeypatch):
    from core import tts_engine
    monkeypatch.setattr(vc, "synthesize_pcm", lambda text: b"\x05\x00" * 10)
    assert asyncio.run(tts_engine.synthesize("hola", backend="qwen_clone")) == b"\x05\x00" * 10


def test_tts_engine_falls_back_to_edge_when_the_voice_server_is_down(monkeypatch):
    from core import tts_engine
    monkeypatch.setattr(vc, "synthesize_pcm", lambda text: b"")

    async def fake_edge(text, voice="", **kw):
        return b"mp3"
    monkeypatch.setattr(tts_engine, "_synthesize_edge", fake_edge)
    monkeypatch.setattr(tts_engine, "mp3_to_pcm_int16", lambda mp3: b"edge-pcm")
    assert asyncio.run(tts_engine.synthesize("hola", backend="qwen_clone")) == b"edge-pcm"


def test_offline_voice_streams_the_cloned_voice(monkeypatch):
    from core import offline_voice
    pipeline = offline_voice.OfflineVoicePipeline.__new__(offline_voice.OfflineVoicePipeline)
    pipeline._tts_backend = None
    pipeline.set_tts_backend("qwen_clone")
    assert pipeline._tts_backend == "qwen_clone"
    spoken = []
    monkeypatch.setattr(vc, "speak", lambda text: spoken.append(text) or True)
    pipeline._speak("Hola")
    assert spoken == ["Hola"]


def test_controller_knows_the_backend():
    from core.controller import Controller
    from core.tts_engine import SUPPORTED_BACKENDS
    assert "qwen_clone" in Controller._KNOWN_TTS_BACKENDS
    assert "qwen_clone" in SUPPORTED_BACKENDS


def test_settings_menus_offer_the_cloned_voice():
    # A settings save writes the combo's text: a missing item would reset tts_backend.
    source = (ROOT / "gui/widgets/settings.py").read_text(encoding="utf-8")
    assert '"qwen_clone"' in source.split("self._tts.addItems(", 1)[1].split(")", 1)[0]


def test_ensure_server_does_not_relaunch_a_server_that_is_still_loading(monkeypatch, tmp_path):
    monkeypatch.setattr(vc, "_STATE_FILE", tmp_path / "state.json")
    import time as _time
    (tmp_path / "state.json").write_text(json.dumps({"port": 8799, "token": "t", "pid": 1,
                                                      "started": _time.time()}), encoding="utf-8")
    monkeypatch.setattr(vc, "is_ready", lambda: False)
    monkeypatch.setattr(vc, "_health", lambda timeout=0.5: {"ok": True, "ready": False, "pid": 1})
    monkeypatch.setattr(vc, "_terminate", lambda pid: pytest.fail("must not stop it"))
    monkeypatch.setattr(vc.subprocess, "Popen", lambda *a, **k: pytest.fail("must not launch"))
    assert "cargando" in vc.ensure_server({"voice_clone_python": "x", "voice_clone_ref_audio": "y"})


# ── A voice server that failed or got stuck loading is restarted (S3) ──

def _stuck_server(monkeypatch, tmp_path, health, started_ago, dies=True):
    import time as _time
    py, ref = tmp_path / "python.exe", tmp_path / "ref.wav"
    py.write_text("x")
    ref.write_text("x")
    monkeypatch.setattr(vc, "_STATE_FILE", tmp_path / "state.json")
    (tmp_path / "state.json").write_text(json.dumps({"port": 8799, "token": "t", "pid": 77,
                                                      "started": _time.time() - started_ago}), encoding="utf-8")
    monkeypatch.setattr(vc, "is_ready", lambda: False)
    stopped, launched = [], []
    # once stopped, the old server stops answering (unless it refuses to die)
    monkeypatch.setattr(vc, "_health", lambda timeout=0.5: None if stopped and dies else health)
    monkeypatch.setattr(vc, "STOP_WAIT", 0.3, raising=False)

    class FakePopen:
        pid = 4243

        def __init__(self, argv, **kw):
            launched.append(argv)

    monkeypatch.setattr(vc, "_terminate", stopped.append)
    monkeypatch.setattr(vc.subprocess, "Popen", FakePopen)
    cfg = {"voice_clone_python": str(py), "voice_clone_ref_audio": str(ref), "voice_clone_port": 8799}
    return cfg, stopped, launched


def test_a_server_that_failed_to_load_is_restarted(monkeypatch, tmp_path):
    cfg, stopped, launched = _stuck_server(
        monkeypatch, tmp_path, {"ok": True, "ready": False, "error": "CUDA error", "pid": 77}, 10)
    out = vc.ensure_server(cfg)
    assert stopped == [77] and len(launched) == 1
    assert json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["pid"] == 4243
    assert "8799" in out


def test_a_server_loading_for_too_long_is_restarted(monkeypatch, tmp_path):
    cfg, stopped, launched = _stuck_server(
        monkeypatch, tmp_path, {"ok": True, "ready": False, "pid": 77}, vc.LOAD_TIMEOUT + 60)
    vc.ensure_server(cfg)
    assert stopped == [77] and len(launched) == 1


def test_a_stopped_server_that_still_answers_is_not_launched_twice(monkeypatch, tmp_path):
    cfg, stopped, launched = _stuck_server(
        monkeypatch, tmp_path, {"ok": True, "ready": False, "error": "x", "pid": 77}, 10, dies=False)
    out = vc.ensure_server(cfg)
    assert stopped == [77] and launched == []  # a second server could not bind the port
    assert "No pude reiniciar" in out


def test_a_server_started_through_the_venv_launcher_is_ours(monkeypatch, tmp_path):
    # On Windows a venv python.exe is a launcher: the server is its child.
    cfg, stopped, launched = _stuck_server(
        monkeypatch, tmp_path, {"ok": True, "ready": False, "error": "x", "pid": 90, "ppid": 77}, 10)
    vc.ensure_server(cfg)
    assert stopped == [90] and len(launched) == 1  # never the launcher pid: it may be reused


def test_a_loading_server_from_an_older_state_file_is_restarted(monkeypatch, tmp_path):
    cfg, stopped, launched = _stuck_server(
        monkeypatch, tmp_path, {"ok": True, "ready": False, "pid": 77}, 10)
    state = json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))
    del state["started"]
    (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
    vc.ensure_server(cfg)
    assert stopped == [77] and len(launched) == 1


def test_a_stuck_server_that_is_not_ours_is_never_stopped(monkeypatch, tmp_path):
    cfg, stopped, launched = _stuck_server(
        monkeypatch, tmp_path, {"ok": True, "ready": False, "error": "x", "pid": 5}, 10)
    out = vc.ensure_server(cfg)
    assert stopped == [] and launched == []
    assert "cerrá ERIS" in out


def test_the_server_health_reports_its_pid():
    import os as _os
    srv_mod = server_mod
    engine = type("E", (), {"ready": True, "error": None})()
    srv = srv_mod.build_server(engine, TOKEN)
    try:
        import threading as _th
        _th.Thread(target=srv.serve_forever, daemon=True).start()
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        conn.request("GET", "/health")
        health = json.loads(conn.getresponse().read())
        assert health["pid"] == _os.getpid() and health["ppid"] == _os.getppid()
    finally:
        srv.shutdown()


def test_speak_waits_its_turn_before_opening_the_stream(monkeypatch):
    seen = []

    def fake_stream(text):
        seen.append(vc._SPEAK_LOCK.locked())
        return iter([b"\x00\x00"])
    monkeypatch.setattr(vc, "stream_pcm", fake_stream)
    assert vc.speak("Hola", player=lambda chunks: list(chunks)) is True
    assert seen == [True]


def test_speak_reports_a_playback_failure_so_the_caller_falls_back(client_on):
    def broken_player(chunks):
        raise OSError("no output device")
    assert vc.speak("Hola", player=broken_player) is False


def test_health_reports_why_the_model_did_not_load():
    engine = FakeEngine(ready=False)
    engine.error = "CUDA out of memory"
    srv = server_mod.build_server(engine, TOKEN, port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        conn.request("GET", "/health")
        assert json.loads(conn.getresponse().read()) == {"ok": True, "ready": False, "error": "CUDA out of memory",
                                                         "pid": os.getpid(), "ppid": os.getppid()}
    finally:
        srv.shutdown()
        srv.server_close()


def test_feed_queue_streams_into_the_eris_player(client_on):
    got = []
    assert vc.feed_queue("Hola", got.append) is True
    assert b"".join(got) == b"\x01\x00" * 100 + b"\x02\x00" * 50


def test_feed_queue_reports_unavailable(monkeypatch):
    monkeypatch.setattr(vc, "_connection", lambda: None)
    assert vc.feed_queue("Hola", lambda c: pytest.fail("nothing to play")) is False


def test_voice_fallback_keeps_the_cloned_voice(monkeypatch, tmp_path):
    import core.controller as ctl
    cfg = tmp_path / "api_keys.json"
    cfg.write_text(json.dumps({"tts_backend": "qwen_clone"}), encoding="utf-8")
    monkeypatch.setattr(ctl, "CONFIG_PATH", cfg)
    monkeypatch.setattr(ctl.Controller, "tts_backend_works", lambda self, b: True)
    logs = []
    ctl.Controller().voice_resilient_fallback(logs.append)
    assert json.loads(cfg.read_text(encoding="utf-8"))["tts_backend"] == "qwen_clone"


# ── LiveSpeaker: speak Gemini Live replies sentence by sentence ──

def _live_speaker(say_result=True):
    said, events, fell_back = [], [], []

    def say(sentence):
        said.append(sentence)
        events.append("say")
        return say_result

    speaker = vc.LiveSpeaker(
        say=say,
        on_start=lambda: events.append("start"),
        on_end=lambda: events.append("end"),
        fallback=fell_back.append,
    )
    return speaker, said, events, fell_back


def test_live_speaker_speaks_each_sentence_as_soon_as_it_is_complete():
    speaker, said, events, _ = _live_speaker()
    speaker.update("¡Qué buena pregunta! Soy Eris")
    assert speaker.wait_idle(2)
    assert said == ["¡Qué buena pregunta!"]
    speaker.update("¡Qué buena pregunta! Soy Eris, tu asistente. ¿Te")
    assert speaker.wait_idle(2)
    assert said == ["¡Qué buena pregunta!", "Soy Eris, tu asistente."]
    speaker.finish("¡Qué buena pregunta! Soy Eris, tu asistente. ¿Te gustó la idea?")
    assert speaker.join(2)
    assert said == ["¡Qué buena pregunta!", "Soy Eris, tu asistente.", "¿Te gustó la idea?"]
    assert events == ["start", "say", "say", "say", "end"]


def test_live_speaker_keeps_an_unfinished_sentence_until_the_turn_ends():
    speaker, said, _, _ = _live_speaker()
    speaker.update("En un mundo de neón")
    assert speaker.wait_idle(2)
    assert said == []
    speaker.finish("En un mundo de neón máquinas que susurraban")
    assert speaker.join(2)
    assert said == ["En un mundo de neón máquinas que susurraban"]


def test_live_speaker_falls_back_when_the_cloned_voice_cannot_speak():
    speaker, said, _, fell_back = _live_speaker(say_result=False)
    speaker.finish("Hola, soy Eris. Hasta mañana.")
    assert speaker.join(2)
    assert said == ["Hola, soy Eris.", "Hasta mañana."]
    assert fell_back == ["Hola, soy Eris.", "Hasta mañana."]


def test_live_speaker_ends_even_without_text():
    speaker, said, events, _ = _live_speaker()
    speaker.finish("   ")
    assert speaker.join(2)
    assert said == []
    assert events == ["end"]


def test_live_speaker_cancel_drops_what_was_not_spoken():
    speaker, said, events, _ = _live_speaker()
    speaker.cancel()
    speaker.finish("Hola. Chau.")
    assert speaker.join(2)
    assert said == []
    assert events == ["end"]


def test_live_speaker_speaks_a_last_sentence_without_waiting_for_the_turn_end():
    speaker, said, _, _ = _live_speaker()
    speaker.update("Hola, soy Eris. ¿Cómo estás hoy?")
    assert speaker.wait_idle(2)
    assert said == ["Hola, soy Eris.", "¿Cómo estás hoy?"]
    speaker.finish("Hola, soy Eris. ¿Cómo estás hoy?")
    assert speaker.join(2)
    assert said == ["Hola, soy Eris.", "¿Cómo estás hoy?"]


def test_live_speaker_speaks_text_that_stopped_arriving():
    import time
    said = []
    speaker = vc.LiveSpeaker(say=lambda s: said.append(s) or True,
                             on_start=lambda: None, on_end=lambda: None,
                             idle_flush=0.1)
    speaker.update("¿Te copa que explore mi lado más creativo")
    deadline = time.time() + 2
    while not said and time.time() < deadline:
        time.sleep(0.02)
    assert said == ["¿Te copa que explore mi lado más creativo"]
    speaker.finish("¿Te copa que explore mi lado más creativo")
    assert speaker.join(2)
    assert said == ["¿Te copa que explore mi lado más creativo"]


def test_live_speaker_does_not_split_at_an_ellipsis():
    speaker, said, _, _ = _live_speaker()
    speaker.update("¿Te copa que explore mi lado más... creativo?")
    assert speaker.wait_idle(2)
    assert said == ["¿Te copa que explore mi lado más... creativo?"]


def test_live_speaker_joins_a_short_sentence_with_the_next():
    speaker, said, _, _ = _live_speaker()
    speaker.update("¡Hola! Soy Eris, tu asistente. Y")
    assert speaker.wait_idle(2)
    assert said == ["¡Hola! Soy Eris, tu asistente."]


def test_live_speaker_splits_a_long_sentence_at_a_comma():
    speaker, said, _, _ = _live_speaker()
    speaker.update("Tengo un cuaderno de estudio abierto sobre la mesa, y también quiero")
    assert speaker.wait_idle(2)
    assert said == ["Tengo un cuaderno de estudio abierto sobre la mesa,"]


def test_live_speaker_waits_a_cushion_before_the_first_piece():
    import time
    said_at = []
    speaker = vc.LiveSpeaker(say=lambda s: said_at.append(time.monotonic()) or True,
                             on_start=lambda: None, on_end=lambda: None,
                             start_delay=0.4)
    t0 = time.monotonic()
    speaker.update("¡Qué buena pregunta! Soy Eris, tu asistente. Y")
    speaker.update("¡Qué buena pregunta! Soy Eris, tu asistente. Y también")
    deadline = time.time() + 2
    while len(said_at) < 2 and time.time() < deadline:
        time.sleep(0.02)
    assert len(said_at) == 2
    assert said_at[0] - t0 >= 0.35
    speaker.finish("¡Qué buena pregunta! Soy Eris, tu asistente. Y también")
    assert speaker.join(2)


def test_live_speaker_skips_the_cushion_when_the_reply_is_complete():
    import time
    said_at = []
    speaker = vc.LiveSpeaker(say=lambda s: said_at.append(time.monotonic()) or True,
                             on_start=lambda: None, on_end=lambda: None,
                             start_delay=5)
    t0 = time.monotonic()
    speaker.finish("Hola, soy Eris.")
    assert speaker.join(2)
    assert said_at and said_at[0] - t0 < 1


# ── A voice that fails mid-block must not be repeated by the fallback (S2) ──

def _stream_then_fail(n_ok):
    def fake_stream(text, chunk_bytes=4800):
        def chunks():
            for _ in range(n_ok):
                yield b"\x01\x00" * 10
            raise OSError("connection reset")
        return chunks()
    return fake_stream


def test_speak_that_failed_after_playing_audio_counts_as_spoken(monkeypatch):
    monkeypatch.setattr(vc, "stream_pcm", _stream_then_fail(2))
    played = []
    assert vc.speak("Hola, soy Eris.", player=lambda chunks: played.extend(chunks)) is True
    assert len(played) == 2


def test_speak_that_failed_before_any_audio_asks_for_the_fallback(monkeypatch):
    monkeypatch.setattr(vc, "stream_pcm", _stream_then_fail(0))
    assert vc.speak("Hola, soy Eris.", player=lambda chunks: list(chunks)) is False


def test_feed_queue_that_failed_after_audio_counts_as_spoken(monkeypatch):
    monkeypatch.setattr(vc, "stream_pcm", _stream_then_fail(1))
    got = []
    assert vc.feed_queue("Hola, soy Eris.", got.append) is True
    assert len(got) == 1


def test_feed_queue_that_failed_before_any_audio_asks_for_the_fallback(monkeypatch):
    monkeypatch.setattr(vc, "stream_pcm", _stream_then_fail(0))
    assert vc.feed_queue("Hola, soy Eris.", lambda c: None) is False


def test_a_refused_request_is_read_before_the_answer(server):
    """Unread bytes at close cut the connection on Windows (2 of 3000 answers were lost)."""
    import socket
    srv, _ = server
    with socket.create_connection(("127.0.0.1", srv.server_address[1]), timeout=5) as s:
        s.sendall(b"POST /speak HTTP/1.1\r\nHost: x\r\nContent-Length: 10\r\n\r\n")
        s.settimeout(0.3)
        with pytest.raises(TimeoutError):
            s.recv(100)
        s.settimeout(5)
        s.sendall(b"0123456789")
        assert b" 401 " in s.recv(100)
