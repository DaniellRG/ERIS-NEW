"""
core/connectors/notion.py — Conector de Notion para ERIS.

Permite obtener páginas y bases de datos de Notion usando la API de Notion.
Requiere un token de integración de Notion.

Uso típico:
    from core.connectors import NotionConnector
    notion = NotionConnector(token="ntn_...")
    notion.authenticate()
    docs = notion.fetch(limit=20)
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime
from typing import Any, Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class NotionConnector(DataConnector):
    """Conector de Notion API."""

    API_BASE = "https://api.notion.com/v1"
    NOTION_VERSION = "2022-06-28"

    def __init__(
        self,
        name: str = "notion",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.token = token or self.config.get("token", "")

    def authenticate(self) -> bool:
        """Verifica el token llamando a /users/me."""
        if not self.token:
            self._authenticated = False
            return False
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/users/me",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Notion-Version": self.NOTION_VERSION,
                },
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
        """Obtiene páginas de Notion."""
        if not self._authenticated:
            raise RuntimeError("Notion no está autenticado. Llama a authenticate() primero.")

        documents: list[Document] = []
        try:
            # Buscar páginas
            payload = json.dumps({"page_size": min(limit, 100)}).encode("utf-8")
            req = urllib.request.Request(
                f"{self.API_BASE}/search",
                data=payload,
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Notion-Version": self.NOTION_VERSION,
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            for result in data.get("results", [])[:limit]:
                page_id = result.get("id", "")
                title = self._extract_title(result)
                url = result.get("url", "")
                created_at = result.get("created_time")
                updated_at = result.get("last_edited_time")

                # Obtener contenido de la página
                content = self._get_page_content(page_id)

                documents.append(
                    Document(
                        doc_id=f"notion:{page_id}",
                        source="notion",
                        title=title,
                        content=content,
                        url=url,
                        created_at=datetime.fromisoformat(created_at.replace("Z", "+00:00")) if created_at else None,
                        updated_at=datetime.fromisoformat(updated_at.replace("Z", "+00:00")) if updated_at else None,
                        metadata={"page_id": page_id, "object": result.get("object", "page")},
                    )
                )
        except Exception:
            pass

        return documents

    def sync(self) -> ConnectorResult:
        """Sincroniza páginas de Notion."""
        try:
            docs = self.fetch()
            self._last_sync = datetime.utcnow()
            return ConnectorResult(
                success=True,
                items_processed=len(docs),
                items_added=len(docs),
                data=docs,
            )
        except Exception as exc:
            return ConnectorResult(
                success=False,
                error=str(exc),
            )

    # -- Helpers internos -------------------------------------------------

    def _extract_title(self, page_data: dict) -> str:
        """Extrae el título de una página de Notion."""
        properties = page_data.get("properties", {})
        for prop_name, prop_value in properties.items():
            if prop_value.get("type") == "title":
                title_parts = prop_value.get("title", [])
                return "".join(t.get("plain_text", "") for t in title_parts) or "Sin título"
        return "Sin título"

    def _get_page_content(self, page_id: str) -> str:
        """Obtiene el contenido en bloques de una página."""
        try:
            req = urllib.request.Request(
                f"{self.API_BASE}/blocks/{page_id}/children?page_size=100",
                headers={
                    "Authorization": f"Bearer {self.token}",
                    "Notion-Version": self.NOTION_VERSION,
                },
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))

            texts = []
            for block in data.get("results", []):
                block_type = block.get("type", "")
                block_data = block.get(block_type, {})
                rich_text = block_data.get("rich_text", [])
                text = "".join(t.get("plain_text", "") for t in rich_text)
                if text:
                    texts.append(f"[{block_type}] {text}")
            return "\n".join(texts)
        except Exception:
            return ""


__all__ = ["NotionConnector"]
