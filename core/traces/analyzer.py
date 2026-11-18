"""
core/traces/analyzer.py — Analizador de trazas para ERIS.

Analiza trazas recopiladas para detectar patrones, cuellos de botella,
errores recurrentes y oportunidades de optimización.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TracePattern:
    """Un patrón detectado en trazas."""

    patron_id: str
    nombre: str
    descripcion: str
    frecuencia: int
    trazas_afectadas: list[str]
    severidad: str  # "baja", "media", "alta", "critica"
    recomendacion: str


class TraceAnalyzer:
    """
    Analizador de trazas para detectar patrones y problemas.

    Analiza eventos de trazado para identificar:
    - Spans con duración anormalmente larga
    - Errores recurrentes en spans específicos
    - Patrones de ejecución ineficientes
    - Cuellos de botella en flujos de trabajo
    """

    def __init__(self, umbral_duracion_lenta: float = 5.0) -> None:
        self.umbral_duracion_lenta = umbral_duracion_lenta
        self._patrones_detectados: list[TracePattern] = []

    def analizar_traces(self, eventos: list[Any]) -> list[TracePattern]:
        """Analiza una lista de eventos de trazado y detecta patrones."""
        self._patrones_detectados = []

        # Agrupar eventos por trace_id
        traces: dict[str, list[Any]] = defaultdict(list)
        for evento in eventos:
            traces[evento.trace_id].append(evento)

        # Analizar cada trace
        for trace_id, trace_eventos in traces.items():
            self._analizar_span_lento(trace_id, trace_eventos)
            self._analizar_errores_recurrentes(trace_id, trace_eventos)

        return list(self._patrones_detectados)

    def _analizar_span_lento(self, trace_id: str, eventos: list[Any]) -> None:
        """Detecta spans con duración anormalmente larga."""
        spans_duracion: dict[str, float] = {}
        for evento in eventos:
            if evento.tipo == "span_end" and evento.duracion_segundos is not None:
                if evento.duracion_segundos > self.umbral_duracion_lenta:
                    spans_duracion[evento.span_id] = evento.duracion_segundos

        if spans_duracion:
            span_mas_lento = max(spans_duracion.items(), key=lambda x: x[1])
            patron = TracePattern(
                patron_id=f"slow_span_{uuid.uuid4().hex[:8]}",
                nombre="Span lento detectado",
                descripcion=f"El span '{span_mas_lento[0]}' tardó {span_mas_lento[1]:.2f}s (umbral: {self.umbral_duracion_lenta}s)",
                frecuencia=1,
                trazas_afectadas=[trace_id],
                severidad="media" if span_mas_lento[1] > 10 else "baja",
                recomendacion="Revisar la implementación de este span para optimizar su rendimiento",
            )
            self._patrones_detectados.append(patron)

    def _analizar_errores_recurrentes(self, trace_id: str, eventos: list[Any]) -> None:
        """Detecta errores recurrentes en un trace."""
        errores = [e for e in eventos if e.tipo == "error"]
        if len(errores) >= 3:
            patron = TracePattern(
                patron_id=f"recurrent_errors_{uuid.uuid4().hex[:8]}",
                nombre="Errores recurrentes detectados",
                descripcion=f"Se detectaron {len(errores)} errores en este trace",
                frecuencia=len(errores),
                trazas_afectadas=[trace_id],
                severidad="alta" if len(errores) >= 5 else "media",
                recomendacion="Revisar la causa raíz de los errores recurrentes en este flujo",
            )
            self._patrones_detectados.append(patron)

    def obtener_patrones_por_severidad(self, severidad: str) -> list[TracePattern]:
        """Devuelve patrones filtrados por severidad."""
        return [p for p in self._patrones_detectados if p.severidad == severidad]

    def obtener_resumen(self) -> dict[str, Any]:
        """Devuelve un resumen del análisis de patrones."""
        severidades: dict[str, int] = defaultdict(int)
        for patron in self._patrones_detectados:
            severidades[patron.severidad] += 1

        return {
            "total_patrones": len(self._patrones_detectados),
            "por_severidad": dict(severidades),
        }


import uuid  # noqa: E402


__all__ = ["TraceAnalyzer", "TracePattern"]
