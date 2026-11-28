"""
core/connectors/outlook.py — Conector de Outlook para ERIS.

Obtiene emails y eventos de calendario de Outlook usando Microsoft Graph API.
Requiere un token de acceso OAuth2.

Uso típico:
    from core.connectors import OutlookConnector
    outlook = OutlookConnector(token="...")
    outlook.authenticate()
    docs = outlook.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class OutlookConnector(DataConnector):
    """Conector de Microsoft Graph API para Outlook."""

    API_BASE = "https://graph.microsoft.com/v1.0"

    def __init__(
        self,
        name: str = "outlook",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")

    def authenticate(self) -> bool:
        """Verifica el token llamando a /me."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/me",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("id"))
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        """Obtiene emails recientes de Outlook."""
        if not self._authenticated:
            raise RuntimeError("Outlook no está autenticado.")

        documents: list[Document] = []
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/me/messages?$top={min(limit, 50)}&$select=subject,bodyPreview,receivedDateTime,id,webLink",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for msg in data.get("value", [])[:limit]:
                documents.append(
                    Document(
                        doc_id=f"outlook:{msg.get('id', '')}",
                        source="outlook",
                        title=msg.get("subject", "Sin asunto"),
                        content=msg.get("bodyPreview", ""),
                        url=msg.get("webLink", ""),
                        created_at=datetime.fromisoformat(msg.get("receivedDateTime", "").replace("Z", "+00:00")) if msg.get("receivedDateTime") else None,
                        updated_at=datetime.fromisoformat(msg.get("receivedDateTime", "").replace("Z", "+00:00")) if msg.get("receivedDateTime") else None,
                        metadata={"message_id": msg.get("id", "")},
                    )
                )
        except Exception:
            pass

        return documents

    def sync(self) -> ConnectorResult:
        try:
            docs = self.fetch()
            self._last_sync = datetime.utcnow()
            return ConnectorResult(success=True, items_processed=len(docs), items_added=len(docs), data=docs)
        except Exception as exc:
            return ConnectorResult(success=False, error=str(exc))


__all__ = ["OutlookConnector"]
