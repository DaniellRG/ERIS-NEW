"""
core/skills/tool_translator.py — Traductor de declaraciones de skills.

Traduce declaraciones de herramientas de skills al formato estándar de
Eris (core/tool_declarations.py) y viceversa, permitiendo integración
bidireccional con el sistema de herramientas existente.
"""

from __future__ import annotations

from typing import Any, Optional


class SkillToolTranslator:
    """
    Traduce declaraciones de herramientas entre el formato de skills y
    el formato nativo de Eris.
    """

    def skill_to_eris(self, skill_declaration: dict[str, Any]) -> dict[str, Any]:
        """
        Traduce una declaración de herramienta de skill al formato de Eris.

        El formato de Eris requiere: name, description, parameters (con
        type, properties, required).
        """
        eris_decl: dict[str, Any] = {
            "name": skill_declaration.get("name", "unknown_tool"),
            "description": skill_declaration.get("description", ""),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        }

        # Copiar parámetros si existen
        skill_params = skill_declaration.get("parameters", {})
        if isinstance(skill_params, dict):
            eris_decl["parameters"] = {
                "type": skill_params.get("type", "object"),
                "properties": skill_params.get("properties", {}),
                "required": skill_params.get("required", []),
            }

        # Agregar metadatos de origen
        eris_decl["_skill_metadata"] = {
            "skill_id": skill_declaration.get("skill_id", ""),
            "category": skill_declaration.get("category", "skill"),
        }

        return eris_decl

    def eris_to_skill(self, eris_declaration: dict[str, Any]) -> dict[str, Any]:
        """
        Traduce una declaración de herramienta de Eris al formato de skill.
        """
        params = eris_declaration.get("parameters", {})
        skill_metadata = eris_declaration.get("_skill_metadata", {})

        return {
            "name": eris_declaration.get("name", "unknown_tool"),
            "description": eris_declaration.get("description", ""),
            "parameters": params,
            "skill_id": skill_metadata.get("skill_id", ""),
            "category": skill_metadata.get("category", "skill"),
        }

    def validate_eris_declaration(self, declaration: dict[str, Any]) -> list[str]:
        """
        Valida que una declaración de Eris tenga los campos requeridos.

        Devuelve una lista de errores (vacía si es válida).
        """
        errors: list[str] = []
        if not declaration.get("name"):
            errors.append("Falta 'name' en la declaración")
        if not declaration.get("description"):
            errors.append("Falta 'description' en la declaración")
        params = declaration.get("parameters")
        if not isinstance(params, dict):
            errors.append("'parameters' debe ser un objeto")
        elif params.get("type") != "object":
            errors.append("'parameters.type' debe ser 'object'")
        return errors


__all__ = ["SkillToolTranslator"]
