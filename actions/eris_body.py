"""Tool ``eris_body``: gestures, faces and steps of her pixel-art body on the desktop."""
import time
import unicodedata

from core import eris_body as _eb

# Spanish name -> (the body's gesture, how she tells it). Her refusals are not offered:
# they belong to the body's own limits.
GESTURES = {
    "paz": ("peace", "hice la seña de la paz"), "saludar": ("peace", "te saludé con la seña de la paz"),
    "sentarse": ("sit", "me senté"), "arrodillarse": ("kneel", "me arrodillé"),
    "agacharse": ("squat", "me agaché"), "estirarse": ("stretch", "me estiré"),
    "bostezar": ("yawn", "bostecé"), "senalar": ("point", "señalé"),
    "cruzar_brazos": ("cross", "me crucé de brazos"), "pelo": ("hair", "me acomodé el pelo"),
    "pollera": ("skirt", "me acomodé la pollera"), "pensativa": ("chin", "me apoyé el mentón en las manos"),
    "timida": ("shy", "me puse tímida"),
}
MOODS = {"normal": "neutral", "sonrisa": "smile", "feliz": "smile", "enojada": "angry",
         "triste": "sad", "pensando": "thinking"}
_CLOSED = "No pude: mi cuerpo está cerrado. Con action=show lo abro."


def _key(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").strip().lower())
    return "".join(c for c in text if not unicodedata.combining(c)).replace(" ", "_")


def _pick(name: str, table: dict, english: dict):
    """The entry of ``table`` for a Spanish name or the body's own English one."""
    if name in table:
        return table[name]
    return english.get(name)


def _show() -> str:
    if not _eb.chosen():
        return ("No pude: mi cuerpo no está elegido o no está en esta PC. "
                "Se elige en Ajustes, 'Flotante: Cuerpo de Eris'.")
    _eb.launch()
    end = time.monotonic() + 20
    while time.monotonic() < end:
        if _eb.online():
            return "Listo, mi cuerpo está en tu escritorio."
        time.sleep(0.25)
    return "No pude: abrí mi cuerpo pero todavía no contesta."


def eris_body(parameters: dict = None) -> str:
    p = parameters or {}
    action = _key(p.get("action") or "status")
    name = _key(p.get("name"))
    if action == "show":
        return _show()
    if action == "hide":
        return "Listo, cerré mi cuerpo." if _eb.close() else "Mi cuerpo ya estaba cerrado."
    body = _eb.get()
    if body is None or not body.online:
        return "Mi cuerpo está cerrado." if action == "status" else _CLOSED
    if action == "gesture":
        found = _pick(name, GESTURES, {g: (g, said) for g, said in GESTURES.values()})
        if not found:
            return f"No conozco ese gesto ({name or 'vacío'}). Tengo: {', '.join(GESTURES)}."
        return body.order("fidget", name=found[0]) or f"Hecho: {found[1]}."
    if action == "mood":
        mood = _pick(name, MOODS, {m: m for m in MOODS.values()})
        if not mood:
            return f"No conozco esa cara ({name or 'vacío'}). Tengo: {', '.join(MOODS)}."
        body.hold_mood(mood)
        return f"Hecho: pongo cara {name} por un minuto."
    if action == "walk":
        side = "izquierda" if _key(p.get("side") or name).startswith(("i", "l")) else "derecha"
        try:
            seconds = min(30.0, max(1.0, float(p.get("seconds") or 4)))
        except (TypeError, ValueError):
            seconds = 4.0
        problem = body.walk(side, seconds)
        if problem:
            return problem
        time.sleep(min(1.5, seconds))
        if seconds > 1.5 and not body.walking:
            return f"No avancé más: estoy contra el borde de la {side}."
        return f"Hecho: camino hacia la {side} de la pantalla."
    if action == "stop":
        return body.end_walk() or "Hecho: me quedé quieta, mirándote."
    if action == "look":
        x, y = {"izquierda": (-1, 0), "derecha": (1, 0), "arriba": (0, -1), "abajo": (0, 1)}.get(name, (0, 0))
        return body.order("look", x=x, y=y) or f"Hecho: miro {'libre' if (x, y) == (0, 0) else name}."
    if action == "status":
        s = body.state
        doing = "caminando" if s.get("walking") else "haciendo un gesto" if s.get("fidgeting") else "parada"
        return f"Mi cuerpo está en el escritorio, {doing}, cara {s.get('mood')}, confianza {s.get('trust', 0):g} de 100."
    return f"No conozco esa acción ({action}). Uso: gesture, mood, walk, stop, look, show, hide, status."
