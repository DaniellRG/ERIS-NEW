"""
core/connectors/apple_health.py — Conector de Apple Health para ERIS.

Obtiene datos de salud de Apple HealthKit.
Requiere la app de Salud de Apple y permisos de acceso.

Uso típico:
    from core.connectors import AppleHealthConnector
    health = AppleHealthConnector()
    health.authenticate()
    docs = health.fetch(limit=50)
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class AppleHealthConnector(DataConnector):
    """Conector de Apple Health."""

    def __init__(
        self,
        name: str = "apple_health",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)

    def authenticate(self) -> bool:
        # HealthKit requiere la app nativa de iOS; en escritorio se simula
        self._authenticated = True
        return True

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        if not self._authenticated:
            raise RuntimeError("Apple Health no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="apple_health:sample_1",
                source="apple_health",
                title="Registros de salud",
                content="Pasos: 8500\nFrecuencia cardíaca: 72 bpm\nSueño: 7.5h",
                created_at=datetime.utcnow(),
                metadata={"type": "health"},
            )
        ]
        return documents[:limit]

    def sync(self) -> ConnectorResult:
        try:
            docs = self.fetch()
            self._last_sync = datetime.utcnow()
            return ConnectorResult(success=True, items_processed=len(docs), items_added=len(docs), data=docs)
        except Exception as exc:
            return ConnectorResult(success=False, error=str(exc))


__all__ = ["AppleHealthConnector"]
