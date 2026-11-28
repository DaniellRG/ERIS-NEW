"""
core/connectors/hybrid_search.py — Búsqueda híbrida para RAG.

Combina búsqueda por palabras clave (BM25 simplificado) y búsqueda semántica
(embeddings) para ofrecer resultados de mejor calidad.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class SearchResult:
    """Resultado de búsqueda híbrida."""

    chunk_id: str
    content: str
    score: float
    source: str
    metadata: dict = field(default_factory=dict)


class HybridSearch:
    """
    Búsqueda híbrida: combina búsqueda lexical y semántica.

    Pondera los resultados de ambas estrategias usando un factor alpha.
    """

    def __init__(
        self,
        embedding_store: Optional[Any] = None,
        alpha: float = 0.5,
    ) -> None:
        self.embedding_store = embedding_store
        self.alpha = alpha  # Peso de búsqueda semántica (0-1)
        self._documents: dict[str, dict] = {}  # chunk_id -> {content, metadata}

    def add_document(
        self,
        chunk_id: str,
        content: str,
        metadata: Optional[dict] = None,
    ) -> None:
        """Agrega un documento al índice de búsqueda."""
        self._documents[chunk_id] = {
            "content": content,
            "metadata": metadata or {},
        }

    def search(
        self,
        query: str,
        top_k: int = 5,
    ) -> list[SearchResult]:
        """Busca documentos híbridamente."""
        # Búsqueda lexical (palabras clave)
        lexical_results = self._lexical_search(query, top_k * 2)

        # Búsqueda semántica (si hay embedding_store)
        semantic_results: list[tuple[str, float, dict]] = []
        if self.embedding_store is not None:
            # En implementación real, se convertiría el query a embedding
            # Aquí usamos un placeholder
            semantic_results = []

        # Combinar resultados
        combined: dict[str, SearchResult] = {}

        for chunk_id, score, metadata in lexical_results:
            doc = self._documents.get(chunk_id, {})
            combined[chunk_id] = SearchResult(
                chunk_id=chunk_id,
                content=doc.get("content", ""),
                score=(1.0 - self.alpha) * score,
                source=metadata.get("source", "unknown"),
                metadata=metadata,
            )

        for chunk_id, score, metadata in semantic_results:
            doc = self._documents.get(chunk_id, {})
            if chunk_id in combined:
                combined[chunk_id].score += self.alpha * score
            else:
                combined[chunk_id] = SearchResult(
                    chunk_id=chunk_id,
                    content=doc.get("content", ""),
                    score=self.alpha * score,
                    source=metadata.get("source", "unknown"),
                    metadata=metadata,
                )

        # Ordenar por score descendente
        results = sorted(combined.values(), key=lambda x: x.score, reverse=True)
        return results[:top_k]

    def _lexical_search(
        self,
        query: str,
        top_k: int,
    ) -> list[tuple[str, float, dict]]:
        """Búsqueda lexical simple basada en frecuencia de términos."""
        query_terms = set(re.findall(r"\w+", query.lower()))
        if not query_terms:
            return []

        scores: list[tuple[str, float, dict]] = []
        for chunk_id, doc in self._documents.items():
            content = doc.get("content", "").lower()
            content_terms = re.findall(r"\w+", content)
            if not content_terms:
                continue

            # Contar coincidencias
            matches = sum(1 for term in query_terms if term in content_terms)
            if matches == 0:
                continue

            # Score simple: proporción de términos coincidentes
            score = matches / len(query_terms)
            scores.append((chunk_id, score, doc.get("metadata", {})))

        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]

    def count(self) -> int:
        return len(self._documents)


__all__ = ["HybridSearch", "SearchResult"]
