"""
core/bench/latency.py — Benchmark de latencia para ERIS.

Mide el tiempo de respuesta de funciones y operaciones del sistema,
con estadísticas detalladas (promedio, mediana, percentiles, desviación).
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(slots=True)
class LatencyResult:
    """Resultado de un benchmark de latencia."""

    nombre: str
    iteraciones: int
    tiempos_segundos: list[float] = field(default_factory=list)
    promedio_segundos: float = 0.0
    mediana_segundos: float = 0.0
    desviacion_segundos: float = 0.0
    min_segundos: float = 0.0
    max_segundos: float = 0.0
    p90_segundos: float = 0.0
    p95_segundos: float = 0.0
    p99_segundos: float = 0.0

    def calcular_estadisticas(self) -> None:
        """Calcula todas las estadísticas a partir de los tiempos registrados."""
        if not self.tiempos_segundos:
            return
        self.promedio_segundos = sum(self.tiempos_segundos) / len(self.tiempos_segundos)
        ordenados = sorted(self.tiempos_segundos)
        n = len(ordenados)
        self.mediana_segundos = (
            ordenados[n // 2] if n % 2 == 1
            else (ordenados[n // 2 - 1] + ordenados[n // 2]) / 2
        )
        if n > 1:
            varianza = sum((t - self.promedio_segundos) ** 2 for t in self.tiempos_segundos) / (n - 1)
            self.desviacion_segundos = varianza ** 0.5
        self.min_segundos = min(self.tiempos_segundos)
        self.max_segundos = max(self.tiempos_segundos)
        self.p90_segundos = self._percentil(self.tiempos_segundos, 90)
        self.p95_segundos = self._percentil(self.tiempos_segundos, 95)
        self.p99_segundos = self._percentil(self.tiempos_segundos, 99)

    @staticmethod
    def _percentil(valores: list[float], p: float) -> float:
        ordenados = sorted(valores)
        n = len(ordenados)
        k = (p / 100.0) * (n - 1)
        f = int(k // 1)
        c = f + 1
        if c >= n:
            return ordenados[-1]
        d0 = ordenados[f] * (c - k)
        d1 = ordenados[c] * (k - f)
        return d0 + d1

    def a_diccionario(self) -> dict[str, Any]:
        """Serializa el resultado a un diccionario."""
        return {
            "nombre": self.nombre,
            "iteraciones": self.iteraciones,
            "promedio_segundos": self.promedio_segundos,
            "mediana_segundos": self.mediana_segundos,
            "desviacion_segundos": self.desviacion_segundos,
            "min_segundos": self.min_segundos,
            "max_segundos": self.max_segundos,
            "p90_segundos": self.p90_segundos,
            "p95_segundos": self.p95_segundos,
            "p99_segundos": self.p99_segundos,
        }


class LatencyBenchmark:
    """Benchmark de latencia para funciones y operaciones."""

    def __init__(self, nombre: str = "benchmark") -> None:
        self.nombre = nombre

    def ejecutar(
        self,
        func: Callable,
        iteraciones: int = 100,
        *args: Any,
        **kwargs: Any,
    ) -> LatencyResult:
        """Ejecuta el benchmark de latencia para una función."""
        tiempos: list[float] = []

        for _ in range(iteraciones):
            inicio = time.perf_counter()
            func(*args, **kwargs)
            fin = time.perf_counter()
            tiempos.append(fin - inicio)

        resultado = LatencyResult(
            nombre=self.nombre,
            iteraciones=iteraciones,
            tiempos_segundos=tiempos,
        )
        resultado.calcular_estadisticas()
        return resultado

    def ejecutar_async(
        self,
        func_async: Callable,
        iteraciones: int = 100,
        *args: Any,
        **kwargs: Any,
    ) -> LatencyResult:
        """Ejecuta el benchmark de latencia para una función async."""
        import asyncio

        tiempos: list[float] = []

        async def _ejecutar():
            for _ in range(iteraciones):
                inicio = time.perf_counter()
                await func_async(*args, **kwargs)
                fin = time.perf_counter()
                tiempos.append(fin - inicio)

        asyncio.run(_ejecutar())

        resultado = LatencyResult(
            nombre=self.nombre,
            iteraciones=iteraciones,
            tiempos_segundos=tiempos,
        )
        resultado.calcular_estadisticas()
        return resultado


__all__ = ["LatencyBenchmark", "LatencyResult"]
