"""
core/telemetry.py — Métricas y telemetría para ERIS.

Modelo: OpenJarvis telemetry/. Recopila contadores, histogramas y gauges
simplemente, con capacidad de exportar a JSON para dashboards externos.

Uso típico:
    from core.telemetry import telemetry

    telemetry.increment("tools_called")
    telemetry.histogram("llm_latency_ms", 450)
    telemetry.gauge("active_agents", 3)

    print(telemetry.export())
"""

from __future__ import annotations

import threading
import time
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Counter:
    """Contador monotonía creciente."""

    value: int = 0

    def increment(self, amount: int = 1) -> None:
        self.value += amount


@dataclass(slots=True)
class Gauge:
    """Valor que puede subir o bajar."""

    value: float = 0.0

    def set(self, value: float) -> None:
        self.value = value

    def inc(self, amount: float = 1.0) -> None:
        self.value += amount

    def dec(self, amount: float = 1.0) -> None:
        self.value -= amount


@dataclass(slots=True)
class Histogram:
    """Histograma simple de valores numéricos."""

    values: list[float] = field(default_factory=list)
    max_samples: int = 10000

    def observe(self, value: float) -> None:
        self.values.append(value)
        if len(self.values) > self.max_samples:
            self.values = self.values[-self.max_samples :]

    def stats(self) -> dict[str, float]:
        if not self.values:
            return {"count": 0, "sum": 0, "avg": 0, "min": 0, "max": 0}
        return {
            "count": len(self.values),
            "sum": sum(self.values),
            "avg": sum(self.values) / len(self.values),
            "min": min(self.values),
            "max": max(self.values),
        }


class Telemetry:
    """Recopilador de métricas con contadores, gauges e histogramas."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._lock = threading.Lock()
        self._counters: dict[str, Counter] = {}
        self._gauges: dict[str, Gauge] = {}
        self._histograms: dict[str, Histogram] = {}
        self._start_time = time.time()

    def increment(self, name: str, amount: int = 1) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._counters.setdefault(name, Counter()).increment(amount)

    def set_gauge(self, name: str, value: float) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._gauges.setdefault(name, Gauge()).set(value)

    def observe(self, name: str, value: float) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._histograms.setdefault(name, Histogram()).observe(value)

    @contextmanager
    def timer(self, name: str) -> Generator[None, None, None]:
        """Mide el tiempo de ejecución de un bloque."""
        start = time.time()
        try:
            yield
        finally:
            self.observe(name, (time.time() - start) * 1000.0)

    def get_counter(self, name: str) -> int:
        with self._lock:
            return self._counters.get(name, Counter()).value

    def get_gauge(self, name: str) -> float:
        with self._lock:
            return self._gauges.get(name, Gauge()).value

    def get_histogram(self, name: str) -> dict[str, float]:
        with self._lock:
            return self._histograms.get(name, Histogram()).stats()

    def export(self) -> dict[str, Any]:
        """Exporta todas las métricas como diccionario."""
        with self._lock:
            return {
                "uptime_seconds": time.time() - self._start_time,
                "counters": {n: c.value for n, c in self._counters.items()},
                "gauges": {n: g.value for n, g in self._gauges.items()},
                "histograms": {n: h.stats() for n, h in self._histograms.items()},
            }

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()
            self._start_time = time.time()


# Singleton global
_telemetry = Telemetry()


def get_telemetry() -> Telemetry:
    """Devuelve el telemetry singleton."""
    return _telemetry


# Instancia pública para uso directo: telemetry.increment(...)
telemetry = _telemetry


# Funciones de conveniencia
def increment(name: str, amount: int = 1) -> None:
    get_telemetry().increment(name, amount)


def set_gauge(name: str, value: float) -> None:
    get_telemetry().set_gauge(name, value)


def observe(name: str, value: float) -> None:
    get_telemetry().observe(name, value)


def timer(name: str):
    return get_telemetry().timer(name)


def export() -> dict[str, Any]:
    return get_telemetry().export()


__all__ = [
    "Counter",
    "Gauge",
    "Histogram",
    "Telemetry",
    "get_telemetry",
    "telemetry",
    "increment",
    "set_gauge",
    "observe",
    "timer",
    "export",
]
