"""
core/skills/__init__.py — Sistema formal de skills para ERIS.

Modelo: OpenJarvis core/skills/. Proporciona un sistema completo de gestión
de skills con loader, manager, importer, parser, executor, security,
tool_adapter y tool_translator.

Una skill es un módulo de funcionalidad autocontenido con un manifiesto
SKILL.md que declara metadatos, dependencias, herramientas que expone y
permisos requeridos.

Uso típico:
    from core.skills import SkillManager, SkillLoader
    manager = SkillManager()
    loader = SkillLoader(manager)
    loader.load_from_directory('./skills')
    manager.activate_skill('mi_skill')
"""

from core.skills.types import Skill, SkillManifest, SkillStatus
from core.skills.parser import SkillParser
from core.skills.loader import SkillLoader
from core.skills.manager import SkillManager
from core.skills.importer import SkillImporter
from core.skills.executor import SkillExecutor
from core.skills.security import SkillSecurityValidator
from core.skills.tool_adapter import SkillToolAdapter
from core.skills.tool_translator import SkillToolTranslator
from core.skills.dependency import Dependency, DependencyResolver, SkillDependencyInfo
from core.skills.index import SkillIndex, SkillIndexEntry
from core.skills.overlay import OverlayManager, OverlayRule

__all__ = [
    "Skill",
    "SkillManifest",
    "SkillStatus",
    "SkillParser",
    "SkillLoader",
    "SkillManager",
    "SkillImporter",
    "SkillExecutor",
    "SkillSecurityValidator",
    "SkillToolAdapter",
    "SkillToolTranslator",
    "Dependency",
    "DependencyResolver",
    "SkillDependencyInfo",
    "SkillIndex",
    "SkillIndexEntry",
    "OverlayManager",
    "OverlayRule",
]
