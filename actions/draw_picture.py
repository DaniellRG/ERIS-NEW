"""draw_picture: ERIS draws any subject in Paint with the real mouse and proves it.

Plan the picture as shapes, look at it in private and fix it, draw it in a new
Paint window with pencil and bucket, then compare the real canvas with the
plan. "Dibujé" is only said when the canvas on the screen matches.
"""
from __future__ import annotations

import json
import os
import threading

from core import drawing
from core import pc_console as pc
from core.paint_app import CanvasChanged, Paint, PaintError

_PLANS = 3        # designs tried before the mouse moves
_DRAWS = 2        # times the picture is drawn when the canvas does not match
_REPAIRS = 3      # looks at the canvas to redo what Paint lost
_MATCH = 0.97     # similarity that counts as "it is really there"
_BUSY = threading.Lock()


def _on_windows() -> bool:
    return os.name == "nt"


def _ask(prompt: str) -> str:
    from core.model_router import quick_chat
    return quick_chat(prompt, task="agent")


def _judge(subject: str, png: bytes) -> tuple:
    from core.flow_images import judge
    return judge(f"un dibujo simple hecho en Paint: {subject}. Cada parte tiene que estar en su lugar y unida "
                 "a lo que corresponde: nada flota, sobra ni tapa lo que no debe (una chimenea sale del techo, no "
                 "está al lado de la casa)", png)


def _design(subject: str, width: int, height: int) -> tuple[list, object, str]:
    """(ops, picture, doubt) of a design that looks like the subject."""
    previous = problem = ""
    best, error = None, "el modelo no contestó"
    for _ in range(_PLANS):
        try:
            shapes = drawing.parse_plan(_ask(drawing.plan_prompt(subject, width, height, previous, problem)))
        except drawing.DrawingError as e:
            error = str(e)
            continue
        except Exception as e:
            error = f"ningún modelo pudo diseñarlo ({type(e).__name__})"
            continue
        ops, picture = drawing.compile_ops(shapes, width, height)
        ok, why = _judge(subject, drawing.png(picture))
        best = (ops, picture, "" if ok else (why or "no estoy segura de que se reconozca"))
        if ok is not False:
            return best
        previous, problem = json.dumps(shapes, ensure_ascii=False)[:6000], why
    if best is None:
        raise drawing.DrawingError(error)
    return best


def draw_picture(parameters: dict = None, player=None) -> str:
    """Draw ``subject`` in a new Paint window and check it on the screen."""
    params = parameters or {}
    subject = ": ".join(v for k in ("subject", "details") if (v := str(params.get(k) or "").strip()))
    if not subject:
        return "Error: falta 'subject' (qué hay que dibujar)."
    if not _on_windows():
        return "Error: dibujar en Paint solo funciona en Windows."
    if not _BUSY.acquire(blocking=False):
        return "Error: ya estoy dibujando otra cosa; esperá a que termine."
    try:
        try:
            return _draw(subject)
        except CanvasChanged:
            return _draw(subject)  # the owner resized it: a new window, from the start
    except (PaintError, drawing.DrawingError, pc.PCConsoleError) as e:
        return f"Error: no terminé el dibujo: {e}"
    finally:
        _BUSY.release()


def _draw(subject: str) -> str:
    pc.begin()
    paint = Paint()
    ops, planned, doubt = _design(subject, *paint.size)
    match = 0.0
    for attempt in range(_DRAWS):
        if attempt:
            paint.clear()
        paint.draw(ops)
        for _ in range(_REPAIRS):
            real = paint.picture()
            match = drawing.similarity(real, planned)
            lost = drawing.repairs(real, planned, ops) if real.shape == planned.shape else []
            if not lost:
                break
            paint.repair(lost)
        else:
            match = drawing.similarity(paint.picture(), planned)
        if match >= _MATCH:
            break
    if match < _MATCH:
        return (f"Error: no terminé el dibujo: moví el mouse pero en el lienzo solo está el {match:.0%} "
                "de lo que tenía que quedar.")
    strokes = sum(1 for op in ops if op[0] == "stroke")
    note = f" Detalle que no me convence: {doubt}." if doubt else ""
    return (f"Hecho y comprobado en la pantalla: dibujé {subject} en Paint con el mouse ({strokes} trazos, "
            f"{len(ops) - strokes} rellenos; el lienzo coincide {match:.0%} con lo planeado). "
            f"Está abierto en una ventana nueva de Paint, sin guardar.{note}")
