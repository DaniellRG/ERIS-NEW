"""
core/security/boundary.py — Guardián de límites para ERIS.

Modelo: OpenJarvis security/boundary.py. Envuelve escáneres de seguridad
para verificar contenido antes de enviarlo a herramientas externas o
servicios en la nube. Modos: redact, warn, block.

Uso típico:
    from core.security import BoundaryGuard
    guard = BoundaryGuard(mode="redact")
    safe_text = guard.scan_outbound("Mi clave es sk-abc123", "web_search")
"""

from __future__ import annotations

import logging
from typing import Any, List, Optional

from core.security.scanner import PIIScanner, SecretScanner
from core.security.types import SecurityEventType

logger = logging.getLogger(__name__)


class SecurityBlockError(Exception):
    """Se levanta cuando mode='block' y se detectan hallazgos de seguridad."""


class BoundaryGuard:
    """Guarda los límites del sistema escaneando contenido antes de enviarlo
    a herramientas externas o servicios en la nube.

    Parámetros:
        mode: Acción ante hallazgos: "redact", "warn", "block"
        enabled: Si el guardián está activo
        bus: Event bus opcional para publicar eventos de seguridad
        scanners: Lista de scanners a usar (por defecto: SecretScanner + PIIScanner)
    """

    def __init__(
        self,
        mode: str = "redact",
        *,
        enabled: bool = True,
        bus: Optional[Any] = None,
        scanners: Optional[List[Any]] = None,
    ) -> None:
        self._mode = mode
        self._enabled = enabled
        self._bus = bus
        self._scanners = scanners if scanners is not None else [
            SecretScanner(),
            PIIScanner(),
        ]

    def scan_outbound(self, content: str, destination: str) -> str:
        """Escanea contenido antes de enviarlo a un destino externo.

        Devuelve el texto redactado en modo "redact", el texto original en
        modo "warn", o lanza SecurityBlockError en modo "block" cuando se
        detectan hallazgos.
        """
        if not self._enabled or not content:
            return content

        has_findings = False
        redacted = content
        for scanner in self._scanners:
            result = scanner.scan(content)
            if result.findings:
                has_findings = True
                if self._mode == "redact":
                    redacted = scanner.redact(redacted)

        if has_findings:
            self._emit_alert(destination, content)
            if self._mode == "block":
                raise SecurityBlockError(
                    f"Se detectaron secretos/PII en contenido hacia {destination}"
                )
            if self._mode == "warn":
                logger.warning(
                    "Se detectaron secretos/PII en contenido hacia %s", destination
                )
                return content
            return redacted

        return content

    def check_outbound(self, tool_call: Any) -> Any:
        """Escanea argumentos de una herramienta antes de ejecutarla.

        Devuelve una nueva llamada con argumentos redactados si es necesario.
        """
        if not self._enabled:
            return tool_call

        # Obtener argumentos de la llamada de herramienta
        arguments = getattr(tool_call, "arguments", None)
        if arguments is None:
            return tool_call

        redacted_args = self.scan_outbound(
            str(arguments), destination=f"tool:{getattr(tool_call, 'name', '')}"
        )
        if redacted_args != str(arguments):
            # Crear una copia con argumentos redactados
            try:
                return type(tool_call)(
                    **{k: v for k, v in tool_call.__dict__.items() if k != "arguments"},
                    arguments=redacted_args,
                )
            except Exception:
                return tool_call

        return tool_call

    def _emit_alert(self, destination: str, content: str) -> None:
        if self._bus is None:
            return
        try:
            self._bus.publish(
                SecurityEventType.SECURITY_ALERT,
                {
                    "source": "boundary_guard",
                    "destination": destination,
                    "mode": self._mode,
                    "content_preview": content[:80],
                },
            )
        except Exception:
            logger.debug("No se pudo publicar evento de seguridad", exc_info=True)


__all__ = ["BoundaryGuard", "SecurityBlockError"]
