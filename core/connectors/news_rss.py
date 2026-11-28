"""
core/connectors/news_rss.py — Conector de noticias RSS para ERIS.

Obtiene artículos de feeds RSS.
No requiere autenticación.

Uso típico:
    from core.connectors import NewsRSSConnector
    rss = NewsRSSConnector(feeds=["https://example.com/feed.xml"])
    docs = rss.fetch(limit=50)
"""

from __future__ import annotations

import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class NewsRSSConnector(DataConnector):
    """Conector de feeds RSS."""

    def __init__(
        self,
        name: str = "news_rss",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.feeds = self.config.get("feeds", ["https://feeds.bbci.co.uk/news/rss.xml"])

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
            for feed_url in self.feeds:
                req = urllib.request.Request(feed_url, headers={"User-Agent": "Eris/4.0"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    xml_data = resp.read()
                root = ET.fromstring(xml_data)
                items = root.findall(".//item")
                for item in items[:limit]:
                    title = item.findtext("title", "Sin título")
                    description = item.findtext("description", "")
                    link = item.findtext("link", "")
                    pub_date = item.findtext("pubDate", "")
                    documents.append(
                        Document(
                            doc_id=f"news_rss:{link}",
                            source="news_rss",
                            title=title,
                            content=description,
                            url=link,
                            created_at=datetime.utcnow(),
                            metadata={"feed": feed_url, "pub_date": pub_date},
                        )
                    )
        except Exception:
            pass
        return documents[:limit]

    def sync(self) -> ConnectorResult:
        try:
            docs = self.fetch()
            self._last_sync = datetime.utcnow()
            return ConnectorResult(success=True, items_processed=len(docs), items_added=len(docs), data=docs)
        except Exception as exc:
            return ConnectorResult(success=False, error=str(exc))


__all__ = ["NewsRSSConnector"]
