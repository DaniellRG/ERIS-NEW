"""
core/telemetry/efficiency.py — Métricas de eficiencia para ERIS.

Calcula métricas de eficiencia energética y computacional del sistema,
incluyendo tokens por vatio, inferencias por segundo y eficiencia de recursos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class EfficiencyMetrics:
    """Métricas de eficiencia del sistema."""

    tokens_per_watt: float = 0.0
    inferences_per_second: float = 0.0
    watts_per_inference: float = 0.0
    energy_per_token_joules: float = 0.0
    gpu_utilization_percent: float = 0.0
    cpu_utilization_percent: float = 0.0
    memory_utilization_percent: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serializa las métricas a un diccionario."""
        return {
            "tokens_per_watt": self.tokens_per_watt,
            "inferences_per_second": self.inferences_per_second,
            "watts_per_inference": self.watts_per_inference,
            "energy_per_token_joules": self.energy_per_token_joules,
            "gpu_utilization_percent": self.gpu_utilization_percent,
            "cpu_utilization_percent": self.cpu_utilization_percent,
            "memory_utilization_percent": self.memory_utilization_percent,
        }


class EfficiencyCalculator:
    """Calcula métricas de eficiencia a partir de datos de telemetría."""

    def __init__(self) -> None:
        self._tokens_procesados: int = 0
        self._energia_consumida_joules: float = 0.0
        self._tiempo_ejecucion_segundos: float = 0.0

    def registrar_tokens(self, cantidad: int) -> None:
        """Registra la cantidad de tokens procesados."""
        self._tokens_procesados += cantidad

    def registrar_energia(self, julios: float) -> None:
        """Registra la energía consumida en julios."""
        self._energia_consumida_joules += julios

    def registrar_tiempo(self, segundos: float) -> None:
        """Registra el tiempo de ejecución en segundos."""
        self._tiempo_ejecucion_segundos += segundos

    def calcular_eficiencia(self) -> EfficiencyMetrics:
        """Calcula las métricas de eficiencia actuales."""
        tokens_per_watt = 0.0
        if self._energia_consumida_joules > 0:
            tokens_per_watt = self._tokens_procesados / self._energia_consumida_joules

        watts_per_inference = 0.0
        if self._tokens_procesados > 0:
            watts_per_inference = self._energia_consumida_joules / self._tokens_procesados

        energy_per_token = 0.0
        if self._tokens_procesados > 0:
            energy_per_token = self._energia_consumida_joules / self._tokens_procesados

        inferences_per_second = 0.0
        if self._tiempo_ejecucion_segundos > 0:
            inferences_per_second = self._tokens_procesados / self._tiempo_ejecucion_segundos

        return EfficiencyMetrics(
            tokens_per_watt=tokens_per_watt,
            inferences_per_second=inferences_per_second,
            watts_per_inference=watts_per_inference,
            energy_per_token_joules=energy_per_token,
        )


__all__ = ["EfficiencyMetrics", "EfficiencyCalculator"]
