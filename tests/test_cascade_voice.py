"""Cascade voice: microphone -> speech-to-text -> text reply -> cloned voice."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.cascade_voice import CascadeVoice, UtteranceDetector, is_phantom  # noqa: E402

RATE = 16000



def _eris_source() -> str:
    """main.py plus core/runtime/ (T4 moved ErisLive code there verbatim)."""
    base = Path(__file__).resolve().parent.parent
    parts = [base / "main.py"] + sorted((base / "core" / "runtime").glob("*.py"))
    return "\n".join(f.read_text(encoding="utf-8") for f in parts)

def _tone(ms: float, level: float = 0.3) -> bytes:
    n = int(RATE * ms / 1000)
    t = np.arange(n) / RATE
    return (np.sin(2 * np.pi * 220 * t) * level * 32767).astype(np.int16).tobytes()


def _silence(ms: float) -> bytes:
    n = int(RATE * ms / 1000)
    rng = np.random.default_rng(0)
    return (rng.normal(0, 30, n)).astype(np.int16).tobytes()


def _feed(det: UtteranceDetector, pcm: bytes, step_ms: int = 20) -> list[bytes]:
    out, step = [], int(RATE * step_ms / 1000) * 2
    for i in range(0, len(pcm), step):
        out.extend(det.feed(pcm[i:i + step]))
    return out


# ── UtteranceDetector (S2) ──

def test_silence_gives_no_utterance():
    assert _feed(UtteranceDetector(), _silence(3000)) == []


def test_speech_then_silence_gives_one_utterance_with_pre_roll():
    det = UtteranceDetector(end_silence_ms=700, pre_roll_ms=300)
    got = _feed(det, _silence(1000) + _tone(800) + _silence(1000))
    assert len(got) == 1
    seconds = len(got[0]) / 2 / RATE
    assert 0.8 + 0.25 <= seconds <= 0.8 + 0.3 + 0.8


def test_a_short_noise_is_ignored():
    det = UtteranceDetector(min_speech_ms=250)
    assert _feed(det, _silence(500) + _tone(60) + _silence(1200)) == []


def test_a_short_pause_inside_speech_does_not_cut_it():
    det = UtteranceDetector(end_silence_ms=700)
    got = _feed(det, _silence(500) + _tone(500) + _silence(300) + _tone(500) + _silence(1000))
    assert len(got) == 1


# -- End-of-turn model (eris-foundations S5) --

class _Turn:
    """Fake turn model: answers a fixed verdict and records what it heard."""

    def __init__(self, verdict):
        self.verdict, self.calls = verdict, []

    def __call__(self, speech: bytes):
        self.calls.append(len(speech))
        return self.verdict


def test_turn_model_finished_ends_the_utterance_early():
    turn = _Turn(True)
    det = UtteranceDetector(end_of_turn=turn, turn_check_ms=300)
    got = _feed(det, _silence(500) + _tone(500) + _silence(400) + _tone(500) + _silence(400))
    assert len(got) == 2
    assert len(turn.calls) == 2


def test_turn_model_unfinished_keeps_listening_through_a_long_pause():
    turn = _Turn(False)
    det = UtteranceDetector(end_of_turn=turn, turn_check_ms=300, max_silence_ms=2000)
    got = _feed(det, _silence(500) + _tone(500) + _silence(1500) + _tone(500) + _silence(2100))
    assert len(got) == 1
    seconds = len(got[0]) / 2 / RATE
    assert seconds >= 0.5 + 1.5 + 0.5


def test_turn_model_unfinished_still_ends_after_the_max_silence():
    det = UtteranceDetector(end_of_turn=_Turn(False), turn_check_ms=300, max_silence_ms=2000)
    assert _feed(det, _silence(500) + _tone(500) + _silence(1900)) == []
    assert len(_feed(det, _silence(200))) == 1


def test_turn_model_is_asked_once_per_pause_with_the_speech_so_far():
    turn = _Turn(False)
    det = UtteranceDetector(end_of_turn=turn, turn_check_ms=300, max_silence_ms=2000,
                            pre_roll_ms=0)
    _feed(det, _silence(500) + _tone(600) + _silence(1200))
    assert len(turn.calls) == 1
    assert turn.calls[0] >= int(RATE * 0.6) * 2


def test_turn_model_that_cannot_judge_falls_back_to_the_silence_rule():
    det = UtteranceDetector(end_of_turn=_Turn(None), turn_check_ms=300, end_silence_ms=700)
    assert _feed(det, _silence(500) + _tone(500) + _silence(600)) == []
    assert len(_feed(det, _silence(200))) == 1


def test_turn_model_is_not_asked_about_a_short_noise():
    turn = _Turn(True)
    det = UtteranceDetector(end_of_turn=turn, min_speech_ms=250)
    assert _feed(det, _silence(500) + _tone(60) + _silence(1200)) == []
    assert turn.calls == []


def test_cascade_voice_uses_the_turn_model_from_config():
    src = _eris_source()
    assert "smart_turn.from_config" in src
    assert "end_of_turn=" in src


def test_two_utterances_come_out_separately():
    det = UtteranceDetector(end_silence_ms=700)
    got = _feed(det, _silence(500) + _tone(500) + _silence(1000) + _tone(500) + _silence(1000))
    assert len(got) == 2


def test_a_very_long_utterance_is_cut_at_the_limit():
    det = UtteranceDetector(max_utterance_s=2.0)
    got = _feed(det, _silence(300) + _tone(5000))
    assert got and len(got[0]) / 2 / RATE <= 2.1


# ── Whisper phantoms (S3) ──

def test_whisper_phantoms_are_recognized():
    for text in ("", "  ", "Gracias.", "¡Gracias!", "Subtítulos realizados por la comunidad de Amara.org",
                 "...", "Gracias por ver el video."):
        assert is_phantom(text), text


def test_real_requests_are_not_phantoms():
    for text in ("Gracias por la ayuda con el proyecto de hoy", "Contame quién sos", "Hola Eris"):
        assert not is_phantom(text), text


# ── CascadeVoice (S1, S3, S4) ──

def _voice(transcribe="Contame quién sos", reply="Soy Eris.", accept=None, **kw):
    calls = []

    def _transcribe(audio):
        calls.append(("transcribe", len(audio)))
        return transcribe

    def _respond(text):
        calls.append(("respond", text))
        return reply

    def _speak(text):
        calls.append(("speak", text))

    voice = CascadeVoice(transcribe=_transcribe, respond=_respond, speak=_speak,
                         accept=accept or (lambda t: t), **kw)
    return voice, calls


def test_an_utterance_is_transcribed_answered_and_spoken():
    voice, calls = _voice()
    assert voice.handle(b"\x00\x01" * 100) == "Soy Eris."
    assert [c[0] for c in calls] == ["transcribe", "respond", "speak"]
    assert calls[1] == ("respond", "Contame quién sos")
    assert calls[2] == ("speak", "Soy Eris.")


def test_a_phantom_transcript_is_not_answered():
    voice, calls = _voice(transcribe="Gracias.")
    assert voice.handle(b"\x00\x01" * 100) is None
    assert [c[0] for c in calls] == ["transcribe"]


def test_a_transcript_the_wake_gate_refuses_is_not_answered():
    voice, calls = _voice(accept=lambda t: None)
    assert voice.handle(b"\x00\x01" * 100) is None
    assert [c[0] for c in calls] == ["transcribe"]


def test_an_empty_reply_is_not_spoken():
    voice, calls = _voice(reply="")
    assert voice.handle(b"\x00\x01" * 100) is None
    assert [c[0] for c in calls] == ["transcribe", "respond"]


def test_a_failing_step_does_not_break_the_loop():
    def boom(_):
        raise RuntimeError("down")
    voice = CascadeVoice(transcribe=boom, respond=lambda t: t, speak=lambda t: None)
    assert voice.handle(b"\x00\x01" * 100) is None


def test_the_mic_is_deaf_while_eris_speaks():
    speaking = threading.Event()
    release = threading.Event()
    handled = []

    def slow_speak(text):
        speaking.set()
        release.wait(5)

    voice = CascadeVoice(transcribe=lambda a: handled.append(a) or "Contame quién sos",
                         respond=lambda t: "Soy Eris.", speak=slow_speak,
                         detector=UtteranceDetector(end_silence_ms=300), echo_tail=0.2)
    voice.start()
    try:
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
        assert speaking.wait(5)
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))  # ERIS's own voice
        release.set()
        time.sleep(0.6)
        assert len(handled) == 1
    finally:
        release.set()
        voice.stop()


def test_nothing_is_heard_while_muted():
    handled = []
    voice = CascadeVoice(transcribe=lambda a: handled.append(a) or "hola eris",
                         respond=lambda t: "Hola.", speak=lambda t: None,
                         is_muted=lambda: True, detector=UtteranceDetector(end_silence_ms=300))
    voice.start()
    try:
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
        time.sleep(0.4)
        assert handled == []
    finally:
        voice.stop()


# ── Long replies go to the voice in big blocks cut at sentence ends ──

def test_a_short_reply_is_one_block():
    from core.cascade_voice import split_for_voice
    assert split_for_voice("Hola, soy Eris. ¿Qué hacemos?", limit=1500) == ["Hola, soy Eris. ¿Qué hacemos?"]


def test_a_long_reply_is_cut_at_sentence_ends_within_the_limit():
    from core.cascade_voice import split_for_voice
    text = " ".join(f"Esta es la frase número {i} de la respuesta." for i in range(40))
    blocks = split_for_voice(text, limit=300)
    assert all(len(b) <= 300 for b in blocks)
    assert all(b.endswith(".") for b in blocks)
    assert " ".join(blocks) == text


def test_a_sentence_longer_than_the_limit_is_cut_at_a_space():
    from core.cascade_voice import split_for_voice
    text = "palabra " * 100
    blocks = split_for_voice(text.strip(), limit=120)
    assert all(len(b) <= 120 for b in blocks)
    assert " ".join(blocks) == text.strip()


def test_run_switches_to_the_cascade_before_opening_gemini_live():
    src = _eris_source()
    body = src[src.index("    async def run(self):"):]
    switch = body.index("if self._cascade_voice_enabled():")
    assert switch < body.index("client.aio.live.connect")
    assert switch < body.index("_api_key = get_api_key()")


def test_a_cascade_that_cannot_start_falls_back_to_gemini_live():
    src = _eris_source()
    body = src[src.index("    async def run(self):"):]
    switch = body[body.index("if self._cascade_voice_enabled():"):body.index("_api_key = get_api_key()")]
    assert "except Exception" in switch and "return" in switch


# ── Barge-in: interrupt ERIS by voice while she speaks (S1) ──

def test_her_own_words_heard_back_are_echo():
    from core.cascade_voice import is_echo
    reply = "Hoy hace un día soleado en Buenos Aires, con veinte grados por la tarde."
    assert is_echo("un día soleado en Buenos Aires", reply)
    assert is_echo("veinte grados por la tarde", reply)
    assert not is_echo("¿Qué hora es ahora?", reply)
    assert not is_echo("Poné música de rock", reply)


def test_stop_phrases_are_recognized():
    from core.cascade_voice import is_stop_phrase
    for text in ("Para.", "¡Basta!", "Callate", "silencio", "Espera", "stop", "Eris, para"):
        assert is_stop_phrase(text), text
    for text in ("Para qué sirve esto", "Poné música", "Esperá que te cuento algo largo de mi día"):
        assert not is_stop_phrase(text), text


def _barge_voice(barge_text):
    heard = iter(["Contame del clima", barge_text, "¿Qué hora es?"])
    responded, interrupted = [], threading.Event()
    speaking = threading.Event()

    def speak(text):
        speaking.set()
        interrupted.wait(3)  # plays until interrupted (or 3 s)

    voice = CascadeVoice(
        transcribe=lambda audio: next(heard, ""),
        respond=lambda t: responded.append(t) or "Hoy hace un día soleado en Buenos Aires, con veinte grados.",
        speak=speak, interrupt=interrupted.set,
        detector=UtteranceDetector(end_silence_ms=300), echo_tail=0.1)
    return voice, responded, interrupted, speaking


def _say(voice):
    voice.feed_mic(_silence(300) + _tone(600) + _silence(500))


def test_a_stop_phrase_while_she_speaks_stops_her():
    voice, responded, interrupted, speaking = _barge_voice("Para.")
    voice.start()
    try:
        _say(voice)
        assert speaking.wait(3)
        _say(voice)
        assert interrupted.wait(3)
        time.sleep(0.3)
        assert responded == ["Contame del clima"]
    finally:
        interrupted.set()
        voice.stop()


def test_a_new_request_while_she_speaks_stops_her_and_is_answered():
    voice, responded, interrupted, speaking = _barge_voice("¿Qué hora es?")
    voice.start()
    try:
        _say(voice)
        assert speaking.wait(3)
        _say(voice)
        assert interrupted.wait(3)
        deadline = time.time() + 3
        while len(responded) < 2 and time.time() < deadline:
            time.sleep(0.05)
        assert responded[0] == "Contame del clima" and len(responded) == 2
        # she is told he cut her off (odd/tasks/eris-personality.md T8)
        assert responded[1].startswith("[TE CORTÓ") and responded[1].endswith("¿Qué hora es?")
    finally:
        interrupted.set()
        voice.stop()


def test_her_own_echo_while_she_speaks_does_not_stop_her():
    voice, responded, interrupted, speaking = _barge_voice("un día soleado en Buenos Aires")
    voice.start()
    try:
        _say(voice)
        assert speaking.wait(3)
        _say(voice)
        time.sleep(0.8)
        assert not interrupted.is_set()
        assert responded == ["Contame del clima"]
    finally:
        interrupted.set()
        voice.stop()


def _import_main():
    """Import main without leaving the owner's custom tools in the shared lists."""
    from core import tool_declarations as decl
    saved = {name: list(getattr(decl, name)) for name in ("TOOL_DECLARATIONS", "LIVE_TOOL_DECLARATIONS")}
    try:
        import main
    finally:
        for name, items in saved.items():
            getattr(decl, name)[:] = items
    return main


def test_interrupting_her_skips_the_rest_of_the_reply(monkeypatch):
    main = _import_main()
    from core import voice_clone_client

    class _UI:
        def set_audio_level(self, level): pass

    eris = object.__new__(main.ErisLive)
    eris.ui = _UI()
    monkeypatch.setattr(eris, "set_speaking", lambda on: None, raising=False)
    spoken = []

    def fake_feed(block, put):
        spoken.append(block)
        put(b"\x00\x00" * 10)
        eris._cascade_interrupt()  # the owner says "para" during the first block
        return True

    class _Out:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def write(self, chunk): pass

    import core.audio_config as audio_config
    monkeypatch.setattr(voice_clone_client, "feed_queue", fake_feed)
    monkeypatch.setattr(main.sd, "RawOutputStream", _Out)
    monkeypatch.setattr(audio_config, "resolve_speaker", lambda: None)
    eris._cascade_speak(("Primera oración bastante larga. " * 60) + ("Segunda parte. " * 120))
    assert len(spoken) == 1
    eris._cascade_speak("Otra respuesta.")  # a new reply is not silenced
    assert spoken[-1] == "Otra respuesta."


def test_her_sound_bars_get_each_piece_before_it_is_heard_and_stop_with_her(monkeypatch):
    main = _import_main()
    import core.audio_config as audio_config
    from core import voice_clone_client, voice_meter
    did = []

    class _Out:
        latency = 0.2
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def write(self, chunk): did.append("heard")

    eris = object.__new__(main.ErisLive)
    eris.ui = type("UI", (), {"set_audio_level": lambda self, level: None})()
    monkeypatch.setattr(eris, "set_speaking", lambda on: None, raising=False)
    monkeypatch.setattr(voice_clone_client, "feed_queue", lambda block, put: put(b"\x00\x10" * 2400) or True)
    monkeypatch.setattr(main.sd, "RawOutputStream", _Out)
    monkeypatch.setattr(audio_config, "resolve_speaker", lambda: None)
    monkeypatch.setattr(voice_meter, "voice", lambda pcm, rate, delay: did.append((len(pcm), rate, delay)))
    monkeypatch.setattr(voice_meter, "hush", lambda: did.append("quiet"))
    eris._cascade_speak("Hola.")
    assert did == [(4800, 24000, 0.2), "heard", "quiet"]


def test_cascade_passes_barge_in_to_the_voice():
    src = _eris_source()
    body = src.split("async def _run_cascade_voice", 1)[1].split("\n    def ", 1)[0]
    assert "interrupt=" in body and "_cascade_interrupt" in body


def test_a_short_follow_up_is_never_taken_for_her_echo():
    from core.cascade_voice import is_echo
    reply = ("Para eso sirve la herramienta: es todo lo que necesitás saber, "
             "no hay nada más que hacer con eso por ahora. ") * 3
    for heard in ("para qué sirve eso", "no, eso no", "eso es todo"):
        assert not is_echo(heard, reply), heard


def test_a_late_stop_never_cuts_the_next_reply():
    interrupted = []
    voice = CascadeVoice(transcribe=lambda audio: "para", respond=lambda t: "", speak=lambda t: None,
                         interrupt=lambda: interrupted.append(1))
    voice._speaking = "second reply"
    voice._barge(b"x", "first reply")  # heard during the first reply, judged after it ended
    assert interrupted == []
    reply = voice._speaking
    voice._barge(b"x", reply)
    assert interrupted == [1]


def test_a_stop_before_the_live_turn_ends_cancels_the_cloned_voice():
    src = _eris_source()
    turn = src.split("if sc.turn_complete:", 1)[1]
    assert turn.index("_stopped_turn = self._stop_requested.is_set()") < turn.index("self._stop_requested.clear()")
    branch = turn.split('elif _cached_tts_backend in HER_VOICES and _stopped_turn:', 1)[1].split("elif ", 1)[0]
    assert "_clone_spk.cancel()" in branch and "finish(" not in branch


# ── Long replies: short blocks, generated ahead, one continuous stream ──

def test_a_long_reply_is_cut_in_short_blocks_for_the_voice():
    from core.cascade_voice import VOICE_BLOCK_CHARS, split_for_voice
    story = "Había una vez una niña que soñaba con volar sobre las montañas. " * 40
    blocks = split_for_voice(story, VOICE_BLOCK_CHARS)
    assert VOICE_BLOCK_CHARS <= 400  # long requests make the cloned voice drift into noise
    assert len(blocks) > 1 and all(len(b) <= VOICE_BLOCK_CHARS for b in blocks)


def test_blocks_are_played_in_order_as_one_stream_with_fallback():
    from core.cascade_voice import play_blocks
    played, streams = [], []

    def feed(block, put):
        if block == "b2":
            return False  # cloned voice failed: nothing delivered
        put(block.encode() + b"-1")
        put(block.encode() + b"-2")
        return True

    def play(chunks):
        streams.append(1)
        played.extend(chunks)

    play_blocks(["b1", "b2", "b3"], feed=feed, fallback=lambda b: b.encode() + b"-edge",
                play=play, hush=threading.Event())
    assert streams == [1]
    assert played == [b"b1-1", b"b1-2", b"b2-edge", b"b3-1", b"b3-2"]


def test_the_next_block_is_generated_while_the_current_one_plays():
    from core.cascade_voice import play_blocks
    fed = []

    def play(chunks):
        for chunk in chunks:
            if chunk == b"b1":
                time.sleep(0.3)  # still speaking block 1 ...
                assert "b2" in fed  # ... and block 2 is already being generated

    play_blocks(["b1", "b2"], feed=lambda b, put: fed.append(b) or put(b.encode()) or True,
                fallback=lambda b: b"", play=play, hush=threading.Event())


def test_hush_stops_the_stream_and_skips_the_rest():
    from core.cascade_voice import play_blocks
    hush, fed, played = threading.Event(), [], []

    def play(chunks):
        for chunk in chunks:
            played.append(chunk)
            hush.set()  # the owner says "para" during the first chunk

    def feed(block, put):
        fed.append(block)
        if block != "b1":
            time.sleep(0.2)  # generating takes time
        put(block.encode())
        return True

    play_blocks(["b1", "b2", "b3"], feed=feed, fallback=lambda b: b"x", play=play, hush=hush)
    assert played == [b"b1"]
    assert "b3" not in fed


def test_hush_while_a_block_is_still_generating_stops_at_once():
    from core.cascade_voice import play_blocks
    hush = threading.Event()
    threading.Timer(0.2, hush.set).start()
    t = time.monotonic()
    play_blocks(["b1"], feed=lambda b, put: time.sleep(2) or True, fallback=lambda b: b"",
                play=lambda chunks: list(chunks), hush=hush)
    assert time.monotonic() - t < 1.0


def test_a_failing_fallback_never_drops_the_rest_of_the_reply():
    from core.cascade_voice import play_blocks
    played = []

    def fallback(block):
        raise OSError("no network")

    play_blocks(["b1", "b2"], feed=lambda b, put: b == "b2" and (put(b"b2") or True),
                fallback=fallback, play=lambda chunks: played.extend(chunks), hush=threading.Event())
    assert played == [b"b2"]


def test_a_feed_that_raises_after_some_audio_is_not_repeated():
    from core.cascade_voice import play_blocks
    played = []

    def feed(block, put):
        put(block.encode())
        raise OSError("connection reset")

    play_blocks(["b1"], feed=feed, fallback=lambda b: b"again", play=lambda chunks: played.extend(chunks),
                hush=threading.Event())
    assert played == [b"b1"]


def test_the_log_says_what_she_heard_and_why_she_ignored_it(capsys):
    voice, _ = _voice(transcribe="che, qué hora es", accept=lambda t: None)
    voice.handle(b"\x00\x01" * 100)
    out = capsys.readouterr().out
    assert "che, qué hora es" in out and "sin 'Eris'" in out


def test_a_typed_reply_is_spoken_like_a_voice_reply_so_the_orb_moves(monkeypatch):
    import main
    from core import audio_config, voice_clone_client
    eris = object.__new__(main.ErisLive)
    spoken = []
    eris._gemini_get_response = lambda text: "Hola, te escuché."
    eris._cascade_speak = spoken.append
    monkeypatch.setattr(audio_config, "get_config", lambda *a, **k: {"tts_backend": "qwen_clone"})
    monkeypatch.setattr(voice_clone_client, "speak",
                        lambda *a, **k: pytest.fail("plays without moving the orb"))
    eris._gemini_chat_sync("hola")
    assert spoken == ["Hola, te escuché."]


def test_transcriber_tells_whisper_to_expect_the_name_eris(monkeypatch):
    """Whisper wrote "Eres"/"Aeris" for "Eris" and the wake gate missed it."""
    import types
    from core.runtime import cascade as runtime

    calls = []

    class FakeModel:
        def __init__(self, *a, **k):
            pass

        def transcribe(self, audio, **kw):
            calls.append(kw)
            seg = types.SimpleNamespace(text=" Eris, hola ", no_speech_prob=0.1)
            return [seg], None

    monkeypatch.setitem(sys.modules, "faster_whisper",
                        types.SimpleNamespace(WhisperModel=FakeModel))
    from core import discord_ear
    monkeypatch.setitem(discord_ear._WHISPER, "model", None)
    mixin = next(v for v in vars(runtime).values()
                 if isinstance(v, type) and hasattr(v, "_cascade_transcriber"))
    transcribe = mixin._cascade_transcriber(None)
    assert transcribe(_tone(300)) == "Eris, hola"
    assert calls[-1]["hotwords"] == "Eris"
    assert calls[-1]["language"] == "es"


# ── A quick "ajá" or a laugh while she speaks is not a cut (idea: Capri desktop) ──

from core.cascade_voice import is_backchannel  # noqa: E402


def test_short_agreement_and_laughter_are_backchannels():
    for text in ("Ajá.", "sí", "Sí, sí.", "claro", "Mhm", "jajaja", "Jaja, sí", "dale dale",
                 "(risas)", "ah, ok", "exacto"):
        assert is_backchannel(text), text


def test_a_real_request_or_a_stop_phrase_is_not_a_backchannel():
    for text in ("sí, abrí la calculadora", "para", "no, eso no", "qué hora es",
                 "sí sí sí sí", ""):
        assert not is_backchannel(text), text


def _speaking(heard, *, reply=None, spoke_for=2.0):
    cut = []
    voice = CascadeVoice(transcribe=lambda audio: heard, respond=lambda t: "",
                         speak=lambda t: None, interrupt=lambda: cut.append(True))
    reply = reply or ("Hoy hace un día soleado en Buenos Aires, con veinte grados y "
                      "algo de viento del sur que va a seguir toda la tarde y la noche.")
    voice._speaking = reply
    voice._spoke_at = time.monotonic() - spoke_for
    return voice, reply, cut


def _queued(voice):
    out = []
    while not voice._queue.empty():
        out.append(voice._queue.get_nowait())
    return out


def test_an_aja_in_the_middle_of_her_reply_neither_cuts_her_nor_becomes_a_turn():
    voice, reply, cut = _speaking("Ajá.")
    voice._barge(b"\x00" * 3200, reply)
    assert cut == []
    assert _queued(voice) == []


def test_a_si_at_the_end_of_her_reply_is_answered_without_cutting_her():
    voice, reply, cut = _speaking("sí", reply="¿Querés que lo abra?", spoke_for=3.0)
    voice._barge(b"\x00" * 3200, reply)
    assert cut == []
    assert _queued(voice) == ["sí"]


def test_a_real_request_over_her_still_cuts_her():
    voice, reply, cut = _speaking("Qué hora es en Madrid")
    voice._barge(b"\x00" * 3200, reply)
    assert cut == [True]
    assert _queued(voice) == ["Qué hora es en Madrid"]


def test_the_learning_log_keeps_the_backchannel_and_no_cut(monkeypatch, tmp_path):
    from core import learning_log
    monkeypatch.setattr(learning_log, "_enabled_cache", (float("inf"), True))
    did = learning_log.decision("cascade", user_text="contame del clima", reply_text="Hoy...")
    voice, reply, cut = _speaking("jajaja")
    voice._barge(b"\x00" * 3200, reply)
    sigs = [(e["kind"], e["decision_id"]) for e in learning_log.read_events()
            if e["type"] == "signal"]
    assert sigs == [("backchannel", did)]


def test_a_no_at_the_end_of_her_question_is_answered_like_a_si():
    voice, reply, cut = _speaking("No.", reply="¿Querés que lo abra?", spoke_for=3.0)
    voice._barge(b"\x00" * 3200, reply)
    assert cut == []
    assert _queued(voice) == ["No."]


def test_a_no_in_the_middle_of_her_reply_is_still_ignored_as_before():
    voice, reply, cut = _speaking("no")
    voice._barge(b"\x00" * 3200, reply)
    assert cut == [] and _queued(voice) == []


# ── She can speak on her own in cascade mode (small talk, alerts) ──

def test_announce_speaks_on_the_worker_after_the_turn_in_progress():
    spoken, order = [], []
    gate = threading.Event()

    def speak(text):
        order.append(text)
        if text == "Respuesta larga.":
            gate.wait(2)
        spoken.append(text)

    voice = CascadeVoice(transcribe=lambda a: "", respond=lambda t: "Respuesta larga.",
                         speak=speak)
    voice.start()
    try:
        voice._queue.put("contame algo")  # a turn is being answered
        time.sleep(0.2)
        assert voice.announce("¡Terminó la descarga!") is True
        time.sleep(0.2)
        assert order == ["Respuesta larga."]  # never over her own reply
        gate.set()
        deadline = time.time() + 3
        while len(spoken) < 2 and time.time() < deadline:
            time.sleep(0.05)
        assert spoken == ["Respuesta larga.", "¡Terminó la descarga!"]
    finally:
        gate.set()
        voice.stop()


def test_announce_is_refused_when_the_voice_is_not_running():
    voice = CascadeVoice(transcribe=lambda a: "", respond=lambda t: "", speak=lambda t: None)
    assert voice.announce("hola") is False


def test_an_announcement_can_be_cut_like_a_reply():
    voice = CascadeVoice(transcribe=lambda a: "para", respond=lambda t: "",
                         speak=lambda t: None)
    seen = []
    voice._speak = lambda text: seen.append(voice._speaking)
    voice._say("¡Terminó la descarga!")
    assert seen == ["¡Terminó la descarga!"]
    assert voice._speaking is None


def test_the_runtime_announce_uses_the_cascade_voice_when_it_runs():
    from core.runtime.speech import SpeechMixin

    class Voice:
        def __init__(self):
            self.said = []

        def announce(self, text):
            self.said.append(text)
            return True

    class UI:
        def express_emotion(self, text):
            pass

    class Host(SpeechMixin):
        pass

    host = Host()
    host.ui = UI()
    host._cascade_voice_obj = Voice()
    host.audio_in_queue = None
    host._announce("¡Terminó la descarga!")
    assert host._cascade_voice_obj.said == ["¡Terminó la descarga!"]


def test_a_speaker_that_vanishes_for_a_moment_gets_another_try():
    import sounddevice as sd
    from core.cascade_voice import open_speaker
    tries = []

    def opener(device):
        tries.append(device)
        if len(tries) == 1:
            raise sd.PortAudioError("Unanticipated host error: no driver installed [MME error 6]")
        return "stream"
    assert open_speaker(opener, 5, sleep=lambda s: None) == "stream"
    assert tries == [5, 5]


def test_a_speaker_that_stays_gone_falls_back_to_the_default_output():
    import sounddevice as sd
    from core.cascade_voice import open_speaker
    tries = []

    def opener(device):
        tries.append(device)
        if device is not None:
            raise sd.PortAudioError("Unanticipated host error [MME error 6]")
        return "default"
    assert open_speaker(opener, 5, sleep=lambda s: None) == "default"
    assert tries == [5, 5, None]


def test_other_speaker_errors_are_not_hidden():
    from core.cascade_voice import open_speaker
    tries = []

    def opener(device):
        tries.append(device)
        raise ValueError("bad sample rate")
    with pytest.raises(ValueError):
        open_speaker(opener, 5, sleep=lambda s: None)
    assert tries == [5]


def test_her_reply_still_plays_after_a_speaker_hiccup(monkeypatch):
    import sounddevice as sd
    main = _import_main()
    from core import voice_clone_client
    import core.cascade_voice as cv

    class _UI:
        def set_audio_level(self, level): pass

    eris = object.__new__(main.ErisLive)
    eris.ui = _UI()
    monkeypatch.setattr(eris, "set_speaking", lambda on: None, raising=False)
    played, opened = [], []

    class _Out:
        def __init__(self, **kw):
            opened.append(kw.get("device"))
            if len(opened) == 1:
                raise sd.PortAudioError("Unanticipated host error [MME error 6]")
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def write(self, chunk): played.append(chunk)

    import core.audio_config as audio_config
    monkeypatch.setattr(voice_clone_client, "feed_queue", lambda block, put: put(b"\x01\x00" * 10) or True)
    monkeypatch.setattr(main.sd, "RawOutputStream", _Out)
    monkeypatch.setattr(audio_config, "resolve_speaker", lambda: 7)
    monkeypatch.setattr(cv, "SPEAKER_RETRY_WAIT", 0)
    eris._cascade_speak("Hola, acá estoy.")
    assert opened == [7, 7] and played


# stop her while she works (odd/tasks/eris-real-agent.md S2) ------------------

def _working_voice(second):
    heard = iter(["Dibujá una casa", second])
    responded, stopped, working, free = [], threading.Event(), threading.Event(), threading.Event()

    def respond(text):
        responded.append(text)
        if len(responded) == 1:
            working.set()
            free.wait(3)
        return "Listo, paré."

    voice = CascadeVoice(transcribe=lambda audio: next(heard, second), respond=respond, speak=lambda t: None,
                         interrupt=lambda: None, detector=UtteranceDetector(end_silence_ms=300), echo_tail=0.1,
                         stop_work=stopped.set)
    return voice, responded, stopped, working, free


def test_a_stop_phrase_while_she_works_stops_the_work_and_is_not_a_question():
    voice, responded, stopped, working, free = _working_voice("Para.")
    voice.start()
    try:
        _say(voice)
        assert working.wait(3)
        _say(voice)
        assert stopped.wait(3)
        free.set()
        time.sleep(0.4)
        assert responded == ["Dibujá una casa"]
    finally:
        free.set()
        voice.stop()


def test_anything_else_said_while_she_works_does_not_stop_it():
    voice, responded, stopped, working, free = _working_voice("Con un árbol al lado")
    voice.start()
    try:
        _say(voice)
        assert working.wait(3)
        _say(voice)
        time.sleep(0.3)
        assert not stopped.is_set()
        free.set()
        deadline = time.time() + 3
        while len(responded) < 2 and time.time() < deadline:
            time.sleep(0.05)
        assert responded == ["Dibujá una casa", "Con un árbol al lado"]
    finally:
        free.set()
        voice.stop()
