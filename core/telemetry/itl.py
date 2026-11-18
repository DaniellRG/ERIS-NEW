"""
core/telemetry/itl.py — Métricas de ITL (Inter-Token Latency).

Mide la latencia entre tokens durante la generación de texto por modelos
de lenguaje, una métrica clave para la experiencia de usuario en streaming.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class ITLReading:
    """Una lectura de ITL."""

    timestamp: float
    token_index: int
    itl_ms: float
    acumulado_ms: float


class ITLMetrics:
    """Métricas de Inter-Token Latency (ITL)."""

    def __init__(self) -> None:
        self._readings: list[ITLReading] = []
        self._tiempo_inicio: float | None = None
        self._token_anterior_tiempo: float | None = None

    def iniciar_generacion(self) -> None:
        """Inicia el seguimiento de ITL para una nueva generación."""
        self._tiempo_inicio = time.time()
        self._token_anterior_tiempo = self._tiempo_inicio

    def registrar_token(self, indice_token: int) -> ITLReading:
        """Registra la llegada de un nuevo token y calcula su ITL."""
        ahora = time.time()
        if self._token_anterior_tiempo is None:
            itl_ms = 0.0
        else:
            itl_ms = (ahora - self._token_anterior_tiempo) * 1000.0

        acumulado_ms = (ahora - self._tiempo_inicio) * 1000.0 if self._tiempo_inicio else 0.0

        reading = ITLReading(
            timestamp=ahora,
            token_index=indice_token,
            itl_ms=itl_ms,
            acumulado_ms=acumulado_ms,
        )
        self._readings.append(reading)
        self._token_anterior_tiempo = ahora
        return reading

    def finalizar_generacion(self) -> dict[str, Any]:
        """Finaliza el seguimiento y devuelve estadísticas de ITL."""
        if not self._readings:
            return {
                "tokens_totales": 0,
                "itl_promedio_ms": 0.0,
                "itl_maximo_ms": 0.0,
                "itl_minimo_ms": 0.0,
                "tiempo_total_ms": 0.0,
                "tokens_por_segundo": 0.0,
            }

        itls = [r.itl_ms for r in self._readings if r.token_index > 0]
        tiempo_total = self._readings[-1].acumulado_ms

        return {
            "tokens_totales": len(self._readings),
            "itl_promedio_ms": sum(itls) / len(itls) if itls else 0.0,
            "itl_maximo_ms": max(itls) if itls else 0.0,
            "itl_minimo_ms": min(itls) if itls else 0.0,
            "tiempo_total_ms": tiempo_total,
            "tokens_por_segundo": len(self._readings) / (tiempo_total / 1000.0) if tiempo_total > 0 else 0.0,
        }

    def obtener_ultimos_n(self, n: int = 10) -> list[ITLReading]:
        """Devuelve las últimas N lecturas de ITL."""
        return self._readings[-n:]


__all__ = ["ITLMetrics", "ITLReading"]
