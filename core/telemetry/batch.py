"""
core/telemetry/batch.py — Procesamiento por lotes de telemetría.

Permite agrupar múltiples puntos de métrica en lotes para envío eficiente
a sistemas de monitoreo externo.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TelemetryBatch:
    """Un lote de puntos de telemetría."""

    batch_id: str
    points: list[dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)

    def add_point(self, metric_name: str, value: float, tags: dict[str, str] | None = None) -> None:
        """Agrega un punto de métrica al lote."""
        self.points.append({
            "metric": metric_name,
            "value": value,
            "tags": tags or {},
            "timestamp": time.time(),
        })

    def size(self) -> int:
        """Devuelve la cantidad de puntos en el lote."""
        return len(self.points)

    def to_dict(self) -> dict[str, Any]:
        """Serializa el lote a un diccionario."""
        return {
            "batch_id": self.batch_id,
            "created_at": self.created_at,
            "points": self.points,
        }


__all__ = ["TelemetryBatch"]
