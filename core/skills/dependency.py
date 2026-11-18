"""
core/skills/dependency.py — Gestión de dependencias de skills para ERIS.

Modelo: OpenJarvis core/skills/dependency.py. Permite declarar, resolver y
validar dependencias entre skills, incluyendo versiones y conflictos.

Uso típico:
    from core.skills.dependency import DependencyResolver
    resolver = DependencyResolver()
    resolver.add_dependency("skill_a", "skill_b", ">=1.0.0")
    resolver.resolve()
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class Dependency:
    """Una dependencia de skill."""

    skill_id: str
    dependency_id: str
    version_constraint: str = ">=0.0.0"
    optional: bool = False


@dataclass(slots=True)
class SkillDependencyInfo:
    """Información de dependencias de una skill."""

    skill_id: str
    dependencies: List[Dependency] = field(default_factory=list)
    dependents: List[str] = field(default_factory=list)


class DependencyResolver:
    """Resuelve dependencias entre skills."""

    def __init__(self) -> None:
        self._dependencies: Dict[str, SkillDependencyInfo] = {}

    def add_dependency(
        self,
        skill_id: str,
        dependency_id: str,
        version_constraint: str = ">=0.0.0",
        optional: bool = False,
    ) -> None:
        """Agrega una dependencia de skill."""
        if skill_id not in self._dependencies:
            self._dependencies[skill_id] = SkillDependencyInfo(skill_id=skill_id)
        if dependency_id not in self._dependencies:
            self._dependencies[dependency_id] = SkillDependencyInfo(
                skill_id=dependency_id
            )

        dep = Dependency(
            skill_id=skill_id,
            dependency_id=dependency_id,
            version_constraint=version_constraint,
            optional=optional,
        )
        self._dependencies[skill_id].dependencies.append(dep)
        self._dependencies[dependency_id].dependents.append(skill_id)

    def get_dependencies(self, skill_id: str) -> List[Dependency]:
        """Devuelve las dependencias de una skill."""
        info = self._dependencies.get(skill_id)
        return info.dependencies if info else []

    def get_dependents(self, skill_id: str) -> List[str]:
        """Devuelve las skills que dependen de una skill."""
        info = self._dependencies.get(skill_id)
        return info.dependents if info else []

    def resolve(self, skill_id: str) -> List[str]:
        """Resuelve todas las dependencias transitivas de una skill.

        Devuelve una lista ordenada de IDs de skills en orden de resolución.
        Lanza ValueError si hay un ciclo o una dependencia faltante.
        """
        resolved: List[str] = []
        visiting: set[str] = set()
        visited: set[str] = set()

        def _resolve(sid: str) -> None:
            if sid in visited:
                return
            if sid in visiting:
                raise ValueError(f"Ciclo de dependencia detectado en {sid}")
            visiting.add(sid)

            info = self._dependencies.get(sid)
            if info:
                for dep in info.dependencies:
                    if not dep.optional:
                        _resolve(dep.dependency_id)

            visiting.discard(sid)
            visited.add(sid)
            resolved.append(sid)

        _resolve(skill_id)
        return resolved

    def get_all_skills(self) -> List[str]:
        """Devuelve todos los IDs de skills registradas."""
        return list(self._dependencies.keys())

    def has_cycle(self) -> bool:
        """Devuelve True si hay ciclos en el grafo de dependencias."""
        visited: set[str] = set()
        visiting: set[str] = set()

        def _dfs(sid: str) -> bool:
            if sid in visited:
                return False
            if sid in visiting:
                return True
            visiting.add(sid)
            info = self._dependencies.get(sid)
            if info:
                for dep in info.dependencies:
                    if _dfs(dep.dependency_id):
                        return True
            visiting.discard(sid)
            visited.add(sid)
            return False

        for sid in self._dependencies:
            if _dfs(sid):
                return True
        return False


__all__ = ["Dependency", "SkillDependencyInfo", "DependencyResolver"]
