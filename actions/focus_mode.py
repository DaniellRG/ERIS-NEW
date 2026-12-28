"""Tool ``focus_mode``: 'concentración 25 minutos' (she minds the clock) and 'no me hables hasta que te diga'."""
from datetime import date, timedelta

from core import focus_mode as _fm


def _hours(minutes: int) -> str:
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def focus_mode(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "start").strip().lower()
    if action == "stop":
        done = _fm.stop()
        if done is None:
            return "No hay ninguna concentración en curso."
        return "Terminé la concentración." + (f" Quedan anotados {done} minutos de esta ronda." if done else "")
    if action == "quiet":
        end = _fm.hush_end(_fm.hush(p.get("minutes")))
        return (f"Me quedo tranquila {end}: no empiezo charla ni comentarios. Si me habla le contesto, y sus "
                "recordatorios y avisos sí suenan. Decíselo en una frase corta.")
    if action == "talk":
        return "Listo, vuelvo a hablar por mi cuenta." if _fm.speak_again() else "No estaba en silencio."
    if action == "status":
        found = _fm.current()
        asked = _fm.hushed()
        today = sum(r["minutes"] for r in _fm.rounds_since(date.today().isoformat()))
        week = sum(r["minutes"] for r in _fm.rounds_since((date.today() - timedelta(days=6)).isoformat()))
        done = f"Hoy lleva {_hours(today)} terminados y en los últimos 7 días {_hours(week)}."
        if asked:
            done += f" Además me pidió que esté tranquila {_fm.hush_end(asked)}."
        if not found:
            return "No hay ninguna concentración en curso. " + done
        phase = "trabajando" if found["phase"] == "work" else "descansando"
        return (f"Está {phase}, faltan {_fm.left(found)} min (ronda {found['round']} de {found['rounds']}). " + done)
    if action != "start":
        return "Acciones de focus_mode: start, stop, status, quiet, talk."
    found = _fm.start(p.get("minutes"), p.get("topic") or "", p.get("break_minutes"), p.get("rounds"))
    plan = (f"{found['rounds']} rondas de {found['work']} min con {found['rest']} de descanso"
            if found["rounds"] > 1 else f"{found['work']} min")
    return (f"Concentración empezada: {plan}, la primera hasta las {_fm._clock(found['until'])}. Mientras tanto no "
            "hablo sola (sus recordatorios sí suenan), aviso cada descanso y la corta cuando quiera. "
            "Decíselo en una frase y callate.")
