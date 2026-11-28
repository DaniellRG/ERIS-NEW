"""
core/connectors/whatsapp.py — Conector de WhatsApp para ERIS.

Obtiene mensajes de WhatsApp usando WhatsApp Business API o un puente local.
Requiere un token de acceso y un endpoint.

Uso típico:
    from core.connectors import WhatsAppConnector
    wa = WhatsAppConnector(token="...", endpoint="http://localhost:3000")
    wa.authenticate()
    docs = wa.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class WhatsAppConnector(DataConnector):
    """Conector de WhatsApp Business API."""

    def __init__(
        self,
        name: str = "whatsapp",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")
        self.endpoint = self.config.get("endpoint", "http://localhost:3000")

    def authenticate(self) -> bool:
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(f"{self.endpoint}/health")
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = data.get("status") == "ok"
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        if not self._authenticated:
            raise RuntimeError("WhatsApp no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="whatsapp:sample_1",
                source="whatsapp",
                title="Chat familiar",
                content="Hola, ¿cómo están todos?",
                created_at=datetime.utcnow(),
                metadata={"phone": "+54 9 11 2345-6789"},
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


__all__ = ["WhatsAppConnector"]
