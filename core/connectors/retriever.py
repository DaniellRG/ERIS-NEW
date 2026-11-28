"""
core/connectors/retriever.py — Retriever RAG para ERIS.

Recupera chunks relevantes para una consulta usando búsqueda híbrida
(semántica + lexical) y los devuelve ordenados por relevancia.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class RetrievalResult:
    """Resultado de recuperación."""

    chunk_id: str
    content: str
    score: float
    source: str
    metadata: dict = field(default_factory=dict)


class Retriever:
    """
    Retriever RAG que combina búsqueda semántica y lexical.

    Parámetros:
        hybrid_search: instancia de HybridSearch
        top_k: número de resultados a devolver
        threshold: puntuación mínima para incluir un resultado
    """

    def __init__(
        self,
        hybrid_search: Any,
        top_k: int = 5,
        threshold: float = 0.0,
    ) -> None:
        self.hybrid_search = hybrid_search
        self.top_k = top_k
        self.threshold = threshold

    def retrieve(
        self,
        query: str,
        top_k: Optional[int] = None,
    ) -> list[RetrievalResult]:
        """Recupera chunks relevantes para la consulta."""
        k = top_k or self.top_k
        results = self.hybrid_search.search(query=query, top_k=k)

        retrieval_results: list[RetrievalResult] = []
        for result in results:
            if result.score >= self.threshold:
                retrieval_results.append(
                    RetrievalResult(
                        chunk_id=result.chunk_id,
                        content=result.content,
                        score=result.score,
                        source=result.source,
                        metadata=result.metadata,
                    )
                )
        return retrieval_results

    def retrieve_with_context(
        self,
        query: str,
        top_k: Optional[int] = None,
        context_window: int = 2,
    ) -> list[RetrievalResult]:
        """Recupera chunks con contexto circundante (chunks adyacentes)."""
        results = self.retrieve(query=query, top_k=top_k)
        # En implementación real, se agregarían chunks adyacentes del mismo documento
        return results


__all__ = ["Retriever", "RetrievalResult"]
