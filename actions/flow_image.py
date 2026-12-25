"""Tool ``flow_image``: images made in Google Flow, checked, saved and opened."""
from core import flow_images as _fi


def flow_image(parameters: dict = None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "make").strip().lower()
    if action == "login":
        return _fi.login()
    if action in ("save", "guardar", "descargar", "download", "keep"):
        return _fi.save_last()
    if action in ("show", "mostrar", "watch"):
        return _fi.show(True)
    if action in ("hide", "ocultar", "esconder"):
        return _fi.show(False)
    if action == "status":
        st = _fi.status()
        if st["busy"]:
            return "Estoy haciendo una imagen en Google Flow; te aviso cuando esté."
        last = st["last"]
        return "No estoy haciendo ninguna imagen." + (f" La última: {_fi.describe(last)}" if last else "")
    request = str(p.get("request") or p.get("prompt") or "").strip()
    if not request:
        return "Decime qué imagen querés que haga."
    prompt = str(p.get("prompt") or request).strip()
    aspect = str(p.get("aspect") or "1:1").strip()
    started = _fi.start(request, prompt, aspect)
    if started["status"] == "busy":
        return "Ya estoy haciendo otra imagen; esperá a que termine y te aviso."
    return ("Estoy haciendo la imagen en Google Flow (tarda alrededor de un minuto). "
            "Cuando esté la reviso, te la abro y te aviso.")
