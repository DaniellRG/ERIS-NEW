"""
core/traces/collector.py — Colector de trazas para ERIS.

Recopila eventos de trazado de ejecución de agentes, herramientas y flujos
de trabajo, con contexto de trazado distribuido (trace_id, span_id).
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TraceEvent:
    """Un evento de trazado individual."""

    event_id: str
    trace_id: str
    span_id: str
    nombre: str
    tipo: str  # "span_start", "span_end", "event", "error"
    timestamp: float
    duracion_segundos: float | None = None
    metadatos: dict[str, Any] = field(default_factory=dict)


class TraceCollector:
    """
    Colector de trazas de ejecución.

    Recopila eventos de trazado distribuido y los almacena para análisis
    posterior. Cada traza tiene un trace_id único y puede contener múltiples
    spans con span_ids únicos.
    """

    def __init__(self) -> None:
        self._eventos: list[TraceEvent] = []
        self._traces_activos: dict[str, dict[str, float]] = {}  # trace_id -> {span_id -> start_time}

    def iniciar_span(
        self,
        trace_id: str | None = None,
        span_id: str | None = None,
        nombre: str = "span",
        metadatos: dict[str, Any] | None = None,
    ) -> tuple[str, str]:
        """Inicia un nuevo span y devuelve (trace_id, span_id)."""
        if trace_id is None:
            trace_id = f"trace_{uuid.uuid4().hex[:16]}"
        if span_id is None:
            span_id = f"span_{uuid.uuid4().hex[:16]}"

        ahora = time.time()
        if trace_id not in self._traces_activos:
            self._traces_activos[trace_id] = {}
        self._traces_activos[trace_id][span_id] = ahora

        evento = TraceEvent(
            event_id=f"evt_{uuid.uuid4().hex[:12]}",
            trace_id=trace_id,
            span_id=span_id,
            nombre=nombre,
            tipo="span_start",
            timestamp=ahora,
            metadatos=metadatos or {},
        )
        self._eventos.append(evento)
        return trace_id, span_id

    def finalizar_span(
        self,
        trace_id: str,
        span_id: str,
        nombre: str = "span",
        metadatos: dict[str, Any] | None = None,
    ) -> TraceEvent | None:
        """Finaliza un span y devuelve el evento de finalización."""
        ahora = time.time()
        duracion = None

        if trace_id in self._traces_activos and span_id in self._traces_activos[trace_id]:
            inicio = self._traces_activos[trace_id].pop(span_id)
            duracion = ahora - inicio

        evento = TraceEvent(
            event_id=f"evt_{uuid.uuid4().hex[:12]}",
            trace_id=trace_id,
            span_id=span_id,
            nombre=nombre,
            tipo="span_end",
            timestamp=ahora,
            duracion_segundos=duracion,
            metadatos=metadatos or {},
        )
        self._eventos.append(evento)
        return evento

    def registrar_evento(
        self,
        trace_id: str,
        span_id: str,
        nombre: str,
        tipo: str = "event",
        metadatos: dict[str, Any] | None = None,
    ) -> TraceEvent:
        """Registra un evento dentro de un span."""
        evento = TraceEvent(
            event_id=f"evt_{uuid.uuid4().hex[:12]}",
            trace_id=trace_id,
            span_id=span_id,
            nombre=nombre,
            tipo=tipo,
            timestamp=time.time(),
            metadatos=metadatos or {},
        )
        self._eventos.append(evento)
        return evento

    def registrar_error(
        self,
        trace_id: str,
        span_id: str,
        mensaje_error: str,
        metadatos: dict[str, Any] | None = None,
    ) -> TraceEvent:
        """Registra un error dentro de un span."""
        meta = metadatos or {}
        meta["error"] = mensaje_error
        return self.registrar_evento(
            trace_id=trace_id,
            span_id=span_id,
            nombre="error",
            tipo="error",
            metadatos=meta,
        )

    def obtener_eventos_por_trace(self, trace_id: str) -> list[TraceEvent]:
        """Devuelve todos los eventos de un trace específico."""
        return [e for e in self._eventos if e.trace_id == trace_id]

    def obtener_todos_los_eventos(self) -> list[TraceEvent]:
        """Devuelve todos los eventos recopilados."""
        return list(self._eventos)

    def obtener_traces_activos(self) -> list[str]:
        """Devuelve los IDs de traces con spans aún abiertos."""
        return list(self._traces_activos.keys())

    def contar_eventos(self) -> int:
        """Devuelve la cantidad total de eventos recopilados."""
        return len(self._eventos)


__all__ = ["TraceCollector", "TraceEvent"]
