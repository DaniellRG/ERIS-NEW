"""
core/traces/__init__.py — Sistema de trazado avanzado para ERIS.

Proporciona trazado distribuido con colector, analizador y almacén persistente
para operaciones de agentes, herramientas y flujos de trabajo.

Modelo: OpenJarvis core/traces/.

Uso típico:
    from core.traces import tracer, span, trace
    with tracer.span("mi_operacion"):
        # hacer algo
        pass

    from core.traces import TraceCollector, TraceAnalyzer, TraceStore
    collector = TraceCollector()
    analyzer = TraceAnalyzer()
    store = TraceStore()
"""

from core.traces.analyzer import TraceAnalyzer, TracePattern
from core.traces.collector import TraceCollector, TraceEvent
from core.traces.store import TraceStore, StoredTrace
from core.traces.tracer import Span, Tracer, get_tracer, span, trace

__all__ = [
    "TraceAnalyzer",
    "TracePattern",
    "TraceCollector",
    "TraceEvent",
    "TraceStore",
    "StoredTrace",
    "Span",
    "Tracer",
    "get_tracer",
    "span",
    "trace",
]
