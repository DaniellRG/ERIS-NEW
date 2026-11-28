"""
core/connectors/github_notifications.py — Conector de notificaciones de GitHub para ERIS.

Obtiene notificaciones de GitHub usando GitHub API v3.
Requiere un token de acceso personal.

Uso típico:
    from core.connectors import GitHubNotificationsConnector
    gh = GitHubNotificationsConnector(token="ghp_...")
    gh.authenticate()
    docs = gh.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class GitHubNotificationsConnector(DataConnector):
    """Conector de GitHub Notifications API."""

    API_BASE = "https://api.github.com"

    def __init__(
        self,
        name: str = "github_notifications",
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
                f"{self.API_BASE}/user",
                headers={"Authorization": f"token {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("login"))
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
            raise RuntimeError("GitHub Notifications no está autenticado.")
        documents: list[Document] = []
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/notifications?per_page={min(limit, 50)}",
                headers={"Authorization": f"token {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for notif in data[:limit]:
                repo = notif.get("repository", {}).get("full_name", "")
                subject = notif.get("subject", {})
                documents.append(
                    Document(
                        doc_id=f"github_notifications:{notif.get('id', '')}",
                        source="github_notifications",
                        title=f"{repo}: {subject.get('title', 'Sin título')}",
                        content=subject.get("title", ""),
                        url=subject.get("url", ""),
                        created_at=datetime.fromisoformat(notif.get("updated_at", "").replace("Z", "+00:00")) if notif.get("updated_at") else None,
                        metadata={"repo": repo, "type": subject.get("type", "")},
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


__all__ = ["GitHubNotificationsConnector"]
