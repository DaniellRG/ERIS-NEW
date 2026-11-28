"""
core/connectors/obsidian.py — Conector de Obsidian para ERIS.

Lee archivos Markdown de un vault de Obsidian local.
Requiere la ruta al directorio del vault.

Uso típico:
    from core.connectors import ObsidianConnector
    obsidian = ObsidianConnector(vault_path="/Users/usuario/Obsidian/Vault")
    docs = obsidian.fetch(limit=50)
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from core.connectors.base import ConnectorResult, DataConnector, Document


class ObsidianConnector(DataConnector):
    """Conector de Obsidian (archivos Markdown locales)."""

    def __init__(
        self,
        name: str = "obsidian",
        token: Optional[str] = None,
        config: Optional[dict] = None,
    ) -> None:
        super().__init__(name=name, config=config)
        self.vault_path = Path(self.config.get("vault_path", ""))

    def authenticate(self) -> bool:
        """Verifica que el vault exista."""
        if not self.vault_path or not self.vault_path.exists():
            self._authenticated = False
            return False
        self._authenticated = True
        return True

    def fetch(
        self,
        limit: int = 50,
        since: Optional[datetime] = None,
    ) -> list[Document]:
        """Lee archivos Markdown del vault."""
        if not self._authenticated:
            raise RuntimeError("Obsidian no está autenticado. Verifica vault_path.")

        documents: list[Document] = []
        if not self.vault_path.exists():
            return documents

        md_files = list(self.vault_path.rglob("*.md"))[:limit]
        for md_file in md_files:
            try:
                content = md_file.read_text(encoding="utf-8")
                stat = md_file.stat()
                documents.append(
                    Document(
                        doc_id=f"obsidian:{md_file.relative_to(self.vault_path).as_posix()}",
                        source="obsidian",
                        title=md_file.stem,
                        content=content,
                        url=str(md_file),
                        created_at=datetime.fromtimestamp(stat.st_ctime),
                        updated_at=datetime.fromtimestamp(stat.st_mtime),
                        metadata={
                            "file_path": str(md_file),
                            "relative_path": md_file.relative_to(self.vault_path).as_posix(),
                            "size": stat.st_size,
                        },
                    )
                )
            except Exception:
                pass

        return documents

    def sync(self) -> ConnectorResult:
        """Sincroniza archivos del vault."""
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
            return ConnectorResult(success=False, error=str(exc))


__all__ = ["ObsidianConnector"]
