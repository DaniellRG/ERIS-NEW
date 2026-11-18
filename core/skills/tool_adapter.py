"""
core/skills/tool_adapter.py — Adaptador de skills como herramientas de Eris.

Permite registrar las herramientas expuestas por una skill en el registro
de herramientas de Eris (tool_registry), para que estén disponibles para
el LLM y el sistema de dispatch.
"""

from __future__ import annotations

from typing import Any, Optional

from core.skills.types import Skill


class SkillToolAdapter:
    """
    Adapta las herramientas de una skill al formato de herramientas de Eris.

    Genera declaraciones compatibles con core/tool_declarations.py y
    puede registrarlas en el tool_registry.
    """

    def __init__(self) -> None:
        self._adapted_tools: dict[str, dict] = {}

    def adapt_skill_tools(self, skill: Skill, module: Any) -> dict[str, dict]:
        """
        Adapta todas las herramientas declaradas en el manifiesto de una skill.

        Devuelve un dict con {nombre_herramienta: declaracion}.
        """
        adapted: dict[str, dict] = {}
        for tool_name in skill.manifest.tools_exposed:
            declaration = self._adapt_single_tool(skill, tool_name, module)
            if declaration:
                adapted[tool_name] = declaration
                self._adapted_tools[tool_name] = declaration
        return adapted

    def _adapt_single_tool(
        self, skill: Skill, tool_name: str, module: Any
    ) -> Optional[dict]:
        """Adapta una sola herramienta de una skill."""
        fn = getattr(module, tool_name, None) or getattr(module, f"skill_{tool_name}", None)
        if fn is None or not callable(fn):
            return None

        # Intenta obtener la declaración del módulo
        declarations = getattr(module, "TOOL_DECLARATIONS", None)
        if declarations and tool_name in declarations:
            return declarations[tool_name]

        # Declaración genérica basada en el manifiesto
        return {
            "name": tool_name,
            "description": f"Herramienta '{tool_name}' de la skill '{skill.manifest.name}'",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
            "skill_id": skill.skill_id,
            "category": "skill",
        }

    def get_adapted_tools(self) -> dict[str, dict]:
        """Devuelve todas las herramientas adaptadas."""
        return dict(self._adapted_tools)

    def get_tool_declaration(self, tool_name: str) -> Optional[dict]:
        """Devuelve la declaración de una herramienta adaptada."""
        return self._adapted_tools.get(tool_name)


__all__ = ["SkillToolAdapter"]
