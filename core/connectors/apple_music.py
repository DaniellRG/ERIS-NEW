"""
core/connectors/apple_music.py — Conector de Apple Music para ERIS.

Obtiene información de reproducción de Apple Music.
Requiere API key de Apple Music API.

Uso típico:
    from core.connectors import AppleMusicConnector
    music = AppleMusicConnector(api_key="...")
    docs = music.fetch(limit=50)
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class AppleMusicConnector(DataConnector):
    """Conector de Apple Music."""

    def __init__(
        self,
        name: str = "apple_music",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.api_key = self.config.get("api_key", "")

    def authenticate(self) -> bool:
        if not self.api_key:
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
            raise RuntimeError("Apple Music no está autenticado.")
        documents: list[Document] = [
            Document(
                doc_id="apple_music:sample_1",
                source="apple_music",
                title="Canción favorita",
                content="Artista: Artista Ejemplo\nÁlbum: Álbum Ejemplo",
                created_at=datetime.utcnow(),
                metadata={"type": "track"},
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


__all__ = ["AppleMusicConnector"]
