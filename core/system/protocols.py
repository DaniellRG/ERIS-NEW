"""
core/system/protocols.py — Definiciones de protocolos de comunicación.

Permite registrar y consultar protocolos de comunicación que los componentes
de Eris pueden usar para intercambiar mensajes (A2A, MCP, canales, etc.).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Protocol:
    """Definición de un protocolo de comunicación."""

    name: str
    version: str
    description: str
    handler: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)


class ProtocolRegistry:
    """Registro de protocolos de comunicación."""

    def __init__(self) -> None:
        self._protocols: dict[str, Protocol] = {}

    def register(
        self, name: str, version: str, handler: Any, description: str = "", metadata: dict[str, Any] | None = None
    ) -> None:
        """Registra un protocolo."""
        self._protocols[name] = Protocol(
            name=name,
            version=version,
            description=description,
            handler=handler,
            metadata=metadata or {},
        )

    def get(self, name: str) -> Protocol | None:
        """Devuelve un protocolo por su nombre."""
        return self._protocols.get(name)

    def list_protocols(self) -> list[str]:
        """Devuelve los nombres de todos los protocolos registrados."""
        return list(self._protocols.keys())


__all__ = ["Protocol", "ProtocolRegistry"]
