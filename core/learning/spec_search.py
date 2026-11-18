"""
core/learning/spec_search.py — Búsqueda de especificaciones y patrones.

Permite buscar en el conocimiento del sistema patrones y especificaciones
que coincidan con una consulta, útil para aprendizaje basado en casos
similares y recuperación de contexto relevante.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass(slots=True)
class SpecMatch:
    """Una coincidencia encontrada en la búsqueda de especificaciones."""

    spec_id: str
    title: str
    content: str
    score: float  # 0.0 a 1.0
    source: str = ""


class SpecSearch:
    """
    Buscador de especificaciones basado en similitud de texto simple.

    Indexa documentos de especificaciones y permite buscar los más
    relevantes para una consulta dada, usando coincidencia de palabras clave
    y puntuación de similitud.
    """

    def __init__(self) -> None:
        self._specs: dict[str, dict[str, Any]] = {}

    def add_spec(self, spec_id: str, title: str, content: str, source: str = "") -> None:
        """Agrega una especificación al índice."""
        self._specs[spec_id] = {
            "title": title,
            "content": content,
            "source": source,
        }

    def search(self, query: str, limit: int = 5) -> list[SpecMatch]:
        """
        Busca especificaciones que coincidan con la consulta.

        Devuelve una lista de SpecMatch ordenada por relevancia descendente.
        """
        query_tokens = set(self._tokenize(query))
        if not query_tokens:
            return []

        matches: list[SpecMatch] = []
        for spec_id, spec in self._specs.items():
            content_tokens = set(self._tokenize(spec["content"]))
            title_tokens = set(self._tokenize(spec["title"]))

            # Coincidencia en título pesa más
            title_overlap = len(query_tokens & title_tokens)
            content_overlap = len(query_tokens & content_tokens)

            score = (title_overlap * 2.0 + content_overlap) / max(len(query_tokens), 1)
            if score > 0:
                matches.append(
                    SpecMatch(
                        spec_id=spec_id,
                        title=spec["title"],
                        content=spec["content"][:500],
                        score=round(min(score, 1.0), 3),
                        source=spec["source"],
                    )
                )

        matches.sort(key=lambda m: m.score, reverse=True)
        return matches[:limit]

    @staticmethod
    def _tokenize(text: str) -> set[str]:
        text = text.lower()
        text = re.sub(r"[^\w\sáéíóúñü]", " ", text)
        return set(text.split())

    def get_spec(self, spec_id: str) -> Optional[dict[str, Any]]:
        """Devuelve una especificación por su ID."""
        return self._specs.get(spec_id)

    def list_specs(self) -> list[str]:
        return list(self._specs.keys())


__all__ = ["SpecSearch", "SpecMatch"]
