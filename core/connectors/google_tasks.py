"""
core/connectors/google_tasks.py — Conector de Google Tasks para ERIS.

Obtiene tareas de Google Tasks usando Google Tasks API.
Requiere un token de acceso OAuth2.

Uso típico:
    from core.connectors import GoogleTasksConnector
    tasks = GoogleTasksConnector(token="...")
    tasks.authenticate()
    docs = tasks.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class GoogleTasksConnector(DataConnector):
    """Conector de Google Tasks API."""

    API_BASE = "https://tasks.googleapis.com/v1"

    def __init__(
        self,
        name: str = "google_tasks",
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
                f"{self.API_BASE}/users/@me/lists",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = "items" in data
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
            raise RuntimeError("Google Tasks no está autenticado.")
        documents: list[Document] = []
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/users/@me/lists/@default/tasks?maxResults={min(limit, 50)}",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for task in data.get("items", [])[:limit]:
                documents.append(
                    Document(
                        doc_id=f"google_tasks:{task.get('id', '')}",
                        source="google_tasks",
                        title=task.get("title", "Sin título"),
                        content=task.get("notes", ""),
                        created_at=datetime.fromisoformat(task.get("created", "").replace("Z", "+00:00")) if task.get("created") else None,
                        updated_at=datetime.fromisoformat(task.get("updated", "").replace("Z", "+00:00")) if task.get("updated") else None,
                        metadata={"task_id": task.get("id", ""), "status": task.get("status", "")},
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


__all__ = ["GoogleTasksConnector"]
