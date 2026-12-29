"""What he may mean while he writes in the line of the bar: a program, a page, a button, a file or a sum.

These are only offers next to what he writes. Enter always hands the whole text to her; an offer
runs when he picks it. Nothing here asks a model or touches the PC.
"""
from __future__ import annotations

import ast
import operator
import re
import unicodedata
from dataclasses import dataclass

from core import screen_text

MOST = 7           # offers at once, next to "ask her"
_WORDS_MAX = 4     # a longer text is something to tell her, not a name
_LEAD = {"abre", "abri", "abrir", "abrime", "abreme", "anda", "ir", "ve", "entra", "a", "al", "el", "la", "los", "las",
         "mostrar", "mostra", "mostrame", "muestrame", "mi", "mis"}


@dataclass(frozen=True)
class Offer:
    kind: str       # app, page, do, order, file, sum
    what: str       # which one: an id, a page, an action, a path, the result
    words: str
    hint: str = ""
    drawing: str = ""


# (kind, which, its words, its drawing, other words he may use)
_KNOWN = (
    ("page", "home", "Inicio", "home", "principal resumen"),
    ("page", "music", "Música", "note", "cancion letra"),
    ("page", "calendar", "Calendario", "calendar", "agenda eventos recordatorios"),
    ("page", "files", "Archivos", "folder", "estante"),
    ("page", "clipboard", "Portapapeles", "copied", "copiado copiar"),
    ("page", "timer", "Concentración", "timer", "tareas notas pomodoro"),
    ("page", "controls", "Controles", "sliders", "volumen brillo sonido wifi bluetooth internet"),
    ("page", "apps", "Aplicaciones", "grid", "programas"),
    ("page", "chat", "Charla", "chat", "conversacion mensajes"),
    ("page", "camera", "Cámara", "camera", "foto video selfie filmar verme webcam grabarme juego gameplay"),
    ("page", "eris", "Eris", "bars", "estado"),
    ("do", "capture", "Captura de pantalla", "camera", "recorte foto"),
    ("do", "text", "Copiar texto de la pantalla", "scan", "leer imagen video ocr"),
    ("do", "clip", "Grabar la pantalla", "clip", "grabacion video parar"),
    ("do", "desktop", "Mostrar el escritorio", "screen", "minimizar todo"),
    ("do", "files", "Explorador de archivos", "folder", "carpetas"),
    ("do", "lock", "Bloquear la PC", "lock", "computadora"),
    ("do", "mute", "Silenciar o activar la voz de Eris", "bars", "callar"),
    ("do", "mic", "Silenciar o activar el micrófono", "mic", "discord mutear"),
    ("do", "quiet", "Que Eris no me hable, o que vuelva a hablar", "moon", "silencio molestar"),
    ("do", "focus", "Concentración de 25 minutos", "timer", "empezar ronda pomodoro"),
    ("order", "settings", "Configuración de Eris", "gear", "ajustes opciones claves voz"),
    ("order", "memories", "Lo que Eris sabe de vos", "book", "memoria recuerdos"),
    ("order", "bond", "Eris y vos", "heart", "relacion nivel"),
    ("order", "games", "Jugar con Eris", "game", "juegos ajedrez"),
    ("order", "updates", "Buscar actualizaciones de Eris", "refresh", "actualizar version"),
    ("do", "check", "Probar que Eris ande bien", "pulse", "diagnostico prueba"),
)
_HINTS = {"page": "Página", "do": "Hacer", "order": "Abrir"}


def plain(text: str) -> str:
    """Lower case and without accents."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _said(text: str) -> list:
    words = re.findall(r"[\w.+#-]+", plain(text))
    while words and words[0] in _LEAD:
        words.pop(0)
    return words


def names_something(text: str) -> bool:
    """Short enough to be a name; the rest is something to tell her."""
    words = _said(text)
    return 0 < len(words) <= _WORDS_MAX and len("".join(words)) >= 2


def _fits(words: list, name: str, others: str = "") -> int | None:
    """0 when the name begins so, 1 when a word of it does, 2 by another word; None when it is not that."""
    name = plain(name)
    if name.startswith(" ".join(words)):
        return 0
    own, all_ = re.findall(r"[\w+#]+", name), re.findall(r"[\w+#]+", f"{name} {others}")
    if all(any(part.startswith(word) for part in own) for word in words):
        return 1
    return 2 if all(any(part.startswith(word) for part in all_) for word in words) else None


def find(text: str, apps=(), files=()) -> list:
    """What the text may name, the best first. ``apps`` come in the order he uses them."""
    found = []
    total = reckon(text)
    if total:
        found.append(Offer("sum", total, f"= {total}", "Copiar", "copied"))
    if not names_something(text):
        return found
    words = _said(text)
    near = []
    for at, app in enumerate(apps or ()):
        fit = _fits(words, app["name"])
        if fit is not None:
            near.append((fit, 0, at, Offer("app", app["id"], app["name"], "Programa")))
    near = sorted(near, key=lambda n: n[:3])[:4]
    for at, (kind, what, name, drawing, others) in enumerate(_KNOWN):
        if what == "text" and not screen_text.available():
            continue
        fit = _fits(words, name, others)
        if fit is not None:
            near.append((fit, 1, at, Offer(kind, what, name, _HINTS[kind], drawing)))
    for at, file in enumerate(files or ()):
        fit = _fits(words, file["name"])
        if fit is not None:
            near.append((fit, 2, at, Offer("file", file["path"], file["name"], "Archivo", "folder")))
    return (found + [offer for *_, offer in sorted(near, key=lambda n: n[:3])])[:MOST]


# ── sums ─────────────────────────────────────────────────────────────────────

_DOES = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def reckon(text: str) -> str:
    """The result of a sum such as ``3,5 x 4`` or ``15% de 240``, or nothing when it is not one."""
    text = text.strip().rstrip("=").strip().lower()
    if not text or len(text) > 60 or not re.search(r"\d", text):
        return ""
    comma = "," in text
    ready = re.sub(r"(?<=\d),(?=\d)", ".", text)
    ready = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*de\s*", r"\1/100*", ready)
    ready = re.sub(r"(?<=[\d)])\s*[x×]\s*(?=[\d(-])", "*", ready).replace("÷", "/")
    if "**" in ready or "//" in ready or not re.fullmatch(r"[\d.\s+\-*/()]+", ready):
        return ""
    try:
        tree = ast.parse(ready, mode="eval").body
        if not isinstance(tree, ast.BinOp):
            return ""
        value = _value(tree)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, RecursionError, MemoryError):
        return ""
    said = f"{round(value, 6):.6f}".rstrip("0").rstrip(".") if abs(value) < 1e15 else f"{value:.6g}"
    said = "0" if said == "-0" else said
    return said.replace(".", ",") if comma else said


def _value(part) -> float:
    if isinstance(part, ast.Constant) and type(part.value) in (int, float):
        return part.value
    if isinstance(part, ast.UnaryOp) and isinstance(part.op, (ast.USub, ast.UAdd)):
        return -_value(part.operand) if isinstance(part.op, ast.USub) else _value(part.operand)
    if isinstance(part, ast.BinOp) and type(part.op) in _DOES:
        return _DOES[type(part.op)](_value(part.left), _value(part.right))
    raise ValueError("not a sum")
