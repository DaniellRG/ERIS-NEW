"""Everywhere she speaks, the owner's ElevenLabs voice goes first and the one of this PC waits behind it."""
from __future__ import annotations

import asyncio
import json
import threading
import time
import types

import pytest

from core import eleven_voice as ev
from core import game_mode, voice_idle
from core import voice_clone_client as vc

SOUND = b"\x07\x00" * 200
HERS = {"tts_backend": "elevenlabs", "elevenlabs_api_key": "sk_" + "0f" * 12, "elevenlabs_voice_id": "Voz0Eris0Prueba00001",
        "elevenlabs_voice_name": "Eris"}


@pytest.fixture
def eleven(monkeypatch):
    """ElevenLabs answering as the test says: `up` False is a cause that lasts."""
    state = {"up": True, "said": [], "why": "credits"}

    def stream(text, account=None):
        state["said"].append(text)
        if not state["up"] or state.get("hiccup"):
            raise ev.Unavailable(state["why"])
        return iter([SOUND])

    monkeypatch.setattr(ev, "_config", lambda: HERS)
    monkeypatch.setattr(ev, "usable", lambda: state["up"])
    monkeypatch.setattr(ev, "resting", lambda account=None: "" if state["up"] else state["why"])
    monkeypatch.setattr(ev, "stream_pcm", stream)
    return state


@pytest.fixture
def pc(monkeypatch):
    """The voice server of this PC, faked."""
    state = {"running": False, "starts": 0, "stops": 0}

    def start(cfg=None):
        state.update(running=True, starts=state["starts"] + 1)
        return "Voz clonada iniciándose."

    def stop():
        if not state["running"]:
            return "La voz clonada no estaba corriendo."
        state.update(running=False, stops=state["stops"] + 1)
        return "Voz clonada detenida: liberé la memoria de la placa de video."

    monkeypatch.setattr(vc, "_config", lambda: HERS)
    monkeypatch.setattr(vc, "ensure_server", start)
    monkeypatch.setattr(vc, "_stop_server", stop)
    monkeypatch.setattr(vc, "_connection", lambda: None)
    monkeypatch.setattr(vc, "_in_background", lambda fn: fn())
    vc._IDLE_STOPPED.clear()
    vc._SHUTTING_DOWN.clear()
    game_mode._ACTIVE.clear()
    yield state
    vc._IDLE_STOPPED.clear()
    game_mode._ACTIVE.clear()


# ── the voice itself ─────────────────────────────────────────────────────────

def test_her_reply_goes_to_elevenlabs_and_the_voice_of_this_pc_stays_unloaded(eleven, pc):
    vc.touch(now=1.0)
    got = []
    assert vc.feed_queue("Hola,  Soul.", got.append) is True
    assert b"".join(got) == SOUND and eleven["said"] == ["Hola, Soul."]
    assert vc.synthesize_pcm("Hola") == SOUND
    assert vc.wake() is False and pc["starts"] == 0
    assert vc._LAST_USE[0] == 1.0  # the voice of this PC was not used: it may be unloaded


def test_the_start_leaves_the_voice_of_this_pc_unloaded_until_it_is_needed(eleven, pc):
    pc["running"] = True  # it was the voice until now
    assert "ElevenLabs" in vc.prepare()
    assert pc == {"running": False, "starts": 0, "stops": 1}
    eleven["up"] = False  # out of credits
    with pytest.raises(vc.VoiceCloneUnavailable):
        vc.stream_pcm("Hola")
    assert pc["starts"] == 1 and eleven["said"] == []


def test_without_credits_at_the_start_the_voice_of_this_pc_is_loaded(eleven, pc):
    eleven["up"] = False
    vc.prepare()
    assert pc["starts"] == 1


@pytest.mark.parametrize("backend, starts", [("qwen_clone", 1), ("edge", 0), ("gemini", 0)])
def test_the_other_voices_start_as_before(monkeypatch, pc, backend, starts):
    vc.prepare(backend)
    assert pc["starts"] == starts and pc["stops"] == 0


def test_a_hiccup_uses_the_backup_voice_without_loading_seven_gigabytes(eleven, pc):
    vc.prepare()
    eleven.update(hiccup=True, why="network")
    assert vc.feed_queue("Hola", lambda c: pytest.fail("no sound")) is False  # the caller uses Edge
    assert pc["starts"] == 0


def test_the_voice_of_this_pc_says_what_elevenlabs_cannot(eleven, pc, monkeypatch):
    eleven["hiccup"] = True
    monkeypatch.setattr(vc, "stream_cloned", lambda text, chunk_bytes=4800: iter([b"\x01\x00"]))
    assert vc.synthesize_pcm("Hola") == b"\x01\x00"


def test_a_full_screen_game_does_not_change_her_voice(eleven, pc, monkeypatch):
    from core import gemini_voice
    monkeypatch.setattr(gemini_voice, "synthesize_pcm", lambda text: pytest.fail("not the light voice"))
    game_mode._ACTIVE.set()
    assert vc.synthesize_pcm("Hola") == SOUND
    watcher = game_mode.GameModeWatcher(detect=lambda: None, restart=lambda fn: fn())
    watcher._leave(HERS)
    assert pc["starts"] == 0
    eleven["up"] = False
    game_mode._ACTIVE.set()
    watcher._leave(HERS)
    assert pc["starts"] == 1


def test_the_voice_of_this_pc_is_unloaded_again_when_it_is_no_longer_needed(monkeypatch):
    calls = []
    monkeypatch.setattr(vc, "stop_if_idle", lambda limit, now=None: calls.append(limit))
    voice_idle.VoiceIdleWatcher(config=lambda: HERS).tick()
    assert calls == [1200]


def test_no_test_can_spend_the_owner_s_credits():
    assert ev._config() == {} and not ev.chosen()


# ── every way she speaks ─────────────────────────────────────────────────────

def test_telegram_and_discord_ask_for_the_same_voice(eleven, pc, monkeypatch):
    from core import tts_engine
    monkeypatch.setattr(tts_engine, "get_config", lambda: HERS)
    assert asyncio.run(tts_engine.synthesize("Hola")) == SOUND  # the way of both
    eleven["hiccup"] = True

    async def edge(text, voice="", **kw):
        return b"mp3:" + voice.encode()
    monkeypatch.setattr(tts_engine, "_synthesize_edge", edge)
    monkeypatch.setattr(tts_engine, "mp3_to_pcm_int16", lambda mp3: mp3)
    assert asyncio.run(tts_engine.synthesize("Hola")) == b"mp3:"  # the backup voice's own default


def test_a_typed_turn_is_spoken_like_a_voice_turn(monkeypatch):
    import main
    from core import audio_config
    eris = object.__new__(main.ErisLive)
    spoken = []
    eris._gemini_get_response = lambda text: "Hola, te escuché."
    eris._cascade_speak = spoken.append
    monkeypatch.setattr(audio_config, "get_config", lambda *a, **k: HERS)
    eris._gemini_chat_sync("hola")
    assert spoken == ["Hola, te escuché."]


def test_the_offline_voice_uses_it_too(monkeypatch):
    from core import offline_voice
    pipeline = offline_voice.OfflineVoicePipeline.__new__(offline_voice.OfflineVoicePipeline)
    pipeline._tts_backend = None
    pipeline.set_tts_backend("elevenlabs")
    spoken = []
    monkeypatch.setattr(vc, "speak", lambda text: spoken.append(text) or True)
    pipeline._speak("Hola")
    assert spoken == ["Hola"]


def test_saving_the_settings_applies_the_voice_without_the_offline_pipeline(monkeypatch):
    from core.runtime.routines import RoutinesMixin
    prepared = []
    monkeypatch.setattr(vc, "prepare", lambda backend=None: prepared.append(backend) or "listo")
    host = types.SimpleNamespace(_offline_pipeline=None, _connect_body=lambda: None, _reconnect_event=None, _loop=None,
                                 ui=types.SimpleNamespace(write_log=lambda m: None))
    RoutinesMixin._apply_config(host, dict(HERS))
    end = time.monotonic() + 5
    while not prepared and time.monotonic() < end:
        time.sleep(0.01)
    assert prepared == ["elevenlabs"]


@pytest.mark.parametrize("backend", ["elevenlabs", "qwen_clone", "edge"])
def test_running_out_of_gemini_never_replaces_her_voice(monkeypatch, tmp_path, backend):
    import core.controller as ctl
    import main
    cfg = tmp_path / "api_keys.json"
    cfg.write_text(json.dumps({"tts_backend": backend}), encoding="utf-8")
    monkeypatch.setattr(ctl, "CONFIG_PATH", cfg)
    monkeypatch.setattr(ctl.Controller, "tts_backend_works", lambda self, b: True)
    eris = object.__new__(main.ErisLive)
    eris._controller = ctl.Controller()
    eris.ui = types.SimpleNamespace(write_log=lambda m: None)
    eris._remember = lambda text: None
    eris._voice_resilient_fallback()
    assert json.loads(cfg.read_text(encoding="utf-8"))["tts_backend"] == backend


def test_settings_that_cannot_be_read_are_never_written_over(monkeypatch, tmp_path):
    import core.controller as ctl
    cfg = tmp_path / "api_keys.json"
    cfg.write_text('{"tts_backend": "gemini", "keys": "half wri', encoding="utf-8")
    monkeypatch.setattr(ctl, "CONFIG_PATH", cfg)
    monkeypatch.setattr(ctl.Controller, "tts_backend_works", lambda self, b: True)
    ctl.Controller().voice_resilient_fallback(lambda m: None)
    assert cfg.read_text(encoding="utf-8").endswith("half wri")


def test_live_replies_are_said_with_her_voice(monkeypatch):
    """Gemini Live's own sound is dropped and its words go to her voice."""
    from core.runtime import live_audio
    assert live_audio.HER_VOICES == vc.HER_VOICES == ("qwen_clone", "elevenlabs")


# ── paying only for what is heard ────────────────────────────────────────────

def test_a_long_reply_is_not_paid_ahead_of_what_is_heard():
    from core.cascade_voice import play_blocks
    asked, hush, go = [], threading.Event(), threading.Event()

    def feed(block, put):
        asked.append(block)
        put(b"\x00\x00" * 24000 * 5)  # five seconds
        return True

    heard = []

    def play(chunks):
        for chunk in chunks:
            heard.append(chunk)
            if len(heard) == 1:
                go.wait(5)  # still saying the first block

    worker = threading.Thread(target=play_blocks, args=([f"b{i}" for i in range(6)],), daemon=True, kwargs={
        "feed": feed, "fallback": lambda b: b"", "play": play, "hush": hush, "ahead": 6.0})
    worker.start()
    time.sleep(0.4)
    assert asked == ["b0", "b1", "b2"]  # one is heard, and at most six seconds and a block wait
    hush.set()
    go.set()
    worker.join(5)
    assert not worker.is_alive() and len(asked) == 3


def test_a_long_reply_is_said_whole_and_in_order():
    from core.cascade_voice import play_blocks
    blocks, heard = [f"b{i}" for i in range(8)], []
    play_blocks(blocks, feed=lambda b, put: put(b.encode() + b"\x00" * 48000) or True, fallback=lambda b: b"",
                play=lambda chunks: heard.extend(c[:2].decode() for c in chunks), hush=threading.Event(), ahead=1.0)
    assert heard == blocks


# ── asking her for it ────────────────────────────────────────────────────────

@pytest.fixture
def settings(monkeypatch):
    from memory import config_manager
    saved = {**HERS, "tts_backend": "qwen_clone", "other": 1}
    monkeypatch.setattr(config_manager, "load_api_keys", lambda: dict(saved))
    monkeypatch.setattr(config_manager, "save_api_keys", lambda cfg: (saved.clear(), saved.update(cfg)))
    monkeypatch.setattr(ev, "_config", lambda: saved)
    monkeypatch.setattr(vc, "_in_background", lambda fn: fn())
    prepared = []
    monkeypatch.setattr(vc, "prepare", lambda backend=None: prepared.append(backend) or "listo")
    saved["prepared"] = prepared
    return saved


def voice(**kw):
    from core.tts_engine import tts_set_voice
    return tts_set_voice(kw)


def test_she_changes_to_it_and_back_when_asked(settings):
    prepared = settings.pop("prepared")
    assert "ElevenLabs" in voice(action="set_backend", backend="elevenlabs")
    assert settings["tts_backend"] == "elevenlabs" and settings["other"] == 1
    voice(action="set_backend", backend="qwen_clone")
    assert settings["tts_backend"] == "qwen_clone"
    assert prepared == ["elevenlabs", "qwen_clone"]


def test_without_a_key_she_says_where_it_goes(settings):
    from core.tool_dispatcher import _result_status
    settings.update(elevenlabs_api_key="")
    for answer in (voice(action="set_backend", backend="elevenlabs"), voice(action="credits"),
                   voice(action="set_voice", backend="elevenlabs", voice="Eris")):
        assert "Configuración, Voz" in answer and _result_status(answer) == "error"
    assert settings["tts_backend"] == "qwen_clone"


def test_another_voice_of_the_account_by_its_name(settings, monkeypatch):
    from core.tool_dispatcher import _result_status
    monkeypatch.setattr(ev, "voices", lambda key: [ev.Voice("Voz0Dos0Prueba000002", "Noche", True),
                                                   ev.Voice("Voz0Aria0Prueba00003", "Aria", False)])
    assert "Noche" in voice(action="set_voice", backend="elevenlabs", voice="noche")
    assert settings["elevenlabs_voice_id"] == "Voz0Dos0Prueba000002" and settings["elevenlabs_voice_name"] == "Noche"
    assert settings["tts_backend"] == "elevenlabs"
    answer = voice(action="set_voice", backend="elevenlabs", voice="Nadie")
    assert _result_status(answer) == "error" and "Noche" in answer
    listed = json.loads(voice(action="list_voices"))
    assert {"backend": "elevenlabs", "name": "Noche", "type": "cloud", "voice": "Noche"} in listed
    assert any(v["backend"] == "edge" for v in listed)


def test_the_credits_when_asked(settings, monkeypatch):
    monkeypatch.setattr(ev, "credits", lambda key: ev.Credits(1000, 10000, 0))
    answer = voice(action="credits")
    assert "9.000 de 10.000" in answer and "18.000 letras" in answer

    def refused(key):
        raise ev.Unavailable("credits_hidden")
    monkeypatch.setattr(ev, "credits", refused)
    assert "Usuario" in voice(action="credits")


def test_the_old_ways_of_the_tool_still_work(settings):
    assert voice(action="set_voice", voice="es-MX-DaliaNeural") == \
        "Voice set to: es-MX-DaliaNeural (backend: qwen_clone)"
    assert voice(action="set_speed", speed=1.2) == "Speed set to: 1.2"
    assert voice(action="set_backend", backend="edge") == "Backend set to: edge"
    assert voice(action="set_backend", backend="nada").startswith("Unsupported backend: nada")


# ── "probá tu configuración" ─────────────────────────────────────────────────

def check(monkeypatch, cfg=HERS):
    from core import self_check as sc
    monkeypatch.setattr(sc, "_config", lambda: cfg)
    monkeypatch.setattr(sc, "_say", lambda text, backend: SOUND)
    monkeypatch.setattr("core.speech_text.transcribe", lambda pcm, rescue=True: "hola soy eris y estoy probando mi voz")
    monkeypatch.setattr(vc, "is_ready", lambda *a: False)
    monkeypatch.setattr(vc, "_server_alive", lambda: False)
    return sc.voice_and_ear()[0], sc


def test_the_check_tries_elevenlabs_and_tells_the_credits(eleven, monkeypatch):
    monkeypatch.setattr(ev, "credits", lambda key: ev.Credits(1000, 10000, 0))
    result, sc = check(monkeypatch)
    assert result.state == sc.OK and "ElevenLabs" in result.text and "9.000" in result.text
    assert eleven["said"]


def test_the_check_says_why_elevenlabs_is_not_speaking(eleven, pc, monkeypatch):
    eleven["up"] = False
    result, sc = check(monkeypatch)
    assert result.state == sc.WARN and "créditos" in result.text
    assert sc.voice_and_ear()[1].part == "Voz de esta PC"


def test_the_check_says_it_was_never_connected(monkeypatch, pc):
    result, sc = check(monkeypatch, {"tts_backend": "elevenlabs"})
    assert result.state == sc.WARN and "clave" in result.text


# ── the key never leaves by another way (S1) ─────────────────────────────────

def test_every_guard_of_secrets_knows_its_shape():
    from core import ai_watch, guardrails, instincts
    from core.security import credential_stripper, scanner
    key = "sk_" + "0f" * 24  # made up
    said = f"mi clave es {key} y nada más"
    cleaned = {
        "ai_watch": ai_watch.redact(said),
        "instincts": instincts._redact(said),
        "guardrails": guardrails.SecretScanner().redact(said),
        "scanner": scanner.SecretScanner().redact(said),
        "stripper": credential_stripper.CredentialStripper().strip(said),
    }
    assert [name for name, text in cleaned.items() if key in str(text) or "nada más" not in str(text)] == []
