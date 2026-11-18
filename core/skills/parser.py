"""
core/skills/parser.py — Parser de manifiestos SKILL.md.

Extrae metadatos de un archivo SKILL.md usando frontmatter YAML al inicio
del archivo, seguido de documentación en Markdown.

Formato SKILL.md:
    ---
    skill_id: mi_skill
    name: Mi Skill
    version: 1.0.0
    description: Descripción de la skill
    author: Autor
    dependencies:
      - requests
    permissions:
      - tool:invoke
    tools_exposed:
      - mi_skill_tool
    triggers:
      - cuando el usuario diga X
    min_eris_version: "4.0.0"
    ---

    Documentación de la skill...
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.skills.types import SkillManifest


class SkillParser:
    """Parser de archivos SKILL.md con frontmatter YAML."""

    FRONTMATTER_PATTERN = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)

    def parse(self, path: Path) -> SkillManifest:
        """Parsea un archivo SKILL.md y devuelve un SkillManifest."""
        text = path.read_text(encoding="utf-8")

        match = self.FRONTMATTER_PATTERN.match(text)
        if not match:
            raise ValueError(f"SKILL.md no tiene frontmatter YAML válido: {path}")

        frontmatter_text = match.group(1)
        data = self._parse_yaml_simple(frontmatter_text)

        return SkillManifest(
            skill_id=data.get("skill_id", path.stem),
            name=data.get("name", path.stem),
            version=data.get("version", "1.0.0"),
            description=data.get("description", ""),
            author=data.get("author", ""),
            dependencies=data.get("dependencies", []) or [],
            permissions=data.get("permissions", []) or [],
            tools_exposed=data.get("tools_exposed", []) or [],
            triggers=data.get("triggers", []) or [],
            min_eris_version=data.get("min_eris_version", "4.0.0"),
            metadata={k: v for k, v in data.items() if k not in self._KNOWN_KEYS},
        )

    def _parse_yaml_simple(self, text: str) -> dict[str, Any]:
        """Parser YAML simple para frontmatter (sin dependencias externas)."""
        result: dict[str, Any] = {}
        current_key = None
        current_list: list[str] = []
        in_list = False

        for line in text.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue

            # Detectar lista
            if stripped.startswith("- "):
                if in_list:
                    current_list.append(stripped[2:].strip())
                continue
            else:
                if in_list and current_key:
                    result[current_key] = current_list
                    current_list = []
                    in_list = False

            if ":" in stripped:
                key, _, value = stripped.partition(":")
                key = key.strip()
                value = value.strip()

                if value == "":
                    current_key = key
                    current_list = []
                    in_list = True
                else:
                    # Remover comillas
                    if value.startswith('"') and value.endswith('"'):
                        value = value[1:-1]
                    elif value.startswith("'") and value.endswith("'"):
                        value = value[1:-1]
                    result[key] = value
                    current_key = None
                    in_list = False

        if in_list and current_key:
            result[current_key] = current_list

        return result

    _KNOWN_KEYS = {
        "skill_id", "name", "version", "description", "author",
        "dependencies", "permissions", "tools_exposed", "triggers",
        "min_eris_version",
    }


__all__ = ["SkillParser"]
