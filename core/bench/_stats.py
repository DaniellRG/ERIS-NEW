"""
core/bench/_stats.py — Utilidades estadísticas para benchmarks.

Proporciona cálculos estadísticos comunes: promedio, mediana, percentiles,
desviación estándar, intervalos de confianza, etc.
"""

from __future__ import annotations

import math
from typing import Any


class StatsCalculator:
    """Calculadora de estadísticas para datos de benchmarks."""

    @staticmethod
    def promedio(valores: list[float]) -> float:
        """Calcula el promedio aritmético."""
        if not valores:
            return 0.0
        return sum(valores) / len(valores)

    @staticmethod
    def mediana(valores: list[float]) -> float:
        """Calcula la mediana."""
        if not valores:
            return 0.0
        ordenados = sorted(valores)
        n = len(ordenados)
        if n % 2 == 1:
            return ordenados[n // 2]
        return (ordenados[n // 2 - 1] + ordenados[n // 2]) / 2

    @staticmethod
    def percentil(valores: list[float], p: float) -> float:
        """Calcula el percentil p (0-100)."""
        if not valores:
            return 0.0
        ordenados = sorted(valores)
        n = len(ordenados)
        k = (p / 100.0) * (n - 1)
        f = math.floor(k)
        c = math.ceil(k)
        if f == c:
            return ordenados[int(k)]
        d0 = ordenados[int(f)] * (c - k)
        d1 = ordenados[int(c)] * (k - f)
        return d0 + d1

    @staticmethod
    def desviacion_estandar(valores: list[float]) -> float:
        """Calcula la desviación estándar muestral."""
        if len(valores) < 2:
            return 0.0
        promedio = sum(valores) / len(valores)
        varianza = sum((v - promedio) ** 2 for v in valores) / (len(valores) - 1)
        return math.sqrt(varianza)

    @staticmethod
    def rango(valores: list[float]) -> tuple[float, float]:
        """Devuelve (mínimo, máximo)."""
        if not valores:
            return (0.0, 0.0)
        return (min(valores), max(valores))

    @staticmethod
    def resumen(valores: list[float]) -> dict[str, Any]:
        """Devuelve un resumen estadístico completo."""
        if not valores:
            return {
                "count": 0,
                "mean": 0.0,
                "median": 0.0,
                "std": 0.0,
                "min": 0.0,
                "max": 0.0,
                "p50": 0.0,
                "p90": 0.0,
                "p95": 0.0,
                "p99": 0.0,
            }
        return {
            "count": len(valores),
            "mean": StatsCalculator.promedio(valores),
            "median": StatsCalculator.mediana(valores),
            "std": StatsCalculator.desviacion_estandar(valores),
            "min": StatsCalculator.rango(valores)[0],
            "max": StatsCalculator.rango(valores)[1],
            "p50": StatsCalculator.percentil(valores, 50),
            "p90": StatsCalculator.percentil(valores, 90),
            "p95": StatsCalculator.percentil(valores, 95),
            "p99": StatsCalculator.percentil(valores, 99),
        }


__all__ = ["StatsCalculator"]
