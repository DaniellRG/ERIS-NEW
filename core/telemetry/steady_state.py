"""
core/telemetry/steady_state.py — Métricas de estado estable.

Detecta y analiza períodos de estado estable en el sistema, donde las
métricas se mantienen constantes dentro de un umbral aceptable.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class SteadyStatePeriod:
    """Un período de estado estable."""

    inicio: float
    fin: float | None = None
    duracion_segundos: float | None = None
    metrica_nombre: str = ""
    valor_promedio: float = 0.0
    desviacion_estandar: float = 0.0


class SteadyStateMetrics:
    """Detecta períodos de estado estable en métricas de telemetría."""

    def __init__(self, umbral_desviacion: float = 0.05, ventana_segundos: int = 60) -> None:
        self.umbral_desviacion = umbral_desviacion
        self.ventana_segundos = ventana_segundos
        self._periodos: list[SteadyStatePeriod] = []
        self._valores_ventana: list[tuple[float, float]] = []  # (timestamp, valor)

    def agregar_valor(self, nombre_metrica: str, valor: float, timestamp: float | None = None) -> None:
        """Agrega un valor de métrica para análisis de estado estable."""
        if timestamp is None:
            timestamp = time.time()
        self._valores_ventana.append((timestamp, valor))

        # Mantener solo valores dentro de la ventana
        cutoff = timestamp - self.ventana_segundos
        self._valores_ventana = [
            (t, v) for t, v in self._valores_ventana if t >= cutoff
        ]

        # Detectar estado estable
        self._detectar_estado_estable(nombre_metrica)

    def _detectar_estado_estable(self, nombre_metrica: str) -> None:
        """Detecta si los valores en la ventana están en estado estable."""
        if len(self._valores_ventana) < 3:
            return

        valores = [v for _, v in self._valores_ventana]
        promedio = sum(valores) / len(valores)
        varianza = sum((v - promedio) ** 2 for v in valores) / len(valores)
        desviacion = varianza ** 0.5

        coeficiente_variacion = desviacion / promedio if promedio != 0 else float("inf")

        if coeficiente_variacion <= self.umbral_desviacion:
            # Estamos en estado estable
            if not self._periodos or self._periodos[-1].fin is not None:
                periodo = SteadyStatePeriod(
                    inicio=self._valores_ventana[0][0],
                    metrica_nombre=nombre_metrica,
                    valor_promedio=promedio,
                    desviacion_estandar=desviacion,
                )
                self._periodos.append(periodo)
            else:
                # Actualizar el período actual
                self._periodos[-1].valor_promedio = promedio
                self._periodos[-1].desviacion_estandar = desviacion

    def finalizar_periodo_actual(self) -> SteadyStatePeriod | None:
        """Finaliza el período de estado estable actual."""
        if self._periodos and self._periodos[-1].fin is None:
            self._periodos[-1].fin = time.time()
            self._periodos[-1].duracion_segundos = (
                self._periodos[-1].fin - self._periodos[-1].inicio
            )
            return self._periodos[-1]
        return None

    def obtener_periodos(self) -> list[SteadyStatePeriod]:
        """Devuelve todos los períodos de estado estable detectados."""
        return list(self._periodos)

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas de los períodos de estado estable."""
        periodos_completados = [p for p in self._periodos if p.duracion_segundos is not None]
        if not periodos_completados:
            return {
                "periodos_totales": 0,
                "periodos_completados": 0,
                "duracion_promedio_segundos": 0.0,
            }

        duraciones = [p.duracion_segundos for p in periodos_completados]
        return {
            "periodos_totales": len(self._periodos),
            "periodos_completados": len(periodos_completados),
            "duracion_promedio_segundos": sum(duraciones) / len(duraciones),
            "duracion_maxima_segundos": max(duraciones),
            "duracion_minima_segundos": min(duraciones),
        }


__all__ = ["SteadyStateMetrics", "SteadyStatePeriod"]
