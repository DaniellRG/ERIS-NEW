"""'Eris, haceme una imagen de…': Google Flow first, checked with her own eyes.

One job at a time on a background thread (a generation takes about a minute):
Flow makes the image (``core.flow_site``), her vision model compares it with
what the owner asked (local model first, Gemini only as a backup, to keep the
free quota), and a wrong one gets a fixed prompt and another try, at most
``MAX_ATTEMPTS``. The chosen image is saved in Pictures/ERIS and opened, and
she says where. When Flow cannot (not signed in, daily cap, page changed,
too many requests) the image comes from Pollinations and she says why; a
prompt Google refuses is never sent around the refusal. Her notes on using
Flow are in ``data/knowledge/google_flow.md``.
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from core.user_folders import folder as user_folder

from core import flow_site
from core.flow_site import FlowError

MAX_ATTEMPTS = 3
WAIT_BETWEEN = 4.0        # seconds between attempts: human pace for Google
ASPECTS = ("1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "4:5", "5:4", "21:9")
GUIDE = Path(__file__).resolve().parent.parent / "data" / "knowledge" / "google_flow.md"

_lock = threading.Lock()
_job: threading.Thread | None = None
_doing: dict = {}  # what the running job makes and when it began
_last: dict | None = None
_saved: str = ""  # where the last preview went when he asked to keep it
_notifier = None


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


def _notify(text: str) -> None:
    print(f"[ERIS] [IMAGEN] {text}")  # in eris.log too, not only in the window
    try:
        if _notifier is not None:
            _notifier(text)
    except Exception as exc:
        print(f"[ERIS] Image notice failed: {exc}")


def _out_dir() -> Path:
    return user_folder("pictures") / "ERIS"


def _preview_dir() -> Path:
    """Where the one image waiting for his «guardala» lives (each new image replaces it)."""
    return Path(tempfile.gettempdir()) / "ERIS"


def _open(path: str) -> None:
    try:
        if os.name == "nt":
            os.startfile(path)  # noqa: S606 - a file ERIS just saved
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        print(f"[ERIS] Could not open the image: {exc}")


def _session():
    return flow_site.session(visible=False)


def login() -> str:
    if status()["busy"]:
        return "Estoy usando Flow para una imagen; cuando termine te abro la página para iniciar sesión."
    return flow_site.open_login()


def show(on: bool) -> str:
    """He wants to watch her work in Flow (or not): remembered, and the working window moves now."""
    flow_site.set_show_browser(on)
    busy = status()["busy"]
    moved = busy and flow_site.move_window(on)
    if not on:
        return "Listo, vuelvo a hacer las imágenes con la ventana escondida."
    if moved:
        return ("Te traje a la pantalla la ventana de Chrome donde la estoy haciendo. Mirá tranquilo, "
                "pero no hagas clic adentro hasta que termine, que me puedo perder. Las próximas también te las muestro.")
    if busy:
        return ("Ahora no tengo una ventana de Chrome para mostrarte; si la abro para esta imagen o la próxima, "
                "la vas a ver en pantalla. No hagas clic adentro hasta que termine.")
    return ("Listo: la próxima imagen la vas a ver hacerse en una ventana de Chrome. "
            "Mirá sin hacer clic adentro hasta que termine, que me puedo perder.")


# ── her eyes ──

def _ext(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "png"


def _ask_vision(parts: list) -> str | None:
    from core import local_vision
    answer, _why = local_vision.ask(parts, json_mode=True)
    if answer:
        return answer
    try:
        from actions.video_analyzer import _gemini_vision_remote
        answer, _why = _gemini_vision_remote(parts)
        return answer
    except Exception:
        return None


def judge(request: str, data: bytes) -> tuple:
    """(True, "") it matches, (False, what is wrong), or (None, why she could not look)."""
    prompt = (
        f"El dueño pidió esta imagen: «{request}». Mirala y decí si es lo que pidió: el sujeto, "
        "la cantidad, los colores, el estilo y cualquier texto escrito. Detalles chicos no importan; "
        "un error claro sí (otro sujeto, otra cantidad, texto mal escrito, cuerpos deformes). "
        'Respondé solo JSON: {"ok": true o false, "problema": "qué está mal, en pocas palabras"}')
    answer = _ask_vision([{"text": prompt},
                          {"inline_data": {"mime_type": f"image/{_ext(data).replace('jpg', 'jpeg')}",
                                           "data": base64.b64encode(data).decode()}}])
    if not answer:
        return None, "no pude mirarla con ningún modelo de visión"
    match = re.search(r"\{.*\}", answer, re.S)
    try:
        parsed = json.loads(match.group(0) if match else answer)
    except (ValueError, AttributeError):
        return None, "el modelo de visión no contestó claro"
    if not isinstance(parsed, dict):
        return None, "el modelo de visión no contestó claro"
    ok = parsed.get("ok")
    if not isinstance(ok, bool):
        return None, "el modelo de visión no contestó claro"
    return ok, "" if ok else str(parsed.get("problema") or "no coincide con lo pedido")[:200]


# ── fixing the prompt ──

def _guide() -> str:
    try:
        text = GUIDE.read_text(encoding="utf-8")
    except OSError:
        return ""
    start = text.find("## Cómo escribo un buen prompt")
    return text[start:start + 1800] if start >= 0 else ""


def _ask_text(prompt: str) -> str | None:
    try:
        from core.model_router import quick_chat
        return quick_chat(prompt, task="agent")
    except Exception:
        return None


def revise(request: str, prompt: str, problem: str) -> str:
    """A new English prompt that fixes what came out wrong."""
    answer = _ask_text(
        "Sos ERIS y estás haciendo una imagen en Google Flow (Nano Banana).\n"
        f"Pedido del dueño: «{request}»\nPrompt que usaste: «{prompt}»\n"
        f"Lo que salió mal: «{problem}»\n\n{_guide()}\n\n"
        "Escribí un prompt nuevo, en inglés, que corrija exactamente eso y mantenga todo lo demás. "
        "Respondé solo el prompt, sin comillas ni explicación.")
    text = (answer or "").strip().strip('"«»').strip()
    if text and len(text) < 1500 and not text.lower().startswith(("error", "lo siento", "sorry")):
        return text.split("\n\n")[0].strip()
    return f"{prompt}. Important: {problem}"


# ── one image ──

def _fallback(prompt: str, aspect: str) -> bytes | None:
    try:
        w, h = (int(x) for x in aspect.split(":"))
    except ValueError:
        w, h = 1, 1
    scale = 1024 / max(w, h)
    try:
        from actions.image_generator import _pollinations_generate
        path = _pollinations_generate(prompt, int(w * scale), int(h * scale), None)
        if not path:
            return None
        data = Path(path).read_bytes()
        Path(path).unlink(missing_ok=True)  # only the preview stays on disk
        return data
    except Exception:
        return None


def _save(data: bytes) -> str:
    folder = _out_dir()
    folder.mkdir(parents=True, exist_ok=True)
    stem = time.strftime("eris_%Y-%m-%d_%H-%M-%S")
    path = folder / f"{stem}.{_ext(data)}"
    n = 2
    while path.exists():
        path = folder / f"{stem}_{n}.{_ext(data)}"
        n += 1
    path.write_bytes(data)
    return str(path)


def _preview(data: bytes) -> str:
    """Write the image as THE preview, replacing the previous one: one image on disk at most."""
    global _saved
    folder = _preview_dir()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("flow_preview.*"):
        old.unlink(missing_ok=True)
    path = folder / f"flow_preview.{_ext(data)}"
    path.write_bytes(data)
    _saved = ""
    return str(path)


def save_last() -> str:
    """He liked it: move the preview into Pictures\\ERIS and open the kept copy."""
    global _saved
    if status()["busy"]:
        return "Todavía la estoy haciendo; cuando te la muestre, decime «guardala»."
    previews = sorted(_preview_dir().glob("flow_preview.*"))
    if not previews:
        if _saved:
            return f"Ya la guardé en {_saved}."
        return "No tengo ninguna imagen para guardar: pedime una y, si te gusta, decime «guardala»."
    path = _save(previews[0].read_bytes())
    try:
        previews[0].unlink()
    except OSError:  # a viewer may still hold it; the next image replaces it anyway
        pass
    _saved = path
    _open(path)
    return f"Listo, la guardé en {path}."


def _attempts(produce, request: str, prompt: str, aspect: str) -> dict:
    """Make, look, fix the prompt, try again; the first image that matches wins."""
    chosen, last, doubt, unchecked, attempts = None, None, "", False, 0
    while attempts < MAX_ATTEMPTS:
        attempts += 1
        flow_site._go_on()
        try:
            images = produce(prompt, aspect)
        except FlowError as exc:
            if exc.kind in ("refused", "stopped") or last is None:
                raise
            break  # keep the image she already has (with its doubt)
        if not images:
            break
        problem, unseen, wrong = "", None, None
        for data in images:  # a matching image wins over one she could not check
            ok, why = judge(request, data)
            if ok is True:
                chosen = data
                break
            if ok is None and unseen is None:
                unseen = data
            elif ok is False and wrong is None:
                wrong, problem = data, why
        if chosen is None and unseen is not None:
            chosen, unchecked = unseen, True
        if chosen is not None:
            doubt = ""
            break
        last, doubt = (wrong if wrong is not None else images[-1]), problem
        if attempts < MAX_ATTEMPTS:
            prompt = revise(request, prompt, problem)
            flow_site.stopping.wait(WAIT_BETWEEN)
    return {"image": chosen if chosen is not None else last, "doubt": doubt,
            "unchecked": unchecked, "attempts": attempts}


def _pollinations(prompt: str, aspect: str) -> list:
    data = _fallback(prompt, aspect)
    return [data] if data else []


def make(request: str, prompt: str = "", aspect: str = "1:1") -> dict:
    """Make the image now (blocking). status: done, refused or failed."""
    request = (request or prompt or "").strip()
    prompt = (prompt or request).strip()
    aspect = aspect if aspect in ASPECTS else "1:1"
    got, why, backend = None, "", "flow"
    try:
        with _session() as site:
            got = _attempts(site.generate, request, prompt, aspect)
    except FlowError as exc:
        if exc.kind in ("refused", "stopped"):
            return {"status": exc.kind, "why": exc.message}
        why = exc.message
    except Exception as exc:
        why = f"Flow falló ({type(exc).__name__})"  # never the raw text: it can hold the browser address
    if got is None or got["image"] is None:
        backend = "pollinations"
        try:
            got = _attempts(_pollinations, request, prompt, aspect)
        except FlowError as exc:  # stopped between two tries
            return {"status": "stopped", "why": exc.message}
        if got["image"] is None:
            return {"status": "failed", "why": why or "ningún servicio hizo la imagen",
                    "attempts": got["attempts"]}
    if flow_site.stopping.is_set():
        return {"status": "stopped", "why": "lo paraste"}
    path = _preview(got["image"])  # saved in Pictures only when he says «guardala»
    _open(path)
    return {"status": "done", "path": path, "backend": backend, "attempts": got["attempts"],
            "why": why, "doubt": got["doubt"], "unchecked": got["unchecked"]}


def describe(result: dict) -> str:
    status = result.get("status")
    if status == "refused":
        return f"Google Flow no quiso hacer esa imagen: {result['why']}."
    if status == "failed":
        return f"No pude hacer la imagen: {result['why']}."
    if result.get("backend") == "pollinations":
        text = f"Flow no pudo: {result['why']}. Así que la hice con Pollinations y te la mostré."
    else:
        text = "Listo, hice la imagen en Google Flow y te la mostré."
    if result.get("doubt"):
        text += f" No me terminó de convencer: {result['doubt']}."
    if result.get("unchecked"):
        text += " No pude revisarla con mis ojos."
    return text + " Si te gusta, decime «guardala» y la guardo en Imágenes; si no, la próxima la reemplaza."


def _run(request, prompt, aspect):
    global _last
    try:
        result = make(request, prompt, aspect)
    except Exception as exc:  # never let the thread die silently
        result = {"status": "failed", "why": str(exc)}
    finally:
        flow_site.stopping.clear()
    _last = result
    if result["status"] != "stopped":  # whoever stopped it already said so
        _notify(describe(result))


def start(request: str, prompt: str = "", aspect: str = "1:1") -> dict:
    """Start one job in the background; status started or busy."""
    global _job, _doing
    with _lock:
        if _job is not None and _job.is_alive():
            return {"status": "busy"}
        flow_site.stopping.clear()
        _doing = {"request": (request or prompt or "").strip(), "began": time.time()}
        _job = threading.Thread(target=_run, args=(request, prompt, aspect),
                                daemon=True, name="eris-flow-image")
        _job.start()
    return {"status": "started"}


def status() -> dict:
    job = _job
    busy = job is not None and job.is_alive()
    return {"busy": busy, "last": _last, **(_doing if busy else {})}


def cancel(wait: float = 20.0) -> str:
    """Stop the running image; what Flow already began there is left alone and never shown."""
    job = _job
    if job is None or not job.is_alive():
        return "No estoy haciendo ninguna imagen."
    flow_site.stopping.set()
    job.join(timeout=wait)
    return "Paré la imagen." if not job.is_alive() else "Le pedí a la imagen que pare; todavía está cerrando."


def _reset() -> None:
    """Tests: wait for a running job and forget it."""
    global _job, _last
    job = _job
    if job is not None:
        job.join(timeout=5)
    global _saved
    _job, _last, _saved = None, None, ""
