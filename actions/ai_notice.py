"""Tool ``ai_notice``: she says when Claude Code or Codex finishes a job or needs the owner."""
from core import ai_notice as _an


def ai_notice(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "status").strip().lower()
    if action == "off":
        _an.set_enabled(False)
        return "Listo, no te aviso más de Claude Code ni de Codex hasta que me lo pidas."
    if action == "on":
        seconds = p.get("min_seconds")
        try:
            seconds = None if seconds in (None, "") else max(0, int(float(seconds)))
        except (TypeError, ValueError):
            return "min_seconds tiene que ser un número de segundos."
        _an.set_enabled(True, seconds)
        return ("Listo, te aviso cuando Claude Code o Codex terminen un trabajo largo o cuando "
                "Claude Code se quede esperándote.")
    if action != "status":
        return "Acciones: on, off o status."
    lines = _an.now_working()
    notices = "apagados" if _an._config().get("ai_notice_enabled") is False else "encendidos"
    doing = "\n".join(f"- {line}" for line in lines) if lines else "Ninguna IA está trabajando en la PC ahora."
    return f"{doing}\nMis avisos están {notices}."
