"""
core/skills/index.py — Índice de skills para ERIS.

Proporciona un índice buscable de skills disponibles, con metadatos,
categorías y capacidades.

Uso típico:
    from core.skills.index import SkillIndex
    index = SkillIndex()
    index.add_skill(skill)
    results = index.search("voz")
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class SkillIndexEntry:
    """Entrada en el índice de skills."""

    skill_id: str
    name: str
    description: str
    version: str = "0.1.0"
    author: str = ""
    category: str = ""
    tags: List[str] = field(default_factory=list)
    capabilities: List[str] = field(default_factory=list)
    required_capabilities: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class SkillIndex:
    """Índice buscable de skills."""

    def __init__(self) -> None:
        self._skills: Dict[str, SkillIndexEntry] = {}
        self._by_category: Dict[str, List[str]] = {}
        self._by_tag: Dict[str, List[str]] = {}
        self._by_capability: Dict[str, List[str]] = {}

    def add_skill(self, entry: SkillIndexEntry) -> None:
        """Agrega una skill al índice."""
        self._skills[entry.skill_id] = entry

        # Indexar por categoría
        if entry.category:
            self._by_category.setdefault(entry.category, []).append(entry.skill_id)

        # Indexar por etiquetas
        for tag in entry.tags:
            self._by_tag.setdefault(tag, []).append(entry.skill_id)

        # Indexar por capacidades
        for cap in entry.capabilities:
            self._by_capability.setdefault(cap, []).append(entry.skill_id)

    def get_skill(self, skill_id: str) -> Optional[SkillIndexEntry]:
        """Devuelve una skill del índice por su ID."""
        return self._skills.get(skill_id)

    def search(
        self,
        query: str,
        category: Optional[str] = None,
        tag: Optional[str] = None,
        capability: Optional[str] = None,
    ) -> List[SkillIndexEntry]:
        """Busca skills en el índice."""
        results: List[SkillIndexEntry] = []

        # Filtrar por categoría
        candidate_ids: set[str] = set(self._skills.keys())
        if category:
            candidate_ids &= set(self._by_category.get(category, []))
        if tag:
            candidate_ids &= set(self._by_tag.get(tag, []))
        if capability:
            candidate_ids &= set(self._by_capability.get(capability, []))

        # Buscar por texto en nombre y descripción
        query_lower = query.lower()
        for skill_id in candidate_ids:
            entry = self._skills[skill_id]
            if (
                query_lower in entry.name.lower()
                or query_lower in entry.description.lower()
                or any(query_lower in tag.lower() for tag in entry.tags)
            ):
                results.append(entry)

        return results

    def list_categories(self) -> List[str]:
        """Devuelve todas las categorías de skills."""
        return list(self._by_category.keys())

    def list_tags(self) -> List[str]:
        """Devuelve todas las etiquetas de skills."""
        return list(self._by_tag.keys())

    def list_capabilities(self) -> List[str]:
        """Devuelve todas las capacidades de skills."""
        return list(self._by_capability.keys())

    def count(self) -> int:
        """Devuelve la cantidad total de skills indexadas."""
        return len(self._skills)


__all__ = ["SkillIndex", "SkillIndexEntry"]
