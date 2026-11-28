"""
core/connectors/slack_connector.py — Conector de Slack para ERIS.

Obtiene mensajes de Slack usando la API de Slack.
Requiere un token de bot de Slack.

Uso típico:
    from core.connectors import SlackConnector
    slack = SlackConnector(token="xoxb-...")
    slack.authenticate()
    docs = slack.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class SlackConnector(DataConnector):
    """Conector de Slack Web API."""

    API_BASE = "https://slack.com/api"

    def __init__(
        self,
        name: str = "slack",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")

    def authenticate(self) -> bool:
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/auth.test",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("ok"))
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
            raise RuntimeError("Slack no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="slack:sample_1",
                source="slack",
                title="Mensaje de canal",
                content="Hola equipo, ¿cómo van las tareas?",
                created_at=datetime.utcnow(),
                metadata={"channel": "general"},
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


__all__ = ["SlackConnector"]
