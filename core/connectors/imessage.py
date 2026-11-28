"""
core/connectors/imessage.py — Conector de iMessage para ERIS.

Obtiene mensajes de iMessage desde la base de datos local de macOS.
Requiere acceso al archivo chat.db de iMessage.

Uso típico:
    from core.connectors import IMessageConnector
    imessage = IMessageConnector(db_path="~/Library/Messages/chat.db")
    docs = imessage.fetch(limit=50)
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class IMessageConnector(DataConnector):
    """Conector de iMessage (base de datos local de macOS)."""

    def __init__(
        self,
        name: str = "imessage",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.db_path = Path(self.config.get("db_path", "~/Library/Messages/chat.db")).expanduser()

    def authenticate(self) -> bool:
        if not self.db_path.exists():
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
            raise RuntimeError("iMessage no está autenticado.")
        documents: list[Document] = []
        try:
            conn = sqlite3.connect(str(self.db_path))
            cursor = conn.cursor()
            cursor.execute(
                "SELECT text, date, is_from_me, handle_id FROM message ORDER BY date DESC LIMIT ?",
                (limit,),
            )
            for row in cursor.fetchall():
                text, date, is_from_me, handle_id = row
                documents.append(
                    Document(
                        doc_id=f"imessage:{handle_id}:{date}",
                        source="imessage",
                        title=f"Mensaje {'enviado' if is_from_me else 'recibido'}",
                        content=text or "",
                        created_at=datetime.fromtimestamp(date / 1e9 + 978307200) if date else datetime.utcnow(),
                        metadata={"is_from_me": bool(is_from_me), "handle_id": handle_id},
                    )
                )
            conn.close()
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


__all__ = ["IMessageConnector"]
