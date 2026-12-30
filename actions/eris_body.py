"""Tool ``eris_body``: gestures, faces and steps of her pixel-art body on the desktop."""
import time
import unicodedata

from core import eris_body as _eb

GESTURES = _eb.GESTURES
MOODS = _eb.FACES
_LONG_S = 180.0  # a long pose nobody ends (body.DOING)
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
            return "Listo, mi cuerpo está abierto."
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
        new = body.new_gestures()  # poses drawn after this list was written
        found = _pick(name, GESTURES, {g: (g, said) for g, said in GESTURES.values()})
        if not found and name in new:
            found = (name, f"hice el gesto {name}")
        if not found:
            return f"No conozco ese gesto ({name or 'vacío'}). Tengo: {', '.join([*GESTURES, *new])}."
        fields = {"name": found[0]}
        if found[0] in _eb.DOING or p.get("seconds"):
            try:
                fields["seconds"] = min(3600.0, max(5.0, float(p.get("seconds") or _LONG_S)))
            except (TypeError, ValueError):
                fields["seconds"] = _LONG_S
        return body.order("fidget", **fields) or f"Hecho: {found[1]}."
    if action == "mood":
        emotion = _pick(name, _eb.EMOTIONS, {e: (e, said) for e, said in _eb.EMOTIONS.values()})
        if emotion:
            try:
                seconds = float(p.get("seconds") or 4)
            except (TypeError, ValueError):
                seconds = 4.0
            return body.do(emotion[0], seconds) or f"Hecho: {emotion[1]}."
        mood = _pick(name, MOODS, {m: m for m in MOODS.values()})
        if not mood:
            return f"No conozco esa cara ({name or 'vacío'}). Tengo: {', '.join([*MOODS, *_eb.EMOTIONS])}."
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
        return body.rest() or "Hecho: me quedé quieta, mirándote."
    if action == "look":
        where = _eb.LOOKS.get(f"mirar_{name}", "him")
        body.look_at(where)
        return f"Hecho: {'te miro' if where == 'him' else 'sigo el mouse con la mirada' if where == 'mouse' else f'miro hacia {name}'}."
    if action == "mirror":
        return body.mind.mirror() if body.mind is not None else "No pude mirarme ahora."
    if action == "status":
        s = body.state
        doing = _eb.DOING.get(s.get("scene")) or (
            "caminando" if s.get("walking") else "haciendo un gesto" if s.get("fidgeting") else "parada")
        return f"Mi cuerpo está abierto, {doing}, cara {s.get('mood')}, confianza {s.get('trust', 0):g} de 100."
    return f"No conozco esa acción ({action}). Uso: gesture, mood, walk, stop, look, mirror, show, hide, status."
