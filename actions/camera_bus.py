"""Tool ``camera_bus``: the camera of the PC, for Eris (core.camera). It goes on only because her owner asked."""
from __future__ import annotations

import time

from core import camera

_LOOK = ("look", "analyze", "read", "see", "mirar", "observar")
_PHOTO = ("photo", "snapshot", "capture", "foto")


def _info() -> str:
    now = camera.state()
    if not now["cameras"]:
        return camera.NONE + "."
    rows = [f"- {c['name']}" + ("" if c["real"] else " (la inventa otro programa)") + (" [la elegida]" if c["name"] == now["name"] else "")
            for c in now["cameras"]]
    what = {"see": "te veo mientras hablamos", "clip": "se está grabando", "page": "se ve en la barra", "look": "estoy mirando"}
    using = ", ".join(what[who] for who in now["who"] if who in what)
    return "Cámaras de la PC:\n" + "\n".join(rows) + f"\nAhora está {'prendida: ' + using if now['on'] else 'apagada'}."


def _look(question: str) -> str:
    seen = camera.look(question)
    if seen["status"] != "seen":
        return f"No pude mirar: {seen['why']}."
    return f"Lo que se ve ahora por la cámara (la imagen no quedó guardada):\n{seen['words']}"


def _photo() -> str:
    was_on = camera.is_on()
    why = camera.hold("look")
    if why:
        return f"No pude sacar la foto: {why}."
    try:
        if not was_on:
            time.sleep(camera.EXPOSURE)
        shot = camera.photo()
    finally:
        camera.let_go("look")
    return f"Saqué la foto y la guardé en {shot['path']}." if shot["status"] == "saved" else f"No pude sacar la foto: {shot['why']}."


def _see(on: bool) -> str:
    if not on:
        camera.see(False)
        return "Dejé de verte." + (" La cámara sigue prendida: la usa la barra o la grabación." if camera.is_on() else " La cámara quedó apagada.")
    from gui.widgets import eris_bar
    if eris_bar.current() is None:
        return "Para verte mientras hablamos necesito la barra, que es donde se ve que la cámara está prendida. Si querés, te miro una vez."
    why = camera.see(True)
    return f"No pude: {why}." if why else ("Ahora te veo mientras hablamos: miro una imagen cada vez que me hablás, no se guarda ninguna, "
                                           "y se apaga sola si pasan 15 minutos sin hablar.")


def camera_bus(parameters: dict = None, player=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "info").strip().lower()
    question = str(p.get("question") or p.get("prompt") or "").strip()
    if action == "info":
        return _info()
    if action == "see_off":
        return _see(False)
    if action == "off":
        camera.turn_off()
        return "Apagué la cámara."
    turns_on = {"see_on": lambda: _see(True), "photo": _photo, "look": lambda: _look(question)}
    action = "look" if action in _LOOK else "photo" if action in _PHOTO else action
    if action not in turns_on:
        return "Acciones: info, look, photo, see_on, see_off, off."
    return turns_on[action]() if camera.asked_for() else camera.NOT_ASKED
