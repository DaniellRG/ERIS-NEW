"""
core/skills/security.py — Validador de seguridad para skills.

Verifica que una skill solo acceda a herramientas y recursos para los que
tiene permisos declarados en su manifiesto.
"""

from __future__ import annotations

from typing import Any

from core.skills.types import Skill


class SkillSecurityValidator:
    """
    Validador de seguridad de skills.

    Revisa los permisos declarados en el manifiesto de la skill y permite
    o deniega el acceso a herramientas específicas.
    """

    # Permisos base que todas las skills pueden tener por defecto
    DEFAULT_ALLOWED_PERMISSIONS = {"tool:invoke", "tool:read"}

    # Permisos que requieren aprobación explícita (riesgo medio/alto)
    RESTRICTED_PERMISSIONS = {
        "system:admin",
        "file:write",
        "network:fetch",
        "code:execute",
        "memory:write",
        "channel:send",
    }

    def __init__(self, strict_mode: bool = True) -> None:
        self.strict_mode = strict_mode
        self._denied_access_log: list[dict] = []

    def validate_tool_access(
        self, skill_id: str, tool_name: str, arguments: dict
    ) -> bool:
        """
        Verifica si una skill puede invocar una herramienta dada.

        En esta implementación básica, verifica que la skill no intente
        usar herramientas restringidas sin permiso explícito.
        """
        # En modo estricto, todas las skills necesitan permiso explícito
        # para herramientas de alto riesgo
        high_risk_tools = {
            "shell_session",
            "terminal_agent",
            "pc_control",
            "shutdown_eris",
            "git_control",
            "file_write",
            "delete",
        }

        if tool_name in high_risk_tools:
            if self.strict_mode:
                self._log_denied(skill_id, tool_name, "high_risk_tool")
                return False

        return True

    def validate_permissions(self, skill_manifest) -> list[str]:
        """
        Valida los permisos declarados en un manifiesto.

        Devuelve una lista de permisos problemáticos (vacía si todo OK).
        """
        issues: list[str] = []
        for perm in skill_manifest.permissions:
            if perm in self.RESTRICTED_PERMISSIONS and self.strict_mode:
                issues.append(f"Permiso restringido: {perm}")
        return issues

    def _log_denied(self, skill_id: str, tool_name: str, reason: str) -> None:
        self._denied_access_log.append(
            {"skill_id": skill_id, "tool_name": tool_name, "reason": reason}
        )

    def get_denied_log(self) -> list[dict]:
        return list(self._denied_access_log)


__all__ = ["SkillSecurityValidator"]
