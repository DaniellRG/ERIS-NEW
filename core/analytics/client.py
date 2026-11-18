"""
core/analytics/client.py — Cliente de analytics para ERIS.

Envía eventos de analytics a un endpoint externo, con redaction automática
de PII y manejo de errores silencioso (no bloquea la aplicación si falla).
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Any, Optional

from core.analytics.identity import AnonymousIdentity, IdentityManager
from core.analytics.redaction import PIIRedaction


class AnalyticsClient:
    """
    Cliente para enviar eventos de analytics a un servidor externo.

    Características:
        - Redacción automática de PII antes de enviar
        - Identidad anónima del usuario
        - Manejo silencioso de errores (no bloquea la app)
        - Batching opcional de eventos
    """

    def __init__(
        self,
        endpoint: Optional[str] = None,
        identity_manager: Optional[IdentityManager] = None,
        redaction: Optional[PIIRedaction] = None,
        enabled: bool = True,
        batch_size: int = 10,
    ) -> None:
        self.endpoint = endpoint
        self.identity_manager = identity_manager or IdentityManager()
        self.redaction = redaction or PIIRedaction()
        self.enabled = enabled
        self.batch_size = batch_size
        self._pending_events: list[dict] = []

    def identify_user(
        self,
        user_identifier: str,
        metadata: Optional[dict] = None,
    ) -> AnonymousIdentity:
        """Obtiene o crea una identidad anónima para un usuario."""
        return self.identity_manager.get_or_create_identity(user_identifier, metadata)

    def send_event(
        self,
        event_name: str,
        properties: Optional[dict[str, Any]] = None,
        user_identifier: Optional[str] = None,
        identity: Optional[AnonymousIdentity] = None,
    ) -> None:
        """
        Envía un evento de analytics.

        Si no hay endpoint configurado, el evento se almacena localmente
        en el buffer de eventos pendientes.
        """
        if not self.enabled:
            return

        # Redactar PII de las propiedades
        safe_properties = {}
        if properties:
            safe_properties = self.redaction.redact_dict(properties)

        # Obtener identidad
        if identity is None and user_identifier:
            identity = self.identity_manager.get_or_create_identity(user_identifier)

        event = {
            "event": event_name,
            "timestamp": time.time(),
            "properties": safe_properties,
        }
        if identity:
            event["identity_id"] = identity.identity_id

        if self.endpoint:
            self._send_to_endpoint(event)
        else:
            self._pending_events.append(event)
            if len(self._pending_events) >= self.batch_size:
                self.flush()

    def _send_to_endpoint(self, event: dict) -> None:
        """Envía un evento al endpoint configurado."""
        try:
            data = json.dumps(event).encode("utf-8")
            req = urllib.request.Request(
                self.endpoint,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            urllib.request.urlopen(req, timeout=5)
        except Exception:
            # Fallar silenciosamente: analytics no debe bloquear la app
            pass

    def flush(self) -> int:
        """
        Envía todos los eventos pendientes al endpoint.

        Devuelve la cantidad de eventos enviados.
        """
        if not self.endpoint or not self._pending_events:
            return 0

        sent = 0
        while self._pending_events:
            event = self._pending_events.pop(0)
            try:
                self._send_to_endpoint(event)
                sent += 1
            except Exception:
                # Reinsertar al frente para reintentar después
                self._pending_events.insert(0, event)
                break
        return sent

    def get_pending_count(self) -> int:
        """Devuelve la cantidad de eventos pendientes de envío."""
        return len(self._pending_events)

    def get_stats(self) -> dict[str, Any]:
        """Devuelve estadísticas del cliente de analytics."""
        return {
            "enabled": self.enabled,
            "endpoint_configured": bool(self.endpoint),
            "pending_events": len(self._pending_events),
            "batch_size": self.batch_size,
            "identities": self.identity_manager.get_stats(),
        }


__all__ = ["AnalyticsClient"]
