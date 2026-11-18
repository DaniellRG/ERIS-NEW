"""
core/telemetry/instrumented_engine.py — Motor instrumentado para telemetría.

Envuelve un motor de inferencia para recopilar métricas detalladas de
ejecución, incluyendo latencia, uso de tokens y consumo de energía.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class EngineMetric:
    """Una métrica de ejecución del motor."""

    timestamp: float
    modelo: str
    tokens_entrada: int
    tokens_salida: int
    latencia_segundos: float
    energia_julios: float
    exito: bool


class InstrumentedEngine:
    """
    Envuelve un motor de inferencia para recopilar métricas de telemetría.

    Registra cada inferencia con sus métricas asociadas para análisis
    posterior de rendimiento y costo.
    """

    def __init__(self, motor_subyacente: Any) -> None:
        self._motor = motor_subyacente
        self._metricas: list[EngineMetric] = []
        self._total_llamadas: int = 0
        self._total_errores: int = 0

    def inferir(self, mensaje: str, modelo: str = "qwen3:8b", **kwargs: Any) -> Any:
        """Ejecuta una inferencia y registra sus métricas."""
        import time

        inicio = time.time()
        exito = False
        tokens_entrada = len(mensaje.split())
        tokens_salida = 0
        energia_julios = 0.0

        try:
            resultado = self._motor.inferir(mensaje, modelo=modelo, **kwargs)
            exito = True
            if isinstance(resultado, dict):
                tokens_salida = resultado.get("tokens_salida", 0)
                energia_julios = resultado.get("energia_julios", 0.0)
            return resultado
        except Exception as exc:
            self._total_errores += 1
            raise
        finally:
            latencia = time.time() - inicio
            metrica = EngineMetric(
                timestamp=inicio,
                modelo=modelo,
                tokens_entrada=tokens_entrada,
                tokens_salida=tokens_salida,
                latencia_segundos=latencia,
                energia_julios=energia_julios,
                exito=exito,
            )
            self._metricas.append(metrica)
            self._total_llamadas += 1

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas de ejecución del motor."""
        if not self._metricas:
            return {
                "total_llamadas": 0,
                "errores": 0,
                "tasa_error": 0.0,
                "latencia_promedio_segundos": 0.0,
                "tokens_entrada_totales": 0,
                "tokens_salida_totales": 0,
            }

        latencias = [m.latencia_segundos for m in self._metricas]
        tokens_entrada = sum(m.tokens_entrada for m in self._metricas)
        tokens_salida = sum(m.tokens_salida for m in self._metricas)

        return {
            "total_llamadas": self._total_llamadas,
            "errores": self._total_errores,
            "tasa_error": self._total_errores / self._total_llamadas if self._total_llamadas > 0 else 0,
            "latencia_promedio_segundos": sum(latencias) / len(latencias),
            "latencia_maxima_segundos": max(latencias),
            "latencia_minima_segundos": min(latencias),
            "tokens_entrada_totales": tokens_entrada,
            "tokens_salida_totales": tokens_salida,
            "energia_total_julios": sum(m.energia_julios for m in self._metricas),
        }


__all__ = ["InstrumentedEngine", "EngineMetric"]
