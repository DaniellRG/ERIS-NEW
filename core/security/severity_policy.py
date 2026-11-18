"""
core/security/severity_policy.py — Política de severidad para ERIS.

Modelo: OpenJarvis security/severity_policy. Mapea niveles de amenaza
(ThreatLevel) a acciones (block/warn/sanitize/log).

Uso típico:
    from core.security import SeverityPolicy, ThreatLevel
    policy = SeverityPolicy()
    action = policy.action_for(ThreatLevel.HIGH)  # "warn"
"""

from __future__ import annotations

from typing import Optional

from core.security.types import ThreatLevel


class SeverityPolicy:
    """Mapea niveles de amenaza a acciones de seguridad.

    Por defecto:
        - CRITICAL -> block
        - HIGH -> warn
        - MEDIUM -> sanitize
        - LOW -> log
    """

    _DEFAULT_ACTIONS = {
        ThreatLevel.CRITICAL: "block",
        ThreatLevel.HIGH: "warn",
        ThreatLevel.MEDIUM: "sanitize",
        ThreatLevel.LOW: "log",
    }

    def __init__(self, overrides: Optional[dict[ThreatLevel, str]] = None) -> None:
        self._actions = dict(self._DEFAULT_ACTIONS)
        if overrides:
            self._actions.update(overrides)

    def action_for(self, level: ThreatLevel) -> str:
        """Devuelve la acción para un nivel de amenaza dado."""
        return self._actions.get(level, "log")

    def set_action(self, level: ThreatLevel, action: str) -> None:
        """Establece la acción para un nivel de amenaza."""
        self._actions[level] = action

    def get_all(self) -> dict[ThreatLevel, str]:
        """Devuelve todas las acciones configuradas."""
        return dict(self._actions)


__all__ = ["SeverityPolicy"]
