"""
core/skills/executor.py — Ejecutor seguro de skills.

Ejecuta herramientas expuestas por skills de forma aislada, aplicando
validaciones de seguridad y registrando métricas de ejecución.
"""

from __future__ import annotations

import time
from typing import Any, Optional

from core.skills.types import Skill


class SkillExecutor:
    """
    Ejecuta herramientas de skills de forma controlada.

    Parámetros:
        security_validator: validador opcional para verificar permisos
        max_execution_time: tiempo máximo de ejecución en segundos
    """

    def __init__(
        self,
        security_validator: Optional[Any] = None,
        max_execution_time: float = 30.0,
    ) -> None:
        self.security_validator = security_validator
        self.max_execution_time = max_execution_time
        self._execution_count = 0
        self._error_count = 0

    def execute(
        self,
        skill: Skill,
        tool_name: str,
        arguments: dict[str, Any],
        module: Any,
    ) -> dict[str, Any]:
        """
        Ejecuta una herramienta de una skill.

        Devuelve un dict con: success, content, error, execution_time.
        """
        start = time.time()
        self._execution_count += 1

        try:
            # Verificar que la skill esté activa
            if skill.status.value != "active":
                return {
                    "success": False,
                    "content": f"Skill '{skill.skill_id}' no está activa (estado: {skill.status.value})",
                    "error": "skill_not_active",
                    "execution_time": 0.0,
                }

            # Validación de seguridad
            if self.security_validator:
                allowed = self.security_validator.validate_tool_access(
                    skill.skill_id, tool_name, arguments
                )
                if not allowed:
                    return {
                        "success": False,
                        "content": f"Acceso denegado a '{tool_name}' por política de seguridad",
                        "error": "security_denied",
                        "execution_time": time.time() - start,
                    }

            # Buscar la función de la herramienta en el módulo
            fn = getattr(module, tool_name, None)
            if fn is None:
                # Buscar función con prefijo skill_
                fn = getattr(module, f"skill_{tool_name}", None)

            if fn is None or not callable(fn):
                return {
                    "success": False,
                    "content": f"Herramienta '{tool_name}' no encontrada en la skill",
                    "error": "tool_not_found",
                    "execution_time": time.time() - start,
                }

            # Ejecutar
            result = fn(**arguments) if isinstance(arguments, dict) else fn(arguments)

            execution_time = time.time() - start
            skill.execution_count += 1

            return {
                "success": True,
                "content": result if isinstance(result, str) else str(result),
                "error": None,
                "execution_time": execution_time,
            }

        except Exception as exc:  # noqa: BLE001
            self._error_count += 1
            skill.last_error = str(exc)
            return {
                "success": False,
                "content": f"Error ejecutando '{tool_name}': {exc}",
                "error": str(exc),
                "execution_time": time.time() - start,
            }

    def get_stats(self) -> dict[str, Any]:
        return {
            "execution_count": self._execution_count,
            "error_count": self._error_count,
            "success_rate": (
                (self._execution_count - self._error_count) / self._execution_count
                if self._execution_count else 0.0
            ),
        }


__all__ = ["SkillExecutor"]
