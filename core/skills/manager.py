"""
core/skills/manager.py — Gestor de skills.

Registro, activación, desactivación y listado de skills. Mantiene el estado
de ciclo de vida de cada skill y permite consultar skills activas.
"""

from __future__ import annotations

from typing import Optional

from core.skills.types import Skill, SkillManifest, SkillStatus


class SkillManager:
    """
    Gestor central de skills de Eris.

    Operaciones:
        - register_skill: registrar una skill descubierta
        - activate_skill / deactivate_skill: cambiar estado
        - get_skill / get_active_skills: consultar
        - list_skills: listar todas con sus estados
    """

    def __init__(self) -> None:
        self._skills: dict[str, Skill] = {}

    def register_skill(self, skill: Skill) -> None:
        """Registra una skill en el gestor."""
        self._skills[skill.skill_id] = skill

    def activate_skill(self, skill_id: str) -> bool:
        """Activa una skill (la hace ejecutable)."""
        skill = self._skills.get(skill_id)
        if skill is None:
            return False
        if skill.status == SkillStatus.ERROR:
            return False
        skill.status = SkillStatus.ACTIVE
        return True

    def deactivate_skill(self, skill_id: str) -> bool:
        """Desactiva una skill (cargada pero no ejecutable)."""
        skill = self._skills.get(skill_id)
        if skill is None:
            return False
        skill.status = SkillStatus.INACTIVE
        return True

    def disable_skill(self, skill_id: str) -> bool:
        """Deshabilita una skill por completo."""
        skill = self._skills.get(skill_id)
        if skill is None:
            return False
        skill.status = SkillStatus.DISABLED
        return True

    def get_skill(self, skill_id: str) -> Optional[Skill]:
        """Devuelve una skill por su ID."""
        return self._skills.get(skill_id)

    def get_active_skills(self) -> list[Skill]:
        """Devuelve todas las skills activas."""
        return [s for s in self._skills.values() if s.status == SkillStatus.ACTIVE]

    def list_skills(self) -> list[Skill]:
        """Devuelve todas las skills registradas."""
        return list(self._skills.values())

    def get_skills_by_status(self, status: SkillStatus) -> list[Skill]:
        """Devuelve skills filtradas por estado."""
        return [s for s in self._skills.values() if s.status == status]


__all__ = ["SkillManager"]
