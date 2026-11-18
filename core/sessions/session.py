"""
core/sessions/session.py — Gestión de sesiones de usuario para ERIS.

Proporciona sesiones con estado persistente, metadatos, expiración
automática y compresión de contexto.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class Session:
    """Una sesión de usuario con estado y metadatos."""

    session_id: str
    user_id: str
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    expires_at: Optional[float] = None
    data: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    compressed: bool = False
    compression_ratio: float = 1.0

    def is_expired(self) -> bool:
        """Devuelve True si la sesión ha expirado."""
        if self.expires_at is None:
            return False
        return time.time() > self.expires_at

    def touch(self) -> None:
        """Actualiza el tiempo de último acceso."""
        self.last_accessed = time.time()

    def set(self, key: str, value: Any) -> None:
        """Establece un valor en los datos de la sesión."""
        self.data[key] = value
        self.touch()

    def get(self, key: str, default: Any = None) -> Any:
        """Obtiene un valor de los datos de la sesión."""
        self.touch()
        return self.data.get(key, default)

    def delete(self, key: str) -> bool:
        """Elimina una clave de los datos de la sesión."""
        if key in self.data:
            del self.data[key]
            self.touch()
            return True
        return False

    def to_dict(self) -> dict[str, Any]:
        """Serializa la sesión a un diccionario."""
        return {
            "session_id": self.session_id,
            "user_id": self.user_id,
            "created_at": self.created_at,
            "last_accessed": self.last_accessed,
            "expires_at": self.expires_at,
            "data": self.data,
            "metadata": self.metadata,
            "compressed": self.compressed,
            "compression_ratio": self.compression_ratio,
        }


class SessionManager:
    """
    Gestor de sesiones de usuario.

    Opera en memoria con opcional persistencia en disco. Gestiona
    creación, obtención, expiración y compresión de sesiones.
    """

    def __init__(
        self,
        default_ttl_seconds: int = 3600,
        max_sessions: int = 10000,
        compression_enabled: bool = True,
    ) -> None:
        self.default_ttl_seconds = default_ttl_seconds
        self.max_sessions = max_sessions
        self.compression_enabled = compression_enabled
        self._sessions: dict[str, Session] = {}
        self._user_sessions: dict[str, set[str]] = {}  # user_id -> session_ids
        self._lock = __import__("threading").RLock()

    def create_session(
        self,
        user_id: str,
        ttl_seconds: Optional[int] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> Session:
        """Crea una nueva sesión para un usuario."""
        with self._lock:
            # Limpiar sesiones expiradas si estamos cerca del límite
            if len(self._sessions) >= self.max_sessions:
                self._evict_expired()

            session_id = str(uuid.uuid4())[:16]
            ttl = ttl_seconds or self.default_ttl_seconds
            expires_at = time.time() + ttl if ttl > 0 else None

            session = Session(
                session_id=session_id,
                user_id=user_id,
                expires_at=expires_at,
                metadata=metadata or {},
            )
            self._sessions[session_id] = session
            self._user_sessions.setdefault(user_id, set()).add(session_id)
            return session

    def get_session(self, session_id: str) -> Optional[Session]:
        """Obtiene una sesión por su ID (la marca como accedida)."""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return None
            if session.is_expired():
                del self._sessions[session_id]
                self._remove_user_session(session.user_id, session_id)
                return None
            session.touch()
            return session

    def get_user_sessions(self, user_id: str) -> list[Session]:
        """Devuelve todas las sesiones activas de un usuario."""
        with self._lock:
            session_ids = self._user_sessions.get(user_id, set())
            sessions = []
            for sid in list(session_ids):
                session = self._sessions.get(sid)
                if session and not session.is_expired():
                    sessions.append(session)
                else:
                    self._remove_user_session(user_id, sid)
            return sessions

    def delete_session(self, session_id: str) -> bool:
        """Elimina una sesión."""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return False
            self._remove_user_session(session.user_id, session_id)
            del self._sessions[session_id]
            return True

    def compress_session(self, session_id: str) -> bool:
        """
        Comprime los datos de una sesión para ahorrar memoria.

        En esta implementación, la compresión elimina datos antiguos y
        marca la sesión como comprimida.
        """
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None or session.compressed:
                return False

            original_size = len(str(session.data))
            # Simular compresión: mantener solo las últimas claves
            if len(session.data) > 10:
                keys = list(session.data.keys())
                # Mantener las 5 últimas
                for key in keys[:-5]:
                    del session.data[key]
                session.compressed = True
                session.compression_ratio = round(len(str(session.data)) / max(original_size, 1), 2)
            return True

    def cleanup_expired(self) -> int:
        """Elimina todas las sesiones expiradas y devuelve la cantidad eliminada."""
        with self._lock:
            expired = [
                sid for sid, s in self._sessions.items() if s.is_expired()
            ]
            for sid in expired:
                session = self._sessions[sid]
                self._remove_user_session(session.user_id, sid)
                del self._sessions[sid]
            return len(expired)

    def _evict_expired(self) -> None:
        """Elimina sesiones expiradas para liberar espacio."""
        self.cleanup_expired()

    def _remove_user_session(self, user_id: str, session_id: str) -> None:
        """Elimina una sesión del índice de usuario."""
        if user_id in self._user_sessions:
            self._user_sessions[user_id].discard(session_id)
            if not self._user_sessions[user_id]:
                del self._user_sessions[user_id]

    def get_stats(self) -> dict[str, Any]:
        """Devuelve estadísticas del gestor de sesiones."""
        with self._lock:
            return {
                "total_sessions": len(self._sessions),
                "total_users": len(self._user_sessions),
                "compression_enabled": self.compression_enabled,
                "default_ttl_seconds": self.default_ttl_seconds,
            }


__all__ = ["Session", "SessionManager"]
