"""Screen grounding: ask a vision model for the next single UI action.

One Gemini request per step with JSON output. Points use Gemini's native
format, [y, x] normalized 0-1000, and are converted to guest pixels here.
Malformed output raises GroundingError: a click is never guessed.
"""
from __future__ import annotations

import base64
import io
import json
import re

ACTIONS = ("click", "double_click", "right_click", "move", "drag", "scroll", "type", "key", "wait", "done", "fail")
_POINTED = ("click", "double_click", "right_click", "move", "drag", "scroll")
_SCHEMA = (
    '{"thought": "breve razonamiento", "action": "click|double_click|right_click|move|drag|scroll|type|key|wait|done|fail", '
    '"point": [y, x], "point2": [y, x], "text": "...", "keys": "ctrl+s", "scroll": 3, '
    '"expect": "el cambio inmediato que produce solo esta acción, no el objetivo final"}'
)


class GroundingError(RuntimeError):
    """The model did not give a usable answer."""


def _image_part(png: bytes) -> dict:
    return {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png).decode("ascii")}}


def _ask(parts: list) -> tuple[str | None, str | None]:
    """One Gemini vision request asking for JSON. (text, None) or (None, why).

    Same chain and request pattern as actions.video_analyzer._gemini_vision
    (which cannot ask for JSON output): chain "vision", key in the
    x-goog-api-key header, next model on 404/429/500/503."""
    from actions.video_analyzer import _VISION_NEXT_MODEL, _VISION_NO_KEY
    try:
        from memory.config_manager import get_gemini_key
        import requests
    except ImportError as e:
        return None, f"no se pudieron importar los módulos de Gemini ({e})"
    api_key = get_gemini_key()
    if not api_key:
        return None, _VISION_NO_KEY
    try:
        from core.model_config import chain
        models = list(chain("vision")) or ["gemini-flash-latest"]
    except Exception:
        models = ["gemini-flash-latest"]
    payload = {"contents": [{"parts": parts}],
               "generationConfig": {"temperature": 0.1, "maxOutputTokens": 2048,
                                    "responseMimeType": "application/json"}}
    tried = []
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            resp = requests.post(url, json=payload, timeout=120, headers={"x-goog-api-key": api_key})
        except Exception as e:
            return None, f"error llamando a Gemini ({model}): {type(e).__name__}"
        if resp.status_code in _VISION_NEXT_MODEL:
            tried.append(f"{model} HTTP {resp.status_code}")
            continue
        if resp.status_code != 200:
            return None, f"Gemini ({model}) respondió HTTP {resp.status_code}"
        try:
            candidates = resp.json().get("candidates") or []
            texts = [p.get("text", "") for p in (candidates[0].get("content") or {}).get("parts", [])
                     if "text" in p and not p.get("thought")]
        except Exception:
            return None, f"Gemini ({model}) devolvió una respuesta ilegible"
        answer = " ".join(t for t in texts if t).strip()
        return (answer, None) if answer else (None, f"Gemini ({model}) no devolvió texto")
    return None, "ningún modelo de visión respondió: " + ", ".join(tried)


def _ask_json(parts: list) -> dict:
    text, error = _ask(parts)
    if text is None:
        raise GroundingError(error or "el modelo no respondió")
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(cleaned)
    except ValueError as e:
        raise GroundingError(f"el modelo no devolvió JSON válido: {text[:120]!r}") from e
    if not isinstance(data, dict):
        raise GroundingError(f"el modelo no devolvió un objeto JSON: {text[:120]!r}")
    return data


def _to_pixels(point, width: int, height: int) -> tuple[int, int]:
    """[y, x] normalized 0-1000 -> (x, y) pixels."""
    try:
        ny, nx = float(point[0]), float(point[1])
    except (TypeError, ValueError, IndexError, KeyError) as e:
        raise GroundingError(f"punto inválido: {point!r}") from e
    if not (0 <= nx <= 1000 and 0 <= ny <= 1000):
        raise GroundingError(f"punto fuera de pantalla: {point!r}")
    return (min(width - 1, round(nx / 1000 * width)), min(height - 1, round(ny / 1000 * height)))


def _validate(data: dict, width: int, height: int) -> dict:
    action = str(data.get("action") or "").strip().lower()
    if action not in ACTIONS:
        raise GroundingError(f"acción desconocida: {action!r}")
    act = {"action": action, "thought": str(data.get("thought") or ""), "expect": str(data.get("expect") or ""),
           "point": None, "point2": None, "text": "", "keys": "", "scroll": 0}
    if action in _POINTED:
        act["point"] = _to_pixels(data.get("point"), width, height)
    if action == "drag":
        act["point2"] = _to_pixels(data.get("point2"), width, height)
    if action == "type":
        act["text"] = str(data.get("text") or "")
        if not act["text"]:
            raise GroundingError("la acción 'type' no trae texto")
    if action == "key":
        act["keys"] = str(data.get("keys") or "").strip()
        if not act["keys"]:
            raise GroundingError("la acción 'key' no trae teclas")
    if action == "scroll":
        try:
            act["scroll"] = int(data.get("scroll") or 3)
        except (TypeError, ValueError) as e:
            raise GroundingError("scroll inválido") from e
    return act


def next_action(goal: str, screenshot_png: bytes, width: int, height: int, history: list,
                lessons: list | None = None) -> dict:
    """The next single action toward ``goal`` as a dict with pixel points."""
    prompt = [
        "Eres los ojos y las manos de un asistente que usa una computadora como una persona.",
        f"Objetivo: {goal}",
        f"La captura mide {width}x{height}. Elige UNA sola acción para acercarte al objetivo.",
        "Los puntos van como [y, x] normalizados de 0 a 1000 sobre la captura, apuntando al centro exacto del elemento.",
        "Usa done cuando el objetivo ya se cumple en la pantalla, fail si es imposible, wait si la pantalla está cargando.",
        "Si un camino no funcionó, cambiá de estrategia en vez de repetirlo: los programas pueden estar en inglés "
        "(Notepad, Calculator, Settings, File Explorer), usá el ícono anclado o visible si existe, el atajo Win+R "
        "con el nombre del ejecutable (notepad, calc, cmd), o el teclado (Tab, Enter, flechas). En el buscador, "
        "hacé clic en el resultado de tipo Aplicación, nunca en sugerencias web ni en la Store.",
        f"Responde solo JSON con este formato: {_SCHEMA}",
    ]
    if lessons:
        prompt.append("Lecciones previas:\n" + "\n".join(f"- {x}" for x in lessons))
    if history:
        prompt.append("Pasos anteriores (no repitas lo que no funcionó):\n" + "\n".join(str(h) for h in history))
    return _validate(_ask_json([{"text": "\n".join(prompt)}, _image_part(screenshot_png)]), width, height)


def _crop(png: bytes, box: tuple[int, int, int, int], scale: int) -> bytes:
    from PIL import Image
    img = Image.open(io.BytesIO(png)).convert("RGB").crop(box)
    img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def refine_point(goal_hint: str, png: bytes, width: int, height: int, point: tuple[int, int]) -> tuple[int, int]:
    """Second look: zoom on a region around ``point`` and ask for the exact pixel."""
    half = max(80, min(width, height) // 8)
    left, top = max(0, min(point[0] - half, width - 2 * half)), max(0, min(point[1] - half, height - 2 * half))
    right, bottom = min(width, left + 2 * half), min(height, top + 2 * half)
    crop = _crop(png, (left, top, right, bottom), 3)
    cw, ch = right - left, bottom - top
    prompt = (f"Esta es una región ampliada de la pantalla. Busca: {goal_hint}. "
              'Responde solo JSON {"point": [y, x]} con el centro exacto del elemento, '
              "normalizado de 0 a 1000 sobre esta imagen.")
    data = _ask_json([{"text": prompt}, _image_part(crop)])
    px, py = _to_pixels(data.get("point"), cw, ch)
    return left + px, top + py


def verify(expect: str, before_png: bytes, after_png: bytes) -> tuple[bool, str]:
    """Is the expected effect visible in the second picture?"""
    prompt = (f"Primera imagen: antes de la acción. Segunda: después. Efecto esperado: {expect}. "
              "Juzgá solo ese efecto inmediato de la acción, no si el objetivo general ya se cumplió. "
              '¿Se ve ese efecto en la segunda imagen? Responde solo JSON {"ok": true|false, "why": "motivo breve"}.')
    data = _ask_json([{"text": prompt}, _image_part(before_png), _image_part(after_png)])
    if not isinstance(data.get("ok"), bool):
        raise GroundingError("la verificación no trae 'ok' booleano")
    return data["ok"], str(data.get("why") or "")
