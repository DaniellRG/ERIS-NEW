"""What is being worked on now, in one list for the bar and for Eris: her long requests, GPT, an image,
a recording, the tasks she does alone, and the other AIs of the PC (those are only told, never touched)."""
from __future__ import annotations

import time

SHOW_AFTER = 4.0  # a request that is answered at once is not a job

_DOING = {  # what a tool is about, for who does not know its name
    "computer_use": "usando la pantalla", "use_program": "usando un programa", "draw_picture": "dibujando",
    "agent_loop": "haciendo el trabajo por pasos", "web_search": "buscando en internet", "web_research": "buscando en internet",
    "browser_control": "usando el navegador", "video_analyzer": "mirando un video", "code_sandbox": "probando un programa",
    "terminal_agent": "usando la terminal", "vm_practice": "practicando en la máquina virtual", "gui_train": "practicando en la máquina virtual",
    "study_mode": "leyendo el material", "document_handler": "trabajando con un documento", "flow_image": "preparando una imagen",
}


_CLIPS = {"screen": "la pantalla", "game": "el juego", "camera": "con la cámara"}


def _hers() -> list:
    from core import turn_guard
    found = []
    for work in turn_guard.running():
        seconds = work.seconds()
        if seconds >= SHOW_AFTER and (work.doing or work.tools):
            asked = " ".join(work.request.split())
            found.append({"key": "eris", "who": "Eris", "drawing": "bars", "stop": True, "since": time.time() - seconds,
                          "what": f"{_DOING.get(work.doing, 'trabajando')}: {asked}" if asked else _DOING.get(work.doing, "trabajando")})
    return found


def _gpt() -> list:
    from core import gpt_codex
    job = gpt_codex._job
    if job is None or not gpt_codex.busy():
        return []
    return [{"key": "gpt", "who": "GPT", "drawing": "chip", "stop": True, "since": job["began"], "what": " ".join(job["goal"].split())}]


def _image() -> list:
    from core import flow_images
    now = flow_images.status()
    return [{"key": "image", "who": "Imagen", "drawing": "palette", "stop": True, "since": now.get("began"),
             "what": " ".join(now.get("request", "").split())}] if now["busy"] else []


def _clip() -> list:
    from core import screen_clip
    now = screen_clip.status()
    return [{"key": "clip", "who": "Grabación", "drawing": "clip", "stop": True, "since": time.time() - now["seconds"],
             "what": f"{_CLIPS.get(now.get('mode'), 'la pantalla')}, hasta {now['max_minutes']} min"}] if now["recording"] else []


def _alone() -> list:
    from core import unattended_runner
    if not unattended_runner.is_running():
        return []
    return [{"key": "alone", "who": "Eris, sola", "drawing": "check", "stop": False, "since": None, "what": " ".join(str(t.get("goal", "")).split())}
            for t in unattended_runner.list_tasks() if t.get("state") == "running"]


def _others() -> list:
    from core import ai_notice
    return [{"key": "ai", "who": s["who"], "drawing": "screen", "stop": False, "since": time.time() - s["seconds"],
             "what": (f"{s['why']} en {s['project']}" if s["project"] else s["why"]) if s["why"] else s["project"] or "trabajando"}
            for s in ai_notice.sessions()]


def now() -> list:
    """[{key, who, what, drawing, since, stop}], those he can stop first. One part that fails is left out."""
    found = []
    for look in (_hers, _gpt, _image, _clip, _alone, _others):
        try:
            found += look()
        except Exception:
            continue
    return found


def stop(key: str) -> str:
    """Stop one of those that can be stopped; in words how it ended."""
    if not any(job["key"] == key and job["stop"] for job in now()):
        return "Eso ya había terminado."
    if key == "eris":
        from core import work_stop
        work_stop.request()
        return "Le dije a Eris que pare: termina el paso en que está y para."
    if key == "gpt":
        from core import gpt_codex
        return gpt_codex.cancel()
    if key == "image":
        from core import flow_images
        return flow_images.cancel()
    from core import screen_clip
    return screen_clip.toggle()


def lasted(since: float | None, now_: float | None = None) -> str:
    """How long it has been at it, short."""
    if since is None:
        return ""
    minutes = int(max(0.0, (now_ or time.time()) - since) // 60)
    return "recién" if not minutes else f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d}"


def said() -> str:
    """For Eris: what is running, a line each."""
    rows = [f"- {job['who']}: {job['what'][:200]}" + (f" ({lasted(job['since'])})" if job["since"] else "")
            + (f" [se puede parar: {job['key']}]" if job["stop"] else "") for job in now()]
    return "Trabajos en curso:\n" + "\n".join(rows) if rows else "No hay ningún trabajo en curso."
