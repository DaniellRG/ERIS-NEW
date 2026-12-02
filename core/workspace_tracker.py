"""
core/workspace_tracker.py — Seguimiento de sesiones para ERIS.

Modelo: Gentleman-Programming/gentle-shell (Gentle Tower).

Proporciona un sistema de seguimiento de sesiones activas, permitiendo
ver qué está haciendo cada agente o unidad de trabajo en tiempo real,
similar al concepto de "tower" de Gentle Shell donde cada sesión es un
piso de un edificio.

Uso típico:
    from core.workspace_tracker import SessionTracker, SessionInfo
    tracker = SessionTracker()
    tracker.register_session("agente_1", "investigación", "web_search")
    sessions = tracker.list_sessions()
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class SessionInfo:
    """Información de una sesión activa."""

    session_id: str
    name: str
    status: str = "active"  # active, idle, blocked, completed
    current_task: Optional[str] = None
    start_time: float = field(default_factory=time.time)
    last_activity: float = field(default_factory=time.time)
    metadata: Dict[str, Any] = field(default_factory=dict)


class SessionTracker:
    """
    Rastrea sesiones activas en el sistema Eris.

    Permite registrar, actualizar y consultar sesiones activas,
    similar al concepto de "tower" de Gentle Shell donde cada sesión
    es un piso de un edificio con su estado actual.

    Uso típico:
        tracker = SessionTracker()
        tracker.register_session("agente_1", "investigación", "web_search")
        sessions = tracker.list_sessions()
    """

    def __init__(self) -> None:
        self._sessions: Dict[str, SessionInfo] = {}
        self._lock = __import__("threading").RLock()

    def register_session(
        self,
        session_id: str,
        name: str,
        current_task: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> SessionInfo:
        """
        Registra una nueva sesión.

        Parámetros:
            session_id: Identificador único de la sesión
            name: Nombre descriptivo de la sesión
            current_task: Tarea actual que está ejecutando
            metadata: Metadatos adicionales

        Devuelve:
            El objeto SessionInfo creado
        """
        session = SessionInfo(
            session_id=session_id,
            name=name,
            current_task=current_task,
            metadata=metadata or {},
        )
        with self._lock:
            self._sessions[session_id] = session
        return session

    def get_session(self, session_id: str) -> Optional[SessionInfo]:
        """Devuelve una sesión por su ID."""
        with self._lock:
            return self._sessions.get(session_id)

    def list_sessions(self) -> List[SessionInfo]:
        """Devuelve todas las sesiones registradas."""
        with self._lock:
            return list(self._sessions.values())

    def get_active_sessions(self) -> List[SessionInfo]:
        """Devuelve solo las sesiones activas."""
        with self._lock:
            return [s for s in self._sessions.values() if s.status == "active"]

    def update_session(
        self,
        session_id: str,
        *,
        current_task: Optional[str] = None,
        status: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """
        Actualiza el estado de una sesión.

        Parámetros:
            session_id: ID de la sesión
            current_task: Nueva tarea actual
            status: Nuevo estado (active, idle, blocked, completed)
            metadata: Metadatos adicionales a fusionar

        Devuelve:
            True si la sesión se actualizó, False si no existe
        """
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            if current_task is not None:
                session.current_task = current_task
            if status is not None:
                session.status = status
            if metadata is not None:
                session.metadata.update(metadata)
            session.last_activity = time.time()
            return True

    def remove_session(self, session_id: str) -> bool:
        """Elimina una sesión del rastreador."""
        with self._lock:
            if session_id in self._sessions:
                del self._sessions[session_id]
                return True
            return False

    def get_stats(self) -> dict:
        """Devuelve estadísticas de las sesiones."""
        with self._lock:
            total = len(self._sessions)
            active = sum(1 for s in self._sessions.values() if s.status == "active")
            idle = sum(1 for s in self._sessions.values() if s.status == "idle")
            blocked = sum(1 for s in self._sessions.values() if s.status == "blocked")
            completed = sum(1 for s in self._sessions.values() if s.status == "completed")
            return {
                "total": total,
                "active": active,
                "idle": idle,
                "blocked": blocked,
                "completed": completed,
            }

    def clear(self) -> None:
        """Elimina todas las sesiones."""
        with self._lock:
            self._sessions.clear()


__all__ = ["SessionInfo", "SessionTracker"]
