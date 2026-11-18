"""
core/learning/optimize.py — Optimización de parámetros basada en métricas.

Ajusta automáticamente parámetros del sistema (temperatura del LLM, umbrales
de enrutamiento, límites de tokens, etc.) basándose en métricas de rendimiento
y feedback de usuarios.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class OptimizationResult:
    """Resultado de una optimización de parámetros."""

    parameter: str
    old_value: Any
    new_value: Any
    reason: str
    confidence: float  # 0.0 a 1.0


class ParameterOptimizer:
    """
    Optimizador de parámetros del sistema.

    Ajusta parámetros como temperatura, max_tokens, umbral de confianza,
    etc., basándose en el feedback acumulado y métricas de rendimiento.
    """

    def __init__(self) -> None:
        self._parameters: dict[str, Any] = {
            "llm_temperature": 0.7,
            "llm_max_tokens": 1024,
            "routing_confidence_threshold": 0.6,
            "max_retry_attempts": 3,
            "context_window_size": 4096,
        }
        self._history: list[OptimizationResult] = []

    def get(self, name: str) -> Any:
        """Devuelve el valor actual de un parámetro."""
        return self._parameters.get(name)

    def set(self, name: str, value: Any) -> None:
        """Establece el valor de un parámetro."""
        self._parameters[name] = value

    def optimize_from_feedback(
        self,
        average_rating: float,
        low_rated_intents: list[dict],
        avg_response_time: float,
    ) -> list[OptimizationResult]:
        """
        Ajusta parámetros basándose en feedback y métricas.

        Devuelve la lista de cambios realizados.
        """
        changes: list[OptimizationResult] = []

        # Si la calificación es baja, reducir temperatura (más determinista)
        if average_rating < 3.0:
            old = self._parameters["llm_temperature"]
            new = max(0.3, old - 0.1)
            self._parameters["llm_temperature"] = new
            changes.append(
                OptimizationResult(
                    parameter="llm_temperature",
                    old_value=old,
                    new_value=new,
                    reason="Calificación baja: reducir temperatura para respuestas más deterministas",
                    confidence=0.7,
                )
            )

        # Si el tiempo de respuesta es alto, reducir max_tokens
        if avg_response_time > 10.0:
            old = self._parameters["llm_max_tokens"]
            new = max(512, int(old * 0.8))
            self._parameters["llm_max_tokens"] = new
            changes.append(
                OptimizationResult(
                    parameter="llm_max_tokens",
                    old_value=old,
                    new_value=new,
                    reason="Tiempo de respuesta alto: reducir max_tokens",
                    confidence=0.6,
                )
            )

        # Si hay intenciones con baja calificación, subir umbral de enrutamiento
        if low_rated_intents:
            old = self._parameters["routing_confidence_threshold"]
            new = min(0.9, old + 0.05)
            self._parameters["routing_confidence_threshold"] = new
            changes.append(
                OptimizationResult(
                    parameter="routing_confidence_threshold",
                    old_value=old,
                    new_value=new,
                    reason="Intenciones con baja calificación: subir umbral de enrutamiento",
                    confidence=0.65,
                )
            )

        self._history.extend(changes)
        return changes

    def get_all(self) -> dict[str, Any]:
        return dict(self._parameters)

    def get_history(self) -> list[OptimizationResult]:
        return list(self._history)


__all__ = ["ParameterOptimizer", "OptimizationResult"]
