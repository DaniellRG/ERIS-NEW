"""
core/security/types.py — Security data types for ERIS.

Modelo: OpenJarvis security/types.py. Define ThreatLevel, RedactionMode,
ScanFinding, ScanResult, SecurityEvent, SecurityEventType para el sistema
de seguridad de Eris.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class ThreatLevel(str, Enum):
    """Severidad de hallazgos de seguridad."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RedactionMode(str, Enum):
    """Acción de guardrails ante hallazgos."""

    WARN = "warn"
    REDACT = "redact"
    BLOCK = "block"


class SecurityEventType(str, Enum):
    """Categorías de eventos de seguridad."""

    SECRET_DETECTED = "secret_detected"
    PII_DETECTED = "pii_detected"
    SENSITIVE_FILE_BLOCKED = "sensitive_file_blocked"
    TOOL_BLOCKED = "tool_blocked"
    TOOL_EXECUTED = "tool_executed"


@dataclass(slots=True)
class ScanFinding:
    """Hallazgo de seguridad detectado."""

    pattern_name: str
    matched_text: str
    threat_level: ThreatLevel
    start: int
    end: int
    description: str = ""


@dataclass(slots=True)
class ScanResult:
    """Resultado de escanear texto con múltiples scanners."""

    findings: List[ScanFinding] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return len(self.findings) == 0

    @property
    def highest_threat(self) -> Optional[ThreatLevel]:
        if not self.findings:
            return None
        order = [ThreatLevel.LOW, ThreatLevel.MEDIUM, ThreatLevel.HIGH, ThreatLevel.CRITICAL]
        return max(self.findings, key=lambda f: order.index(f.threat_level)).threat_level


@dataclass(slots=True)
class SecurityEvent:
    """Evento de seguridad para auditoría."""

    event_type: SecurityEventType
    timestamp: float
    findings: List[ScanFinding] = field(default_factory=list)
    content_preview: str = ""
    action_taken: str = ""


__all__ = [
    "ThreatLevel",
    "RedactionMode",
    "SecurityEventType",
    "ScanFinding",
    "ScanResult",
    "SecurityEvent",
]
