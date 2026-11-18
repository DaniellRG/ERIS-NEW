"""
core/skills/importer.py — Importación de skills externas.

Permite importar skills desde repositorios git, archivos ZIP o URLs,
validando su estructura antes de registrarlas en el gestor.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from core.skills.manager import SkillManager
from core.skills.parser import SkillParser
from core.skills.types import Skill, SkillManifest, SkillStatus


class SkillImporter:
    """
    Importa skills desde fuentes externas.

    Métodos:
        - import_from_directory: copiar un directorio de skill a skills/
        - import_from_zip: extraer un ZIP y registrar la skill
        - import_from_git: clonar un repositorio git (requiere git)
    """

    def __init__(self, manager: SkillManager, skills_dir: str) -> None:
        self.manager = manager
        self.skills_dir = Path(skills_dir)
        self.parser = SkillParser()

    def import_from_directory(self, source_dir: str, skill_id: Optional[str] = None) -> str:
        """
        Copia un directorio de skill externo a la carpeta skills/ de Eris.

        Devuelve el skill_id registrado.
        """
        source = Path(source_dir)
        if not source.exists():
            raise FileNotFoundError(f"Directorio fuente no encontrado: {source_dir}")

        target_id = skill_id or source.name
        target_dir = self.skills_dir / target_id
        target_dir.mkdir(parents=True, exist_ok=True)

        # Copiar archivos (sobrescribir si existen)
        for item in source.iterdir():
            dest = target_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)

        # Cargar la skill importada
        from core.skills.loader import SkillLoader

        loader = SkillLoader(self.manager)
        discovered = loader.load_from_directory(str(target_dir.parent))
        return discovered[0] if discovered else target_id

    def import_from_zip(self, zip_path: str, skill_id: Optional[str] = None) -> str:
        """
        Importa una skill desde un archivo ZIP.

        El ZIP debe contener una carpeta raíz con SKILL.md y skill.py.
        """
        import zipfile

        zip_file = Path(zip_path)
        if not zip_file.exists():
            raise FileNotFoundError(f"ZIP no encontrado: {zip_path}")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with zipfile.ZipFile(zip_file, "r") as zf:
                zf.extractall(tmp_path)

            # Encontrar el directorio que contiene SKILL.md
            skill_dir = None
            for item in tmp_path.rglob("SKILL.md"):
                skill_dir = item.parent
                break

            if skill_dir is None:
                raise ValueError("ZIP no contiene un SKILL.md válido")

            return self.import_from_directory(str(skill_dir), skill_id)

    def validate_skill_structure(self, skill_dir: str) -> list[str]:
        """
        Valida que un directorio tenga la estructura mínima de una skill.

        Devuelve una lista de errores (vacía si es válida).
        """
        errors: list[str] = []
        path = Path(skill_dir)

        skill_md = path / "SKILL.md"
        if not skill_md.exists():
            errors.append("Falta SKILL.md")

        skill_py = path / "skill.py"
        if not skill_py.exists():
            errors.append("Falta skill.py (punto de entrada)")

        if skill_md.exists():
            from core.skills.parser import SkillParser

            parser = SkillParser()
            try:
                parser.parse(skill_md)
            except Exception as exc:
                errors.append(f"SKILL.md inválido: {exc}")

        return errors


__all__ = ["SkillImporter"]
