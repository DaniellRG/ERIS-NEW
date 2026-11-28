"""
core/connectors/strava.py — Conector de Strava para ERIS.

Obtiene actividades de Strava usando Strava API v3.
Requiere un token de acceso OAuth2.

Uso típico:
    from core.connectors import StravaConnector
    strava = StravaConnector(token="...")
    strava.authenticate()
    docs = strava.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class StravaConnector(DataConnector):
    """Conector de Strava API v3."""

    API_BASE = "https://www.strava.com/api/v3"

    def __init__(
        self,
        name: str = "strava",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")

    def authenticate(self) -> bool:
        """Verifica el token llamando a /athlete."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/athlete",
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
        """Obtiene actividades recientes de Strava."""
        if not self._authenticated:
            raise RuntimeError("Strava no está autenticado.")

        documents: list[Document] = []
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/athlete/activities?per_page={min(limit, 50)}",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for activity in data[:limit]:
                documents.append(
                    Document(
                        doc_id=f"strava:{activity.get('id', '')}",
                        source="strava",
                        title=activity.get("name", "Sin título"),
                        content=f"{activity.get('type', '')} - {activity.get('distance', 0)}m - {activity.get('moving_time', 0)}s",
                        url=f"https://www.strava.com/activities/{activity.get('id', '')}",
                        created_at=datetime.fromisoformat(activity.get("start_date", "").replace("Z", "+00:00")) if activity.get("start_date") else None,
                        metadata={"activity_id": activity.get("id", ""), "type": activity.get("type", ""), "distance": activity.get("distance", 0)},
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


__all__ = ["StravaConnector"]
