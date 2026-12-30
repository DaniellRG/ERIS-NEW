"""Is the owner's answer to a permission question a yes?

The answer may be free text, so only what is a yes from beginning to end counts:
one word that is not known here ("no quiero", "sí pero mañana", "ok cancelar"),
a question, a condition ("si eso", "si podés") or silence is a no.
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


# A yes only when nothing else softens them: "listo, gracias" may also mean "leave it".
_SOFT = frozenset("bueno listo".split())
# "Sí, borralo": the order repeated. Alone it is not an answer.
_ORDER = re.compile(r"(borr|elimin|instal|desinstal|cambi|reemplaz|mand|envi|guard|copi|descarg|actualiz|aplic|reinici|"
                    r"sac|limpi|cerr|edit|arregl|cre|us|abri|escribi|corre|move|pone)(a|e)?(lo|la|los|las)?")
# "si" without its accent, joined to what follows, is a condition unless this comes next.
_CONDITION = re.compile(r"(?<!\w)si\s+(?!(?:por favor|porfa|please|dale|claro|obvio|hacelo|hazlo|gracias|eris|si)\b)\w", re.I)


def is_yes(answer) -> bool:
    if isinstance(answer, bool):
        return answer
    if not isinstance(answer, str) or "?" in answer or "¿" in answer:
        return False
    if _CONDITION.search(answer):
        return False
    text = "".join(c for c in unicodedata.normalize("NFKD", answer.lower()) if not unicodedata.combining(c))
    text = _PHRASES.sub("yes", text)
    words = [re.sub(r"^s+i+$", "si", word) for word in re.findall(r"[^\W_]+", text.replace("'", ""))]
    # The English shortcut is also the Spanish conjunction "and".
    if "y" in words:
        return words == ["y"]
    if "podes" in words or "puedes" in words:  # "sí, podés"
        words = [w for w in words if w not in ("podes", "puedes")] if words[0] in _YES else ["?"]
    soft = [w for w in words if w in _SOFT]
    if soft and any(w in _FILLERS - {"eris"} for w in words):
        return False
    return any(w in _YES or w in _SOFT for w in words) and \
        all(w in _YES or w in _SOFT or w in _FILLERS or _ORDER.fullmatch(w) for w in words)
