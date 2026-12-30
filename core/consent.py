"""Is the owner's answer to a permission question a yes?

The answer may be free text, so only what is a yes from beginning to end counts:
one word that is not known here ("no quiero", "sí pero mañana", "ok cancelar"),
a question or silence is a no.
"""
from __future__ import annotations

import re
import unicodedata

_PHRASES = re.compile(r"\b(de acuerdo|por supuesto|esta bien|go ahead|do it|of course|go for it)\b")
_YES = frozenset("""
    yes si s sip sep y yep yeah yup ok okay oki dale claro obvio adelante sure proceed
    hacelo hazlo hagalo ejecuta ejecutalo ejecutar autorizo autorizado autorizar apruebo aprobado aprobar
    acepto aceptado aceptar confirmo confirmado confirmar permito permitido permitir
    approve approved allow allowed accept accepted confirm confirmed permit true
""".split())
_FILLERS = frozenset("eris por favor porfa please gracias thanks thank you i lo la it that this eso ahora now "
                     "quiero que".split())


def is_yes(answer) -> bool:
    if isinstance(answer, bool):
        return answer
    if not isinstance(answer, str) or "?" in answer or "¿" in answer:
        return False
    text = "".join(c for c in unicodedata.normalize("NFKD", answer.lower()) if not unicodedata.combining(c))
    text = _PHRASES.sub("yes", text)
    words = [re.sub(r"^s+i+$", "si", word) for word in re.findall(r"[^\W_]+", text.replace("'", ""))]
    return any(w in _YES for w in words) and all(w in _YES or w in _FILLERS for w in words)
