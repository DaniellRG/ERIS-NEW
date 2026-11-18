"""
core/skills/types.py — Tipos de datos para el sistema de skills.

Define Skill (instancia cargada), SkillManifest (manifiesto SKILL.md) y
SkillStatus (estado de ciclo de vida de una skill).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class SkillStatus(str, Enum):
    """Estados de ciclo de vida de una skill."""

    DISCOVERED = "discovered"   # Encontrada pero no cargada
    LOADED = "loaded"           # Código cargado en memoria
    ACTIVE = "active"           # Habilitada y ejecutable
    INACTIVE = "inactive"       # Cargada pero deshabilitada
    ERROR = "error"             # Error al cargar o ejecutar
    DISABLED = "disabled"       # Deshabilitada por seguridad o usuario


@dataclass(slots=True)
class SkillManifest:
    """Manifiesto de una skill (SKILL.md parseado)."""

    skill_id: str
    name: str
    version: str
    description: str
    author: str = ""
    dependencies: list[str] = field(default_factory=list)
    permissions: list[str] = field(default_factory=list)
    tools_exposed: list[str] = field(default_factory=list)
    triggers: list[str] = field(default_factory=list)
    min_eris_version: str = "4.0.0"
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class Skill:
    """Una skill cargada en el sistema."""

    manifest: SkillManifest
    module_path: str
    status: SkillStatus = SkillStatus.DISCOVERED
    error_message: str = ""
    load_time: float = 0.0
    execution_count: int = 0
    last_error: str = ""

    @property
    def skill_id(self) -> str:
        return self.manifest.skill_id

    @property
    def is_active(self) -> bool:
        return self.status == SkillStatus.ACTIVE


__all__ = ["Skill", "SkillManifest", "SkillStatus"]
