"""
core/traces.py — Sistema de trazado (traces) para ERIS.

Modelo: OpenJarvis traces/. Permite registrar spans con inicio, fin, duración
y metadatos para llamadas de herramientas, invocaciones LLM y flujos de
agentes. Útil para depuración, auditoría y optimización de rendimiento.

Uso típico:
    from core.traces import tracer, span

    with tracer.span("tool_call", tool_name="web_search", agent_id="agente1"):
        resultado = web_search("query")

    # O como decorador:
    @tracer.trace("llm_call")
    def llamar_llm(mensajes):
        ...
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Optional

logger = None  # placeholder, no logging needed for traces


@dataclass(slots=True)
class Span:
    """Un span de trazado: una operación con inicio, fin y metadatos."""

    span_id: str
    name: str
    parent_id: Optional[str]
    start_time: float
    end_time: Optional[float] = None
    duration_ms: Optional[float] = None
    status: str = "ok"  # ok | error | cancelled
    attributes: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def finish(self, status: str = "ok") -> None:
        self.end_time = time.time()
        self.duration_ms = (self.end_time - self.start_time) * 1000.0
        self.status = status

    def add_event(self, name: str, attributes: dict[str, Any] | None = None) -> None:
        self.events.append(
            {"name": name, "time": time.time(), "attributes": attributes or {}}
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "span_id": self.span_id,
            "name": self.name,
            "parent_id": self.parent_id,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "attributes": self.attributes,
            "events": self.events,
        }


class Tracer:
    """Registra y gestiona spans de trazado."""

    def __init__(self, enabled: bool = True, max_spans: int = 10000) -> None:
        self.enabled = enabled
        self.max_spans = max_spans
        self._spans: list[Span] = []
        self._active: dict[str, Span] = {}  # span_id -> span (para contexto anidado)

    def start_span(
        self,
        name: str,
        parent_id: Optional[str] = None,
        attributes: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Span:
        """Inicia un nuevo span y lo devuelve."""
        if not self.enabled:
            return Span(
                span_id="disabled",
                name=name,
                parent_id=parent_id,
                start_time=0.0,
            )
        span_id = str(uuid.uuid4())
        attrs = dict(attributes or {})
        attrs.update(kwargs)
        span = Span(
            span_id=span_id,
            name=name,
            parent_id=parent_id,
            start_time=time.time(),
            attributes=attrs,
        )
        self._spans.append(span)
        if len(self._spans) > self.max_spans:
            self._spans = self._spans[-self.max_spans :]
        self._active[span_id] = span
        return span

    def finish_span(self, span: Span, status: str = "ok") -> None:
        """Finaliza un span."""
        if not self.enabled:
            return
        span.finish(status)
        self._active.pop(span.span_id, None)

    @contextmanager
    def span(
        self,
        name: str,
        parent_id: Optional[str] = None,
        attributes: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Generator[Span, None, None]:
        """Context manager para crear un span automáticamente finalizado."""
        span = self.start_span(name, parent_id=parent_id, attributes=attributes, **kwargs)
        try:
            yield span
            span.finish("ok")
        except Exception as e:
            span.finish("error")
            span.add_event("exception", {"type": type(e).__name__, "message": str(e)})
            raise
        finally:
            self._active.pop(span.span_id, None)

    def trace(
        self,
        name: str,
        attributes: dict[str, Any] | None = None,
    ):
        """Decorador para trazar una función completa."""
        def decorator(func):
            def wrapper(*args, **kwargs):
                with self.span(name, attributes=attributes):
                    return func(*args, **kwargs)
            return wrapper
        return decorator

    def get_spans(self, limit: int | None = None) -> list[dict[str, Any]]:
        """Devuelve los spans registrados (más recientes primero)."""
        spans = [s.to_dict() for s in reversed(self._spans)]
        if limit:
            spans = spans[:limit]
        return spans

    def clear(self) -> None:
        self._spans.clear()
        self._active.clear()

    def stats(self) -> dict[str, Any]:
        """Estadísticas básicas de trazado."""
        if not self._spans:
            return {"total": 0}
        durations = [s.duration_ms for s in self._spans if s.duration_ms is not None]
        return {
            "total": len(self._spans),
            "active": len(self._active),
            "avg_duration_ms": sum(durations) / len(durations) if durations else 0,
            "max_duration_ms": max(durations) if durations else 0,
            "min_duration_ms": min(durations) if durations else 0,
        }


# Singleton global
_tracer = Tracer()


def get_tracer() -> Tracer:
    """Devuelve el tracer singleton."""
    return _tracer


# Instancia pública para uso directo: tracer.span(...)
tracer = _tracer


# Funciones de conveniencia
def span(name: str, **attributes) -> Generator[Span, None, None]:
    """Context manager de conveniencia usando el tracer global."""
    return get_tracer().span(name, attributes=attributes or None)


def trace(name: str, **attributes):
    """Decorador de conveniencia usando el tracer global."""
    return get_tracer().trace(name, attributes=attributes or None)


__all__ = [
    "Span",
    "Tracer",
    "get_tracer",
    "tracer",
    "span",
    "trace",
]
