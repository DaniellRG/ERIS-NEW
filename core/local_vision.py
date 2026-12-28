"""Local vision fallback: a Qwen3-VL model served by Ollama on this PC.

Used only after every Gemini vision model failed (429 quota, 404, 5xx, no
key): photos in Telegram and Discord, video watch, and the click-finding and
checks of computer_use. It takes the same ``parts`` list as a Gemini request
(``{"text": ...}`` and ``{"inline_data": {"mime_type", "data"}}``) and answers
``(text, None)`` or ``(None, why)``, so callers keep one shape.

Config (``config/api_keys.json``, all optional): ``local_vision_enabled``
(default true), ``local_vision_model`` (default ``qwen3-vl:4b-instruct``: the plain 4b tag thinks for minutes before a click),
``local_vision_num_ctx`` (default 16384).
"""
from __future__ import annotations

import base64
import io
import re

DEFAULT_MODEL = "qwen3-vl:4b-instruct"
DEFAULT_NUM_CTX = 16384
BASE_URL = "http://127.0.0.1:11434"
TIMEOUT = 240
# Long side of every image sent to the model: bounds the image tokens, and a
# point normalized 0-1000 is the same on the smaller picture.
MAX_SIDE = 1280
# Free the GPU soon after: the cloned voice and games need it more.
KEEP_ALIVE = "2m"

_THINK = re.compile(r"<think>.*?</think>", re.S)


def _config() -> dict:
    try:
        from memory.config_manager import load_api_keys
        cfg = load_api_keys() or {}
    except Exception:
        cfg = {}
    try:
        num_ctx = int(cfg.get("local_vision_num_ctx") or DEFAULT_NUM_CTX)
    except (TypeError, ValueError):
        num_ctx = DEFAULT_NUM_CTX
    return {"enabled": cfg.get("local_vision_enabled", True) is not False,
            "model": str(cfg.get("local_vision_model") or DEFAULT_MODEL),
            "num_ctx": num_ctx}


def _server_ready() -> bool:
    """Ollama answers, starting it (hidden) when it is installed but stopped."""
    try:
        from core.ollama_autostart import ensure_ollama_running
        return ensure_ollama_running(wait_secs=10.0)
    except Exception:
        return False


def _shrink(b64: str) -> str:
    """The image as base64 PNG/JPEG with its long side at most MAX_SIDE."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(base64.b64decode(b64)))
        if max(img.size) <= MAX_SIDE:
            return b64
        img = img.convert("RGB")
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode("ascii")
    except Exception:
        return b64  # the model may still read it


def _messages(parts: list) -> list[dict]:
    """Gemini parts -> Ollama user messages, keeping text and images in order.

    Ollama attaches a message's images after its text, so each image closes a
    message with the text written before it."""
    messages, texts = [], []
    for part in parts or []:
        if not isinstance(part, dict):
            continue
        if part.get("text"):
            texts.append(str(part["text"]))
            continue
        data = (part.get("inline_data") or {}).get("data")
        if data:
            messages.append({"role": "user", "content": "\n".join(texts), "images": [_shrink(data)]})
            texts = []
    if texts:
        messages.append({"role": "user", "content": "\n".join(texts)})
    return messages


def without_thoughts(text) -> str:
    return _THINK.sub("", str(text or "")).strip()


def ask(parts: list, json_mode: bool = False, temperature: float = 0.1) -> tuple[str | None, str | None]:
    """Ask the local vision model. (answer, None) or (None, why)."""
    cfg = _config()
    if not cfg["enabled"]:
        return None, "visión local apagada (local_vision_enabled)"
    messages = _messages(parts)
    if not messages:
        return None, "visión local: no hay nada que mirar"
    if not _server_ready():
        return None, "visión local: Ollama no está instalado o no arrancó"
    message, why = chat(messages, json_mode=json_mode, temperature=temperature)
    if message is None:
        return None, why
    answer = without_thoughts(message.get("content"))
    return (answer, None) if answer else (None, f"visión local: {cfg['model']} no devolvió texto")


def chat(messages: list[dict], tools: list[dict] | None = None, json_mode: bool = False,
         temperature: float = 0.1, num_ctx: int | None = None) -> tuple[dict | None, str | None]:
    """One request to the model once Ollama is up: (its message, None) or (None, why)."""
    cfg = _config()
    try:
        import requests
    except ImportError as e:
        return None, f"visión local: falta requests ({e})"
    payload = {"model": cfg["model"], "messages": messages, "stream": False,
               "keep_alive": KEEP_ALIVE,
               "options": {"temperature": temperature, "num_ctx": num_ctx or cfg["num_ctx"]}}
    if tools:
        payload["tools"] = tools
    if json_mode:
        payload["format"] = "json"
    try:
        resp = requests.post(f"{BASE_URL}/api/chat", json=payload, timeout=TIMEOUT)
    except Exception as e:
        return None, f"visión local: error llamando a Ollama ({type(e).__name__})"
    if resp.status_code == 404:
        return None, f"visión local: el modelo {cfg['model']} no está descargado (ollama pull {cfg['model']})"
    if resp.status_code != 200:
        return None, f"visión local: Ollama respondió HTTP {resp.status_code}"
    try:
        return resp.json().get("message") or {}, None
    except Exception:
        return None, "visión local: respuesta ilegible de Ollama"


def with_fallback(remote, parts: list, json_mode: bool = False) -> tuple[str | None, str | None]:
    """Run ``remote(parts)``; when it fails, ask the local model.

    The answer comes from whichever worked; when both fail, both reasons."""
    text, why = remote(parts)
    if text is not None:
        return text, None
    local, local_why = ask(parts, json_mode=json_mode)
    if local is not None:
        return local, None
    return None, f"{why}; {local_why}"
