"""Tool ``screen_alert``: 'avisame cuando…' — she watches the screen and tells the owner."""
from core import screen_alert as _sa


def _seconds(value) -> str:
    return f"{int(value)} s" if float(value).is_integer() else f"{value:.1f} s"


def screen_alert(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "start").strip().lower()
    if action == "list":
        watches = _sa.list_watches()
        if not watches:
            return "No estoy mirando nada en la pantalla ahora."
        return "Estoy mirando la pantalla por:\n" + "\n".join(
            f"- [{w['id']}] «{w['condition']}» (cada {_seconds(w['interval'])}, "
            f"{w['checks']} miradas)" for w in watches)
    if action == "cancel":
        wid = str(p.get("id") or "all").strip()
        if _sa.cancel(wid):
            return "Dejé de mirar." if wid == "all" else f"Dejé de mirar [{wid}]."
        return f"No encontré ese aviso ({wid}). Usá action=list para ver los que corren."
    condition = str(p.get("condition") or "").strip()
    if not condition:
        return "Decime qué tengo que esperar ver en la pantalla (condition)."
    watch = _sa.start(condition, p.get("interval_seconds"), p.get("max_minutes"))
    if watch.get("status") == "refused":
        if watch.get("why") == "too_many":
            return (f"Ya estoy mirando {_sa.MAX_WATCHES} cosas a la vez; cancelá una "
                    "(action=cancel) antes de pedirme otra.")
        return "Decime qué tengo que esperar ver en la pantalla (condition)."
    return (f"Listo [{watch['id']}]: miro la pantalla cada {_seconds(watch['interval'])} y "
            f"te aviso cuando «{watch['condition']}». Si en {watch['minutes']} min no pasa, "
            "te digo que dejé de mirar. Uso el modelo de visión local, sin gastar Gemini.")
