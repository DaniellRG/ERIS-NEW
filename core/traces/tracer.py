"""
core/traces/tracer.py — Tracer de span para trazado de ejecución en ERIS.

Proporciona la clase Tracer y funciones de conveniencia para crear spans
y rastrear la ejecución de operaciones en Eris.

Modelo: OpenJarvis core/traces/.

Uso típico:
    from core.traces import tracer, span, trace
    with tracer.span("mi_operacion"):
        # hacer algo
        pass
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Generator, Optional


@dataclass(slots=True)
class Span:
    """Un span de trazado que representa una operación en curso."""

    name: str
    start_time: float
    end_time: Optional[float] = None
    duration_ms: Optional[float] = None
    status: str = "ok"  # ok | error | cancelled
    attributes: dict[str, Any] = field(default_factory=dict)

    def finish(self, status: str = "ok") -> None:
        """Finaliza el span con el estado dado."""
        import time

        self.end_time = time.time()
        self.duration_ms = (self.end_time - self.start_time) * 1000.0
        self.status = status


class Tracer:
    """
    Tracer para crear y gestionar spans de trazado.

    Proporciona un contexto para crear spans que representan operaciones
    individuales en el sistema, permitiendo rastrear el flujo de ejecución.

    Uso típico:
        tracer = Tracer()
        with tracer.span("mi_operacion"):
            # hacer algo
            pass
    """

    def __init__(self, name: str = "eris") -> None:
        self.name = name
        self._spans: list[Span] = []

    def span(
        self,
        name: str,
        attributes: dict[str, Any] | None = None,
    ) -> Span:
        """Crea e inicia un nuevo span."""
        import time

        span = Span(
            name=name,
            start_time=time.time(),
            attributes=attributes or {},
        )
        self._spans.append(span)
        return span

    @contextmanager
    def trace(
        self,
        name: str,
        attributes: dict[str, Any] | None = None,
    ) -> Generator[Span, None, None]:
        """Context manager para crear un span automáticamente finalizado."""
        span = self.span(name, attributes=attributes)
        try:
            yield span
            span.finish("ok")
        except Exception as e:
            span.finish("error")
            span.attributes["error"] = str(e)
            raise
        finally:
            pass


# Instancia global del tracer
_tracer: Tracer | None = None


def get_tracer() -> Tracer:
    """Devuelve el tracer singleton."""
    global _tracer
    if _tracer is None:
        _tracer = Tracer()
    return _tracer


# Instancia pública para uso directo
tracer = get_tracer()


# Funciones de conveniencia para uso directo
def span(name: str, attributes: dict[str, Any] | None = None) -> Span:
    """Crea un span usando el tracer global."""
    return get_tracer().span(name, attributes=attributes)


@contextmanager
def trace(
    name: str,
    attributes: dict[str, Any] | None = None,
) -> Generator[Span, None, None]:
    """Context manager para crear un span automáticamente finalizado usando el tracer global."""
    with get_tracer().trace(name, attributes=attributes) as s:
        yield s


__all__ = ["Span", "Tracer", "get_tracer", "tracer", "span", "trace"]
