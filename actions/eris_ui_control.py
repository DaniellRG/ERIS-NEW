# -*- coding: utf-8 -*-
"""
eris_ui_control.py — how ERIS is seen: her look, out of sight or back, her state and her log.
"""
from __future__ import annotations

from core import her_look

_CALLED = {"barra": "bar", "orbe": "orb", "esfera": "orb", "cara": "face", "robot": "face", "carita": "face",
           "cuerpo": "body", "modelo 3d": "vrm", "modelo": "vrm", "3d": "vrm", "avatar": "vrm"}
_STATES = ("IDLE", "LISTENING", "THINKING", "SPEAKING", "OFFLINE")
_SHOWN = {"show", "focus", "restore"}
_HIDDEN = {"hide", "minimize"}


def eris_ui_control(parameters: dict = None, player=None) -> str:
    parameters = parameters or {}
    action = str(parameters.get("action") or "").strip().lower()
    window, on_gui = getattr(player, "_win", None), getattr(player, "_marshal", None)
    if window is None or on_gui is None:
        return "Error: desde acá no llego a mi interfaz de la PC."

    if action == "look":
        asked = str(parameters.get("look") or "").strip().lower()
        look = _CALLED.get(asked, asked)
        can = her_look.offered()
        words = ", ".join(her_look.LOOKS[one].lower() for one in can)
        if not asked:
            return f"Ahora me ve como {her_look.LOOKS[her_look.now()].lower()}. En esta PC puedo ser: {words}."
        if look not in can:
            return f"Error: en esta PC no puedo verme como '{asked}'. Puedo ser: {words}."
        on_gui(window.wear_look, look)
        return f"Listo: ahora me ve como {her_look.LOOKS[look].lower()}, flotando en la pantalla."

    if action in _SHOWN or action in _HIDDEN:
        shown = action in _SHOWN and str(parameters.get("visible", True)).lower() not in ("false", "0", "no")
        on_gui(window.show_main if shown else window.put_away)
        if shown:
            return "Listo: estoy a la vista."
        return "Listo: cerré la barra." if her_look.now() == "bar" else (
            "Listo: me escondí, pero sigo escuchando. Vuelvo si me lo pide o con un clic en mi ícono, al lado del reloj.")

    if action == "state":
        state = str(parameters.get("state") or "").strip().upper()
        if state not in _STATES:
            return f"Error: estado inválido. Uno de: {', '.join(_STATES)}."
        player.set_state(state)
        return f"Mi estado ahora es {state}."

    if action == "log":
        text = str(parameters.get("text") or "").strip()
        if not text:
            return "Error: falta 'text'."
        player.write_log(f"CMD: {text}")
        return "Lo escribí en mi registro."

    return "Acciones: look (look), show, hide, state (state), log (text)."
