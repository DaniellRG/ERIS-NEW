"""
core/analytics/aggregator.py — Agregador de métricas de analytics.

Agrega eventos y métricas en intervalos de tiempo, calculando estadísticas
como contadores, promedios, percentiles y tasas de error.
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class MetricPoint:
    """Un punto de métrica con timestamp y valor."""

    timestamp: float
    value: float
    tags: dict[str, str] = field(default_factory=dict)


class AnalyticsAggregator:
    """
    Agrega eventos y métricas en ventanas de tiempo.

    Mantiene contadores, sumas, promedios y conteos para calcular
    estadísticas en tiempo real.
    """

    def __init__(self, window_seconds: int = 300) -> None:
        self.window_seconds = window_seconds
        self._counters: dict[str, int] = defaultdict(int)
        self._sums: dict[str, float] = defaultdict(float)
        self._counts: dict[str, int] = defaultdict(int)
        self._events: list[dict[str, Any]] = []
        self._last_flush: float = time.time()

    def increment(self, metric_name: str, value: int = 1, tags: dict[str, str] | None = None) -> None:
        """Incrementa un contador de métrica."""
        key = self._make_key(metric_name, tags)
        self._counters[key] += value
        self._sums[key] += value
        self._counts[key] += 1

    def gauge(self, metric_name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """Registra un valor de gauge (medición instantánea)."""
        key = self._make_key(metric_name, tags)
        self._counters[key] = 1  # Marcar que existe
        self._sums[key] = value
        self._counts[key] = 1

    def record_event(self, event_name: str, properties: dict[str, Any] | None = None) -> None:
        """Registra un evento para agregación."""
        self._events.append({
            "event": event_name,
            "timestamp": time.time(),
            "properties": properties or {},
        })

    def _make_key(self, metric_name: str, tags: dict[str, str] | None) -> str:
        """Crea una clave única para una métrica con tags."""
        if tags:
            tag_str = ",".join(f"{k}={v}" for k, v in sorted(tags.items()))
            return f"{metric_name}|{tag_str}"
        return metric_name

    def get_summary(self) -> dict[str, Any]:
        """Devuelve un resumen de todas las métricas agregadas."""
        counters = {}
        for key, count in self._counters.items():
            total = self._sums[key]
            n = self._counts[key]
            counters[key] = {
                "count": n,
                "sum": total,
                "avg": total / n if n > 0 else 0,
            }

        events_by_name: dict[str, int] = defaultdict(int)
        for ev in self._events:
            events_by_name[ev["event"]] += 1

        return {
            "counters": counters,
            "events": dict(events_by_name),
            "total_events": len(self._events),
            "window_seconds": self.window_seconds,
            "last_flush": self._last_flush,
        }

    def flush(self) -> dict[str, Any]:
        """Devuelve el resumen actual y reinicia los acumuladores."""
        summary = self.get_summary()
        self._counters.clear()
        self._sums.clear()
        self._counts.clear()
        self._events.clear()
        self._last_flush = time.time()
        return summary

    def should_flush(self) -> bool:
        """Devuelve True si ha pasado el tiempo de ventana desde el último flush."""
        return (time.time() - self._last_flush) >= self.window_seconds


__all__ = ["AnalyticsAggregator", "MetricPoint"]
