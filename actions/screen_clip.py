"""Tool ``screen_clip``: 'Eris, grabá' / 'listo' — record the screen only when asked."""
from core import screen_clip as _sc


def screen_clip(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "start").strip().lower()
    if action == "status":
        st = _sc.status()
        if not st["recording"]:
            return "No estoy grabando la pantalla."
        return f"Estoy grabando la pantalla hace {st['seconds']} s (paro sola a los {st['max_minutes']} min)."
    if action == "stop":
        saved = _sc.stop()
        if saved["status"] == "not_recording":
            return "No estoy grabando la pantalla."
        if saved["status"] != "saved":
            return f"No pude guardar el clip: {saved.get('why', 'error')}."
        sound = "" if saved["sound"] else " (sin sonido)"
        return f"Guardé el clip de {saved['seconds']} s{sound} en {saved['path']}."
    started = _sc.start(p.get("max_minutes"))
    if started["status"] == "already":
        return "Ya estoy grabando; decime 'listo' o apretá Ctrl+Alt+R para parar."
    if started["status"] != "recording":
        return f"No pude grabar la pantalla: {started.get('why', 'error')}."
    sound = "" if started["sound"] else f" Sin sonido de la PC: {started['sound_why']}."
    return (f"Grabando la pantalla desde ahora (paro sola a los {started['max_minutes']} min)."
            f"{sound} Decime 'listo' o apretá Ctrl+Alt+R para parar; lo guardo en Videos\\ERIS Clips.")
