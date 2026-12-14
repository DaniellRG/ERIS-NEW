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
