"""What happens in a turn, told to her drawn face: his words, the tools she uses, a job done.

Any thread leaves a cue here and the face, when it is on the screen, takes it on its next
picture. Nothing is kept for later: a cue nobody took in `FRESH_S` is not told any more.
"""
from __future__ import annotations

import re
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass

FRESH_S = 3.0
WORTH_A_CHEER_S = 4.0       # a job shorter than this ends without a party


@dataclass(frozen=True)
class Cue:
    """A mood for some seconds, or only a sign when `mood` is empty."""

    mood: str = ""
    text: str = ""
    icon: str = ""
    style: str = "blue"
    seconds: float = 3.0


_lock = threading.Lock()
_cues: deque = deque(maxlen=4)
_work_since = 0.0

# What her sign says while a tool runs, by the tool's name.
_TOOLS = [(re.compile(pattern), text, icon, style) for pattern, text, icon, style in (
    (r"flow_image|draw|image|picture|paint", "DIBUJANDO...", "gold", "violet"),
    (r"music|spotify|song|youtube", "¡MÚSICA!", "note", "violet"),
    (r"remind|alarm|calendar|agenda|task", "ANOTANDO...", "", "yellow"),
    (r"weather|clima", "MIRO EL CIELO", "drop", "blue"),
    (r"mail|telegram|whatsapp|send_message|discord", "ESCRIBIENDO...", "heart", "pink"),
    (r"camera|screen|vision|ocr|video", "MIRANDO...", "", "blue"),
    (r"web|search|browser|news|url|monitor|google", "BUSCANDO...", "question", "blue"),
    (r"file|folder|document|pdf|spreadsheet", "TUS ARCHIVOS...", "", "yellow"),
    (r"code|terminal|shell|git|agent|gpt", "PROGRAMANDO...", "bulb", "green"),
    (r"memor|facts|remember|recall", "RECORDANDO...", "bulb", "violet"),
    (r"open_app|program|window|computer|uia|desktop", "MANOS A LA OBRA", "", "green"),
    (r"study|quiz", "A ESTUDIAR", "bulb", "yellow"), (r"game", "¡A JUGAR!", "gold", "green"),
)]
_SILENT = re.compile(r"show_expression|eris_body|eris_bar|self_check|status")

# What his words do to her at once. Short messages only, in lower case and without accents.
_NICE = r"(?:hermos|lind|precios|divin|bell|tiern|dulce|geni|la mejor|increible|bonit)"
_WORDS = [(re.compile(pattern), mood, text) for pattern, mood, text in (
    (r"\bte (?:odio|detesto)\b", "crying", ""),
    (r"\b(?:sos|eres) (?:una? |muy |re |tan |bien |medio )*(?:tont|estupid|idiota|inutil|fea\b|bob|mal[ao]\b)",
     "pouting", "¡OYE!"),
    (r"^(?:ja|je|ji){2,}\w*\b|\bque risa\b|\bme muero de risa\b", "grinning", ""),
    (r"\bte (?:amo|adoro|extran\w+)\b|\bte quiero(?! \w+[aei]r(?:te|me|lo|la|le|nos)?\b)", "in_love", ""),
    (r"^(?:dame |tirame |mandame |te mando )?(?:un )?bes(?:o|ito|os|itos)\b", "kiss", ""),
    (r"\babrazo\b", "hug", ""),
    (rf"\b(?:sos|eres|estas) (?:una? |muy |re |tan |bien |mi )*{_NICE}|\bque {_NICE}\w* (?:sos|eres|estas)\b",
     "blush_smile", "¡AY, GRACIAS!"),
    (r"\bbuenas noches\b|\bme voy a dormir\b|\ba dormir\b", "sleepy", "¡DULCES SUEÑOS!"),
    (r"^(?:chau|adios|nos vemos|hasta (?:luego|manana|pronto))\b", "wink", "¡CHAU!"),
    (r"\b(?:gracias|bien hecho|te felicito)\b", "loved", "¡DE NADA!"),
    (r"^(?:hola|holi\w*|buenas|buen dia|buenos dias|hey|ey)\b", "smiling", "¡HOLA!"),
)]


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text or "").lower())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).strip(" ¡!¿?.,").split())


def give(cue: Cue) -> None:
    with _lock:
        _cues.append((time.monotonic(), cue))


def take() -> list[Cue]:
    """The cues that wait, oldest first; they are handed over once."""
    with _lock:
        now = time.monotonic()
        fresh = [cue for at, cue in _cues if now - at <= FRESH_S]
        _cues.clear()
    return fresh


def heard(text: str) -> None:
    """He said something to her: a greeting, a compliment or an insult shows at once."""
    plain = _plain(text)
    if not plain or len(plain) > 80:
        return
    for pattern, mood, words in _WORDS:
        if pattern.search(plain):
            give(Cue(mood, words))
            return


def tool_started(name: str) -> None:
    global _work_since
    if _SILENT.search(name or ""):
        return
    with _lock:
        _work_since = _work_since or time.monotonic()
    for pattern, text, icon, style in _TOOLS:
        if pattern.search(name or ""):
            give(Cue("", text, icon, style, 3.4))
            return
    give(Cue("", "TRABAJANDO...", "", "white", 3.0))


def finished(proved: bool) -> None:
    """The reply is ready; `proved` when a tool really did the job."""
    global _work_since
    with _lock:
        since, _work_since = _work_since, 0.0
    if proved and since and time.monotonic() - since >= WORTH_A_CHEER_S:
        give(Cue("success", "", seconds=3.5))
