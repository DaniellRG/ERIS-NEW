"""Ideas from open-source voice agents (odd/tasks/eris-personality.md T7-T9).

T7: what the owner says while ERIS thinks is no longer dropped, and when he
    kept talking right after his turn ended she learns to wait a bit longer.
T8: after he cuts her off, her next turn knows he did not hear the rest.
T9: on Discord, phrases one person said while she was busy are joined.
"""
from __future__ import annotations

import threading
import time

import numpy as np

from core import discord_ear as ear
from core.cascade_voice import CascadeVoice, UtteranceDetector

RATE = 16000


def _tone(ms, level=0.3):
    t = np.arange(int(RATE * ms / 1000)) / RATE
    return (np.sin(2 * np.pi * 220 * t) * level * 32767).astype(np.int16).tobytes()


def _silence(ms):
    return (np.random.default_rng(0).normal(0, 30, int(RATE * ms / 1000))).astype(np.int16).tobytes()


def _feed(det, pcm, step_ms=20):
    out, step = [], int(RATE * step_ms / 1000) * 2
    for i in range(0, len(pcm), step):
        out.extend(det.feed(pcm[i:i + step]))
    return out


# ── T7 ───────────────────────────────────────────────────────────────────────

def test_what_he_says_while_she_thinks_is_answered_after():
    thinking, release = threading.Event(), threading.Event()
    heard, asked = [], []
    said = iter(["Poné música", "Mejor algo de rock"])

    def respond(text):
        asked.append(text)
        if len(asked) == 1:
            thinking.set()
            release.wait(5)
        return "Dale."

    voice = CascadeVoice(transcribe=lambda a: heard.append(a) or next(said),
                         respond=respond, speak=lambda t: None,
                         detector=UtteranceDetector(end_silence_ms=300), echo_tail=0.1)
    voice.start()
    try:
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
        assert thinking.wait(5)
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))  # while she thinks
        release.set()
        deadline = time.monotonic() + 5
        while len(asked) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert asked == ["Poné música", "Mejor algo de rock"]
        assert voice._detector.extra_ms > 0  # he kept talking: next time she waits longer
    finally:
        release.set()
        voice.stop()


def test_nothing_is_kept_while_muted_even_when_she_thinks():
    thinking, release = threading.Event(), threading.Event()
    asked, muted = [], [False]

    def respond(text):
        asked.append(text)
        thinking.set()
        release.wait(5)
        return "Dale."

    voice = CascadeVoice(transcribe=lambda a: "hola", respond=respond, speak=lambda t: None,
                         is_muted=lambda: muted[0],
                         detector=UtteranceDetector(end_silence_ms=300), echo_tail=0.1)
    voice.start()
    try:
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
        assert thinking.wait(5)
        muted[0] = True
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
        release.set()
        time.sleep(0.5)
        assert asked == ["hola"]
    finally:
        release.set()
        voice.stop()


def test_a_longer_learned_wait_delays_a_finished_turn():
    def finished(speech):
        return True

    quick = UtteranceDetector(end_of_turn=finished)
    assert _feed(quick, _silence(300) + _tone(600) + _silence(450))
    patient = UtteranceDetector(end_of_turn=finished)
    for _ in range(3):
        patient.lengthen()
    assert patient.extra_ms == 300
    assert not _feed(patient, _silence(300) + _tone(600) + _silence(450))
    assert _feed(patient, _silence(300))  # 300 + 300 ms of silence ends it


def test_the_learned_wait_has_a_ceiling_and_fades():
    det = UtteranceDetector()
    for _ in range(20):
        det.lengthen()
    assert det.extra_ms == 600
    for _ in range(100):
        det.relax()
    assert det.extra_ms == 0


# ── T8 ───────────────────────────────────────────────────────────────────────

def test_after_a_cut_her_next_turn_knows_he_did_not_hear_the_rest():
    speaking, cut = threading.Event(), threading.Event()
    asked = []
    said = iter(["Contame una historia larga", "Mejor cambiá de tema"])
    reply = ("Había una vez un dragón que vivía en una montaña muy alta, lejos de todo, "
             "y que coleccionaba sombreros de todos los colores que encontraba.")

    def speak(text):
        if text == reply:
            speaking.set()
            cut.wait(5)

    def respond(text):
        asked.append(text)
        return reply if len(asked) == 1 else "Dale, otra cosa."

    voice = CascadeVoice(transcribe=lambda a: next(said), respond=respond, speak=speak,
                         detector=UtteranceDetector(end_silence_ms=300), echo_tail=0.1,
                         interrupt=cut.set)
    voice.start()
    try:
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
        assert speaking.wait(5)
        voice.feed_mic(_silence(300) + _tone(600) + _silence(500))  # he talks over her
        deadline = time.monotonic() + 5
        while len(asked) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        assert len(asked) == 2
        assert "[TE CORTÓ" in asked[1] and asked[1].endswith("Mejor cambiá de tema")
    finally:
        cut.set()
        voice.stop()


def test_the_cut_note_quotes_roughly_what_she_said():
    from core.cascade_voice import cut_note
    reply = "Había una vez un dragón que vivía en una montaña muy alta, lejos de todo."
    note = cut_note(reply, elapsed=3.0)
    assert "Había una vez un dragón" in note and "lejos de todo" not in note
    assert "apenas" in cut_note(reply, elapsed=0.3)


# ── T9 ───────────────────────────────────────────────────────────────────────

def test_phrases_one_person_said_while_she_was_busy_are_joined():
    busy, release = threading.Event(), threading.Event()
    turns = []

    def transcribe(pcm):
        words = [w for b, w in ((b"\x01", "cambiá la música"), (b"\x02", "otra diferente"),
                                (b"\x03", "hola eris"), (b"\x04", "eris qué onda")) if b in pcm]
        return "eris " + " ".join(words)

    def brain(text):
        turns.append(text)
        if len(turns) == 1:
            busy.set()
            release.wait(5)
        return "Dale."

    w = ear.Listener(transcribe=transcribe, brain=brain, say=lambda t: None,
                     humans=lambda: 3, log=lambda *_: None)
    w.start()
    try:
        w.submit(7, "Soul", b"\x03" * 3200)
        assert busy.wait(5)
        w.submit(7, "Soul", b"\x01" * 3200)
        w.submit(9, "Juan", b"\x04" * 3200)
        w.submit(7, "Soul", b"\x02" * 3200)
        release.set()
    finally:
        release.set()
        w.stop(wait=True)
    assert len(turns) == 3
    assert "cambiá la música" in turns[1] and "otra diferente" in turns[1] and "Soul" in turns[1]
    assert "qué onda" in turns[2] and "Juan" in turns[2]


# ── review advisories ────────────────────────────────────────────────────────

def _bare_voice(asked):
    return CascadeVoice(transcribe=lambda a: "hola", respond=lambda t: asked.append(t) or "Dale.",
                        speak=lambda t: None, detector=UtteranceDetector(end_silence_ms=300))


def test_the_tail_of_her_own_voice_is_not_kept_as_his_words():
    voice = _bare_voice([])
    voice._busy, voice._deaf_until = True, time.monotonic() + 5  # she just stopped speaking
    voice.feed_mic(_silence(300) + _tone(600) + _silence(500))
    assert voice._held is None


def test_an_old_cut_note_is_forgotten():
    asked = []
    voice = _bare_voice(asked)
    voice._cut = ("[TE CORTÓ apenas empezaste a hablar]", time.monotonic() - 60)
    voice._answer("qué hora es")
    assert asked == ["qué hora es"]


def test_a_fresh_cut_note_reaches_the_next_turn():
    asked = []
    voice = _bare_voice(asked)
    voice._cut = ("[TE CORTÓ apenas empezaste a hablar]", time.monotonic())
    voice._answer("qué hora es")
    assert asked == ["[TE CORTÓ apenas empezaste a hablar]\nqué hora es"]
