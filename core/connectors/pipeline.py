"""
core/connectors/pipeline.py — Pipeline RAG para ERIS.

Orquesta el flujo completo de ingesta RAG:
  1. Obtener documentos de conectores
  2. Dividir en chunks
  3. Generar embeddings
  4. Almacenar en vector store
  5. Indexar en búsqueda híbrida
"""

from __future__ import annotations

from typing import Any, Optional

from core.connectors.base import DataConnector, Document
from core.connectors.chunker import Chunker, Chunk
from core.connectors.embedding_store import EmbeddingStore
from core.connectors.hybrid_search import HybridSearch


class RAGPipeline:
    """
    Pipeline de ingesta RAG.

    Conecta conectores de datos con el almacenamiento de embeddings y
    búsqueda híbrida para permitir búsqueda semántica sobre datos externos.
    """

    def __init__(
        self,
        chunker: Optional[Chunker] = None,
        embedding_store: Optional[EmbeddingStore] = None,
        hybrid_search: Optional[HybridSearch] = None,
    ) -> None:
        self.chunker = chunker or Chunker()
        self.embedding_store = embedding_store or EmbeddingStore()
        self.hybrid_search = hybrid_search or HybridSearch(embedding_store=self.embedding_store)
        self._documents: dict[str, Document] = {}

    def ingest_connector(
        self,
        connector: DataConnector,
        limit: int = 50,
    ) -> dict[str, int]:
        """Ingesta documentos de un conector en el pipeline RAG."""
        documents = connector.fetch(limit=limit)
        return self.ingest_documents(documents)

    def ingest_documents(
        self,
        documents: list[Document],
    ) -> dict[str, int]:
        """Ingesta una lista de documentos en el pipeline."""
        stats = {
            "documents": 0,
            "chunks": 0,
            "embeddings": 0,
        }

        for doc in documents:
            self._documents[doc.doc_id] = doc
            stats["documents"] += 1

            # Dividir en chunks
            chunks = self.chunker.chunk_document(
                document_id=doc.doc_id,
                content=doc.content,
                metadata={
                    "source": doc.source,
                    "title": doc.title,
                    "url": doc.url or "",
                },
            )

            for chunk in chunks:
                stats["chunks"] += 1

                # Agregar a búsqueda híbrida (lexical)
                self.hybrid_search.add_document(
                    chunk_id=chunk.chunk_id,
                    content=chunk.content,
                    metadata={
                        "source": doc.source,
                        "title": doc.title,
                        "document_id": doc.doc_id,
                    },
                )

                # Generar embedding (placeholder - en producción se usaría un modelo real)
                embedding = self._generate_embedding(chunk.content)
                self.embedding_store.add(
                    chunk_id=chunk.chunk_id,
                    vector=embedding,
                    metadata={
                        "source": doc.source,
                        "title": doc.title,
                        "document_id": doc.doc_id,
                    },
                )
                stats["embeddings"] += 1

        return stats

    def search(
        self,
        query: str,
        top_k: int = 5,
    ) -> list[Any]:
        """Busca documentos usando búsqueda híbrida."""
        return self.hybrid_search.search(query=query, top_k=top_k)

    def _generate_embedding(self, text: str) -> list[float]:
        """Genera un embedding placeholder para el texto.

        En implementación real, se usaría un modelo de embeddings (sentence-transformers, etc.).
        Aquí usamos un hash simple para generar un vector determinístico.
        """
        import hashlib

        vector = []
        for i in range(self.embedding_store.dimension):
            hash_input = f"{text}:{i}".encode("utf-8")
            h = int(hashlib.sha256(hash_input).hexdigest()[:8], 16)
            vector.append((h % 1000) / 1000.0 - 0.5)
        return vector

    def count_documents(self) -> int:
        return len(self._documents)

    def count_chunks(self) -> int:
        return self.embedding_store.count()


__all__ = ["RAGPipeline"]
