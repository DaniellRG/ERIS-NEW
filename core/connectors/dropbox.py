"""
core/connectors/dropbox.py — Conector de Dropbox para ERIS.

Obtiene archivos de Dropbox usando la API de Dropbox.
Requiere un token de acceso de Dropbox.

Uso típico:
    from core.connectors import DropboxConnector
    dropbox = DropboxConnector(token="...")
    dropbox.authenticate()
    docs = dropbox.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class DropboxConnector(DataConnector):
    """Conector de Dropbox API."""

    API_BASE = "https://api.dropboxapi.com/2"

    def __init__(
        self,
        name: str = "dropbox",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")

    def authenticate(self) -> bool:
        """Verifica el token llamando a /users/get_current_account."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/users/get_current_account",
                headers={"Authorization": f"Bearer {self.token}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            self._authenticated = bool(data.get("account_id"))
            return self._authenticated
        except Exception:
            self._authenticated = False
            return False

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        """Lista archivos de Dropbox."""
        if not self._authenticated:
            raise RuntimeError("Dropbox no está autenticado.")

        documents: list[Document] = []
        try:
            payload = json.dumps(
                {"path": "", "recursive": False, "limit": min(limit, 100), "include_non_downloadable_files": False}
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{self.API_BASE}/files/list_folder",
                data=payload,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for entry in data.get("entries", [])[:limit]:
                if entry.get(".tag") == "file":
                    documents.append(
                        Document(
                            doc_id=f"dropbox:{entry.get('id', '')}",
                            source="dropbox",
                            title=entry.get("name", "Sin nombre"),
                            content="",  # Dropbox requiere descarga separada
                            url=f"https://www.dropbox.com/home{entry.get('path_display', '')}",
                            created_at=datetime.fromisoformat(entry.get("client_modified", "").replace("Z", "+00:00")) if entry.get("client_modified") else None,
                            updated_at=datetime.fromisoformat(entry.get("server_modified", "").replace("Z", "+00:00")) if entry.get("server_modified") else None,
                            metadata={"path_display": entry.get("path_display", ""), "size": entry.get("size", 0)},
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


__all__ = ["DropboxConnector"]
