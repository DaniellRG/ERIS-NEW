"""
core/security/audit.py — Registro de auditoría de seguridad para ERIS.

Modelo: OpenJarvis security/audit.py. Registra eventos de seguridad en una
base de datos SQLite con cadena de hash Merkle para garantizar la
integridad de los registros.

Uso típico:
    from core.security.audit import AuditLogger
    logger = AuditLogger(db_path="audit.db")
    logger.log(event)
"""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional

from core.security.types import ScanFinding, ScanResult, SecurityEvent, SecurityEventType, ThreatLevel

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class AuditEvent:
    """Un evento de auditoría de seguridad."""

    timestamp: float
    event_type: SecurityEventType
    findings: List[ScanFinding] = field(default_factory=list)
    content_preview: str = ""
    action_taken: str = ""


class AuditLogger:
    """Registra eventos de seguridad en SQLite con cadena de hash Merkle.

    La cadena de hash Merkle permite verificar la integridad de los
    registros de auditoría sin posibilidad de alteración retroactiva.
    """

    def __init__(self, db_path: Union[str, Path] = "audit.db") -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db_lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self._db_path), check_same_thread=False, timeout=30.0
        )
        self._conn.execute("PRAGMA busy_timeout = 30000")
        self._create_tables()

    def _create_tables(self) -> None:
        """Crea las tablas de auditoría si no existen."""
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS security_events (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp      REAL,
                event_type     TEXT,
                findings_json  TEXT,
                content_preview TEXT,
                action_taken   TEXT,
                row_hash       TEXT DEFAULT '',
                prev_hash      TEXT DEFAULT ''
            )
            """
        )
        self._conn.commit()

    def log(self, event: SecurityEvent) -> None:
        """Registra un evento de seguridad con cadena de hash Merkle."""
        findings_json = json.dumps(
            [
                {
                    "pattern_name": f.pattern_name,
                    "matched_text": f.matched_text,
                    "threat_level": f.threat_level.value,
                    "start": f.start,
                    "end": f.end,
                    "description": f.description,
                }
                for f in event.findings
            ]
        )

        with self._db_lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                prev_hash = self._tail_hash()
                hash_input = (
                    f"{prev_hash}|{event.timestamp}|{event.event_type.value}"
                    f"|{findings_json}|{event.content_preview}|{event.action_taken}"
                )
                row_hash = hashlib.sha256(hash_input.encode()).hexdigest()

                self._conn.execute(
                    """
                    INSERT INTO security_events
                        (timestamp, event_type, findings_json,
                         content_preview, action_taken, row_hash, prev_hash)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        event.timestamp,
                        event.event_type.value,
                        findings_json,
                        event.content_preview,
                        event.action_taken,
                        row_hash,
                        prev_hash,
                    ),
                )
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def query(
        self,
        *,
        event_type: Optional[str] = None,
        since: Optional[float] = None,
        limit: int = 100,
    ) -> List[AuditEvent]:
        """Consulta eventos de auditoría con filtros opcionales."""
        sql = (
            "SELECT timestamp, event_type, findings_json,"
            " content_preview, action_taken "
            "FROM security_events WHERE 1=1"
        )
        params: List[Any] = []

        if event_type is not None:
            sql += " AND event_type = ?"
            params.append(event_type)
        if since is not None:
            sql += " AND timestamp >= ?"
            params.append(since)

        sql += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        rows = self._conn.execute(sql, params).fetchall()
        events: List[AuditEvent] = []
        for row in rows:
            ts, etype, findings_json, preview, action = row
            findings_raw = json.loads(findings_json) if findings_json else []
            findings = [
                ScanFinding(
                    pattern_name=f["pattern_name"],
                    matched_text=f["matched_text"],
                    threat_level=ThreatLevel(f["threat_level"]),
                    start=f["start"],
                    end=f["end"],
                    description=f.get("description", ""),
                )
                for f in findings_raw
            ]
            events.append(
                AuditEvent(
                    timestamp=ts,
                    event_type=SecurityEventType(etype),
                    findings=findings,
                    content_preview=preview or "",
                    action_taken=action or "",
                )
            )
        return events

    def _tail_hash(self) -> str:
        """Devuelve el hash de la última fila o cadena vacía."""
        row = self._conn.execute(
            "SELECT row_hash FROM security_events ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return row[0] if row and row[0] else ""

    def verify_chain(self) -> tuple[bool, Optional[int]]:
        """Verifica la integridad de la cadena de hash Merkle.

        Returns:
            (True, None) si la cadena es válida, o
            (False, row_id) si hay un enlace roto.
        """
        rows = self._conn.execute(
            "SELECT id, timestamp, event_type, findings_json,"
            " content_preview, action_taken, row_hash, prev_hash"
            " FROM security_events ORDER BY id"
        ).fetchall()

        expected_prev = ""
        for row in rows:
            rid, ts, etype, fj, preview, action, stored_hash, stored_prev = row
            if not stored_hash:
                continue
            if stored_prev != expected_prev:
                return False, rid
            hash_input = f"{stored_prev}|{ts}|{etype}|{fj}|{preview}|{action}"
            computed = hashlib.sha256(hash_input.encode()).hexdigest()
            if computed != stored_hash:
                return False, rid
            expected_prev = stored_hash

        return True, None

    def count(self) -> int:
        """Devuelve el número total de eventos de auditoría."""
        row = self._conn.execute("SELECT COUNT(*) FROM security_events").fetchone()
        return row[0] if row else 0

    def close(self) -> None:
        """Cierra la conexión a la base de datos."""
        self._conn.close()


# Importar Union para compatibilidad
from typing import Union  # noqa: E402


__all__ = ["AuditLogger", "AuditEvent"]
