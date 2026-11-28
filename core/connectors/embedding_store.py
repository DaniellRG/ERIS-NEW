"""
core/connectors/embedding_store.py — Almacenamiento de embeddings para RAG.

Almacena vectores de embeddings y permite búsqueda por similitud coseno.
Requiere numpy (opcional).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class EmbeddingRecord:
    """Un registro de embedding."""

    chunk_id: str
    vector: list[float]
    metadata: dict = field(default_factory=dict)


class EmbeddingStore:
    """
    Almacén de embeddings con búsqueda por similitud coseno.

    Si numpy está disponible, usa operaciones vectorizadas. De lo contrario,
    usa listas de Python puras.
    """

    def __init__(self, dimension: int = 384) -> None:
        self.dimension = dimension
        self._records: dict[str, EmbeddingRecord] = {}
        self._vectors: list[list[float]] = []
        self._ids: list[str] = []
        self._numpy_available = self._check_numpy()

    def _check_numpy(self) -> bool:
        try:
            import numpy  # noqa: F401
            return True
        except ImportError:
            return False

    def add(
        self,
        chunk_id: str,
        vector: list[float],
        metadata: Optional[dict] = None,
    ) -> None:
        """Agrega un embedding al almacén."""
        if len(vector) != self.dimension:
            raise ValueError(f"Vector debe tener dimensión {self.dimension}, tiene {len(vector)}")
        record = EmbeddingRecord(
            chunk_id=chunk_id,
            vector=list(vector),
            metadata=metadata or {},
        )
        self._records[chunk_id] = record
        self._vectors.append(list(vector))
        self._ids.append(chunk_id)

    def search(
        self,
        query_vector: list[float],
        top_k: int = 5,
        threshold: float = 0.0,
    ) -> list[tuple[str, float, dict]]:
        """Busca los chunks más similares al vector de consulta.

        Devuelve lista de (chunk_id, similitud, metadata) ordenada por similitud descendente.
        """
        if len(query_vector) != self.dimension:
            raise ValueError(f"Vector de consulta debe tener dimensión {self.dimension}")

        if self._numpy_available:
            return self._search_numpy(query_vector, top_k, threshold)
        return self._search_python(query_vector, top_k, threshold)

    def _cosine_similarity(self, a: list[float], b: list[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(x * x for x in b))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)

    def _search_python(
        self,
        query_vector: list[float],
        top_k: int,
        threshold: float,
    ) -> list[tuple[str, float, dict]]:
        results: list[tuple[str, float, dict]] = []
        for chunk_id, record in self._records.items():
            sim = self._cosine_similarity(query_vector, record.vector)
            if sim >= threshold:
                results.append((chunk_id, sim, record.metadata))
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]

    def _search_numpy(
        self,
        query_vector: list[float],
        top_k: int,
        threshold: float,
    ) -> list[tuple[str, float, dict]]:
        import numpy as np

        q = np.array(query_vector, dtype=np.float32)
        V = np.array(self._vectors, dtype=np.float32)

        # Similitud coseno
        dot = V @ q
        norm_q = np.linalg.norm(q)
        norm_v = np.linalg.norm(V, axis=1)
        norms = norm_v * norm_q
        norms = np.where(norms == 0, 1, norms)
        sims = dot / norms

        # Obtener top_k
        top_indices = np.argsort(-sims)[:top_k]
        results: list[tuple[str, float, dict]] = []
        for idx in top_indices:
            sim = float(sims[idx])
            if sim >= threshold:
                chunk_id = self._ids[int(idx)]
                results.append((chunk_id, sim, self._records[chunk_id].metadata))
        return results

    def count(self) -> int:
        return len(self._records)

    def remove(self, chunk_id: str) -> bool:
        """Elimina un registro de embedding."""
        if chunk_id not in self._records:
            return False
        del self._records[chunk_id]
        # Reconstruir vectores e ids
        self._vectors = [r.vector for r in self._records.values()]
        self._ids = list(self._records.keys())
        return True


__all__ = ["EmbeddingRecord", "EmbeddingStore"]
