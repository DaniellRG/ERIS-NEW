"""
core/security/taint.py — Taint tracking (control de flujo de información) para ERIS.

Modelo: OpenJarvis security/taint.py. Previene fugas de datos a través de
cadenas de herramientas etiquetando datos con niveles de sensibilidad
(PII, SECRET, USER_PRIVATE, EXTERNAL) y verificando que no se envíen a
herramientas destino que no deban recibirlos.

Uso típico:
    from core.security.taint import TaintSet, TaintLabel, auto_detect_taint, check_taint, propagate_taint

    taint = auto_detect_taint("Mi email es juan@email.com")
    # taint → {PII}
    violation = check_taint("web_search", taint)
    # violation → "Data with labels [pii] cannot be sent to 'web_search'."
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, Optional, Set


class TaintLabel(str, Enum):
    """Etiquetas de sensibilidad para datos tainted."""

    PII = "pii"
    SECRET = "secret"
    USER_PRIVATE = "user_private"
    EXTERNAL = "external"


@dataclass(frozen=True)
class TaintSet:
    """Conjunto inmutable de etiquetas de taint adjuntas a datos."""

    labels: FrozenSet[TaintLabel] = field(default_factory=frozenset)

    def union(self, other: "TaintSet") -> "TaintSet":
        """Fusiona dos conjuntos de taint."""
        return TaintSet(labels=self.labels | other.labels)

    def has(self, label: TaintLabel) -> bool:
        """Devuelve True si una etiqueta específica está presente."""
        return label in self.labels

    def __bool__(self) -> bool:
        return bool(self.labels)

    @classmethod
    def from_labels(cls, *labels: TaintLabel) -> "TaintSet":
        """Crea a partir de una o más etiquetas."""
        return cls(labels=frozenset(labels))


# Sink policy: qué etiquetas de taint están prohibidas para cada herramienta.
# Si una herramienta aparece aquí, los datos con cualquiera de las etiquetas
# listadas NO deben pasarse a esa herramienta.
SINK_POLICY: Dict[str, Set[TaintLabel]] = {
    "web_search": {TaintLabel.PII, TaintLabel.SECRET},
    # http_request es el principal sumidero de exfiltración saliente:
    # los datos tainted nunca deben enviarse vía POST o GET a una URL arbitraria.
    "http_request": {TaintLabel.PII, TaintLabel.SECRET},
    "channel_send": {TaintLabel.SECRET},
    "channel_tools": {TaintLabel.SECRET},
    "code_interpreter": {TaintLabel.SECRET},
    # Los archivos escritos pueden usarse para exfiltración posterior; bloquear secretos.
    "file_write": {TaintLabel.SECRET},
    "file_editor": {TaintLabel.SECRET},
    "delete": {TaintLabel.SECRET},
    "shell_session": {TaintLabel.SECRET, TaintLabel.PII},
    "terminal_agent": {TaintLabel.SECRET, TaintLabel.PII},
    "pc_control": {TaintLabel.SECRET, TaintLabel.PII},
    "process_manager": {TaintLabel.SECRET, TaintLabel.PII},
    "git_control": {TaintLabel.SECRET},
    "shutdown_eris": {TaintLabel.SECRET},
}


# Patrones para auto-detectar taint en texto
_PII_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # SSN (EE. UU.)
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"),  # email
    re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),  # tarjeta de crédito
    re.compile(
        r"\b\+?1?\s*\(?[2-9]\d{2}\)?\s*[-.\s]?\d{3}\s*[-.\s]?\d{4}\b"
    ),  # teléfono
    re.compile(r"\b\d{7,8}[-]?\d\b"),  # DNI argentino simplificado
]

_SECRET_PATTERNS = [
    re.compile(r"(?:sk|pk|api)[_-][a-zA-Z0-9]{20,}"),  # claves API
    re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9_]{36,}"),  # tokens GitHub
    re.compile(r"-----BEGIN (?:RSA |EC |DSA )?PRIVATE KEY-----"),  # claves privadas
    re.compile(
        r"(?:bearer|token|password|secret|key)\s*[=:]\s*\S{8,}",
        re.IGNORECASE,
    ),  # secretos genéricos
]


def check_taint(tool_name: str, taint: TaintSet) -> Optional[str]:
    """
    Verifica si *taint* viola la política de sink para *tool_name*.

    Devuelve una descripción de la violación o None si está limpio.
    """
    forbidden = SINK_POLICY.get(tool_name)
    if forbidden is None:
        return None
    violations = taint.labels & forbidden
    if violations:
        labels_str = ", ".join(v.value for v in sorted(violations, key=lambda x: x.value))
        return f"Datos con etiquetas [{labels_str}] no pueden enviarse a '{tool_name}'."
    return None


def declassify(taint: TaintSet, remove: TaintLabel, reason: str) -> TaintSet:
    """
    Elimina una etiqueta de taint con una razón explícita (para auditoría).

    La *reason* no se almacena en el TaintSet pero debe registrarse
    externamente para responsabilidad.
    """
    return TaintSet(labels=taint.labels - {remove})


def auto_detect_taint(text: str) -> TaintSet:
    """
    Auto-detecta etiquetas de taint en contenido de texto.

    Usa patrones regex para detectar PII y secretos en la salida de herramientas.
    """
    labels: set[TaintLabel] = set()

    for pattern in _PII_PATTERNS:
        if pattern.search(text):
            labels.add(TaintLabel.PII)
            break

    for pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            labels.add(TaintLabel.SECRET)
            break

    return TaintSet(labels=frozenset(labels))


def propagate_taint(input_taint: TaintSet, output_text: str) -> TaintSet:
    """
    Propaga taint: unión del taint de entrada con el taint auto-detectado en la salida.
    """
    output_taint = auto_detect_taint(output_text)
    return input_taint.union(output_taint)


__all__ = [
    "TaintLabel",
    "TaintSet",
    "SINK_POLICY",
    "check_taint",
    "declassify",
    "auto_detect_taint",
    "propagate_taint",
]
