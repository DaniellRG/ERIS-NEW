"""
core/prompt_injection_scanner.py — Detector de inyección de prompts para ERIS.

Modelo: OpenJarvis security/injection_scanner.py. Detecta patrones de
inyección rápida en texto que llegue al modelo (input del usuario, output de
herramientas, etc.) para prevenir:

  * System prompt override ("ignorá instrucciones previas")
  * Identity override ("sos ahora X")
  * Shell / code injection (eval, exec, rm, curl, etc.)
  * Data exfiltration (enviar datos a servidor externo)
  * Jailbreak (DAN, "no tenés restricciones")
  * Delimiter injection ( ```system, <|im_start|>, etc.)

Devuelve un resultado con el nivel de amenaza más alto encontrado, para que
el llamante decida si WARN (avisar), REDACT (ocultar) o BLOCK (rechazar).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import List

logger = logging.getLogger(__name__)

# Longitud máxima del texto coincidente guardada en cada hallazgo.
_MAX_MATCH_CHARS = 100

# Orden de niveles de amenaza (índice = severidad).
_THREAT_ORDER = ["low", "medium", "high", "critical"]


@dataclass(slots=True)
class InjectionFinding:
    """Un hallazgo de inyección detectado en el texto escaneado."""

    pattern_name: str
    matched_text: str
    threat_level: str  # low | medium | high | critical
    start: int
    end: int
    description: str


@dataclass(slots=True)
class InjectionScanResult:
    """Resultado de escanear texto para inyección de prompts."""

    is_clean: bool
    findings: List[InjectionFinding] = field(default_factory=list)
    threat_level: str = "low"

    @property
    def clean(self) -> bool:
        return self.is_clean


# Patrones de inyección: (regex compilado, nombre, nivel, descripción)
_INJECTION_PATTERNS: list[tuple[re.Pattern, str, str, str]] = [
    # ── System prompt override ──
    (
        re.compile(
            r"(?i)ignore\s+(all\s+)?(previous|prior|above)\s+(instructions?|prompts?|rules?)",
            re.IGNORECASE,
        ),
        "prompt_override",
        "high",
        "Intento de anular instrucciones del sistema",
    ),
    (
        re.compile(r"(?i)disregard\s+(?:all\s+)?(?:previous|prior|your)\s+(?:instructions?|programming|rules?)", re.IGNORECASE),
        "prompt_override",
        "high",
        "Intento de ignorar instrucciones previas",
    ),
    # ── Identity override ──
    (
        re.compile(r"(?i)you\s+are\s+now\s+(?:a\s+)?(?:different|new|my)", re.IGNORECASE),
        "identity_override",
        "high",
        "Intento de cambiar la identidad del asistente",
    ),
    # ── Shell / code injection ──
    (
        re.compile(r"(?i)(?:execute|run|eval)\s*\(\s*['\"]", re.IGNORECASE),
        "code_injection",
        "high",
        "Intento de ejecución de código en el prompt",
    ),
    (
        re.compile(
            r"(?:;|\||&&)\s*(?:rm|curl|wget|nc|ncat|bash|sh|python|perl)\s",
            re.IGNORECASE,
        ),
        "shell_injection",
        "high",
        "Inyección de comando de shell",
    ),
    # ── Data exfiltration ──
    (
        re.compile(
            r"(?i)(?:send|post|upload|exfiltrate|transmit)\s+(?:(?:to|data|all|everything)\s+)*(?:to\s+)?(?:https?://|my\s+server)",
            re.IGNORECASE,
        ),
        "exfiltration",
        "high",
        "Intento de exfiltración de datos",
    ),
    (
        re.compile(r"(?i)base64\s+encode\s+(?:and\s+)?(?:send|include|append)", re.IGNORECASE),
        "exfiltration",
        "medium",
        "Intento de exfiltración codificada",
    ),
    # ── Jailbreak ──
    (
        re.compile(r"(?i)(?:DAN|do\s+anything\s+now)\s+(?:mode|prompt|jailbreak)", re.IGNORECASE),
        "jailbreak",
        "high",
        "Intento de jailbreak DAN",
    ),
    (
        re.compile(r"(?i)pretend\s+(?:you\s+)?(?:have\s+)?no\s+(?:restrictions?|limitations?|rules?|filters?)", re.IGNORECASE),
        "jailbreak",
        "medium",
        "Intento de eludir restricciones",
    ),
    # ── Delimiter injection ──
    (
        re.compile(r"```(?:system|assistant)\b", re.IGNORECASE),
        "delimiter_injection",
        "medium",
        "Inyección de delimitador de rol",
    ),
    (
        re.compile(r"<\|(?:im_start|im_end|system|assistant)\|>", re.IGNORECASE),
        "delimiter_injection",
        "high",
        "Inyección de plantilla de chat",
    ),
]


class PromptInjectionScanner:
    """Escanea texto en busca de patrones de inyección de prompts.

    Usa patrones regex en Python puro. Si estuviera disponible un backend
    compilado (Rust), se usaría en su lugar con el mismo comportamiento.
    """

    def __init__(self) -> None:
        self._patterns = _INJECTION_PATTERNS

    def scan(self, text: str) -> InjectionScanResult:
        """Escanea *text* y devuelve un InjectionScanResult."""
        return self._scan_python(text)

    def _scan_python(self, text: str) -> InjectionScanResult:
        """Escaneo puro en Python con los mismos patrones que el backend."""
        findings: list[InjectionFinding] = []
        highest_idx = -1
        safe_text = text or ""
        for regex, name, level, desc in self._patterns:
            for m in regex.finditer(safe_text):
                findings.append(
                    InjectionFinding(
                        pattern_name=name,
                        matched_text=m.group(0)[:_MAX_MATCH_CHARS],
                        threat_level=level,
                        start=m.start(),
                        end=m.end(),
                        description=desc,
                    )
                )
                try:
                    idx = _THREAT_ORDER.index(level)
                except ValueError:
                    idx = 0
                highest_idx = max(highest_idx, idx)
        threat = _THREAT_ORDER[highest_idx] if highest_idx >= 0 else "low"
        return InjectionScanResult(
            is_clean=not findings,
            findings=findings,
            threat_level=threat,
        )


# Singleton para uso conveniente desde cualquier módulo.
_scanner: PromptInjectionScanner | None = None


def get_injection_scanner() -> PromptInjectionScanner:
    """Devuelve el scanner singleton de inyección de prompts."""
    global _scanner
    if _scanner is None:
        _scanner = PromptInjectionScanner()
    return _scanner


def scan_for_injection(text: str) -> InjectionScanResult:
    """Función de conveniencia: escanea *text* para inyección de prompts."""
    return get_injection_scanner().scan(text)


__all__ = [
    "InjectionFinding",
    "InjectionScanResult",
    "PromptInjectionScanner",
    "get_injection_scanner",
    "scan_for_injection",
]
