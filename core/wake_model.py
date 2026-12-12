"""Wake-word recognizer model selection.

The local Vosk recognizer only decides whether the user said ERIS's name (or
a wake phrase). The big Spanish model (~2.3 GB on disk, ~2 GB in RAM) is
overkill for that. The small model (~60 MB in RAM) with a grammar made of the
canonical name, the wake phrases and a set of common Spanish words recognizes
the name at least as well (measured on synthetic speech: 14/16 vs 13/16 for
the big model) while everyday speech still decodes to ordinary words.

The loose phonetic variants ("aries", "iris", "aires"...) are NOT put in the
grammar: a grammar-constrained decoder pulls unrelated audio onto them
("abrí el navegador" -> "aries"), producing false wakes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

BIG_DIR = "vosk_model_big"
SMALL_DIR = "vosk_model"
WAKE_NAMES = ("eris",)

# Common Spanish words: give ordinary speech somewhere to decode to, so it is
# not forced onto the wake phrases.
DISTRACTOR_WORDS = tuple((
    "que de no a la el es y en lo un por me una te los se con para mi esta si bien pero yo eso las su tu aqui "
    "del al como le mas esto ya todo vamos muy hay ahora algo estoy tengo nada cuando puede quiero bueno "
    "porque sabe donde favor hola gracias tiempo hora hoy manana ayer dia noche casa trabajo archivo musica "
    "pon abre abri cierra busca dime hace hacer tienes reunion comprar pan ojo navegador clima aire "
    "acondicionado prende apaga pasame increible paso eres ser estar tambien entonces mira oye ves voy vas va "
    "nosotros ellos ella ese esa otro otra cosa mucho poco grande nuevo primero ultimo siempre nunca solo "
    "cada mismo despues antes mientras sobre entre sin hasta programa computadora pantalla correo mensaje "
    "telefono numero nombre problema ayuda mama papa amigo gente mundo"
).split())


def _clean(phrase: str) -> str:
    text = re.sub(r"[^a-záéíóúñü ]", " ", str(phrase).lower())
    return re.sub(r"\s+", " ", text).strip()


def wake_grammar(multi_phrases=(), names=WAKE_NAMES, distractors=DISTRACTOR_WORDS) -> str:
    """JSON grammar for vosk.KaldiRecognizer: names, wake phrases, distractors, "[unk]"."""
    out: list[str] = []
    for phrase in list(names) + list(multi_phrases) + list(distractors):
        cleaned = _clean(phrase)
        if cleaned and cleaned not in out:
            out.append(cleaned)
    out.append("[unk]")
    return json.dumps(out, ensure_ascii=False)


def choose_wake_model(cfg_dir, choice: str = "") -> tuple[str, bool]:
    """Return (model_path, use_grammar).

    choice "big" keeps the large model (free-form recognition, no grammar).
    Anything else prefers the small model with the wake grammar, falling back
    to the big model when the small one is not installed. When neither exists
    the small path is returned so the caller can download it.
    """
    cfg_dir = Path(cfg_dir)
    big = cfg_dir / BIG_DIR
    small = cfg_dir / SMALL_DIR
    if str(choice).strip().lower() == "big" and big.is_dir():
        return str(big), False
    if small.is_dir():
        return str(small), True
    if big.is_dir():
        return str(big), False
    return str(small), True


__all__ = ["wake_grammar", "choose_wake_model", "BIG_DIR", "SMALL_DIR", "WAKE_NAMES", "DISTRACTOR_WORDS"]
