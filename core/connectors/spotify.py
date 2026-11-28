"""
core/connectors/spotify.py — Conector de Spotify para ERIS.

Obtiene información de reproducción y listas de Spotify usando Spotify Web API.
Requiere un token de acceso OAuth2.

Uso típico:
    from core.connectors import SpotifyConnector
    spotify = SpotifyConnector(token="...")
    spotify.authenticate()
    docs = spotify.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class SpotifyConnector(DataConnector):
    """Conector de Spotify Web API."""

    API_BASE = "https://api.spotify.com/v1"

    def __init__(
        self,
        name: str = "spotify",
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
        """Obtiene canciones guardadas del usuario."""
        if not self._authenticated:
            raise RuntimeError("Spotify no está autenticado.")

        documents: list[Document] = []
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/me/tracks?limit={min(limit, 50)}",
                headers={"Authorization": f"Bearer {self.token}"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for item in data.get("items", [])[:limit]:
                track = item.get("track", {})
                artists = ", ".join(a.get("name", "") for a in track.get("artists", []))
                documents.append(
                    Document(
                        doc_id=f"spotify:{track.get('id', '')}",
                        source="spotify",
                        title=track.get("name", "Sin título"),
                        content=f"Artista: {artists}\nÁlbum: {track.get('album', {}).get('name', '')}",
                        url=track.get("external_urls", {}).get("spotify", ""),
                        created_at=datetime.fromisoformat(item.get("added_at", "").replace("Z", "+00:00")) if item.get("added_at") else None,
                        metadata={"track_id": track.get("id", ""), "artists": artists, "popularity": track.get("popularity", 0)},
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


__all__ = ["SpotifyConnector"]
