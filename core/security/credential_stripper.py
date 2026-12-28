"""
core/security/credential_stripper.py — Redactor de credenciales para ERIS.

Modelo: OpenJarvis security/credential_stripper.py. Redacta credenciales
(expónidas como claves API, tokens, etc.) de texto usando patrones regex.

Uso típico:
    from core.security.credential_stripper import CredentialStripper
    stripper = CredentialStripper()
    safe_text = stripper.strip("Mi clave es sk-abc123def456ghi")
"""

from __future__ import annotations

import re
from typing import List, Tuple


_CREDENTIAL_PATTERNS: List[tuple[str, re.Pattern, str]] = [
    (
        "openai_key",
        re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
        "Clave API de OpenAI",
    ),
    (
        "anthropic_key",
        re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
        "Clave API de Anthropic",
    ),
    (
        "elevenlabs_key",
        re.compile(r"\bsk_[A-Za-z0-9]{20,}"),
        "Clave API de ElevenLabs",
    ),
    (
        "aws_access_key",
        re.compile(r"AKIA[0-9A-Z]{16}"),
        "Clave de acceso AWS",
    ),
    (
        "github_token",
        re.compile(r"(?:ghp|gho|ghs|ghr|github_pat)_[A-Za-z0-9_]{36,}"),
        "Token de GitHub",
    ),
    (
        "slack_token",
        re.compile(r"xox[boprs]-[A-Za-z0-9\-]+"),
        "Token de Slack",
    ),
    (
        "bearer_token",
        re.compile(r"Bearer\s+[a-zA-Z0-9_\-.]{20,}"),
        "Token Bearer",
    ),
    (
        "password_assignment",
        re.compile(r"""(?:password|passwd|pwd)\s*[=:]\s*['"]([^'"]{4,})['"]""", re.IGNORECASE),
        "Asignación de contraseña",
    ),
    (
        "db_connection_string",
        re.compile(r"(?:postgres|mysql|mongodb|redis)://[^\s]{10,}"),
        "Cadena de conexión a base de datos",
    ),
    (
        "private_key",
        re.compile(r"-----BEGIN (?:RSA )?PRIVATE KEY-----"),
        "Clave privada",
    ),
]


class CredentialStripper:
    """Redacta credenciales de texto usando patrones regex compilados."""

    def __init__(self) -> None:
        self._patterns = _CREDENTIAL_PATTERNS

    def strip(self, text: str) -> str:
        """Redacta todas las credenciales encontradas en texto."""
        result = text
        for label, pattern, _description in self._patterns:
            result = pattern.sub(f"[REDACTED:{label}]", result)
        return result

    def find(self, text: str) -> List[tuple[str, str, str]]:
        """Encuentra todas las credenciales en texto."""
        results: List[tuple[str, str, str]] = []
        for label, pattern, description in self._patterns:
            for match in pattern.finditer(text):
                results.append((label, match.group(0), description))
        return results

    def add_pattern(self, name: str, pattern: str, description: str) -> None:
        """Agrega un nuevo patrón de credencial."""
        compiled = re.compile(pattern)
        self._patterns.append((name, compiled, description))


__all__ = ["CredentialStripper"]
