"""
core/skills/loader.py — Cargador de skills desde directorios.

Descubre archivos SKILL.md en directorios, los parsea y crea instancias
de Skill con estado DISCOVERED.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Optional

from core.skills.manager import SkillManager
from core.skills.parser import SkillParser
from core.skills.types import Skill, SkillManifest, SkillStatus


class SkillLoader:
    """
    Carga skills desde un directorio que contiene subdirectorios con SKILL.md.

    Estructura esperada:
        skills/
            mi_skill/
                SKILL.md
                skill.py
            otra_skill/
                SKILL.md
                skill.py
    """

    def __init__(self, manager: SkillManager) -> None:
        self.manager = manager
        self.parser = SkillParser()

    def load_from_directory(self, directory: str) -> list[str]:
        """
        Descarga y registra todas las skills encontradas en *directory*.

        Devuelve una lista de skill_ids descubiertos.
        """
        discovered: list[str] = []
        base = Path(directory)

        if not base.exists():
            return discovered

        for skill_dir in sorted(base.iterdir()):
            if not skill_dir.is_dir():
                continue
            skill_md = skill_dir / "SKILL.md"
            if not skill_md.exists():
                continue

            try:
                manifest = self.parser.parse(skill_md)
                skill = Skill(
                    manifest=manifest,
                    module_path=str(skill_dir / "skill.py"),
                    status=SkillStatus.DISCOVERED,
                )
                self.manager.register_skill(skill)
                discovered.append(manifest.skill_id)
            except Exception as exc:
                # Registrar skill con error
                error_skill = Skill(
                    manifest=SkillManifest(
                        skill_id=skill_dir.name,
                        name=skill_dir.name,
                        version="0.0.0",
                        description=f"Error al cargar: {exc}",
                    ),
                    module_path=str(skill_dir / "skill.py"),
                    status=SkillStatus.ERROR,
                    error_message=str(exc),
                )
                self.manager.register_skill(error_skill)

        return discovered

    def load_skill_module(self, skill: Skill) -> Optional[object]:
        """
        Carga el módulo Python de una skill (skill.py) y lo devuelve.

        Devuelve None si el módulo no existe o falla al cargar.
        """
        module_path = Path(skill.module_path)
        if not module_path.exists():
            return None

        try:
            spec = importlib.util.spec_from_file_location(
                f"skill_{skill.skill_id}", module_path
            )
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            sys.modules[f"skill_{skill.skill_id}"] = module
            return module
        except Exception:
            return None


__all__ = ["SkillLoader"]
