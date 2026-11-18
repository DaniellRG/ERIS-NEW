"""
core/credentials.py — Gestión de credenciales por herramienta para ERIS.

Modelo: OpenJarvis core/credentials.py. Almacena credenciales en
``credentials.toml`` (permisos 0o600), valida qué claves requiere cada
herramienta, distingue claves opcionales de requeridas, respalda archivos
corruptos, inyecta en os.environ y permite lectura sin modificar el entorno.

Uso típico:
    from core.credentials import save_credential, get_tool_credential, get_required_credentials

    save_credential("web_search", "TAVILY_API_KEY", "tvly-...")
    key = get_tool_credential("web_search", "TAVILY_API_KEY")
    required = get_required_credentials("web_search")  # claves obligatorias
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_DEFAULT_FILENAME = "credentials.toml"


def _default_path() -> Path:
    """Resuelve la ruta del archivo de credenciales bajo el directorio de config de Eris."""
    base = Path(__file__).resolve().parent.parent
    config_dir = base / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    return config_dir / _DEFAULT_FILENAME


# ── Declaración de credenciales por herramienta ────────────────────────────

TOOL_CREDENTIALS: dict[str, list[str]] = {
    "web_search": [
        "TAVILY_API_KEY",
        "YOUDOTCOM_API_KEY",
        "SERPLY_API_KEY",
        "FIRECRAWL_API_KEY",
    ],
    "get_weather": ["OPENWEATHERMAP_API_KEY"],
    "fx_macro_data": ["FXMACRODATA_API_KEY"],
    "image_generate": ["OPENAI_API_KEY"],
    "email": ["EMAIL_USERNAME", "EMAIL_PASSWORD"],
    "whatsapp": ["WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"],
    "signal": ["SIGNAL_CLI_PATH"],
    "google_chat": ["GOOGLE_CHAT_WEBHOOK_URL"],
    "teams": ["TEAMS_WEBHOOK_URL"],
    "reddit": [
        "REDDIT_CLIENT_ID",
        "REDDIT_CLIENT_SECRET",
        "REDDIT_USERNAME",
        "REDDIT_PASSWORD",
    ],
    "mastodon": ["MASTODON_ACCESS_TOKEN", "MASTODON_API_BASE_URL"],
    "twitch": ["TWITCH_TOKEN", "TWITCH_CHANNEL"],
    "matrix": ["MATRIX_HOMESERVER", "MATRIX_ACCESS_TOKEN"],
    "mattermost": ["MATTERMOST_URL", "MATTERMOST_TOKEN"],
    "zulip": ["ZULIP_EMAIL", "ZULIP_API_KEY", "ZULIP_SITE"],
    "rocketchat": ["ROCKETCHAT_URL", "ROCKETCHAT_USER_ID", "ROCKETCHAT_AUTH_TOKEN"],
    "xmpp": ["XMPP_JID", "XMPP_PASSWORD"],
    "feishu": ["FEISHU_APP_ID", "FEISHU_APP_SECRET"],
    "nostr": ["NOSTR_PRIVATE_KEY"],
    # Eris internos
    "ollama": ["OLLAMA_BASE_URL"],
    "gemini": ["GEMINI_API_KEY"],
    "edge_tts": ["EDGE_TTS_REGION"],
    "voicebox": ["VOICEBOX_URL"],
    "kokoro": ["KOKORO_MODEL_PATH"],
}

# Claves que desbloquean o mejoran una herramienta pero no son prerrequisito.
# Toda clave en TOOL_CREDENTIALS se trata como requerida por defecto.
OPTIONAL_TOOL_CREDENTIALS: dict[str, frozenset[str]] = {
    "web_search": frozenset(
        {
            "TAVILY_API_KEY",
            "YOUDOTCOM_API_KEY",
            "SERPLY_API_KEY",
            "FIRECRAWL_API_KEY",
        }
    ),
    "fx_macro_data": frozenset({"FXMACRODATA_API_KEY"}),
}


def is_credential_optional(tool_name: str, key: str) -> bool:
    """Devuelve True si *key* es una mejora para *tool_name*, no un requisito."""
    return key in OPTIONAL_TOOL_CREDENTIALS.get(tool_name, frozenset())


def get_required_credentials(tool_name: str) -> list[str]:
    """Devuelve solo las claves que *tool_name* no puede ejecutar sin ellas."""
    optional = OPTIONAL_TOOL_CREDENTIALS.get(tool_name, frozenset())
    return [k for k in TOOL_CREDENTIALS.get(tool_name, []) if k not in optional]


# ── Lectura / escritura del archivo ────────────────────────────────────────

_LOCK = threading.RLock()


def _escape_toml_string(value: str) -> str:
    """Escapa un valor string para literales TOML básicos."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _serialize_toml(creds: dict[str, dict[str, str]]) -> str:
    """Serializa un diccionario de credenciales a formato TOML simple."""
    lines: list[str] = []
    for tool, kvs in sorted(creds.items()):
        lines.append(f"[{tool}]")
        for key, value in sorted(kvs.items()):
            lines.append(f'{key} = "{_escape_toml_string(value)}"')
        lines.append("")
    return "\n".join(lines)


def _parse_toml_simple(text: str) -> dict[str, dict[str, str]]:
    """Parser TOML minimalista para el formato generado por _serialize_toml."""
    result: dict[str, dict[str, str]] = {}
    current_section: Optional[str] = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current_section = line[1:-1].strip()
            result.setdefault(current_section, {})
            continue
        if "=" in line and current_section is not None:
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            result[current_section][key] = value
    return result


def load_credentials(path: Optional[Path] = None) -> dict[str, dict[str, str]]:
    """Carga credenciales, preservando entrada malformada como backup recuperable."""
    p = Path(path) if path else _default_path()
    with _LOCK:
        if not p.exists():
            return {}
        try:
            text = p.read_text(encoding="utf-8")
            return _parse_toml_simple(text)
        except Exception:
            backup = p.with_name(f"{p.name}.corrupt-{time.time_ns()}")
            try:
                os.replace(p, backup)
                os.chmod(backup, 0o600)
            except OSError:
                logger.exception("No se pudo preservar el archivo de credenciales corrupto %s", p)
                raise
            logger.warning("Archivo de credenciales malformado movido a %s; iniciando con almacén vacío", backup)
            return {}


def _write_credentials(creds: dict[str, dict[str, str]], path: Path) -> None:
    document = _serialize_toml(creds)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(document, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        logger.warning("No se pudieron establecer permisos 0o600 en %s", path)


def _validate_credential_key(tool_name: str, key: str) -> None:
    allowed = TOOL_CREDENTIALS.get(tool_name, [])
    if key not in allowed:
        raise ValueError(f"Clave de credencial desconocida '{key}' para la herramienta '{tool_name}'")


def save_credential(
    tool_name: str,
    key: str,
    value: str,
    *,
    path: Optional[Path] = None,
) -> None:
    """Guarda una sola clave de credencial, valida, escribe el archivo y establece os.environ."""
    _validate_credential_key(tool_name, key)
    stripped = value.strip()
    if not stripped:
        raise ValueError("El valor de la credencial no debe estar vacío")

    p = Path(path) if path else _default_path()
    with _LOCK:
        creds = load_credentials(path=p)
        if tool_name not in creds:
            creds[tool_name] = {}
        creds[tool_name][key] = stripped
        _write_credentials(creds, p)

    os.environ[key] = stripped


def delete_credential(
    tool_name: str,
    key: str,
    *,
    path: Optional[Path] = None,
) -> None:
    """Elimina una credencial persistida y la quita del entorno del proceso."""
    _validate_credential_key(tool_name, key)
    p = Path(path) if path else _default_path()
    with _LOCK:
        creds = load_credentials(path=p)
        tool_creds = creds.get(tool_name)
        if tool_creds is not None:
            tool_creds.pop(key, None)
            if not tool_creds:
                creds.pop(tool_name, None)
            _write_credentials(creds, p)

    os.environ.pop(key, None)


def get_credential_status(tool_name: str) -> dict[str, bool]:
    """Devuelve {KEY: bool} para cada clave declarada indicando si está definida en el entorno."""
    keys = TOOL_CREDENTIALS.get(tool_name, [])
    return {k: bool(os.environ.get(k)) for k in keys}


def inject_credentials(path: Optional[Path] = None) -> None:
    """Carga credentials.toml e inyecta en os.environ. Llamar al arranque del servidor."""
    creds = load_credentials(path=path)
    for _tool, kvs in creds.items():
        for k, v in kvs.items():
            if k not in os.environ:
                os.environ[k] = v


def get_tool_credential(
    tool_name: str,
    key: str,
    *,
    path: Optional[Path] = None,
) -> Optional[str]:
    """Lee una sola credencial sin contaminar os.environ.

    Recurre a os.environ si la clave no está en credentials.toml, para
    compatibilidad con flujos de variables de entorno (Docker).
    """
    creds = load_credentials(path=path)
    tool_creds = creds.get(tool_name, {})
    value = tool_creds.get(key)
    if value is not None:
        return value
    return os.environ.get(key) or None


__all__ = [
    "TOOL_CREDENTIALS",
    "OPTIONAL_TOOL_CREDENTIALS",
    "is_credential_optional",
    "get_required_credentials",
    "load_credentials",
    "save_credential",
    "delete_credential",
    "get_credential_status",
    "inject_credentials",
    "get_tool_credential",
]
