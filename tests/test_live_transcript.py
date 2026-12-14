"""Joining Gemini Live transcript chunks into the reply text."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.live_transcript import append_chunk  # noqa: E402


def _join(chunks):
    text, shown = "", []
    for chunk in chunks:
        text, piece = append_chunk(text, chunk)
        shown.append(piece)
    return text, "".join(shown)


def test_incremental_chunks_keep_every_letter():
    text, _ = _join(["Claro, ¡me", "encanta", "la idea!", "Este", "es el resumen."])
    assert text == "Claro, ¡me encanta la idea! Este es el resumen."


def test_a_sentence_after_a_period_gets_a_space():
    text, _ = _join(["Tengo una voz propia.", "Tengo", "un cuerpo digital."])
    assert text == "Tengo una voz propia. Tengo un cuerpo digital."


def test_the_screen_gets_the_same_spaces_as_the_text():
    text, shown = _join(["En", "un", "mundo", "de", "neón,", "máquinas."])
    assert shown == text == "En un mundo de neón, máquinas."


def test_punctuation_sticks_to_the_previous_word():
    text, _ = _join(["Hola", ",", "¿cómo", "estás", "?"])
    assert text == "Hola, ¿cómo estás?"


def test_cumulative_chunks_are_not_repeated():
    text, shown = _join(["Hola, soy", "Hola, soy Eris.", "Hola, soy Eris. ¿Qué hacemos?"])
    assert text == "Hola, soy Eris. ¿Qué hacemos?"
    assert shown == text


def test_an_exact_repeat_adds_nothing():
    text, piece = append_chunk("Hola, soy Eris.", "Hola, soy Eris.")
    assert (text, piece) == ("Hola, soy Eris.", "")


def test_blank_chunk_adds_nothing():
    assert append_chunk("Hola.", "   ") == ("Hola.", "")
