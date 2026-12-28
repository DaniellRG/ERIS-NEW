"""
core/security/scanner.py — Scanners de secretos y PII para ERIS.

Modelo: OpenJarvis security/scanner.py. Detecta claves API, tokens, secretos
y datos de identificación personal (PII) en texto usando patrones regex.

Incluye:
- SecretScanner: detecta claves API, tokens, passwords
- PIIScanner: detecta direcciones de correo, teléfonos, SSN, tarjetas de crédito, direcciones IP
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import List, Optional

from core.security.types import ScanFinding, ScanResult, ThreatLevel

logger = logging.getLogger(__name__)


class BaseScanner:
    """Clase base para scanners de seguridad."""

    scanner_id: str = ""

    def scan(self, text: str) -> ScanResult:
        raise NotImplementedError

    def redact(self, text: str) -> str:
        raise NotImplementedError


class SecretScanner(BaseScanner):
    """Detecta secretos (claves API, tokens, passwords) en texto."""

    scanner_id = "secrets"

    PATTERNS: List[tuple[str, re.Pattern, ThreatLevel, str]] = [
        (
            "openai_key",
            re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
            ThreatLevel.CRITICAL,
            "Clave API de OpenAI",
        ),
        (
            "anthropic_key",
            re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"),
            ThreatLevel.CRITICAL,
            "Clave API de Anthropic",
        ),
        (
            "elevenlabs_key",
            re.compile(r"\bsk_[A-Za-z0-9]{20,}"),
            ThreatLevel.CRITICAL,
            "Clave API de ElevenLabs",
        ),
        (
            "aws_access_key",
            re.compile(r"AKIA[0-9A-Z]{16}"),
            ThreatLevel.CRITICAL,
            "Clave de acceso AWS",
        ),
        (
            "github_token",
            re.compile(r"(?:ghp|gho|ghs|ghr|github_pat)_[A-Za-z0-9_]{36,}"),
            ThreatLevel.CRITICAL,
            "Token de GitHub",
        ),
        (
            "slack_token",
            re.compile(r"xox[boprs]-[A-Za-z0-9\-]+"),
            ThreatLevel.HIGH,
            "Token de Slack",
        ),
        (
            "bearer_token",
            re.compile(r"Bearer\s+[a-zA-Z0-9_\-.]{20,}"),
            ThreatLevel.HIGH,
            "Token Bearer",
        ),
        (
            "password_assignment",
            re.compile(r"""(?:password|passwd|pwd)\s*[=:]\s*['"]([^'"]{4,})['"]""", re.IGNORECASE),
            ThreatLevel.HIGH,
            "Asignación de contraseña",
        ),
        (
            "db_connection_string",
            re.compile(r"(?:postgres|mysql|mongodb|redis)://[^\s]{10,}"),
            ThreatLevel.HIGH,
            "Cadena de conexión a base de datos",
        ),
        (
            "private_key",
            re.compile(r"-----BEGIN (?:RSA )?PRIVATE KEY-----"),
            ThreatLevel.CRITICAL,
            "Clave privada",
        ),
    ]

    def __init__(self) -> None:
        self._patterns = self.PATTERNS

    def scan(self, text: str) -> ScanResult:
        """Escanea texto en busca de secretos."""
        findings: List[ScanFinding] = []
        for name, regex, threat, description in self._patterns:
            for match in regex.finditer(text):
                findings.append(
                    ScanFinding(
                        pattern_name=name,
                        matched_text=match.group(0),
                        threat_level=threat,
                        start=match.start(),
                        end=match.end(),
                        description=description,
                    )
                )
        return ScanResult(findings=findings)

    def redact(self, text: str) -> str:
        """Redacta secretos en texto."""
        result = text
        for name, regex, _, _ in self._patterns:
            result = regex.sub(f"[REDACTED:{name}]", result)
        return result


class PIIScanner(BaseScanner):
    """Detecta datos de identificación personal (PII) en texto."""

    scanner_id = "pii"

    PATTERNS: List[tuple[str, re.Pattern, ThreatLevel, str]] = [
        (
            "email",
            re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
            ThreatLevel.MEDIUM,
            "Dirección de correo electrónico",
        ),
        (
            "us_ssn",
            re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
            ThreatLevel.CRITICAL,
            "Número de Seguro Social de EE. UU.",
        ),
        (
            "credit_card_visa",
            re.compile(r"\b4\d{3}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
            ThreatLevel.CRITICAL,
            "Tarjeta de crédito Visa",
        ),
        (
            "credit_card_mastercard",
            re.compile(r"\b5[1-5]\d{2}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),
            ThreatLevel.CRITICAL,
            "Tarjeta de crédito Mastercard",
        ),
        (
            "credit_card_amex",
            re.compile(r"\b3[47]\d{2}[\s-]?\d{6}[\s-]?\d{5}\b"),
            ThreatLevel.CRITICAL,
            "Tarjeta de crédito Amex",
        ),
        (
            "us_phone",
            re.compile(r"\b(?:\+1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"),
            ThreatLevel.MEDIUM,
            "Número de teléfono de EE. UU.",
        ),
        (
            "ipv4_address",
            re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b"),
            ThreatLevel.LOW,
            "Dirección IPv4",
        ),
    ]

    def __init__(self) -> None:
        self._patterns = self.PATTERNS

    def scan(self, text: str) -> ScanResult:
        """Escanea texto en busca de PII."""
        findings: List[ScanFinding] = []
        for name, regex, threat, description in self._patterns:
            for match in regex.finditer(text):
                findings.append(
                    ScanFinding(
                        pattern_name=name,
                        matched_text=match.group(0),
                        threat_level=threat,
                        start=match.start(),
                        end=match.end(),
                        description=description,
                    )
                )
        return ScanResult(findings=findings)

    def redact(self, text: str) -> str:
        """Redacta PII en texto."""
        result = text
        for name, regex, _, _ in self._patterns:
            result = regex.sub(f"[REDACTED:{name}]", result)
        return result


__all__ = ["BaseScanner", "SecretScanner", "PIIScanner"]
