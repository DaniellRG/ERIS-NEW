"""
core/bench/energy.py — Benchmark de consumo de energía para ERIS.

Mide el consumo de energía durante la ejecución de operaciones del sistema,
útil para evaluar la eficiencia energética de diferentes configuraciones.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(slots=True)
class EnergyResult:
    """Resultado de un benchmark de energía."""

    nombre: str
    energia_total_julios: float = 0.0
    potencia_promedio_watts: float = 0.0
    duracion_segundos: float = 0.0
    operaciones: int = 0
    energia_por_operacion_julios: float = 0.0

    def calcular_estadisticas(self) -> None:
        """Calcula las estadísticas de energía."""
        if self.duracion_segundos > 0:
            self.potencia_promedio_watts = self.energia_total_julios / self.duracion_segundos
        if self.operaciones > 0:
            self.energia_por_operacion_julios = self.energia_total_julios / self.operaciones

    def a_diccionario(self) -> dict[str, Any]:
        """Serializa el resultado a un diccionario."""
        return {
            "nombre": self.nombre,
            "energia_total_julios": self.energia_total_julios,
            "potencia_promedio_watts": self.potencia_promedio_watts,
            "duracion_segundos": self.duracion_segundos,
            "operaciones": self.operaciones,
            "energia_por_operacion_julios": self.energia_por_operacion_julios,
        }


class EnergyBenchmark:
    """Benchmark de consumo de energía para funciones y operaciones."""

    def __init__(self, nombre: str = "benchmark") -> None:
        self.nombre = nombre

    def ejecutar(
        self,
        func: Callable,
        iteraciones: int = 100,
        *args: Any,
        **kwargs: Any,
    ) -> EnergyResult:
        """Ejecuta el benchmark de energía para una función."""
        import time

        inicio = time.perf_counter()
        operaciones_exitosas = 0
        operaciones_fallidas = 0

        for _ in range(iteraciones):
            try:
                func(*args, **kwargs)
                operaciones_exitosas += 1
            except Exception:
                operaciones_fallidas += 1

        fin = time.perf_counter()
        duracion = fin - inicio

        # Estimación de energía basada en uso de CPU (estimación simplificada)
        # En implementación real, se usaría RAPL o nvidia-smi
        energia_estimada_julios = duracion * 15.0  # 15W estimado

        resultado = EnergyResult(
            nombre=self.nombre,
            energia_total_julios=energia_estimada_julios,
            duracion_segundos=duracion,
            operaciones=operaciones_exitosas + operaciones_fallidas,
        )
        resultado.calcular_estadisticas()
        return resultado


__all__ = ["EnergyBenchmark", "EnergyResult"]
