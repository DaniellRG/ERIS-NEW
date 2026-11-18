"""
core/telemetry/flops.py — Contador de FLOPS (Operaciones de Punto Flotante).

Calcula y rastrea las operaciones de punto flotante por segundo (FLOPS)
realizadas por el sistema durante inferencia de IA y otros cálculos.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class FLOPSReading:
    """Una lectura de FLOPS."""

    timestamp: float
    flops: float
    operacion: str = "inference"


class FLOPSCounter:
    """Contador de FLOPS para operaciones de IA y computación."""

    def __init__(self) -> None:
        self._operaciones_totales: int = 0
        self._tiempo_inicio: float = time.time()
        self._readings: list[FLOPSReading] = []

    def registrar_operacion(self, flops: int, tipo_operacion: str = "inference") -> None:
        """Registra una operación con su cantidad de FLOPS."""
        self._operaciones_totales += flops
        self._readings.append(
            FLOPSReading(
                timestamp=time.time(),
                flops=float(flops),
                operacion=tipo_operacion,
            )
        )

    def obtener_flops_promedio(self, ventana_segundos: int = 60) -> float:
        """Calcula el promedio de FLOPS en una ventana de tiempo."""
        import time

        ahora = time.time()
        lecturas_recientes = [
            r for r in self._readings
            if ahora - r.timestamp <= ventana_segundos
        ]
        if not lecturas_recientes:
            return 0.0

        total_flops = sum(r.flops for r in lecturas_recientes)
        return total_flops / ventana_segundos

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas completas de FLOPS."""
        tiempo_total = time.time() - self._tiempo_inicio
        flops_promedio = self._operaciones_totales / tiempo_total if tiempo_total > 0 else 0.0
        return {
            "operaciones_totales": self._operaciones_totales,
            "tiempo_total_segundos": tiempo_total,
            "flops_promedio": flops_promedio,
            "lecturas_registradas": len(self._readings),
        }


__all__ = ["FLOPSCounter", "FLOPSReading"]
