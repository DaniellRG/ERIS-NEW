"""
core/connectors/hackernews.py — Conector de HackerNews para ERIS.

Obtiene historias de HackerNews usando la API oficial.
No requiere autenticación.

Uso típico:
    from core.connectors import HackerNewsConnector
    hn = HackerNewsConnector()
    docs = hn.fetch(limit=50)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class HackerNewsConnector(DataConnector):
    """Conector de HackerNews API."""

    API_BASE = "https://hacker-news.firebaseio.com/v0"

    def authenticate(self) -> bool:
        self._authenticated = True
        return True

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        documents: list[Document] = []
        try:
            # Obtener IDs de historias principales
            req = urllib.request.Request(f"{self.API_BASE}/topstories.json")
            with urllib.request.urlopen(req, timeout=30) as resp:
                story_ids = json.loads(resp.read().decode("utf-8"))

            for story_id in story_ids[:limit]:
                item_req = urllib.request.Request(f"{self.API_BASE}/item/{story_id}.json")
                with urllib.request.urlopen(item_req, timeout=10) as item_resp:
                    item = json.loads(item_resp.read().decode("utf-8"))
                if item:
                    documents.append(
                        Document(
                            doc_id=f"hackernews:{story_id}",
                            source="hackernews",
                            title=item.get("title", "Sin título"),
                            content=item.get("text", ""),
                            url=item.get("url", f"https://news.ycombinator.com/item?id={story_id}"),
                            created_at=datetime.fromtimestamp(item.get("time", 0)),
                            metadata={"score": item.get("score", 0), "by": item.get("by", "")},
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


__all__ = ["HackerNewsConnector"]
