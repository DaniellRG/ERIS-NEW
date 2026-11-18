"""
core/operators/types.py — Definiciones de tipos para operadores de ERIS.

Define OperatorManifest, que describe un operador persistente autónomo
con configuración de herramientas, permisos, programación y seguridad.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass(slots=True)
class OperatorManifest:
    """Especificación de un operador autónomo."""

    id: str
    name: str
    version: str = "0.1.0"
    description: str = ""
    author: str = ""
    # Configuración del agente
    tools: List[str] = field(default_factory=list)
    system_prompt: str = ""
    system_prompt_path: str = ""
    max_turns: int = 20
    temperature: float = 0.3
    # Programación
    schedule_type: str = "interval"
    schedule_value: str = "300"
    # Monitoreo
    metrics: List[str] = field(default_factory=list)
    # Seguridad
    required_capabilities: List[str] = field(default_factory=list)
    # Extra
    settings: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)


__all__ = ["OperatorManifest"]
