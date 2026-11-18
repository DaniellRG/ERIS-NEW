"""
core/traces/__init__.py — Sistema de trazado avanzado para ERIS.

Proporciona trazado distribuido con colector, analizador y almacén persistente
para operaciones de agentes, herramientas y flujos de trabajo.

Modelo: OpenJarvis core/traces/.

Uso típico:
    from core.traces import TraceCollector, TraceAnalyzer, TraceStore
    collector = TraceCollector()
    analyzer = TraceAnalyzer()
    store = TraceStore()
"""

from core.traces.analyzer import TraceAnalyzer, TracePattern
from core.traces.collector import TraceCollector, TraceEvent
from core.traces.store import TraceStore, StoredTrace

__all__ = [
    "TraceAnalyzer",
    "TracePattern",
    "TraceCollector",
    "TraceEvent",
    "TraceStore",
    "StoredTrace",
]
