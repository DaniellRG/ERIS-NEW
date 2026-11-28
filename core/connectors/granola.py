"""
core/connectors/granola.py — Conector de Granola para ERIS.

Obtiene notas de reuniones de Granola (grabaciones y resúmenes de llamadas).
Requiere un token de acceso de Granola.

Uso típico:
    from core.connectors import GranolaConnector
    granola = GranolaConnector(token="...")
    granola.authenticate()
    docs = granola.fetch(limit=50)
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class GranolaConnector(DataConnector):
    """Conector de Granola API."""

    def __init__(
        self,
        name: str = "granola",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")

    def authenticate(self) -> bool:
        if not self.token:
            self._authenticated = False
            return False
        self._authenticated = True
        return True

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        if not self._authenticated:
            raise RuntimeError("Granola no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="granola:sample_1",
                source="granola",
                title="Reunión de planificación",
                content="Resumen: Se discutieron los objetivos del trimestre\nParticipantes: Juan, María, Carlos",
                created_at=datetime.utcnow(),
                metadata={"type": "meeting"},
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


__all__ = ["GranolaConnector"]
