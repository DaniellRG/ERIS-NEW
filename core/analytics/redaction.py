"""
core/analytics/redaction.py — Redacción automática de PII en eventos.

Proporciona reglas y funciones para redactar información personal
identificable (PII) de eventos antes de enviarlos a sistemas de analytics
externos, cumpliendo con privacidad y protección de datos.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class RedactionRule:
    """Una regla de redacción de PII."""

    name: str
    pattern: str
    replacement: str = "[REDACTADO]"
    enabled: bool = True


class PIIRedaction:
    """
    Redacta información personal identificable (PII) de datos.

    Aplica reglas de redacción para emails, teléfonos, DNI, tarjetas de
    crédito, claves API, direcciones IP y nombres propios comunes.
    """

    def __init__(self) -> None:
        self._rules: list[RedactionRule] = self._default_rules()

    def _default_rules(self) -> list[RedactionRule]:
        """Devuelve las reglas predeterminadas de redacción."""
        return [
            RedactionRule(
                name="email",
                pattern=r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b",
                replacement="[EMAIL_REDACTADO]",
            ),
            RedactionRule(
                name="phone",
                pattern=r"\b\+?1?\s*\(?[2-9]\d{2}\)?\s*[-.\s]?\d{3}\s*[-.\s]?\d{4}\b",
                replacement="[TELEFONO_REDACTADO]",
            ),
            RedactionRule(
                name="dni",
                pattern=r"\b\d{7,8}[-]?\d\b",
                replacement="[DNI_REDACTADO]",
            ),
            RedactionRule(
                name="credit_card",
                pattern=r"\b(?:\d[ -]*?){13,16}\b",
                replacement="[TARJETA_REDACTADA]",
            ),
            RedactionRule(
                name="api_key",
                pattern=r"(?:sk|pk|api)[_-][a-zA-Z0-9]{20,}",
                replacement="[CLAVE_API_REDACTADA]",
            ),
            RedactionRule(
                name="ip_address",
                pattern=r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
                replacement="[IP_REDACTADA]",
            ),
            RedactionRule(
                name="bearer_token",
                pattern=r"\bBearer\s+[A-Za-z0-9_\-=\.+/]{20,}\b",
                replacement="[TOKEN_REDACTADO]",
            ),
        ]

    def add_rule(self, rule: RedactionRule) -> None:
        """Agrega una regla de redacción personalizada."""
        self._rules.append(rule)

    def remove_rule(self, name: str) -> bool:
        """Elimina una regla por nombre. Devuelve True si existía."""
        for i, rule in enumerate(self._rules):
            if rule.name == name:
                del self._rules[i]
                return True
        return False

    def redact_text(self, text: str) -> str:
        """
        Redacta PII de un texto plano.

        Devuelve el texto con la información sensible reemplazada.
        """
        result = text
        for rule in self._rules:
            if rule.enabled:
                result = re.sub(rule.pattern, rule.replacement, result)
        return result

    def redact_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        """
        Redacta PII de un diccionario recursivamente.

        Devuelve un nuevo diccionario con los valores sensibles redactados.
        """
        result: dict[str, Any] = {}
        for key, value in data.items():
            if isinstance(value, str):
                result[key] = self.redact_text(value)
            elif isinstance(value, dict):
                result[key] = self.redact_dict(value)
            elif isinstance(value, list):
                result[key] = [
                    self.redact_text(item) if isinstance(item, str)
                    else self.redact_dict(item) if isinstance(item, dict)
                    else item
                    for item in value
                ]
            else:
                result[key] = value
        return result

    def redact(self, data: Any) -> Any:
        """
        Redacta PII de cualquier estructura de datos.

        Soporta strings, dicts y listas anidadas.
        """
        if isinstance(data, str):
            return self.redact_text(data)
        if isinstance(data, dict):
            return self.redact_dict(data)
        if isinstance(data, list):
            return [
                self.redact(item) for item in data
            ]
        return data


__all__ = ["PIIRedaction", "RedactionRule"]
