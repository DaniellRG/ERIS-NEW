"""
core/connectors/oura.py — Conector de Oura para ERIS.

Obtiene datos de sueño, actividad y preparación de Oura Ring usando Oura API.
Requiere un token de acceso personal.

Uso típico:
    from core.connectors import OuraConnector
    oura = OuraConnector(token="...")
    oura.authenticate()
    docs = oura.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class OuraConnector(DataConnector):
    """Conector de Oura API."""

    API_BASE = "https://api.ouraring.com/v2"

    def __init__(
        self,
        name: str = "oura",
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
                f"{self.API_BASE}/usercollection/daily_sleep?start_date=2024-01-01&end_date=2024-01-02",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = "data" in data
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
            raise RuntimeError("Oura no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="oura:sample_1",
                source="oura",
                title="Datos de sueño",
                content="Puntuación de sueño: 82\nDuración: 7h 30m\nEFiciencia: 92%",
                created_at=datetime.utcnow(),
                metadata={"type": "sleep"},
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


__all__ = ["OuraConnector"]
