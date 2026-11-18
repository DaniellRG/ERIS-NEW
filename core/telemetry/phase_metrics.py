"""
core/telemetry/phase_metrics.py — Métricas por fase de ejecución.

Rastrea y analiza el tiempo y recursos consumidos en cada fase de una
operación de Eris (preprocesamiento, inferencia, postprocesamiento, etc.).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class PhaseMetric:
    """Una métrica de fase de ejecución."""

    fase: str
    inicio: float
    fin: float | None = None
    duracion_segundos: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


class PhaseMetrics:
    """Rastrea métricas por fases de ejecución."""

    def __init__(self) -> None:
        self._fases_activas: dict[str, PhaseMetric] = {}
        self._fases_completadas: list[PhaseMetric] = []

    def iniciar_fase(self, nombre_fase: str, metadata: dict[str, Any] | None = None) -> None:
        """Inicia el seguimiento de una nueva fase."""
        metrica = PhaseMetric(
            fase=nombre_fase,
            inicio=time.time(),
            metadata=metadata or {},
        )
        self._fases_activas[nombre_fase] = metrica

    def finalizar_fase(self, nombre_fase: str) -> PhaseMetric | None:
        """Finaliza el seguimiento de una fase y la mueve a completadas."""
        metrica = self._fases_activas.pop(nombre_fase, None)
        if metrica is None:
            return None
        metrica.fin = time.time()
        metrica.duracion_segundos = metrica.fin - metrica.inicio
        self._fases_completadas.append(metrica)
        return metrica

    def obtener_duracion(self, nombre_fase: str) -> float | None:
        """Devuelve la duración de una fase completada."""
        for metrica in self._fases_completadas:
            if metrica.fase == nombre_fase and metrica.duracion_segundos is not None:
                return metrica.duracion_segundos
        return None

    def obtener_resumen(self) -> dict[str, Any]:
        """Devuelve un resumen de todas las fases ejecutadas."""
        resumen = {}
        for metrica in self._fases_completadas:
            nombre = metrica.fase
            if nombre not in resumen:
                resumen[nombre] = {
                    "veces_ejecutada": 0,
                    "duracion_total_segundos": 0.0,
                    "duracion_promedio_segundos": 0.0,
                }
            resumen[nombre]["veces_ejecutada"] += 1
            if metrica.duracion_segundos is not None:
                resumen[nombre]["duracion_total_segundos"] += metrica.duracion_segundos
                resumen[nombre]["duracion_promedio_segundos"] = (
                    resumen[nombre]["duracion_total_segundos"] / resumen[nombre]["veces_ejecutada"]
                )
        return resumen

    def obtener_fases_activas(self) -> list[str]:
        """Devuelve los nombres de las fases actualmente en ejecución."""
        return list(self._fases_activas.keys())


__all__ = ["PhaseMetrics", "PhaseMetric"]
