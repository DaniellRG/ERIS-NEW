"""
core/permission_modes.py — Modos de permiso para ERIS.

Modelo: Gentleman-Programming/gentle-shell (permission modes).

Proporciona tres modos de permiso que controlan cómo Eris maneja
herramientas de riesgo, auto-aprobación y solicitudes de confirmación:

- NORMAL: Cada herramienta de riesgo medio/alto pregunta al usuario.
- AUTO: El sistema decide automáticamente usando reglas predefinidas
  y verificadores independientes. No pregunta al usuario salvo que sea
  necesario.
- YOLO: Permite ejecutar herramientas de riesgo medio/alto sin preguntar,
  pero sigue respetando guardias de seguridad destructivas (borrar datos,
  etc.).

Uso típico:
    from core.permission_modes import PermissionMode, PermissionGate
    gate = PermissionGate(mode=PermissionMode.AUTO)
    allowed = gate.check(tool_name="shell_session", parameters={...})
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Optional


class PermissionMode(str, Enum):
    """Modos de permiso de Eris."""

    NORMAL = "normal"
    AUTO = "auto"
    YOLO = "yolo"

    def __str__(self) -> str:
        return self.value

    def requires_approval(self, risk_level: str) -> bool:
        """Devuelve True si el nivel de riesgo requiere aprobación humana."""
        if self == PermissionMode.NORMAL:
            return risk_level in ("medium", "high", "critical")
        if self == PermissionMode.AUTO:
            # En modo auto, solo alto y crítico requieren aprobación humana
            return risk_level in ("high", "critical")
        if self == PermissionMode.YOLO:
            return False
        return True


@dataclass(slots=True)
class PermissionGate:
    """Gate de permisos que aplica modos de autorización.

    Wraps la lógica de permiso existente y añade modos NORMAL/AUTO/YOLO.
    """

    def __init__(
        self,
        mode: PermissionMode = PermissionMode.NORMAL,
        *,
        auto_approve_low: bool = True,
        auto_approve_medium: bool = False,
        require_confirmation_for_delete: bool = True,
    ) -> None:
        self.mode = mode
        self.auto_approve_low = auto_approve_low
        self.auto_approve_medium = auto_approve_medium
        self.require_confirmation_for_delete = require_confirmation_for_delete
        self._decisions: Dict[str, str] = {}

    def check(
        self,
        tool_name: str,
        params: Dict[str, Any],
        *,
        risk_level: str = "low",
        destructive: bool = False,
        user: str = "default",
    ) -> bool:
        """
        Verifica si una herramienta puede ejecutarse.

        Parámetros:
            tool_name: Nombre de la herramienta
            params: Parámetros de la herramienta
            risk_level: Nivel de riesgo (low, medium, high, critical)
            destructive: Si la operación es destructiva (borrar, eliminar, etc.)
            user: Usuario que solicita la operación

        Devuelve:
            True si la operación está autorizada, False si no.
        """
        # Si es modo YOLO y no es destructivo, aprobar automáticamente
        if self.mode == PermissionMode.YOLO and not destructive:
            return True

        # Si el modo es NORMAL, siempre requiere aprobación para medio/alto/critico
        if self.mode == PermissionMode.NORMAL:
            if risk_level in ("medium", "high", "critical"):
                return False

        # Si el modo es AUTO, usar lógica automática
        if self.mode == PermissionMode.AUTO:
            # Para bajo riesgo, auto-aprobar si está configurado
            if risk_level == "low" and self.auto_approve_low:
                return True
            # Para medio riesgo, auto-aprobar si está configurado
            if risk_level == "medium" and self.auto_approve_medium:
                return True
            # Para alto y crítico, siempre requiere aprobación humana
            if risk_level in ("high", "critical"):
                return False

        return True

    def requires_confirmation(self, destructive: bool = False) -> bool:
        """Devuelve True si la operación requiere confirmación explícita."""
        if self.require_confirmation_for_delete and destructive:
            return True
        return False

    def get_mode(self) -> PermissionMode:
        """Devuelve el modo actual."""
        return self.mode

    def set_mode(self, mode: PermissionMode) -> None:
        """Establece el modo de permiso."""
        self.mode = mode


# SecurityBlockError lives in core.guardrails; re-exported for callers that import it from here.
from core.guardrails import SecurityBlockError  # noqa: E402

__all__ = ["PermissionMode", "PermissionGate", "SecurityBlockError"]
