"""
core/telemetry/session.py — Sesiones de telemetría para ERIS.

Gestiona sesiones de monitoreo con inicio, fin y agregación de métricas
por sesión.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TelemetrySession:
    """Una sesión de telemetría."""

    session_id: str
    nombre: str
    inicio: float
    fin: float | None = None
    duracion_segundos: float | None = None
    metricas: dict[str, Any] = field(default_factory=dict)
    eventos: list[dict[str, Any]] = field(default_factory=list)

    def finalizar(self) -> None:
        """Finaliza la sesión y calcula su duración."""
        self.fin = time.time()
        self.duracion_segundos = self.fin - self.inicio

    def agregar_evento(self, tipo: str, datos: dict[str, Any] | None = None) -> None:
        """Agrega un evento a la sesión."""
        self.eventos.append({
            "tipo": tipo,
            "datos": datos or {},
            "timestamp": time.time(),
        })

    def agregar_metrica(self, clave: str, valor: Any) -> None:
        """Agrega o actualiza una métrica en la sesión."""
        self.metricas[clave] = valor

    def a_diccionario(self) -> dict[str, Any]:
        """Serializa la sesión a un diccionario."""
        return {
            "session_id": self.session_id,
            "nombre": self.nombre,
            "inicio": self.inicio,
            "fin": self.fin,
            "duracion_segundos": self.duracion_segundos,
            "metricas": self.metricas,
            "eventos": self.eventos,
        }


class TelemetrySessionManager:
    """Gestiona sesiones de telemetría."""

    def __init__(self) -> None:
        self._sesiones: dict[str, TelemetrySession] = {}
        self._sesion_actual: str | None = None

    def crear_sesion(self, nombre: str) -> TelemetrySession:
        """Crea una nueva sesión de telemetría."""
        session_id = str(uuid.uuid4())[:8]
        sesion = TelemetrySession(
            session_id=session_id,
            nombre=nombre,
            inicio=time.time(),
        )
        self._sesiones[session_id] = sesion
        self._sesion_actual = session_id
        return sesion

    def obtener_sesion(self, session_id: str) -> TelemetrySession | None:
        """Devuelve una sesión por su ID."""
        return self._sesiones.get(session_id)

    def obtener_sesion_actual(self) -> TelemetrySession | None:
        """Devuelve la sesión actualmente activa."""
        if self._sesion_actual:
            return self._sesiones.get(self._sesion_actual)
        return None

    def finalizar_sesion_actual(self) -> TelemetrySession | None:
        """Finaliza la sesión actualmente activa."""
        sesion = self.obtener_sesion_actual()
        if sesion:
            sesion.finalizar()
        return sesion

    def listar_sesiones(self) -> list[TelemetrySession]:
        """Devuelve todas las sesiones registradas."""
        return list(self._sesiones.values())

    def obtener_estadisticas(self) -> dict[str, Any]:
        """Devuelve estadísticas de todas las sesiones."""
        total = len(self._sesiones)
        completadas = sum(1 for s in self._sesiones.values() if s.fin is not None)
        duracion_total = sum(
            s.duracion_segundos or 0 for s in self._sesiones.values()
        )
        return {
            "total_sesiones": total,
            "sesiones_completadas": completadas,
            "duracion_total_segundos": duracion_total,
        }


__all__ = ["TelemetrySession", "TelemetrySessionManager"]
