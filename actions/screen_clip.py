"""Tool ``screen_clip``: 'Eris, grabá' / 'listo' — record the screen only when asked."""
from core import screen_clip as _sc


def _yes(value) -> bool:
    return str(value).strip().lower() in ("true", "1", "yes", "si", "sí", "on")


def screen_clip(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "start").strip().lower()
    if action == "status":
        st = _sc.status()
        if not st["recording"]:
            return "No estoy grabando."
        what = {"screen": "la pantalla", "game": "el juego", "camera": "con la cámara"}[st["mode"]]
        return f"Estoy grabando {what} hace {st['seconds']} s (paro sola a los {st['max_minutes']} min)."
    if action == "stop":
        saved = _sc.stop()
        if saved["status"] == "not_recording":
            return "No estoy grabando."
        if saved["status"] != "saved":
            return f"No pude guardar el clip: {saved.get('why', 'error')}."
        sound = "" if saved["sound"] else " (sin sonido)"
        return f"Guardé el clip de {saved['seconds']} s{sound} en {saved['path']}."
    mode = str(p.get("mode") or "screen").strip().lower()
    if mode not in _sc.MODES:
        return "Se graba de tres formas (mode): screen, game o camera."
    if mode == "camera" or _yes(p.get("camera")):
        from core import camera
        if not camera.asked_for():
            return camera.NOT_ASKED
    voice = p.get("voice")
    started = _sc.start(p.get("max_minutes"), mode, None if voice is None else _yes(voice), _yes(p.get("camera")))
    if started["status"] == "already":
        return "Ya estoy grabando; decime 'listo' o apretá Ctrl+Alt+R para parar."
    if started["status"] != "recording":
        return f"No pude grabar: {started.get('why', 'error')}."
    return (f"{_sc.told(started)} desde ahora (paro sola a los {started['max_minutes']} min)."
            f" Decime 'listo' o apretá Ctrl+Alt+R para parar; lo guardo en Videos\\ERIS Clips.")
