"""
core/bench/throughput.py — Benchmark de throughput para ERIS.

Mide el throughput (operaciones por segundo) de funciones y operaciones
del sistema, útil para medir el rendimiento de herramientas y APIs.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(slots=True)
class ThroughputResult:
    """Resultado de un benchmark de throughput."""

    nombre: str
    operaciones_totales: int
    duracion_total_segundos: float
    operaciones_por_segundo: float = 0.0
    operaciones_exitosas: int = 0
    operaciones_fallidas: int = 0

    def calcular_estadisticas(self) -> None:
        """Calcula el throughput a partir de los datos registrados."""
        if self.duracion_total_segundos > 0:
            self.operaciones_por_segunto = self.operaciones_totales / self.duracion_total_segundos

    @property
    def operaciones_por_segunto(self) -> float:
        """Propiedad para acceso al throughput."""
        return self._ops_por_seg

    @operaciones_por_segunto.setter
    def operaciones_por_segunto(self, valor: float) -> None:
        self._ops_por_seg = valor

    def __post_init__(self) -> None:
        self._ops_por_seg = self.operaciones_por_segundo
        if self.duracion_total_segundos > 0:
            self._ops_por_seg = self.operaciones_totales / self.duracion_total_segundos

    def a_diccionario(self) -> dict[str, Any]:
        """Serializa el resultado a un diccionario."""
        return {
            "nombre": self.nombre,
            "operaciones_totales": self.operaciones_totales,
            "operaciones_exitosas": self.operaciones_exitosas,
            "operaciones_fallidas": self.operaciones_fallidas,
            "duracion_total_segundos": self.duracion_total_segundos,
            "operaciones_por_segundo": self.operaciones_por_segundo,
        }


class ThroughputBenchmark:
    """Benchmark de throughput para funciones y operaciones."""

    def __init__(self, nombre: str = "benchmark") -> None:
        self.nombre = nombre

    def ejecutar(
        self,
        func: Callable,
        duracion_segundos: float = 10.0,
        *args: Any,
        **kwargs: Any,
    ) -> ThroughputResult:
        """Ejecuta el benchmark de throughput durante un tiempo determinado."""
        inicio = time.perf_counter()
        fin = inicio + duracion_segundos
        operaciones_totales = 0
        operaciones_exitosas = 0
        operaciones_fallidas = 0

        while time.perf_counter() < fin:
            operaciones_totales += 1
            try:
                func(*args, **kwargs)
                operaciones_exitosas += 1
            except Exception:
                operaciones_fallidas += 1

        duracion_real = time.perf_counter() - inicio

        return ThroughputResult(
            nombre=self.nombre,
            operaciones_totales=operaciones_totales,
            duracion_total_segundos=duracion_real,
            operaciones_exitosas=operaciones_exitosas,
            operaciones_fallidas=operaciones_fallidas,
        )


__all__ = ["ThroughputBenchmark", "ThroughputResult"]
