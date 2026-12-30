"""OpenAI (GPT) as ERIS's paid brain for agent work.

Only agent work (agent_loop, unattended tasks, delegated steps) uses it, through
``core.agent_architecture._chat``; conversation keeps the free providers.
Set up with ``scripts/openai_setup.py``: it stores ``openai_api_key`` and
``openai_agent_model`` in config/api_keys.json. Without both, nothing changes.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

KEYS_PATH = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
API = "https://api.openai.com/v1"

# Model families that do not chat (audio, images, embeddings, moderation...).
_NOT_CHAT = re.compile(r"realtime|transcribe|tts|audio|image|embedding|whisper|dall-e|"
                       r"moderation|search|davinci|babbage|instruct|codex")
_CHAT = re.compile(r"^(gpt-|chatgpt-|o\d)")


# What GPT thinks is counted in its answer too: with the few tokens the free models get,
# it came back empty after thinking (and paid). OpenAI's guide says to leave 25,000.
ANSWER_TOKENS = 25_000

REST = 600.0  # after a cause only the owner can fix; meanwhile the free models do the work
_TROUBLE = {
    "credit": ("La API de GPT no tiene saldo, así que este trabajo lo sigo con Gemini. "
               "Se carga en platform.openai.com, en Billing."),
    "key": "OpenAI rechazó la clave de GPT, así que este trabajo lo sigo con Gemini. Revisala en platform.openai.com.",
}
_rest_until = 0.0
_told = ""
_notifier = None


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


def failed(code: int, detail: str) -> None:
    """Rest and tell the owner once when GPT stopped for a cause only they can fix."""
    global _rest_until, _told
    if code == 401:
        cause = "key"
    elif code in (402, 429) and re.search(r"credit_balance|insufficient_quota|billing", detail):
        cause = "credit"
    else:
        return
    _rest_until = time.monotonic() + REST
    if cause == _told:
        return
    _told = cause
    try:
        if _notifier is not None:
            _notifier(_TROUBLE[cause])
    except Exception as exc:
        print(f"[ERIS] GPT notice failed: {exc}")


def worked() -> None:
    global _rest_until, _told
    _rest_until, _told = 0.0, ""


def resting() -> bool:
    return time.monotonic() < _rest_until


class OpenAIError(Exception):
    pass


def is_chat_model(model_id: str) -> bool:
    model_id = str(model_id or "").lower()
    return bool(_CHAT.match(model_id)) and not _NOT_CHAT.search(model_id)


def list_chat_models(key: str, get=None) -> list[str]:
    """Check the key against /models and return the chat models it can use."""
    if get is None:
        import requests
        get = requests.get
    try:
        r = get(f"{API}/models", headers={"Authorization": f"Bearer {key}"}, timeout=20)
    except Exception as e:
        raise OpenAIError(f"no pude hablar con OpenAI ({type(e).__name__})") from None
    if r.status_code != 200:
        raise OpenAIError(f"OpenAI rechazó la clave ({r.status_code})")
    ids = [str(m.get("id", "")) for m in (r.json() or {}).get("data", [])]
    return sorted(i for i in ids if is_chat_model(i))


def save(key: str, model: str, path: Path | None = None) -> None:
    """Store key and model, keeping every other key (UTF-8 without BOM, atomic)."""
    path = path or KEYS_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("api_keys.json is not an object")
    except FileNotFoundError:
        data = {}
    data["openai_api_key"] = key
    data["openai_agent_model"] = model
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)  # never leave a copy of the keys behind
