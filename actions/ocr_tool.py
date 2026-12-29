"""
actions/ocr_tool.py — reads the text of pictures and of the screen on this PC, without any API.

Windows: its own OCR (core/screen_text.py); ``mark`` lets the owner mark a part of the screen and
copies its text (gui/widgets/text_grab.py). Linux: tesseract (spa + eng) and grim.
"""
from __future__ import annotations

import io
import os
import shutil
import subprocess

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tess(img_path: str, lang: str, psm: int) -> str:
    bin_ = shutil.which("tesseract")
    if not bin_:
        return "Error: tesseract no está instalado (`sudo pacman -S tesseract tesseract-data-spa`)."
    try:
        r = subprocess.run([bin_, img_path, "stdout", "-l", lang, "--psm", str(psm)],
                           capture_output=True, text=True, timeout=90)
        if r.returncode != 0:
            return f"Error tesseract ({r.returncode}): {r.stderr.strip()[:200]}"
        return r.stdout.strip() or "(sin texto detectable)"
    except subprocess.TimeoutExpired:
        return "Error: tesseract tardó demasiado."
    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"


def _lang(parameters) -> str:
    l = (parameters.get("lang") or "auto").lower()
    if l in ("spa", "es", "español", "spanish"):
        return "spa"
    if l == "eng":
        return "eng"
    return "spa+eng"


def _mark() -> str:
    """The text goes to the clipboard, not to the model: he copies for himself."""
    from core import screen_text
    if not screen_text.available():
        return "Error: marcar texto en la pantalla solo anda en Windows."
    try:
        from core import gui_thread
        from gui.widgets import text_grab
        opened = gui_thread.run_on_gui(text_grab.start)
    except Exception as e:
        return f"Error: no pude abrir la marca en la pantalla; hacen falta las ventanas de ERIS ({type(e).__name__})."
    if not opened:
        return "Error: Windows no pudo empezar a leer la pantalla."
    return ("La pantalla ya está lista para marcar: con el mouse se elige la parte y su texto queda copiado en el portapapeles "
            "(Esc para salir). Decíselo en una frase. Todavía no copió nada, y el texto no te llega a vos.")


def _on_windows(action: str, parameters: dict) -> str:
    from core import screen_text
    try:
        if action in ("file", "archivo"):
            path = (parameters.get("path") or parameters.get("file") or "").strip()
            if not path or not os.path.isfile(path):
                return "Falta 'path' (archivo de imagen existente)."
            with open(path, "rb") as f:
                picture = f.read()
        elif action in ("screen", "pantalla", "region", "zona"):
            from core import pc_console
            picture, wide, high = pc_console.screenshot()
            if action in ("region", "zona"):
                picture = _part(picture, wide, high, parameters)
        elif action == "pdf":
            return "Para leer un PDF usá la herramienta study_mode (open)."
        elif action in ("langs", "idiomas"):
            return "Leo con los idiomas que tiene instalados Windows, primero el de esta PC."
        else:
            return "Acciones: mark, file (path), screen, region (x,y,w,h)."
        return screen_text.read(picture) or "(sin texto detectable)"
    except (screen_text.CannotRead, ValueError) as e:
        return f"Error: {e}"
    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"


def _part(picture: bytes, wide: int, high: int, parameters: dict) -> bytes:
    from PIL import Image
    x, y = max(0, int(parameters.get("x") or 0)), max(0, int(parameters.get("y") or 0))
    right = min(wide, x + int(parameters.get("w") or parameters.get("width") or 400))
    bottom = min(high, y + int(parameters.get("h") or parameters.get("height") or 200))
    if right <= x or bottom <= y:
        raise ValueError(f"esa parte queda fuera de la pantalla ({wide}x{high}).")
    kept = io.BytesIO()
    Image.open(io.BytesIO(picture)).crop((x, y, right, bottom)).save(kept, "PNG")
    return kept.getvalue()


def ocr_tool(parameters: dict | None = None, player=None) -> str:
    """OCR offline. Acciones: mark (el dueño marca y se copia, Windows), file (path), screen (captura grim),
    region (x,y,w,h vía grim), pdf (primera página), langs."""
    parameters = parameters or {}
    action = (parameters.get("action") or "screen").lower()
    if action in ("mark", "marcar"):
        return _mark()
    from core import screen_text
    if screen_text.available():
        return _on_windows(action, parameters)
    lang = _lang(parameters)

    if action in ("langs", "idiomas"):
        try:
            r = subprocess.run([shutil.which("tesseract") or "tesseract", "--list-langs"],
                               capture_output=True, text=True)
            return "Idiomas OCR: " + r.stdout.split("\n", 1)[1].replace("\n", " ").strip()
        except Exception as e:
            return f"Error: {e}"

    tmp = "/tmp/eris_ocr.png"

    if action in ("file", "archivo"):
        path = (parameters.get("path") or parameters.get("file") or "").strip()
        if not path or not os.path.exists(path):
            return "Falta 'path' (archivo de imagen existente)."
        psm = int(parameters.get("psm", 3) or 3)
        return _tess(path, lang, psm)

    if action in ("screen", "pantalla"):
        try:
            from actions.screen_vision import _capture_screen_base64
            import base64
            b64 = _capture_screen_base64()
            if not b64 or b64.startswith("Error"):
                return f"Error capturando pantalla: {b64}"
            with open(tmp, "wb") as f:
                f.write(base64.b64decode(b64))
            psm = int(parameters.get("psm", 3) or 3)
            return _tess(tmp, lang, psm)
        except Exception as e:
            return f"Error: {type(e).__name__}: {e}"

    if action in ("region", "region", "zona"):
        try:
            import base64
            x = int(parameters.get("x", 0)); y = int(parameters.get("y", 0))
            w = int(parameters.get("w", parameters.get("width", 400)))
            h = int(parameters.get("h", parameters.get("height", 200)))
            from actions.autonomous_agent import capture_region_b64
            b64 = capture_region_b64(x, y, w, h)
            if not b64 or b64.startswith("Error"):
                return f"Error capturando región: {b64}"
            with open(tmp, "wb") as f:
                f.write(base64.b64decode(b64))
            psm = int(parameters.get("psm", 6) or 6)
            return _tess(tmp, lang, psm)
        except Exception as e:
            return f"Error: {type(e).__name__}: {e}"

    if action in ("pdf",):
        path = (parameters.get("path") or parameters.get("file") or "").strip()
        if not path or not os.path.exists(path):
            return "Falta 'path' del PDF."
        conv = shutil.which("pdftoppm") or shutil.which("mutool")
        if not conv:
            return "Para PDF necesitás poppler: `sudo pacman -S poppler`."
        try:
            if conv.endswith("pdftoppm"):
                subprocess.run(["pdftoppm", "-f", "1", "-l", "1", "-png", "-r", "180",
                                path, "/tmp/eris_pdfpage"], timeout=60, check=True)
                out = "/tmp/eris_pdfpage-1.png"
            else:
                subprocess.run(["mutool", "draw", "-o", tmp, "-r", "180", path, "1"],
                               timeout=60, check=True)
                out = tmp
            return _tess(out, lang, int(parameters.get("psm", 3) or 3))
        except subprocess.CalledProcessError as e:
            return f"Error convirtiendo PDF: {e}"
        except Exception as e:
            return f"Error: {type(e).__name__}: {e}"

    return ("Acciones: file (path), screen, region (x,y,w,h), pdf (path), langs. "
            "Params: lang (auto|spa|eng), psm.")