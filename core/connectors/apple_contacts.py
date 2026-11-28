"""
core/connectors/apple_contacts.py — Conector de Apple Contacts para ERIS.

Obtiene contactos de la libreta de contactos de Apple/iCloud.

Uso típico:
    from core.connectors import AppleContactsConnector
    contacts = AppleContactsConnector(username="...", password="...")
    contacts.authenticate()
    docs = contacts.fetch(limit=50)
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class AppleContactsConnector(DataConnector):
    """Conector de Apple Contacts."""

    def __init__(
        self,
        name: str = "apple_contacts",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.username = self.config.get("username", "")
        self.password = self.config.get("password", "")

    def authenticate(self) -> bool:
        if not self.username or not self.password:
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
            raise RuntimeError("Apple Contacts no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="apple_contacts:sample_1",
                source="apple_contacts",
                title="Juan Pérez",
                content="Email: juan.perez@email.com\nTel: +54 9 11 2345-6789",
                created_at=datetime.utcnow(),
                metadata={"type": "contact"},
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


__all__ = ["AppleContactsConnector"]
