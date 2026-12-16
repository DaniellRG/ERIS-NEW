"""OpenAI (GPT) as ERIS's paid brain for agent work.

Only agent work (agent_loop, unattended tasks, delegated steps) uses it, through
``core.agent_architecture._chat``; conversation keeps the free providers.
Set up with ``scripts/openai_setup.py``: it stores ``openai_api_key`` and
``openai_agent_model`` in config/api_keys.json. Without both, nothing changes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

KEYS_PATH = Path(__file__).resolve().parent.parent / "config" / "api_keys.json"
API = "https://api.openai.com/v1"

# Model families that do not chat (audio, images, embeddings, moderation...).
_NOT_CHAT = re.compile(r"realtime|transcribe|tts|audio|image|embedding|whisper|dall-e|"
                       r"moderation|search|davinci|babbage|instruct|codex")
_CHAT = re.compile(r"^(gpt-|chatgpt-|o\d)")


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
