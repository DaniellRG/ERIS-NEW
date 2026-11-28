"""
core/connectors/store.py — Almacén de documentos para RAG.

Almacena documentos completos con sus metadatos y permite recuperación
por ID o por fuente.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class StoredDocument:
    """Documento almacenado."""

    doc_id: str
    source: str
    title: str
    content: str
    url: Optional[str] = None
    metadata: dict = field(default_factory=dict)


class DocumentStore:
    """
    Almacén de documentos para RAG.

    Almacena documentos completos y permite recuperarlos por ID o fuente.
    """

    def __init__(self) -> None:
        self._documents: dict[str, StoredDocument] = {}
        self._by_source: dict[str, list[str]] = {}

    def add(self, document: StoredDocument) -> None:
        """Agrega un documento al almacén."""
        self._documents[document.doc_id] = document
        self._by_source.setdefault(document.source, []).append(document.doc_id)

    def get(self, doc_id: str) -> Optional[StoredDocument]:
        """Devuelve un documento por su ID."""
        return self._documents.get(doc_id)

    def get_by_source(self, source: str) -> list[StoredDocument]:
        """Devuelve todos los documentos de una fuente."""
        return [self._documents[did] for did in self._by_source.get(source, [])]

    def delete(self, doc_id: str) -> bool:
        """Elimina un documento del almacén."""
        doc = self._documents.pop(doc_id, None)
        if doc is None:
            return False
        source_docs = self._by_source.get(doc.source, [])
        if doc_id in source_docs:
            source_docs.remove(doc_id)
        return True

    def count(self) -> int:
        return len(self._documents)

    def count_by_source(self, source: str) -> int:
        return len(self._by_source.get(source, []))

    def list_sources(self) -> list[str]:
        return list(self._by_source.keys())


__all__ = ["DocumentStore", "StoredDocument"]
