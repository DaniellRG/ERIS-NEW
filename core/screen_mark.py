"""Tool ``screen_mark``: 'marcame el botón de inicio' — find it and ring it on the screen.

One vision request (``screen_grounding.locate``: Gemini, then the local model)
finds the thing on a full-size screenshot of the primary monitor; the overlay
(``gui.widgets.screen_marks``) rings it for a few seconds. Nothing is clicked.
"""
from __future__ import annotations

DEFAULT_SECONDS = 8.0
MAX_SECONDS = 60.0


def _screenshot():
    from core import pc_console
    return pc_console.screenshot()


def _show(marks, size, seconds) -> bool:
    from gui.widgets import screen_marks
    return screen_marks.show_marks(marks, size, seconds)


def _clear() -> bool:
    from gui.widgets import screen_marks
    return screen_marks.clear()


def _refined(grounding, target, png, width, height, hit) -> dict:
    """A second, zoomed look at the spot (like computer_use): the ring moves onto it.

    The box keeps its size and moves with the point; when the second look fails
    the first answer stands.
    """
    try:
        x, y = grounding.refine_point(target, png, width, height, hit["point"])
    except Exception:
        return hit
    dx, dy = x - hit["point"][0], y - hit["point"][1]
    box = hit.get("box")
    if box:
        box = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
    return {**hit, "point": (x, y), "box": box}


def screen_mark(parameters: dict = None) -> str:
    p = parameters or {}
    if str(p.get("action") or "").strip().lower() == "clear":
        _clear()
        return "Borré lo que había marcado en la pantalla."
    target = " ".join(str(p.get("target") or "").split())[:200]
    if not target:
        return "Decime qué querés que te marque en la pantalla (target)."
    try:
        seconds = float(p.get("seconds") or DEFAULT_SECONDS)
    except (TypeError, ValueError):
        seconds = DEFAULT_SECONDS
    seconds = min(MAX_SECONDS, max(2.0, seconds))
    from core import screen_grounding
    try:
        png, width, height = _screenshot()
        hit = screen_grounding.locate(target, png, width, height)
    except screen_grounding.GroundingError as exc:
        return f"No pude mirar la pantalla: {exc}"
    except Exception as exc:
        return f"No pude mirar la pantalla: {type(exc).__name__}: {exc}"
    if not hit.get("found"):
        return f"No encontré «{target}» en la pantalla: {hit.get('why') or 'no lo veo'}."
    hit = _refined(screen_grounding, target, png, width, height, hit)
    label = hit.get("label") or ""
    mark = {"box": hit.get("box"), "point": hit.get("point"), "label": label}
    if not _show([mark], (width, height), seconds):
        return "Lo encontré, pero no puedo dibujar en la pantalla (la ventana de ERIS no está abierta)."
    name = f"«{label}»" if label else f"«{target}»"
    return f"Listo, te marqué {name} en la pantalla por {int(seconds)} s."
