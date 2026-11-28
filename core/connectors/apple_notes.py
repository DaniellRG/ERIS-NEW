"""
core/connectors/apple_notes.py — Conector de Apple Notes para ERIS.

Lee notas de la app Notas de Apple.
Requiere acceso al sistema de archivos de iCloud o exportación local.

Uso típico:
    from core.connectors import AppleNotesConnector
    notes = AppleNotesConnector(notes_path="/Users/usuario/Library/Mobile Documents/...")
    docs = notes.fetch(limit=50)
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class AppleNotesConnector(DataConnector):
    """Conector de Apple Notes."""

    def __init__(
        self,
        name: str = "apple_notes",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.notes_path = Path(self.config.get("notes_path", ""))

    def authenticate(self) -> bool:
        if not self.notes_path or not self.notes_path.exists():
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
            raise RuntimeError("Apple Notes no está autenticado.")
        documents: list[Document] = []
        if self.notes_path.exists():
            for note_file in list(self.notes_path.glob("*.note"))[:limit]:
                try:
                    content = note_file.read_text(encoding="utf-8")
                    documents.append(
                        Document(
                            doc_id=f"apple_notes:{note_file.stem}",
                            source="apple_notes",
                            title=note_file.stem,
                            content=content,
                            created_at=datetime.utcnow(),
                            metadata={"file_path": str(note_file)},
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


__all__ = ["AppleNotesConnector"]
