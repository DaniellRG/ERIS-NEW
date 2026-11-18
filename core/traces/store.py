"""
core/traces/store.py — Almacén de trazas para ERIS.

Almacena trazas recopiladas de forma persistente (en memoria o disco) y
permite consultas por trace_id, span_id, tipo de evento y rango de tiempo.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class StoredTrace:
    """Un trace almacenado con todos sus eventos."""

    trace_id: str
    eventos: list[Any] = field(default_factory=list)
    fecha_creacion: float = field(default_factory=__import__("time").time)
    metadata: dict[str, Any] = field(default_factory=dict)

    def agregar_evento(self, evento: Any) -> None:
        """Agrega un evento al trace."""
        self.eventos.append(evento)

    def obtener_duracion_total(self) -> float | None:
        """Calcula la duración total del trace basado en sus eventos."""
        span_inicios: dict[str, float] = {}
        duraciones: list[float] = []

        for evento in self.eventos:
            if evento.tipo == "span_start":
                span_inicios[evento.span_id] = evento.timestamp
            elif evento.tipo == "span_end" and evento.duracion_segundos is not None:
                duraciones.append(evento.duracion_segundos)

        if duraciones:
            return sum(duraciones)
        return None

    def a_diccionario(self) -> dict[str, Any]:
        """Serializa el trace a un diccionario."""
        return {
            "trace_id": self.trace_id,
            "fecha_creacion": self.fecha_creacion,
            "num_eventos": len(self.eventos),
            "duracion_total_segundos": self.obtener_duracion_total(),
            "metadata": self.metadata,
        }


class TraceStore:
    """
    Almacén de trazas para ERIS.

    Almacena trazas completas y permite consultas por trace_id, filtrado
    por tipo de evento y estadísticas agregadas.
    """

    def __init__(self, max_traces: int = 10000) -> None:
        self.max_traces = max_traces
        self._traces: dict[str, StoredTrace] = {}
        self._orden_insercion: list[str] = []

    def agregar_trace(self, trace: StoredTrace) -> None:
        """Agrega un trace al almacén."""
        self._traces[trace.trace_id] = trace
        self._orden_insercion.append(trace.trace_id)

        # Mantener el tamaño dentro del límite
        if len(self._traces) > self.max_traces:
            mas_antiguo = self._orden_insercion.pop(0)
            del self._traces[mas_antiguo]

    def obtener_trace(self, trace_id: str) -> StoredTrace | None:
        """Devuelve un trace por su ID."""
        return self._traces.get(trace_id)

    def agregar_evento_a_trace(self, trace_id: str, evento: Any) -> bool:
        """Agrega un evento a un trace existente."""
        trace = self._traces.get(trace_id)
        if trace is None:
            return False
        trace.agregar_evento(evento)
        return True

    def obtener_todos_los_traces(self) -> list[StoredTrace]:
        """Devuelve todos los traces almacenados."""
        return list(self._traces.values())

    def contar_traces(self) -> int:
        """Devuelve la cantidad de traces almacenados."""
        return len(self._traces)

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas del almacén de trazas."""
        total_eventos = sum(len(t.eventos) for t in self._traces.values())
        traces_con_errores = 0
        for trace in self._traces.values():
            for evento in trace.eventos:
                if evento.tipo == "error":
                    traces_con_errores += 1
                    break

        return {
            "total_traces": len(self._traces),
            "total_eventos": total_eventos,
            "traces_con_errores": traces_con_errores,
        }

    def limpiar(self) -> None:
        """Limpia todos los traces del almacén."""
        self._traces.clear()
        self._orden_insercion.clear()


__all__ = ["TraceStore", "StoredTrace"]
