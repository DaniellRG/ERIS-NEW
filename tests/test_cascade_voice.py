"""Cascade voice: microphone -> speech-to-text -> text reply -> cloned voice."""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.cascade_voice import CascadeVoice, UtteranceDetector, is_phantom  # noqa: E402

RATE = 16000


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
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    body = src[src.index("    async def run(self):"):]
    switch = body.index("if self._cascade_voice_enabled():")
    assert switch < body.index("client.aio.live.connect")
    assert switch < body.index("_api_key = get_api_key()")


def test_a_cascade_that_cannot_start_falls_back_to_gemini_live():
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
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
        assert responded == ["Contame del clima", "¿Qué hora es?"]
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

    def fake_speak(block, player=None):
        spoken.append(block)
        eris._cascade_interrupt()  # the owner says "para" during the first block
        return True

    monkeypatch.setattr(voice_clone_client, "speak", fake_speak)
    eris._cascade_speak(("Primera oración bastante larga. " * 60) + ("Segunda parte. " * 120))
    assert len(spoken) == 1
    eris._cascade_speak("Otra respuesta.")  # a new reply is not silenced
    assert spoken[-1] == "Otra respuesta."


def test_cascade_passes_barge_in_to_the_voice():
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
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
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    turn = src.split("if sc.turn_complete:", 1)[1]
    assert turn.index("_stopped_turn = self._stop_requested.is_set()") < turn.index("self._stop_requested.clear()")
    branch = turn.split('elif _cached_tts_backend == "qwen_clone" and _stopped_turn:', 1)[1].split("elif ", 1)[0]
    assert "_clone_spk.cancel()" in branch and "finish(" not in branch
