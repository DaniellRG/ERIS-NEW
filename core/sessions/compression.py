"""
core/sessions/compression.py — Compresión de contexto de sesión para ERIS.

Proporciona algoritmos de compresión para reducir el uso de memoria de
sesiones de usuario, eliminando información redundante y antigua.

Modelo: OpenJarvis core/sessions/compression.py.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List


class CompressionLevel(str, Enum):
    """Niveles de compresión disponibles."""

    NONE = "none"
    LIGHT = "light"
    MEDIUM = "medium"
    AGGRESSIVE = "aggressive"


class ContextCompression:
    """Comprime el contexto de una sesión para reducir uso de memoria.

    Aplica diferentes niveles de compresión según la configuración:
        - NONE: sin compresión
        - LIGHT: eliminar datos duplicados y vacíos
        - MEDIUM: mantener solo los últimos N elementos
        - AGGRESSIVE: mantener solo claves importantes y últimos elementos
    """

    def __init__(self, level: CompressionLevel = CompressionLevel.MEDIUM) -> None:
        self.level = level

    def compress(
        self,
        session_data: Dict[str, Any],
        max_items: int = 50,
    ) -> Dict[str, Any]:
        """Comprime los datos de sesión.

        Devuelve un nuevo diccionario con los datos comprimidos.
        """
        if self.level == CompressionLevel.NONE:
            return dict(session_data)

        compressed: Dict[str, Any] = {}

        if self.level == CompressionLevel.LIGHT:
            # Eliminar valores None y vacíos
            for key, value in session_data.items():
                if value is not None and value != "":
                    compressed[key] = value

        elif self.level == CompressionLevel.MEDIUM:
            # Mantener solo los últimos max_items elementos
            items = list(session_data.items())[-max_items:]
            compressed = dict(items)

        elif self.level == CompressionLevel.AGGRESSIVE:
            # Mantener solo claves que parezcan importantes
            important_prefixes = ("user_", "session_", "auth_", "pref_")
            for key, value in session_data.items():
                if any(key.startswith(p) for p in important_prefixes):
                    compressed[key] = value
            # También mantener los últimos 10 elementos
            items = list(session_data.items())[-10:]
            for key, value in items:
                compressed[key] = value

        return compressed

    def get_compression_ratio(
        self,
        original: Dict[str, Any],
        compressed: Dict[str, Any],
    ) -> float:
        """Calcula la ratio de compresión (tamaño comprimido / tamaño original).

        Devuelve 1.0 si no hay compresión, valores menores indican más compresión.
        """
        orig_size = len(json.dumps(original, default=str))
        comp_size = len(json.dumps(compressed, default=str))
        if orig_size == 0:
            return 1.0
        return round(comp_size / orig_size, 3)


__all__ = ["ContextCompression", "CompressionLevel"]
