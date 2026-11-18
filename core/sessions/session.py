"""
core/sessions/session.py — Gestión de sesiones con SQLite, compresión y decaimiento para ERIS.

Modelo: OpenJarvis core/sessions/session.py. Proporciona sesiones con estado
persistente, expiración automática, compresión de contexto y consolidación
de mensajes antiguos.

Incluye:
- SessionIdentity: identidad anónima de usuario
- SessionMessage: mensaje individual de una sesión
- Session: sesión con estado y metadatos
- SessionStore: almacén SQLite-backed con consolidación y decaimiento
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


@dataclass(slots=True)
class SessionIdentity:
    """Identidad anónima de usuario para una sesión."""

    identity_id: str
    created_at: float
    last_seen: float
    session_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class SessionMessage:
    """Un mensaje individual dentro de una sesión."""

    role: str  # "user" | "assistant" | "system"
    content: str
    channel: str = ""
    timestamp: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Session:
    """Una sesión de usuario con estado, metadatos y expiración."""

    session_id: str
    user_id: str
    created_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    expires_at: Optional[float] = None
    data: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)
    messages: List[SessionMessage] = field(default_factory=list)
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

    def add_message(self, role: str, content: str, channel: str = "") -> None:
        """Agrega un mensaje a la sesión."""
        self.messages.append(
            SessionMessage(
                role=role,
                content=content,
                channel=channel,
                timestamp=time.time(),
            )
        )
        self.touch()

    def to_dict(self) -> Dict[str, Any]:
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
            "messages": [
                {
                    "role": m.role,
                    "content": m.content,
                    "channel": m.channel,
                    "timestamp": m.timestamp,
                    "metadata": m.metadata,
                }
                for m in self.messages
            ],
        }


class SessionStore:
    """Almacén de sesiones SQLite-backed con consolidación y decaimiento.

    Almacena sesiones en una base de datos SQLite y permite:
    - Crear, obtener, eliminar sesiones
    - Comprimir sesiones para ahorrar memoria
    - Eliminar sesiones expiradas automáticamente
    """

    def __init__(
        self,
        db_path: Union[str, Path] = "data/sessions.db",
        default_ttl_seconds: int = 3600,
        max_sessions: int = 10000,
        compression_enabled: bool = True,
        consolidation_threshold: int = 100,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.default_ttl_seconds = default_ttl_seconds
        self.max_sessions = max_sessions
        self.compression_enabled = compression_enabled
        self.consolidation_threshold = consolidation_threshold
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=False, timeout=30.0
        )
        self._conn.execute("PRAGMA busy_timeout = 30000")
        self._create_tables()

    def _create_tables(self) -> None:
        """Crea las tablas de sesiones si no existen."""
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id    TEXT PRIMARY KEY,
                user_id       TEXT NOT NULL,
                created_at    REAL,
                last_accessed REAL,
                expires_at    REAL,
                data          TEXT DEFAULT '{}',
                metadata      TEXT DEFAULT '{}',
                compressed    INTEGER DEFAULT 0,
                compression_ratio REAL DEFAULT 1.0
            );
            CREATE TABLE IF NOT EXISTS session_messages (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id  TEXT NOT NULL,
                role        TEXT NOT NULL,
                content     TEXT NOT NULL,
                channel     TEXT DEFAULT '',
                timestamp   REAL,
                metadata    TEXT DEFAULT '{}',
                FOREIGN KEY (session_id) REFERENCES sessions(session_id)
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_user
                ON sessions(user_id);
            CREATE INDEX IF NOT EXISTS idx_sessions_last_accessed
                ON sessions(last_accessed);
            CREATE INDEX IF NOT EXISTS idx_messages_session
                ON session_messages(session_id);
        """
        )
        self._conn.commit()

    def create_session(
        self,
        user_id: str,
        ttl_seconds: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Session:
        """Crea una nueva sesión para un usuario."""
        with self._lock:
            # Limpiar sesiones expiradas si estamos cerca del límite
            if self.count() >= self.max_sessions:
                self.cleanup_expired()

            session_id = str(uuid.uuid4())[:16]
            ttl = ttl_seconds or self.default_ttl_seconds
            expires_at = time.time() + ttl if ttl > 0 else None
            now = time.time()

            self._conn.execute(
                """
                INSERT INTO sessions
                    (session_id, user_id, created_at, last_accessed,
                     expires_at, data, metadata, compressed, compression_ratio)
                VALUES (?, ?, ?, ?, ?, ?, ?, 0, 1.0)
                """,
                (
                    session_id,
                    user_id,
                    now,
                    now,
                    expires_at,
                    json.dumps({}),
                    json.dumps(metadata or {}),
                ),
            )
            self._conn.commit()

            return Session(
                session_id=session_id,
                user_id=user_id,
                created_at=now,
                last_accessed=now,
                expires_at=expires_at,
                data={},
                metadata=metadata or {},
            )

    def get_session(self, session_id: str) -> Optional[Session]:
        """Obtiene una sesión por su ID (la marca como accedida)."""
        with self._lock:
            row = self._conn.execute(
                """
                SELECT session_id, user_id, created_at, last_accessed,
                       expires_at, data, metadata, compressed, compression_ratio
                FROM sessions WHERE session_id = ?
                """,
                (session_id,),
            ).fetchone()

            if row is None:
                return None

            session_id_db, user_id, created_at, last_accessed, expires_at, data_json, metadata_json, compressed, compression_ratio = row

            if expires_at is not None and time.time() > expires_at:
                self.delete_session(session_id)
                return None

            # Actualizar último acceso
            self._conn.execute(
                "UPDATE sessions SET last_accessed = ? WHERE session_id = ?",
                (time.time(), session_id),
            )
            self._conn.commit()

            data = json.loads(data_json) if data_json else {}
            metadata = json.loads(metadata_json) if metadata_json else {}

            messages = self._load_messages(session_id)

            return Session(
                session_id=session_id,
                user_id=user_id,
                created_at=created_at,
                last_accessed=last_accessed,
                expires_at=expires_at,
                data=data,
                metadata=metadata,
                messages=messages,
                compressed=bool(compressed),
                compression_ratio=compression_ratio,
            )

    def delete_session(self, session_id: str) -> bool:
        """Elimina una sesión y sus mensajes."""
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                (session_id,),
            )
            self._conn.execute(
                "DELETE FROM session_messages WHERE session_id = ?",
                (session_id,),
            )
            self._conn.commit()
            return cursor.rowcount > 0

    def compress_session(self, session_id: str) -> bool:
        """Comprime los mensajes de una sesión para ahorrar memoria."""
        with self._lock:
            session = self.get_session(session_id)
            if session is None or session.compressed:
                return False

            original_size = len(json.dumps(session.messages))
            if len(session.messages) > 10:
                # Mantener los últimos 5 mensajes
                session.messages = session.messages[-5:]
                session.compressed = True
                session.compression_ratio = round(
                    len(json.dumps(session.messages)) / max(original_size, 1), 2
                )

            # Guardar cambios
            self._conn.execute(
                """
                UPDATE sessions
                SET compressed = 1, compression_ratio = ?, data = ?
                WHERE session_id = ?
                """,
                (
                    session.compression_ratio,
                    json.dumps(session.data),
                    session_id,
                ),
            )
            # Reemplazar mensajes
            self._conn.execute(
                "DELETE FROM session_messages WHERE session_id = ?",
                (session_id,),
            )
            for msg in session.messages:
                self._conn.execute(
                    """
                    INSERT INTO session_messages
                        (session_id, role, content, channel, timestamp, metadata)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        msg.role,
                        msg.content,
                        msg.channel,
                        msg.timestamp,
                        json.dumps(msg.metadata),
                    ),
                )
            self._conn.commit()
            return True

    def cleanup_expired(self) -> int:
        """Elimina todas las sesiones expiradas y devuelve la cantidad eliminada."""
        with self._lock:
            now = time.time()
            cursor = self._conn.execute(
                "SELECT session_id FROM sessions WHERE expires_at IS NOT NULL AND expires_at < ?",
                (now,),
            )
            expired_ids = [row[0] for row in cursor.fetchall()]

            for sid in expired_ids:
                self.delete_session(sid)

            return len(expired_ids)

    def count(self) -> int:
        """Devuelve la cantidad total de sesiones."""
        row = self._conn.execute("SELECT COUNT(*) FROM sessions").fetchone()
        return row[0] if row else 0

    def get_stats(self) -> Dict[str, Any]:
        """Devuelve estadísticas del almacén de sesiones."""
        with self._lock:
            total = self.count()
            compressed = self._conn.execute(
                "SELECT COUNT(*) FROM sessions WHERE compressed = 1"
            ).fetchone()[0]
            return {
                "total_sessions": total,
                "compressed_sessions": compressed,
                "compression_enabled": self.compression_enabled,
                "default_ttl_seconds": self.default_ttl_seconds,
                "max_sessions": self.max_sessions,
            }

    def _load_messages(self, session_id: str) -> List[SessionMessage]:
        """Carga los mensajes de una sesión."""
        rows = self._conn.execute(
            """
            SELECT role, content, channel, timestamp, metadata
            FROM session_messages
            WHERE session_id = ?
            ORDER BY timestamp
            """,
            (session_id,),
        ).fetchall()

        return [
            SessionMessage(
                role=row[0],
                content=row[1],
                channel=row[2] or "",
                timestamp=row[3] or 0.0,
                metadata=json.loads(row[4]) if row[4] else {},
            )
            for row in rows
        ]

    def close(self) -> None:
        """Cierra la conexión a la base de datos."""
        self._conn.close()


__all__ = ["Session", "SessionIdentity", "SessionMessage", "SessionStore"]
