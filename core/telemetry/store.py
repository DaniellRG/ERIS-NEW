"""
core/telemetry/store.py — Almacenamiento de datos de telemetría.

Almacena y gestiona puntos de métrica, sesiones y eventos de telemetría
para consulta y análisis posterior.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class MetricEntry:
    """Una entrada de métrica almacenada."""

    nombre: str
    valor: float
    timestamp: float
    tags: dict[str, str] = field(default_factory=dict)


class TelemetryStore:
    """Almacén de datos de telemetría en memoria."""

    def __init__(self, max_entradas: int = 10000) -> None:
        self.max_entradas = max_entradas
        self._entradas: list[MetricEntry] = []
        self._por_nombre: dict[str, list[int]] = {}  # nombre -> índices

    def agregar(self, nombre: str, valor: float, tags: dict[str, str] | None = None) -> None:
        """Agrega una entrada de métrica al almacén."""
        entrada = MetricEntry(
            nombre=nombre,
            valor=valor,
            timestamp=time.time(),
            tags=tags or {},
        )
        self._entradas.append(entrada)
        indice = len(self._entradas) - 1
        self._por_nombre.setdefault(nombre, []).append(indice)

        # Mantener el tamaño dentro del límite
        if len(self._entradas) > self.max_entradas:
            self._entradas.pop(0)
            # Reindexar (simplificado: reconstruir)
            self._reindexar()

    def _reindexar(self) -> None:
        """Reindexa las entradas después de eliminar las más antiguas."""
        self._por_nombre = {}
        for indice, entrada in enumerate(self._entradas):
            self._por_nombre.setdefault(entrada.nombre, []).append(indice)

    def obtener_por_nombre(self, nombre: str) -> list[MetricEntry]:
        """Devuelve todas las entradas de una métrica específica."""
        indices = self._por_nombre.get(nombre, [])
        return [self._entradas[i] for i in indices]

    def obtener_ultimo(self, nombre: str) -> MetricEntry | None:
        """Devuelve la última entrada de una métrica específica."""
        entradas = self.obtener_por_nombre(nombre)
        return entradas[-1] if entradas else None

    def obtener_todos(self) -> list[MetricEntry]:
        """Devuelve todas las entradas de métrica."""
        return list(self._entradas)

    def contar(self) -> int:
        """Devuelve la cantidad total de entradas."""
        return len(self._entradas)

    def limpiar(self) -> None:
        """Limpia todas las entradas del almacén."""
        self._entradas.clear()
        self._por_nombre.clear()


import time  # noqa: E402


__all__ = ["TelemetryStore", "MetricEntry"]
