"""
core/telemetry/vllm_metrics.py — Métricas de vLLM para inferencia de modelos.

Métricas específicas para servidores de inferencia vLLM, incluyendo
throughput, latencia, uso de KV cache y colas de solicitudes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class vLLMMetric:
    """Una métrica de vLLM."""

    timestamp: float
    solicitudes_en_cola: int
    solicitudes_procesadas: int
    uso_kv_cache_porcentaje: float
    throughput_tokens_segundo: float
    latencia_promedio_segundos: float


class vLLMMetrics:
    """Métricas de vLLM para inferencia de modelos."""

    def __init__(self) -> None:
        self._metricas: list[vLLMMetric] = []

    def registrar(
        self,
        solicitudes_en_cola: int,
        solicitudes_procesadas: int,
        uso_kv_cache_porcentaje: float,
        throughput_tokens_segundo: float,
        latencia_promedio_segundos: float,
    ) -> None:
        """Registra una nueva métrica de vLLM."""
        import time

        metrica = vLLMMetric(
            timestamp=time.time(),
            solicitudes_en_cola=solicitudes_en_cola,
            solicitudes_procesadas=solicitudes_procesadas,
            uso_kv_cache_porcentaje=uso_kv_cache_porcentaje,
            throughput_tokens_segundo=throughput_tokens_segundo,
            latencia_promedio_segundos=latencia_promedio_segundos,
        )
        self._metricas.append(metrica)

    def obtener_ultima(self) -> vLLMMetric | None:
        """Devuelve la última métrica registrada."""
        return self._metricas[-1] if self._metricas else None

    def obtener_promedio_throughput(self, ventana_segundos: int = 60) -> float:
        """Calcula el throughput promedio en una ventana de tiempo."""
        import time

        ahora = time.time()
        recientes = [
            m for m in self._metricas
            if ahora - m.timestamp <= ventana_segundos
        ]
        if not recientes:
            return 0.0
        return sum(m.throughput_tokens_segundo for m in recientes) / len(recientes)

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas de vLLM."""
        if not self._metricas:
            return {
                "muestras": 0,
                "throughput_promedio": 0.0,
                "latencia_promedio": 0.0,
                "uso_kv_cache_promedio": 0.0,
            }

        throughputs = [m.throughput_tokens_segundo for m in self._metricas]
        latencias = [m.latencia_promedio_segundos for m in self._metricas]
        kv_caches = [m.uso_kv_cache_porcentaje for m in self._metricas]

        return {
            "muestras": len(self._metricas),
            "throughput_promedio": sum(throughputs) / len(throughputs),
            "latencia_promedio": sum(latencias) / len(latencias),
            "uso_kv_cache_promedio": sum(kv_caches) / len(kv_caches),
            "solicitudes_procesadas_totales": self._metricas[-1].solicitudes_procesadas if self._metricas else 0,
        }


__all__ = ["vLLMMetrics", "vLLMMetric"]
